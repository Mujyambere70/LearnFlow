"""Read-only course checks and independent, uncredited revision sessions."""
import hmac
import json
from pathlib import Path

from flask import g, render_template, request
import course_quiz
import lesson_media
from cms_store import catalog_problems
from lms_store import ALL_CLIPS
from db import Invalid, Missing
from learning_record import csv_download


def practice_page(store, uid, cid, page, form):
    # Rebuild from current, non-exam material on each request. No answer key
    # or enrollment claim from the browser is involved in scoring.
    with store.tx() as t:
        course = t.one("""SELECT c.id,c.title FROM courses c JOIN enrollments e ON c.id=e.cid
                          WHERE c.id=? AND e.uid=? AND c.state='published'""", (cid, uid))
        if not course:
            raise Missing()
        rows = t.run("""SELECT l.id,l.title,f.content FROM modules m JOIN lessons l ON l.mid=m.id
             JOIN files f ON f.lid=l.id AND f.kind='assessment'
             WHERE m.cid=? AND l.question<>'' AND f.content NOT LIKE '!final%'
             ORDER BY m.pos,m.id,l.pos,l.id""", (cid,))
        items = []
        skip = 10*page
        for row in rows:
            final, choices = course_quiz.parse(row["content"])
            if final:
                continue
            if skip >= len(choices):
                skip -= len(choices)
                continue
            for index, choice in enumerate(choices[skip:], skip+1):
                items.append([row["id"], row["title"], index, *choice])
            skip = 0
            if len(items) > 10:
                break
    more = len(items) > 10
    items = items[:10]
    version = hmac.digest(store.quiz_key, json.dumps(
        ["practice", uid, cid, page, items]).encode(), "sha256").hex()
    changed = form is not None and form.get("revision") != version
    if not items and page and not changed:
        raise Missing()
    score = None
    questions = []
    for i, (lid, title, index, prompt, answer, *other) in enumerate(items):
        chosen = ""
        passed = None
        options = sorted([answer, *other])
        if form is not None and not changed:
            chosen = form.get("answer"+str(i))
            if chosen not in options:
                raise Invalid()
            passed = chosen == answer
            score = (score or 0) + int(passed)
        questions.append(dict(lid=lid, title=title, prompt=prompt, options=options,
                              chosen=chosen, passed=passed, index=index))
    return dict(course=course, questions=questions, revision=version, page=page, more=more,
                changed=changed, score=score)


def complete_parts(header, sizes):
    try:
        _, version, raw_size = header.split(":")
        size = int(raw_size)
    except ValueError:
        return False
    if not 0 < size <= lesson_media.VIDEO_LIMIT or len(version) != 32:
        return False
    block = lesson_media.BLOCK
    return all(sizes.get(f"part:{version}:{offset//block}") ==
               4*((min(block, size-offset)+2)//3) for offset in range(0, size, block))


def course_checks(store, user, cid, media_root):
    with store.tx() as t:
        course = store.course(t, cid, user, edit=True)
        lessons = t.all("""SELECT l.id,l.title,l.lab,l.video,l.question,
              CASE WHEN trim(l.answer)<>'' THEN 1 ELSE 0 END AS has_answer,m.title AS unit
              FROM lessons l JOIN modules m ON l.mid=m.id WHERE m.cid=?
              ORDER BY m.pos,m.id,l.pos,l.id""", (cid,))
        assets = {}
        for file in t.run("""SELECT f.lid,f.kind,length(f.content) AS size,
                CASE WHEN f.kind IN ('transcript','assessment') THEN f.content
                     WHEN f.kind='video' THEN substr(f.content,1,80) ELSE '' END AS info
                FROM files f JOIN lessons l ON l.id=f.lid JOIN modules m ON l.mid=m.id
                WHERE m.cid=?""", (cid,)):
            assets.setdefault(file["lid"], {})[file["kind"]] = (file["size"], file["info"])
        problems = catalog_problems(t)
        decks = {d["id"] for d in t.all("""SELECT DISTINCT d.id FROM decks d JOIN cards a ON a.deck=d.id
            JOIN lessons l ON l.lab='deck:'||d.id JOIN modules m ON m.id=l.mid WHERE m.cid=?""", (cid,))}
    has_code = evidence = False
    for row in lessons:
        files = assets.get(row["id"], {})
        issues = row["issues"] = []
        source, lab = row["video"], row["lab"]
        row["timed"] = False
        row["film"] = bool(source or "video" in files)
        if "video" in files:
            size, header = files["video"]
            if not size or (header.startswith("blocks:") and not complete_parts(
                    header, {k: v[0] for k, v in files.items()})):
                issues.append("Incomplete video")
            if "transcript" in files:
                try:
                    _, text = lesson_media.decode(files["transcript"][1])
                    row["timed"] = bool(lesson_media.parse(text)[1])
                except (Invalid, ValueError):
                    issues.append("Check caption times and format.")
            if not row["timed"]:
                issues.append("Missing timed captions")
        elif source.startswith("clip:"):
            clip = source[5:]
            if clip not in ALL_CLIPS:
                issues.append("Incomplete video")
            else:
                if not (media_root / (clip+'.mp4')).is_file():
                    issues.append("Incomplete video")
                row["timed"] = (media_root / (clip+'.vtt')).is_file()
                if not row["timed"]:
                    issues.append("Missing timed captions")
        elif source:
            issues.append("Check external video")
        else:
            issues.append("No video")
        row["total"] = int(bool(row["question"]))
        if "assessment" in files:
            try:
                final, items = course_quiz.parse(files["assessment"][1])
                row["total"] += len(items)
                row["final"] = final
            except Invalid:
                issues.append("Check quiz format")
        if not row["total"]:
            issues.append("No theory questions")
        if row["question"] and not row["has_answer"]:
            issues.append("Check quiz format")
        evidence |= bool(row["question"] and row["has_answer"])
        row["cases"] = 0
        if lab.startswith("code:"):
            has_code = True
            problem = problems.get(lab[5:])
            if problem:
                row["cases"] = len(problem["tests"])
            if not row["cases"]:
                issues.append("Practice unavailable")
        elif lab.startswith("deck:"):
            if lab[5:] in decks:
                evidence = True
            else:
                issues.append("Practice unavailable")
        elif lab:
            issues.append("Practice unavailable")
        row.pop("question")
    return dict(course=course, lessons=lessons, needs_check=has_code and not evidence)


def setup(app, store, require):
    @app.route("/study/revision/<cid>", methods=["GET", "POST"])
    @require("student")
    def revision_set(cid):
        page = max(0, min(request.args.get("page", 0, type=int), 100000))
        data = practice_page(store, g.user["id"], cid, page,
                             request.form if request.method == "POST" else None)
        return render_template("study/revision.html", tab="practice", **data), (409 if data["changed"] else 200)

    @app.get("/builder/<cid>/checks")
    @app.get("/builder/<cid>/checks.csv")
    @require("owner", "manager", "instructor")
    def builder_checks(cid):
        if g.user["role"] == "manager":
            store.staff(g.user["id"], path="/admin/catalog")
        data = course_checks(store, g.user, cid, Path(app.static_folder)/"lessons")
        if request.path.endswith(".csv"):
            def export():
                yield ("Course", "Module", "Lesson", "Video source", "Timed captions", "Questions",
                       "Python tests", "Needs certificate check", "Review")
                for row in data["lessons"]:
                    yield (data["course"]["title"], row["unit"], row["title"], int(row["film"]),
                           int(row["timed"]), row["total"], row["cases"], int(data["needs_check"]),
                           " / ".join(row["issues"]))
            return csv_download("LearnFlow-checks", export())
        return render_template("lms/checks.html", **data)
