import csv
from datetime import datetime, timezone
from io import StringIO
from test_phase1 import PlatformCase
from db import now
from cohorts import monday
from planner import weekly_progress


class Record(PlatformCase):
    def setUp(self):
        super().setUp()
        self.uid = self.login()["id"]
        self.post(self.path)
        with self.s.tx() as t:
            self.teacher = t.one("SELECT id FROM users WHERE role='instructor'")["id"]

    def test_personal_task_revision_completion_reopen_and_delete(self):
        form = dict(title="Review hypotheses", day="2099-01-15", action="save")
        self.assertEqual(self.post("/planner/task", **form).status_code, 303)
        with self.s.tx() as t:
            tid = t.one("SELECT id FROM personal_tasks WHERE uid=?", (self.uid,))["id"]
            t.run("INSERT INTO personal_tasks(id,uid,title,day) VALUES(?,?,?,?)",
                  ("elsewhere", self.teacher, "Hidden task", form["day"]))
        url = "/planner/task/" + tid
        self.assertIn(form["title"], self.c.get("/planner").text)
        self.assertIn(form["title"], self.c.get("/").text)
        self.assertIn(form["title"], self.c.get("/planner.ics").text)
        self.assertNotIn("Hidden task", self.c.get("/planner.ics").text)
        self.assertEqual(self.c.get("/planner/task/elsewhere").status_code, 404)
        self.assertEqual(self.post("/planner/task/elsewhere",action="complete",revision=1).status_code,404)
        self.post(url, action="complete", revision="1")
        self.assertIn(form["title"], self.c.get("/planner?view=completed").text)
        self.assertNotIn(form["title"], self.c.get("/planner.ics").text)
        stale = self.post(url, **dict(form, title="Unsaved text"), revision="1")
        self.assertEqual(stale.status_code,409)
        self.assertIn("Unsaved text",stale.text)
        self.post(url, action="reopen",revision=2)
        self.post(url, **dict(form, day="2022-01-01"), revision="3")
        self.assertIn(form["title"],self.c.get("/planner?view=overdue").text)
        self.assertEqual(self.post(url,action="delete",revision=4).status_code,400)
        self.assertEqual(self.post(url,action="delete",revision=4,confirm="yes").status_code,303)
        self.assertEqual(self.c.get(url).status_code,404)
        self.assertEqual(self.post("/planner/task", **dict(form,day="2025-02-29")).status_code,400)

    def test_goal_counts_current_week_only(self):
        self.assertEqual(self.post("/planner/goal",action="set",minutes=0).status_code,400)
        self.assertEqual(self.post("/planner/goal",action="set",minutes=90).status_code,303)
        stamp = int(datetime(2026,1,7,tzinfo=timezone.utc).timestamp())
        start = monday(stamp)*1440
        with self.s.tx(True) as t:
            for minute in (start-1,start,start+1,start+1440,stamp//60+1):
                t.run("INSERT INTO study_minutes VALUES(?,?)",(self.uid,minute))
            t.run("INSERT INTO study_minutes VALUES(?,?)",(self.teacher,start))
            data = weekly_progress(t,self.uid,stamp)
            self.assertEqual((data["days"],data["minutes"],data["left"]),(2,3,87))
            self.assertIsNone(weekly_progress(t,self.teacher,stamp)["target"])
        self.assertIn("Weekly goal",self.c.get("/").text)
        self.post("/planner/goal",action="clear")
        self.assertNotIn('href="/planner#weekly"',self.c.get("/").text)

    def test_review_list_progress_and_scores(self):
        for _ in range(2):
            self.post(self.lesson, answer="miss")
        url = "/results/review"
        self.assertEqual(self.c.get(url).text.count(self.lesson+"#assessment"),1)
        self.post(self.lesson, answer="75")
        self.assertNotIn(self.lesson+"#assessment",self.c.get(url).text)
        with self.s.tx(True) as t:
            t.run("UPDATE courses SET title='=not_a_formula' WHERE id=?", (self.cid,))
            for i in range(25):
                t.log(self.uid,"lesson quiz", self.first["id"]+" 1/3 written=1 missed=2,3 pass=0")
            t.log(self.teacher,"lesson quiz", self.first["id"]+" 9/12 written=0 pass=0")
        response = self.c.get("/results/export.csv?tab=theory&outcome=review")
        self.assertIn("no-store",response.headers["Cache-Control"])
        rows = list(csv.reader(StringIO(response.text)))
        self.assertEqual(len(rows),28)
        self.assertEqual(rows[1][2],"'=not_a_formula")
        self.assertEqual(sum(r[8]=="2, 3" for r in rows),25)
        self.assertEqual(len(self.c.get("/results/export.csv?tab=theory&outcome=passed").text.splitlines()),2)
        self.assertEqual(self.c.get("/results/export.csv?tab=users").status_code,404)
        with self.s.tx(True) as t:
            t.run("UPDATE courses SET state='draft' WHERE id=?",(self.cid,))
        self.assertNotIn("not_a_formula",self.c.get("/results/export.csv?tab=theory").text)

    def test_code_and_study_download_scope(self):
        with self.s.tx(True) as t:
            for i,uid in enumerate((self.uid,self.teacher)):
                t.run("INSERT INTO code_submissions VALUES(?,?,?,?,?,?,?,?)",
                      (str(i),uid,"howler","print('Private source')",1,4,100,now()))
        self.assertIn("Private source",self.c.get("/results/submission/0.py").text)
        self.assertEqual(self.c.get("/results/submission/1.py").status_code,404)
        self.assertNotIn("Private source",self.c.get("/results/export.csv?tab=code").text)
        self.assertIn("howler?submission=0",self.c.get("/results/review").text)
        with self.s.tx(True) as t:
            self.s.reward(t,self.uid,"solve:howler",10)
        self.assertNotIn("howler?submission=0",self.c.get("/results/review").text)
        self.s.add_question(self.uid, dict(topic="Compilers",question="Secret prompt",answer="Private key"))
        aid = self.s.start_attempt(self.uid,dict(mode="topic",topic="Compilers"))
        self.s.attempt(self.uid,aid,dict(answer0="private key"))
        body = self.c.get("/results/export.csv?tab=study").text
        self.assertIn("StudyMate topic",body)
        rows = list(csv.DictReader(StringIO(body)))
        self.assertEqual(rows[0]["Expired"], "0")
        self.assertNotIn("Secret prompt",body)
        self.assertNotIn("Private key",body)

    def test_awards_and_instructor_scope(self):
        self.post(self.lesson,answer="miss")
        self.post(self.lesson,answer="75")
        self.post("/lesson/"+self.second["id"],answer="100")
        with self.s.tx() as t:
            cert = t.one("SELECT id FROM certificates WHERE uid=?",(self.uid,))["id"]
            email = t.one("SELECT email FROM users WHERE id=?",(self.uid,))["email"]
        body = self.c.get("/achievements").text
        self.assertIn("/certificate/"+cert+".pdf",body)
        self.assertIn("/verify/"+cert,body)
        url = "/builder/"+self.cid+"/progress"
        self.assertEqual(self.c.get(url).status_code,403)
        self.login("instructor")
        self.assertEqual(self.c.get("/achievements").status_code,403)
        self.assertEqual(self.c.get(url).status_code,200)
        response = self.c.get(url+".csv")
        self.assertNotIn(email,response.text)
        report = list(csv.reader(StringIO(response.text)))
        self.assertEqual(report[1][3:],["1","1","2","1","1","0"])
        with self.s.tx(True) as t:
            t.run("UPDATE courses SET owner=(SELECT id FROM users WHERE role='owner') WHERE id=?",
                  (self.cid,))
        self.assertEqual(self.c.get(url+".csv").status_code,403)
        self.login("admin")
        self.assertEqual(self.c.get(url).status_code,200)

    def test_course_picker_deep_link(self):
        with self.s.tx(True) as t:
            t.run("UPDATE courses SET title='ZZ last' WHERE id=?", (self.cid,))
        url = "/study/practice?cid="+self.cid
        self.assertIn('value="0:'+self.cid+'" selected',self.c.get(url).text)

    def test_deck_transfer_is_private_and_atomic(self):
        from io import BytesIO
        import json
        deck = self.s.new_deck(self.uid, dict(title="Source"), [("a, b","A\nB"),("дом","house")])
        url = "/study/deck/"+deck+".json"
        export = self.c.get(url)
        self.assertEqual(export.status_code,200)
        self.assertEqual(export.headers["Cache-Control"],"no-store")
        self.assertNotIn(self.uid, export.text)
        upload = "/study/deck/import"
        result = self.post(upload,title="Copied",deck_file=(BytesIO(export.data),"deck.json"))
        self.assertEqual(result.status_code,303)
        copy = result.location.split("=")[-1]
        self.assertNotEqual(copy,deck)
        self.assertCountEqual(export.json["cards"],self.c.get("/study/deck/"+copy+".json").json["cards"])
        for bad in ([],[["valid","pair"],["missing"]],[["q","a"],["q","a"]],[["a",5]]):
            data = json.dumps(dict(export.json,cards=bad)).encode()
            result = self.post(upload,title="Bad",deck_file=(BytesIO(data),"deck.json"))
            self.assertEqual(result.status_code,400)
            self.assertIn("/study/cards#import-deck",result.text)
        self.assertNotIn("Bad",[d["title"] for d in self.s.decks(self.uid)])
        self.login("instructor")
        self.assertEqual(self.c.get(url).status_code,404)
