import os
import unittest
from unittest.mock import patch
from app import create_app
from db import key
from demo_data import seed
from sql_params import postgres_sql
from store import Store
from werkzeug.datastructures import MultiDict
from db import now
from test_phase1 import PlatformCase, PASSWORD


class Parameters(unittest.TestCase):
    def test_literal_and_comment_boundaries(self):
        query = """SELECT '?', "q?", 'it''s?', $$?$$, $v$?$v$, ?, 50 % 7
          /* outer ? /* nested ? */ ? */ -- ?
          WHERE ? = 2"""
        translated, count = postgres_sql(query)
        self.assertEqual(count, 2)
        self.assertIn("50 %% 7", translated)
        self.assertIn("'it''s?'", translated)
        self.assertIn("$v$?$v$", translated)
        self.assertTrue(translated.endswith("WHERE %s = 2"))

    def test_json_and_escapes(self):
        query = r"""SELECT E'x\'?', data ?? ?, data ?| array[?], data @? ?"""
        sql, count = postgres_sql(query)
        self.assertEqual(count, 3)
        self.assertIn("data ? %s", sql)
        for text in ["SELECT '", "SELECT /*", "SELECT $x$"]:
            with self.assertRaises(ValueError):
                postgres_sql(text)


class Continuity(PlatformCase):
    def enroll(self):
        self.uid = self.login()["id"]
        self.post(self.path)
        with self.s.tx(True) as t:
            t.run(
                "UPDATE lessons SET question='',answer='',lab='code:howler' WHERE id=?",
                (self.first["id"],),
            )
            t.run(
                "UPDATE lessons SET question='',answer='',lab='' WHERE id=?",
                (self.second["id"],),
            )
        self.session = self.c.get("/api/offline/session").json

    def claim(self, **changes):
        item = dict(
            uid=self.uid,
            op=key(),
            kind="code",
            problem="howler",
            source="def solve(text): return text",
            revision=1,
            ms=1,
            passed=[True] * 4,
        )
        return self.c.post(
            "/api/offline/sync",
            json={**item, **changes},
            headers={"X-CSRF-Token": self.session["csrf"]},
        )

    def test_browser_only_never_certifies(self):
        self.enroll()
        self.post("/lesson/" + self.second["id"])
        self.assertEqual(self.claim().status_code, 200)
        self.post(self.lesson)
        with self.s.tx() as t:
            self.assertEqual(
                t.one("SELECT count(*) n FROM completions WHERE uid=?", (self.uid,))[
                    "n"
                ],
                2,
            )
            self.assertFalse(
                t.one("SELECT 1 FROM certificates WHERE uid=?", (self.uid,))
            )
            self.assertFalse(
                t.one("SELECT 1 FROM lesson_checks WHERE uid=?", (self.uid,))
            )

    def test_reading_last_cannot_bypass(self):
        self.enroll()
        self.assertEqual(self.claim().status_code, 200)
        self.post("/lesson/" + self.second["id"])
        self.assertFalse(
            self.s.detail(self.cid, {"id": self.uid, "role": "student"})["cert"]
        )

    def test_server_answer_supplies_evidence(self):
        self.enroll()
        with self.s.tx(True) as t:
            t.run(
                "UPDATE lessons SET question='2+2?',answer='4' WHERE id=?",
                (self.second["id"],),
            )
        end = "/lesson/" + self.second["id"]
        self.assertEqual(self.post(end, answer="3").status_code, 400)
        self.post(end, answer="4")
        self.assertEqual(self.claim().status_code, 200)
        with self.s.tx() as t:
            self.assertEqual(
                t.one("SELECT method FROM lesson_checks WHERE uid=?", (self.uid,))[
                    "method"
                ],
                "question",
            )
            self.assertTrue(
                t.one("SELECT 1 FROM certificates WHERE uid=?", (self.uid,))
            )

    def test_untrusted_sync(self):
        self.enroll()
        for bad in [
            dict(problem=[]),
            dict(source="x" * 8001),
            dict(passed=[1] * 4),
            dict(revision=True),
        ]:
            self.assertEqual(self.claim(**bad).status_code, 400)
        op = key()
        self.assertEqual(self.claim(op=op).status_code, 200)
        self.assertTrue(self.claim(op=op).json["saved"])
        with self.s.tx() as t:
            self.assertEqual(
                t.one(
                    "SELECT count(*) n FROM code_submissions WHERE uid=?", (self.uid,)
                )["n"],
                1,
            )

    def test_engine_and_rollback(self):
        self.assertEqual(self.s.pg, bool(os.getenv("TEST_DATABASE_URL")))
        with self.s.tx() as t:
            if self.s.pg:
                self.assertIn("PostgreSQL", t.one("SELECT version() AS v")["v"])
            self.assertEqual(
                t.one("SELECT '?' AS mark, ? AS val, '5%' AS pct /* ? */", ("hello?",)),
                dict(mark="?", val="hello?", pct="5%"),
            )
        marker = key()
        with self.assertRaises(RuntimeError):
            with self.s.tx(True) as t:
                t.log("test", "rollback", marker)
                raise RuntimeError()
        with self.s.tx() as t:
            self.assertFalse(t.one("SELECT 1 FROM audit WHERE target=?", (marker,)))

    def test_upgrade_preserves_existing_progress(self):
        self.enroll()
        with self.s.tx(True) as t:
            t.run("DROP TABLE lesson_checks")
            t.run("INSERT INTO completions VALUES(?,?)", (self.uid, self.first["id"]))
            count = t.one("SELECT count(*) n FROM users")
        for _ in range(2):
            upgraded = Store(self.s.url)
            with upgraded.tx() as t:
                self.assertEqual(count, t.one("SELECT count(*) n FROM users"))
                self.assertFalse(t.all("SELECT * FROM lesson_checks"))
                self.assertTrue(
                    t.one("SELECT 1 FROM completions WHERE uid=?", (self.uid,))
                )

    def test_local_scope_and_logout(self):
        user = self.login()
        self.assertEqual(self.c.get_cookie("lf_scope").value, user["id"])
        self.assertFalse(self.c.get_cookie("session").secure)
        self.assertNotIn("csrf", self.c.get("/api/offline").json)
        self.post("/logout")
        self.assertIsNone(self.c.get_cookie("lf_scope"))

    def test_production_session_and_seed(self):
        with patch.dict(os.environ, LEARNFLOW_PRODUCTION="1"):
            app = create_app(
                dict(DATABASE_URL=self.s.url, SECRET_KEY=key(), TESTING=True)
            )
            self.assertTrue(app.config["SESSION_COOKIE_SECURE"])
            with self.assertRaises(RuntimeError):
                seed(self.s, PASSWORD)

    def test_legacy_claim_cannot_issue_new_track(self):
        self.enroll()
        with self.s.tx(True) as t:
            teacher = t.one("SELECT owner FROM courses WHERE id=?", (self.cid,))[
                "owner"
            ]
            t.run(
                "INSERT INTO certificates VALUES(?,?,?,?,?,?)",
                (key(), self.uid, self.cid, "Student", "Legacy course", now()),
            )
        track = self.s.path_action(teacher, dict(action="create", title="Review"))
        for field, value in (("courses", self.cid), ("problems", "howler")):
            self.s.path_action(
                teacher,
                MultiDict(
                    dict(action="stage", track=track, title=field, **{field: value})
                ),
            )
        self.s.path_action(teacher, dict(action="publish", track=track))
        self.s.path_action(self.uid, dict(action="join", track=track))
        self.assertEqual(self.claim().status_code, 200)
        with self.s.tx() as t:
            self.assertTrue(
                t.one("SELECT 1 FROM certificates WHERE uid=?", (self.uid,))
            )
            self.assertFalse(
                t.one("SELECT 1 FROM track_certs WHERE uid=?", (self.uid,))
            )
