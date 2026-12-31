"""Personal learning records and aggregate reports for course authors."""
import csv
from datetime import date, datetime, timezone
from io import StringIO
import json

from flask import Response, g, render_template, request, redirect

from db import Invalid, Missing, now, key
from cms_store import catalog_problems
from quiz_results import THEORY_SCOPE, practice_query, result_filter, unpack
from records import safe_cell
import course_quiz


def csv_download(name, rows):
    def encode():
        stream = StringIO()
        writer = csv.writer(stream)
        yield "\ufeff"
        for row in rows:
            writer.writerow(safe_cell(v) for v in row)
            yield stream.getvalue()
            stream.seek(0)
            stream.truncate()
    return Response(encode(), mimetype="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})


def personal_scores(store, uid, tab, outcome):
    yield ("Date (UTC)", "Activity", "Course or problem", "Lesson", "Score", "Total",
           "Written correct", "Passed", "Missed choices", "WPM", "Accuracy (%)", "Expired")
    with store.tx() as t:
        if tab == "theory":
            suffix = "% pass=1" if outcome == "passed" else "% pass=0"
            for row in t.run("""SELECT a.created,a.event kind,a.target detail,
                             c.title course,l.title""" + THEORY_SCOPE + """
                             AND (?='' OR a.target LIKE ?)
                             ORDER BY a.created DESC,a.id DESC""", (uid,outcome,suffix)):
                r = unpack(dict(row))
                if r:
                    yield (r["date"], r["kind"], r["course"], r["title"],
                           r["score"] if r["total"] else "", r["total"] or "", r["written"],
                           r["passed"], r["missed"], "", "", "")
        elif tab == "code":
            for r in t.run(*practice_query(t, uid, tab, outcome)):
                yield (stamp(r["created"]), "PyJudge (client reported)", r["problem"], "",
                       r["score"], r["total"], "", int(r["score"] == r["total"]), "", "", "", "")
        else:
            for r in t.run(*practice_query(t, uid, tab, outcome)):
                data = json.loads(r["result"])
                kind = r["mode"].split(":")[0]
                if "wpm" in data:
                    yield (stamp(r["created"]), "Typing", "", "", "", "", "", "", "",
                           data["wpm"], data["accuracy"], "")
                else:
                    passed = all(data["correct"]) and not data.get("expired")
                    topic = r["mode"][6:] if kind == "topic" else ""
                    yield (stamp(r["created"]), "StudyMate " + kind, topic, "",
                           data["score"], len(data["correct"]), "", int(passed), "", "", "", int(bool(data.get("expired"))))


def stamp(value):
    return datetime.fromtimestamp(value, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


ACTIVITY_FIELDS = ("minutes","cards","study","code","theory")
# The same course visibility predicate applies to counts and saved receipts.
DAILY_SQL = "".join(("""WITH events AS (
        SELECT minute/1440 d, count(*) minutes, 0 cards, 0 study, 0 code, 0 theory
        FROM study_minutes WHERE uid=? AND minute BETWEEN ? AND ? GROUP BY 1
        UNION ALL
        SELECT stamp/86400,0,count(*),0,0,0 FROM recall_events
        WHERE uid=? AND stamp BETWEEN ? AND ? GROUP BY 1
        UNION ALL
        SELECT finished/86400,0,0,count(*),0,0 FROM attempts
        WHERE uid=? AND finished BETWEEN ? AND ? GROUP BY 1
        UNION ALL
        SELECT created/86400,0,0,0,count(*),0 FROM code_submissions
        WHERE uid=? AND created BETWEEN ? AND ? GROUP BY 1
        UNION ALL
        SELECT a.created/86400,0,0,0,0,count(*)""", THEORY_SCOPE, """
        AND a.created BETWEEN ? AND ? GROUP BY 1
    )
    SELECT d, sum(minutes) minutes, sum(cards) cards, sum(study) study,
           sum(code) code, sum(theory) theory FROM events GROUP BY d"""))


def daily_activity(store, uid, days, stamp):
    """Count study events independently so a retry cannot multiply other totals."""
    today = stamp // 86400
    start = (today - days + 1) * 86400
    bounds = (uid, start, stamp)
    with store.tx() as t:
        records = t.all(DAILY_SQL, (uid, start//60, stamp//60, *bounds, *bounds, *bounds, *bounds))
    by_day = {r["d"]: r for r in records}
    rows = []
    for day in range(today, today-days, -1):
        data = by_day.get(day, {})
        dt = datetime.fromtimestamp(day*86400, timezone.utc).date().isoformat()
        rows.append(dict(day=dt, **{k:int(data.get(k,0)) for k in ACTIVITY_FIELDS}))
    return rows


ACTIVITY_LABELS = ("Active minutes", "Flashcard reviews", "StudyMate attempts",
                   "PyJudge submissions", "Theory attempts")


def activity_csv(rows):
    yield ("Date (UTC)", *ACTIVITY_LABELS)
    for r in rows:
        yield (r["day"], *(r[k] for k in ACTIVITY_FIELDS))


def period_stats(rows):
    totals = [sum(row[field] for row in rows) for field in ACTIVITY_FIELDS]
    active = streak = longest = 0
    for row in rows:
        if any(row[field] for field in ACTIVITY_FIELDS):
            active += 1
            streak += 1
            longest = max(longest, streak)
        else:
            streak = 0
    return totals + [active, longest]


def compare_activity(rows, days):
    # The daily report includes today. Compare only complete UTC days.
    latest = rows[1:days+1]
    previous = rows[days+1:]
    labels = (*ACTIVITY_LABELS, "Active days", "Longest streak (days)")
    return dict(previous=(previous[-1]["day"], previous[0]["day"]),
                latest=(latest[-1]["day"], latest[0]["day"]),
                metrics=[(label, before, after, after-before)
                         for label, before, after in zip(labels, period_stats(previous),
                                                         period_stats(latest), strict=True)])


def comparison_csv(comparison):
    yield ("Previous start (UTC)", "Previous end (UTC)", "Latest start (UTC)",
           "Latest end (UTC)", "Metric", "Previous", "Latest", "Change")
    for metric in comparison["metrics"]:
        yield (*comparison["previous"], *comparison["latest"], *metric)


def review_list(store, uid):
    # Keep attempts in Results. Once a lesson or problem is complete it
    # should no longer compete for attention with unfinished work.
    with store.tx() as t:
        return review_items(t,uid)


def review_items(t,uid):
    lessons = t.all("""WITH failed AS (
                    SELECT l.id,l.title,c.id cid,c.title course,
                    count(*) tries,max(a.created) last_try
                    FROM audit a JOIN lessons l ON substr(a.target,1,length(l.id)+1)=l.id||' '
                    JOIN modules m ON m.id=l.mid JOIN courses c ON c.id=m.cid
                    JOIN enrollments e ON e.cid=c.id AND e.uid=a.actor
                    WHERE a.actor=? AND a.event IN ('lesson quiz','final exam') AND c.state='published'
                    AND a.target LIKE '% pass=0' AND l.question<>''
                    AND NOT EXISTS (SELECT 1 FROM completions x WHERE x.uid=a.actor AND x.lid=l.id)
                    GROUP BY l.id,l.title,c.id,c.title)
                    SELECT f.*,d.day FROM failed f LEFT JOIN deadlines d ON d.lid=f.id
                    ORDER BY d.day IS NULL,d.day,f.last_try DESC,f.id""", (uid,))
    attempts = t.all("""WITH ranked AS (
        SELECT s.problem,s.id,s.created,s.passed,s.total,
          row_number() OVER (PARTITION BY s.problem ORDER BY s.created DESC,s.id DESC) AS pos
        FROM code_submissions s WHERE s.uid=? AND s.passed<s.total
        AND NOT EXISTS (SELECT 1 FROM rewards r WHERE r.uid=s.uid AND r.event='solve:'||s.problem)
        ) SELECT * FROM ranked WHERE pos=1 ORDER BY created DESC,id DESC""", (uid,))
    problems = catalog_problems(t)
    code = [dict(r,title=problems[r["problem"]]["title"]) for r in attempts if r["problem"] in problems]
    plans = {(r["kind"],r["target"]):r for r in t.all(
        "SELECT kind,target,day,version FROM review_plans WHERE uid=?", (uid,))}
    for row in lessons:
        row["plan"] = plans.get(("theory",row["id"]), {})
    for row in code:
        row["plan"] = plans.get(("code",row["problem"]), {})
    return lessons, code


def schedule_review(store, uid, form, today):
    kind, target = form.get("kind"), form.get("target")
    if kind not in ("theory","code") or not target or len(target)>160 or "\x00" in target:
        raise Invalid()
    with store.tx(True) as t:
        # Serialize first saves as well as edits. A plan cannot create a new assignment.
        if not t.one("SELECT 1 FROM users WHERE id=? AND active=1 AND role='student'", (uid,), True):
            raise PermissionError()
        lessons, code = review_items(t,uid)
        items, identifier = (lessons,"id") if kind=="theory" else (code,"problem")
        row = next((item for item in items if item[identifier]==target), None)
        if not row:
            raise Missing()
        if form.get("version") != row["plan"].get("version",""):
            return False
        if form.get("action") == "cancel" and row["plan"]:
            t.run("DELETE FROM review_plans WHERE uid=? AND kind=? AND target=?", (uid,kind,target))
        elif form.get("action") == "plan":
            day = form.get("day","")
            try:
                if date.fromisoformat(day).isoformat()!=day or day<today:
                    raise Invalid()
            except ValueError:
                raise Invalid() from None
            if row["plan"].get("day") != day:
                t.run("""INSERT INTO review_plans(uid,kind,target,day,version) VALUES(?,?,?,?,?)
                         ON CONFLICT(uid,kind,target) DO UPDATE SET day=excluded.day,version=excluded.version""",
                      (uid,kind,target,day,key()))
        else:
            raise Invalid()
        return True


def course_stats(store, user, cid, *, review=False):
    with store.tx() as t:
        course = store.course(t, cid, user, edit=True)
        summary = t.one("""SELECT count(*) learners,count(c.id) certificates
            FROM enrollments e JOIN users u ON e.uid=u.id
            LEFT JOIN certificates c ON c.uid=e.uid AND c.cid=e.cid
            WHERE e.cid=? AND u.active=1 AND u.role='student'""", (cid,))
        rows = t.all("""WITH learners AS (
            SELECT u.id FROM users u JOIN enrollments e ON e.uid=u.id
            WHERE e.cid=? AND u.active=1 AND u.role='student'
        ), units AS (
            SELECT l.id,l.title,m.title module,m.pos module_pos,m.id mid,l.pos,
                   CASE WHEN l.question<>'' THEN 1 ELSE 0 END has_quiz
            FROM lessons l JOIN modules m ON m.id=l.mid WHERE m.cid=?
        ), finished AS (
            SELECT x.lid,count(*) n FROM completions x JOIN learners s ON x.uid=s.id
            JOIN units l ON x.lid=l.id GROUP BY x.lid
        ), grades AS (
            SELECT l.id,count(*) tries,count(DISTINCT a.actor) attempted,
                   count(DISTINCT CASE WHEN a.target LIKE '% pass=1' THEN a.actor END) passed,
                   sum(CASE WHEN a.target LIKE '% written=0% pass=0' THEN 1 ELSE 0 END) written_errors,
                   sum(CASE WHEN a.target LIKE '% missed=% pass=0' THEN 1 ELSE 0 END) choice_errors
            FROM audit a JOIN learners s ON s.id=a.actor
            JOIN units l ON substr(a.target,1,length(l.id)+1)=l.id||' '
            WHERE a.event IN ('lesson quiz','final exam') GROUP BY l.id
        )
        SELECT l.*,coalesce(f.n,0) done,coalesce(g.tries,0) tries,
               coalesce(g.attempted,0) attempted,coalesce(g.passed,0) passed,
               coalesce(g.written_errors,0) written_errors,coalesce(g.choice_errors,0) choice_errors
        FROM units l LEFT JOIN finished f ON f.lid=l.id LEFT JOIN grades g ON g.id=l.id
        ORDER BY l.module_pos,l.mid,l.pos,l.id""", (cid,cid))
        for r in rows:
            r["remaining"] = r["attempted"] - r["passed"]
        if review:
            rows = [r for r in rows if r["remaining"]]
            rows.sort(key=lambda r: -r["remaining"])
        return dict(course=course, rows=rows, review=review, **summary)


def course_csv(report):
    extra = ("Failed attempts with written errors", "Failed attempts with missed choices") if report["review"] else ()
    yield ("Course","Module","Lesson","Active learners","Completed","Quiz attempts",
           "Learners who tried","Learners who passed","Tried without passing", *extra)
    for r in report["rows"]:
        errors = (r["written_errors"],r["choice_errors"]) if report["review"] else ()
        yield (report["course"]["title"],r["module"],r["title"],report["learners"],
               r["done"],r["tries"],r["attempted"],r["passed"],r["remaining"],*errors)


def question_stats(store, user, cid, lid):
    with store.tx() as t:
        course = store.course(t, cid, user, edit=True)
        lesson = t.one("""SELECT l.id,l.title,l.question,l.answer,l.lab,f.content
                       FROM lessons l JOIN modules m ON m.id=l.mid
                       LEFT JOIN files f ON f.lid=l.id AND f.kind='assessment'
                       WHERE m.cid=? AND l.id=? AND l.question<>''""", (cid,lid))
        if not lesson:
            raise Missing()
        final, items = course_quiz.parse(lesson["content"])
        edition = course_quiz.edition(store.quiz_key, lesson, items, final)
        prompts = course_quiz.prompts(lesson, items)
        rows = t.all("""WITH RECURSIVE positions(n) AS (
                SELECT 0 UNION ALL SELECT n+1 FROM positions WHERE n<?
            ), attempts AS (
                SELECT a.actor,q.mistakes FROM quiz_editions q JOIN audit a ON a.id=q.receipt
                JOIN enrollments e ON e.uid=a.actor AND e.cid=?
                JOIN users u ON u.id=e.uid AND u.active=1 AND u.role='student'
                WHERE q.lid=? AND q.edition=?
            )
            SELECT n,count(actor) tries,count(DISTINCT actor) learners,
                   count(CASE WHEN substr(mistakes,n+1,1)='1' THEN 1 END) missed,
                   count(DISTINCT CASE WHEN substr(mistakes,n+1,1)='1' THEN actor END) affected
            FROM positions LEFT JOIN attempts ON 1=1 GROUP BY n ORDER BY missed DESC,n""",
            (len(items),cid,lid,edition))
        for row in rows:
            row["prompt"] = prompts[row["n"]]
        return dict(course=course, title=lesson["title"], lid=lid, rows=rows)


def question_csv(rows):
    yield ("Position", "Question", "Attempts", "Incorrect attempts", "Active learners",
           "Learners who missed this question")
    for row in rows:
        yield (row["n"] or "Written", row["prompt"], row["tries"], row["missed"],
               row["learners"], row["affected"])


def setup(app, store, require):
    @app.get("/builder/<cid>/progress/<lid>/questions")
    @app.get("/builder/<cid>/progress/<lid>/questions.csv")
    @require("owner", "instructor")
    def question_report(cid, lid):
        report = question_stats(store, g.user, cid, lid)
        if request.path.endswith(".csv"):
            return csv_download("LearnFlow-questions", question_csv(report["rows"]))
        return render_template("lms/questions.html", **report)

    @app.get("/analytics/activity")
    @app.get("/analytics/activity.csv")
    @app.get("/analytics/activity/compare.csv")
    @require("student")
    def study_activity():
        period = request.args.get("days", "28")
        if period not in ("7", "28", "84"):
            raise Invalid()
        days = int(period)
        daily_export = request.path.endswith("/activity.csv")
        rows = daily_activity(store, g.user["id"], days if daily_export else days*2+1, now())
        if daily_export:
            return csv_download("LearnFlow-activity", activity_csv(rows))
        comparison = compare_activity(rows, days)
        if request.path.endswith("/compare.csv"):
            return csv_download("LearnFlow-comparison", comparison_csv(comparison))
        rows = rows[:days]
        totals = {k:sum(r[k] for r in rows) for k in ACTIVITY_FIELDS}
        return render_template("ecosystem/activity.html", rows=rows, totals=totals, days=days,
                               comparison=comparison)

    @app.route("/results/review", methods=["GET","POST"])
    @require("student")
    def review_work():
        today = datetime.fromtimestamp(now(), timezone.utc).date().isoformat()
        conflict = False
        if request.method == "POST":
            if schedule_review(store, g.user["id"], request.form, today):
                if request.form["action"] == "plan":
                    return redirect("/planner?day="+request.form["day"],303)
                return redirect(request.path,303)
            conflict = True
        lessons, code = review_list(store, g.user["id"])
        return render_template("lms/review.html", lessons=lessons, code=code,
                               today=today, conflict=conflict), 409 if conflict else 200

    @app.get("/results/export.csv")
    @require()
    def export_results():
        tab = request.args.get("tab", "theory")
        if tab not in ("study","code","theory"):
            raise Missing()
        outcome = result_filter(tab, request.args.get("outcome"))
        return csv_download("LearnFlow-"+tab, personal_scores(store, g.user["id"], tab, outcome))

    @app.get("/results/submission/<sid>.py")
    @require()
    def download_source(sid):
        with store.tx() as t:
            code = t.one("SELECT source FROM code_submissions WHERE uid=? AND id=?",
                         (g.user["id"], sid))
            if not code:
                raise Missing()
        return Response(code["source"], mimetype="text/plain",
                        headers={"Content-Disposition": 'attachment; filename="LearnFlow-solution.py"'})

    @app.get("/achievements")
    @require("student")
    def achievements():
        uid = g.user["id"]
        with store.tx() as t:
            awards = t.all("""SELECT id,title,issued,learner,'course' kind FROM certificates WHERE uid=?
                UNION ALL SELECT id,title,issued,learner,'track' FROM track_certs WHERE uid=?
                ORDER BY issued DESC,id""", (uid,uid))
        courses = [c for c in store.catalog(g.user)[0] if c["started"] is not None]
        return render_template("lms/achievements.html", awards=awards, courses=courses, issued=now(),
                               origin=app.config['ORIGIN'])

    @app.get("/builder/<cid>/progress")
    @app.get("/builder/<cid>/progress.csv")
    @require("owner","instructor")
    def course_progress(cid):
        report = course_stats(store, g.user, cid, review=request.args.get("view") == "review")
        if request.path.endswith(".csv"):
            return csv_download("LearnFlow-progress", course_csv(report))
        return render_template("lms/course_progress.html", **report)
