import csv
from io import StringIO
import json
from unittest.mock import patch

from db import Missing, now
from test_phase1 import PlatformCase


class Recovery(PlatformCase):
    def setUp(self):
        super().setUp()
        self.uid = self.login()["id"]
        self.post(self.path)

    def rows(self, path):
        response = self.c.get(path)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["Cache-Control"])
        return list(csv.DictReader(StringIO(response.data.decode("utf-8-sig"))))

    def test_topic_identity_retry_and_changed_question(self):
        name = "Unit: 2"
        question = dict(topic=name, question="A", answer="First")
        self.s.add_question(self.uid, question)
        self.s.add_question(self.uid, dict(topic=name, question="B", answer="Second"))
        self.s.add_question(self.uid, dict(topic="Elsewhere", question="A", answer="Unrelated"))
        aid = self.s.start_attempt(self.uid, dict(mode="topic", topic=name))
        self.assertIn(aid, self.c.get("/study/practice").text)
        self.s.attempt(self.uid, aid, dict(answer1="Second"))
        result = self.c.get("/study/practice?attempt="+aid).text
        self.assertIn(name, result)
        self.assertIn("Retry missed questions", result)
        self.assertIn(name, self.c.get("/results?tab=study&outcome=review").text)
        new = self.s.retry_missed(self.uid, aid)
        self.assertEqual(self.s.attempt(self.uid, new)["questions"], ["A"])
        self.s.add_question(self.uid, dict(question, answer="Updated"))
        with self.assertRaises(Missing):
            self.s.attempt(self.uid, new, dict(answer0="First"))
        current = self.s.retry_missed(self.uid, aid)
        self.s.attempt(self.uid, current, dict(answer0="Updated"))
        self.assertEqual(self.s.attempt(self.uid, current)["result"]["score"], 1)
        self.assertEqual(self.s.attempt(self.uid, aid)["result"]["correct"], [False,True])
        self.assertNotIn("Updated", self.c.get("/results/export.csv?tab=study").text)
        self.login("instructor")
        self.assertEqual(self.post("/study/practice", action="retry_missed", id=aid).status_code, 404)

    def test_study_filter_matches_csv_and_keeps_legacy_attempts(self):
        cases = [
            ("en", dict(wpm=38, accuracy=93)),
            ("topic", dict(score=1, correct=[True])),
            ("topic:=not-a-formula", dict(score=0, correct=[False])),
            ("general", dict(score=0, correct=[True], expired=True)),
        ]
        with self.s.tx(True) as t:
            for i,(mode,result) in enumerate(cases):
                t.run("INSERT INTO attempts VALUES(?,?,?,?,?,?,?)",
                      (f"receipt{i}",self.uid,mode,"[]",now(),now(),json.dumps(result)))
        for outcome,visible in [("passed",[1]),("typing",[0]),("expired",[3]),
                                ("review",[2,3]),("unknown",[0,1,2,3])]:
            suffix = "?tab=study&outcome="+outcome
            html = self.c.get("/results"+suffix).text
            self.assertEqual([i for i in range(4) if f"receipt{i}" in html], visible)
            rows = self.rows("/results/export.csv"+suffix)
            self.assertEqual(len(rows),len(visible))
            if outcome == "review":
                self.assertIn("'=not-a-formula",[r["Course or problem"] for r in rows])

    def test_code_filtered_pagination_and_export(self):
        with self.s.tx(True) as t:
            for i in range(22):
                t.run("INSERT INTO code_submissions VALUES(?,?,?,?,?,?,?,?)",
                      (str(i),self.uid,"howler","Not in scores",4 if i == 0 else 1,4,100,now()))
        suffix = "?tab=code&outcome=review"
        html = self.c.get("/results"+suffix).text
        self.assertIn("outcome=review&amp;page=1", html)
        self.assertEqual(html.count("1 / 4"),20)
        self.assertEqual(self.c.get("/results"+suffix+"&page=1").text.count("1 / 4"),1)
        self.assertEqual(len(self.rows("/results/export.csv"+suffix)),21)
        self.assertEqual(len(self.rows("/results/export.csv?tab=code&outcome=passed")),1)

    def test_archived_writing_is_private_and_deletion_requires_confirmation(self):
        root = "/study/writing"
        draft = "Текст учебной работы"
        first = self.post(root, action="save_draft", body=draft)
        self.assertEqual(first.status_code,303)
        did = first.location.split("=")[1]
        again = self.post(root, action="save_draft", body=draft)
        self.assertEqual(again.location, first.location)
        self.assertIn(draft,self.c.get(first.location).text)
        path = root + "/drafts/" + did
        self.assertEqual(self.c.get(path+".txt").text, draft)
        self.assertEqual(self.post(path+"/delete").status_code,400)
        self.login("instructor")
        self.assertNotIn(draft, self.c.get(root+"/drafts").text)
        for url in (first.location,path+".txt"):
            self.assertEqual(self.c.get(url).status_code,404)
        self.assertEqual(self.post(path+"/delete",confirm="yes").status_code,404)
        self.login()
        self.assertIn(draft, self.c.get(root+"/drafts").text)
        self.assertEqual(self.post(path+"/delete",confirm="yes").status_code,303)
        self.assertEqual(self.c.get(first.location).status_code,404)

    def test_copy_note_never_replaces_the_original(self):
        nid = self.s.save_note(self.uid,dict(title="First",body="Original"))
        r = self.post("/study/notes",id=nid,action="copy",revision="1",title="Copy",body="Edited")
        self.assertEqual(r.status_code,303)
        self.assertNotIn(nid, r.location)
        note = self.s.notebook(self.uid,nid)["note"]
        self.assertEqual((note["body"],note["revision"]),("Original",1))

    def test_course_follow_up_excludes_passed_retries(self):
        url = "/builder/"+self.cid+"/progress.csv?view=review"
        self.post(self.lesson,answer="wrong")
        with self.s.tx(True) as t:
            t.log(self.uid,"lesson quiz",self.first["id"]+" 0/3 written=0 missed=1,2,3 pass=0")
        self.assertEqual(self.c.get(url).status_code,403)
        self.login("instructor")
        report = self.rows(url)
        self.assertEqual(len(report),1)
        self.assertEqual(report[0]["Tried without passing"],"1")
        self.assertEqual(report[0]["Failed attempts with written errors"],"2")
        self.assertEqual(report[0]["Failed attempts with missed choices"],"1")
        self.login()
        self.post(self.lesson,answer="75")
        self.login("instructor")
        self.assertEqual(self.rows(url),[])

    def test_daily_summary_matches_private_export_and_excludes_unfinished_work(self):
        from learning_record import daily_activity
        stamp = now()
        self.s.start_attempt(self.uid, dict(mode="general"))
        aid = self.s.start_attempt(self.uid, dict(mode="academic"))
        self.s.attempt(self.uid, aid, {})
        self.post(self.lesson,answer="miss")
        self.post(self.lesson,answer="75")
        with self.s.tx(True) as t:
            t.run("INSERT INTO study_minutes VALUES(?,?)",(self.uid, stamp//60-1440))
            t.run("INSERT INTO study_minutes VALUES(?,?)",(self.uid, stamp//60+1440))
            t.run("INSERT INTO recall_events VALUES(?,?,?,?)",("review",self.uid,stamp,3))
            t.run("INSERT INTO code_submissions VALUES(?,?,?,?,?,?,?,?)",
                  ("sample",self.uid,"howler","private",1,4,100,stamp))
            t.run("INSERT INTO study_minutes SELECT id,? FROM users WHERE role='owner'",(stamp//60,))
        daily = daily_activity(self.s,self.uid,7,now())
        self.assertEqual(sum(r["minutes"] for r in daily),1)
        path = "/analytics/activity"
        rows = self.rows(path+".csv?days=7")
        self.assertEqual(len(rows),7)
        for col,total in zip(list(rows[0])[1:],[1,1,1,1,2]):
            self.assertEqual(sum(int(r[col]) for r in rows),total)
        self.assertIn("activity.csv?days=84",self.c.get(path+"?days=84").text)
        self.assertEqual(self.c.get(path+"?days=800").status_code,400)
        self.login("instructor")
        self.assertEqual(self.c.get(path+".csv").status_code,403)
        self.assertEqual(self.c.get(path).status_code,403)

    def test_comparison_splits_complete_days_and_exports_numeric_change(self):
        stamp = 1736899200 + 3600  # 15 January 2025, 01:00 UTC
        with self.s.tx(True) as t:
            for offset in (-1, 0, 1, 2, 7, 8, 14, 15):
                t.run("INSERT INTO study_minutes VALUES(?,?)",(self.uid,stamp//60-offset*1440))
            t.run("INSERT INTO study_minutes SELECT id,? FROM users WHERE role='owner'",
                  (stamp//60-1440,))
            for i in [3, 10, 11]:
                t.run("INSERT INTO recall_events VALUES(?,?,?,?)",(str(i),self.uid,stamp-i*86400,4))
        path = "/analytics/activity/compare.csv"
        with patch("learning_record.now",return_value=stamp):
            rows = {r["Metric"]:r for r in self.rows(path+"?days=7")}
            page = self.c.get("/analytics/activity?days=7").text
        self.assertIn("2025-01-08 – 2025-01-14",page)
        self.assertIn(path+"?days=7",page)
        self.assertEqual(len(rows),7)
        minutes = rows["Active minutes"]
        self.assertEqual(list(minutes.values())[:4],["2025-01-01","2025-01-07","2025-01-08","2025-01-14"])
        self.assertEqual((minutes["Previous"],minutes["Latest"],minutes["Change"]),("2","3","1"))
        self.assertEqual(rows["Active days"]["Latest"],"4")
        self.assertEqual(rows["Longest streak (days)"]["Latest"],"3")
        self.assertEqual(rows["Longest streak (days)"]["Previous"],"2")
        self.assertEqual(rows["Flashcard reviews"]["Change"],"-1")
        self.assertEqual(rows["PyJudge submissions"]["Latest"],"0")
        self.assertEqual(self.c.get(path+"?days=1").status_code,400)
        self.login("instructor")
        self.assertEqual(self.c.get(path).status_code,403)

    def test_future_metrics_are_excluded_from_progress(self):
        stamp = now()
        with patch("insights.now",return_value=stamp):
            baseline = self.s.analytics(self.uid,7)
            with self.s.tx(True) as t:
                t.run("INSERT INTO study_minutes VALUES(?,?)",(self.uid,stamp//60+1))
                t.run("INSERT INTO recall_events VALUES(?,?,?,?)",("later",self.uid,stamp+60,4))
                t.run("INSERT INTO code_submissions VALUES(?,?,?,?,?,?,?,?)",
                      ("later",self.uid,"howler","private",1,4,100,stamp+60))
            self.assertEqual(self.s.analytics(self.uid,7),baseline)
