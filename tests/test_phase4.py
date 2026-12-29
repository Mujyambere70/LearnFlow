import gzip
from unittest.mock import patch

from db import Invalid, Missing, Tx, key
from test_phase1 import PlatformCase


class PhaseFour(PlatformCase):
    def student(self):
        uid = self.login()["id"]
        self.post(self.path)
        self.session = self.c.get("/api/offline/session").json
        return uid

    def sync(self, **data):
        return self.c.post(
            "/api/offline/sync",
            json={"uid": self.session["uid"], "op": key(), **data},
            headers={"X-CSRF-Token": self.session["csrf"]},
        )

    def code(self, **kwargs):
        return self.sync(
            **dict(
                dict(
                    kind="code",
                    problem="howler",
                    revision=1,
                    passed=[True] * 4,
                    ms=22,
                    source="def solve(text): return text.upper()",
                ),
                **kwargs
            )
        )

    def lab(self, lab, question=""):
        with self.s.tx(True) as t:
            t.run(
                "UPDATE lessons SET lab=?,question=? WHERE id=?",
                (lab, question, self.first["id"]),
            )

    def done(self):
        with self.s.tx() as t:
            return bool(
                t.one(
                    "SELECT 1 FROM completions WHERE uid=? AND lid=?",
                    (self.session["uid"], self.first["id"]),
                )
            )

    def test_quick_lecture(self):
        uid = self.student()
        r = self.post(
            "/study/notes",
            action="quick",
            title="Light",
            body="Optics studies light. Prisms split white light.",
        )
        self.assertIn("/study/practice?attempt=", r.location)
        self.assertIn("Server-checked quiz", self.c.get(r.location).text)
        snapshot = self.s.offline_data(uid)
        self.assertEqual(snapshot["notes"][0]["title"], "Light")
        self.assertTrue(any("Prisms" in c["back"] for c in snapshot["cards"]))

    def test_deck_grading_and_certificate(self):
        owner = self.login("instructor")
        deck = self.s.new_deck(owner["id"], dict(title="Units"), [("Frequency", "Hz")])
        self.s.build(
            owner,
            dict(
                self.first,
                action="lesson",
                lab="deck:" + deck,
                deadline="2099-01-01",
                question="",
                answer="",
            ),
            self.cid,
        )
        with self.s.tx(True) as t:
            t.run("UPDATE courses SET state='published' WHERE id=?", (self.cid,))
        self.post("/logout")
        uid = self.student()
        self.assertIn("2099-01-01", self.c.get("/").text)
        self.post("/lesson/" + self.second["id"], answer="100")
        for value, passed in [("cm", False), ("Hz", True)]:
            aid = self.s.start_deck(uid, deck, self.first["id"])
            self.s.attempt(uid, aid, dict(answer0=value))
            self.assertEqual(self.done(), passed)
        self.assertNotIn("2099-01-01", self.c.get("/").text)
        self.assertTrue(self.s.detail(self.cid, self.s.current(self._sid()))["cert"])

    def _sid(self):
        with self.c.session_transaction() as sess:
            return sess["sid"]

    def test_deck_authorization(self):
        uid = self.student()
        deck = self.s.new_deck(uid, dict(title="Private"), [("a", "b")])
        with self.assertRaises(PermissionError):
            self.s.start_deck(uid, deck, self.first["id"])
        self.post("/logout")
        owner = self.login("instructor")
        with self.assertRaises(Missing):
            self.s.start_deck(owner["id"], deck)
        with self.assertRaises(Invalid):
            self.s.build(
                owner, dict(self.first, action="lesson", lab="deck:" + deck), self.cid
            )

    def test_dashboard_and_query_count(self):
        uid = self.student()
        calls = []
        run = Tx.run

        def count(t, *args, **kwargs):
            calls.append(args[0])
            return run(t, *args, **kwargs)

        def load():
            calls.clear()
            with patch.object(Tx, "run", count):
                self.s.today(uid)
                self.s.offline_data(uid)
            return len(calls)

        before = load()
        for i in range(10):
            self.s.new_deck(uid, dict(title="Units " + str(i)), [("Area", "m²")])
        self.assertEqual(before, load())
        for label in [
            "Daily challenge",
            "Units 9",
            "GPA",
            "Resume lesson",
            "Streak days",
        ]:
            self.assertIn(label, self.c.get("/").text)

    def test_invalid_deadline(self):
        with self.s.tx(True) as t, self.assertRaises(Invalid):
            self.s.deadline(t, self.first["id"], "2027-02-30")

    def test_practice_only(self):
        self.student()
        self.lab("code:howler")
        self.assertIn('id="ide"', self.c.get(self.lesson).text)
        self.code(passed=[False] * 4)
        self.assertFalse(self.done())
        self.assertEqual(self.code().status_code, 200)
        self.assertTrue(self.done())

    def test_question_required(self):
        self.student()
        self.lab("code:howler", "Percentage?")
        self.code()
        self.assertFalse(self.done())
        self.post(self.lesson, answer="75")
        self.assertTrue(self.done())

    def test_sync_authentication_and_csrf(self):
        self.assertEqual(self.c.get("/api/offline").status_code, 302)
        self.student()
        self.assertEqual(self.c.post("/api/offline/sync", json={}).status_code, 400)
        self.assertEqual(self.sync(uid=key()).status_code, 403)
        self.assertEqual(self.sync(kind="note", op="bad").status_code, 400)

    def test_duplicate_code(self):
        self.student()
        op = key()
        self.assertGreater(self.code(op=op).json["xp"], 0)
        self.assertTrue(self.code(op=op).json["saved"])
        with self.s.tx() as t:
            self.assertEqual(t.one("SELECT count(*) n FROM code_submissions")["n"], 1)

    def test_invalid_code_reports(self):
        self.student()
        for changes in [
            dict(revision=0),
            dict(passed=[1] * 4),
            dict(ms=-1),
            dict(source="def :"),
        ]:
            self.assertEqual(self.code(**changes).status_code, 400)

    def test_conflict_retains_both_versions(self):
        uid = self.student()
        nid = self.s.save_note(uid, dict(title="One", body="A"))
        args = dict(
            kind="note",
            id=nid,
            title="One",
            revision=str(self.s.offline_data(uid)["notes"][0]["revision"]),
        )
        self.sync(**args, body="B")
        operation = key()
        response = self.sync(**args, op=operation, body="C").json
        self.assertEqual(self.sync(**args, op=operation, body="C").json, response)
        self.assertTrue(response["conflict"])
        self.assertNotEqual(response["copy_id"], nid)
        self.assertEqual(next(n["body"] for n in self.s.offline_data(uid)["notes"]
                              if n["id"] == response["copy_id"]), "C")
        self.assertEqual(
            {n["body"] for n in self.s.offline_data(uid)["notes"]}, {"B", "C"}
        )

    def test_new_note_replay(self):
        uid = self.student()
        data = dict(
            kind="note", op=key(), id=key(), newNote="yes", title="Test", body="A"
        )
        for _ in range(2):
            self.assertEqual(self.sync(**data).status_code, 200)
        self.assertEqual(len(self.s.offline_data(uid)["notes"]), 1)

    def test_card_schedule_and_replay(self):
        uid = self.student()
        card = self.s.offline_data(uid)["cards"][0]
        data = dict(kind="card", card=card["id"], deck=card["deck"], due="0", grade="4")
        self.assertEqual(self.sync(**data).status_code, 200)
        self.assertTrue(self.sync(**data).json["stale"])
        self.assertEqual(self.sync(**dict(data, deck=key())).status_code, 404)

    def test_simultaneous_first_review_counts_once(self):
        uid = self.student()
        item = self.s.offline_data(uid)["cards"][0]
        data = dict(kind="card", card=item["id"], deck=item["deck"], due="0", grade="4")
        self.assertTrue(self.sync(**data).json["saved"])
        original = Tx.one

        def before_insert(tx, sql, *args, **kwargs):
            # Simulate a first read before the other device commits its insert.
            if "SELECT * FROM study_reviews" in sql:
                return None
            return original(tx, sql, *args, **kwargs)

        with patch.object(Tx, "one", before_insert):
            self.assertTrue(self.sync(**data).json["stale"])
        with self.s.tx() as t:
            self.assertEqual(t.one("SELECT count(*) n FROM recall_events WHERE uid=?", (uid,))["n"], 1)

    def test_public_shell_and_compression(self):
        self.student()
        self.assertNotIn(self.session["uid"], self.c.get("/offline").text)
        with self.c.get("/static/manifest.json") as manifest:
            self.assertEqual(manifest.json["scope"], "/")
        with self.c.get("/sw.js") as worker:
            self.assertIn("credentials:'omit'", worker.text)
        with self.c.get("/static/style.css", headers={"Accept-Encoding": "gzip"}) as r:
            self.assertEqual(r.headers["Content-Encoding"], "gzip")
            self.assertIn(b"daily-grid", gzip.decompress(r.data))
        self.assertNotIn(
            "Content-Encoding",
            self.c.get("/api/offline", headers={"Accept-Encoding": "gzip"}).headers,
        )

    def test_activity_links_follow_the_lesson(self):
        self.student()
        for lab, question, targets in (
            ("code:howler", "Percentage?", ["practice", "assessment"]),
            ("code:howler", "", ["practice"]),
            ("", "Percentage?", ["assessment"]),
            ("", "", []),
        ):
            with self.subTest(lab=lab, question=question):
                self.lab(lab, question)
                page = self.c.get(self.lesson).text
                if targets:
                    nav = page.split('<nav class="lesson-links"', 1)[1].split("</nav>", 1)[0]
                    self.assertEqual(nav.count('href="#'), len(targets))
                    for target in targets:
                        self.assertIn(f'href="#{target}"', nav)
                        self.assertEqual(page.count(f'id="{target}"'), 1)
                    if "practice" in targets:
                        self.assertIn("Practice quiz", nav)
                    if "assessment" in targets:
                        self.assertIn("Theory quiz", nav)
                    if len(targets) == 2:
                        self.assertLess(page.index('id="practice"'), page.index('id="assessment"'))
                        self.assertLess(nav.index('Practice quiz'), nav.index('Theory quiz'))
                else:
                    self.assertNotIn('class="lesson-links"', page)

    def test_instructor_preview_has_no_missing_quiz_target(self):
        self.lab("code:howler", "Percentage?")
        self.login("instructor")
        page = self.c.get(self.lesson).text
        self.assertIn('href="#practice"', page)
        self.assertNotIn('href="#assessment"', page)
