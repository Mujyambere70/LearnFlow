"""Personal learning records and aggregate reports for course authors."""
import csv
from datetime import datetime, timezone
from io import StringIO
import json

from flask import Response, g, render_template, request

from db import Missing, now
from quiz_results import THEORY_SCOPE, unpack
from records import safe_cell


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
            for r in t.run("""SELECT created,problem,passed,total FROM code_submissions
                              WHERE uid=? ORDER BY created DESC,id DESC""", (uid,)):
                yield (stamp(r["created"]), "PyJudge (client reported)", r["problem"], "",
                       r["passed"], r["total"], "", int(r["passed"] == r["total"]), "", "", "", "")
        else:
            for r in t.run("""SELECT finished,mode,result FROM attempts
                    WHERE uid=? AND finished IS NOT NULL ORDER BY finished DESC,id DESC""", (uid,)):
                data = json.loads(r["result"])
                kind = r["mode"].split(":")[0]
                if "wpm" in data:
                    yield (stamp(r["finished"]), "Typing", "", "", "", "", "", "", "",
                           data["wpm"], data["accuracy"], "")
                else:
                    passed = all(data["correct"]) and not data.get("expired")
                    yield (stamp(r["finished"]), "StudyMate " + kind, "", "",
                           data["score"], len(data["correct"]), "", int(passed), "", "", "", int(bool(data.get("expired"))))


def stamp(value):
    return datetime.fromtimestamp(value, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def review_list(store, uid):
    # Keep attempts in Results. Once a lesson or problem is complete it
    # should no longer compete for attention with unfinished work.
    with store.tx() as t:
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
    problems = store.problems()
    code = [dict(r,title=problems[r["problem"]]["title"]) for r in attempts if r["problem"] in problems]
    return lessons, code


def course_stats(store, user, cid):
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
            SELECT l.id,l.title,m.title module,m.pos module_pos,m.id mid,l.pos
            FROM lessons l JOIN modules m ON m.id=l.mid WHERE m.cid=?
        ), finished AS (
            SELECT x.lid,count(*) n FROM completions x JOIN learners s ON x.uid=s.id
            JOIN units l ON x.lid=l.id GROUP BY x.lid
        ), grades AS (
            SELECT l.id,count(*) tries,count(DISTINCT a.actor) attempted,
                   count(DISTINCT CASE WHEN a.target LIKE '% pass=1' THEN a.actor END) passed
            FROM audit a JOIN learners s ON s.id=a.actor
            JOIN units l ON substr(a.target,1,length(l.id)+1)=l.id||' '
            WHERE a.event IN ('lesson quiz','final exam') GROUP BY l.id
        )
        SELECT l.*,coalesce(f.n,0) done,coalesce(g.tries,0) tries,
               coalesce(g.attempted,0) attempted,coalesce(g.passed,0) passed
        FROM units l LEFT JOIN finished f ON f.lid=l.id LEFT JOIN grades g ON g.id=l.id
        ORDER BY l.module_pos,l.mid,l.pos,l.id""", (cid,cid))
        for r in rows:
            r["remaining"] = r["attempted"] - r["passed"]
        return dict(course=course, rows=rows, **summary)


def course_csv(report):
    yield ("Course","Module","Lesson","Active learners","Completed","Quiz attempts",
           "Learners who tried","Learners who passed","Tried without passing")
    for r in report["rows"]:
        yield (report["course"]["title"],r["module"],r["title"],report["learners"],
               r["done"],r["tries"],r["attempted"],r["passed"],r["remaining"])


def setup(app, store, require):
    @app.get("/results/review")
    @require("student")
    def review_work():
        lessons, code = review_list(store, g.user["id"])
        return render_template("lms/review.html", lessons=lessons, code=code)

    @app.get("/results/export.csv")
    @require()
    def export_results():
        tab = request.args.get("tab", "theory")
        if tab not in ("study","code","theory"):
            raise Missing()
        outcome = request.args.get("outcome")
        if outcome not in ("review","passed"):
            outcome = ""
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
        report = course_stats(store, g.user, cid)
        if request.path.endswith(".csv"):
            return csv_download("LearnFlow-progress", course_csv(report))
        return render_template("lms/course_progress.html", **report)
