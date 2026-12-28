"""Keyboard, reading order and mobile reflow on an isolated local instance."""
import logging
import os
import secrets
import sys
import tempfile
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app
from i18n import LANGS, tr


def check(engine, base):
    options = {}
    if engine.name == "chromium" and os.getenv("CHROMIUM"):
        options["executable_path"] = os.environ["CHROMIUM"]
    browser = engine.launch(**options)
    try:
        for lang in LANGS:
            p = browser.new_page(locale=lang, viewport=dict(width=390, height=844))
            p.set_default_timeout(7000)
            p.goto(base + "/register")
            expect(p.locator("html")).to_have_attribute("lang", lang)
            expect(p.locator("html")).to_have_attribute("dir", "rtl" if lang=="ar" else "ltr")
            p.locator("main input[name=name]").focus()
            for field in ("email", "phone", "bio", "password", "confirm"):
                p.keyboard.press("Tab")
                expect(p.locator(f"main [name={field}]")).to_be_focused()
            for field, value in (("name","Test"), ("email","qa@example.org"),
                                 ("password",secrets.token_urlsafe(16)), ("confirm",secrets.token_urlsafe(16))):
                p.fill(f"main input[name={field}]",value)
            with p.expect_navigation():
                p.keyboard.press("Enter")
            expect(p.get_by_role("alert")).to_have_text(tr("Passwords do not match.",lang))
            expect(p.locator("main input[name=password]")).to_have_value("")
            for width in (320,390):
                p.set_viewport_size(dict(width=width,height=800))
                if p.evaluate("document.documentElement.scrollWidth > innerWidth"):
                    raise RuntimeError(f"Horizontal overflow in {lang} at {width}")
            p.close()
        print(engine.name, browser.version, "registration, keyboard, errors and reflow", len(LANGS), "languages")
    finally:
        browser.close()


if __name__ == "__main__":
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        app = create_app(dict(TESTING=True, DATABASE_URL=folder+"/qa",SECRET_KEY=secrets.token_hex(32)))
        server = make_server("127.0.0.1",0,app,threaded=True)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            for name in sys.argv[1:] or ["chromium"]:
                check(getattr(pw, name), "http://127.0.0.1:"+str(server.server_port))
        finally:
            server.shutdown()
