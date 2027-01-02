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
from problems import PROBLEMS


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
    mid = s.register(
        dict(name="Site editor", email="manager@learnflow.demo", password=pwd),
        "manager",
    )
    with s.tx(True) as t:
        for ability in ("cms.manage", "catalog.manage", "data.view"):
            t.run("INSERT INTO manager_grants VALUES(?,?,0,'')", (mid, ability))
    cid = s.catalog(q="Programming")[0][0]["id"]
    lessons = s.detail(cid, None)["lessons"]
    u = s.current(s.authenticate("student@learnflow.demo", pwd))
    s.join(u, cid, {})
    for l in lessons:
        s.lesson(u, l["id"], {"answer": l["answer"]})
    code = s.detail(cid, u)["cert"]["id"]
    uid = u["id"]
    s.preferences(uid, MultiDict(dict(channel="inapp")))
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
    with s.tx(True) as t:
        for lesson, lab in zip(lessons, ("code:howler", "deck:academic")):
            t.run("UPDATE lessons SET lab=? WHERE id=?", (lab, lesson["id"]))
            s.deadline(t, lesson["id"], "2099-01-01")
    teacher = s.current(s.authenticate("instructor@learnflow.demo", pwd))["id"]
    path = s.path_action(
        teacher, dict(action="create", title="Python Backend Engineer Track")
    )
    for name, k, v in [("Basics", "courses", cid), ("Practice", "problems", "howler")]:
        s.path_action(
            teacher, MultiDict(dict(action="stage", track=path, title=name, **{k: v}))
        )
    s.path_action(teacher, dict(action="publish", track=path))
    with s.tx(True) as t:
        s.reward(t, uid, "solve:howler", 10)
        t.run("INSERT INTO code_submissions VALUES(?,?,?,?,?,?,?,?)",
              ("first-code",uid,"howler","def solve(text):\n    return text",1,4,15,1711111000))
        t.run("""INSERT INTO code_submissions VALUES(?,?,?,?,?,?,?,?)""",
              ("example",uid,"howler","def solve(text):\n    return text.upper()",4,4,18,1711111111))
        t.run("""INSERT INTO outbox(id,uid,channel,event,body,state,attempts,available,created)
                 VALUES('due',?,'inapp','cards:1','2 flashcards are due for review.','sent',1,0,1711111111)""",
              (uid,))
        t.run("""INSERT INTO outbox(id,uid,channel,event,body,state,attempts,available,created)
                 VALUES('retry',?,'email','cards:1','Example','pending',1,1711111171,1711111111)""",
              (uid,))
    s.path_action(uid, dict(action="join", track=path))
    track_code = next(iter(s.paths(u)["tracks"]))["cert"]
    draft = s.path_action(teacher,dict(action="create",title="Data science"))
    s.path_action(teacher,MultiDict(dict(action="stage",track=draft,title="Start",courses=cid)))
    s.path_action(teacher,MultiDict(dict(action="stage",track=draft,title="Practice",problems="howler")))
    with s.tx() as t:
        step = t.one("SELECT id FROM stages WHERE track=? AND pos=1",(draft,))["id"]
    rid = s.enter(teacher, dict(action="create", title="Backend team"))
    invite = s.room_action(teacher, rid, dict(action="issue"))
    s.enter(uid, dict(action="join", code=invite))
    s.room_action(uid, rid, dict(action="share", kind="deck", id=deck))
    s.room_action(
        teacher,
        rid,
        dict(
            action="assign",
            title="First program",
            brief="Review the code.",
            due="2099-01-01T10:00",
        ),
    )
    with s.tx(True) as t:
        t.run("INSERT INTO tasks VALUES(?,?,?,?,?)",
              ("late", rid, "Report", "Explain the result.", 1711111111))
        t.log(uid, "lesson quiz", lessons[0]["id"] + " 2/3 written=1 missed=2 pass=0")
    s.save_portfolio(
        uid,
        dict(
            action="save",
            headline="Student developer",
            projects="LearnFlow",
            languages="Russian B1",
        ),
    )
    s.save_portfolio(uid, dict(action="publish"))
    with s.tx(True) as t:
        t.run("INSERT INTO weekly_goals VALUES(?,?)",(uid,150))
        t.run("INSERT INTO personal_tasks(id,uid,title,day) VALUES(?,?,?,?)",
              ("personal",uid,"Weekly review","2099-02-02"))
    first_card = s.deck_cards(uid,deck)["cards"][0]["id"]
    term_id = s.history(uid)[0]["id"]
    with s.tx(True) as t:
        t.run("INSERT INTO tasks VALUES(?,?,?,?,?)",
              ("submitted", rid, "Draft", "Write a paragraph.", 4020163200))
    s.room_action(uid, rid, dict(action="submit",task="submitted",body="My draft"))
    did = s.writing(uid, dict(body="Writing · Конспект", action="save_draft"))
    s.add_question(uid,dict(topic="Algebra",question="One plus one?",answer="2"))
    topic_attempt = s.start_attempt(uid,dict(mode="topic",topic="Algebra"))
    s.attempt(uid,topic_attempt,dict(answer0="3"))
    link = s.portfolio(uid)["public_id"]
    quiz = s.start_deck(uid, deck)
    s.note_history(uid,note,dict(action="enable", revision="1", history_token=""))
    s.save_note(uid,dict(id=note,title="Updated",body="Lesson two",revision="1"))
    with s.tx(True) as t:
        t.run("INSERT INTO code_submissions VALUES(?,?,?,?,?,?,?,?)",
              ("retry-example",uid,"hello","print(1)",1,4,50,1711111111))
        t.run("INSERT INTO submission_checks VALUES(?,?,?)", ("first-code",1,"1000"))
        t.run("INSERT INTO files VALUES(?,'assessment','text/plain',?)",
              (lessons[1]["id"], "What is 2 + 3?|5|4|6"))
        t.run("INSERT INTO review_plans VALUES(?,?,?,?,?)", (uid,"code","hello","2099-01-01","planned"))
    course = "/course/" + cid
    receipt = {}
    s.lesson(u, lessons[0]["id"], {"answer":"miss"}, receipt=receipt)
    review_url = course + "?result=" + receipt["id"]
    question_url = "/builder/" + cid + "/progress/" + lessons[0]["id"] + "/questions"
    server = make_server("127.0.0.1", 0, app, threaded=True)
    base = "http://127.0.0.1:" + str(server.server_port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    axe = Path(sys.argv[1]).read_text()
    errors = []
    checks = 0
    denied = 0
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=getenv("CHROMIUM"))
        for role, urls in {
            "guest": [
                "/verify/track/" + track_code,
                "/p/" + link,
                "/",
                "/login",
                "/login/help",
                "/login/activate",
                "/register",
                course,
                "/?q=variables",
                "/verify/" + code,
            ],
            "student": [
                "/results",
                "/planner",
                "/planner/task",
                "/planner?day=2099-01-01",
                review_url,
                "/planner?week=0",
                "/code?status=solved",
                "/code/howler/history",
                "/code/howler/history?base=first-code&other=example",
                "/planner?view=completed",
                "/achievements",
                "/results/review",
                "/planner?view=overdue",
                "/results?tab=theory&outcome=review",
                "/results?tab=theory&outcome=passed",
                "/results?tab=study",
                "/learning",
                "/study/revision/" + cid,
                "/submissions",
                "/study/gpa?term=" + term_id,
                "/study/deck/" + deck + "/cards",
                "/study/deck/" + deck + "/card/" + first_card,
                "/analytics/activity?days=7",
                "/results?tab=study&outcome=typing",
                "/results?tab=code&outcome=review",
                "/study/writing/drafts",
                "/study/writing?draft=" + did,
                "/study/practice?attempt=" + topic_attempt,
                "/results?tab=code",
                course + "/results",
                "/paths",
                "/cohorts",
                "/cohorts/" + rid,
                "/analytics",
                "/portfolio",
                "/notifications",
                "/offline",
                "/profile",
                "/connections",
                "/",
                course,
                "/lesson/" + lessons[0]["id"],
            ]
            + [
                "/study/" + tab
                for tab in ("cards", "notes", "writing", "practice", "gpa")
            ]
            + [
                "/lesson/" + lessons[1]["id"],
                "/study/practice?attempt=" + quiz,
                "/study/cards?deck=" + deck,
                "/study/notes?note=" + note,
                "/study/notes/library",
                "/study/notes/"+note+"/history",
                "/study/writing?note=" + note,
                "/study/practice?attempt=" + attempt,
                "/code",
                "/code/leaderboard",
                "/code/howler",
                "/code/grid",
                "/code/roll-call",
                "/code/running-balance",
                "/code/word-podium",
                "/results?tab=theory",
                "/code/howler?submission=example",
                "/notifications?unread=1",
            ],
            "instructor": [
                "/paths",
                "/paths?edit=" + step,
                "/paths/" + path + "/progress",
                "/cohorts/" + rid,
                "/builder",
                "/builder/" + cid,
                "/builder/" + cid + "/checks",
                "/cohorts/" + rid + "/reviews",
                "/builder/" + cid + "/progress",
                "/builder/" + cid + "/progress?view=review",
                question_url,
                "/code/review/howler",
                "/code/hello",
            ],
            "manager": [
                "/admin",
                "/admin/my-profile",
                "/connections",
                "/admin/cms",
                "/admin/catalog",
                "/admin/data",
                "/builder/" + cid,
                "/builder/" + cid + "/checks",
            ],
            "admin": [
                "/admin/deliveries",
                "/admin/analytics",
                "/admin/my-profile",
                "/connections",
                "/admin/team", "/admin/team/"+uid, "/admin/team/"+uid+"/access", "/admin/team/"+uid+"/status",
                "/admin/abilities",
                "/admin/cms",
                "/admin/catalog",
                "/admin/problems",
                "/admin/data",
                "/admin/audit",
                "/admin/audit?event=enroll",
                "/admin?table=audit&page=1",
                "/admin",
                "/admin?table=users",
                "/code/review/hello",
            ],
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
                assert p.url == base + ("/admin" if role=="admin" else "/")
            for lang in LANGS:
                p.goto(base + "/")
                p.select_option("select[name=lang]", lang)
                with p.expect_navigation():
                    p.click(".locale button")
                assert p.locator("html").get_attribute("lang") == lang
                assert p.locator("html").get_attribute("dir") == (
                    "rtl" if lang == "ar" else "ltr"
                )
                if role != "admin":
                    for restricted in (
                        "/admin/team", "/admin/team/"+uid, "/admin/team/"+uid+"/access", "/admin/team/"+uid+"/status",
                        "/admin/abilities",
                        "/admin/analytics",
                    ):
                        result = ctx.request.get(base + restricted, max_redirects=0)
                        assert result.status in (302, 303, 401, 403, 404), (
                            role,
                            restricted,
                            result.status,
                        )
                        denied += 1
                views = list(urls)
                if lang == "en" and role == "student":
                    views.extend(
                        "/code/" + slug
                        for slug in PROBLEMS
                        if "/code/" + slug not in urls
                    )
                if lang == "en" and role == "guest":
                    views.append("/unknown-page")
                for url in views:
                    for w, h, theme in [(1200, 1130, "light"), (390, 844, "dark")]:
                        p.evaluate("v=>localStorage.theme=v", theme)
                        p.set_viewport_size(dict(width=w, height=h))
                        response = p.goto(base + url)
                        checks += 1
                        if response.status != (
                            404 if url == "/unknown-page" else 200
                        ) or p.evaluate(
                            "document.documentElement.scrollWidth>innerWidth"
                        ):
                            errors.append(
                                (role, url, w, lang, response.status, "layout")
                            )
                        if response.status < 500:
                            p.add_script_tag(content=axe)
                            result = p.evaluate(
                                """async()=> (await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}})).violations.map(v=>[v.id,v.nodes[0].target,v.nodes[0].failureSummary])"""
                            )
                            if result:
                                errors.append((role, url, w, result))
                            if len(sys.argv) > 2 and (
                                (
                                    role == "student"
                                    and url
                                    in (
                                        "/",
                                        "/study/cards",
                                        "/code/howler",
                                        course,
                                        "/lesson/" + lessons[0]["id"],
                                    )
                                    and lang in ("en", "ru", "ar", "zh")
                                )
                                or (
                                    role == "instructor"
                                    and url == "/code/review/howler"
                                    and lang in ("en", "fr")
                                )
                                or (
                                    role in ("admin", "manager")
                                    and url == "/admin/cms"
                                    and lang == "en"
                                )
                                or (
                                    role == "guest"
                                    and url == "/"
                                    and lang in ("fr", "es")
                                )
                            ):
                                p.screenshot(
                                    path=str(
                                        Path(sys.argv[2])
                                        / f"{role}-{lang}-{views.index(url)}-{w}.png"
                                    )
                                )
                p.keyboard.press("Tab")
                assert p.evaluate("document.activeElement !== document.body")
                p.keyboard.press("Control+k")
                assert p.locator("dialog").first.is_visible()
                p.keyboard.press("Escape")
                assert not p.locator("dialog").first.is_visible()
            ctx.close()
            print(role, checks, len(errors), flush=True)
        print("Denied", denied, flush=True)
        b.close()
    server.shutdown()
    for error in errors:
        print(error)
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        main(folder)
