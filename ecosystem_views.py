from datetime import datetime, timezone
import os
from flask import abort, g, render_template, request, redirect, Response, flash
from db import Invalid, now
from planner import pending, calendar
from assistant_search import ask
from cohorts import SubmissionConflict
from certificates import pdf
from portfolio import resume
from reminders import CHANNELS, configured_channels


def setup(app, s, require):
    origin = app.config["ORIGIN"].rstrip("/")
    app.jinja_env.filters["utc"] = lambda ts: datetime.fromtimestamp(
        ts, timezone.utc
    ).strftime("%d %b %Y · %H:%M UTC")

    @app.route("/paths", methods=["GET", "POST"])
    @require()
    def paths():
        if request.method == "POST":
            pid = s.path_action(g.user["id"], request.form)
            return redirect("/paths#track-" + pid, 303)
        return render_template("ecosystem/paths.html", **s.paths(g.user))

    @app.get("/verify/track/<code>")
    def verify_track(code):
        return render_template("ecosystem/verify.html", cert=s.track_cert(code))

    @app.get("/paths/certificate/<code>.pdf")
    @require("student")
    def track_pdf(code):
        cert = s.track_cert(code, g.user["id"])
        return Response(
            pdf(cert, origin + "/verify/track/" + code, g.site["brand"]),
            mimetype="application/pdf",
            headers={"Content-Disposition": "attachment; filename=LearnFlow-track.pdf"},
        )

    @app.route("/cohorts", methods=["GET", "POST"])
    @require()
    def cohorts():
        uid = g.user["id"]
        if request.method == "POST":
            if not s.rate("join:" + uid, 10):
                abort(429)
            return redirect("/cohorts/" + s.enter(uid, request.form), 303)
        return render_template("ecosystem/cohorts.html", **s.rooms(uid))

    @app.route("/cohorts/<rid>", methods=["GET", "POST"])
    @require()
    def room(rid):
        uid = g.user["id"]
        code = None
        if request.method == "POST":
            try:
                code = s.room_action(uid, rid, request.form)
            except SubmissionConflict:
                return render_template("ecosystem/room.html", invite=None,
                                       conflict=request.form, **s.room(uid, rid)), 409
            if request.form.get("action") == "submit":
                return redirect(request.path + "#task-" + request.form["task"].strip(), 303)
            if not code:
                return redirect(
                    (
                        "/cohorts"
                        if request.form.get("action") == "leave"
                        else request.path
                    ),
                    303,
                )
        return render_template("ecosystem/room.html", invite=code, **s.room(uid, rid))

    @app.get("/planner")
    @app.get("/planner.ics")
    @require("student")
    def study_planner():
        stamp = now()
        with s.tx() as tx:
            entries = pending(tx, g.user["id"], stamp)
        if request.path.endswith(".ics"):
            return Response(calendar(entries, origin, stamp), mimetype="text/calendar",
                            headers={"Content-Disposition": "attachment; filename=LearnFlow.ics"})
        overdue = request.args.get("view") == "overdue"
        page = max(0, min(request.args.get("page", 0, type=int), 1000000))
        rows = [entry for entry in entries if entry["overdue"] == overdue]
        if overdue:
            rows.reverse()
        return render_template("ecosystem/planner.html", rows=rows[page*20:page*20+20],
                               page=page, more=len(rows)>(page+1)*20, overdue=overdue,
                               late=sum(r["overdue"] for r in entries), total=len(entries))

    @app.get("/analytics")
    @app.get("/admin/analytics")
    @require()
    def analytics():
        admin = request.path.startswith("/admin/")
        days = request.args.get("days", "28")
        if days not in ("7", "28", "84"):
            raise Invalid()
        return render_template(
            "ecosystem/analytics.html",
            admin=admin,
            days=int(days),
            charts=s.analytics(g.user["id"], int(days), admin),
        )

    @app.post("/api/study-minute")
    @require("student")
    def study_minute():
        with s.tx(True) as t:
            t.run(
                "INSERT INTO study_minutes VALUES(?,?) ON CONFLICT DO NOTHING",
                (g.user["id"], now() // 60),
            )
        return "", 204

    @app.route("/portfolio", methods=["GET", "POST"])
    @require("student")
    def portfolio():
        uid = g.user["id"]
        if request.method == "POST":
            s.save_portfolio(uid, request.form)
            return redirect("/portfolio", 303)
        return render_template(
            "ecosystem/portfolio.html",
            data=s.portfolio(uid),
            private=True,
            origin=origin,
        )

    @app.get("/p/<code>")
    def shared_portfolio(code):
        return Response(
            render_template(
                "ecosystem/portfolio.html", data=s.portfolio(code=code), private=False
            ),
            headers={"X-Robots-Tag": "noindex, nofollow"},
        )

    @app.get("/portfolio/resume.pdf")
    @require("student")
    def resume_pdf():
        return Response(
            resume(s.portfolio(g.user["id"]), origin),
            mimetype="application/pdf",
            headers={
                "Content-Disposition": "attachment; filename=LearnFlow-resume.pdf"
            },
        )

    @app.post("/api/ask")
    @require()
    def assistant():
        if request.content_length and request.content_length > 8192:
            abort(413)
        if not s.rate("ask:" + g.user["id"], 15):
            abort(429)
        return ask(s, g.user, request.form, g.lang)

    @app.route("/notifications", methods=["GET", "POST"])
    @require()
    def notifications():
        uid = g.user["id"]
        page = max(0, min(request.args.get("page", 0, type=int), 100000))
        unread = request.args.get("unread") == "1"
        history = max(0, min(request.args.get("history", 0, type=int), 100000))
        if request.method == "POST":
            if request.form.get("action") == "chat_code":
                s.request_chat_code(uid, request.form.get("chat", ""))
                return redirect("/notifications?sent=1", 303)
            if request.form.get("action") == "read_one":
                s.mark_alert(uid, request.form.get("message_id"))
                return redirect(f"/notifications?page={page}&unread={int(unread)}&history={history}#inbox", 303)
            if request.form.get("action") == "read":
                with s.tx(True) as t:
                    t.run(
                        "UPDATE outbox SET seen=1 WHERE uid=? AND channel='inapp' AND state='sent'",
                        (uid,),
                    )
            elif request.form.get("action") == "preferences":
                s.preferences(uid, request.form, available=configured_channels())
                flash("Saved", "preferences")
                return redirect("/notifications#channels", 303)
            else:
                raise Invalid()
            return redirect("/notifications", 303)
        return render_template(
            "ecosystem/notifications.html",
            channels=CHANNELS,
            configured=configured_channels(),
            telegram_ready=bool(os.getenv("TELEGRAM_BOT_TOKEN")),
            vapid=os.getenv("VAPID_PUBLIC_KEY", ""),
            **s.alerts(uid, page, unread, history)
        )

    @app.route("/unsubscribe/<token>", methods=["GET", "POST"])
    def unsubscribe(token):
        if request.method == "POST":
            s.unsubscribe(token)
        return render_template(
            "ecosystem/unsubscribe.html", done=request.method == "POST"
        )
