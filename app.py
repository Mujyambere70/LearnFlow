import os
import secrets
import re
import hmac
from pathlib import Path
from functools import wraps
from flask import Flask, render_template, request, redirect, g, session, abort
from markdown_it import MarkdownIt
from werkzeug.exceptions import HTTPException
import pyotp
import course_tools
import ecosystem_views
import learning_record
import flow_views
import judge_views
import study_views
import admin_views, lms_views, sso, world, demo_data
from store import Store
from core_store import ExpiredPassword
from db import Invalid, Missing
from i18n import LANGS, tr


def create_app(config=None):
    app = Flask(__name__)
    prod = bool(os.getenv("FLY_APP_NAME") or os.getenv("LEARNFLOW_PRODUCTION"))
    app.config.update(
        SECRET_KEY=os.getenv("SECRET_KEY"),
        DATABASE_URL=os.getenv("DATABASE_URL"),
        ORIGIN=os.getenv(
            "PUBLIC_URL",
            "https://michel-learnflow.fly.dev" if prod else "http://localhost:5000",
        ).rstrip("/"),
        SESSION_COOKIE_SECURE=prod,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE=(
            "None" if prod and all(sso.credentials("Apple")) else "Lax"
        ),
        MAX_CONTENT_LENGTH=32 * 1024 * 1024,
        MAX_FORM_MEMORY_SIZE=128000,
    )
    app.config.update(config or {})
    if prod and (
        not app.config["DATABASE_URL"] or len(app.config["SECRET_KEY"] or "") < 32
    ):
        raise RuntimeError("Set DATABASE_URL and SECRET_KEY")
    root = Path(app.instance_path)
    root.mkdir(exist_ok=True)
    if not app.secret_key:
        path = root / "secret"
        if not path.exists():
            with open(path, "x", opener=lambda p, f: os.open(p, f, 0o600)) as stream:
                stream.write(secrets.token_hex(32))
        app.secret_key = path.read_text()
    s = app.store = Store(app.config["DATABASE_URL"] or str(root / "learnflow.db"))
    s.protect(app.secret_key)
    if prod and not app.testing:
        s.setup_push(app.config["ORIGIN"])
    if os.getenv("LEARNFLOW_PYTHON_CATALOG") == "python-studio-1":
        s.install_python_track()
    md = MarkdownIt("commonmark", {"html": False}).disable(
        ["image", "link", "autolink"]
    )
    # CommonMark escapes raw HTML. External resource and link rules are disabled.
    app.jinja_env.filters["notes"] = md.render
    app.jinja_env.globals.update(
        langs=LANGS,
        t=lambda k: g.get("web", {}).get("overrides", {}).get(k, tr(k, g.lang)),
        date=lambda ts: world.date(ts, g.lang),
        progress=lambda d, n: world.progress(d, n, g.lang),
    )

    def require(*roles):
        def decorate(fn):
            @wraps(fn)
            def wrapped(*args, **kwargs):
                if not g.user:
                    return redirect("/login")
                if roles and g.user["role"] not in roles:
                    abort(403)
                return fn(*args, **kwargs)

            return wrapped

        return decorate

    @app.before_request
    def prepare():
        g.nonce = secrets.token_urlsafe(18)
        if request.endpoint == "health" or (
            request.endpoint == "static" and request.method in ("GET", "HEAD")
        ):
            return
        if request.endpoint in ("assistant", "study_minute", "notifications"):
            request.max_content_length = 16000
        if request.endpoint == "import_deck":
            request.max_content_length = 2_100_000
        if request.endpoint == "records":
            request.max_form_memory_size = 1100000
            request.max_content_length = 1200000
        if request.endpoint in ("analyze", "submit_code"):
            request.max_content_length = 64000
        if request.endpoint == "sync":
            request.max_content_length = 220000
        g.site = s.settings()
        languages = g.site["languages"].split(",")
        g.lang = session.get("lang")
        if g.lang not in languages:
            g.lang = request.accept_languages.best_match(languages) or languages[0]
        g.user = s.current(session["sid"]) if session.get("sid") else None
        if g.user and g.user["role"] == "manager":
            try:
                s.staff(g.user["id"], path="/admin/catalog")
                g.user["catalog_access"] = True
            except PermissionError:
                g.user["catalog_access"] = False
        if request.endpoint == "builder" and g.user and (
            g.user["role"] in ("owner", "instructor") or g.user.get("catalog_access")
        ):
            request.max_content_length = 70_000_000
            request.max_form_memory_size = 300_000
        if request.endpoint == "restore" and g.user and g.user["role"] == "owner":
            request.max_content_length = int(os.getenv("RESTORE_LIMIT_MB", "512")) * 1024**2
        g.csrf = session.setdefault("csrf", secrets.token_hex(32))
        if (
            request.method not in ("GET", "HEAD", "OPTIONS")
            and request.endpoint != "callback"
        ):
            if not hmac.compare_digest(
                (
                    request.headers.get("X-CSRF-Token", "")
                    if request.is_json
                    else request.form.get("csrf", "")
                ).encode(),
                g.csrf.encode(),
            ):
                if request.endpoint in ("auth", "start", "finish_provider", "login_code", "login_help", "activate_login"):
                    return render_template("public/connection_error.html", expired=True), 400
                abort(400)
        if not app.testing or app.config.get("TEST_LIMITS"):
            ip = request.remote_addr or ""
            if os.getenv("FLY_APP_NAME"):
                ip = request.headers.get("Fly-Client-IP", ip)
            if not s.rate(ip, 300):
                abort(429)
            if request.method == "POST" and not s.rate(
                ip + ":" + str(request.endpoint), 25
            ):
                abort(429)

        if g.user and g.user["reset_required"] and request.endpoint not in (
                "change_temporary", "logout", "language", "service_worker"):
            return redirect("/password/change", 303)

    @app.context_processor
    def context():
        g.web = s.website(g.lang, bool(g.user and g.user["role"] == "student"))
        if request.path.startswith("/admin") or request.endpoint in (
                "auth", "profile", "login_code", "login_help", "finish_provider", "connections",
                "start", "callback", "change_temporary", "activate_login"):
            g.web["overrides"] = {}
        return dict(
            web=g.web,
            problems=(
                s.problems()
                if request.endpoint == "builder" or (request.endpoint == "home" and request.args.get("q", "").strip())
                else {}
            ),
            csp_nonce=g.get("nonce"),
            user=g.get("user"),
            site=g.get("site"),
        )

    @app.after_request
    def secure(r):
        nonce = g.get("nonce", "")
        forms = "'self'"
        if request.endpoint in ("auth", "start", "connections"):
            forms += " https://accounts.google.com https://login.microsoftonline.com https://appleid.apple.com https://github.com https://oauth.yandex.com https://www.facebook.com"
        # The OCR worker and the isolated PyJudge frame use separate WASM policies.
        notebook = request.path == "/study/notes"
        worker = request.path in (
            "/static/vendor/lecture_worker.js",
            "/static/transcribe_worker.js",
            "/static/vendor/tess/worker.min.js",
        )
        wasm = " 'wasm-unsafe-eval'" if worker or notebook else ""
        r.headers.update(
            {
                "Content-Security-Policy": f"default-src 'self'; worker-src 'self'; script-src 'self' 'nonce-{nonce}'{wasm}; style-src 'self' 'nonce-{nonce}'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action {forms}",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "same-origin",
                "Permissions-Policy": (
                    "camera=(self), microphone=(self)"
                    if notebook
                    else "camera=(), microphone=()"
                ),
            }
        )
        if request.endpoint == "builder":
            r.headers["Content-Security-Policy"] += "; media-src 'self' blob:"
        if request.path.startswith("/static/speech-v1/"):
            r.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        if request.endpoint == "offline":
            r.headers["Content-Security-Policy"] = (
                f"default-src 'self'; script-src 'self' 'nonce-{nonce}' 'wasm-unsafe-eval'; "
                "worker-src 'self' blob:; frame-src 'self'; object-src 'none'; "
                "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
            )
        if request.endpoint == "runtime":
            r.headers["Content-Security-Policy"] = (
                f"default-src 'none'; script-src 'nonce-{nonce}' 'wasm-unsafe-eval'; worker-src blob:; connect-src 'none'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'; sandbox allow-scripts"
            )
        if (
            request.endpoint
            not in ("static", "offline", "service_worker", "runtime", "health")
            and r.mimetype == "text/html"
        ):
            if (
                g.get("user")
                and session.get("sid")
                and request.endpoint not in ("logout", "auth", "callback")
            ):
                r.set_cookie("lf_scope", g.user["id"], secure=prod, samesite="Strict")
            elif request.endpoint == "logout" or not session.get("sid"):
                r.delete_cookie("lf_scope", secure=prod, samesite="Strict")
        if request.endpoint != "static":
            r.headers["Cache-Control"] = "no-store"
        return r

    def error(e):
        code = (
            e.code
            if isinstance(e, HTTPException)
            else (
                403
                if isinstance(e, PermissionError)
                else 400 if isinstance(e, Invalid) else 404
            )
        )
        if not g.get("site"):
            return str(code), code
        return render_template("public/error.html", code=code), code

    for exc in (Invalid, PermissionError, Missing, HTTPException):
        app.register_error_handler(exc, error)

    def signin(sid, *, instructor_home=False):
        if not sid:
            abort(401)
        language = g.lang
        if session.get("sid"):
            s.logout(session["sid"])
        session.clear()
        session.update(sid=sid, lang=language)
        user = s.current(sid)
        if not user:
            abort(401)
        destination = "/"
        if user["reset_required"]:
            destination = "/password/change"
        elif user["role"] == "owner":
            destination = "/admin"
        elif instructor_home and user["role"] == "instructor":
            destination = "/builder"
        response = redirect(destination)
        response.set_cookie("lf_scope", user["id"], secure=prod, samesite="Strict")
        return response

    @app.get("/auth", strict_slashes=False)
    def auth_redirect():
        return redirect("/login")

    @app.route("/login", methods=["GET", "POST"])
    @app.route("/register", methods=["GET", "POST"])
    def auth():
        register = request.path == "/register"
        if request.method == "GET" and g.user:
            return render_template("public/signed_in.html")
        if request.method == "POST":
            if register:
                try:
                    s.register(request.form)
                except Invalid:
                    return render_template("public/auth.html", register=True,
                                           invalid=True), 400
                if request.form.get("next") == "connections":
                    response = signin(s.authenticate(request.form["email"], request.form["password"]))
                    response.location = "/connections"
                    return response
                return redirect("/login")
            if not g.user:
                session.pop("sid", None)
            cancel_proof("challenge")
            try:
                sid, challenge = s.password_login(
                    request.form.get("email", ""), request.form.get("password", ""),
                    request.form.get("code", ""), session.get("sid", ""))
            except ExpiredPassword:
                return render_template("public/auth.html", register=False, expired_password=True), 401
            if challenge:
                session["challenge"] = challenge
                return redirect("/login/code", 303)
            if not sid:
                return render_template("public/auth.html", register=False, login_error=True), 401
            return signin(sid)
        return render_template("public/auth.html", register=register)

    @app.route("/login/activate", methods=["GET","POST"])
    def activate_login():
        if g.user:
            return render_template("public/signed_in.html")
        if request.method == "POST":
            try:
                result = s.activate_password(request.form)
            except ExpiredPassword:
                return render_template("public/temporary.html", activation=True, expired=True), 401
            except Invalid:
                return render_template("public/temporary.html", activation=True, invalid=True), 400
            if not result:
                return render_template("public/temporary.html", activation=True, login_error=True), 401
            return signin(result, instructor_home=True)
        return render_template("public/temporary.html", activation=True)

    @app.route("/login/help", methods=["GET","POST"])
    def login_help():
        if request.method == "POST":
            s.request_login_help(request.form.get("identifier",""))
            return redirect("/login/help?requested=1", 303)
        return render_template("public/login_help.html", requested=request.args.get("requested")=="1")

    def cancel_proof(name):
        token = session.pop(name, None)
        if token:
            with s.tx(True) as t:
                t.run("DELETE FROM login_proofs WHERE id=?", (token,))

    @app.route("/login/code", methods=["GET","POST"])
    def login_code():
        token = session.get("challenge", "")
        sid = session.get("sid", "")
        proof = s.pending_login(token, sid)
        if not proof or proof["purpose"] != "password_otp" or (sid and not g.user):
            session.pop("challenge", None)
            return render_template("public/connection_error.html", expired=True), 400
        if request.method == "POST":
            if request.form.get("proof") != token:
                return render_template("public/connection_error.html", expired=True), 400
            if request.form.get("action") == "cancel":
                cancel_proof("challenge")
                return redirect("/login", 303)
            try:
                result = s.finish_password(token, sid, request.form.get("code",""))
            except Invalid:
                session.pop("challenge", None)
                return render_template("public/connection_error.html", expired=True), 400
            if result:
                return signin(result)
            return render_template("public/login_code.html", invalid=True), 401
        return render_template("public/login_code.html")

    @app.route("/password/change", methods=["GET","POST"])
    @require()
    def change_temporary():
        if not g.user["reset_required"]:
            return redirect("/connections")
        if request.method == "POST":
            if not s.rate("change-temp:"+g.user["id"],5):
                abort(429)
            try:
                return signin(s.replace_temporary(session["sid"], request.form))
            except Invalid:
                return render_template("public/temporary.html", invalid=True),400
        return render_template("public/temporary.html")

    @app.post("/logout")
    def logout():
        cancel_proof("pending_login")
        cancel_proof("challenge")
        s.logout(session.get("sid", ""))
        session.clear()
        if request.form.get("action") == "switch":
            session["lang"] = g.lang
            return redirect("/login", 303)
        return redirect("/")

    @app.post("/language")
    def language():
        if request.form.get("lang") in g.site["languages"].split(","):
            session["lang"] = request.form["lang"]
        page = request.form.get("return_to")
        if page in ("/login", "/register", "/login/activate", "/login/help", "/login/code", "/auth/finish", "/connections") or re.fullmatch(
                r"/(?:learning|results|planner|analytics|paths|notifications|profile|achievements|portfolio|cohorts|admin"
                r"|study(?:/(?:notes|practice|cards|writing|gpa|revision/[a-f0-9]{32}))?"
                r"|builder(?:/[a-f0-9]{32}(?:/checks)?)?|lesson/[a-f0-9]{32}"
                r"|course/[a-f0-9]{32}(?:/results)?|code(?:/(?!runtime$)[a-z][a-z0-9-]{0,47})?)", page or ""):
            if page.startswith("/study/revision/"):
                index = request.form.get("page", 0, type=int)
                if 0 < index <= 100000:
                    return redirect(f"{page}?page={index}")
            return redirect(page)
        return redirect("/")

    @app.route("/profile", methods=["GET", "POST"])
    @require()
    def profile():
        if g.user["role"] in ("owner", "manager"):
            if request.method == "POST":
                abort(403)
            return redirect("/admin/my-profile")
        if request.method == "POST":
            s.profile(g.user, request.form, session.get("seed"))
            if request.form.get("action") == "otp":
                session.clear()
                return redirect("/login")
            return redirect("/profile")
        if not g.user["secured"]:
            session.setdefault("seed", pyotp.random_base32())
        return render_template("public/profile.html", details=s.learner_details(g.user["id"]))

    @app.get("/healthz")
    def health():
        with s.tx() as t:
            t.one("SELECT 1 AS healthy")
        result = {"ok": True, "version": "1.5.1"}
        revision = admin_views.deployed_revision()
        if revision:
            return result, 200, {"X-LearnFlow-Revision": revision, "Cache-Control": "no-store"}
        return result

    @app.cli.command("seed")
    def seed():
        if prod:
            raise RuntimeError("Local demo only")
        demo_data.seed(s, os.environ["DEMO_PASSWORD"], roadmaps=True)

    @app.cli.command("create-admin")
    def create_admin():
        import click

        s.register(
            dict(
                name=click.prompt("Name"),
                email=click.prompt("Email"),
                password=click.prompt(
                    "Password", hide_input=True, confirmation_prompt=True
                ),
            ),
            "manager",
        )
        click.echo("Manager created. Use designate-owner for the initial Owner.")

    @app.cli.command("designate-owner")
    def designate_owner():
        import click

        email = click.prompt("Exact email of active local account")
        click.confirm("Designate " + email + " as initial Owner?", abort=True)
        try:
            s.designate(email)
        except (Invalid, Missing):
            raise click.ClickException("Owner exists or account unavailable.") from None
        click.echo("Owner designated. Sign in again.")

    ecosystem_views.setup(app, s, require)
    learning_record.setup(app, s, require)
    flow_views.setup(app, s, require)
    judge_views.setup(app, s, require)
    study_views.setup(app, s, require)
    course_tools.setup(app, s, require)
    lms_views.setup(app, s, require)
    admin_views.setup(app, s, require)
    sso.setup(app, s, signin)
    return app
