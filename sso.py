"""Only operators can set OAuth endpoints and credentials. Never link accounts by email."""

import os
import requests
from account_links import ActivationRequired, ConnectionConflict
from authlib.integrations.flask_client import OAuth
from authlib.common.errors import AuthlibBaseError
from requests.exceptions import RequestException
from flask import abort, request, session, redirect, render_template, g
from db import Invalid, key, now

AUTH_METHOD = "client_secret_post"
OIDC = {
    "Google": "https://accounts.google.com/.well-known/openid-configuration",
    "Microsoft": "https://login.microsoftonline.com/"
    + os.getenv("MICROSOFT_TENANT", "9188040d-6c67-4c5b-b112-36a304b66dad")
    + "/v2.0/.well-known/openid-configuration",
    "Apple": "https://appleid.apple.com/.well-known/openid-configuration",
}
OAUTH = {
    "GitHub": (
        "https://github.com/login/oauth/authorize",
        "https://github.com/login/oauth/access_token",
        "https://api.github.com/user",
        "read:user",
    ),
    "Yandex": (
        "https://oauth.yandex.com/authorize",
        "https://oauth.yandex.com/token",
        "https://login.yandex.ru/info?format=json",
        "login:info",
    ),
    "Facebook": (
        "https://www.facebook.com/v23.0/dialog/oauth",
        "https://graph.facebook.com/v23.0/oauth/access_token",
        "https://graph.facebook.com/v23.0/me?fields=id,name",
        "public_profile",
    ),
}


def credentials(name):
    prefix = name.upper()
    return tuple(os.getenv(prefix+suffix, "").strip() for suffix in ("_CLIENT_ID","_CLIENT_SECRET"))


def setup(app, store, signin):
    oauth = OAuth(app)
    enabled = {}
    settings = []
    app.extensions["sign_in_settings"] = settings
    for name in [*OIDC, *OAUTH]:
        client, secret = credentials(name)
        missing = [name.upper()+suffix for suffix, value in
                   (("_CLIENT_ID",client),("_CLIENT_SECRET",secret)) if not value]
        settings.append(dict(name=name,missing=missing,
                             callback=app.config["ORIGIN"] + "/auth/" + name + "/callback"))
        if not (client and secret):
            continue
        if name in OIDC:
            opts = dict(
                server_metadata_url=OIDC[name],
                client_kwargs={
                    "scope": "openid" if name == "Apple" else "openid profile email",
                },
            )
        else:
            auth, token, profile, scope = OAUTH[name]
            opts = dict(
                authorize_url=auth,
                access_token_url=token,
                client_kwargs={
                    "scope": scope,
                },
            )
        # Authlib client authentication method. Actual credentials come from the environment.
        opts["client_kwargs"].update(token_endpoint_auth_method=AUTH_METHOD, default_timeout=10)
        enabled[name] = oauth.register(
            name, client_id=client, client_secret=secret, **opts
        )
    app.jinja_env.globals["providers"] = list(enabled)

    def retry(reason, status=400):
        return render_template("public/connection_error.html", reason=reason), status

    def pending_starts():
        current = session.get("oauth_start")
        previous = session.get("oauth_previous", [])
        attempts = ([current] if current else []) + previous
        return [a for a in attempts if a[2] == session.get("sid", "") and a[3] > now()]

    @app.post("/auth/<name>")
    def start(name):
        if name not in enabled:
            abort(404)
        if g.user and request.form.get("action") != "connect":
            return redirect("/connections")
        if not g.user:
            session.pop("sid", None)
        state = key()
        options = {}
        if name in ("Google", "GitHub", "Microsoft"):
            options["prompt"] = "select_account"
        if name == "Apple":
            options["response_mode"] = "form_post"
        try:
            response = enabled[name].authorize_redirect(
                app.config["ORIGIN"] + "/auth/" + name + "/callback",
                state=state, **options)
        except (AuthlibBaseError, RequestException, ValueError, KeyError, TypeError):
            return retry("unavailable", 503)
        # A second tab or a double tap must not invalidate the first redirect.
        session["oauth_previous"] = pending_starts()[:2]
        session["oauth_start"] = [name, state, session.get("sid", ""), now()+600,
                                  not g.user and request.form.get("action")=="original"]
        return response

    @app.route("/auth/<name>/callback", methods=["GET", "POST"])
    def callback(name):
        if name not in enabled:
            abort(404)
        if request.method == "POST" and name != "Apple":
            return retry("expired")
        params = request.form if request.method == "POST" else request.args
        attempts = pending_starts()
        start_data = next((a for a in attempts if a[:2] == [name, params.get("state")]), None)
        if not start_data or len(params.getlist("state")) != 1:
            return retry("expired")
        attempts.remove(start_data)
        session.pop("oauth_start", None)
        session["oauth_previous"] = attempts
        if params.get("error") or not params.get("code") or len(params.getlist("code")) != 1:
            return retry("cancelled")
        try:
            client = enabled[name]
            token = client.authorize_access_token()
            if name in OIDC:
                profile = token["userinfo"]
                subject = profile["sub"]
            else:
                if name == "Yandex":
                    # Yandex ID requires the OAuth authorization scheme.
                    resp = requests.get(OAUTH[name][2],
                                        headers={"Authorization":"OAuth " + token["access_token"]},
                                        timeout=10, allow_redirects=False)
                else:
                    resp = client.get(OAUTH[name][2], token=token, timeout=10, allow_redirects=False)
                if resp.is_redirect is True:
                    raise Invalid()
                resp.raise_for_status()
                profile = resp.json()
                subject = profile["id"]
            if (not subject or not isinstance(subject, (str, int)) or isinstance(subject, bool)
                    or len(str(subject)) > 512 or "\0" in str(subject)):
                raise Invalid()
            display = str(profile.get("name") or profile.get("display_name") or profile.get("login") or name)[:64].replace("\0", "")
        except RequestException:
            return retry("unavailable", 503)
        except (AuthlibBaseError, ValueError, KeyError, TypeError, AttributeError):
            return retry("cancelled")
        try:
            email = profile.get("email")
            verified_email = email.strip().casefold() if (
                name in OIDC and profile.get("email_verified") is True
                and isinstance(email,str) and len(email)<=254 and "\0" not in email
            ) else ""
            sid, pending = store.provider_login(name, str(subject), display, start_data[2],
                                                verified_email, len(start_data)>4 and start_data[4])
        except ActivationRequired:
            session.pop("pending_login", None)
            return redirect("/login/activate", 303)
        except PermissionError:
            return retry("restricted", 403)
        except ConnectionConflict:
            return render_template("public/connection_error.html", conflict=True), 409
        if pending:
            session["pending_login"] = pending
            return redirect("/auth/finish")
        return signin(sid)

    @app.route("/auth/finish", methods=["GET", "POST"])
    def finish_provider():
        token = session.get("pending_login", "")
        sid = session.get("sid", "")
        proof = store.pending_login(token, sid)
        if not proof or proof["provider"] not in enabled or (sid and not g.user):
            return retry("expired")
        if request.method == "GET":
            return render_template("public/connect.html", **proof)
        if request.form.get("proof") != token:
            return retry("expired")
        try:
            result = store.finish_login(token, sid, request.form)
        except PermissionError:
            return retry("restricted", 403)
        except ConnectionConflict:
            return render_template("public/connection_error.html", conflict=True), 409
        except Invalid:
            result = None
        if not result:
            return render_template("public/connect.html", invalid=True, **proof), 400
        session.pop("pending_login", None)
        if result == "cancel":
            return redirect("/connections" if g.user else "/login")
        response = signin(result)
        if response.location == "/" and (sid or request.form.get("action") == "new"):
            response.location = "/connections"
        return response

    @app.route("/connections", methods=["GET", "POST"])
    def connections():
        if not g.user:
            return redirect("/login")
        if request.method == "POST":
            try:
                result = store.manage_login(session["sid"], request.form)
            except Invalid:
                result = None
            if result:
                response = signin(result)
                response.location = "/connections"
                return response
        return render_template("public/connections.html", invalid=request.method == "POST",
                               **store.sign_in_methods(g.user["id"])), 400 if request.method == "POST" else 200
