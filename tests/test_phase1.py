import os
import unittest
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch
import pyotp
import psycopg
from psycopg.conninfo import make_conninfo, conninfo_to_dict
from PIL import Image
from app import create_app
from db import key, now, Invalid
from store import Store
from demo_data import seed
from similarity import similarity
from i18n import LANGS, CATALOGS

PASSWORD = "Local-testing-29"


class PlatformCase(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        url = tmp.name + "/db.sqlite"
        if os.getenv("TEST_DATABASE_URL"):
            schema = "lf_" + key()
            conn = psycopg.connect(os.environ["TEST_DATABASE_URL"], autocommit=True)
            self.addCleanup(conn.close)
            conn.execute("CREATE SCHEMA " + schema)
            self.addCleanup(conn.execute, "DROP SCHEMA " + schema + " CASCADE")
            url = make_conninfo(
                **{
                    **conninfo_to_dict(os.environ["TEST_DATABASE_URL"]),
                    "options": "-c search_path=" + schema,
                }
            )
        self.app = create_app(dict(DATABASE_URL=url, TESTING=True, SECRET_KEY=key()))
        self.s = self.app.store
        seed(self.s, PASSWORD)
        self.c = self.app.test_client()
        self.cid = next(
            r["id"] for r in self.s.catalog()[0] if r["tags"] == "Programming"
        )
        self.first, self.second = self.s.detail(self.cid, None)["lessons"]
        self.path = "/course/" + self.cid
        self.lesson = "/lesson/" + self.first["id"]

    def post(self, path, **data):
        with self.c.session_transaction() as sess:
            data["csrf"] = sess.setdefault("csrf", key())
        return self.c.post(path, data=data)

    def login(self, role="student"):
        r = self.post("/login", email=role + "@learnflow.demo", password=PASSWORD)
        self.assertEqual(r.status_code, 302)
        with self.c.session_transaction() as sess:
            return self.s.current(sess["sid"])


class PhaseOne(PlatformCase):
    def test_direct_resume_tracks_first_incomplete_lesson(self):
        self.login()
        self.post(self.path)
        self.assertIn('href="' + self.lesson + '"', self.c.get("/").text)
        self.post(self.lesson, answer="75")
        next_path = "/lesson/" + self.second["id"]
        self.assertIn('href="' + next_path + '"', self.c.get("/").text)
        self.post(next_path, answer="100")
        self.assertNotIn("Resume lesson", self.c.get("/").text)

    def test_search_respects_enrollment(self):
        url = "/?q=variables"
        for role in ("visitor", "student"):
            if role == "student":
                self.login()
            html = self.c.get(url).text
            self.assertIn(self.path + "#" + self.first["id"], html)
            self.assertNotIn(self.lesson, html)
            self.assertNotIn(self.first["notes"], html)
        self.post(self.path)
        self.assertIn(self.lesson, self.c.get(url).text)

    def test_search_lab_labels_and_visibility(self):
        for phrase in ("PyJudge", "coding problems", "программирование", "编程"):
            results = self.s.catalog(q=phrase)[1]
            self.assertEqual(
                {r["id"] for r in results}, {self.first["id"], self.second["id"]}
            )
        self.login("instructor")
        self.assertIn(self.lesson, self.c.get("/?q=PyJudge").text)
        with self.s.tx(True) as t:
            t.run("UPDATE courses SET state=? WHERE id=?", ("draft", self.cid))
        self.assertEqual(self.s.catalog(q="PyJudge")[1], [])

    def test_former_instructor_loses_lesson_shortcuts(self):
        owner = self.login("instructor")
        with self.s.tx(True) as t:
            t.run("UPDATE users SET role=? WHERE id=?", ("student", owner["id"]))
        self.assertNotIn(self.lesson, self.c.get("/?q=variables").text)
        self.assertNotIn(self.lesson, self.c.get(self.path).text)
        self.assertEqual(self.c.get(self.lesson).status_code, 403)

    def test_schema_twice(self):
        Store(self.s.url)
        seed(self.s, PASSWORD)
        self.assertEqual(len(self.s.catalog()[0]), 3)
        self.assertTrue(self.c.get("/healthz").json["ok"])

    def test_register_no_escalation(self):
        data = dict(
            email="one@example.com", name="<script>", password=PASSWORD, role="admin"
        )
        self.assertEqual(self.post("/register", **data).status_code, 302)
        self.assertEqual(self.post("/register", **data).status_code, 400)
        self.assertEqual(
            self.post("/register", email="bad", name="x", password="x").status_code, 400
        )
        self.post("/login", **data)
        self.assertEqual(self.c.get("/admin").status_code, 403)
        self.assertIn(b"&lt;script&gt;", self.c.get("/profile").data)

    def test_csrf_csp(self):
        a, b = self.c.get("/"), self.c.get("/")
        self.assertNotEqual(
            a.headers["Content-Security-Policy"], b.headers["Content-Security-Policy"]
        )
        self.assertIn(b"nonce=", a.data)
        self.assertEqual(self.c.post("/login").status_code, 400)
        self.login("admin")
        self.assertEqual(self.c.post("/admin/backup").status_code, 400)
        self.assertEqual(
            self.c.post("/logout", data={"csrf": "wrong"}).status_code, 400
        )

    def test_lockout(self):
        email = "student@learnflow.demo"
        for _ in range(5):
            self.assertIsNone(self.s.authenticate(email, "bad"))
        self.assertIsNone(self.s.authenticate(email, PASSWORD))
        with patch("core_store.now", return_value=now() + 901):
            self.assertTrue(self.s.authenticate(email, PASSWORD))

    def test_rate(self):
        self.assertTrue(self.s.rate("x", 1))
        self.assertFalse(self.s.rate("x", 1))

    def test_timeout_logout(self):
        self.login()
        with self.c.session_transaction() as sess:
            sid = sess["sid"]
        with patch("core_store.now", return_value=now() + 3601):
            self.assertIsNone(self.s.current(sid))
        self.post("/logout")
        self.assertIsNone(self.s.current(sid))

    def test_totp(self):
        self.login()
        self.c.get("/profile")
        with self.c.session_transaction() as sess:
            secret = sess["seed"]
        otp = pyotp.TOTP(secret)
        self.assertEqual(
            self.post("/profile", action="otp", code="bad").status_code, 400
        )
        self.post("/profile", action="otp", code=otp.now())
        email = "student@learnflow.demo"
        self.assertIsNone(self.s.authenticate(email, PASSWORD))
        future = now() + 60
        with patch("core_store.now", return_value=future):
            self.assertTrue(self.s.authenticate(email, PASSWORD, otp.at(future)))
            self.assertIsNone(self.s.authenticate(email, PASSWORD, otp.at(future)))

    def test_no_sso_without_keys(self):
        self.assertEqual(self.post("/auth/unknown").status_code, 404)
        self.assertEqual(
            self.c.post("/auth/Google/callback").status_code,
            404 if "Google" not in self.app.jinja_env.globals["providers"] else 400,
        )
        uid = self.s.identity("Example", "42", "One")
        self.assertEqual(uid, self.s.identity("Example", "42", "Two"))
        self.assertNotEqual(uid, self.s.identity("Other", "42", "One"))

    def test_roles(self):
        for url in ("/admin", "/profile", "/builder", self.lesson):
            self.assertEqual(self.c.get(url).status_code, 302)
        self.login()
        for url in ("/admin", "/builder", self.lesson, self.lesson + "/attachment"):
            self.assertEqual(self.c.get(url).status_code, 403)
        self.assertEqual(self.post("/admin/backup").status_code, 403)
        self.login("instructor")
        self.assertEqual(self.c.get("/admin").status_code, 403)
        self.assertEqual(self.post(self.path).status_code, 403)

    def test_build_approval(self):
        self.login("instructor")
        result = self.post(
            "/builder",
            action="course",
            title="Statistics",
            level="Advanced",
            tags="Math",
            summary="Test",
            language="en",
        )
        page = result.location
        cid = page.split("/")[-1]
        self.assertEqual(self.c.get(page).status_code, 200)
        self.assertEqual(self.post(page, action="submit").status_code, 400)
        self.post(page, action="module", title="Start", pos=2)
        with self.s.tx() as t:
            mid = t.one("SELECT id FROM modules WHERE cid=?", (cid,))["id"]
        for pos in [2, 1]:
            self.post(
                page,
                action="lesson",
                mid=mid,
                title=str(pos),
                notes="<script>alert(1)</script>",
                pos=pos,
            )
        self.assertEqual(self.post(page, action="submit").status_code, 302)
        self.assertEqual(self.app.test_client().get("/course/" + cid).status_code, 403)
        self.login("admin")
        self.assertIn(b"Statistics", self.c.get("/admin").data)
        self.assertEqual(self.post("/admin", current_password=PASSWORD, action="approve", id=cid).status_code, 302)
        self.assertEqual(self.post("/admin", current_password=PASSWORD, action="approve", id=cid).status_code, 400)
        rows = self.s.detail(cid, None)["lessons"]
        self.assertEqual([x["pos"] for x in rows], [1, 2])
        self.assertNotIn(b"<script>alert", self.c.get("/lesson/" + rows[0]["id"]).data)

    def test_wrong_owner_and_url(self):
        uid = self.s.register(
            dict(email="t@one.net", name="Other", password=PASSWORD), "instructor"
        )
        with self.assertRaises(PermissionError):
            self.s.build(
                dict(id=uid, role="instructor"), dict(action="submit"), self.cid
            )
        self.login("instructor")
        r = self.post(
            "/builder/" + self.cid,
            action="lesson",
            mid=self.first["mid"],
            title="Test",
            pos=3,
            notes="note",
            url="https://localhost/a",
        )
        self.assertEqual(r.status_code, 400)

    def test_attachment(self):
        self.login("instructor")
        data = {**self.first, "action": "lesson"}
        self.assertEqual(
            self.post(
                "/builder/" + self.cid, **data, attachment=(BytesIO(b"html"), "a.png")
            ).status_code,
            400,
        )
        stream = BytesIO()
        Image.new("RGB", (16, 16)).save(stream, "PNG")
        stream.seek(0)
        self.assertEqual(
            self.post(
                "/builder/" + self.cid, **data, attachment=(stream, "a.png")
            ).status_code,
            302,
        )
        r = self.c.get(self.lesson + "/attachment")
        self.assertTrue(r.data.startswith(b"\x89PNG"))
        r.close()
        self.assertEqual(self.app.test_client().get(self.path).status_code, 403)

    def test_quiz_progress_and_certificate(self):
        u = self.login()
        for _ in range(2):
            self.assertEqual(self.post(self.path).status_code, 302)
        self.assertIn(b"Resume lesson", self.c.get(self.path).data)
        self.assertEqual(self.post(self.lesson, answer="wrong").status_code, 400)
        self.assertEqual(self.s.detail(self.cid, u)["done"], 0)
        self.post(self.lesson, answer="75")
        details = self.s.detail(self.cid, u)
        self.assertEqual(details["done"], 1)
        self.assertIsNone(details["cert"])
        for _ in range(2):
            self.post("/lesson/" + self.second["id"], answer="100")
        cert = self.s.detail(self.cid, u)["cert"]
        self.assertIn(b"Download certificate", self.c.get(self.path).data)
        path = "/certificate/" + cert["id"] + ".pdf"
        r = self.c.get(path)
        self.assertTrue(r.data.startswith(b"%PDF"))
        r.close()
        self.assertIn(
            b"Alex Kim", self.app.test_client().get("/verify/" + cert["id"]).data
        )
        self.assertEqual(self.c.get("/verify/no").status_code, 404)
        self.login("admin")
        self.assertEqual(self.c.get(path).status_code, 403)

    def test_threads_reviews(self):
        self.login()
        self.assertEqual(self.post(self.path, rating=5, body="Good").status_code, 403)
        self.post(self.path)
        self.post(self.lesson, action="post", body="Question")
        with self.s.tx() as t:
            parent = t.one("SELECT id FROM posts")["id"]
        self.post(self.lesson, action="post", body="<img>", parent=parent)
        self.assertIn(b"&lt;img&gt;", self.c.get(self.lesson).data)
        self.assertEqual(self.post(self.path, rating=6, body="oops").status_code, 400)
        self.post(self.path, rating=5, body="Good")
        self.assertIn(b"Good", self.c.get(self.path).data)

    def test_settings_export(self):
        self.login("admin")
        self.assertEqual(
            self.post(
                "/admin", current_password=PASSWORD, action="settings", accent="bad", brand="Site", languages="ru"
            ).status_code,
            400,
        )
        self.post(
            "/admin",
            current_password=PASSWORD, action="settings",
            accent="#114433",
            brand="Study",
            languages=["en", "fr"],
        )
        self.assertIn(b"Study", self.c.get("/").data)
        self.assertEqual(self.c.get("/admin?table=users").status_code, 200)
        self.assertEqual(self.c.get("/admin?table=users;DROP").status_code, 404)
        data = self.post("/admin/export/users").data
        self.assertIn(b"[private]", data)
        self.assertNotIn(b"scrypt:", data)

    def test_manage_and_revoke(self):
        u = self.login()
        with self.c.session_transaction() as sess:
            sid = sess["sid"]
        self.c = self.app.test_client()
        admin = self.login("admin")
        self.assertEqual(
            self.post(
                "/admin", current_password=PASSWORD, action="user", id=admin["id"], role="student"
            ).status_code,
            400,
        )
        self.post("/admin", current_password=PASSWORD, action="user", id=u["id"], role="instructor", active="on")
        self.assertIsNone(self.s.current(sid))
        self.assertEqual(self.login()["role"], "instructor")

    def test_restore(self):
        admin = self.login("admin")
        blob = self.post("/admin/backup",current_password=PASSWORD).data
        self.assertNotIn(b"Alex Kim", blob)
        with self.assertRaises(Invalid):
            self.s.restore(admin["id"], blob[:-10])
        with self.s.tx(True) as t:
            t.run("UPDATE users SET name='New name' WHERE id=?",(admin["id"],))
        r = self.post(
            "/admin/restore", backup=(BytesIO(blob), "old.json"), current_password=PASSWORD,confirm="RESTORE"
        )
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.login("admin")["name"], admin["name"])

    def test_locales_search(self):
        for lang in LANGS:
            self.assertEqual(set(CATALOGS[lang]), set(CATALOGS["en"]))
            self.post("/language", lang=lang)
            html = self.c.get("/").get_data(as_text=True)
            self.assertIn('lang="' + lang + '"', html)
            self.assertIn('dir="rtl"' if lang == "ar" else 'dir="ltr"', html)
        self.assertIn(b"Variables and values", self.c.get("/?q=variables").data)
        self.assertIn(b"PyJudge", self.c.get("/?q=PyJudge").data)
        self.assertEqual(self.s.catalog(q="' OR 1=1")[0], [])

    def test_similarity(self):
        self.assertEqual(similarity("same words", "Same words"), 1)
        self.assertEqual(similarity("x=2", "y=3", True), 1)
        self.assertEqual(similarity("", ""), 0)

    def test_sso_only_configured_provider_and_state(self):
        with patch.dict(
            os.environ,
            {"GITHUB_CLIENT_ID": "test-client", "GITHUB_CLIENT_SECRET": key()},
            clear=True,
        ):
            app = create_app(
                dict(
                    DATABASE_URL=self.s.url,
                    TESTING=True,
                    SECRET_KEY=self.app.secret_key,
                )
            )
            c = app.test_client()
            html = c.get("/login").data
            self.assertIn(b"/auth/GitHub", html)
            self.assertNotIn(b"/auth/Apple", html)
            with c.session_transaction() as sess:
                csrf = sess["csrf"]
            r = c.post("/auth/GitHub", data={"csrf": csrf})
            self.assertTrue(
                r.location.startswith("https://github.com/login/oauth/authorize?")
            )
            self.assertIn("state=", r.location)
            self.assertEqual(
                c.get("/auth/GitHub/callback?state=wrong&code=test").status_code, 400
            )

    def test_unpublished_lessons_are_private(self):
        self.login("instructor")
        self.assertEqual(
            self.post(
                "/builder/" + self.cid, action="module", title="Extra", pos=3
            ).status_code,
            302,
        )
        guest = self.app.test_client()
        self.assertNotIn(b"Variables and values", guest.get("/?q=variables").data)
        self.login()
        self.assertEqual(self.post(self.path).status_code, 403)
        self.assertEqual(self.c.get(self.lesson).status_code, 403)

    def test_reject_cross_course_edit(self):
        u = self.login("instructor")
        other = next(c for c in self.s.catalog()[0] if c["id"] != self.cid)
        data = {**self.first, "action": "lesson", "title": "Not allowed"}
        self.assertEqual(self.post("/builder/" + other["id"], **data).status_code, 403)
        self.assertEqual(
            self.s.detail(self.cid, u)["lessons"][0]["title"], self.first["title"]
        )

    def test_media_and_markdown(self):
        self.login("instructor")
        lesson = {
            **self.first,
            "action": "lesson",
            "notes": "**bold** <img src=x onerror=alert(1)> [x](javascript:alert(1))",
        }
        lesson.pop("video")
        self.assertEqual(
            self.post(
                "/builder/" + self.cid, **lesson, video=(BytesIO(b"fake"), "video.mp4")
            ).status_code,
            400,
        )
        self.post("/builder/" + self.cid, **lesson)
        body = self.c.get(self.lesson).data
        self.assertIn(b"<strong>bold</strong>", body)
        self.assertNotIn(b"<img src=x", body)
        self.assertNotIn(b'href="javascript:', body)

    def test_concurrent_finish_issues_once(self):
        from concurrent.futures import ThreadPoolExecutor

        user = self.login()
        self.post(self.path)
        self.post(self.lesson, answer="75")
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(
                pool.map(
                    lambda _: self.s.lesson(user, self.second["id"], {"answer": "100"}),
                    range(3),
                )
            )
        with self.s.tx() as t:
            self.assertEqual(len(t.all("SELECT id FROM certificates")), 1)
            self.assertEqual(
                len(t.all("SELECT id FROM audit WHERE event='certificate'")), 1
            )

    def test_backup_cannot_cross_installations(self):
        self.login("admin")
        archive = self.post("/admin/backup",current_password=PASSWORD).data
        self.s.protect(key())
        result = self.post(
            "/admin/restore",
            current_password=PASSWORD,confirm="RESTORE",
            backup=(BytesIO(archive), "backup.json"),
        )
        self.assertEqual(result.status_code, 400)
        self.assertEqual(len(self.s.catalog()[0]), 3)

    def test_certificate_multilingual(self):
        from certificates import pdf

        for learner in ("李华", "علي", "Алексей"):
            record = dict(learner=learner, id=key(), title="Statistics", issued=now())
            url = "https://michel-learnflow.fly.dev/verify/" + record["id"]
            content = pdf(record, url, "LearnFlow")
            self.assertTrue(content.startswith(b"%PDF"))
            self.assertIn(url.encode(), content)

    def test_strict_rate_limit(self):
        self.app.config["TEST_LIMITS"] = True
        for _ in range(25):
            self.assertEqual(
                self.post("/login", email="nobody@invalid.example").status_code, 401
            )
        self.assertEqual(
            self.post("/login", email="nobody@invalid.example").status_code, 429
        )
