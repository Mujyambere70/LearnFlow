"""Browser privacy smoke test. All requests stay on the temporary local site."""

import logging
import os
from pathlib import Path
import secrets
import sys
import tempfile
import threading
from playwright.sync_api import sync_playwright, expect
from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app


def check(folder):
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    app = create_app(
        dict(DATABASE_URL=folder + "/qa.db", SECRET_KEY=secrets.token_hex(32))
    )
    pwd = secrets.token_urlsafe(18)
    uid = app.store.register(
        dict(email="student@example.org", name="A student", password=pwd)
    )
    app.store.save_note(uid, dict(title="Optics", body="A prism splits light."))
    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:" + str(server.server_port)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
            p = browser.new_page(
                viewport={"width": 390, "height": 844}, color_scheme="dark"
            )
            p.goto(base + "/login")
            p.fill("[name=email]", "student@example.org")
            p.fill("[name=password]", pwd)
            with p.expect_navigation():
                p.click("main button")
            p.locator("#ask-open").focus()
            p.keyboard.press("Enter")
            expect(p.locator("#ask-flow")).to_be_visible()
            p.fill("#ask-form [name=question]", "optics")
            p.click("#ask-form button")
            expect(p.locator("#answers")).to_contain_text("prism splits light")
            p.keyboard.press("Escape")
            expect(p.locator("#ask-open")).to_be_focused()
            p.goto(base + "/portfolio")
            p.fill("input[name=headline]", "Python student")
            with p.expect_navigation():
                p.get_by_text("Save privately", exact=True).click()
            with p.expect_navigation():
                p.get_by_text("Publish public link", exact=True).click()
            url = base + p.locator('a[href^="/p/"]').get_attribute("href")
            guest = browser.new_page()
            assert guest.goto(url).status == 200
            assert "Python student" in guest.inner_text("main")
            with p.expect_navigation():
                p.get_by_text("Revoke public sharing", exact=True).click()
            assert guest.reload().status == 404
            p.goto(base + "/notifications")
            p.check("input[value=inapp]")
            with p.expect_navigation():
                p.click("#channels button")
            assert p.is_checked("input[value=inapp]")
            expect(p.locator("#channels [role=status]").first).to_have_text("Saved")
            with app.store.tx(True) as t:
                t.run("""INSERT INTO outbox(id,uid,channel,event,body,state,attempts,available,created)
                    VALUES('sample',?,'inapp','cards:123','Test reminder','sent',1,0,0)""",(uid,))
            p.goto(base + "/notifications?unread=1")
            expect(p.locator("#inbox")).to_contain_text("Test reminder")
            with p.expect_navigation():
                p.get_by_role("button", name="Mark as read", exact=True).click()
            expect(p.locator("#inbox")).not_to_contain_text("Test reminder")
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
            print(
                "Local assistant, publication and anonymous revocation, in-app preference passed at 390px."
            )
            browser.close()
    finally:
        server.shutdown()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        check(folder)
