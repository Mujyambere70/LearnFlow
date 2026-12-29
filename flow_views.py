"""Public offline shell, private snapshots and account-bound reconciliation."""

import gzip
import hashlib
import re
from flask import abort, g, request, send_from_directory, render_template
from db import Invalid
from i18n import tr

OFFLINE_LABELS = [
    "Offline workspace",
    "Sync",
    "Saved",
    "Ready",
    "Notes",
    "Save",
    "Flashcards",
    "Show answer",
    "Due",
    "Run tests",
    "Practice",
    "No records",
    "Try again",
    "Stopped after five seconds",
    "Client-reported practice",
    "Pending changes",
    "Save a separate copy",
    "This note changed on another device. Both versions were saved.",
    "Some changes could not sync. Review them below.",
    "Discard this change?",
    "Review",
    "Title",
    "New note",
    "Check failed. Try again.",
    "Offline copy",
    "Remove",
]


def setup(app, s, require):
    @app.after_request
    def compress(response):
        # Keep responses containing account data or CSRF tokens uncompressed.
        if (
            request.endpoint == "static"
            and request.method == "GET"
            and response.status_code == 200
            and response.content_length
            and response.content_length >= 1024
            and response.mimetype
            in {
                "text/css",
                "text/javascript",
                "application/javascript",
                "application/json",
                "application/wasm",
                "image/svg+xml",
            }
        ):
            response.vary.add("Accept-Encoding")
            if (
                request.accept_encodings["gzip"]
                and "Content-Encoding" not in response.headers
            ):
                response.direct_passthrough = False
                compressed = gzip.compress(
                    response.get_data(), compresslevel=3, mtime=0
                )
                response.set_data(compressed)
                response.headers["Content-Encoding"] = "gzip"
                response.set_etag(hashlib.sha256(compressed).hexdigest())
        return response

    @app.get("/sw.js")
    def service_worker():
        return send_from_directory(
            app.static_folder, "sw.js", mimetype="text/javascript"
        )

    @app.get("/offline")
    def offline():
        return render_template(
            "offline.html", frame=render_template("code/runtime.html")
        )

    @app.get("/api/offline")
    @require()
    def snapshot():
        return dict(
            **s.offline_data(g.user["id"]),
            lang=g.lang,
            labels={k: tr(k, g.lang) for k in OFFLINE_LABELS}
        )

    @app.get("/api/offline/session")
    @require()
    def sync_session():
        return dict(uid=g.user["id"], csrf=g.csrf)

    @app.post("/api/offline/sync")
    @require()
    def sync():
        uid = g.user["id"]
        d = request.get_json(silent=True)
        if not isinstance(d, dict) or d.get("uid") != uid:
            abort(403)
        if not isinstance(d.get("op"), str) or not re.fullmatch(
            "[a-f0-9]{32}", d["op"]
        ):
            raise Invalid()
        for value in d.values():
            if isinstance(value, str) and (
                "\0" in value or re.search(r"[\ud800-\udfff]", value)
            ):
                raise Invalid()
        op = hashlib.sha256((uid + ":" + d["op"]).encode()).hexdigest()[:32]
        if d.get("kind") == "code":
            if g.user["role"] != "student":
                abort(403)
            if not s.rate("submit:" + uid, 12):
                abort(429)
            if not isinstance(d.get("problem"), str):
                raise Invalid()
            p = s.problem_for(d.get("problem"))
            source = d.get("source")
            if (
                type(d.get("revision")) is not int
                or d.get("revision") != p["revision"]
                or not isinstance(source, str)
                or len(source) > 8000
            ):
                raise Invalid()
            # Same AST, result, enrollment and XP checks as a live submission.
            ticket = [
                uid,
                p["slug"],
                p["revision"],
                hashlib.sha256(source.encode("utf8", "replace")).hexdigest(),
                op,
            ]
            with s.tx() as t:
                if t.one(
                    "SELECT 1 FROM code_submissions WHERE uid=? AND id=?", (uid, op)
                ):
                    return dict(saved=True)
            return s.submit_code(uid, d, ticket, offline=True)
        if not all(isinstance(v, str) for v in d.values()):
            raise Invalid()
        return s.sync_study(uid, op, d)
