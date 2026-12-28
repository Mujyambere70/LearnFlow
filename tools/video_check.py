"""Exercise real local speech recognition, caption editing and playback."""

import logging
import os
from pathlib import Path
import secrets
import sys
import tempfile
import threading
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app
from demo_data import seed


def check(folder):
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    app = create_app(
        dict(DATABASE_URL=folder + "/qa.db", SECRET_KEY=secrets.token_hex(32))
    )
    pwd = secrets.token_urlsafe(18)
    seed(app.store, pwd)
    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:" + str(server.server_port)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))

            def signin(email):
                p = browser.new_page(
                    viewport={"width": 390, "height": 844}, color_scheme="dark"
                )
                p.goto(base + "/login")
                p.fill("[name=email]", email)
                p.fill("[name=password]", pwd)
                with p.expect_navigation():
                    p.click("main button")
                assert p.url == base + "/"
                return p

            owner = signin("admin@learnflow.demo")
            cid = app.store.catalog()[0][0]["id"]
            lid = app.store.detail(cid, None)["lessons"][0]["id"]
            owner.on("pageerror", lambda e: print(e))
            owner.goto(f"{base}/builder/{cid}#lesson-{lid}")
            form = owner.locator(f"#lesson-{lid} form")
            form.locator("[name=speech_language]").select_option("en")
            form.locator("[name=video]").set_input_files("static/lessons/variables.mp4")
            assert owner.evaluate("document.documentElement.scrollWidth <= innerWidth")
            form.locator("[role=status]").filter(has_text="Review the transcript").wait_for(timeout=150000)
            field = form.locator("[name=transcript]")
            text = field.input_value()
            assert "minutes" in text.lower(), text
            print("Generated", len(text.splitlines()), "cues")
            field.fill(text.replace("studies sessions", "study sessions"))
            with owner.expect_navigation():
                form.locator("[name=publish]").click()
            student = signin("student@learnflow.demo")
            student.goto(f"{base}/course/{cid}")
            with student.expect_navigation():
                student.get_by_role("button", name="Enroll", exact=True).click()
            student.goto(f"{base}/lesson/{lid}")
            student.wait_for_function("document.querySelector('track')?.readyState === 2")
            student.locator("details:has(.speech-text) summary").click()
            assert "minutes" in student.locator(".speech-text").inner_text().lower()
            assert student.evaluate("document.documentElement.scrollWidth <= innerWidth")
            print("Video, caption track and transcript passed at 390px")
            browser.close()
    finally:
        server.shutdown()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        check(temp)
