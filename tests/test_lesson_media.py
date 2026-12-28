from io import BytesIO
from pathlib import Path
from werkzeug.datastructures import MultiDict

from db import Invalid
from lesson_media import parse
from test_phase1 import PlatformCase, PASSWORD


class LessonMedia(PlatformCase):
    def setUp(self):
        super().setUp()
        self.owner = self.login("admin")["id"]
        self.edit = "/builder/" + self.cid
        self.data = {k: self.first[k] for k in ("id", "mid", "title", "notes", "pos", "question", "answer")}
        self.data.update(action="lesson", publish="1", speech_language="en")

    def save(self, **changes):
        return self.post(self.edit, **(self.data | changes)).status_code

    def video(self):
        return BytesIO(Path("static/lessons/variables.mp4").read_bytes()), "lesson.mp4"

    def test_owner_edit_publish_and_private_tracks(self):
        self.assertIn(self.edit, self.c.get("/builder").text)
        self.assertEqual(self.save(video=self.video(), transcript="0 3.25 A <script>\n3.25 6 Study"), 302)
        self.assertIn("A &lt;script&gt;", self.c.get(self.edit).text)
        self.assertIn("Lesson video", self.c.get(self.path).text)
        self.post("/logout")
        self.login()
        track = self.lesson + "/captions"
        self.assertEqual(self.c.get(track).status_code, 403)
        self.post(self.path)
        self.assertEqual(self.c.get(self.lesson + "/transcript").status_code, 404)
        response = self.c.get(track)
        self.assertEqual(response.mimetype, "text/vtt")
        self.assertIn("00:00:03.250", response.text)
        self.assertIn("&lt;script&gt;", response.text)
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertIn(track, self.c.get(self.lesson).text)
        self.assertEqual(self.c.get(self.lesson+"/video", headers={"Range":"bytes=0-9"}).status_code, 206)
        self.assertEqual(self.save(remove_video="on"), 403)

    def test_replacement_and_removal(self):
        self.assertEqual(self.save(transcript="orphan"), 400)
        self.assertEqual(self.save(video=self.video(), transcript="First"), 302)
        self.assertEqual(self.save(transcript="Corrected"), 302)
        self.assertIn("Corrected", self.c.get(self.lesson).text)
        self.assertEqual(self.save(video=self.video()), 302)
        self.assertNotIn("Corrected", self.c.get(self.lesson).text)
        self.assertEqual(self.save(remove_video="on"), 302)
        self.assertEqual(self.c.get(self.lesson + "/video").status_code, 404)

    def test_move_lesson_limited_to_course(self):
        self.assertEqual(self.save(mid=self.second["mid"]), 302)
        other = next(c["id"] for c in self.s.catalog()[0] if c["id"] != self.cid)
        foreign = self.s.detail(other, None)["lessons"][0]
        self.assertEqual(self.save(mid=foreign["mid"]), 403)
        self.assertEqual(self.save(id=foreign["id"]), 403)
        self.post("/logout")
        self.login("instructor")
        self.assertEqual(self.save(), 403)

    def test_manager_grants(self):
        uid = self.s.register(dict(name="Editor", email="editor@learnflow.demo", password=PASSWORD), "manager")
        self.post("/logout")
        self.login("editor")
        self.assertEqual(self.save(), 403)
        self.s.team(self.owner, MultiDict(dict(id=uid, action="matrix", ability=["catalog.manage"],
                                               current_password=PASSWORD)))
        self.login("editor")
        self.assertEqual(self.save(video=self.video(), transcript="A lesson"), 302)
        self.s.team(self.owner, MultiDict(dict(id=uid, action="matrix", current_password=PASSWORD)))
        self.login("editor")
        self.assertEqual(self.save(remove_video="on"), 403)
        self.assertEqual(self.c.get(self.edit).status_code, 403)

    def test_incomplete_video_rejected(self):
        for partial in (b"\x00\x00\x00\x0cftypisom", self.video()[0].read()[:-10]):
            self.assertEqual(self.save(video=(BytesIO(partial), "broken.mp4")), 400)

    def test_caption_validation(self):
        for text in ("3 2 backwards", "0 2 first\n1 3 overlap", "0 3 first\ninvalid"):
            with self.assertRaises(Invalid):
                parse(text)
        self.assertEqual(self.save(video=self.video(), transcript="0 2 hello", speech_language="xx"), 400)
        self.assertEqual(self.c.get(self.lesson + "/video").status_code, 404)
