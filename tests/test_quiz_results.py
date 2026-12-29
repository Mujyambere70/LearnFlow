import json
from db import key, now
from test_phase1 import PlatformCase


class QuizResults(PlatformCase):
    def setUp(self):
        super().setUp()
        self.user = self.login()
        self.results = self.path + "/results"
        self.lid = self.first["id"]

    def test_receipt_and_retry(self):
        self.post(self.path)
        with self.s.tx(True) as t:
            t.run("INSERT INTO files VALUES(?,?,?,?)", (
                self.lid, "assessment", "text/plain", "Pick one|yes|no|maybe"))
        wrong = self.post(self.lesson, answer="75", choice1="no")
        self.assertIn('href="#choice1"', wrong.text)
        self.assertIn('value="no" selected', wrong.text)
        receipt = self.post(self.lesson, answer="75", choice1="yes").location
        self.assertIn("#quiz-result", receipt)
        for _ in range(2):
            html = self.c.get(receipt).text
            self.assertIn('id="quiz-result"', html)
            self.assertIn("1 / 1", html)
            self.assertIn("Passed", html)
        self.assertEqual(len(self.s.quiz_results(self.user, self.cid)["results"]), 2)
        self.assertNotIn("quiz-result", self.app.test_client().get(receipt).text)
        self.assertIn("Try again", self.c.get(self.results).text)
        self.assertNotIn("Try again", self.c.get(self.results+"?lesson="+self.second["id"]).text)

    def test_owner_and_isolation(self):
        self.assertEqual(self.c.get(self.results).status_code, 403)
        self.post(self.path)
        self.assertIn("Try again", self.post(self.lesson, answer="wrong").text)
        receipt = self.post(self.lesson, answer="75").location
        self.assertIn("Written answer", self.c.get(receipt).text)
        with self.s.tx(True) as t:
            other = t.one("SELECT id FROM users WHERE role='instructor'")["id"]
            t.run("INSERT INTO enrollments VALUES(?,?,?)", (other, self.cid, now()))
            rid = t.log(other, "lesson quiz", self.lid + " 19/22 written=1 pass=0")
        self.assertNotIn("19 / 22", self.c.get(self.results+"?uid="+other).text)
        self.assertNotIn("19 / 22", self.c.get(self.path+"?result="+rid).text)
        self.login("instructor")
        self.assertEqual(self.c.get(self.results).status_code, 403)
        self.login("admin")
        self.assertIn(self.results, self.c.get("/admin/catalog").text)
        page = self.c.get(self.results)
        self.assertIn("19 / 22", page.text)
        self.assertIn("#lesson-"+self.lid, page.text)
        self.assertNotIn("19 / 22", self.c.get(self.results+"?learner=%25").text)
        self.assertIn("Preview", self.c.get(self.results+"?lesson="+self.lid).text)
        self.assertEqual(page.headers["Cache-Control"], "no-store")
        self.assertEqual(self.post(self.results).status_code, 405)

    def test_private_practice_history(self):
        self.post(self.path)
        with self.s.tx(True) as t:
            t.run("UPDATE lessons SET lab='code:howler' WHERE id=?", (self.lid,))
            t.run("INSERT INTO code_submissions VALUES(?,?,?,?,?,?,?,?)",
                  (key(), self.user["id"], "howler", "PRIVATE_SOURCE", 2, 4, 33, now()))
            t.run("UPDATE lessons SET lab='deck:cards' WHERE id=?", (self.second["id"],))
            t.run("INSERT INTO attempts VALUES(?,?,?,?,?,?,?)", (key(), self.user["id"],
                  "deck:cards:"+self.second["id"], "PRIVATE_CARDS", now(), now(),
                  json.dumps(dict(score=1, correct=[True, False]))))
        page = self.c.get(self.results).text
        self.assertIn("2 / 4", page)
        self.assertIn("1 / 2", page)
        self.assertNotIn("PRIVATE_", page)
