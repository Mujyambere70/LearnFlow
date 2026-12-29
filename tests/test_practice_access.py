from db import Missing, now
from test_phase1 import PlatformCase


class PracticeAccess(PlatformCase):
    def setUp(self):
        super().setUp()
        self.uid = self.login()["id"]
        self.post(self.path)

    def test_final_excluded_and_changed_key_invalidates_open_quiz(self):
        with self.s.tx(True) as t:
            t.run("INSERT INTO files VALUES(?,?,?,?)", (self.second["id"], "assessment",
                  "text/plain", "!final\nPrivate|a|b|c"))
        aid = self.s.start_attempt(self.uid, dict(mode="course", cid=self.cid))
        self.assertEqual(self.s.attempt(self.uid, aid)["questions"], [self.first["question"]])
        self.assertNotIn("answer", self.s.course_material(self.uid, self.cid)[0])
        with self.s.tx(True) as t:
            t.run("UPDATE lessons SET answer='updated' WHERE id=?", (self.first["id"],))
        with self.assertRaises(Missing):
            self.s.attempt(self.uid, aid, dict(answer0="75"))

    def test_unpublished_deck_blocks_open_work_but_keeps_scores(self):
        lid = self.first["id"]
        with self.s.tx(True) as t:
            t.run("UPDATE lessons SET lab='deck:academic' WHERE id=?", (lid,))
        done, pending = [self.s.start_deck(self.uid, "academic", lid) for _ in range(2)]
        self.s.attempt(self.uid, done, {})
        with self.s.tx(True) as t:
            t.run("UPDATE courses SET state='draft' WHERE id=?", (self.cid,))
        self.assertEqual(self.c.get("/study/practice?attempt="+pending).status_code, 403)
        with self.assertRaises(PermissionError):
            self.s.attempt(self.uid, pending, {})
        self.assertEqual(self.s.attempt(self.uid, done)["questions"], [])
        self.assertEqual(self.s.attempt(self.uid, done)["result"]["score"], 0)

    def test_duplicate_finish_returns_original_result(self):
        aid = self.s.start_attempt(self.uid, dict(mode="academic"))
        first = self.post("/study/practice", action="finish", id=aid)
        again = self.post("/study/practice", action="finish", id=aid, answer0="replay")
        self.assertEqual(again.status_code, 303)
        self.assertEqual(again.location, first.location)
        with self.s.tx() as t:
            self.assertEqual(t.one("SELECT count(*) n FROM quiz_events WHERE id=?", (aid,))["n"], 1)

    def test_expiry_without_starting_another_attempt(self):
        aid = self.s.start_attempt(self.uid, dict(mode="academic"))
        with self.s.tx(True) as t:
            t.run("UPDATE attempts SET started=? WHERE id=?", (now()-90000, aid))
        with self.assertRaises(Missing):
            self.s.attempt(self.uid, aid, {})
        page = self.c.get("/study/practice?attempt="+aid)
        self.assertEqual(page.status_code, 404)
        self.assertIn("/results?tab=study", page.text)

    def test_course_withdrawal_blocks_further_grading(self):
        aid = self.s.start_attempt(self.uid, dict(mode="course", cid=self.cid))
        with self.s.tx(True) as t:
            t.run("DELETE FROM enrollments WHERE uid=? AND cid=?", (self.uid, self.cid))
        with self.assertRaises(PermissionError):
            self.s.attempt(self.uid, aid, {})
        with self.s.tx() as t:
            self.assertIsNone(t.one("SELECT 1 FROM quiz_events WHERE id=?", (aid,)))


class ReminderChecks(PlatformCase):
    def setUp(self):
        super().setUp()
        self.uid = self.login()["id"]

    def test_channels_enforced_and_saved_only_once(self):
        from unittest.mock import patch
        with patch("ecosystem_views.configured_channels", return_value={"inapp"}):
            self.assertEqual(self.post("/notifications", action="preferences", channel="email").status_code, 400)
            saved = self.post("/notifications", action="preferences", channel="inapp")
            self.assertIn('role="status">Saved', self.c.get(saved.location).text)
            self.assertNotIn('role="status">Saved', self.c.get("/notifications?saved=1").text)
            self.assertEqual(self.s.alerts(self.uid)["enabled"], {"inapp"})

    def test_due_count_refreshed_and_old_job_cancelled(self):
        self.post("/notifications", action="preferences", channel="inapp")
        stamp = now()
        with self.s.tx(True) as t:
            for card in ("a", "b", "c"):
                t.run("INSERT INTO study_reviews VALUES(?,?,?,?,?,?)",
                      (self.uid, card, stamp, 1, 1, 250))
        self.s.schedule(stamp)
        with self.s.tx(True) as t:
            t.run("DELETE FROM study_reviews WHERE uid=? AND card='c'", (self.uid,))
        self.s.deliver_one("https://example.org", stamp)
        self.assertIn("2 flashcards", self.s.alerts(self.uid)["messages"][0]["body"])
        self.s.schedule(stamp + 86400)
        self.s.deliver_one("https://example.org", stamp + 172800)
        self.assertEqual(len(self.s.alerts(self.uid)["messages"]), 1)

    def test_worker_status_and_interruption(self):
        from unittest.mock import patch
        from reminder_worker import cycle
        from store import Store
        owner = self.login("admin")
        self.assertIn("Waiting for the first scheduled check", self.c.get("/admin").text)
        cycle(self.app)
        Store(self.s.url)
        details = self.s.dashboard(actor=owner["id"])
        self.assertIsNotNone(details["worker"]["completed"])
        self.assertNotIn("run_id", details["worker"])
        self.assertIn("Last completed batch", self.c.get("/admin").text)
        with self.s.tx(True) as t:
            t.run("UPDATE reminder_status SET completed=?", (now()-9000,))
        with patch.object(self.s, "schedule", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                cycle(self.app)
        self.assertIn("past two hours", self.c.get("/admin").text)
