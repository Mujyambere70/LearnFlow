import hashlib
import re
from io import BytesIO

import lesson_media
from db import key, now
from test_phase1 import PlatformCase


class CourseTools(PlatformCase):
    def setUp(self):
        super().setUp()
        self.revision = "/study/revision/" + self.cid
        self.checks = "/builder/" + self.cid + "/checks"

    def choices(self):
        with self.s.tx(True) as t:
            for lesson, text in [
                (self.first, "\n".join(f"Item {i}?|yes|no|maybe" for i in range(11))),
                (self.second, "!final\nPrivate exam?|abc|def|ghi")
            ]:
                t.run("INSERT INTO files VALUES(?,'assessment','text/plain',?)", (lesson["id"], text))

    def test_revision_is_private_uncredited_and_current(self):
        self.choices()
        student = self.login()
        self.assertEqual(self.c.get(self.revision).status_code, 404)
        self.post(self.path)
        self.assertIn(self.revision, self.c.get(self.path).text)
        self.assertIn(self.revision, self.c.get("/study/practice").text)
        html = self.c.get(self.revision).text
        self.assertNotIn("Private exam?", html)
        self.assertNotIn("Item 10?", html)
        self.assertIn("Item 10?", self.c.get(self.revision + "?page=1").text)
        self.assertEqual(self.c.get(self.revision + "?page=2").status_code, 404)
        data = {"answer"+str(i): "yes" for i in range(10)}
        data.update(answer0="no", revision=re.search('name="revision" value="([a-f0-9]+)"', html)[1])
        self.assertIn("9 / 10", self.post(self.revision, **data).text)
        self.assertEqual(self.post(self.revision, **(data | dict(answer0="bad"))).status_code, 400)
        with self.s.tx(True) as t:
            self.assertFalse(t.one("SELECT 1 FROM completions WHERE uid=?", (student["id"],)))
            self.assertFalse(t.one("SELECT 1 FROM rewards WHERE uid=?", (student["id"],)))
            t.run("UPDATE files SET content=replace(content,'yes|no','no|yes') WHERE kind='assessment'")
        self.assertEqual(self.post(self.revision, **data).status_code, 409)
        with self.s.tx(True) as t:
            t.run("UPDATE courses SET state='draft' WHERE id=?", (self.cid,))
        self.assertEqual(self.post(self.revision, **data).status_code, 404)

    def test_checks_missing_part_quiz_and_unavailable_lab(self):
        self.choices()
        self.login("instructor")
        with self.s.tx(True) as t:
            lesson_media.store_video(t, self.first["id"], 6, BytesIO(b"sample"))
            t.run("UPDATE lessons SET lab='code:retired' WHERE id=?", (self.first["id"],))
        html = self.c.get(self.checks).text
        self.assertIn("Practice unavailable", html)
        self.assertIn("Missing timed captions", html)
        self.assertNotIn("Incomplete video", html)
        with self.s.tx(True) as t:
            t.run("DELETE FROM files WHERE kind LIKE 'part:%'")
        self.assertIn("Incomplete video", self.c.get(self.checks).text)
        export = self.c.get(self.checks + ".csv")
        self.assertEqual(export.mimetype, "text/csv")
        self.assertIn("Incomplete video", export.text)
        self.assertNotIn("Private exam?", export.text)
        self.post("/logout")
        self.login()
        self.assertEqual(self.c.get(self.checks + ".csv").status_code, 403)

    def test_certificate_gap_and_author_scope(self):
        self.login("instructor")
        with self.s.tx(True) as t:
            t.run("UPDATE lessons SET question='',answer='',lab='code:howler' WHERE mid=?", (self.first["mid"],))
            t.run("UPDATE lessons SET question='',answer='',lab='code:howler' WHERE id=?", (self.second["id"],))
        self.assertIn("Add a server-checked quiz", self.c.get(self.checks).text)
        with self.s.tx(True) as t:
            t.run("UPDATE courses SET owner=(SELECT id FROM users WHERE role='owner') WHERE id=?", (self.cid,))
        self.assertEqual(self.c.get(self.checks).status_code, 403)

    def test_grade_denominator_and_new_check_history_survive_restore(self):
        uid = self.login()["id"]
        self.post(self.path)
        source = "def solve(text):\n    return text.upper()"
        ticket = [uid, "howler", self.s.problem_for("howler")["revision"],
                  hashlib.sha256(source.encode()).hexdigest(), key()]
        self.s.submit_code(uid, dict(problem="howler", source=source, ms=20,
                                     passed=[False, True, False, True]), ticket)
        with self.s.tx(True) as t:
            t.run("UPDATE lessons SET lab='code:howler' WHERE id=?", (self.first["id"],))
            owner = t.one("SELECT id,role FROM users WHERE role='owner'")
            for passed, total in [(3, 3), (6, 8)]:
                t.run("INSERT INTO code_submissions VALUES(?,?,?,?,?,?,?,?)",
                      (key(), uid, "howler", source, passed, total, 11, now()))
        grade, = self.s.lab_grades(owner, "howler")
        self.assertEqual((grade["score"], grade["total"]), (3, 3))
        self.assertIn("1, 3", self.c.get("/code/howler/history").text)
        blob = self.s.backup(owner["id"])
        with self.s.tx(True) as t:
            t.run("DELETE FROM submission_checks")
            t.run("INSERT INTO preferences VALUES(?,'push','example','device')", (uid,))
            t.run("INSERT INTO push_checks VALUES('device','pending',?,0)", (now()+30,))
        self.s.restore(owner["id"], blob)
        with self.s.tx() as t:
            self.assertFalse(t.one("SELECT * FROM push_checks WHERE token='device'"))
        results = self.s.submission_history(uid, "howler", 0, "", "")["attempts"]
        self.assertEqual([r["failed"] for r in results if r["revision"]], [[1, 3]])

    def test_navigation_and_locale(self):
        self.login()
        self.post(self.path)
        second = "/lesson/" + self.second["id"]
        self.assertIn('rel="next" href="'+second+'"', self.c.get(self.lesson).text)
        self.assertIn('rel="prev" href="'+self.lesson+'"', self.c.get(second).text)
        for target in (self.path, self.lesson, self.revision, "/study/practice", "/learning"):
            self.assertEqual(self.post("/language", lang="ru", return_to=target).location, target)
        result = self.post("/language", lang="en", return_to=self.revision, page="1")
        self.assertEqual(result.location, self.revision + "?page=1")
        for target in ("//other.example", "/login/../logout", "/auth/callback", "/lesson/abc?next=1"):
            self.assertEqual(self.post("/language", lang="en", return_to=target).location, "/")

    def test_resume_skips_removed_sources_and_hides_old_prompts(self):
        uid = self.login()["id"]
        self.s.add_question(uid, dict(topic="Python", question="Variable?", answer="x"))
        valid = self.s.start_attempt(uid, dict(mode="topic", topic="Python"))
        with self.s.tx(True) as t:
            for _ in range(6):
                t.run("INSERT INTO attempts(id,uid,mode,payload,started) VALUES(?,?,?,?,?)",
                      (key(), uid, "topic:removed", '[["Question","value"]]', now()+1))
        self.assertEqual([r["id"] for r in self.s.open_practice(uid)], [valid])
        self.s.attempt(uid, valid, dict(answer0="x"))
        with self.s.tx(True) as t:
            t.run("UPDATE attempts SET finished=? WHERE id=?", (now()-86401,valid))
        view = self.s.attempt(uid, valid)
        self.assertEqual(view["questions"], [])
        self.assertEqual(view["result"]["score"], 1)
