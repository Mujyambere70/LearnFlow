"""Exercise real local speech recognition, caption editing and playback."""

import logging
import os
from pathlib import Path
import secrets
import sys
import tempfile
import threading
import time
from flask import Response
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
    release_last = threading.Event()
    cues = [
        f"00:{i//60:02}:{i%60:02}.000 --> 00:{(i+1)//60:02}:{(i+1)%60:02}.000\nSegment {i}"
        for i in range(115)
    ]

    @app.get("/test-split.vtt")
    def split_track():
        def stream():
            yield "WEBVTT\n\n" + "\n\n".join(cues[:-1]) + "\n\n"
            if release_last.wait(30):
                yield cues[-1] + "\n"
        return Response(stream(), mimetype="text/vtt")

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
            cid = app.store.catalog()[0][0]["id"]
            lid = app.store.detail(cid, None)["lessons"][0]["id"]
            owner.on("pageerror", lambda e: print(e))
            owner.goto(f"{base}/builder/{cid}#lesson-{lid}")
            form = owner.locator(f"#lesson-{lid} form")
            form.locator("[name=speech_language]").select_option("en")
            form.locator("[data-auto]").uncheck()
            form.locator("[name=video]").set_input_files("static/lessons/variables.mp4")
            assert not form.locator("[name=transcript]").evaluate("el=>el.readOnly")
            assert form.locator("[data-stop]").is_hidden()
            form.locator("[data-import]").set_input_files({
                "name":"notes.txt", "mimeType":"text/plain", "buffer":b"Imported words"
            })
            expect(form.locator("[name=transcript]")).to_have_value("Imported words")
            with owner.expect_download() as download:
                form.locator("[data-export]").click()
            assert download.value.path().read_text() == "Imported words"
            form.locator("[name=video]").set_input_files([])
            form.locator("[data-auto]").check()
            print("Manual caption import without automatic decoding passed")
            narration = os.getenv("LEARNFLOW_NARRATION_FIXTURE")
            started = time.monotonic()
            long_test = os.getenv("LEARNFLOW_PAUSE_FIXTURE")
            form.locator("[name=video]").set_input_files(narration or long_test or "static/lessons/variables.mp4")
            assert owner.evaluate("document.documentElement.scrollWidth <= innerWidth")
            status = form.locator("[role=status]")
            if narration:
                while form.locator("[data-stop]").is_visible():
                    print(round(time.monotonic()-started), status.inner_text(), flush=True)
                    owner.wait_for_timeout(15000)
                    assert time.monotonic()-started < 7200
            status.filter(has_text="Review the transcript").wait_for(timeout=500000 if long_test else 150000)
            field = form.locator("[name=transcript]")
            text = field.input_value()
            assert "minutes" in text.lower(), text
            if narration:
                end = 0
                for line in text.splitlines():
                    start, stop, words = line.split(maxsplit=2)
                    assert end <= float(start) < float(stop) <= 2700 and words.strip()
                    end = float(stop)
                print("Continuous speech", len(text), "characters, last cue ends at", end)
                assert end >= 2690
            if long_test:
                starts = [float(line.split()[0]) for line in text.splitlines()]
                assert min(starts) < 60 and max(starts) >= 2640, starts
                assert all(start < 60 or start >= 2640 for start in starts), starts
                print("Pause test passed", starts)
            print("Generated", len(text.splitlines()), "cues")
            form.locator("[data-import]").set_input_files({
                "name":"timed.srt", "mimeType":"text/plain",
                "buffer":b"1\n00:00:00,000 --> 00:00:02,000\nCaption one\n"
            })
            expect(field).to_have_value("0 2 Caption one")
            with owner.expect_download() as download:
                form.locator("[data-export]").click()
            assert download.value.path().read_text() == "WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nCaption one\n"
            form.locator("[data-undo]").click()
            assert field.input_value() == text
            field.fill(text.replace("studies sessions", "study sessions"))
            with owner.expect_navigation():
                form.locator("[name=publish]").click()
            student = signin("student@learnflow.demo")
            student.goto(f"{base}/course/{cid}")
            with student.expect_navigation():
                student.get_by_role("button", name="Enroll", exact=True).click()
            student.goto(f"{base}/lesson/{lid}")
            expect(student.locator("track")).to_have_js_property("readyState", 2)
            student.locator("video").evaluate("el=>el.currentTime=7")
            student.locator("[data-save]").click()
            student.reload()
            expect(student.locator("[data-resume]")).to_contain_text("0:07")
            student.locator("[data-resume]").click()
            assert student.locator("video").evaluate("el=>el.currentTime>=6.9")
            student.locator("video").evaluate("el=>el.pause()")
            student.locator("[data-clear]").click()
            expect(student.locator("[data-resume]")).to_be_hidden()
            student.goto(f"{base}/lesson/{lid}#transcript")
            expect(student.locator("[data-reader]")).to_have_js_property("open", True)
            student.locator("[data-reader] input").fill("minutes")
            assert "minutes" in student.locator("[data-cues] div:visible").first.inner_text().lower()
            student.locator("[data-reader] select").select_option("1.5")
            assert student.locator("video").evaluate("el=>el.playbackRate") == 1.5
            student.locator("[data-reader] input").fill("")
            student.locator("[data-cues] button").last.click()
            assert student.locator("video").evaluate("el=>el.currentTime") > 0
            with student.expect_download() as result:
                student.locator("[data-reader] .row button").click()
            assert "minutes" in result.value.path().read_text().lower()
            assert student.evaluate("document.documentElement.scrollWidth <= innerWidth")
            print("Video, caption track and transcript passed at 390px")
            # A missing track must leave the plain transcript searchable and downloadable.
            student.route("**/captions", lambda route: route.abort())
            student.reload()
            expect(student.locator("[data-reader]")).to_have_js_property("open", True)
            student.locator("[data-reader] input").fill("minutes")
            expect(student.locator("[data-cues] div:visible").first).to_contain_text("minutes", ignore_case=True)
            expect(student.locator("[data-cues] button")).to_have_count(0)
            # Simulate the 45-minute boundary without storing a large fixture.
            # Real decoding and recognition were exercised above on a short upload.
            owner.goto(f"{base}/builder/{cid}#lesson-{lid}")
            form.locator("[data-auto]").check()
            owner.evaluate("""() => {
                const channel = new Float32Array(16000 * 2700);
                window.OfflineAudioContext = class {
                    async decodeAudioData(){
                        return {sampleRate:16000,length:channel.length,duration:2700,
                                numberOfChannels:1,getChannelData:()=>channel};
                    }
                };
                window.sections = [];
                window.Worker = class {
                    postMessage({samples,offset,end}) {
                        window.sections.push([samples.byteLength,offset,end]);
                        setTimeout(()=>this.onmessage({data:{offset,end,
                          chunks:[{timestamp:[0,1],text:'sample'}]}}),0);
                    }
                    terminate() {}
                };
            }""")
            form.locator("[name=video]").set_input_files("static/lessons/variables.mp4")
            expect(form.locator("[name=transcript]")).to_have_value(
                "\n".join(f"{i} {i+1} sample" for i in range(0, 2700, 60)), timeout=30000)
            assert owner.evaluate("sections") == [[3840000,i,i+60] for i in range(0,2700,60)]
            print("Simulated 45-minute handoff passed with 45 bounded transfers")
            owner.evaluate("""() => {
                window.Worker = class {
                    postMessage({offset,end}) {
                        this.onmessage({data: offset ? {error:true} : {
                            offset,end,chunks:[{timestamp:[0,1],text:'partial'}]
                        }});
                    }
                    terminate() {}
                };
            }""")
            field.fill("Previous transcript")
            form.locator("[data-retry]").click()
            expect(status).to_contain_text("manually or retry")
            expect(field).to_have_value("Previous transcript")
            print("Failed second segment preserved the previous transcript")
            # Test the low-memory default without allocating a large recording.
            owner.add_init_script("Object.defineProperty(navigator,'deviceMemory',{value:1});")
            owner.reload()
            expect(form.locator("[data-auto]")).not_to_be_checked()
            field.fill("Edited captions")
            form.locator("[name=video]").set_input_files("static/lessons/variables.mp4")
            expect(form.locator("[data-stop]")).to_be_hidden()
            form.locator("[data-undo]").click()
            expect(field).to_have_value("Edited captions")
            student.unroute("**/captions")
            # Hold the final cue back while the learner searches the plain text.
            student.route("**/captions", lambda route: route.continue_(url=base+"/test-split.vtt"))
            student.reload(wait_until="domcontentloaded")
            try:
                student.wait_for_function("""() => {
                    const el = document.querySelector('track');
                    return el.readyState === 1 && el.track.cues?.length === 114;
                }""", timeout=10000)
                # Open after partial cues have arrived, not only before the request.
                reader = student.locator("[data-reader]")
                expect(reader).to_have_js_property("open", True)
                reader.locator("summary").click()
                expect(reader).to_have_js_property("open", False)
                reader.locator("summary").click()
                student.locator("[data-reader] input").fill("minutes")
                expect(student.locator("[data-cues] div").first).to_contain_text("minutes", ignore_case=True)
                expect(student.locator("[data-cues] button")).to_have_count(0)
                student.locator("[data-reader] input").fill("Segment 114")
            finally:
                release_last.set()
            expect(student.locator("track")).to_have_js_property("readyState", 2)
            expect(student.locator("[data-cues] button")).to_have_count(1)
            expect(student.locator("[data-cues] div").first).to_contain_text("Segment 114")
            expect(student.locator("[data-reader] input")).to_have_value("Segment 114")
            print("Partial caption stream upgraded to the final cue without losing the query")
            student.unroute("**/captions")
            body = "WEBVTT\n\n" + "\n\n".join(cues)
            student.route("**/captions", lambda route: route.fulfill(content_type="text/vtt", body=body))
            student.reload()
            expect(student.locator("[data-cues] button")).to_have_count(50)
            student.locator("[data-after]").click()
            student.locator("[data-after]").click()
            expect(student.locator("[data-cues] button")).to_have_count(15)
            student.locator("[data-before]").click()
            expect(student.locator("[data-cues] div").first).to_contain_text("Segment 50")
            student.locator("[data-reader] input").fill("Segment 114")
            expect(student.locator("[data-cues] button")).to_have_count(1)
            expect(student.locator("[data-cues] div").first).to_contain_text("Segment 114")
            print("Caption paging, search, low-memory default and unsaved text recovery passed")
            browser.close()
    finally:
        server.shutdown()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        check(temp)
