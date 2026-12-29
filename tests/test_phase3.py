"""No solution is executed by these server tests. Browser execution lives in tools/judge_check.py."""

import ast
import hashlib
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
from test_phase1 import PlatformCase
from code_reviewer import review
from problems import PROBLEMS, LEVELS
from db import Invalid, key
from similarity import code_vectors, code_similarity
from study_store import PASSAGES

SOURCE = "def solve(text):\n    return text.upper()"


class Analysis(unittest.TestCase):
    def test_static_only(self):
        with TemporaryDirectory() as folder:
            target = Path(folder) / "untouched"
            self.assertTrue(review(f"open({str(target)!r},'w')\n" + SOURCE)["valid"])
            self.assertFalse(target.exists())
        for module in ("judge_store", "judge_views", "code_reviewer", "similarity"):
            tree = ast.parse(
                (Path(__file__).resolve().parents[1] / (module + ".py")).read_text()
            )
            self.assertFalse(
                any(
                    isinstance(n, ast.Call)
                    and getattr(n.func, "id", "") in {"exec", "eval", "compile"}
                    for n in ast.walk(tree)
                )
            )

    def test_catalog(self):
        self.assertGreaterEqual(len(PROBLEMS), 22)
        self.assertEqual({p["level"] for p in PROBLEMS.values()}, set(LEVELS))
        for p in PROBLEMS.values():
            self.assertGreater(len(p["tests"]), 2)
            self.assertEqual(len(p["hints"]), 2)
            self.assertTrue(review(p["starter"])["valid"])

    def test_invalid_source(self):
        for text in ("", None, 0, "a" * 8001, "\0"):
            with self.assertRaises(Invalid):
                review(text)
        for text in ("def solve(:", "x=5", "async def solve(x): pass"):
            self.assertFalse(review(text)["valid"])

    def test_feedback(self):
        report = review(
            "def solve(myValue):\n    unusedValue=1\n    if myValue and True:\n        for n in myValue:\n            if n:\n                if n>1: return n"
        )
        self.assertEqual(report["complexity"], 6)
        self.assertEqual(len({x[0] for x in report["issues"]}), 4)

    def test_renaming_and_comments(self):
        a = code_vectors(SOURCE)
        b = code_vectors("# unrelated\ndef solve(name):\n    return name.upper()")
        self.assertAlmostEqual(code_similarity(a, b), 1)
        self.assertLess(
            code_similarity(
                a, code_vectors("def solve(n): return [i*i for i in range(n) if i]")
            ),
            0.85,
        )


class Judge(PlatformCase):
    def setUp(self):
        super().setUp()
        self.user = self.login()
        self.uid = self.user["id"]

    def payload(self, source=SOURCE):
        report = self.post("/api/code/review", source=source, problem="howler").json
        return dict(
            ticket=report["ticket"],
            problem="howler",
            source=source,
            ms=22,
            passed=[True] * 4,
        )

    def send(self, data):
        with self.c.session_transaction() as session:
            token = session["csrf"]
        return self.c.post(
            "/api/code/submit", json=data, headers={"X-CSRF-Token": token}
        )

    def test_access_and_headers(self):
        guest = self.app.test_client()
        for path in ("/code", "/code/leaderboard", "/code/howler", "/code/runtime"):
            self.assertEqual(guest.get(path).status_code, 302)
            self.assertEqual(self.c.get(path).status_code, 200)
        csp = self.c.get("/code/runtime").headers["Content-Security-Policy"]
        for rule in ("connect-src 'none'", "sandbox allow-scripts", "worker-src blob:"):
            self.assertIn(rule, csp)
        self.assertNotIn("allow-same-origin", csp)
        self.assertNotIn(
            "unsafe-eval", self.c.get("/code/howler").headers["Content-Security-Policy"]
        )
        self.assertEqual(self.c.get("/code/missing").status_code, 404)
        self.assertEqual(self.c.get("/code/review/howler").status_code, 403)
        self.assertIn("/code/picnic", self.c.get("/?q=Picnic").text)

    def test_csrf(self):
        self.assertEqual(
            self.c.post("/api/code/submit", json=self.payload()).status_code, 400
        )
        self.assertEqual(self.c.post("/api/code/review").status_code, 400)
        self.assertEqual(self.c.post("/code/howler/hint").status_code, 400)

    def test_open_exact_saved_submission(self):
        first = self.payload(SOURCE + "  # earlier <script>ignored</script>")
        self.assertEqual(self.send(first).status_code, 200)
        with self.s.tx() as t:
            sid = t.one("SELECT id FROM code_submissions WHERE uid=?", (self.uid,))["id"]
        self.assertEqual(self.send(self.payload()).status_code, 200)
        path = "/code/howler?submission="+sid
        listing = self.c.get("/results?tab=code").text
        self.assertIn(path, listing)
        self.assertNotIn("earlier", listing)
        page = self.c.get(path)
        self.assertIn("earlier &lt;script&gt;", page.text)
        self.assertEqual(page.headers["Cache-Control"], "no-store")
        self.assertEqual(self.c.get("/code/picnic?submission="+sid).status_code, 404)
        self.assertEqual(self.c.get("/code/howler?submission=").status_code, 404)
        self.login("instructor")
        self.assertEqual(self.c.get(path).status_code, 404)
        with self.s.tx() as t:
            self.assertEqual(t.one("SELECT count(*) n FROM code_submissions")["n"], 2)

    def test_wrong_report(self):
        data = self.payload()
        for changes in (
            dict(xp=999),
            dict(ms=-1),
            dict(ms=True),
            dict(ms=5001),
            dict(passed=[1] * 4),
            dict(passed=[True]),
            dict(source=SOURCE + " "),
            dict(problem="picnic"),
            dict(ticket="bad"),
        ):
            self.assertEqual(self.send({**data, **changes}).status_code, 400)
        self.assertEqual(self.send({**data, "problem": "unknown"}).status_code, 404)
        self.assertFalse(self.s.leaderboard())

    def test_replay_and_award(self):
        data = self.payload()
        self.assertEqual(self.send(data).json["xp"], 10)
        self.assertEqual(self.send(data).status_code, 400)
        self.assertEqual(self.send(self.payload()).json["xp"], 0)
        self.assertEqual(self.s.leaderboard()[0]["solved"], 1)

    def test_failed_result(self):
        data = self.payload()
        data["passed"][2] = False
        self.assertEqual(self.send(data).json["xp"], 0)
        self.assertEqual(self.s.code_profile(self.uid, "howler")["latest"]["passed"], 3)
        self.assertFalse(self.s.leaderboard())

    def test_user_binding(self):
        data = self.payload()
        self.post("/logout")
        self.login("instructor")
        self.c.get("/code")
        self.assertEqual(self.send(data).status_code, 403)
        self.assertEqual(self.post("/code/howler/hint", level=1).status_code, 403)
        self.assertNotIn("return text.upper()", self.c.get("/code/howler").text)

    def test_stale_ticket(self):
        data = self.payload()
        with patch.dict(PROBLEMS["howler"], revision=2):
            self.assertEqual(self.send(data).status_code, 400)
        with patch(
            "itsdangerous.timed.TimestampSigner.get_timestamp",
            return_value=int(time.time()) + 200,
        ):
            self.assertEqual(self.send(data).status_code, 400)

    def test_builder_lab_binding(self):
        self.post("/logout")
        self.login("instructor")
        lesson = {**self.first, "action": "lesson", "lab": "code:unknown"}
        self.assertEqual(self.post("/builder/" + self.cid, **lesson).status_code, 400)
        lesson["lab"] = "code:picnic"
        self.assertEqual(self.post("/builder/" + self.cid, **lesson).status_code, 302)
        self.assertIn("/code/picnic", self.c.get(self.lesson).text)

    def test_cross_student_ticket(self):
        data = self.payload()
        self.post("/logout")
        self.s.register(
            dict(email="peer@example.org", name="Peer", password="test-password-123")
        )
        self.post("/login", email="peer@example.org", password="test-password-123")
        self.c.get("/code")
        self.assertEqual(self.send(data).status_code, 400)

    def test_grades_are_limited_to_enrolled_students(self):
        self.post(self.path)
        with self.s.tx(True) as t:
            t.run(
                "UPDATE lessons SET lab=? WHERE id=?", ("code:howler", self.first["id"])
            )
        self.assertIn(self.lesson, self.c.get("/code/howler").text)
        self.send(self.payload())
        self.post("/logout")
        teacher = self.login("instructor")
        self.assertEqual(self.s.lab_grades(teacher, "howler")[0]["score"], 4)
        with self.assertRaises(PermissionError):
            self.s.lab_grades(dict(id=key(),role="instructor"),"howler")
        peer=self.s.register(dict(name="Peer",email="peer@school.org",password=key()),"instructor")
        self.assertFalse(self.s.lab_grades(dict(id=peer,role="instructor"),"howler"))
        self.assertIn("4 / 4", self.c.get("/code/review/howler").text)

    def test_judge_translations(self):
        from i18n import CATALOGS
        import re

        folder = Path(__file__).resolve().parents[1] / "templates/code"
        labels = {
            key
            for p in folder.glob("*.html")
            for key in re.findall(r"\bt\('([^']+)'\)", p.read_text())
        }
        labels.update(LEVELS)
        for catalog in CATALOGS.values():
            self.assertFalse(labels - catalog.keys())

    def test_rate_limit(self):
        data = self.payload()
        with patch.object(self.s, "rate", return_value=False):
            self.assertEqual(self.send(data).status_code, 429)
            self.assertEqual(
                self.post(
                    "/api/code/review", problem="howler", source=SOURCE
                ).status_code,
                429,
            )

    def test_progressive_hints(self):
        self.assertEqual(self.post("/code/howler/hint", level=2).status_code, 400)
        for level in (1, 1, 2):
            self.assertEqual(
                self.post("/code/howler/hint", level=level).status_code, 303
            )
        self.assertEqual(self.s.code_profile(self.uid)["balance"], 2)
        self.s.unlock_hint(self.uid, "picnic", "1")
        with self.assertRaises(Invalid):
            self.s.unlock_hint(self.uid, "picnic", "2")

    def test_concurrent_award(self):
        data = self.payload()

        def attempt(_):
            ticket = [
                self.uid,
                "howler",
                1,
                hashlib.sha256(SOURCE.encode()).hexdigest(),
                key(),
            ]
            return self.s.submit_code(self.uid, data, ticket)["xp"]

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(attempt, range(2))), [0, 10])

    def test_lab_requires_solution_and_quiz(self):
        self.post(self.path)
        with self.s.tx(True) as t:
            t.run(
                "UPDATE lessons SET lab=? WHERE id=?", ("code:howler", self.first["id"])
            )
        self.assertIn("/code/howler", self.c.get(self.lesson).text)
        self.assertEqual(self.post(self.lesson, answer="75").status_code, 400)
        self.send(self.payload())
        self.assertEqual(self.post(self.lesson, answer="wrong").status_code, 400)
        self.post(self.lesson, answer="75")
        self.assertEqual(self.s.detail(self.cid, self.user)["done"], 1)

    def test_study_bonus_and_streak(self):
        for _ in range(2):
            aid = self.s.start_attempt(self.uid, dict(mode="ru"))
            self.s.attempt(self.uid, aid, dict(typed=PASSAGES["ru"]))
        self.assertEqual(self.s.leaderboard()[0]["study"], 5)
        with self.s.tx(True) as t:
            self.s.study_reward(
                t, self.uid, "topic", dict(score=1, correct=[True], expired=False)
            )
            t.run("UPDATE rewards SET day=day-1 WHERE event LIKE ?", ("quiz:%",))
        self.assertEqual(self.s.leaderboard()[0]["streak"], 2)

    def test_matches_are_scoped(self):
        self.send(self.payload())
        other = self.s.register(
            dict(name="Peer", email="peer@example.org", password=key())
        )
        with self.s.tx(True) as t:
            t.run(
                "INSERT INTO code_submissions VALUES(?,?,?,?,?,?,?,?)",
                (key(), other, "howler", SOURCE, 4, 4, 2, 1),
            )
        self.post("/logout")
        self.login("instructor")
        self.c.get("/code")
        self.assertNotIn("100.0%", self.c.get("/code/review/howler").text)
        self.post("/logout")
        owner=self.login("admin")
        self.assertIn("100.0%", self.c.get("/code/review/howler").text)
        self.assertNotIn(SOURCE, self.s.dashboard("code_submissions", True, owner["id"]))

    def test_console_workspace(self):
        for slug in ("roll-call", "running-balance", "word-podium"):
            page = self.c.get("/code/" + slug)
            self.assertEqual(page.status_code, 200)
            self.assertIn('data-mode="stdio"', page.text)
            self.assertIn("def solve():", page.text)
            self.assertIn("stdin:", page.text)
            self.assertNotIn(PROBLEMS[slug]["hints"][1], page.text)

    def test_console_ticket_cannot_change_exercise(self):
        source = "def solve():\n    print(input())"
        ticket = self.post("/api/code/review", source=source, problem="roll-call").json["ticket"]
        data = dict(ticket=ticket, problem="word-podium", source=source,
                    passed=[True] * 4, ms=50)
        self.assertEqual(self.send(data).status_code, 400)
        self.assertFalse(self.s.leaderboard())

    def test_malformed_submission_types(self):
        data = self.payload()
        for change in (dict(source=[]), dict(passed="1111"), dict(ms=0.1),
                       dict(ticket=None), dict(ticket="x" * 1025)):
            self.assertEqual(self.send({**data, **change}).status_code, 400)
        self.assertFalse(self.s.leaderboard())

    def test_repeat_submissions_do_not_hide_peers(self):
        self.send(self.payload())
        other = self.s.register(dict(name="Peer", email="peer@example.org", password=key()))
        with self.s.tx(True) as t:
            for index in range(101):
                t.run("INSERT INTO code_submissions VALUES(?,?,?,?,?,?,?,?)",
                      (key(), other, "howler", SOURCE, 4, 4, 2, int(time.time()) + index + 1))
        with self.assertRaises(PermissionError):
            self.s.code_flags(dict(role="owner",id=self.uid),"howler")
        self.post("/logout")
        flags = self.s.code_flags(self.login("admin"), "howler")
        self.assertTrue(flags)
        self.assertTrue(all(a["uid"] != b["uid"] for a, b, _ in flags))


class ReviewerRegression(unittest.TestCase):
    def test_function_scopes(self):
        result = review("def helper(x): return x\ndef solve(n):\n    x = n\n    return n")
        self.assertIn(["Remove unused variable", 3, "x"], result["issues"])

    def test_captured_variable(self):
        result = review("def solve(n):\n    value = n\n    def inner(): return value\n    return inner()")
        self.assertNotIn("Remove unused variable", [x[0] for x in result["issues"]])

    def test_unsafe_defaults_are_never_called(self):
        source = "def solve(x=1/0):\n    raise SystemExit()"
        self.assertTrue(review(source)["valid"])
        self.assertTrue(code_vectors(source)[0])

    def test_uppercase_parameter(self):
        self.assertIn(["Use snake_case", 1, "NAME"],
                      review("def solve(NAME): return NAME")["issues"])

    def test_console_similarity(self):
        left = code_vectors("def solve():\n    a=input()\n    print(a)")
        right = code_vectors("def solve():\n    word = input() # read\n    print(word)")
        self.assertAlmostEqual(code_similarity(left, right), 1.0)
