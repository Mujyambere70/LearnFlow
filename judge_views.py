"""Authenticated PyJudge workspace. Only the browser runs solutions."""

import hashlib
from difflib import unified_diff
from flask import abort, g, render_template, request, redirect
from itsdangerous import URLSafeTimedSerializer, BadData
from code_reviewer import review
from problems import LEVELS
from db import Invalid, key
from i18n import tr


def setup(app, s, require):
    signer = URLSafeTimedSerializer(app.secret_key, salt="judge-v1")
    app.jinja_env.filters["py_literal"] = repr

    @app.get("/code")
    @require()
    def library():
        q = request.args.get("q", "").strip()[:100]
        level = request.args.get("level", "")
        return render_template(
            "code/library.html",
            q=q,
            level=level,
            levels=LEVELS,
            **s.problem_progress(g.user["id"], s.code_library(q, level),
                                 request.args.get("status", "all"))
        )

    @app.get("/code/<slug>/history")
    @require("student")
    def history(slug):
        problem = s.problem_for(slug)
        page = max(0, min(request.args.get("page", 0, type=int), 100000))
        base = request.args.get("base", "")
        other = request.args.get("other", "")
        data = s.submission_history(g.user["id"], slug, page, base, other)
        changes = ""
        if len(data["selected"]) == 2:
            before, after = data["selected"]
            # Compare saved text only. Never run a submission on the server.
            changes = "\n".join(unified_diff(
                before["source"].split("\n"), after["source"].split("\n"),
                fromfile="A", tofile="B", lineterm=""))
        return render_template("code/history.html", p=problem, page=page,
                               base=base, changes=changes, **data)

    @app.get("/code/leaderboard")
    @require()
    def leaderboard():
        return render_template("code/board.html", rows=s.leaderboard())

    @app.get("/code/review/<slug>")
    @require("owner", "instructor")
    def flags(slug):
        return render_template(
            "code/flags.html",
            p=s.problem_for(slug),
            grades=s.lab_grades(g.user, slug),
            matches=s.code_flags(g.user, slug),
        )

    @app.get("/code/runtime")
    @require()
    def runtime():
        return render_template("code/runtime.html")

    @app.get("/code/<slug>")
    @require()
    def workspace(slug):
        p = s.problem_for(slug)
        submission = request.args.get("submission")
        if submission is not None and (not submission or len(submission) > 64 or "\x00" in submission):
            abort(404)
        profile = s.code_profile(g.user["id"], slug, submission)
        return render_template("code/editor.html", p=p, **profile)

    @app.post("/code/<slug>/hint")
    @require("student")
    def hint(slug):
        s.unlock_hint(g.user["id"], slug, request.form.get("level"))
        return redirect("/code/" + slug + "#hints", 303)

    @app.post("/api/code/review")
    @require()
    def analyze():
        if not s.rate("review:" + g.user["id"], 20):
            abort(429)
        p = s.problem_for(request.form.get("problem"))
        source = request.form.get("source")
        report = review(source)
        report["issues"] = [
            [tr(label, g.lang), line, name] for label, line, name in report["issues"]
        ]
        report["starter"] = report["valid"] and source.strip() == p["starter"].strip()
        if report["valid"]:
            report["ticket"] = signer.dumps(
                [
                    g.user["id"],
                    p["slug"],
                    p["revision"],
                    hashlib.sha256(source.encode()).hexdigest(),
                    key(),
                ]
            )
        return report

    @app.post("/api/code/submit")
    @require("student")
    def submit_code():
        if not s.rate("submit:" + g.user["id"], 12):
            abort(429)
        data = request.get_json(silent=True)
        if (
            not isinstance(data, dict)
            or set(data) != {"problem", "source", "passed", "ms", "ticket"}
            or not isinstance(data["ticket"], str)
            or len(data["ticket"]) > 1024
        ):
            raise Invalid()
        try:
            ticket = signer.loads(data["ticket"], max_age=180)
        except BadData:
            raise Invalid() from None
        return s.submit_code(g.user["id"], data, ticket)
