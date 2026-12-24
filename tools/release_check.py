"""Run against isolated demo data. Pass a local copy of axe.min.js as argument."""

from pathlib import Path
import sys
import logging
import secrets
import tempfile
import threading
from os import getenv
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app
from demo_data import seed
from i18n import LANGS
from werkzeug.datastructures import MultiDict
from study_store import PASSAGES


def main(folder):
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    pwd = secrets.token_urlsafe(18)
    app = create_app(
        {
            "TESTING": True,
            "DATABASE_URL": folder + "/qa.db",
            "SECRET_KEY": secrets.token_hex(32),
        }
    )
    s = app.store
    seed(s, pwd)
    cid = s.catalog(q="Programming")[0][0]["id"]
    lessons = s.detail(cid, None)["lessons"]
    u = s.current(s.authenticate("student@learnflow.demo", pwd))
    s.join(u, cid, {})
    for l in lessons:
        s.lesson(u, l["id"], {"answer": l["answer"]})
    code = s.detail(cid, u)["cert"]["id"]
    uid = u["id"]
    deck = s.new_deck(uid, dict(title="University · Университет", cid=cid))
    s.dictionary_card(uid, dict(deck=deck, word="исследование"))
    note = s.save_note(
        uid, dict(title="Lecture 1", body="A short introduction. Пример заметки.")
    )
    attempt = s.start_attempt(uid, dict(mode="ru"))
    s.attempt(uid, attempt, dict(typed=PASSAGES["ru"].replace("языка", "языко")))
    s.grades(
        uid,
        MultiDict(
            dict(
                title="Semester 1",
                scale="us",
                action="save",
                subject="Statistics",
                grade="3.7",
                credits="6",
            )
        ),
    )
    course = "/course/" + cid
    server = make_server("127.0.0.1", 0, app, threaded=True)
    base = "http://127.0.0.1:" + str(server.server_port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    axe = Path(sys.argv[1]).read_text()
    errors = []
    checks = 0
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=getenv("CHROMIUM"))
        for role, urls in {
            "guest": [
                "/",
                "/login",
                "/register",
                course,
                "/?q=variables",
                "/verify/" + code,
            ],
            "student": ["/profile", "/", course, "/lesson/" + lessons[0]["id"]]
            + [
                "/study/" + tab
                for tab in ("cards", "notes", "writing", "practice", "gpa")
            ]
            + [
                "/study/cards?deck=" + deck,
                "/study/notes?note=" + note,
                "/study/writing?note=" + note,
                "/study/practice?attempt=" + attempt,
                "/code",
                "/code/leaderboard",
                "/code/howler",
                "/code/grid",
            ],
            "instructor": [
                "/builder",
                "/builder/" + cid,
                "/code/review/howler",
                "/code/hello",
            ],
            "admin": ["/admin", "/admin?table=users", "/code/review/hello"],
        }.items():
            ctx = b.new_context(bypass_csp=True)
            p = ctx.new_page()
            p.on("pageerror", lambda e: errors.append(str(e)))
            if role != "guest":
                p.goto(base + "/login")
                p.fill("[name=email]", role + "@learnflow.demo")
                p.fill("[name=password]", pwd)
                with p.expect_navigation():
                    p.click("main button")
                assert p.url == base + "/"
            for lang in LANGS:
                p.goto(base + "/")
                p.select_option("select[name=lang]", lang)
                with p.expect_navigation():
                    p.click(".locale button")
                assert p.locator("html").get_attribute("lang") == lang
                for url in urls:
                    for w, h, theme in [(1200, 1130, "light"), (390, 844, "dark")]:
                        p.evaluate("v=>localStorage.theme=v", theme)
                        p.set_viewport_size(dict(width=w, height=h))
                        response = p.goto(base + url)
                        checks += 1
                        if response.status != 200 or p.evaluate(
                            "document.documentElement.scrollWidth>innerWidth"
                        ):
                            errors.append(
                                (role, url, w, lang, response.status, "layout")
                            )
                        if lang == "en":
                            p.add_script_tag(content=axe)
                            result = p.evaluate(
                                """async()=> (await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}})).violations.map(v=>[v.id,v.nodes[0].target,v.nodes[0].failureSummary])"""
                            )
                            if result:
                                errors.append((role, url, w, result))
                            if len(sys.argv) > 2:
                                p.screenshot(
                                    path=str(
                                        Path(sys.argv[2])
                                        / f"{role}-{urls.index(url)}-{w}.png"
                                    )
                                )
                p.keyboard.press("Control+k")
                assert p.locator("dialog").is_visible()
                p.keyboard.press("Escape")
            ctx.close()
            print(role, checks, len(errors), flush=True)
        b.close()
    server.shutdown()
    for error in errors:
        print(error)
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        main(folder)
