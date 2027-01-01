"""Verify staff workflows in Chromium with the normal Content Security Policy."""

import logging
import os
from pathlib import Path
import secrets
import sys
import tempfile
import threading
from unittest.mock import patch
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
    uid = app.store.register(
        dict(email="editor@example.org", name="Content editor", password=pwd), "manager"
    )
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
                assert p.url == base + ("/admin" if email=="admin@learnflow.demo" else "/")
                return p

            owner = signin("admin@learnflow.demo")
            with patch.dict(os.environ, LEARNFLOW_DEPLOY_SHA="a"*40):
                owner.goto(base + "/admin")
                owner.locator('a[href="#release"]').click()
                commit = owner.locator('#release a[translate="no"]')
                assert commit.inner_text() == "a"*12
                assert commit.get_attribute("href").endswith("/commit/"+"a"*40)
                assert owner.evaluate("document.documentElement.scrollWidth <= innerWidth")
            owner.goto(base + "/admin/team")
            owner.fill("#member-filter input","student@learnflow.demo")
            assert owner.locator("[data-member]:visible").count() == 1
            owner.locator("[data-member]:visible > summary").click()
            with owner.expect_navigation():
                owner.get_by_role("link",name="Edit personal details").click()
            owner.fill('input[name=full_name]',"Updated student")
            owner.fill('textarea[name=bio]',"New learning goals")
            owner.fill('input[name=current_password]',pwd)
            with owner.expect_navigation():
                owner.get_by_role("button",name="Save member details").click()
            assert owner.input_value("input[name=full_name]") == "Updated student"
            assert owner.evaluate("document.documentElement.scrollWidth <= innerWidth")
            student = signin("student@learnflow.demo")
            student.goto(base + "/profile")
            assert student.input_value("textarea[name=bio]") == "New learning goals"
            student.close()
            owner.get_by_role("link",name="Manage sign-in").click()
            owner.get_by_text("Set a temporary password",exact=True).click()
            reset = owner.locator("form").filter(has=owner.locator("[name=new_password]"))
            temp = secrets.token_urlsafe(18)
            reset.locator("[name=new_password]").fill(temp)
            reset.locator("[name=confirm]").fill(temp)
            reset.locator("[name=confirm_action]").check()
            reset.locator("[name=current_password]").fill(pwd)
            with owner.expect_navigation():
                reset.get_by_role("button").click()
            assert "Temporary password expires" in owner.locator("main").inner_text()
            assert owner.evaluate("document.documentElement.scrollWidth <= innerWidth")
            student = browser.new_page(viewport={"width":390,"height":844})
            student.goto(base+"/login")
            student.fill("[name=email]","student@learnflow.demo")
            student.fill("[name=password]",temp)
            with student.expect_navigation():
                student.click("main button")
            assert student.url == base+"/password/change"
            new = secrets.token_urlsafe(18)
            student.fill("[name=password]",temp)
            student.fill("[name=new_password]",new)
            student.fill("[name=confirm]",new)
            with student.expect_navigation():
                student.click("main button")
            assert student.url == base+"/"
            owner.goto(base+"/admin/team?status=active")
            owner.select_option("#member-filter select","student")
            owner.fill("#member-filter input","student@learnflow.demo")
            owner.locator("[data-member]:visible > summary").click()
            owner.get_by_role("link",name="Disable member").click()

            def change_status(label):
                owner.check("[name=confirm_action]")
                owner.fill("[name=current_password]",pwd)
                with owner.expect_navigation():
                    owner.get_by_role("button",name=label,exact=True).click()
                assert owner.evaluate("document.documentElement.scrollWidth <= innerWidth")

            change_status("Disable member")
            assert owner.get_by_role("button",name="Enable member").is_visible()
            student.goto(base+"/connections")
            assert student.url == base+"/login"
            owner.goto(base+"/admin/team?status=disabled")
            owner.locator("[data-member]:visible > summary").click()
            owner.get_by_role("link",name="Enable member").click()
            change_status("Enable member")
            assert owner.get_by_role("button",name="Disable member").is_visible()
            student.fill("[name=email]","student@learnflow.demo")
            student.fill("[name=password]",new)
            with student.expect_navigation():
                student.click("main button")
            assert student.url == base+"/"
            student.close()
            print("Status filters, disable, session revocation, enable and fresh login passed at 390px.")
            print("Owner password reset and mandatory replacement passed at 390px.")
            owner.goto(base + "/admin/team")
            owner.fill("#member-filter input","instructor@learnflow.demo")
            owner.locator("[data-member]:visible > summary").click()
            owner.get_by_role("link",name="Manage sign-in").click()
            owner.get_by_text("Set a temporary password",exact=True).click()
            reset = owner.locator("form").filter(has=owner.locator("[name=new_password]"))
            temporary = secrets.token_urlsafe(18)
            reset.locator("[name=new_password]").fill(temporary)
            reset.locator("[name=confirm]").fill(temporary)
            reset.locator("[name=confirm_action]").check()
            reset.locator("[name=current_password]").fill(pwd)
            with owner.expect_navigation():
                reset.get_by_role("button").click()
            assert "/login/activate" in owner.locator("main").inner_text()
            instructor = browser.new_page(viewport={"width":390,"height":844},locale="en")
            instructor.goto(base + "/login")
            instructor.get_by_role("link",name="Sign in with a temporary password").click()
            assert instructor.evaluate("document.documentElement.scrollWidth <= innerWidth")
            replacement = secrets.token_urlsafe(18)
            instructor.fill("[name=email]","instructor@learnflow.demo")
            instructor.fill("[name=password]",temporary)
            instructor.fill("[name=new_password]",replacement)
            instructor.fill("[name=confirm]",replacement)
            with instructor.expect_navigation():
                instructor.click("main button")
            assert instructor.url == base+"/builder"
            assert instructor.goto(base+"/admin/team").status == 403
            instructor.close()
            print("Instructor temporary activation, Builder access and role isolation passed at 390px.")
            print("Owner search, member edits and learner profile passed at 390px.")
            owner.goto(base + "/admin/abilities")
            owner.check('input[value="cms.manage"]')
            f = owner.locator("#manager-" + uid)
            f.locator("input[name=current_password]").fill(pwd)
            with owner.expect_navigation():
                f.locator("button").click()
            assert owner.is_checked('input[value="cms.manage"]')
            editor = signin("editor@example.org")
            editor.goto(base + "/admin")
            assert editor.locator("#release").count() == 0
            assert editor.goto(base + "/admin/team").status == 403
            assert editor.goto(base + "/admin/cms").status == 200
            for title in ("First public headline", "Revised headline"):
                editor.fill("main input[name=title]", title)
                editor.fill("main textarea[name=body]", "Practice today.")
                with editor.expect_navigation():
                    editor.get_by_text("Save draft", exact=True).click()
                with editor.expect_navigation():
                    editor.locator('button[value="publish"]').click()
                owner.goto(base + "/")
                assert owner.locator("main h1").inner_text() == title
            with editor.expect_navigation():
                editor.locator('button[value="rollback"]').click()
            owner.reload()
            assert owner.locator("main h1").inner_text() == "First public headline"
            print(
                "Owner grant, Manager isolation, two CMS publications and one-click rollback passed at 390px."
            )
            browser.close()
    finally:
        server.shutdown()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        check(folder)
