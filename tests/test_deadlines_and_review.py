import csv
from datetime import datetime, timezone
from io import StringIO
from unittest.mock import patch

from werkzeug.datastructures import MultiDict

from db import key, now
from test_phase1 import PlatformCase, PASSWORD


class DeadlinesAndReview(PlatformCase):
    def setUp(self):
        super().setUp()
        self.uid = self.login()["id"]
        self.post(self.path)
        self.lid = self.first["id"]
        self.report = f"/builder/{self.cid}/progress/{self.lid}/questions"
        with self.s.tx() as t:
            self.teacher = t.one("SELECT id FROM users WHERE role='instructor'")["id"]

    def attempt(self):
        with self.s.tx(True) as t:
            t.run("INSERT INTO files VALUES(?,?,?,?)", (
                self.lid, "assessment", "text/plain",
                "=Bad <tag>|private key|blue|pink\nSecond prompt|yes|no|maybe"))
        form = dict(attempt_id=key(), answer="wrong", choice1="blue", choice2="yes")
        self.assertIn("Try again", self.post(self.lesson, **form).text)
        return self.post(self.lesson, **form).location

    def test_receipt_prompts_follow_current_questions(self):
        url = self.attempt()
        page = self.c.get(url).text
        self.assertIn('Questions to review', page)
        self.assertIn('#written-answer', page)
        self.assertIn('=Bad &lt;tag&gt;', page)
        self.assertIn('#choice1', page)
        for word in ("private key", "Second prompt", "blue"):
            self.assertNotIn(word, page)
        with self.s.tx(True) as t:
            t.run("UPDATE lessons SET answer='new' WHERE id=?", (self.lid,))
        old = self.c.get(url).text
        self.assertIn("1 / 2", old)
        self.assertIn("Question details are unavailable", old)
        self.assertNotIn("#choice1", old)

    def test_question_totals_retries_revisions_and_scope(self):
        self.attempt()
        self.post(self.lesson, answer="75", choice1="pink", choice2="yes")
        self.post(self.lesson, answer="75", choice1="private key", choice2="yes")
        for url in (self.report, self.report+".csv"):
            self.assertEqual(self.c.get(url).status_code, 403)
        self.login("instructor")
        self.assertIn("Question analysis", self.c.get(self.report).text)

        def rows():
            response = self.c.get(self.report+".csv")
            self.assertEqual(response.status_code, 200)
            self.assertIn("no-store", response.headers["Cache-Control"])
            self.assertNotIn("private key", response.text)
            self.assertNotIn(self.uid, response.text)
            return list(csv.reader(StringIO(response.text)))[1:]

        first, written, second = rows()
        self.assertTrue(first[1].startswith("'="))
        self.assertEqual(first[2:], ["3","2","1","1"])
        self.assertEqual(written[2:], ["3","1","1","1"])
        self.assertEqual(second[2:], ["3","0","1","0"])
        with self.s.tx(True) as t:
            t.run("UPDATE users SET active=0 WHERE id=?", (self.uid,))
        self.assertEqual(rows()[0][2:], ["0"]*4)
        other = self.s.register(dict(name="Other", email="author@example.org", password=PASSWORD),
                                "instructor")
        with self.s.tx(True) as t:
            t.run("UPDATE users SET active=1 WHERE id=?", (self.uid,))
            t.run("UPDATE files SET content=? WHERE lid=? AND kind='assessment'",
                  ("Changed|yes|no|maybe",self.lid))
        self.assertEqual(rows()[0][2:], ["0"]*4)
        with self.s.tx(True) as t:
            t.run("UPDATE courses SET owner=? WHERE id=?", (other,self.cid))
        self.assertEqual(self.c.get(self.report+".csv").status_code, 403)
        self.login("admin")
        self.assertIn("Changed", rows()[1])

    def test_unversioned_scores_are_still_readable(self):
        with self.s.tx(True) as t:
            old = t.log(self.uid,"lesson quiz",self.lid+" 1/2 written=1 missed=2 pass=0")
        page = self.c.get(self.path+"?result="+old).text
        self.assertIn("1 / 2",page)
        self.assertIn("Question details are unavailable",page)
        self.assertNotIn("#choice2",page)

    def room(self):
        rid = self.s.enter(self.teacher, dict(action="create", title="Revision group"))
        code = self.s.room_action(self.teacher, rid, dict(action="issue"))
        self.s.enter(self.uid, dict(action="join", code=code))
        self.due = now()+1800
        with self.s.tx(True) as t:
            t.run("INSERT INTO tasks VALUES(?,?,?,?,?)", ("hw",rid,"Calculus","Integrate",self.due))
        self.rid = rid
        self.url = "/cohorts/"+rid
        self.extend = dict(action="extend",task="hw",due="2098-05-06T15:30",previous=str(self.due))
        self.future = int(datetime(2098,5,6,15,30,tzinfo=timezone.utc).timestamp())

    def test_extension_preserves_reviews_and_blocks_conflicts(self):
        self.room()
        self.assertEqual(self.post(self.url, **self.extend).status_code,403)
        self.s.room_action(self.uid,self.rid,dict(action="submit",task="hw",body="My solution"))
        with self.s.tx() as t:
            wid = t.one("SELECT id FROM work WHERE task='hw'")["id"]
        self.s.room_action(self.uid,self.rid,dict(action="open",id=wid))
        self.s.room_action(self.teacher,self.rid,dict(action="review",id=wid,accuracy=5,
                           clarity=4,evidence=5,comment="Good work"))
        self.login("instructor")
        self.assertEqual(self.post(self.url, **dict(self.extend,due="2001-01-01T01:00")).status_code,400)
        self.assertEqual(self.post(self.url, **dict(self.extend,task="other")).status_code,404)
        self.assertEqual(self.post(self.url, **self.extend).location,self.url+"#task-hw")
        conflict = self.post(self.url, **dict(self.extend,due="2099-01-01T12:00"))
        self.assertEqual(conflict.status_code,409)
        self.assertIn("Previous deadline",conflict.text)
        self.assertIn("Good work",conflict.text)
        self.assertIn("2098-05-06",self.c.get(self.url+"/reviews.csv").text)
        self.login()
        self.assertNotIn("Calculus",self.c.get("/planner.ics").text)

    def test_reopening_updates_calendar(self):
        self.room()
        with self.s.tx(True) as t:
            t.run("UPDATE tasks SET due=10 WHERE id='hw'")
        self.assertIn("Calculus",self.c.get("/planner?view=overdue").text)
        self.s.room_action(self.teacher,self.rid,dict(self.extend,previous="10"))
        self.assertIn("DTSTART:20980506T153000Z", self.c.get("/planner.ics").text)
        self.assertIn("Submit privately",self.c.get(self.url).text)

    def test_old_pending_alert_cancelled_and_new_date_gets_one_reminder(self):
        self.room()
        self.s.preferences(self.uid,MultiDict(dict(channel="inapp")))
        self.s.schedule()
        self.s.room_action(self.teacher,self.rid,self.extend)
        self.assertFalse(self.s.deliver_one("https://example.org"))
        for _ in range(2):
            self.s.schedule(self.future-100)
        self.assertTrue(self.s.deliver_one("https://example.org", self.future-90))
        self.assertFalse(self.s.deliver_one("https://example.org", self.future-90))
        self.assertEqual(self.s.alerts(self.uid)["messages"][0]["event"],f"task:hw:{self.future}")
        with self.s.tx() as t:
            self.assertEqual(t.one("SELECT state FROM outbox WHERE event='task:hw'")["state"],"cancelled")

    def test_private_daily_alert_opt_in_idempotency_and_unsubscribe(self):
        stamp = int(datetime(2030,5,6,tzinfo=timezone.utc).timestamp())
        self.post("/planner/task",action="save",title="Sensitive private title",day="2030-05-06")
        self.s.preferences(self.uid,MultiDict(dict(channel=["inapp","email"])))
        self.s.schedule(stamp)
        self.assertFalse(self.s.alerts(self.uid)["messages"])
        self.s.preferences(self.uid,MultiDict(dict(channel=["inapp","email"],planner="1")))
        self.s.schedule(stamp-1)
        self.assertFalse(self.s.alerts(self.uid)["messages"])
        self.s.schedule(stamp)
        self.s.schedule(stamp+100)
        data = self.s.alerts(self.uid)
        self.assertFalse(data["deliveries"])
        self.assertEqual([m["event"] for m in data["messages"]],["planner:2030-05-06"])
        self.assertNotIn("Sensitive private title",self.c.get("/notifications").text)
        with self.s.tx() as t:
            token = t.one("SELECT token FROM preferences WHERE uid=? AND channel='inapp'", (self.uid,))["token"]
        self.s.unsubscribe(token)
        self.assertFalse(self.s.alerts(self.uid)["planner"])

    def test_published_unfinished_lessons_only(self):
        stamp = int(datetime(2030,5,6,tzinfo=timezone.utc).timestamp())
        self.post("/notifications",action="preferences",channel="inapp",planner_form="1",planner="1")
        with self.s.tx(True) as t:
            self.s.deadline(t,self.lid,"2030-05-06")
            t.run("UPDATE courses SET state='draft' WHERE id=?", (self.cid,))
        self.s.schedule(stamp)
        self.assertFalse(self.s.alerts(self.uid)["messages"])
        with self.s.tx(True) as t:
            t.run("UPDATE courses SET state='published' WHERE id=?", (self.cid,))
        self.post(self.lesson,answer="75")
        self.s.schedule(stamp)
        self.assertFalse(self.s.alerts(self.uid)["messages"])
        with self.s.tx(True) as t:
            self.s.deadline(t,self.second["id"],"2030-05-06")
        self.s.schedule(stamp)
        self.assertEqual(len(self.s.alerts(self.uid)["messages"]),1)
        self.post("/notifications",action="preferences",channel="inapp",planner_form="1")
        self.assertFalse(self.s.alerts(self.uid)["planner"])

    def test_single_date_paging_calendar_and_closed_assignments(self):
        self.room()
        with self.s.tx(True) as t:
            t.run("UPDATE tasks SET due=10 WHERE id='hw'")
            for n in range(21):
                t.run("INSERT INTO personal_tasks(id,uid,title,day) VALUES(?,?,?,?)",
                      (key(),self.uid,f"Note {n}","2099-02-13"))
            self.s.deadline(t,self.lid,"2099-02-14")
        day = "?day=2099-02-13"
        self.assertEqual(self.c.get("/planner"+day).text.count('class="deadline-link"'),20)
        self.assertEqual(self.c.get("/planner"+day+"&page=1").text.count('class="deadline-link"'),1)
        self.assertEqual(self.c.get("/planner.ics"+day).text.count("BEGIN:VEVENT"),21)
        self.assertIn("Submissions closed",self.c.get("/planner?day=1970-01-01").text)
        self.assertNotIn("VEVENT",self.c.get("/planner.ics?day=1970-01-01").text)
        for value in ("2025-02-29","20240101","today&week=1"):
            self.assertEqual(self.c.get("/planner?day="+value).status_code,400)

    def test_empty_last_unread_page(self):
        with self.s.tx(True) as t:
            for n in range(21):
                t.run("""INSERT INTO outbox(id,uid,channel,event,body,state,attempts,available,created)
                         VALUES(?,?,'inapp',?,'Reminder','sent',1,0,?)""",(key(),self.uid,str(n),n))
        data = self.s.alerts(self.uid,1,True)
        self.s.mark_alert(self.uid,data["messages"][0]["id"])
        data = self.s.alerts(self.uid,1,True)
        self.assertEqual((data["page"],len(data["messages"])),(0,20))

    def test_legacy_portfolio_conversion_keeps_address_and_limits_sections(self):
        self.post("/portfolio",action="save",headline="Tutor",languages="Private mark",projects="Teaching")
        legacy = key()
        with self.s.tx(True) as t:
            t.run("UPDATE portfolios SET public_id=? WHERE uid=?",(legacy,self.uid))
        form = dict(section="projects",keep_link="1",days="7",version=self.s.portfolio(self.uid)["version"])
        url = "/p/"+legacy
        preview = self.post("/portfolio",action="preview",**form)
        self.assertIn('name="keep_link" value="1"',preview.text)
        self.assertIn("Private mark",self.c.get(url).text)
        self.assertEqual(self.post("/portfolio",action="share",**form).status_code,303)
        self.assertNotIn("Private mark",self.c.get(url).text)
        self.assertIn("Teaching",self.c.get(url).text)
        self.assertEqual(self.post("/portfolio",action="publish").status_code,409)
        self.assertNotIn("Private mark",self.c.get(url).text)
        self.assertEqual(self.post("/portfolio",action="share",**form).status_code,409)
        with self.s.tx(True) as t:
            t.run("UPDATE users SET name='Future name' WHERE id=?", (self.uid,))
        self.assertNotIn("Future name",self.app.test_client().get(url).text)
        with patch("portfolio.now", return_value=self.s.portfolio(self.uid)["expires"]):
            self.assertEqual(self.c.get(url).status_code,404)
