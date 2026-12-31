"""Read an artificial lecture page under the application's production CSP."""

import logging
import secrets
import sys
import os
import tempfile
import threading
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app


def main(folder):
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    app = create_app(
        {"DATABASE_URL": str(folder / "ocr.db"), "SECRET_KEY": secrets.token_hex(32)}
    )
    pwd = secrets.token_urlsafe(16)
    app.store.register(dict(email="ocr@example.org", name="OCR", password=pwd))
    server = make_server("127.0.0.1", 0, app, threaded=True)
    base = "http://127.0.0.1:" + str(server.server_port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    photo = Image.new("RGB", (1260, 820), "#343434")
    pen = ImageDraw.Draw(photo)
    pen.polygon([(80, 80), (1170, 65), (1180, 730), (85, 742)], fill="white")
    font = ImageFont.truetype("DejaVuSans.ttf", 53)
    pen.text((145, 240), "Language and science", font=font, fill="black")
    pen.text((145, 365), "Университет и наука", font=font, fill="black")
    photo.save(folder / "page.png")
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
        p = b.new_page()
        errors = []
        p.on(
            "console",
            lambda msg: print(msg.text[:240]) if msg.type == "error" else None,
        )
        p.on("pageerror", lambda error: errors.append(str(error)))
        p.goto(base + "/login")
        p.fill("[name=email]", "ocr@example.org")
        p.fill("[name=password]", pwd)
        with p.expect_navigation():
            p.click("main button")
        p.goto(base + "/study/notes")
        assert p.locator("#install-voice").is_hidden()
        p.uncheck("#light-scan")
        p.select_option("#scan-language","eng+rus")
        traffic = []
        p.context.on("request", lambda r: traffic.append((r.method, r.url)))
        p.set_input_files("#photo", folder / "page.png")
        p.wait_for_selector(
            '#preview:not([hidden]), #ocr-status:text("Cannot")', timeout=60000
        )
        assert p.get_attribute("#page", "data-cropped") == "true"
        p.click("#read")
        p.wait_for_selector("#read:enabled", timeout=90000)
        text = p.input_value("#editor")
        print(text, len(traffic), "requests during OCR")
        assert "science" in text.lower() and "наука" in text.lower()
        assert not errors and all(
            method == "GET" and url.startswith(base + "/static/")
            for method, url in traffic
        )
        p.fill("main [name=title]", "Lecture")
        with p.expect_download() as saved:
            p.locator("#export-note").click()
        attachment = saved.value
        assert attachment.suggested_filename == "LearnFlow-note.txt"
        assert attachment.path().read_bytes().decode("utf-8") == "Lecture\n\n" + text
        with p.expect_navigation():
            p.get_by_role("button", name="Save", exact=True).click()
        assert p.input_value("#editor") == text
        # Exercise the on-device guard without granting real microphone access.
        p.evaluate("""() => {
            window.SpeechRecognition = class {
                start() { window.cloudStarted = true; }
            };
        }""")
        p.click("#dictate")
        assert not p.evaluate("window.cloudStarted")
        assert "unavailable" in p.inner_text("#ocr-status")
        p.evaluate("""() => {
            window.SpeechRecognition = class {
                processLocally = false;
                static async available(opts) {return window.readyPack?'available':'downloadable';}
                static async install(opts) {return window.readyPack=opts.langs[0]==='ru-RU' && opts.processLocally;}
                start() {
                    if (!this.processLocally || this.lang !== 'ru-RU') throw Error();
                    const words = [{transcript:'Конспект'}];
                    words.isFinal = true;
                    this.onresult({resultIndex:0,results:[words]});
                }
                stop() { this.onend(); }
            };
        }""")
        p.select_option("#voice", "ru-RU")
        p.click("#dictate")
        assert p.locator("#install-voice").is_visible()
        p.click("#install-voice")
        assert p.locator("#install-voice").is_hidden()
        p.click("#dictate")
        assert p.input_value("#editor").endswith("Конспект")
        p.click("#dictate")
        with p.expect_navigation():
            p.click("button[value=write]")
        assert p.input_value("textarea[name=body]").endswith("Конспект")
        p.goto(base + "/study/practice")
        p.click('button[value="ru"]')
        passage = p.inner_text(".passage")
        p.fill("[name=typed]", passage)
        p.click("#attempt button")
        p.wait_for_selector("text=No errors")
        assert not errors, errors
        print("Saved note, simulated local dictation and Russian typing passed")
        p.goto(base + "/study/cards")
        p.evaluate("""() => {
            window.spoken = [];
            speechSynthesis.getVoices = () => [{lang:'ru-RU',localService:true},{lang:'en-US',localService:true}];
            window.SpeechSynthesisUtterance = class {constructor(t){this.text=t;}};
            speechSynthesis.speak = item => window.spoken.push(item.lang);
        }""")
        p.locator('#words [data-lang="ru-RU"]').first.click()
        p.locator('#words [data-lang="en-US"]').first.click()
        assert p.evaluate("window.spoken") == ["ru-RU", "en-US"]
        print("Simulated pack install and local voice selection passed")
        p.set_viewport_size({"width":360,"height":800})
        p.add_init_script("Object.defineProperty(navigator,'deviceMemory',{value:1});")
        p.goto(base + "/study/notes")
        assert p.is_checked("#light-scan")
        assert p.input_value("#scan-language") == "eng"
        traffic.clear()
        page = Image.new("RGB", (2100, 900), "white")
        ImageDraw.Draw(page).text((80,200),"Science notes",font=ImageFont.truetype(
            "DejaVuSans.ttf",96),fill="black")
        page.save(folder / "large.png")
        p.fill("#editor","Existing")
        p.click("#scan-test")
        p.wait_for_selector("#scan-test:enabled",timeout=95000)
        assert "Sample recognized" in p.inner_text("#ocr-status"),p.inner_text("#ocr-status")
        assert p.input_value("#editor") == "Existing" and p.is_hidden("#preview")
        print("On-device sample recognition and unchanged editor passed.")
        p.set_input_files("#photo",folder / "large.png")
        p.wait_for_selector("#preview:not([hidden])")
        assert p.get_attribute("#page","width") == "1280"
        p.click("#rotate-page")
        assert p.get_attribute("#page","height") == "1280"
        for _ in range(3):
            p.click("#rotate-page")
        assert p.get_attribute("#page","width") == "1280"
        assert p.get_attribute("#page","data-cropped") == "false"
        p.click("#read")
        p.wait_for_selector("#read:enabled", timeout=95000)
        assert "science" in p.input_value("#editor").lower()
        assert not any("opencv" in url or "rus.traineddata" in url or "lecture_worker" in url
                       for _,url in traffic)
        assert all(method=="GET" and url.startswith(base+"/static/") for method,url in traffic)
        p.click("#undo-scan")
        assert p.input_value("#editor") == "Existing"
        p.fill("#editor","A"*30000)
        p.evaluate("appendText('More words')")
        assert p.input_value("#editor") == "A"*30000
        assert p.input_value("#scan-overflow textarea") == "More words"
        with p.expect_download() as extra:
            p.click("#save-overflow")
        assert extra.value.path().read_text() == "More words"
        # A delayed recognition must not overwrite the note after cancellation.
        p.evaluate("""() => {
            window.Tesseract.createWorker = async () => ({
                setParameters:async()=>{},
                recognize:()=>new Promise(resolve=>window.finishScan=resolve),
                terminate:()=>{window.terminated=true;}
            });
        }""")
        p.fill("#editor","Keep")
        p.click("#read")
        p.wait_for_function("Boolean(window.finishScan)")
        p.click("#cancel-scan")
        p.wait_for_selector("#read:enabled")
        p.evaluate("window.finishScan({data:{text:'Ignored'}})")
        assert p.evaluate("window.terminated")
        assert p.input_value("#editor") == "Keep"
        assert not errors,errors
        print("Small preview, one-language OCR, undo, overflow and cancellation passed.")
        p.uncheck("#light-scan")
        p.evaluate("""() => {window.Worker=class {
            postMessage(){if(window.simulateFailure)this.onmessage({data:{error:true}})}
            terminate(){window.cropStopped=true}
        }}""")
        p.set_input_files("#photo",folder / "large.png")
        p.click("#cancel-scan")
        p.wait_for_selector("#photo:enabled")
        assert p.is_hidden("#preview") and p.evaluate("window.cropStopped")
        p.evaluate("window.simulateFailure=true")
        p.set_input_files("#photo",folder / "large.png")
        p.wait_for_selector("#preview:not([hidden])")
        assert "original preview" in p.inner_text("#ocr-status")
        assert p.get_attribute("#page","width") == "2000"
        assert p.input_value("#editor") == "Keep" and not errors
        print("Rotation, text download, crop cancellation and manual fallback passed.")
        b.close()
    server.shutdown()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        main(Path(folder))
