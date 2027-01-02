"""Browser privacy smoke test. All requests stay on the temporary local site."""

import logging
from datetime import datetime, timezone
import os
from pathlib import Path
import secrets
import sys
import tempfile
import threading
from zipfile import ZipFile
from playwright.sync_api import sync_playwright, expect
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
    course = app.store.catalog(q="Programming")[0][0]["id"]
    lesson = app.store.detail(course, None)["lessons"][0]
    with app.store.tx(True) as t:
        t.run("INSERT INTO files VALUES(?,?,?,?)", (lesson["id"], "assessment", "text/plain",
              "First|option A|option B|option C"))
    uid = app.store.register(
        dict(email="student@example.org", name="A student", password=pwd)
    )
    note_id = app.store.save_note(uid, dict(title="Optics", body="A prism splits light."))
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
            p.goto(base + "/course/" + course)
            with p.expect_navigation():
                p.get_by_role("button", name="Enroll", exact=True).click()
            with p.expect_navigation():
                p.locator('a[href="/study/revision/'+course+'"]').click()
            for lang in ("ru", "fr", "es", "ar", "zh", "en"):
                p.select_option(".locale select", lang)
                with p.expect_navigation():
                    p.click(".locale button")
                expect(p.locator("html")).to_have_attribute("lang", lang)
                assert p.url.endswith("/study/revision/"+course)
                assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
            p.select_option("main [name=answer0]", "option B")
            with p.expect_navigation():
                p.locator("main form button").click()
            expect(p.locator("#study-result")).to_be_focused()
            expect(p.locator("#study-result")).to_contain_text("0 / 1")
            p.select_option("main [name=answer0]", "option A")
            with p.expect_navigation():
                p.locator("main form button").click()
            expect(p.locator("#study-result")).to_contain_text("1 / 1")
            with app.store.tx() as t:
                assert not t.one("SELECT 1 FROM completions WHERE uid=?", (uid,))
            print("Six languages and an uncredited retry at 390px.")
            p.goto(base + "/code/howler")
            source = "def solve(text):\n    return text.upper()"
            p.fill("#source", source)
            with p.expect_download() as downloaded:
                p.click("#download-python")
            assert downloaded.value.suggested_filename == "howler.py"
            assert downloaded.value.path().read_text() == source
            print("Downloaded an unsent Python draft.")
            p.goto(base + "/lesson/" + lesson["id"] + "#assessment")
            p.click("#reading")
            expect(p.locator("#reading")).to_have_attribute("aria-pressed", "true")
            expect(p.locator("#reading-time")).not_to_be_empty()
            p.evaluate("window.dispatchEvent(new Event('blur'))")
            expect(p.locator("#reading")).to_have_attribute("aria-pressed", "false")
            expect(p.locator("#reading-time")).to_be_empty()
            p.fill("#written-answer", lesson["answer"])
            p.select_option("#choice1", "option B")
            p.locator("[data-quiz-draft] [data-keep]").click()
            p.reload()
            p.locator("[data-quiz-draft] [data-load]").click()
            expect(p.locator("#choice1")).to_have_value("option B")
            expect(p.locator("#written-answer")).to_have_value(lesson["answer"])
            p.once("dialog",lambda dialog:dialog.accept())
            p.locator("[data-quiz-draft] [data-delete]").click()
            expect(p.locator("[data-quiz-draft] [data-load]")).to_be_hidden()
            print("Quiz draft restored the written answer and choice at 390px.")
            with p.expect_navigation():
                p.click("#theory-form button")
            expect(p.locator(".quiz-feedback")).to_be_focused()
            expect(p.locator(".quiz-feedback")).to_be_in_viewport()
            with p.expect_navigation():
                p.get_by_role("link", name="Saved result", exact=True).click()
            expect(p.locator("#quiz-result")).to_contain_text("Missed questions")
            expect(p.locator('#quiz-result a[href$="#choice1"]')).to_contain_text("First")
            expect(p.locator("#quiz-result")).not_to_contain_text("option A")
            with p.expect_navigation():
                p.locator("#quiz-result").get_by_role("link", name="Try again").click()
            p.fill("#written-answer", lesson["answer"])
            p.select_option("#choice1", "option A")
            with p.expect_navigation():
                p.click("#theory-form button")
            expect(p.locator("#quiz-result")).to_be_focused()
            expect(p.locator("#quiz-result")).to_be_in_viewport()
            expect(p.locator("#quiz-result")).to_contain_text("Passed")
            with p.expect_navigation():
                p.locator('header a[href="/results"]').click()
            expect(p.locator("main")).to_contain_text("Missed questions")
            expect(p.locator("main")).to_contain_text("Passed")
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
            print("Failed quiz, reopened receipt, passed retry and Results passed at 390px.")
            p.goto(base + "/study/practice")
            with p.expect_navigation():
                p.locator('button[value="course"]').click()
            p.fill('[name=answer0]', lesson["answer"])
            p.locator("[data-quiz-draft] [data-keep]").click()
            p.reload()
            p.locator("[data-quiz-draft] [data-load]").click()
            expect(p.locator("[name=answer0]")).to_have_value(lesson["answer"])
            with p.expect_navigation():
                p.locator("#attempt button").click()
            expect(p.locator("#study-result")).to_be_focused()
            with p.expect_navigation():
                p.get_by_role("button", name="Retry missed questions").click()
            expect(p.locator('#attempt input[name^="answer"]')).to_have_count(1)
            print("StudyMate kept the original score and opened the missed question.")
            p.goto(base + "/study/notes?note=" + note_id)
            p.fill("#editor", "Unsaved work")
            app.store.save_note(uid, dict(id=note_id, title="Optics", body="A later edit", revision="1"))
            with p.expect_navigation():
                p.get_by_role("button", name="Save", exact=True).click()
            expect(p.locator("#editor")).to_have_value("Unsaved work")
            with p.expect_navigation():
                p.get_by_role("button", name="Save a separate copy").click()
            assert app.store.notebook(uid, note_id)["note"]["body"] == "A later edit"
            expect(p.locator("#editor")).to_have_value("Unsaved work")
            assert len(app.store.notebook(uid)["notes"]) == 2
            print("Recovered a stale notebook edit as a separate copy.")
            p.goto(base + "/study/notes?note=" + note_id)
            p.fill("#editor", "My local version")
            p.locator("[data-keep]").click()
            expect(p.locator("[data-load]")).to_be_visible()
            app.store.save_note(uid, dict(id=note_id, title="Optics", body="Newer text", revision="2"))
            p.reload()
            expect(p.locator("#editor")).to_have_value("Newer text")
            p.once("dialog", lambda dialog: dialog.accept())
            p.locator("[data-load]").click()
            expect(p.locator("#editor")).to_have_value("My local version")
            with p.expect_navigation():
                p.get_by_role("button", name="Save", exact=True).click()
            assert app.store.notebook(uid, note_id)["note"]["body"] == "Newer text"
            assert len(app.store.notebook(uid)["notes"]) == 3
            expect(p.locator("#editor")).to_have_value("My local version")
            p.goto(base + "/study/writing")
            p.fill('textarea[name="body"]', "Практика · writing")
            with p.expect_navigation():
                p.click('button[value="save_draft"]')
            p.locator('a[href="/study/writing/drafts"]').click()
            with p.expect_download() as file:
                p.locator("main a[download]").click()
            assert file.value.path().read_text(encoding="utf-8") == "Практика · writing"
            p.get_by_role("link", name="Load draft", exact=True).click()
            expect(p.locator('textarea[name="body"]')).to_have_value("Практика · writing")
            print("Local note recovery, private writing download and reopening passed.")
            p.goto(base + "/study/gpa")
            p.select_option("#grade-form [name=scale]", "us")
            for field, value in (("subject","Analysis"),("grade","2"),("credits","1"),("title","Term one")):
                p.locator("#grade-form [name="+field+"]").first.fill(value)
            with p.expect_navigation():
                p.click("#grade-form button[value=save]")
            p.click("#cumulative summary")
            p.fill("[name=aim]", "3")
            p.fill("[name=future]", "3")
            with p.expect_navigation():
                p.click("#cumulative button")
            expect(p.locator("#cumulative [role=status]")).to_contain_text("3.34")
            p.locator("#history summary").filter(has_text="Term one").click()
            p.get_by_role("link", name="Edit semester", exact=True).click()
            p.fill("#grade-form [name=grade]", "4")
            with p.expect_navigation():
                p.click("#grade-form button[value=update]")
            with p.expect_download() as report:
                p.locator('a[href="/study/gpa.csv"]').click()
            assert "Analysis,4,1,4.00" in report.value.path().read_text(encoding="utf-8")
            print("Edited semester, cumulative target and CSV passed at 390px.")
            deck = app.store.new_deck(uid,dict(title="Revision"),[(str(n),str(n+1)) for n in range(22)])
            p.goto(base + "/study/cards?deck="+deck)
            p.select_option("[name=batch]", "1")
            with p.expect_navigation():
                p.get_by_role("button", name="Start quiz", exact=True).click()
            expect(p.locator('#attempt input[name^="answer"]')).to_have_count(2)
            p.goto(base + "/study/deck/"+deck+"/cards")
            p.get_by_role("link", name="Edit card", exact=True).first.click()
            p.fill('textarea[name="back"]',"Updated definition")
            with p.expect_navigation():
                p.get_by_role("button", name="Save changes", exact=True).click()
            p.fill('main input[name="q"]',"Updated definition")
            with p.expect_navigation():
                p.locator("main").get_by_role("button", name="Search cards", exact=True).click()
            expect(p.locator("main article")).to_have_count(1)
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
            print("Partial last flashcard set, edit and back search passed.")
            p.goto(base + "/study/notes/library")
            p.fill('main [name=q]',"Newer text")
            with p.expect_navigation():
                p.locator("main").get_by_role("button",name="Search",exact=True).click()
            expect(p.locator('input[name=selected]')).to_have_count(1)
            p.check('input[name=selected]')
            with p.expect_download() as saved_notes:
                p.get_by_role("button",name="Download selected notes").click()
            with ZipFile(saved_notes.value.path()) as archive:
                assert archive.read("LearnFlow-01.txt").decode().endswith("Newer text")
            p.goto(base + "/portfolio")
            p.fill("input[name=headline]", "Python student")
            p.fill("textarea[name=languages]", "Private score")
            p.fill("textarea[name=projects]", "My first project")
            with p.expect_navigation():
                p.get_by_text("Save privately", exact=True).click()
            p.check("main [value=projects]")
            with p.expect_navigation():
                p.get_by_role("button",name="Private preview").click()
            expect(p.locator("main")).not_to_contain_text("Private score")
            expect(p.locator("main")).to_contain_text("My first project")
            assert app.store.portfolio(uid)["public_id"] is None
            with p.expect_download() as selected_pdf:
                p.get_by_role("button",name="Selected sections").click()
            assert selected_pdf.value.path().read_bytes().startswith(b"%PDF")
            with p.expect_navigation():
                p.get_by_role("button",name="Publish public link").click()
            url = base + p.locator('a[href^="/p/"]').get_attribute("href")
            guest = browser.new_page()
            assert guest.goto(url).status == 200
            assert "Python student" in guest.inner_text("main")
            assert "Private score" not in guest.inner_text("main")
            assert "My first project" in guest.inner_text("main")
            print("Private notebook ZIP, portfolio preview, selective PDF and public copy passed.")
            with p.expect_navigation():
                p.get_by_text("Revoke public sharing", exact=True).click()
            assert guest.reload().status == 404
            p.goto(base + "/notifications")
            p.check("input[value=inapp]")
            p.check('input[name=planner]')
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
            p.goto(base + "/notifications")
            with p.expect_navigation():
                p.get_by_role("button",name="Mark as unread",exact=True).click()
            expect(p.locator("#inbox")).to_contain_text("Mark as read")
            p.goto(base + "/planner/task")
            p.fill("main [name=title]","Review mathematics")
            p.fill("main [name=day]",datetime.now(timezone.utc).date().isoformat())
            p.get_by_text("Repeat task",exact=True).click()
            p.fill("main [name=count]","4")
            p.select_option("main [name=interval]","1")
            with p.expect_navigation():
                p.get_by_role("button",name="Save",exact=True).click()
            p.get_by_role("link",name="Next 7 days",exact=True).click()
            expect(p.locator("main .deadline-link")).to_have_count(4)
            app.store.schedule()
            p.goto(base + "/notifications")
            reminder = p.locator('#inbox a[href^="/planner?day="]')
            expect(reminder).to_have_count(1)
            with p.expect_navigation():
                reminder.click()
            expect(p.locator('main .deadline-link')).to_have_count(1)
            expect(p.locator('main .deadline-link')).to_contain_text("Review mathematics")
            print("Daily alert opened the matching day. Missed quiz prompt matched the receipt.")
            p.goto(base + "/planner?week=0")
            p.get_by_text("Calendar alerts",exact=True).click()
            with p.expect_download() as alerts:
                p.locator("main a[href*='alarm=1']").click()
            assert alerts.value.path().read_text().count("BEGIN:VALARM")==4
            with app.store.tx(True) as t:
                for i in range(2):
                    t.run("INSERT INTO code_submissions VALUES(?,?,?,?,?,?,?,?)",
                          (f"compare{i}",uid,"howler",f"return {i}",i,4,11,1711111000+i))
            p.goto(base + "/code?status=review")
            p.click("main a.exercise[href='/code/howler']")
            p.get_by_role("link",name="Submission history").click()
            p.get_by_role("link",name="Compare code · A").first.click()
            p.get_by_role("link",name="Compare code · B").first.click()
            expect(p.locator("#code-diff")).to_contain_text("+return 0")
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
            print("Unread reminder, planner repeats, calendar alarms and code comparison passed.")
            p.goto(base + "/results/review")
            p.locator("#code-howler summary").click()
            with p.expect_navigation():
                p.locator("#code-howler button[value=plan]").click()
            plan = p.locator('a[href="/results/review#code-howler"]')
            expect(plan).to_have_count(1)
            with p.expect_navigation():
                plan.click()
            p.locator("#code-howler summary").click()
            with p.expect_navigation():
                p.locator("#code-howler button[value=cancel]").click()
            expect(p.locator("#code-howler")).not_to_contain_text("Scheduled review")
            p.goto(base + "/study/notes?note=" + note_id)
            with p.expect_navigation():
                p.get_by_role("link",name="Version history").click()
            with p.expect_navigation():
                p.get_by_role("button",name="Enable history for this note").click()
            current = app.store.notebook(uid,note_id)["note"]
            app.store.save_note(uid,dict(current,body="Review another version"))
            p.reload()
            p.locator("details.panel").first.locator("summary").click()
            with p.expect_navigation():
                p.get_by_role("button",name="Restore this version").click()
            expect(p.locator("#editor")).to_have_value(current["body"])
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
            print("PyJudge review scheduling, cancellation and notebook restoration passed.")
            browser.close()
    finally:
        server.shutdown()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        check(folder)
