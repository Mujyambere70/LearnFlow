"""StudyMate calculations, cross-user access and complete form flows."""

from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from werkzeug.datastructures import MultiDict

from db import Invalid, now
from i18n import LANGS, CATALOGS
from similarity import compare
from study_store import grade_plan, schedule, summarize, typing_score, PASSAGES
from study_views import TABS
from test_phase1 import PlatformCase
import unittest

TEXT = "Data helps us decide. Experiments need evidence. Results need review. A graph makes trends clear. The sample size matters."


class Algorithms(unittest.TestCase):
    def test_study_translations(self):
        from pathlib import Path
        import re
        from study_store import BUILTIN, SCALES, TRIVIA

        labels = (
            set(TABS.values())
            | set(BUILTIN.values())
            | set(SCALES.values())
            | {"Draft", "Reference"}
        )
        labels.update(
            question for questions in TRIVIA.values() for question, _ in questions
        )
        for template in (Path(__file__).resolve().parents[1] / "templates/study").glob(
            "*.html"
        ):
            labels.update(re.findall(r"'([A-Z][^'\n]{0,140})'", template.read_text()))
        for lang in LANGS:
            self.assertFalse(
                [key for key in labels if not CATALOGS[lang].get(key)], lang
            )

    def test_generated_prompt_hides_keyword(self):
        prompt, answer = summarize("Evidence supports a claim.")[0]
        self.assertIn("____", prompt)
        self.assertEqual(answer, "Evidence supports a claim.")

    def test_generated_prompt_only_blanks_whole_words(self):
        front, _ = summarize("Art and artificial light.")[0]
        self.assertEqual(front, "____ and artificial light.")

    def test_error_map_keeps_russian_context(self):
        r = typing_score("мир и труд", "мир й труд", 10)
        self.assertEqual(r["spans"], [("мир ", False), ("и", True), (" труд", False)])

    def test_summary_is_stable(self):
        self.assertEqual(summarize(TEXT), summarize(TEXT))
        self.assertEqual(len(summarize(TEXT)), 3)
        self.assertEqual(
            len(summarize(" ".join(f"Fact number {i}." for i in range(25)))), 5
        )
        self.assertEqual(len(summarize("Single fact.")), 1)
        self.assertIn("данные", summarize("Данные важны.")[0][1].casefold())

    def test_overlap_counted_once(self):
        words = "one two three four five"
        scores, parts, original = compare(
            words, [("a", "one two three"), ("b", "two three four")]
        )
        self.assertEqual(original, 20)
        self.assertEqual("".join(text for text, _ in parts), words)
        self.assertEqual([text for text, hit in parts if hit], ["one two three four"])
        self.assertEqual(compare(words, [("c", words)])[0], [("c", 100)])
        self.assertEqual(compare(words, [("c", "no match here")])[2], 100)

    def test_sm2(self):
        self.assertEqual(schedule(None, "4")[1:], (1, 1, 250))
        row = {"days": 6, "ease": 250, "repetitions": 2}
        self.assertEqual(schedule(row, "4")[2], 15)
        self.assertEqual(schedule(row, "1")[1:3], (0, 1))
        with self.assertRaises(Invalid):
            schedule(row, "9")

    def test_typing_unicode_and_insertions(self):
        self.assertEqual(typing_score("привет", "привет", 12)["wpm"], 6)
        self.assertEqual(typing_score("ab", "ax", 2)["accuracy"], 50)
        self.assertEqual(typing_score("ab", "axb", 2)["errors"], [("x", 1)])
        self.assertEqual(typing_score("ab", "a", 2)["errors"], [("b", 1)])

    def test_grade_scales(self):
        for scale, value, avg in [
            ("us", "3,25", "3.25"),
            ("ru", "5", "5.00"),
            ("percent", "72", "72.00"),
            ("ects", "A", "95.00"),
        ]:
            self.assertEqual(
                grade_plan(scale, [("Course", value, "1")])["average"], avg
            )
        self.assertEqual(
            grade_plan("ects", [("a", "B", 3), ("b", "C", 1)])["letter"], "B"
        )
        self.assertEqual(
            grade_plan("ru", [("a", 5, 1), ("b", 4, 3)])["average"], "4.25"
        )

    def test_target(self):
        plan = grade_plan("us", [("A", 3, 3)], "3.5", "3")
        self.assertEqual(plan["required"], "4.00")
        self.assertTrue(plan["possible"])
        self.assertFalse(grade_plan("us", [("A", 1, 3)], "4", "3")["possible"])

    def test_reject_bad_grades(self):
        for scale, value, weight in [
            ("ru", "4.5", "1"),
            ("ru", "1", "1"),
            ("us", "4.1", "2"),
            ("percent", "NaN", 1),
            ("us", 3, 0),
            ("ects", "Z", 2),
            ("us", "3", "-1"),
        ]:
            with self.assertRaises(Invalid):
                grade_plan(scale, [("A", value, weight)])
        with self.assertRaises(Invalid):
            grade_plan("us", [("A", 4, 1)], "3", "0")


class PhaseTwo(PlatformCase):
    def setUp(self):
        super().setUp()
        self.user = self.login()
        self.uid = self.user["id"]

    def test_routes_and_protection(self):
        self.assertTrue(self.c.get("/study").location.endswith("/study/cards"))
        guest = self.app.test_client()
        for tab in TABS:
            path = "/study/" + tab
            self.assertEqual(guest.get(path).status_code, 302)
            self.assertEqual(self.c.post(path).status_code, 400)
            self.assertEqual(self.c.get(path).status_code, 200)
        self.assertEqual(self.c.get("/study/other").status_code, 404)
        self.assertIn(b"/study/gpa", self.c.get("/?q=gpa").data)
        self.assertIn(b"/study/notes", self.c.get("/?q=ocr").data)

    def test_locale_and_csp(self):
        for lang in LANGS:
            self.post("/language", lang=lang)
            r = self.c.get("/study/notes")
            self.assertIn(CATALOGS[lang]["Notebook"], r.get_data(as_text=True))
            self.assertIn("microphone=(self)", r.headers["Permissions-Policy"])
            self.assertNotIn("'unsafe-eval'", r.headers["Content-Security-Policy"])
            self.assertNotIn("unsafe-inline", r.headers["Content-Security-Policy"])
            if lang == "ar":
                self.assertIn(b'dir="rtl"', r.data)
        self.assertIn(
            "microphone=()", self.c.get("/study/cards").headers["Permissions-Policy"]
        )

    def test_dictionary_to_personal_deck(self):
        deck = self.s.new_deck(self.uid, dict(title="University"))
        data = dict(action="dictionary", deck=deck, word="исследование")
        page = self.c.get("/study/cards", query_string=dict(deck=deck, word="research"))
        self.assertIn("word-save", page.text)
        self.assertEqual(self.post("/study/cards", **data).status_code, 303)
        card = self.s.deck_cards(self.uid, deck)["due"][0]
        self.assertEqual((card["front"], card["back"]), ("исследование", "research"))
        self.assertEqual(self.post("/study/cards", **data).status_code, 400)

    def test_dictionary_rejects_foreign_deck_and_unknown_word(self):
        deck = self.s.new_deck(self.uid, dict(title="Private"))
        data = dict(action="dictionary", deck=deck, word="unknown")
        self.assertEqual(self.post("/study/cards", **data).status_code, 400)
        self.post("/logout")
        self.login("admin")
        data["word"] = "исследование"
        self.assertEqual(self.post("/study/cards", **data).status_code, 403)
        self.assertFalse(self.s.deck_cards(self.uid, deck)["cards"])

    def test_vocabulary_keys_and_synonyms(self):
        from study_store import WORDS

        self.assertEqual(len({row[1] for row in WORDS}), len(WORDS))
        for category in ("academic", "everyday"):
            self.assertGreaterEqual(sum(row[0] == category for row in WORDS), 24)
        words = self.s.deck_cards(self.uid, "academic", "likelihood")["words"]
        self.assertEqual(words[0][1], "вероятность")

    def test_dictionary_search_without_diaeresis(self):
        result = self.s.deck_cards(self.uid, "everyday", "ЖИЛЬЕ")
        self.assertEqual(result["words"][0][1], "жильё")

    def test_save_note_before_writing(self):
        data = dict(title="Lecture", body="First version", action="write")
        r = self.post("/study/notes", **data)
        self.assertIn("/study/writing?note=", r.location)
        n = self.s.notebook(self.uid)["notes"][0]
        note = self.s.notebook(self.uid, n["id"])["note"]
        data.update(
            id=n["id"], revision=str(note["revision"]), body="Corrected <notes>"
        )
        r = self.post("/study/notes", **data)
        self.assertIn("Corrected &lt;notes&gt;", self.c.get(r.location).text)
        self.assertEqual(self.post("/study/notes", **data).status_code, 400)

    def test_typing_preserves_added_spaces(self):
        aid = self.s.start_attempt(self.uid, dict(mode="en"))
        self.s.attempt(self.uid, aid, dict(typed=" " + PASSAGES["en"]))
        result = self.s.attempt(self.uid, aid)["result"]
        self.assertLess(result["accuracy"], 100)
        self.assertIn(
            "<mark>␣</mark>", self.c.get("/study/practice?attempt=" + aid).text
        )

    def test_cumulative_averages_use_credits_and_keep_scales_separate(self):
        for title, scale, grade, weight in [
            ("A", "us", "4", "1"),
            ("B", "us", "3", "3"),
            ("C", "ru", "5", "5"),
            ("D", "ects", "B", "1"),
        ]:
            self.s.grades(
                self.uid,
                MultiDict(
                    dict(
                        title=title,
                        subject="Math",
                        action="save",
                        scale=scale,
                        grade=grade,
                        credits=weight,
                    )
                ),
            )
        totals = self.s.grade_overview(self.uid)["totals"]
        self.assertEqual(
            {k: v["average"] for k, v in totals.items()},
            {"us": "3.25", "ru": "5.00", "ects": "85.00"},
        )
        self.assertIn("3.25", self.c.get("/study/gpa").text)
        self.post("/logout")
        self.login("instructor")
        self.assertNotIn("3.25", self.c.get("/study/gpa").text)

    def test_dictionary_review_and_replay(self):
        ctx = self.s.deck_cards(self.uid, "academic", "исследование")
        self.assertEqual(ctx["words"][0][2], "research")
        card = ctx["due"][0]["id"]
        data = dict(action="rate", deck="academic", card=card, grade="4")
        self.assertEqual(self.post("/study/cards", **data).status_code, 303)
        self.assertEqual(self.post("/study/cards", **data).status_code, 400)
        with patch("study_store.now", return_value=now() + 86500):
            self.assertEqual(self.post("/study/cards", **data).status_code, 303)
        with self.s.tx() as t:
            self.assertEqual(t.one("SELECT days FROM study_reviews")["days"], 6)

    def test_review_race(self):
        card = self.s.deck_cards(self.uid, "everyday")["due"][0]["id"]

        def submit(_):
            try:
                self.s.rate_card(self.uid, dict(deck="everyday", card=card, grade="4"))
            except Invalid:
                return False
            return True

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(submit, range(2))), 1)

    def test_linked_deck_and_ownership(self):
        data = dict(action="new", cid=self.cid, title="Week 3")
        self.assertEqual(self.post("/study/cards", **data).status_code, 403)
        self.post(self.path)
        r = self.post("/study/cards", **data)
        self.assertEqual(r.status_code, 303)
        deck = self.s.decks(self.uid)[-1]["id"]
        card = dict(action="card", deck=deck, front="семестр", back="semester")
        self.assertEqual(self.post("/study/cards", **card).status_code, 303)
        self.assertIn(b"semester", self.c.get(r.location).data)
        self.login("instructor")
        self.assertEqual(self.c.get(r.location).status_code, 404)
        self.assertEqual(self.post("/study/cards", **card).status_code, 403)

    def test_notebook_revision_and_access(self):
        r = self.post("/study/notes", title="Lecture", body="<script>alert(9)</script>")
        self.assertIn(b"&lt;script&gt;", self.c.get(r.location).data)
        nid = self.s.notebook(self.uid)["notes"][0]["id"]
        data = dict(id=nid, title="Edit", body=TEXT, revision="1")
        self.assertEqual(self.post("/study/notes", **data).status_code, 303)
        self.assertEqual(self.post("/study/notes", **data).status_code, 400)
        self.assertIn(
            TEXT, self.c.get("/study/writing?note=" + nid).get_data(as_text=True)
        )
        self.login("instructor")
        self.assertEqual(self.c.get(r.location).status_code, 404)
        self.assertEqual(self.c.get("/study/writing?note=" + nid).status_code, 404)
        self.assertEqual(self.post("/study/notes", **data).status_code, 400)

    def test_keep_stale_edit_as_a_separate_note(self):
        nid = self.s.save_note(self.uid, dict(title="One", body="Original"))
        with self.s.tx(True) as t:
            t.run("UPDATE notes SET revision=10000 WHERE id=?", (nid,))
        other = dict(id=nid, revision="10000", title="One", body="Other tab")
        self.assertEqual(self.post("/study/notes", **other).status_code, 303)
        unsaved = dict(title="Two", body="My <edit>")
        response = self.post("/study/notes", **dict(other, **unsaved), action="quick")
        self.assertEqual(response.status_code, 400)
        self.assertIn("Other tab", response.text)
        self.assertIn("My &lt;edit&gt;", response.text)
        self.assertIn('name="id" value=""', response.text)
        self.assertIn("Save a separate copy", response.text)
        self.assertEqual(len(self.s.notebook(self.uid)["notes"]), 1)
        self.assertEqual(self.post("/study/notes", id="", **unsaved).status_code, 303)
        self.assertEqual({r["body"] for r in self.s.offline_data(self.uid)["notes"]},
                         {"Other tab", "My <edit>"})
        self.login("instructor")
        self.assertNotIn("Other tab", self.post("/study/notes", **other).text)

    def test_summary_to_deck(self):
        r = self.post("/study/writing", action="summary", body=TEXT)
        self.assertIn(b"Generated cards", r.data)
        r = self.post(
            "/study/writing", action="generate", body=TEXT, title="Lecture deck"
        )
        self.assertEqual(r.status_code, 303)
        self.assertIn(b"Lecture deck", self.c.get(r.location).data)
        self.assertEqual(
            len(self.s.deck_cards(self.uid, self.s.decks(self.uid)[-1]["id"])["cards"]),
            3,
        )

    def test_private_essay_sources(self):
        data = dict(action="compare", body=TEXT, archive="on")
        self.assertIn(b"No sources", self.post("/study/writing", **data).data)
        self.assertIn(b"<mark>", self.post("/study/writing", **data).data)
        self.login("instructor")
        self.assertIn(b"No sources", self.post("/study/writing", **data).data)

    def test_course_sources(self):
        data = dict(action="compare", body=self.first["notes"], cid=self.cid)
        self.assertEqual(self.post("/study/writing", **data).status_code, 403)
        self.post(self.path)
        self.assertIn(b"<mark>", self.post("/study/writing", **data).data)
        self.assertEqual(self.s.writing(self.uid, data)["original"], 0)

    def test_trivia_timeout(self):
        aid = self.s.start_attempt(self.uid, dict(mode="general"))
        with patch("study_store.now", return_value=now() + 65):
            self.s.attempt(self.uid, aid, dict(answer0="366"))
        result = self.s.attempt(self.uid, aid)["result"]
        self.assertTrue(result["expired"])
        self.assertEqual(result["score"], 0)
        with self.assertRaises(Invalid):
            self.s.attempt(self.uid, aid, {})

    def test_questions_and_practice(self):
        path = "/study/practice"
        self.assertEqual(
            self.post(path, action="start", mode="course", cid=self.cid).status_code,
            403,
        )
        self.post(self.path)
        r = self.post(path, action="start", mode="course", cid=self.cid)
        self.assertIn(b"What number", self.c.get(r.location).data)
        self.post(
            path,
            action="question",
            topic="Stars",
            question="Nearest star?",
            answer="Sun",
        )
        r = self.post(path, action="start", mode="topic", topic="Stars")
        self.assertNotIn(b"Sun", self.c.get(r.location).data)
        aid = r.location.split("=")[-1]
        self.post(path, action="finish", id=aid, answer0="sun")
        self.assertIn(b"1 / 1", self.c.get(r.location).data)
        self.login("admin")
        self.assertEqual(self.c.get(r.location).status_code, 404)
        self.assertNotIn(b"Stars", self.c.get(path).data)

    def test_typing_practice(self):
        for lang in ("ru", "en"):
            aid = self.s.start_attempt(self.uid, dict(mode=lang))
            self.s.attempt(self.uid, aid, dict(typed=PASSAGES[lang]))
            self.assertEqual(self.s.attempt(self.uid, aid)["result"]["accuracy"], 100)

    def test_grade_history(self):
        data = MultiDict(
            [
                ("subject", "A"),
                ("subject", "B"),
                ("grade", "4"),
                ("grade", "3"),
                ("credits", "2"),
                ("credits", "2"),
                ("title", "Fall"),
                ("scale", "us"),
                ("action", "save"),
            ]
        )
        self.s.grades(self.uid, data)
        self.assertEqual(self.s.history(self.uid)[0]["average"], "3.50")
        with self.assertRaises(Invalid):
            self.s.grades(self.uid, data)
        self.assertIn(b"Fall", self.c.get("/study/gpa").data)
        self.login("admin")
        self.assertNotIn(b"Fall", self.c.get("/study/gpa").data)

    def test_backup_and_redacted_export(self):
        nid = self.s.save_note(self.uid, dict(title="Private", body=TEXT))
        admin = self.login("admin")
        self.assertNotIn(TEXT.encode(), self.post("/admin/export/notes").data)
        saved = self.s.backup(admin["id"])
        self.s.save_note(self.uid, dict(title="Modified", body="New"))
        self.s.restore(admin["id"], saved)
        self.assertEqual(self.s.notebook(self.uid, nid)["note"]["body"], TEXT)
        self.assertEqual(len(self.s.notebook(self.uid)["notes"]), 1)
