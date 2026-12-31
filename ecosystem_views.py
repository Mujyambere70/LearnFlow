from datetime import date, datetime, timedelta, timezone
import os
from flask import abort, g, render_template, request, redirect, Response, flash
from db import Invalid, key, now, Missing
from planner import pending, calendar, weekly_progress, change_task, set_goal
from assistant_search import ask
from cohorts import DeadlineConflict, SubmissionConflict, access
from learning_record import csv_download, stamp as utc_stamp
from certificates import pdf
from portfolio import resume, PortfolioConflict
from paths import PathConflict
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
            try:
                pid = s.path_action(g.user["id"], request.form)
            except PathConflict:
                return render_template("ecosystem/paths.html", conflict=True, **s.paths(g.user)), 409
            return redirect("/paths#track-" + pid, 303)
        context = s.paths(g.user)
        term = request.args.get("q","").strip()[:100]
        status = request.args.get("status", "all")
        if status not in ("all","active","finished","new","draft"):
            raise Invalid()
        def matches(track):
            state = ("draft" if not track["published"] else "finished" if track["cert"]
                     else "active" if track["started"] else "new")
            titles = [track["title"]] + [step["title"] for step in track["steps"]]
            return status in ("all",state) and any(term.casefold() in v.casefold() for v in titles)
        context["tracks"] = [track for track in context["tracks"] if matches(track)]
        return render_template("ecosystem/paths.html", q=term, status=status,
                               edit=request.args.get("edit"), **context)

    @app.get("/paths/<pid>/progress")
    @app.get("/paths/<pid>/progress.csv")
    @require("owner","instructor","manager")
    def path_progress(pid):
        track, rows = s.path_report(g.user["id"], pid)
        if request.path.endswith(".csv"):
            def export():
                yield ("Learning path","Position","Stage","Active learners","Badge earned","Current stage")
                for row in rows:
                    yield (track["title"],row["pos"],row["title"],row["learners"],
                           row["completed"],row["current"])
            return csv_download("LearnFlow-path",export())
        return render_template("ecosystem/path_progress.html",track=track,rows=rows)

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
            except DeadlineConflict:
                return render_template("ecosystem/room.html", invite=None,
                                       deadline_conflict=True, **s.room(uid, rid)), 409
            except SubmissionConflict:
                return render_template("ecosystem/room.html", invite=None,
                                       conflict=request.form, **s.room(uid, rid)), 409
            if request.form.get("action") in ("submit", "extend"):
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

    @app.get("/submissions")
    @require("student")
    def submitted_work():
        page = min(1000000,max(0,request.args.get("page",0,type=int)))
        reviewed = request.args.get("reviewed") == "1"
        rows = s.my_submissions(g.user["id"],page,reviewed)
        return render_template("ecosystem/submissions.html", rows=rows[:20], reviewed=reviewed,
                               page=page, more=len(rows)>20)

    @app.get("/cohorts/<rid>/submission/<wid>.txt")
    @require()
    def download_work(rid,wid):
        uid = g.user["id"]
        with s.tx() as t:
            access(t,rid,uid)
            row = t.one("""SELECT w.body FROM work w JOIN tasks a ON w.task=a.id
                           WHERE a.room=? AND w.id=? AND w.uid=?""", (rid,wid,uid))
            if not row:
                raise Missing()
        return Response(row["body"], mimetype="text/plain",
                        headers={"Content-Disposition": 'attachment; filename="LearnFlow-work.txt"'})

    @app.get("/cohorts/<rid>/reviews")
    @app.get("/cohorts/<rid>/reviews.csv")
    @require()
    def review_report(rid):
        room, rows = s.shared_report(g.user["id"],rid)
        if request.path.endswith(".csv"):
            def export():
                yield ("Assignment","Deadline (UTC)","Shared","With feedback","Awaiting feedback","Reviews")
                for r in rows:
                    yield (r["title"],utc_stamp(r["due"]),r["shared"],r["reviewed"],
                           r["shared"]-r["reviewed"],r["reviews"])
            return csv_download("LearnFlow-peer-reviews", export())
        return render_template("ecosystem/reviews.html",room=room,rows=rows)

    @app.get("/planner")
    @app.get("/planner.ics")
    @require("student")
    def study_planner():
        stamp = now()
        download = request.path.endswith(".ics")
        overdue = request.args.get("view") == "overdue"
        page = max(0, min(request.args.get("page", 0, type=int), 1000000))
        view = "calendar" if download else "overdue" if overdue else "upcoming"
        completed = not download and request.args.get("view") == "completed"
        week = None
        window = None
        if "day" in request.args:
            if "week" in request.args:
                raise Invalid()
            selected = request.args["day"]
            if selected == "today":
                selected = datetime.fromtimestamp(stamp, timezone.utc).date().isoformat()
            try:
                if date.fromisoformat(selected).isoformat() != selected:
                    raise Invalid()
            except ValueError:
                raise Invalid() from None
            window = (selected, selected)
            view = "calendar" if download else "day"
        elif "week" in request.args:
            week = request.args.get("week", type=int)
            if week is None or not 0 <= week < 12:
                raise Invalid()
            start = datetime.fromtimestamp(stamp, timezone.utc).date() + timedelta(weeks=week)
            window = (start.isoformat(), (start + timedelta(days=6)).isoformat())
            completed = overdue = False
            view = "calendar" if download else "upcoming"
        uid = g.user["id"]
        with s.tx() as tx:
            rows, total, late = pending(tx, uid, stamp, view=view, page=page, window=window)
            if not window and not download:
                weekly = weekly_progress(tx, uid, stamp)
                done = tx.one("""SELECT count(*) n FROM personal_tasks
                              WHERE uid=? AND completed IS NOT NULL""", (uid,))["n"]
                if completed:
                    rows = tx.all("""SELECT * FROM personal_tasks WHERE uid=? AND completed IS NOT NULL
                                   ORDER BY completed DESC,id LIMIT 20 OFFSET ?""", (uid,page*20))
        if download:
            return Response(calendar(rows, origin, stamp, request.args.get("alarm") == "1"), mimetype="text/calendar",
                            headers={"Content-Disposition": "attachment; filename=LearnFlow.ics"})
        if view == "day":
            return render_template("ecosystem/day.html", rows=rows, page=page, day=selected,
                                   total=total, late=late, more=total>(page+1)*20)
        if window:
            return render_template("ecosystem/week.html", rows=rows, page=page, week=week,
                                   window=window, total=total, more=total>(page+1)*20)
        count = done if completed else late if overdue else total-late
        return render_template("ecosystem/planner.html", rows=rows, page=page, weekly=weekly,
                               completed=completed, done=done, more=count>(page+1)*20,
                               overdue=overdue, late=late, total=total)

    @app.post("/planner/goal")
    @require("student")
    def goal():
        with s.tx(True) as tx:
            set_goal(tx, g.user["id"], request.form)
        return redirect("/planner#weekly", 303)

    @app.route("/planner/task", methods=["GET", "POST"])
    @app.route("/planner/task/<tid>", methods=["GET", "POST"])
    @require("student")
    def personal_task(tid=None):
        uid = g.user["id"]
        stamp = now()
        task = {}
        with s.tx(request.method == "POST") as tx:
            if tid:
                task = tx.one("SELECT * FROM personal_tasks WHERE uid=? AND id=?",
                              (uid,tid), request.method == "POST")
                if not task:
                    raise Missing()
            if request.method == "POST":
                try:
                    view = change_task(tx, uid, task, request.form, stamp, app.secret_key)
                except Invalid:
                    return render_template("ecosystem/task.html", task=task, invalid=True,
                                           values=request.form, series_id=key()), 400
                if view is not None:
                    return redirect("/planner?view=" + view, 303)
                return render_template("ecosystem/task.html", task=task, values=task, conflict=request.form), 409
        return render_template("ecosystem/task.html", task=task, values=task, series_id=key())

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

    def portfolio_pdf(data):
        return Response(resume(data, origin), mimetype="application/pdf",
                        headers={"Content-Disposition": "attachment; filename=LearnFlow-resume.pdf"})

    @app.route("/portfolio", methods=["GET", "POST"])
    @require("student")
    def portfolio():
        uid = g.user["id"]
        if request.method == "POST":
            try:
                selected = s.save_portfolio(uid, request.form)
            except Invalid as error:
                return render_template("ecosystem/portfolio.html", data=s.portfolio(uid),
                                       private=True, origin=origin, invalid=True,
                                       conflict=isinstance(error, PortfolioConflict),
                                       typed=request.form if request.form.get("action") == "save" else None
                                       ), 409 if isinstance(error, PortfolioConflict) else 400
            if request.form.get("action") == "selected_pdf":
                return portfolio_pdf(selected)
            if request.form.get("action") == "preview":
                return render_template("ecosystem/portfolio.html", data=selected, private=False,
                                       preview=True, version=request.form["version"],
                                       days=request.form["days"], sections=request.form.getlist("section"),
                                       keep_link=request.form.get("keep_link") == "1")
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
        return portfolio_pdf(s.portfolio(g.user["id"]))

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
            if request.form.get("action") in ("test_push","confirm_push"):
                if "push" not in configured_channels(s.push):
                    raise Invalid()
                verify = request.form["action"] == "confirm_push"
                try:
                    ok = s.push_check(uid, request.form.get("receipt","") if verify else None)
                except Invalid:
                    ok = False
                if not ok:
                    flash("Check failed. Wait a minute before retrying.", "push")
                return redirect("/notifications#push-check",303)
            if request.form.get("action") == "chat_code":
                s.request_chat_code(uid, request.form.get("chat", ""))
                return redirect("/notifications?sent=1", 303)
            if request.form.get("action") in ("read_one", "unread_one"):
                s.mark_alert(uid, request.form.get("message_id"),
                             seen=request.form["action"] == "read_one")
                return redirect(f"/notifications?page={page}&unread={int(unread)}&history={history}#inbox", 303)
            if request.form.get("action") == "read":
                with s.tx(True) as t:
                    t.run(
                        "UPDATE outbox SET seen=1 WHERE uid=? AND channel='inapp' AND state='sent'",
                        (uid,),
                    )
            elif request.form.get("action") == "preferences":
                s.preferences(uid, request.form, available=configured_channels(s.push))
                if request.form.get("planner") and "inapp" not in request.form.getlist("channel"):
                    flash("Planner alert off. Select In-app to enable it.", "preferences")
                else:
                    flash("Saved", "preferences")
                return redirect("/notifications#channels", 303)
            else:
                raise Invalid()
            return redirect("/notifications", 303)
        return render_template(
            "ecosystem/notifications.html",
            channels=CHANNELS,
            configured=configured_channels(s.push),
            telegram_ready=bool(os.getenv("TELEGRAM_BOT_TOKEN")),
            push_status=s.push_status(uid),
            vapid=s.push["public"] if s.push else os.getenv("VAPID_PUBLIC_KEY", ""),
            **s.alerts(uid, page, unread, history)
        )

    @app.route("/unsubscribe/<token>", methods=["GET", "POST"])
    def unsubscribe(token):
        if request.method == "POST":
            s.unsubscribe(token)
        return render_template(
            "ecosystem/unsubscribe.html", done=request.method == "POST"
        )
