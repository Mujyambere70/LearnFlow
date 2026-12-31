from io import BytesIO
import hmac
import json
import re
from db import Invalid, key
from functools import lru_cache
from pathlib import Path
from base64 import b64decode
from flask import g, request, render_template, redirect, send_file
from lms_store import BuilderConflict, LEVELS, ALL_CLIPS as CLIPS
from python_track import TRACK
from certificates import pdf
from lesson_media import read_video
from flask import Response
from werkzeug.exceptions import RequestedRangeNotSatisfiable


@lru_cache(maxsize=len(CLIPS))
def transcript(slug):
    if slug not in CLIPS:
        return ""
    captions = Path(__file__).parent / "static" / "lessons" / (slug + ".vtt")
    if not captions.exists():
        return next((" ".join(row["narration"]) for rows in TRACK.values()
                     for row in rows if row["slug"] == slug), "")
    return " ".join(line.strip() for line in captions.read_text(encoding="utf-8").splitlines()
                    if line.strip() and line != "WEBVTT" and "-->" not in line)


def setup(app, s, require):
    app.jinja_env.globals["transcript"] = transcript
    app.jinja_env.globals["lesson_clips"] = CLIPS

    @app.get("/")
    def home():
        q = request.args.get("q", "").strip()[:100]
        page = min(1000000,max(0,request.args.get("page",0,type=int))) if q else 0
        courses, hits = s.catalog(g.user, q, offset=page*50, limit=51)
        return render_template(
            "public/home.html",
            today=(
                s.today(g.user["id"])
                if g.user and g.user["role"] == "student" and not q
                else None
            ),
            courses=courses,
            hits=hits[:50], page=page, more=len(hits)>50,
            q=q,
            exercises=s.code_library(q) if q else [],
        )

    @app.get("/learning")
    @require("student")
    def my_learning():
        q = request.args.get("q", "").strip()[:100]
        status = request.args.get("status", "all")
        if status not in ("all","active","finished"):
            raise Invalid()
        courses = []
        for course in s.catalog(g.user)[0]:
            if course["started"] is None:
                continue
            finished = bool(course["total"] and course["done"] == course["total"])
            if status != "all" and (status == "finished") != finished:
                continue
            if q and not any(q.casefold() in course[k].casefold() for k in ("title","name","tags")):
                continue
            courses.append(course)
        page = min(max(0,request.args.get("page",0,type=int)),max(0,(len(courses)-1)//12))
        return render_template("lms/learning.html", courses=courses[page*12:page*12+12],
                               total=len(courses), page=page, q=q, status=status)

    @app.route("/builder", methods=["GET", "POST"])
    @app.route("/builder/<cid>", methods=["GET", "POST"])
    @require("owner", "manager", "instructor")
    def builder(cid=None):
        if g.user["role"] == "manager":
            s.staff(g.user["id"], path="/admin/catalog")
        if request.method == "POST":
            try:
                saved = s.build(g.user, request.form, cid, request.files)
            except BuilderConflict:
                # The recovery page contains only the editor's submitted text.
                fields = {"title":"Title", "pos":"Order", "summary":"Summary", "tags":"Category tags",
                          "language":"Language", "level":"Difficulty", "notes":"Notes (Markdown)",
                          "url":"YouTube or Vimeo URL", "clip":"Lesson video", "transcript":"Transcript",
                          "speech_language":"Spoken language", "question":"Quiz question",
                          "answer":"Correct answer", "choices":"Multiple choice", "lab":"Practice",
                          "deadline":"Deadline"}
                draft = [(label,request.form[k]) for k,label in fields.items() if request.form.get(k)]
                return render_template("lms/builder_conflict.html", cid=cid, draft=draft), 409
            return redirect("/builder/" + saved)
        details = s.detail(cid, g.user, True) if cid else {}
        return render_template(
            "lms/builder.html",
            owned=s.catalog(g.user, mine=True)[0],
            decks=s.decks(g.user["id"]),
            levels=LEVELS,
            **details
        )

    @app.route("/course/<cid>", methods=["GET", "POST"])
    def course(cid):
        if request.method == "POST":
            if not g.user:
                raise PermissionError()
            s.join(g.user, cid, request.form)
            return redirect(request.path)
        details = s.detail(cid, g.user)
        receipt = request.args.get("result")
        if receipt and details["enrolled"] and g.user["role"] == "student":
            rows = s.quiz_results(g.user, cid, receipt=receipt)["results"]
            details["result"] = rows[0] if rows else None
        return render_template("lms/course.html", **details)

    @app.get("/results")
    @require()
    def my_results():
        tab = request.args.get("tab", "courses" if g.user["role"] == "student" else "study")
        page = max(0, min(request.args.get("page", 0, type=int), 1000000))
        data = s.personal_results(g.user["id"], tab, page, outcome=request.args.get("outcome", ""))
        if tab == "courses" and not page:
            data["recent"] = s.theory_history(g.user["id"], limit=3)["rows"]
            for source in ("code", "study"):
                for row in s.personal_results(g.user["id"], source, 0, limit=1)["rows"]:
                    data["recent"].append(dict(row, source=source))
            data["recent"].sort(key=lambda row: row["created"], reverse=True)
        return render_template("lms/personal_results.html", **data)

    @app.get("/course/<cid>/results")
    @require("student", "owner")
    def course_results(cid):
        page = max(0, min(request.args.get("page", 0, type=int), 1000000))
        data = s.quiz_results(g.user, cid, request.args.get("lesson", ""), page,
                              learner=request.args.get("learner", ""))
        return render_template("lms/results.html", **data)

    @app.route("/lesson/<lid>", methods=["GET", "POST"])
    @require()
    def lesson(lid):
        feedback = None
        if request.method == "POST":
            receipt = {}
            nonce = request.form.get("attempt_id")
            if nonce is not None:
                if not re.fullmatch("[0-9a-f]{32}", nonce):
                    raise Invalid()
                # Bind retries to one learner, lesson, form and answer set.
                # A changed answer from the browser back button is a new try.
                fields = ["answer"] + [f"choice{i}" for i in range(1, 31)]
                payload = json.dumps(["theory-v1", g.user["id"], lid, nonce,
                                      [request.form.get(name) for name in fields]])
                secret = app.secret_key
                if isinstance(secret, str):
                    secret = secret.encode()
                receipt["key"] = hmac.digest(secret, payload.encode(), "sha256").hex()[:32]
            cid = s.lesson(g.user, lid, request.form, receipt=receipt)
            if isinstance(cid, str) and receipt.get("id"):
                return redirect(f"/course/{cid}?result={receipt['id']}#quiz-result")
            if isinstance(cid, str):
                return redirect(request.path if request.form.get("action") == "post" else "/course/" + cid)
            feedback = cid
            if feedback and receipt.get("id"):
                feedback["id"] = receipt["id"]
        PROBLEMS = s.problems()
        details = s.lesson(g.user, lid)
        lab = details["l"]["lab"]
        if lab.startswith("code:") and lab[5:] in PROBLEMS:
            details.update(p=PROBLEMS[lab[5:]], **s.code_profile(g.user["id"], lab[5:]))
        status = 400 if feedback and not details["quiz"]["options"] else 200
        if feedback and feedback.get("changed"):
            status = 409
        return render_template("lms/lesson.html", feedback=feedback, attempt_id=key(), **details), status

    @app.get("/lesson/<lid>/<kind>")
    @require()
    def media(lid, kind):
        f = s.lesson(g.user, lid, kind=kind)
        if kind == "video" and f["content"].startswith("blocks:"):
            _, version, size = f["content"].split(":")
            size = int(size)
            headers = {"Accept-Ranges": "bytes", "ETag": f'"{version}"'}
            start, stop = 0, size
            status = 200
            if (request.method != "HEAD" and "Range" in request.headers and
                    request.headers.get("If-Range", headers["ETag"]) == headers["ETag"]):
                bounds = request.range.range_for_length(size) if request.range else None
                if not bounds:
                    raise RequestedRangeNotSatisfiable(size)
                start, stop = bounds
                status = 206
                headers["Content-Range"] = f"bytes {start}-{stop-1}/{size}"
            headers["Content-Length"] = str(stop-start)
            return Response(read_video(s, lid, version, start, stop), status,
                            headers=headers, mimetype="video/mp4")
        if kind == "captions":
            return f, 200, {"Content-Type": "text/vtt; charset=utf-8"}
        return send_file(
            BytesIO(b64decode(f["content"])),
            mimetype=f["mime"],
            as_attachment=kind != "video",
            download_name=kind + "." + f["mime"].split("/")[1],
        )

    @app.get("/verify/<code>")
    def verify(code):
        return render_template("lms/verify.html", cert=s.certificate(code))

    @app.get("/certificate/<code>.pdf")
    @require()
    def certificate(code):
        content = pdf(
            s.certificate(code, g.user["id"]),
            app.config["ORIGIN"] + "/verify/" + code,
            g.site["brand"],
        )
        return send_file(
            BytesIO(content),
            mimetype="application/pdf",
            as_attachment=True,
            download_name="LearnFlow.pdf",
        )
