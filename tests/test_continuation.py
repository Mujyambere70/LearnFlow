from test_phase1 import PlatformCase
from db import Invalid, Missing, now, TABLES
from planner import pending


class PracticeSets(PlatformCase):
    def setUp(self):
        super().setUp()
        self.uid = self.login()["id"]
        self.post(self.path)
        self.practice = "/study/practice"

    def test_complete_course_bank_and_retry(self):
        with self.s.tx(True) as t:
            t.run("UPDATE lessons SET answer='protected-written-value' WHERE id=?", (self.second["id"],))
            for i in range(40):
                t.run("INSERT INTO lessons VALUES(?,?,?,?,?,?,?,?,?)", (
                    str(i), self.first["mid"], "More lessons", i+30, "", "",
                    f"Question {i}?", f"Response {i}", ""))
        html = self.c.get(self.practice).text
        self.assertIn("41–42 / 42", html)
        sets = []
        for i in range(3):
            response = self.post(self.practice, action="start", mode="course",
                                 selection=f"{i}:{self.cid}")
            self.assertEqual(response.status_code, 303)
            aid = response.location.split("=")[-1]
            sets.extend(self.s.attempt(self.uid, aid)["questions"])
        self.assertEqual(len(set(sets)), 42)
        self.assertIn(aid, self.c.get(self.practice).text)
        with self.s.tx(True) as t:
            answer = t.one("SELECT answer FROM lessons WHERE question=?", (sets[-1],))["answer"]
        result = self.post(self.practice, action="finish", id=aid, answer1=answer)
        self.assertIn("Retry missed questions", self.c.get(result.location).text)
        second = self.post(self.practice, action="retry_missed", id=aid)
        self.assertEqual(second.status_code, 303)
        retry_id = second.location.split("=")[-1]
        self.assertEqual(self.s.attempt(self.uid, retry_id)["questions"], [sets[-2]])
        self.assertEqual(self.s.attempt(self.uid, aid)["result"]["score"], 1)
        retry_page = self.c.get(second.location).text
        self.assertNotIn("Response 39", retry_page)
        self.assertNotIn("protected-written-value", retry_page)
        with self.s.tx(True) as t:
            t.run("UPDATE courses SET state='draft' WHERE id=?", (self.cid,))
        self.assertNotIn(retry_id, self.c.get(self.practice).text)
        self.assertEqual(self.post(self.practice, action="retry_missed", id=aid).status_code, 403)
        self.assertNotIn("Retry missed questions", self.c.get(result.location).text)

    def test_retry_is_bound_to_learner_time_and_kind(self):
        aid = self.s.start_attempt(self.uid, dict(mode="course", cid=self.cid))
        self.s.attempt(self.uid, aid, {})
        with self.s.tx(True) as t:
            other = t.one("SELECT id FROM users WHERE role='instructor'")["id"]
            t.run("UPDATE attempts SET finished=? WHERE id=?", (now()-86401, aid))
        for uid in (self.uid, other):
            with self.assertRaises(Missing):
                self.s.retry_missed(uid, aid)
        deck = self.s.start_deck(self.uid, "academic")
        self.s.attempt(self.uid, deck, {})
        with self.assertRaises(Missing):
            self.s.retry_missed(self.uid, deck)
        with self.assertRaises(Invalid):
            self.s.start_attempt(self.uid, dict(mode="course", selection="-1:"+self.cid))

    def test_long_topic_with_colon_and_legacy_client(self):
        for i in range(25):
            self.s.add_question(self.uid, dict(topic="Unit: 3", question=f"Q{i:02}", answer="Yes"))
        self.assertIn("21–25 / 25", self.c.get(self.practice).text)
        first = self.s.start_attempt(self.uid, dict(mode="topic", topic="Unit: 3"))
        second = self.s.start_attempt(self.uid, dict(mode="topic", selection="1:Unit: 3"))
        self.assertEqual(len(self.s.attempt(self.uid, first)["questions"]), 20)
        self.assertEqual(self.s.attempt(self.uid, second)["questions"], [f"Q{i}" for i in range(20, 25)])
        self.assertEqual(self.post(self.practice, mode="topic", action="start",
                                   selection="4:Unit: 3").status_code, 400)

    def test_planner_keeps_counts_on_empty_pages(self):
        with self.s.tx(True) as t:
            self.s.deadline(t, self.first["id"], "2020-01-01")
            self.s.deadline(t, self.second["id"], "2099-01-01")
            for view in ("upcoming", "overdue"):
                self.assertEqual(pending(t, self.uid, now(), view=view, page=1), ([], 2, 1))
            future, total, late = pending(t, self.uid, now(), view="upcoming")
            self.assertEqual((len(future), total, late), (1, 2, 1))
            self.assertEqual(future[0]["id"], self.second["id"])
            t.run("DELETE FROM deadlines")
            self.assertEqual(pending(t, self.uid, now()), ([], 0, 0))

    def test_overdue_pages_are_newest_first(self):
        with self.s.tx(True) as t:
            teacher = t.one("SELECT id FROM users WHERE role='instructor'")["id"]
        room = self.s.enter(teacher, dict(action="create", title="Python"))
        code = self.s.room_action(teacher, room, dict(action="issue"))
        self.s.enter(self.uid, dict(action="join", code=code))
        stamp = now()
        with self.s.tx(True) as t:
            for n in range(45):
                t.run("INSERT INTO tasks VALUES(?,?,?,?,?)",
                      (str(n),room,"Practice","Exercise",stamp-n))
            for page in range(3):
                rows, total, late = pending(t, self.uid, stamp, view="overdue", page=page)
                self.assertEqual((total, late), (45, 45))
                self.assertEqual([int(r["id"]) for r in rows], list(range(45))[page*20:page*20+20])
        today = self.s.today(self.uid)
        self.assertEqual(today["overdue_count"], 45)
        self.assertEqual(len(today["overdue"]), 3)


class AdminPaging(PlatformCase):
    def test_database_and_audit_pages_and_access(self):
        self.login()
        self.assertEqual(self.c.get("/admin?table=audit&page=1").status_code, 403)
        self.assertEqual(self.c.get("/admin/audit?page=1").status_code, 403)
        uid = self.login("admin")["id"]
        with self.s.tx(True) as t:
            for n in range(205):
                t.log(uid, "unit event", f"Record {n}!", event_id=f"entry-{n:03}")
            t.log("other", "unit event", "Hidden event")
        for table in TABLES:
            with self.subTest(table=table):
                self.s.dashboard(table, actor=uid)
        a = self.s.dashboard("audit", actor=uid)
        b = self.s.dashboard("audit", actor=uid, page=1)
        self.assertTrue(a["more"])
        self.assertEqual(len(a["rows"]), 150)
        self.assertFalse({r["id"] for r in a["rows"]} & {r["id"] for r in b["rows"]})
        self.assertIn("page=1#database", self.c.get("/admin?table=audit").text)
        url = "/admin/audit?event=unit+event&actor=" + uid
        first = self.c.get(url).text
        last = self.c.get(url+"&page=2").text
        self.assertIn("Record 204!", first)
        self.assertNotIn("Record 0!", first)
        self.assertIn("Record 0!", last)
        self.assertNotIn("Hidden event", first+last)
        self.assertIn("page=1", last)
