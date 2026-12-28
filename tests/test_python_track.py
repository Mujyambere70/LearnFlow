from concurrent.futures import ThreadPoolExecutor
from test_phase1 import PlatformCase
from course_quiz import parse
from db import Invalid, key, Missing
from lms_views import transcript
from python_track import TRACK, LABS, identity


def answers(row):
    fields = {"action": "finish", "answer": row["answer"]}
    for i, item in enumerate(parse(row["quiz"])[1], 1):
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
                final, items = parse(row["quiz"])
                self.assertEqual(final, i == 14)
                self.assertEqual(len(items), 10 if final else 1)
                if not final:
                    self.assertEqual(len(LABS[slug]["tests"]), 4)
                material = self.s.lesson(student, identity(slug))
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
