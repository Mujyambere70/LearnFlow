from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import json
import re
from db import key, now
from test_phase1 import PlatformCase


class QuizResults(PlatformCase):
    def setUp(self):
        super().setUp()
        self.user = self.login()
        self.results = self.path + "/results"
        self.lid = self.first["id"]

    def test_repeated_delivery_and_new_attempts(self):
        self.post(self.path)
        def form_id():
            return re.search(r'name="attempt_id" value="([a-f0-9]{32})"', self.c.get(self.lesson).text)[1]
        nonce = form_id()
        missed = dict(answer="74", attempt_id=nonce)
        self.assertIn("Try again", self.post(self.lesson, **missed).text)
        replay = self.post(self.lesson, **missed)
        self.assertIn("#quiz-result", replay.location)
        self.assertIn("Try again</strong>", self.c.get(replay.location).text)
        passed = dict(answer="75", attempt_id=nonce)
        first = self.post(self.lesson, **passed)
        self.assertNotEqual(first.location, replay.location)
        self.assertEqual(self.post(self.lesson, **passed).location, first.location)
        self.assertIn("Passed</strong>", self.c.get(first.location).text)
        again = self.post(self.lesson, answer="75", attempt_id=form_id())
        self.assertNotEqual(again.location, first.location)
        self.assertEqual(self.post(self.lesson, answer="75", attempt_id="bad").status_code, 400)
        self.assertEqual(len(self.s.quiz_results(self.user, self.cid)["results"]), 3)

    def test_concurrent_quiz_delivery(self):
        self.post(self.path)
        with self.c.session_transaction() as state:
            session = dict(state)
        barrier = Barrier(2)

        def send():
            client = self.app.test_client()
            with client.session_transaction() as local:
                local.update(session)
            barrier.wait(timeout=10)
            response = client.post(self.lesson, data=dict(
                csrf=session["csrf"], answer="75", attempt_id="e"*32))
            self.assertEqual(response.status_code, 302)
            return response.location

        with ThreadPoolExecutor(2) as pool:
            jobs = [pool.submit(send) for _ in range(2)]
            first, second = [job.result(timeout=30) for job in jobs]
        self.assertIn("#quiz-result", first)
        self.assertEqual(first, second)
        self.assertEqual(len(self.s.quiz_results(self.user, self.cid)["results"]), 1)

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
        # The assistant dialog has independent retry guidance outside main.
        history = self.c.get(self.results).text.split("</main>")[0]
        self.assertIn('<strong class="badge">Try again</strong>', history)
        filtered = self.c.get(self.results+"?lesson="+self.second["id"])
        self.assertEqual(filtered.status_code, 200)
        results = filtered.text.split("</main>")[0]
        self.assertIn("No records", results)
        self.assertNotIn("Try again", results)
        self.assertNotIn("1 / 1", results)

    def test_owner_and_isolation(self):
        self.assertEqual(self.c.get(self.results).status_code, 403)
        self.post(self.path)
        feedback = self.post(self.lesson, answer="wrong").text.split("</main>")[0]
        self.assertIn("Quiz results · Try again", feedback)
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

    def test_completed_study_result_survives_new_quizzes(self):
        uid = self.user["id"]
        self.s.add_question(uid, dict(topic="Algebra", question="Identity?", answer="PrivateKeyWord"))
        aid = self.s.start_attempt(uid, dict(mode="topic", topic="Algebra"))
        self.s.attempt(uid, aid, dict(answer0="PrivateKeyWord"))
        with self.s.tx(True) as t:
            self.assertNotIn("PrivateKeyWord", t.one("SELECT payload FROM attempts WHERE id=?", (aid,))["payload"])
            t.run("UPDATE attempts SET started=?,finished=? WHERE id=?", (now()-90001, now()-90000, aid))
        self.s.start_attempt(uid, dict(mode="general"))
        url = "/results?tab=study"
        page = self.c.get(url)
        self.assertIn(aid, page.text)
        self.assertIn("1 / 1", page.text)
        self.assertNotIn("PrivateKeyWord", page.text)
        self.assertEqual(page.headers["Cache-Control"], "no-store")
        self.assertIn('id="study-result"', self.c.get("/study/practice?attempt="+aid).text)
        self.login("admin")
        self.assertNotIn(aid, self.c.get(url+"&uid="+uid).text)

    def test_results_pagination_and_scope(self):
        self.assertEqual(self.app.test_client().get("/results").status_code, 302)
        self.assertEqual(self.c.get("/results?tab=invalid").status_code, 404)
        self.post(self.path)
        self.assertIn(self.results, self.c.get("/results").text)
        with self.s.tx(True) as t:
            for i in range(21):
                t.run("INSERT INTO code_submissions VALUES(?,?,?,?,?,?,?,?)",
                      (key(), self.user["id"], "howler", "PRIVATE_SOURCE", 2, 4, 33, now()+i))
        url = "/results?tab=code"
        first = self.c.get(url).text
        self.assertEqual(first.count("2 / 4"), 20)
        self.assertNotIn("PRIVATE_SOURCE", first)
        self.assertEqual(self.c.get(url+"&page=1").text.count("2 / 4"), 1)
        self.login("instructor")
        self.assertNotIn("2 / 4", self.c.get(url).text)

    def test_recent_theory_results_and_course_visibility(self):
        self.post(self.path)
        receipt = self.post(self.lesson, answer="75").location
        self.post(self.lesson, answer="wrong")
        html = self.c.get("/results").text.split("</main>")[0]
        self.assertIn("Recent results", html)
        self.assertIn(receipt, html)
        self.assertIn(self.lesson + "#assessment", html)
        with self.s.tx(True) as t:
            other = t.one("SELECT id FROM users WHERE role='instructor'")["id"]
            t.log(other, "final exam", self.lid + " 18/19 written=1 pass=1")
            for _ in range(20):
                t.log(self.user["id"], "lesson quiz", self.lid + " 9/10 written=1 pass=0")
        url = "/results?tab=theory"
        for page, count in [(0, 20), (1, 2)]:
            html = self.c.get(url+"&page="+str(page)+"&uid="+other).text
            self.assertEqual(html.count("#quiz-result"), count)
            self.assertNotIn("18 / 19", html)
        with self.s.tx(True) as t:
            t.run("UPDATE courses SET state='draft' WHERE id=?", (self.cid,))
        self.assertNotIn("#quiz-result", self.c.get(url).text)

    def test_separate_theory_rate(self):
        self.post(self.path)
        self.post(self.lesson, answer="wrong")
        self.post(self.lesson, answer="75")
        owner = self.login("admin")
        rows = self.s.analytics(owner["id"], 7, True)[1]["rows"]
        self.assertEqual(rows[1]["value"], "No data")
        self.assertEqual(rows[2]["value"], "50.0%")

    def test_assistant_results_link_and_channel_diagnostics(self):
        from unittest.mock import patch
        from werkzeug.datastructures import MultiDict

        reply = self.post("/api/ask", question="Where are my results?", provider="local")
        self.assertEqual(reply.json["results"][0]["url"], "/results")
        with patch.dict("os.environ", {}, clear=True):
            self.assertIn("Not configured", self.c.get("/notifications").text)
        self.s.preferences(self.user["id"], MultiDict([("channel", "email"), ("channel", "inapp")]))
        with self.s.tx(True) as t:
            t.run("INSERT INTO study_reviews VALUES(?,?,?,?,?,?)",
                  (self.user["id"], "test", now(), 1, 1, 250))
        self.s.schedule()
        self.s.schedule()
        with self.s.tx() as t:
            self.assertEqual(len(t.all("SELECT id FROM outbox WHERE uid=?", (self.user["id"],))), 2)
        self.assertEqual(self.c.get("/admin").status_code, 403)
        self.login("admin")
        page = self.c.get("/admin").text
        self.assertIn('id="delivery"', page)
        self.assertNotIn("flashcards are due for review", page)

    def test_stale_lesson_form_does_not_grade_replacement(self):
        self.post(self.path)
        page = self.c.get(self.lesson).text
        version = re.search(r'name="quiz_revision" value="([a-f0-9]{64})"', page)[1]
        with self.s.tx(True) as t:
            t.run("UPDATE lessons SET answer='changed' WHERE id=?", (self.lid,))
        reply = self.post(self.lesson, quiz_revision=version, answer="75", attempt_id=key())
        self.assertEqual(reply.status_code, 409)
        self.assertIn("No score was recorded", reply.text)
        self.assertNotIn('value="75"', reply.text)
        self.assertEqual(self.s.quiz_results(self.user, self.cid)["results"], [])
        self.assertEqual(self.s.detail(self.cid, self.user)["done"], 0)
        updated = re.search(r'name="quiz_revision" value="([a-f0-9]{64})"', reply.text)[1]
        passed = self.post(self.lesson, quiz_revision=updated, answer="changed", attempt_id=key())
        self.assertIn("#quiz-result", passed.location)

    def test_missed_positions_and_old_scores(self):
        self.post(self.path)
        with self.s.tx(True) as t:
            t.run("INSERT INTO files VALUES(?,?,?,?)", (
                self.lid, "assessment", "text/plain", "One|green|red|blue\nTwo|good|bad|other"))
            t.log(self.user["id"], "lesson quiz", self.lid + " 1/2 written=1 pass=0")
        failed = self.post(self.lesson, answer="75", choice1="red", choice2="bad", attempt_id=key())
        receipt = re.search(r'href="([^"]+#quiz-result)">Saved result', failed.text)[1]
        for url in [receipt, self.results, "/results?tab=theory", "/results"]:
            main = self.c.get(url).text.split("<main")[1].split("</main>")[0]
            self.assertIn('Missed questions on this attempt · <bdi dir="ltr">1, 2', main)
        rows = self.s.quiz_results(self.user, self.cid)["results"]
        self.assertCountEqual([r["missed"] for r in rows], ["", "1, 2"])
        with self.s.tx() as t:
            detail = t.one("SELECT target FROM audit WHERE target LIKE '% missed=%'")["target"]
        self.assertNotIn("green", detail)
        self.assertNotIn("red", detail)
        self.assertIn("Result unavailable", self.c.get(self.path+"?result=missing").text)

    def test_results_home_includes_recent_practice(self):
        self.assertIn('href="/results"', self.c.get("/study/cards").text)
        uid = self.user["id"]
        aid = self.s.start_attempt(uid, dict(mode="academic"))
        self.s.attempt(uid, aid, {})
        sid = key()
        with self.s.tx(True) as t:
            t.run("INSERT INTO code_submissions VALUES(?,?,?,?,?,?,?,?)",
                  (sid, uid, "howler", "PRIVATE_SOURCE", 3, 4, 42, now()))
        home = self.c.get("/results").text
        self.assertIn("submission="+sid+"#ide", home)
        self.assertIn("attempt="+aid+"#study-result", home)
        self.assertNotIn("PRIVATE_SOURCE", home)
        self.login("instructor")
        self.assertNotIn(sid, self.c.get("/results?tab=courses").text)
