import re
from unittest.mock import patch

from test_phase1 import PlatformCase


class WeeklyTools(PlatformCase):
    def setUp(self):
        super().setUp()
        self.uid = self.login()["id"]
        self.post(self.path)
        with self.s.tx() as t:
            self.teacher = t.one("SELECT id FROM users WHERE role='instructor'")["id"]

    def add(self, **changes):
        form = dict(action="save", title="Лекция", day="2028-02-22", count="3", interval="7")
        return self.post("/planner/task", **dict(form, **changes))

    def tasks(self):
        with self.s.tx() as t:
            return t.all("SELECT * FROM personal_tasks WHERE uid=? ORDER BY day", (self.uid,))

    def test_leap_day_and_independent_repeats(self):
        self.assertEqual(self.add().status_code, 303)
        rows = self.tasks()
        self.assertEqual([r["day"] for r in rows], ["2028-02-22","2028-02-29","2028-03-07"])
        url = "/planner/task/" + rows[1]["id"]
        self.assertEqual(self.post(url, action="complete", revision=1).status_code, 303)
        self.assertEqual(sum(r["completed"] is not None for r in self.tasks()), 1)
        self.assertEqual(self.post(url, action="save", revision=2, title="X", day="2030-05-01",
                                   count="2", interval="1").status_code, 400)
        self.assertEqual(len(self.tasks()), 3)

    def test_retry_of_same_form_does_not_recreate_or_duplicate_dates(self):
        form = self.c.get("/planner/task").text
        sid = re.search('name="series_id" value="([a-f0-9]{32})"',form)[1]
        self.assertEqual(self.add(series_id="invalid").status_code,400)
        self.assertEqual(self.add(series_id=sid).status_code,303)
        first = self.tasks()
        self.assertEqual(len(first),3)
        self.post("/planner/task/"+first[0]["id"],action="delete",confirm="yes",revision=1)
        self.assertEqual(self.add(series_id=sid).status_code,303)
        self.assertEqual(self.tasks(),first[1:])
        self.assertEqual(self.add(series_id=sid,title="Study English").status_code,303)
        self.assertEqual(len(self.tasks()),5)

    def test_invalid_schedule_keeps_input_and_writes_nothing(self):
        for data in (dict(count="17"),dict(count="0"),dict(interval="2"),
                     dict(day="9999-12-30"),dict(day="2029-02-29")):
            result = self.add(**data)
            self.assertEqual(result.status_code, 400)
            self.assertIn("Лекция",result.text)
        self.assertEqual(self.tasks(), [])
        self.assertEqual(self.add(count="16",interval="14").status_code, 303)
        self.assertEqual(len(self.tasks()),16)

    @patch("ecosystem_views.now",return_value=1893456000)  # 2030-01-01 UTC
    def test_seven_day_window_and_opt_in_alarms(self, clock):
        self.add(day="2030-01-01",interval="1",count="8")
        self.add(day="2029-12-31",title="Past",count="1")
        rid = self.s.enter(self.teacher,dict(action="create",title="Class"))
        code = self.s.room_action(self.teacher,rid,dict(action="issue"))
        self.s.enter(self.uid,dict(action="join",code=code))
        with self.s.tx(True) as t:
            self.s.deadline(t,self.first["id"],"2030-01-07")
            t.run("INSERT INTO tasks VALUES(?,?,?,?,?)",
                  ("exercise",rid,"Report","Secret",clock.return_value+86400))
            t.run("INSERT INTO personal_tasks(id,uid,title,day) VALUES(?,?,?,?)",
                  ("other",self.teacher,"Hidden","2030-01-01"))
        self.assertIn("Report",self.c.get("/planner?week=0").text)
        self.assertNotIn("VALARM",self.c.get("/planner.ics?week=0").text)
        result = self.c.get("/planner.ics?week=0&alarm=1")
        self.assertIn("no-store",result.headers["Cache-Control"])
        data = result.text
        self.assertEqual(data.count("BEGIN:VEVENT"),9)
        self.assertEqual(data.count("TRIGGER:-P1D"),9)
        self.assertEqual(data.count("END:VALARM"),9)
        self.assertIn("DTSTART:20300102T000000Z",data)
        for text in ("20300108","Past","Hidden","Secret"):
            self.assertNotIn(text,data)
        self.assertEqual(self.c.get("/planner.ics?week=1").text.count("BEGIN:VEVENT"),1)
        for value in ("-1","12","nan"):
            self.assertEqual(self.c.get("/planner.ics?week="+value).status_code,400)

    @patch("ecosystem_views.now",return_value=1893456000)
    def test_week_paging_and_export(self, clock):
        with self.s.tx(True) as t:
            for i in range(21):
                t.run("INSERT INTO personal_tasks(id,uid,title,day) VALUES(?,?,?,?)",
                      (f"x{i:02}",self.uid,f"Study {i}!","2030-01-06"))
        first = self.c.get("/planner?week=0").text
        self.assertIn("week=0&amp;page=1",first)
        self.assertNotIn("Study 20!",first)
        self.assertIn("Study 20!",self.c.get("/planner?week=0&page=1").text)
        self.assertEqual(self.c.get("/planner.ics?week=0").text.count("BEGIN:VEVENT"),21)

    def test_unread_is_private_and_in_app_only(self):
        with self.s.tx(True) as t:
            for ident,uid,channel in (("mine",self.uid,"inapp"),("mail",self.uid,"email"),
                                      ("other",self.teacher,"inapp")):
                t.run("""INSERT INTO outbox(id,uid,channel,event,body,state,attempts,available,created,seen)
                         VALUES(?,?,?,'cards:1','Review now','sent',1,0,5,1)""",(ident,uid,channel))
        for ident in ("mail","other"):
            self.assertEqual(self.post("/notifications",action="unread_one",message_id=ident).status_code,404)
        self.assertEqual(self.post("/notifications",action="unread_one",message_id="mine").status_code,303)
        self.assertIn("Review now",self.c.get("/notifications?unread=1").text)
        self.post("/notifications",action="read_one",message_id="mine")
        self.assertNotIn("Review now",self.c.get("/notifications?unread=1").text)

    def insert_code(self, uid, slug, ident, text):
        with self.s.tx(True) as t:
            t.run("INSERT INTO code_submissions VALUES(?,?,?,?,?,?,?,?)",
                  (ident,uid,slug,text,2,4,42,1000))

    def test_code_comparison_scope_and_escaping(self):
        self.insert_code(self.uid,"howler","earlier","return 'before'")
        self.insert_code(self.uid,"howler","later","return '<b>after</b>'")
        self.insert_code(self.uid,"hello","wrong","Private")
        self.insert_code(self.teacher,"howler","other","Private")
        path = "/code/howler/history"
        result = self.c.get(path+"?base=earlier&other=later")
        self.assertIn("no-store",result.headers["Cache-Control"])
        self.assertIn("-return ",result.text)
        self.assertIn("+return ",result.text)
        self.assertIn("&lt;b&gt;after",result.text)
        self.assertNotIn("<b>after",result.text)
        for sid in ("other","wrong","missing","%00"):
            self.assertEqual(self.c.get(path+"?base=earlier&other="+sid).status_code,404)
        self.assertEqual(self.c.get(path+"?other=later").status_code,400)
        self.login("instructor")
        self.assertEqual(self.c.get(path+"?base=earlier").status_code,403)

    def test_progress_filters_and_stable_comparison(self):
        for i in range(21):
            self.insert_code(self.uid,"howler",f"attempt{i:02}","return 1")
        path = "/code/howler/history?base=attempt20"
        self.assertIn("other=attempt00",self.c.get(path+"&page=1").text)
        self.assertIn("The code is identical.",self.c.get(path+"&other=attempt00").text)
        self.assertIn('href="/code/howler"',self.c.get("/code?status=review").text)
        self.assertNotIn('href="/code/howler"',self.c.get("/code?status=new").text)
        with self.s.tx(True) as t:
            self.s.reward(t,self.uid,"solve:howler",10)
        self.assertNotIn('href="/code/howler"',self.c.get("/code?status=review").text)
        self.assertIn('href="/code/howler"',self.c.get("/code?status=solved").text)
        self.assertEqual(self.c.get("/code?status=bad").status_code,400)

    @patch("admin_store.now",return_value=1893456000)
    def test_reminder_report_period_and_owner_scope(self, clock):
        url = "/admin/deliveries"
        stamp = clock.return_value
        with self.s.tx(True) as t:
            for i,(channel,state,created) in enumerate([
                ("email","sent",stamp),("email","sent",stamp-7*86400),
                ("email","pending",stamp-60),("telegram","dead",stamp-300),
                ("push","cancelled",stamp),("inapp","sent",stamp+1)]):
                t.run("""INSERT INTO outbox(id,uid,channel,event,body,state,attempts,available,created)
                         VALUES(?,?,?,?,'Private message',?,1,0,?)""",
                      (str(i),self.uid,channel,f"cards:{i}",state,created))
        for path in (url,url+".csv"):
            self.assertEqual(self.c.get(path).status_code,403)
        self.login("admin")
        self.assertEqual(self.c.get(url+"?days=90").status_code,400)
        self.assertNotIn("Private message",self.c.get(url).text)
        report = self.c.get(url+".csv")
        self.assertIn("no-store",report.headers["Cache-Control"])
        self.assertIn(",email,1,1,0,0,0",report.text)
        self.assertIn(",inapp,0,0,0,0,0",report.text)
        self.assertIn(",telegram,0,0,0,1,0",report.text)
        self.assertIn(",push,0,0,0,0,1",report.text)
        self.assertNotIn(self.uid,report.text)
        self.assertNotIn("Private message",report.text)
        self.assertIn(",email,2,1,0,0,0",self.c.get(url+".csv?days=28").text)
