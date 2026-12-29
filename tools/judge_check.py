"""Integration with real Chromium, including worker isolation under production CSP."""

import os
import secrets
import sys
import tempfile
import threading
import logging
from pathlib import Path
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app


def main(folder):
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    app = create_app(
        dict(DATABASE_URL=folder + "/qa.db", SECRET_KEY=secrets.token_hex(32))
    )
    pwd = secrets.token_urlsafe(16)
    app.store.register(dict(email="code@example.org", name="QA", password=pwd))
    leaks = []

    @app.get("/isolation-check")
    def probe():
        leaks.append(True)
        return "unexpected", 200, {"Access-Control-Allow-Origin": "*"}

    server = make_server("127.0.0.1", 0, app, threaded=True)
    base = "http://127.0.0.1:" + str(server.server_port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
        p = browser.new_page()
        p.on("pageerror", lambda e: print(str(e)[:250]))
        traffic = []
        p.context.on("request", lambda req: traffic.append(req.url))
        p.goto(base + "/login")
        p.fill("[name=email]", "code@example.org")
        p.fill("[name=password]", pwd)
        with p.expect_navigation():
            p.click("main button")
        p.goto(base + "/code/howler")

        original = "def solve(text):\n    return text"
        p.fill("#source", original)
        p.locator("#source").select_text()
        p.keyboard.press("Tab")
        assert p.input_value("#source") == "    def solve(text):\n        return text"
        p.keyboard.press("Shift+Tab")
        assert p.input_value("#source") == original
        p.keyboard.press("Escape")
        p.keyboard.press("Tab")
        assert not p.locator("#source").evaluate("node=>document.activeElement===node")
        p.click("#draft-save")
        p.reload()
        assert p.input_value("#source") != original
        p.click("#draft-load")
        assert p.input_value("#source") == original
        p.once("dialog", lambda dialog: dialog.accept())
        p.click("#draft-remove")
        p.reload()
        assert p.locator("#draft-load").is_hidden()

        def run(body, button="run"):
            p.fill("#source", "def solve(text):\n    " + body)
            p.click("#" + button)
            p.wait_for_selector("#run:enabled", timeout=60000)
            output = p.inner_text("#console")
            print(output[:120], flush=True)
            return output

        p.set_viewport_size({"width": 390, "height": 844})
        p.evaluate("window.scrollBy(0,document.querySelector('#send').getBoundingClientRect().bottom-innerHeight+4)")
        p.click("#send")
        p.wait_for_selector("#run:enabled")
        assert "Edit the starter code" in p.inner_text("#practice-result")
        p.fill("#source", "def solve(text):\n    return text.upper()")
        p.evaluate("window.scrollBy(0,document.querySelector('#send').getBoundingClientRect().bottom-innerHeight+4)")
        p.click("#send")
        p.wait_for_selector("#run:enabled", timeout=60000)
        assert "4 / 4" in p.inner_text("#practice-result")
        assert "Saved" in p.inner_text("#practice-result")
        assert "/code/howler?submission=" in p.get_attribute("#saved-code", "href")
        assert p.locator("#practice-result").evaluate("""el => {
            const rect=el.getBoundingClientRect();
            return rect.top >= 0 && rect.bottom <= innerHeight && document.activeElement===el;
        }""")
        assert p.inner_text("#balance") == "16"
        assert "Failed" in run("return text")
        assert "Expected" in p.inner_text("#practice-message")
        p.route("**/api/code/submit", lambda route: route.fulfill(status=429))
        run("return text.upper()", "send")
        assert "4 / 4" in p.inner_text("#practice-score")
        assert "Too many requests" in p.inner_text("#practice-message")
        p.unroute("**/api/code/submit")
        assert "Stopped after five seconds" in run("while True: pass")
        assert "4 / 4" in run("return text.upper()")
        assert "4 / 4" in run(
            "import js\n    if js.location.origin != 'null': return 'not isolated'\n    "
            f"try:\n        r=js.XMLHttpRequest.new()\n        r.open('GET','{base}/isolation-check',False)\n        r.send()\n        return 'unexpected access'\n    "
            "except Exception: pass\n    return text.upper()"
        )
        p.goto(base + "/code/median")
        assert "4 / 4" in run(
            "from statistics import median\n    return float(median(text))"
        )
        for slug, body in [
            ("roll-call", "first = input().strip()\n    print(input().strip() + ', ' + first)"),
            ("running-balance", "total = 0\n    for _ in range(int(input())):\n        total += int(input())\n        print(total)"),
            ("word-podium", "from collections import Counter\n    c = Counter(input().lower().split())\n    for w in sorted(c, key=lambda w: (-c[w], w))[:3]: print(w, c[w])"),
        ]:
            p.goto(base + "/code/" + slug)
            p.fill("#source", "def solve():\n    " + body)
            p.click("#send")
            p.wait_for_selector("#run:enabled", timeout=60000)
            output = p.inner_text("#console")
            print(slug, output[:100], flush=True)
            assert "4 / 4" in output and "Saved" in output, output
        assert p.inner_text("#balance") == "76"
        p.fill("#source", "def solve():\n    print('x' * 4097)")
        p.click("#run")
        p.wait_for_selector("#run:enabled", timeout=60000)
        assert "Output exceeds" in p.inner_text("#console")
        for width in (390, 1200):
            p.set_viewport_size({"width": width, "height": 844})
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not leaks
        print("Isolation probe blocked. Runtime origin is opaque.")
        assert all(url.startswith((base + "/", "blob:")) for url in traffic), traffic
        browser.close()
    server.shutdown()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        main(folder)
