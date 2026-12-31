"""Exercise the browser and Authlib with a loopback-only fake OAuth provider."""
import logging
import os
from pathlib import Path
import secrets
import sys
import tempfile
import threading
from urllib.parse import urlencode
from unittest.mock import patch

from flask import redirect, request
from playwright.sync_api import sync_playwright, expect
from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app
from sso import OAUTH


def check(folder):
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    app_cfg = dict(TESTING=True, DATABASE_URL=folder+"/qa",SECRET_KEY=secrets.token_hex(32))
    provider = OAUTH.copy()
    # Reserve the actual loopback port before building the OAuth client.
    server = make_server("127.0.0.1", 0, None, threaded=True)
    base = f"http://127.0.0.1:{server.server_port}"
    provider["GitHub"] = (base+"/consent", base+"/exchange/", base+"/account", "read:user")
    with patch.dict(OAUTH, provider), patch.dict(os.environ, {
            "GITHUB_CLIENT_ID":"local-test", "GITHUB_CLIENT_SECRET":secrets.token_hex(20)}):
        app = create_app(dict(app_cfg, ORIGIN=base))
        server.app = app
        password = secrets.token_urlsafe(24)
        email = "reader@example.org"
        owner = "owner@example.org"
        app.store.register(dict(email=owner,name="Owner",password=secrets.token_urlsafe(20)), "manager")
        app.store.designate(owner)
        access = secrets.token_hex(20)

        @app.get("/consent")
        def consent():
            assert request.args["redirect_uri"] == base+"/auth/GitHub/callback"
            return redirect("/auth/GitHub/callback?"+urlencode(dict(state=request.args["state"], code="local")))

        # The token service is separate from application CSRF and browser sessions.
        from flask import Flask
        from werkzeug.middleware.dispatcher import DispatcherMiddleware
        api = Flask("test_provider")
        server.app = DispatcherMiddleware(app, {"/exchange":api})

        @api.post("/")
        def exchange():
            assert request.form["code"] == "local"
            return dict(access_token=access, token_type="Bearer")

        @app.get("/account")
        def account():
            assert request.headers.get("Authorization") == "Bearer "+access
            return dict(id=909, name="Reader", email=owner)

        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
                page = browser.new_page(viewport=dict(width=390,height=844),color_scheme="dark",locale="en")
                page.set_default_timeout(9000)
                page.goto(base+"/register")
                for name, value in (("name","Reader"), ("email",email), ("password",password), ("confirm",password)):
                    page.fill(f"main input[name={name}]",value)
                page.locator("main button[value=connections]").click()
                expect(page).to_have_url(base+"/connections")
                page.locator('main form[action="/auth/GitHub"] button:visible').click()
                expect(page).to_have_url(base+"/auth/finish")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.fill("main input[name=password]",password)
                page.get_by_role("button", name="Connect and sign in").click()
                expect(page).to_have_url(base+"/connections")
                expect(page.get_by_text("Connected",exact=True)).to_be_visible()
                page.locator('form[action="/logout"] button').click()
                page.goto(base+"/login")
                page.locator('main form[action="/auth/GitHub"] button:visible').click()
                expect(page).to_have_url(base+"/")
                page.goto(base+"/profile")
                expect(page.locator("main")).to_contain_text(email)
                assert page.goto(base+"/admin/team").status == 403
                browser.close()
                print("Local OAuth callback, email link, repeat sign-in and role isolation passed at 390px.")
        finally:
            server.shutdown()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        check(folder)
