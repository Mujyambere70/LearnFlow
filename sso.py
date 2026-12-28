"""Only operators can set OAuth endpoints and credentials. Never link accounts by email."""

import os
import time
from authlib.integrations.flask_client import OAuth
from authlib.integrations.base_client.errors import OAuthError
from requests.exceptions import RequestException
from flask import abort, request, session, redirect
from db import Invalid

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


def setup(app, store, signin):
    oauth = OAuth(app)
    enabled = {}
    for name in [*OIDC, *OAUTH]:
        prefix = name.upper()
        client = os.getenv(prefix + "_CLIENT_ID")
        secret = os.getenv(prefix + "_CLIENT_SECRET")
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
        opts["client_kwargs"].update(token_endpoint_auth_method=AUTH_METHOD)
        enabled[name] = oauth.register(
            name, client_id=client, client_secret=secret, **opts
        )
    app.jinja_env.globals["providers"] = list(enabled)

    @app.post("/auth/<name>")
    def start(name):
        if name not in enabled:
            abort(404)
        return enabled[name].authorize_redirect(
            app.config["ORIGIN"] + "/auth/" + name + "/callback",
            **({"response_mode": "form_post"} if name == "Apple" else {})
        )

    @app.route("/auth/<name>/callback", methods=["GET", "POST"])
    def callback(name):
        if name not in enabled:
            abort(404)
        if (request.method == "POST" and name != "Apple") or not request.values.get(
            "state"
        ):
            abort(400)
        try:
            client = enabled[name]
            token = client.authorize_access_token()
            if name in OIDC:
                profile = token["userinfo"]
                subject = profile["sub"]
            else:
                resp = client.get(OAUTH[name][2], token=token, timeout=10)
                resp.raise_for_status()
                profile = resp.json()
                subject = profile["id"]
            if not subject:
                raise Invalid()
        except (OAuthError, RequestException, ValueError, KeyError):
            abort(400)
        uid = store.identity(
            name, str(subject), profile.get("name") or profile.get("login") or name
        )
        sid = store.authenticate(identity=uid)
        if sid == "challenge":
            session["challenge"] = [uid, time.time() + 180]
            return redirect("/login")
        response = signin(sid)
        if not store.learner_details(uid):
            response.location = "/profile"
        return response
