from datetime import datetime, timezone
from unittest.mock import Mock
from werkzeug.datastructures import MultiDict

from db import now
from planner import calendar
from test_phase1 import PlatformCase


class Planner(PlatformCase):
    def setUp(self):
        super().setUp()
        self.user = self.login()
        self.uid = self.user["id"]
        self.post(self.path)
        with self.s.tx() as t:
            self.teacher = t.one("SELECT id FROM users WHERE role='instructor'")["id"]

    def cohort(self, count=1):
        rid = self.s.enter(self.teacher, dict(action="create", title="Workshop"))
        code = self.s.room_action(self.teacher, rid, dict(action="issue"))
        self.s.enter(self.uid, dict(action="join", code=code))
        self.due = now() + 3600
        with self.s.tx(True) as t:
            for i in range(count):
                t.run("INSERT INTO tasks VALUES(?,?,?,?,?)",
                      (f"task{i}", rid, f"Assignment {i}!", "Private brief", self.due + i))
        return rid

    def test_calendar_scope_and_completion(self):
        rid = self.cohort()
        with self.s.tx(True) as t:
            self.s.deadline(t, self.first["id"], "2099-01-06")
            self.s.deadline(t, self.second["id"], "2005-01-01")
        response = self.c.get("/planner.ics")
        self.assertEqual(response.mimetype, "text/calendar")
        self.assertIn("no-store", response.headers["Cache-Control"])
        data = response.text.replace("\r\n ", "")
        self.assertEqual(data.count("BEGIN:VEVENT"), 2)
        self.assertIn("DTSTART;VALUE=DATE:20990106", data)
        self.assertIn("DTSTART:" + datetime.fromtimestamp(
            self.due, timezone.utc).strftime("%Y%m%dT%H%M%SZ"), data)
        self.assertIn("/cohorts/" + rid + "#task-task0", data)
        self.assertNotIn("Private brief", data)
        self.assertIn("2005-01-01", self.c.get("/planner?view=overdue").text)
        self.assertIn("2005-01-01", self.c.get("/").text)
        self.assertNotIn("2005-01-01", self.c.get("/planner").text)
        self.assertIn('id="task-task0"', self.c.get("/cohorts/" + rid).text)
        self.post(self.lesson, answer="75")
        self.s.room_action(self.teacher, rid, dict(action="block", id=self.uid))
        self.assertNotIn("VEVENT", self.c.get("/planner.ics").text)
        with self.s.tx(True) as t:
            t.run("UPDATE courses SET state='draft' WHERE id=?", (self.cid,))
        self.assertNotIn("2005-01-01", self.c.get("/planner?view=overdue").text)
        for path in ("/planner", "/planner.ics"):
            self.assertIn(self.app.test_client().get(path).status_code, (302, 403))
        self.login("instructor")
        self.assertEqual(self.c.get("/planner.ics").status_code, 403)

    def test_calendar_unicode_and_line_breaks(self):
        item = dict(day="2029-01-05", kind="lesson", id="a", overdue=False,
                    title="物理" * 60 + "\r\nBEGIN:VEVENT,one;two", parent="Demo", url="/lesson/a")
        data = calendar([item], "https://example.org", now())
        self.assertEqual(data.count("\r\nBEGIN:VEVENT"), 1)
        self.assertTrue(all(len(line.encode()) <= 75 for line in data.split("\r\n")))
        self.assertIn("物理" * 60 + r"  BEGIN:VEVENT\,one\;two", data.replace("\r\n ", ""))

    def test_deadline_paging_and_closed_work(self):
        self.cohort(22)
        with self.s.tx(True) as t:
            t.run("UPDATE tasks SET due=? WHERE id='task0'", (now() - 1,))
        page = self.c.get("/planner").text
        self.assertIn("Assignment 20!", page)
        self.assertNotIn("Assignment 21!", page)
        self.assertIn("Assignment 21!", self.c.get("/planner?page=1").text)
        self.assertIn("Submissions closed", self.c.get("/planner?view=overdue").text)
        self.assertNotIn("Assignment 0!", self.c.get("/planner.ics").text)
        self.assertEqual(self.c.get("/planner.ics").text.count("BEGIN:VEVENT"), 21)

    def test_submit_cancels_queued_reminder(self):
        rid = self.cohort(2)
        for uid in (self.uid, self.teacher):
            self.s.preferences(uid, MultiDict(dict(channel="email")))
        submit = dict(action="submit", body="My work")
        self.s.room_action(self.uid, rid, dict(submit, task="task0"))
        self.s.schedule()
        with self.s.tx() as t:
            jobs = t.all("SELECT uid,event FROM outbox WHERE event LIKE 'task:%'")
        self.assertEqual(jobs, [dict(uid=self.uid, event="task:task1")])
        self.s.room_action(self.uid, rid, dict(submit, task="task1"))
        sender = Mock()
        self.assertTrue(self.s.deliver_one("https://example.org", sender=sender))
        sender.assert_not_called()
        self.assertNotIn("Assignment 1!", self.c.get("/planner").text)
        self.assertNotIn("VEVENT", self.c.get("/planner.ics").text)

    def test_featured_lesson_precedes_an_ordinary_lesson_in_another_module(self):
        with self.s.tx() as t:
            owner = t.one("SELECT id FROM users WHERE role='owner'")["id"]
        self.s.catalog_admin(owner, dict(kind="lesson", id=self.second["id"],
                                        action="order", pos="2", featured="yes"))
        self.assertEqual(self.s.detail(self.cid, self.user)["resume"]["id"], self.second["id"])
        self.assertIn('href="/lesson/' + self.second["id"] + '"', self.c.get("/").text)

    def test_resume_skips_locked_final(self):
        with self.s.tx(True) as t:
            t.run("INSERT INTO files VALUES(?,?,?,?)", (self.first["id"], "assessment",
                  "text/plain", "!final\nPrompt|yes|no|maybe"))

        def check(lesson):
            course = next(r for r in self.s.catalog(self.user)[0] if r["id"] == self.cid)
            self.assertEqual(course["resume_id"], lesson["id"])
            self.assertEqual(self.s.detail(self.cid, self.user)["resume"]["id"], lesson["id"])
        check(self.second)
        self.post("/lesson/" + self.second["id"], answer="100")
        check(self.first)

    def test_results_filter_and_pass_rate(self):
        self.post(self.lesson, answer="74")
        self.post(self.lesson, answer="75")
        url = "/results?tab=theory&outcome="
        passed = self.c.get(url + "passed").text
        review = self.c.get(url + "review").text
        self.assertIn("Passed</strong>", passed)
        self.assertNotIn("Try again</strong>", passed)
        self.assertIn("Try again</strong>", review)
        self.assertNotIn("Passed</strong>", review)
        with self.s.tx(True) as t:
            t.log(self.teacher, "lesson quiz", self.first["id"] + " 8/10 written=1 pass=0")
            t.run("INSERT INTO audit VALUES(?,?,?,?,?)", ("previous", self.uid, "lesson quiz",
                  self.first["id"] + " 8/10 written=1 pass=0", now() - 10 * 86400))
        self.assertIn("Theory quiz (1/2)", self.c.get("/analytics?days=7").text)
        self.assertIn("Theory quiz (1/3)", self.c.get("/analytics?days=28").text)
        with self.s.tx(True) as t:
            t.run("UPDATE courses SET state='draft' WHERE id=?", (self.cid,))
        self.assertNotIn("Theory quiz (1/3)", self.c.get("/analytics").text)
        self.assertNotIn("Try again</strong>", self.c.get(url + "review").text)

    def test_deck_is_not_a_code_lab(self):
        with self.s.tx(True) as t:
            t.run("UPDATE lessons SET lab='deck:private-key' WHERE id=?", (self.first["id"],))
        self.assertNotIn(self.first["id"], [h["id"] for h in self.s.catalog(q="PyJudge")[1]])
        html = self.c.get("/?q=flashcards").text
        self.assertIn(self.lesson, html)
        self.assertNotIn("deck:private-key", html)

    def test_replayed_submission_keeps_reviews_and_stale_text_is_recoverable(self):
        rid = self.cohort()
        url = "/cohorts/" + rid
        form = dict(action="submit", task="task0", version="", body="First\r\nversion")
        result = self.post(url, **form)
        self.assertTrue(result.location.endswith("#task-task0"))
        wid = self.s.room(self.uid, rid)["works"][0]["id"]
        self.s.room_action(self.uid, rid, dict(action="open", id=wid))
        self.s.room_action(self.teacher, rid, dict(action="review", id=wid,
                           accuracy="5", clarity="4", evidence="3", comment="Nice proof"))
        self.assertEqual(self.post(url, **form).status_code, 303)
        stale = self.post(url, **dict(form, body="Unsaved <work>"))
        self.assertEqual(stale.status_code, 409)
        self.assertIn("Unsaved &lt;work&gt;", stale.text)
        self.assertIn("Nice proof", stale.text)
        self.assertIn("Shared with members", stale.text)
        self.assertIn('name="version" type="hidden" value="' + wid + '"', stale.text)
        saved = self.post(url, **dict(form, body="New draft", version=wid))
        self.assertEqual(saved.status_code, 303)
        self.assertFalse(self.s.room(self.teacher, rid)["works"])
        self.assertIn("New draft", self.c.get(url).text)
        with self.s.tx(True) as t:
            t.run("UPDATE tasks SET due=? WHERE room=?", (now() - 1, rid))
        current = self.s.room(self.uid, rid)["works"][0]["id"]
        late = self.post(url, **dict(form, body="Late work", version=current))
        self.assertEqual(late.status_code, 409)
        self.assertIn("Late work", late.text)
        self.assertNotIn("Late work", self.c.get(url).text)

    def test_delayed_worker_fallback_is_private_and_does_not_send(self):
        rid = self.cohort(2)
        self.s.preferences(self.uid, MultiDict(dict(channel="inapp")))
        self.s.room_action(self.uid, rid, dict(action="submit", task="task1", body="Done"))
        with self.s.tx(True) as t:
            t.run("INSERT INTO reminder_status VALUES(1,'run',?,?,0)", (now()-7400, now()-7300))
            t.run("INSERT INTO study_reviews VALUES(?,?,?,?,?,?)", (self.uid,"a",now()-1,1,1,250))
            t.run("INSERT INTO study_reviews VALUES(?,?,?,?,?,?)", (self.teacher,"b",now()-1,1,1,250))
        html = self.c.get("/notifications").text
        self.assertIn("Scheduled reminders may be delayed", html)
        self.assertIn("Assignments due in the next 24 hours · 1", html)
        self.assertIn("Flashcards · Due · 1", html)
        with self.s.tx(True) as t:
            self.assertFalse(t.one("SELECT 1 FROM outbox"))
            t.run("UPDATE reminder_status SET completed=? WHERE id=1", (now(),))
        self.assertNotIn("Scheduled reminders may be delayed", self.c.get("/notifications").text)
