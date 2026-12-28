from concurrent.futures import ThreadPoolExecutor
from test_phase1 import PlatformCase
from course_quiz import parse
from theory import full_quiz, EXTRA, QUESTIONS, ORIGINAL
from db import Invalid, key, Missing
from lms_views import transcript
from python_track import TRACK, LABS, identity


def answers(row):
    fields = {"action": "finish", "answer": row["answer"]}
    for i, item in enumerate(parse(full_quiz(row))[1], 1):
        fields["choice"+str(i)] = item[1]
    return fields


class PythonTrack(PlatformCase):
    def setUp(self):
        super().setUp()
        with self.s.tx(True) as t:
            t.run("""INSERT INTO users(id,email,name,password,role,active)
                     VALUES(?,'catalog@learnflow.invalid','Catalog','','instructor',0)""", (key(),))

    def test_release_race_and_editorial_changes(self):
        with ThreadPoolExecutor(2) as pool:
            jobs = [pool.submit(self.s.install_python_track) for _ in range(2)]
            self.assertEqual(sorted(job.result() for job in jobs), [False, True])
        with self.s.tx(True) as t:
            t.run("UPDATE courses SET title='Edited' WHERE id=?", (identity("1"),))
        self.assertFalse(self.s.install_python_track())
        self.assertEqual(self.s.detail(identity("1"), None)["c"]["title"], "Edited")
        self.assertEqual(len(self.s.detail(self.cid, None)["lessons"]), 2)

    def test_syllabus_media_contracts_and_assessment_privacy(self):
        self.s.install_python_track()
        student = self.login()
        self.assertEqual(len(LABS), 42)
        for n, rows in TRACK.items():
            path = "/course/" + identity(str(n))
            public = self.c.get(path).text
            self.assertEqual(len(rows), 15)
            self.assertEqual(self.post(path).status_code, 302)
            for i, row in enumerate(rows):
                slug = row["slug"]
                self.assertIn(row["title"], public)
                self.assertNotIn(row["question"], public)
                self.assertEqual(transcript(slug), " ".join(row["narration"]))
                final, items = parse(full_quiz(row))
                self.assertEqual(final, i == 14)
                self.assertEqual(len(items), 10)
                if not final:
                    self.assertEqual(len(LABS[slug]["tests"]), 4)
                material = self.s.lesson(student, identity(slug))
                self.assertEqual(len(material["quiz"]["options"]), 10)
                self.assertNotIn("answer", material["l"])
                self.assertEqual(material["quiz"]["locked"], final)
                self.assertIn(slug + ".mp4", self.c.get("/lesson/" + identity(slug)).text)
        with self.assertRaises(Missing):
            self.s.lesson(student, identity("py1-01"), kind="assessment")

    def test_written_quiz_exam_and_certificate(self):
        self.s.install_python_track()
        user = self.login()
        uid = user["id"]
        cid = identity("1")
        self.post("/course/"+cid)
        final = TRACK[1][-1]
        lid = identity(final["slug"])
        self.assertTrue(self.s.lesson(user, lid, answers(final))["locked"])
        first = TRACK[1][0]
        self.assertTrue(self.s.lesson(user, identity(first["slug"]), answers(first))["practice"])
        for row in TRACK[1][:-1]:
            with self.s.tx(True) as t:
                t.run("INSERT INTO rewards VALUES(?,?,10,0)", (uid, "solve:"+row["slug"]))
                self.s.finish_practice(t, uid, row["lab"])
            data = answers(row)
            lesson = identity(row["slug"])
            if row == first:
                wrong = dict(data, choice1="forged")
                self.assertEqual(self.s.lesson(user, lesson, wrong)["missed"], [1])
                self.assertIn("Try questions", self.post("/lesson/"+lesson, **wrong).text)
                self.assertFalse(self.s.detail(cid, user)["done"])
            self.assertEqual(self.s.lesson(user, lesson, data), cid)
        self.assertFalse(self.s.lesson(user, lid)["quiz"]["locked"])
        data = answers(final)
        self.assertFalse(self.s.lesson(user, lid, dict(data, answer="wrong"))["written"])
        self.assertEqual(self.s.lesson(user, lid, dict(data, choice1="", choice2="", choice3=""))["score"], 7)
        self.assertFalse(self.s.detail(cid, user)["cert"])
        self.assertTrue(self.s.lesson(user, lid, dict(data, choice1="", choice2=""))["missed"])
        choices = parse(final["quiz"])[1]
        self.assertEqual(self.s.lesson(user, lid, dict(data, choice1=choices[0][2], choice2=choices[1][2])), cid)
        self.assertTrue(self.s.detail(cid, user)["cert"])

    def test_invalid_quiz_rejected(self):
        for text in ("!final", "one|two", "question|yes|no|yes", "q||a|b"):
            with self.assertRaises(Invalid):
                parse(text)

    def test_existing_courses_upgrade_once_without_overwriting_staff_edits(self):
        self.s.install_python_track()
        cid = next(iter(ORIGINAL))
        with self.s.tx(True) as t:
            t.run("INSERT INTO courses SELECT ?,owner,title,summary,level,language,tags,state,created FROM courses WHERE id=?", (cid,self.cid))
            mid = key()
            t.run("INSERT INTO modules VALUES(?,?,?,1)", (mid,cid,"First"))
            t.run("INSERT INTO lessons VALUES(?,?,?,?,?,?,?,?,?)", (mid,mid,"Intro",1,"notes","clip:variables","q","a",""))
            from unittest.mock import patch
            import theory
            real = identity
            with patch.object(theory, "identity", side_effect=lambda n: real("retry" if n=="theory-1" else n)):
                t.run("UPDATE files SET content=? WHERE lid=?", ("edited|A|B|C",identity("py1-01")))
                t.run("UPDATE files SET content=? WHERE lid=?", (TRACK[1][1]["quiz"],identity("py1-02")))
                self.assertTrue(theory.upgrade(t))
                self.assertFalse(theory.upgrade(t))
            def read(lid):
                return t.one("SELECT content FROM files WHERE lid=? AND kind='assessment'", (lid,))["content"]
            self.assertEqual(read(identity("py1-01")), "edited|A|B|C")
            self.assertEqual(len(parse(read(identity("py1-02")))[1]),10)
            self.assertEqual(len(parse(read(mid))[1]),10)

    def test_theory_bank(self):
        quizzes = [full_quiz(row) for rows in TRACK.values() for row in rows]
        quizzes += [EXTRA[k]+"\n"+QUESTIONS[k] for k in EXTRA]
        self.assertEqual(len(quizzes),55)
        for text in quizzes:
            _, items = parse(text)
            self.assertEqual(len(items),10)
            self.assertEqual(len({q[0] for q in items}),10)
