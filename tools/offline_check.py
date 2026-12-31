"""Verify the installed offline shell and the actual browser Python worker."""

import logging
import os
from pathlib import Path
import secrets
import sys
import tempfile
import threading
import time
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app
from member_access import member_status


def main(folder):
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    app = create_app(
        dict(DATABASE_URL=folder + "/qa.db", SECRET_KEY=secrets.token_hex(32))
    )
    store = app.store
    password = secrets.token_urlsafe(16)
    uid = store.register(
        dict(name="Student", email="test@example.org", password=password)
    )
    store.save_note(uid, dict(title="Optics", body="A prism"))
    store.new_deck(uid, dict(title="Optics"), [("Frequency", "Hz")])
    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:" + str(server.server_port)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
        ctx = browser.new_context(
            viewport={"width": 390, "height": 844}, color_scheme="dark"
        )
        if len(sys.argv)>1:
            ctx.add_init_script(path=sys.argv[1])
        restricted = ctx.new_page()
        errors = []
        restricted.on("pageerror", lambda e: errors.append(str(e)))
        restricted.add_init_script("""Object.defineProperty(window, 'localStorage',
            {get(){throw new DOMException('Denied','SecurityError')}})""")
        restricted.goto(base + "/login")
        theme = restricted.get_attribute("#theme", "aria-pressed")
        restricted.click("#theme")
        assert theme != restricted.get_attribute("#theme", "aria-pressed")
        restricted.goto(base + "/offline")
        assert restricted.is_disabled("#prepare") and "storage" in restricted.inner_text("#info")
        assert not errors, errors
        restricted.close()
        page = ctx.new_page()
        page.on("pageerror", lambda e: print(e, flush=True))
        page.goto(base + "/login")
        page.fill("[name=email]", "test@example.org")
        page.fill("[name=password]", password)
        with page.expect_navigation():
            page.click("main button")
        page.goto(base + "/offline")
        page.click("#prepare")
        page.wait_for_selector("#tools:visible", timeout=60000)
        ctx.set_offline(True)
        page.goto(base + "/")
        page.wait_for_selector("#tools:visible")
        page.select_option("#notes", label="Optics")
        page.fill("#body", "A prism splits light.")
        page.click("#save")
        page.select_option("#decks", label="Optics")
        page.click("#reveal summary")
        page.click('#grades [value="4"]')
        page.select_option("#problems", "howler")
        page.fill("#source", "def solve(text):\n    return text.upper()")
        page.click("#run")
        page.wait_for_selector("#run:enabled", timeout=55000)
        print(page.inner_text("#result")[:120], flush=True)
        assert "4 / 4" in page.inner_text("#result")
        assert page.evaluate("flowCache.keys().length") == 3
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if len(sys.argv)>1:
            violations = page.evaluate("""async()=> (await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}})).violations.map(v=>[v.id,v.nodes[0].target,v.nodes[0].failureSummary])""")
            assert not violations, violations
            print("Activated offline workspace passed axe at 390px in dark mode.")
        page.reload()
        assert page.evaluate("flowCache.keys().length") == 3
        # A browser can miss the online event. The pending queue must
        # recover on its own, even when the signal never reaches the app.
        page.evaluate("""window.addEventListener('online',
            event => event.stopImmediatePropagation(), {capture:true})""")
        ctx.set_offline(False)
        # Chromium may automatically reload the original URL after reconnect.
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if not any(
                k["name"].startswith("lf4:queue:")
                for origin in ctx.storage_state()["origins"]
                for k in origin["localStorage"]
            ):
                break
            page.wait_for_timeout(200)
        else:
            raise AssertionError("Offline changes still pending")
        page.goto(base + "/offline")
        page.wait_for_selector("#tools:visible")
        assert page.evaluate("flowCache.keys().length") == 0
        assert store.offline_data(uid)["notes"][0]["body"] == "A prism splits light."
        assert store.leaderboard()[0]["solved"] == 1
        with store.tx() as t:
            assert t.one("SELECT count(*) n FROM study_reviews")["n"] == 1
            assert t.one("SELECT count(*) n FROM code_submissions")["n"] == 1
        print(
            "Offline reload, note edit, card review, Python execution and sync passed."
        )
        assert page.evaluate("flowCache.draft('howler')").startswith("def solve")
        assert page.evaluate("async()=>{const c=await caches.open((await caches.keys()).find(k=>k.startsWith('learnflow-public-')));return (await c.keys()).every(r=>{const p=new URL(r.url).pathname;return p==='/offline'||p.startsWith('/static/')})}")
        assert page.evaluate("!Object.values(localStorage).some(x=>x.includes('\"csrf\"'))")
        assert page.evaluate("async()=>{try{await window.runPractice('x'.repeat(8001),{},{});return false}catch(e){return e.message==='Invalid source'}}")
        def wait_until(expression):
            deadline = time.monotonic() + 15
            while not page.evaluate(expression):
                if time.monotonic() > deadline:
                    raise AssertionError(expression)
                page.wait_for_timeout(100)

        # A note deleted elsewhere should not cause endless retries.
        page.evaluate("""() => flowCache.add({kind:'note',id:'f'.repeat(32),
            title:'Recover',body:'Offline only <b>safe</b>',revision:'1'})""")
        page.click("#sync")
        page.wait_for_selector("#recovery:visible")
        assert page.locator("#blocked textarea").input_value() == "Offline only <b>safe</b>"
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.reload()
        page.wait_for_selector("#recovery:visible")
        signed_in=ctx.new_page()
        signed_in.goto(base+'/')
        signed_in.once("dialog",lambda dialog:dialog.dismiss())
        signed_in.locator('form[action="/logout"] button').click()
        assert page.evaluate("flowCache.keys().length") == 1
        signed_in.close()
        page.get_by_text("Save a separate copy", exact=True).click()
        wait_until("flowCache.keys().length===0 && flowCache.read().notes.length===2")
        assert any(n["body"] == "Offline only <b>safe</b>" for n in store.offline_data(uid)["notes"])
        # Another tab changes the same note between load and save.
        page.select_option("#notes", label="Optics")
        original=next(n for n in store.offline_data(uid)["notes"] if n["title"]=="Optics")
        store.save_note(uid,dict(original,body="Different device",revision=str(original["revision"])))
        page.fill("#body","My offline copy")
        page.click("#save")
        wait_until("document.querySelector('#info').textContent.includes('Both versions')")
        wait_until("document.querySelector('#title').value==='Optics (offline)'")
        page.fill("#body","Continued editing")
        page.click("#save")
        wait_until("flowCache.read().notes.some(n=>n.body==='Continued editing')")
        assert {n["body"] for n in store.offline_data(uid)["notes"]} == {
            "Different device", "Continued editing", "Offline only <b>safe</b>"}
        print("Storage denial, deleted-note recovery and concurrent note editing passed.")
        page.evaluate("flowCache.bookmark('lesson','first',12)")
        assert page.evaluate("flowCache.position('lesson','first')===12")
        assert page.evaluate("flowCache.position('lesson','replacement')===null")
        other=ctx.new_page()
        other.goto(base+'/')
        with other.expect_navigation():
            other.locator('form[action="/logout"] button').click()
        page.wait_for_selector('#setup:visible')
        assert page.evaluate("!Object.keys(localStorage).some(k=>k.startsWith('lf4:'))")
        second = store.register(dict(name='Second',email='second@example.org',password=password))
        other.goto(base+'/login')
        other.fill('[name=email]','second@example.org')
        other.fill('[name=password]',password)
        with other.expect_navigation():
            other.click('main button')
        other.goto(base+'/offline')
        other.click('#prepare')
        other.wait_for_selector('#tools:visible')
        assert other.evaluate("flowCache.read().notes.length===0 && flowCache.draft('howler')===null")
        assert other.evaluate("flowCache.position('lesson','first')===null")
        print('Second account, logout across tabs, bookmarks, source limit and cache scope passed.')
        owner = store.register(dict(name="Owner",email="owner@example.org",password=password))
        store.designate("owner@example.org")
        other.bring_to_front()
        ctx.set_offline(True)
        version = member_status(store,owner,second)["version"]
        assert member_status(store,owner,second,dict(action="disable",version=version,
                                                    current_password=password,confirm_action="yes"))
        assert other.evaluate("flowCache.keys().length===0 && !!flowCache.read()")
        ctx.set_offline(False)
        other.wait_for_selector("#setup:visible")
        assert other.evaluate("!Object.keys(localStorage).some(k=>k.startsWith('lf4:'))")
        print("Remote disable cleared a reconnected offline workspace with an empty queue.")
        browser.close()
    server.shutdown()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        main(folder)
