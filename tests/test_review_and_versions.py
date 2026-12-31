import re
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor

from werkzeug.datastructures import MultiDict

from db import key, now
from test_phase1 import PlatformCase


class ReviewAndVersions(PlatformCase):
    def setUp(self):
        super().setUp()
        self.uid = self.login()["id"]
        self.post(self.path)
        self.lid = self.first["id"]
        self.review = "/results/review"
        self.today = datetime.now(timezone.utc).date().isoformat()
        with self.s.tx() as t:
            self.owner = t.one("SELECT id FROM users WHERE role='owner'")["id"]
        self.plan = dict(action="plan",kind="theory",target=self.lid,version="",day=self.today)

    def test_schedule_retry_and_clear_on_pass(self):
        self.assertEqual(self.post(self.review,**self.plan).status_code,404)
        self.post(self.lesson,answer="wrong")
        self.assertEqual(self.post(self.review,**self.plan).location,"/planner?day="+self.today)
        link = "/results/review#theory-"+self.lid
        for url in ("/", "/planner", "/planner?day=today", "/planner?week=0", "/planner.ics", "/planner.ics?week=0"):
            self.assertIn(link,self.c.get(url).text.replace("\r\n ",""),url)
        self.assertIn("Scheduled review",self.c.get(self.review).text)
        self.post(self.lesson,answer="75")
        self.assertNotIn(link,self.c.get("/planner.ics").text.replace("\r\n ",""))
        self.assertNotIn("Scheduled review",self.c.get(self.review).text)
        self.assertEqual(self.post(self.review,**self.plan).status_code,404)
        self.assertIn("Try again",self.c.get("/results?tab=theory").text)

    def test_review_date_conflict_and_independent_course_deadline(self):
        self.post(self.lesson,answer="wrong")
        with self.s.tx(True) as t:
            self.s.deadline(t,self.lid,"2099-01-03")
        for day in ("2001-01-01","2099-02-29","20990101"):
            self.assertEqual(self.post(self.review,**dict(self.plan,day=day)).status_code,400)
        self.post(self.review,**self.plan)
        self.assertEqual(self.post(self.review,**dict(self.plan,day="2099-01-02")).status_code,409)
        def token():
            with self.s.tx() as t:
                return t.one("SELECT version FROM review_plans WHERE uid=?", (self.uid,))["version"]
        current = token()
        self.post(self.review,**dict(self.plan,version=current,day="2099-01-02"))
        self.assertIn("20990102",self.c.get("/planner.ics").text)
        self.assertEqual(self.post(self.review,**dict(self.plan,action="cancel",version=current)).status_code,409)
        self.post(self.review,**dict(self.plan,action="cancel",version=token()))
        calendar = self.c.get("/planner.ics").text
        self.assertNotIn("20990102",calendar)
        self.assertIn("20990103",calendar)

    def test_alert_is_private_and_checks_enrollment(self):
        self.post(self.lesson,answer="wrong")
        self.post(self.review,**self.plan)
        self.s.preferences(self.uid,MultiDict(dict(channel=["inapp","email"],planner="1")))
        with self.s.tx(True) as t:
            t.run("UPDATE courses SET state='draft' WHERE id=?",(self.cid,))
        self.s.schedule()
        self.assertFalse(self.s.alerts(self.uid)["messages"])
        self.assertNotIn("Scheduled review",self.c.get(self.review).text)
        self.assertNotIn("VEVENT",self.c.get("/planner.ics").text)
        with self.s.tx(True) as t:
            t.run("UPDATE courses SET state='published' WHERE id=?",(self.cid,))
        self.s.schedule()
        self.s.schedule()
        alerts = self.s.alerts(self.uid)
        self.assertEqual(len(alerts["messages"]),1)
        self.assertFalse(alerts["deliveries"])
        self.assertNotIn(self.first["title"],self.c.get("/notifications").text)
        self.login("instructor")
        self.assertEqual(self.post(self.review,**self.plan).status_code,403)

    def test_coding_review_respects_unpublished_problems_and_solutions(self):
        with self.s.tx(True) as t:
            t.run("INSERT INTO code_submissions VALUES(?,?,?,?,?,?,?,?)",
                  ("wrong",self.uid,"howler","private source",2,4,50,now()))
        form = dict(self.plan,kind="code",target="howler")
        self.assertEqual(self.post(self.review,**form).status_code,303)
        calendar = self.c.get("/planner.ics").text.replace("\r\n ","")
        self.assertIn("/results/review#code-howler",calendar)
        self.assertNotIn("private source",calendar)
        with self.s.tx(True) as t:
            t.run("INSERT INTO problem_edits VALUES('howler','{}','draft',2)")
        self.assertNotIn("VEVENT",self.c.get("/planner.ics").text)
        self.assertNotIn("Scheduled review",self.c.get(self.review).text)
        with self.s.tx(True) as t:
            t.run("DELETE FROM problem_edits WHERE slug='howler'")
            t.run("DELETE FROM code_submissions WHERE uid=?", (self.uid,))
        self.assertNotIn("VEVENT",self.c.get("/planner.ics").text)
        with self.s.tx(True) as t:
            t.run("INSERT INTO code_submissions VALUES(?,?,?,?,?,?,?,?)",
                  ("wrong2",self.uid,"howler","new source",1,4,25,now()))
        self.assertIn("VEVENT",self.c.get("/planner.ics").text)
        with self.s.tx(True) as t:
            self.s.reward(t,self.uid,"solve:howler",10)
        self.assertNotIn("VEVENT",self.c.get("/planner.ics").text)

    def new_note(self):
        self.nid = self.s.save_note(self.uid,dict(title="Optics",body="First"))
        self.history = f"/study/notes/{self.nid}/history"
        self.assertIn(self.history,self.c.get("/study/notes?note="+self.nid).text)
        self.assertEqual(self.change("enable").status_code,303)

    def change(self, action, **changes):
        data = self.s.note_history(self.uid,self.nid)
        form = dict(action=action,history_token=data["history_token"],revision=data["note"]["revision"])
        return self.post(self.history,**dict(form,**changes))

    def edit(self,revision,body):
        self.s.save_note(self.uid,dict(id=self.nid,title="Optics",body=body,revision=str(revision)))

    def test_opt_in_and_disabling_history(self):
        self.nid = self.s.save_note(self.uid,dict(title="Optics",body="Not saved in history"))
        self.history = f"/study/notes/{self.nid}/history"
        self.edit(1,"A")
        self.change("enable")
        self.edit(2,"A")
        self.edit(3,"B")
        data = self.s.note_history(self.uid,self.nid)
        self.assertEqual([r["body"] for r in data["versions"]],["A"])
        self.assertEqual(self.change("disable").status_code,400)
        self.assertEqual(self.change("disable",confirm="yes").status_code,303)
        self.change("enable")
        self.assertEqual(self.change("disable",confirm="yes",history_token=data["history_token"]).status_code,409)
        self.assertEqual(self.s.note_history(self.uid,self.nid)["versions"],[])
        self.edit(4,"C")
        self.assertEqual(self.s.note_history(self.uid,self.nid)["versions"][0]["body"],"B")

    def test_note_restore_preserves_previous_text_and_rejects_stale_requests(self):
        self.new_note()
        for i in range(1,8):
            self.edit(i,f"Text {i}")
        self.assertEqual(self.change("restore",version="1").status_code,404)
        self.assertEqual(self.change("restore",version="5",revision="7").status_code,409)
        self.assertEqual(self.change("restore",version="5").status_code,303)
        data = self.s.note_history(self.uid,self.nid)
        self.assertEqual([r["revision"] for r in data["versions"]],[8,7,6,5,4])
        self.assertEqual(data["note"]["body"],"Text 4")
        self.assertEqual(data["versions"][0]["body"],"Text 7")
        self.assertEqual(self.change("restore",version="5",revision="8").status_code,409)
        self.assertEqual(self.change("restore",version="0").status_code,400)

    def test_offline_history_is_private(self):
        self.new_note()
        op = key()
        edit = dict(kind="note",id=self.nid,title="Optics",body="Sync",revision="1")
        self.s.sync_study(self.uid,op,edit)
        self.s.sync_study(self.uid,op,edit)
        data = self.s.sync_study(self.uid,key(),dict(edit,body="Different text"))
        self.assertTrue(data["conflict"])
        self.assertEqual(len(self.s.note_history(self.uid,self.nid)["versions"]),1)
        self.assertNotIn("First",str(self.s.offline_data(self.uid)["notes"]))
        page = self.c.get(self.history)
        self.assertIn("First",page.text)
        self.assertIn("no-store",page.headers["Cache-Control"])
        self.login("admin")
        self.assertEqual(self.c.get(self.history).status_code,404)
        self.assertEqual(self.post(self.history,action="restore",version="1").status_code,404)

    def test_content_restore_retains_local_note_history(self):
        self.new_note()
        self.builder()
        blob = self.s.backup(self.owner)
        self.edit(1,"Unsent changes")
        self.s.restore(self.owner,blob)
        self.login("admin")
        self.assertEqual(self.post(self.url,**self.form).status_code,409)
        data = self.s.note_history(self.uid,self.nid)
        self.assertEqual(data["note"]["revision"],3)
        self.assertEqual(data["note"]["body"],"First")
        self.assertEqual(data["versions"][0]["body"],"Unsent changes")

    def builder(self):
        self.admin = self.login("admin")
        self.url = "/builder/"+self.cid
        fields = re.findall(r'name="edit_version" value="([^"]+)"',self.c.get(self.url).text)
        self.assertGreaterEqual(len(fields),5)
        self.assertEqual(len(set(fields)),1)
        self.form = dict(action="module",title="Advanced study",pos="3",edit_version=fields[0])

    def test_stale_builder_recovers_only_submitted_text(self):
        self.builder()
        self.assertEqual(self.post(self.url,**self.form).status_code,302)
        response = self.post(self.url,**dict(self.form,title="<bad>",publish="1"))
        self.assertEqual(response.status_code,409)
        self.assertIn("no-store",response.headers["Cache-Control"])
        self.assertIn("&lt;bad&gt;",response.text)
        data = self.s.detail(self.cid,self.admin,True)
        self.assertEqual(data["c"]["state"],"draft")
        self.assertEqual(sum(m["title"]=="Advanced study" for m in data["modules"]),1)

    def test_moderation_and_csv_invalidate_builder_forms(self):
        self.builder()
        self.s.catalog_admin(self.owner,dict(kind="course",id=self.cid,action="unpublish"))
        self.assertEqual(self.post(self.url,**self.form).status_code,409)
        self.form["edit_version"]=self.s.detail(self.cid,self.admin,True)["c"]["edit_version"]
        raw = f"id,title\n{self.lid},Changed via CSV\n".encode()
        _,digest = self.s.batch(self.owner,"lessons",raw)
        self.s.batch(self.owner,"lessons",raw,digest)
        self.assertEqual(self.post(self.url,**self.form).status_code,409)
        self.assertIn("Changed via CSV",self.c.get(self.url).text)

    def test_concurrent_course_edits(self):
        self.builder()
        with self.c.session_transaction() as state:
            saved = dict(state)
        def submit(i):
            client = self.app.test_client()
            with client.session_transaction() as session:
                session.update(saved)
            return client.post(self.url,data=dict(self.form,csrf=saved["csrf"],title=f"New {i}")).status_code
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(submit,range(2))),[302,409])
