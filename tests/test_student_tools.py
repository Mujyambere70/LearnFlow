import csv
from io import StringIO
from unittest.mock import patch

from db import Invalid, Missing, now
from study_store import grade_plan
from test_phase1 import PlatformCase


class StudentTools(PlatformCase):
    def setUp(self):
        super().setUp()
        self.uid = self.login()["id"]
        self.post(self.path)
        with self.s.tx() as t:
            self.teacher = t.one("SELECT id FROM users WHERE role='instructor'")["id"]

    def download(self, url):
        response = self.c.get(url)
        self.assertEqual(response.status_code,200)
        self.assertIn("no-store",response.headers["Cache-Control"])
        return list(csv.reader(StringIO(response.data.decode("utf-8-sig"))))

    def test_edit_and_delete_semester_with_old_tab(self):
        url = "/study/gpa"
        form = dict(subject="Algebra",grade="4",credits="3",scale="ru",title="Autumn")
        self.assertEqual(self.post(url,action="save",**form).status_code,303)
        saved = self.s.history(self.uid)[0]
        edit = dict(form,term=saved["id"],version=saved["version"],grade="5")
        self.assertIn(saved["version"],self.c.get(url+"?term="+saved["id"]).text)
        self.assertEqual(self.post(url,action="update",**edit).status_code,303)
        conflict = self.post(url,action="update",**dict(edit,subject="Calculus"))
        self.assertEqual(conflict.status_code,409)
        self.assertIn("Calculus",conflict.text)
        self.assertEqual(self.post(url,action="delete",confirm="yes",**edit).status_code,409)
        latest = self.s.history(self.uid)[0]
        self.assertEqual(latest["average"],"5.00")
        self.assertEqual(self.post(url,action="delete",term=latest["id"],version=latest["version"]).status_code,400)
        self.login("instructor")
        self.assertEqual(self.c.get(url+"?term="+latest["id"]).status_code,404)
        self.assertEqual(self.post(url,action="delete",term=latest["id"],version=latest["version"],
                                   confirm="yes").status_code,409)
        self.login()
        self.assertEqual(self.post(url,action="delete",term=latest["id"],version=latest["version"],
                                   confirm="yes").status_code,303)
        self.assertFalse(self.s.history(self.uid))

    def test_target_rounding_invalid_input_and_csv(self):
        self.assertEqual(grade_plan("us",[("Math",2,1)],"3","3")["required"],"3.34")
        url = "/study/gpa"
        form = dict(action="save",subject="=Algebra",grade="2",credits="1",scale="us",title="=Fall")
        self.post(url,**form)
        invalid = self.post(url,**dict(form,grade="5"))
        self.assertEqual(invalid.status_code,400)
        self.assertIn("=Algebra",invalid.text)
        self.post(url,**dict(form,scale="ru",grade="5"))
        self.assertIn("3.34",self.post(url,action="cumulative",group="us",aim="3",future="3").text)
        report = self.download(url+".csv")
        self.assertEqual(len(report),3)
        self.assertTrue(all(r[0]=="'=Fall" and r[2]=="'=Algebra" for r in report[1:]))
        self.login("instructor")
        self.assertEqual(len(self.download(url+".csv")),1)

    def test_card_sets_search_and_assigned_quiz(self):
        pairs = [(f"Вопрос {i}",f"Answer {i}") for i in range(42)]
        deck = self.s.new_deck(self.uid,dict(title="Study"),pairs)
        url = "/study/deck/"+deck+"/cards"
        self.assertIn("41–42 / 42",self.c.get("/study/cards?deck="+deck).text)
        self.assertIn("Answer 17",self.c.get(url+"?q=ВОПРОС+17").text)
        self.assertEqual(self.c.get(url+"?page=2").text.count("<article"),2)
        prompts = []
        for batch in range(3):
            res = self.post("/study/practice",action="deck",deck=deck,batch=str(batch))
            self.assertEqual(res.status_code,303)
            prompts.extend(self.s.attempt(self.uid,res.location.split("=")[-1])["questions"])
        self.assertCountEqual(prompts,[p[0] for p in pairs])
        for invalid in ("-1","3","NaN"):
            with self.assertRaises(Invalid):
                self.s.start_deck(self.uid,deck,batch=invalid)
        card = self.s.deck_cards(self.uid,deck)["cards"][0]
        with self.s.tx(True) as t:
            t.run("UPDATE lessons SET lab=? WHERE id=?",("deck:"+deck,self.first["id"]))
        with self.assertRaises(Invalid):
            self.s.start_deck(self.uid,deck,self.first["id"],"2")
        self.assertEqual(self.c.get("/study/deck/"+deck+"/card/"+card["id"]).status_code,403)
        self.login("instructor")
        self.assertEqual(self.c.get(url).status_code,404)

    def test_edit_card_invalidates_old_ratings(self):
        deck = self.s.new_deck(self.uid,dict(title="Stats"),[("Q1","A1"),("Q2","A2")])
        card = next(r for r in self.s.deck_cards(self.uid,deck)["cards"] if r["front"]=="Q1")
        uri = "/study/deck/"+deck+"/card/"+card["id"]
        self.s.rate_card(self.uid,dict(deck=deck,card=card["id"],grade="5"))
        self.assertEqual(self.post(uri,action="edit",front="Q2",back="A2").status_code,400)
        self.assertEqual(self.post(uri,action="edit",front="Q1",back="A1").status_code,303)
        self.assertEqual(len(self.s.deck_cards(self.uid,deck)["due"]),1)
        self.assertEqual(self.post(uri,action="edit",front="Q1",back="New").status_code,303)
        self.assertEqual(len(self.s.deck_cards(self.uid,deck)["due"]),2)
        self.assertEqual(self.post(uri,action="delete",confirm="yes").status_code,404)
        with self.assertRaises(Missing):
            self.s.rate_card(self.uid,dict(deck=deck,card=card["id"],grade="4"))
        with self.s.tx() as t:
            self.assertIsNone(t.one("SELECT card FROM study_reviews WHERE uid=? AND card=?",(self.uid,card["id"])))
        new = next(r for r in self.s.deck_cards(self.uid,deck)["cards"] if r["front"]=="Q1")
        uri = "/study/deck/"+deck+"/card/"+new["id"]
        self.login("instructor")
        self.assertEqual(self.post(uri,action="delete",confirm="yes").status_code,404)
        self.login()
        self.assertEqual(self.post(uri,action="delete").status_code,400)
        self.assertEqual(self.post(uri,action="delete",confirm="yes").status_code,303)

    def test_shared_feedback_report_excludes_private_work(self):
        rid = self.s.enter(self.teacher,dict(action="create",title="Study"))
        self.s.enter(self.uid,dict(action="join",code=self.s.room_action(self.teacher,rid,dict(action="issue"))))
        with self.s.tx(True) as t:
            t.run("INSERT INTO tasks VALUES(?,?,?,?,?)",("task",rid,"=Homework","Brief",now()+3600))
        self.s.room_action(self.uid,rid,dict(action="submit",task="task",body="Private solution"))
        wid = self.s.room(self.uid,rid)["works"][0]["id"]
        path = "/cohorts/"+rid
        txt = path+"/submission/"+wid+".txt"
        report = path+"/reviews.csv"
        self.assertIn(txt,self.c.get("/submissions").text)
        self.assertNotIn(txt,self.c.get("/submissions?reviewed=1").text)
        self.assertEqual(self.c.get(txt).text,"Private solution")
        self.assertEqual(self.c.get(report).status_code,403)
        self.login("instructor")
        self.assertEqual(self.c.get(txt).status_code,404)
        self.assertEqual(self.download(report)[1][2:],["0"]*4)
        self.s.room_action(self.uid,rid,dict(action="open",id=wid))
        self.assertEqual(self.download(report)[1][2:],["1","0","1","0"])
        self.s.room_action(self.teacher,rid,dict(action="review",id=wid,accuracy="4",clarity="4",
                                              evidence="3",comment="Private feedback"))
        self.assertEqual(self.download(report)[1][2:],["1","1","0","1"])
        self.assertEqual(self.c.get(txt).status_code,404)
        self.s.room_action(self.uid,rid,dict(action="close",id=wid))
        self.assertEqual(self.download(report)[1][2:],["0"]*4)
        self.login()
        self.assertIn(txt,self.c.get("/submissions?reviewed=1").text)
        self.s.room_action(self.teacher,rid,dict(action="block",id=self.uid))
        self.assertEqual(self.c.get(txt).status_code,403)
        self.assertNotIn(txt,self.c.get("/submissions").text)

    def test_lesson_search_and_enrollments(self):
        self.assertIn(self.lesson,self.c.get("/learning?status=active").text)
        self.assertNotIn(self.lesson,self.c.get("/learning?status=finished").text)
        self.post(self.lesson,answer="75")
        self.post("/lesson/"+self.second["id"],answer="100")
        self.assertIn(self.path,self.c.get("/learning?status=finished").text)
        with self.s.tx(True) as t:
            for i in range(56):
                t.run("INSERT INTO lessons VALUES(?,?,?,?,?,?,?,?,?)",
                      (f"extra{i}",self.first["mid"],f"Item A&B {i}",i+5,"Private text","","","",""))
        guest = self.app.test_client()
        url = "/?q=A%26B"
        first = guest.get(url).text
        self.assertIn("page=1",first)
        second = guest.get(url+"&page=1").text
        self.assertIn(self.path+"#extra55",second)
        self.assertNotIn("#extra50",first)
        self.assertNotIn("Private text",second)
        self.assertNotIn("/lesson/extra55",second)
        self.assertIn("/lesson/extra55",self.c.get(url+"&page=1").text)

    def test_running_release_prefix_check(self):
        self.login("admin")
        with patch.dict("os.environ",LEARNFLOW_DEPLOY_SHA="abcd123"+"a"*33):
            self.assertIn("Matches the running release",self.c.get("/admin?commit=ABCD123").text)
            self.assertIn("Different from the running release",self.c.get("/admin?commit=3026955").text)
            self.assertNotIn("Matches the running release",self.c.get("/admin?commit=a").text)
