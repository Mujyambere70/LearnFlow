from io import BytesIO
from functools import lru_cache
from pathlib import Path
from base64 import b64decode
from flask import g, request, render_template, redirect, send_file
from lms_store import LEVELS, ALL_CLIPS as CLIPS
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
        courses, hits = s.catalog(g.user, q)
        return render_template(
            "public/home.html",
            today=(
                s.today(g.user["id"])
                if g.user and g.user["role"] == "student" and not q
                else None
            ),
            courses=courses,
            hits=hits,
            q=q,
            exercises=s.code_library(q) if q else [],
        )

    @app.route("/builder", methods=["GET", "POST"])
    @app.route("/builder/<cid>", methods=["GET", "POST"])
    @require("owner", "manager", "instructor")
    def builder(cid=None):
        if g.user["role"] == "manager":
            s.staff(g.user["id"], path="/admin/catalog")
        if request.method == "POST":
            return redirect(
                "/builder/" + s.build(g.user, request.form, cid, request.files)
            )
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
        return render_template("lms/course.html", **s.detail(cid, g.user))

    @app.route("/lesson/<lid>", methods=["GET", "POST"])
    @require()
    def lesson(lid):
        feedback = None
        if request.method == "POST":
            cid = s.lesson(g.user, lid, request.form)
            if isinstance(cid, str):
                return redirect(request.path if request.form.get("action") == "post" else "/course/" + cid)
            feedback = cid
        PROBLEMS = s.problems()
        details = s.lesson(g.user, lid)
        lab = details["l"]["lab"]
        if lab.startswith("code:") and lab[5:] in PROBLEMS:
            details.update(p=PROBLEMS[lab[5:]], **s.code_profile(g.user["id"], lab[5:]))
        return render_template("lms/lesson.html", feedback=feedback, **details)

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
