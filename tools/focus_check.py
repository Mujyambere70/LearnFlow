"""Inspect focus, public route status and reflow with a normal CSP."""

import os, tempfile, threading, logging, secrets, sys
from pathlib import Path
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app
from demo_data import seed

logging.getLogger("werkzeug").setLevel(logging.ERROR)
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory() as d, sync_playwright() as pw:
    app = create_app(dict(DATABASE_URL=d + "/qa", SECRET_KEY=secrets.token_hex(32)))
    pwd = secrets.token_urlsafe(24)
    seed(app.store, pwd, roadmaps=True)
    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:" + str(server.server_port)
    b = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
    print("Chromium", b.version)
    p = b.new_page(viewport=dict(width=390, height=844))
    for url in ("/healthz", "/", "/login", "/register", "/static/manifest.json"):
        res = p.request.get(base + url)
        print(url, res.status)
        assert res.status == 200
        if url == "/healthz":
            print(res.json())
    p.goto(base + "/login")
    for theme in ("light", "dark"):
        p.evaluate("t=>localStorage.theme=t", theme)
        p.goto(base + "/login")
        p.keyboard.press("Tab")
        assert p.evaluate("document.activeElement.matches('.skip')")
        p.screenshot(path=out / ("focus-" + theme + ".png"))
        p.keyboard.press("Enter")
        assert p.url.endswith("#main")
        p.keyboard.press("Tab")
        print(theme, "first control", p.evaluate("document.activeElement.name"))
        p.keyboard.press("Control+k")
        p.screenshot(path=out / ("modal-" + theme + ".png"))
        for i in range(10):
            p.keyboard.press("Tab")
            assert p.evaluate(
                '!!document.activeElement.closest("dialog") || document.activeElement===document.body'
            )
        p.keyboard.press("Escape")
        print("returned focus", p.evaluate("document.activeElement.name"))
    p.goto(base + "/login")
    p.fill("[name=email]", "student@learnflow.demo")
    p.fill("[name=password]", pwd)
    with p.expect_navigation():
        p.click("main button")
    for path in ("/paths", "/study/cards", "/code/howler", "/portfolio"):
        p.set_viewport_size(dict(width=320, height=800))
        assert p.goto(base + path).status == 200
        print(path, "width", p.evaluate("document.documentElement.scrollWidth"))
        p.screenshot(path=out / ("narrow" + path.replace("/", "_") + ".png"))
    b.close()
    server.shutdown()
