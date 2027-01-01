"""Privileged operations. Only named pages can be delegated to Managers."""

import os
from pathlib import Path
import base64
import csv
import io
import pyotp
from flask import flash
from member_access import member_access, member_status, StaleAccess
from flask import abort, g, request, render_template, redirect, session, Response, send_file
from itsdangerous import URLSafeTimedSerializer, BadData
from core_store import ROLES
from db import Invalid, Missing
from cms_store import SLOTS, CHARTS, image_data
from roles import ABILITIES, PAGES, password_check
from records import FIELDS
from i18n import CATALOGS
from learning_record import csv_download, stamp as utc_stamp
from problems import LEVELS


def deployed_revision():
    revision = os.getenv("LEARNFLOW_DEPLOY_SHA", os.getenv("LEARNFLOW_REVISION", ""))
    return revision if len(revision) == 40 and all(c in "0123456789abcdef" for c in revision) else ""


def setup(app, s, require):
    signer = URLSafeTimedSerializer(app.secret_key, salt="record-preview")

    def page_number():
        return max(0, min(request.args.get("page", 0, type=int), 1000000))

    def staff_id():
        return g.user["id"]

    def fresh():
        with s.tx() as t:
            password_check(t, staff_id(), request.form.get("current_password"))

    def panel(template, **ctx):
        grants = s.staff(staff_id())
        return render_template(
            "admin/" + template + ".html",
            roles=ROLES,
            abilities=ABILITIES,
            pages=PAGES,
            grants=grants,
            owner=g.user["role"] == "owner",
            **ctx,
        )

    @app.route("/admin", methods=["GET", "POST"])
    @require("manager", "owner")
    def admin():
        if g.user["role"] == "manager":
            if request.method == "POST" or request.args.get("table"):
                abort(403)
            return panel("office")
        if request.method == "POST":
            fresh()
            s.manage(g.user, request.form, request.files)
            return redirect("/admin")
        revision = deployed_revision()
        check = request.args.get("commit","").strip().lower()
        valid = 7 <= len(check) <= 40 and all(ch in "abcdef0123456789" for ch in check)
        return panel(
            "panel", revision=revision, check=check[:40], valid=valid,
            sign_in_settings=app.extensions["sign_in_settings"],
            media_checked=(Path(app.static_folder) / "lessons/media-checks.json").is_file(),
            **s.dashboard(request.args.get("table") or None, actor=staff_id(), page=page_number())
        )

    @app.get("/admin/deliveries")
    @app.get("/admin/deliveries.csv")
    @require("owner")
    def deliveries():
        report = s.delivery_report(staff_id(), request.args.get("days", 7, type=int))
        if request.path.endswith(".csv"):
            def export():
                yield ("From (UTC, exclusive)", "To (UTC)", "Channel", "Posted or accepted",
                       "Queued", "Sending", "Stopped", "Cancelled")
                for row in report["rows"]:
                    yield (utc_stamp(report["start"]), utc_stamp(report["end"]), row["channel"],
                           row["sent"], row["pending"], row["sending"], row["dead"], row["cancelled"])
            return csv_download("LearnFlow-deliveries", export())
        return panel("deliveries", **report)

    @app.route("/admin/my-profile", methods=["GET", "POST"])
    @require("owner", "manager")
    def my_profile():
        if request.method == "POST":
            if request.form.get("action") == "otp":
                fresh()
                s.profile(g.user, request.form, session.get("seed"))
            else:
                file = request.files.get("avatar")
                avatar = image_data(file, {"size": "256"}) if file else None
                s.staff_profile(staff_id(), request.form, avatar)
            session.clear()
            return redirect("/login")
        if not g.user["secured"]:
            session.setdefault("seed", pyotp.random_base32())
        return panel("staff", **s.staff_profile(staff_id()))

    @app.route("/admin/team", methods=["GET", "POST"])
    @app.route("/admin/abilities", methods=["GET", "POST"])
    @require("owner")
    def team():
        if request.method == "POST":
            s.team(staff_id(), request.form)
            return redirect(request.path)
        return panel("team", **s.team(staff_id()))

    @app.post("/admin/team/requests/close")
    @require("owner")
    def close_login_request():
        s.dismiss_login_help(staff_id(), request.form.get("ticket",""))
        return redirect("/admin/team?status=help", 303)

    @app.route("/admin/team/<target>/status", methods=["GET","POST"])
    @require("owner")
    def edit_status(target):
        status = 200
        if request.method == "POST":
            if not s.rate("member-status:"+staff_id(), 10):
                abort(429)
            try:
                result = member_status(s, staff_id(), target, request.form)
                if result:
                    flash(result, "member-status")
                    return redirect(request.path, 303)
                status = 403
            except StaleAccess:
                status = 409
            except Invalid:
                status = 400
        return panel("status", conflict=status==409, invalid=status in (400,403),
                     **member_status(s,staff_id(),target)),status

    @app.route("/admin/team/<target>", methods=["GET","POST"])
    @require("owner")
    def edit_member(target):
        if request.method == "POST":
            file = request.files.get("avatar")
            avatar = image_data(file, {"size": "256"}) if file else None
            if not s.rate("member-edit:"+staff_id(), 10):
                abort(429)
            if s.member_profile(staff_id(), target, request.form, avatar):
                if target == staff_id():
                    session.clear()
                    return redirect("/login",303)
                return redirect(request.path+"?saved=1",303)
            return panel("member", conflict=True, **s.member_profile(staff_id(),target)),409
        return panel("member", **s.member_profile(staff_id(),target))

    @app.route("/admin/team/<target>/access", methods=["GET","POST"])
    @require("owner")
    def edit_access(target):
        providers = app.jinja_env.globals["providers"]
        status = 200
        if request.method == "POST":
            if not s.rate("access-change:"+staff_id(), 10):
                abort(429)
            try:
                if member_access(s,staff_id(),target,providers,request.form):
                    flash("Sign-in updated. All sessions ended.", "access")
                    return redirect(request.path,303)
                status = 403
            except StaleAccess:
                status = 409
            except Invalid:
                status = 400
        return panel("access", invalid=status in (400,403), conflict=status==409,
                     **member_access(s,staff_id(),target,providers)),status

    @app.get("/admin/audit")
    @require("owner", "manager")
    def audit():
        with s.tx() as t:
            from roles import authorize

            authorize(t, staff_id(), path=request.path)
            page = page_number()
            event = request.args.get("event", "").strip()[:120]
            actor = request.args.get("actor", "").strip()[:120]
            types = t.all("SELECT DISTINCT event FROM audit ORDER BY event")
            events = t.all("""SELECT * FROM audit
                            WHERE (?='' OR event=?) AND (?='' OR actor=?)
                            ORDER BY created DESC,id DESC LIMIT 101 OFFSET ?""",
                           (event, event, actor, actor, page*100))
        return panel("audit", events=events[:100], page=page, more=len(events)>100,
                     types=types, event=event, actor=actor)

    @app.route("/admin/cms", methods=["GET", "POST"])
    @require("owner", "manager")
    def cms():
        if request.method == "POST":
            s.cms(staff_id(), request.form, request.files)
            return redirect(request.path)
        ctx = s.cms(staff_id())
        selected = next(
            (v for v in ctx["versions"] if v["id"] == request.args.get("edit")), None
        )
        return panel(
            "cms",
            slots=SLOTS,
            charts=CHARTS,
            labels=sorted(CATALOGS["en"]),
            selected=selected,
            **ctx,
        )

    @app.get("/media/<filename>")
    def asset(filename):
        with s.tx() as t:
            row = t.one(
                "SELECT content FROM media_assets WHERE filename=?", (filename,)
            )
        if not row:
            raise Missing()
        return Response(
            base64.b64decode(row["content"]),
            mimetype="image/png",
            headers={"X-Content-Type-Options": "nosniff"},
        )

    @app.get("/terms")
    @app.get("/privacy")
    def legal():
        entry = s.website(g.lang, False)["single"].get(request.path[1:])
        if not entry:
            raise Missing()
        return render_template("public/legal.html", entry=entry)

    @app.route("/admin/catalog", methods=["GET", "POST"])
    @app.route("/admin/problems", methods=["GET", "POST"])
    @require("owner", "manager")
    def catalog_admin():
        problems = request.path.endswith("problems")
        fn = s.edit_problem if problems else s.catalog_admin
        if request.method == "POST":
            if request.form.get("action") == "delete":
                fresh()
            fn(staff_id(), request.form)
            return redirect(request.path)
        data = fn(staff_id())
        if problems:
            return panel(
                "problems",
                items=data,
                levels=LEVELS,
                p=data.get(request.args.get("edit"), {}),
            )
        return panel("catalog", **data)

    @app.route("/admin/data", methods=["GET", "POST"])
    @require("owner", "manager")
    def records():
        uid = staff_id()
        table = request.args.get("table", "courses")
        if table not in FIELDS:
            raise Missing()
        if request.method == "POST":
            d = request.form
            action = d.get("action")
            if action == "export":
                return csv_response(table, s.records(uid, table, request.args, True))
            if action == "confirm":
                fresh()
                try:
                    person, name, encoded, digest = signer.loads(
                        d.get("preview", ""), max_age=600
                    )
                except BadData:
                    raise Invalid() from None
                if (person, name) != (uid, table):
                    abort(403)
                s.batch(uid, table, base64.b64decode(encoded), digest)
                return redirect("/admin/data?table=" + table)
            if action == "import" and request.files.get("csv"):
                raw = request.files["csv"].read(500001)
            elif action == "edit":
                stream = io.StringIO()
                keys = ["id", *FIELDS[table][1]]
                csv.writer(stream).writerows([keys, [d.get(k, "") for k in keys]])
                raw = stream.getvalue().encode()
            else:
                raise Invalid()
            changes, digest = s.batch(uid, table, raw)
            token = signer.dumps((uid, table, base64.b64encode(raw).decode(), digest))
            return panel("preview", changes=changes, preview=token, table=table)
        rows = s.records(uid, table, request.args)
        return panel(
            "data",
            table=table,
            rows=rows,
            columns=FIELDS[table][0].split(),
            editable=FIELDS[table][1],
            tables=(
                FIELDS
                if g.user["role"] == "owner"
                else ["courses", "modules", "lessons"]
            ),
        )

    def csv_response(table, content):
        return Response(
            content,
            mimetype="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{table}.csv"'},
        )

    @app.post("/admin/export/<table>")
    @require("owner")
    def export(table):
        return csv_response(table, s.dashboard(table, True, staff_id()))

    @app.post("/admin/backup")
    @require("owner")
    def backup():
        fresh()
        archive = s.backup(staff_id(), download=True)
        if hasattr(archive, "read"):
            return send_file(archive, as_attachment=True, download_name="learnflow.json",
                             mimetype="application/json", conditional=False)
        return Response(
            archive,
            mimetype="application/json",
            headers={"Content-Disposition": 'attachment; filename="learnflow.json"'},
        )

    @app.post("/admin/restore")
    @require("owner")
    def restore():
        fresh()
        if request.form.get("confirm") != "RESTORE" or not request.files.get("backup"):
            raise Invalid()
        s.restore(staff_id(), request.files["backup"].stream)
        session.clear()
        return redirect("/login")
