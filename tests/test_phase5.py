from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
import json
import re
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch

from PIL import Image, PngImagePlugin
from werkzeug.datastructures import MultiDict
from db import Invalid, Missing, now, SCHEMA
from test_phase1 import PlatformCase, PASSWORD
from store import Store
from roles import ABILITIES
from cms_store import image_data


class Migration(unittest.TestCase):
    def test_explicit_designation_and_preservation(self):
        with tempfile.TemporaryDirectory() as d:
            url = str(Path(d) / "old.db")
            conn = sqlite3.connect(url)
            conn.executescript(SCHEMA.replace("'manager','owner'", "'admin'"))
            for k in ("a", "b"):
                conn.execute(
                    "INSERT INTO users(id,name,email,password,role) VALUES(?,?,?,'hash','admin')",
                    (k, k, k + "@example.org"),
                )
            conn.execute("INSERT INTO sessions VALUES('old','a',?)", (now() + 60,))
            conn.execute(
                "INSERT INTO notes(id,uid,title,body,updated) VALUES('n','a','Lab','keep',0)"
            )
            conn.commit()
            conn.close()
            store = Store(url)
            self.assertIsNone(store.current("old"))
            with store.tx() as t:
                self.assertEqual(
                    [u["role"] for u in t.all("SELECT role FROM users")],
                    ["manager", "manager"],
                )
                self.assertEqual(t.one("SELECT body FROM notes")["body"], "keep")
            store.designate("a@example.org")
            with self.assertRaises(Invalid):
                store.designate("b@example.org")
            with Store(url).tx() as t:
                self.assertEqual(t.one("SELECT n FROM owner_guard")["n"], 1)
                self.assertFalse(t.all("PRAGMA foreign_key_check"))


class PhaseFive(PlatformCase):
    def setUp(self):
        super().setUp()
        self.owner = self.login("admin")["id"]

    def manager(self, abilities=()):
        uid = self.s.register(
            dict(name="Manager", email="manager@learnflow.demo", password=PASSWORD),
            "manager",
        )
        if abilities:
            self.s.team(
                self.owner,
                MultiDict(
                    dict(
                        id=uid,
                        action="matrix",
                        ability=list(abilities),
                        current_password=PASSWORD,
                    )
                ),
            )
        self.post("/logout")
        self.login("manager")
        return uid

    def draft(self, **changes):
        args = dict(
            kind="hero", title="First", body="Welcome", lang="en", action="draft"
        )
        args.update(changes)
        self.s.cms(self.owner, args)
        return next(
            v["id"]
            for v in self.s.cms(self.owner)["versions"]
            if v["draft"] == v["id"] and v["data"]["title"] == args["title"]
        )

    def publish(self, **changes):
        vid = self.draft(**changes)
        self.s.cms(self.owner, dict(action="publish", id=vid))
        return vid

    def test_pages(self):
        for path in (
            "",
            "/team",
            "/abilities",
            "/my-profile",
            "/data",
            "/audit",
            "/cms",
            "/catalog",
            "/problems",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.c.get("/admin" + path).status_code, 200)

    def test_profile_and_stale_sessions(self):
        sid = self.s.authenticate("admin@learnflow.demo", PASSWORD)
        data = dict(
            full_name="New Owner",
            email="updated@example.org",
            phone="+7000",
            bio="About me",
            preference="security",
            password="Strong-local-test-24",
        )
        self.assertEqual(self.post("/admin/my-profile", **data).status_code, 403)
        self.assertEqual(
            self.post(
                "/admin/my-profile", current_password=PASSWORD, **data
            ).status_code,
            302,
        )
        self.assertIsNone(self.s.current(sid))
        profile = self.s.staff_profile(self.owner)["profile"]
        self.assertEqual(
            (profile["phone"], profile["preference"]), ("+7000", "security")
        )
        self.assertTrue(self.s.authenticate(data["email"], data["password"]))
        with self.s.tx() as t:
            for row in t.all("SELECT * FROM audit"):
                self.assertNotIn(data["password"], str(row))

    def test_protected_legacy_routes(self):
        self.assertEqual(
            self.post("/profile", action="otp", code="111111").status_code, 403
        )
        self.assertEqual(self.post("/admin/backup").status_code, 403)
        self.assertEqual(
            self.post(
                "/admin", action="user", id=self.owner, role="manager"
            ).status_code,
            403,
        )

    def test_last_owner_all_mutations(self):
        for sql in (
            "UPDATE users SET active=0",
            "UPDATE users SET role='manager'",
            "DELETE FROM users",
        ):
            with self.assertRaises(Invalid), self.s.tx(True) as t:
                t.run("DELETE FROM sessions")
                t.run(sql + " WHERE id=?", (self.owner,))
        for params in [
            dict(action="user", role="owner"),
            dict(action="user", role="student", active="on"),
            dict(action="delete"),
        ]:
            self.assertEqual(
                self.post(
                    "/admin/team", id=self.owner, current_password=PASSWORD, **params
                ).status_code,
                400,
            )

    def test_simultaneous_owner_removal(self):
        uid = self.s.register(
            dict(name="Second", email="second@example.org", password=PASSWORD)
        )
        self.s.team(
            self.owner,
            dict(
                id=uid,
                role="owner",
                action="user",
                active="on",
                current_password=PASSWORD,
            ),
        )
        barrier = threading.Barrier(2)

        def disable(target):
            barrier.wait(timeout=10)
            try:
                with self.s.tx(True) as t:
                    t.run("UPDATE users SET active=0 WHERE id=?", (target,))
                return True
            except Invalid:
                return False

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(disable, [uid, self.owner])), 1)
        with self.s.tx() as t:
            self.assertEqual(
                t.one("SELECT count(*) n FROM users WHERE role='owner' AND active=1")[
                    "n"
                ],
                1,
            )

    def test_release_links_are_owner_only(self):
        with patch.dict("os.environ", LEARNFLOW_DEPLOY_SHA="a"*40):
            page = self.c.get("/admin").text
            self.assertIn('id="release"', page)
            self.assertIn("LearnFlow/commit/"+"a"*40, page)
            self.assertIn("actions/workflows/deploy.yml", page)
            self.manager()
            self.assertNotIn("actions/workflows/deploy.yml", self.c.get("/admin").text)
        self.login("admin")
        with patch.dict("os.environ", LEARNFLOW_DEPLOY_SHA="x"*40):
            self.assertIn("Revision unavailable", self.c.get("/admin").text)
            self.assertNotIn("X-LearnFlow-Revision", self.c.get("/healthz").headers)

    def test_manager_cannot_escalate(self):
        uid = self.manager(ABILITIES)
        for url in (
            "/admin/team",
            "/admin/abilities",
            "/admin/data?table=users",
            "/admin?table=users",
            "/code/review/howler",
        ):
            self.assertEqual(self.c.get(url).status_code, 403, url)
        for target in (uid, self.owner):
            self.assertEqual(
                self.post(
                    "/admin/team",
                    action="user",
                    id=target,
                    role="owner",
                    current_password=PASSWORD,
                ).status_code,
                403,
            )
        self.assertEqual(
            self.post("/admin/restore", confirm="RESTORE").status_code, 403
        )
        with self.assertRaises(PermissionError):
            self.s.backup(uid)
        self.assertEqual(self.c.get("/admin/cms").status_code, 200)

    def test_grant_expiry_and_rule(self):
        uid = self.manager()
        self.assertEqual(self.c.get("/admin/cms").status_code, 403)
        data = dict(
            current_password=PASSWORD,
            id=uid,
            ability="cms.manage",
            action="temporary",
            expires="2099-01-01T00:00",
        )
        with self.assertRaises(Invalid):
            self.s.team(self.owner, data)
        self.s.team(self.owner, dict(data, reason="Translation"))
        self.login("manager")
        self.assertEqual(self.c.get("/admin/cms").status_code, 200)
        with patch("roles.now", return_value=5000000000):
            self.assertEqual(self.c.get("/admin/cms").status_code, 403)
        self.s.team(
            self.owner,
            dict(
                action="rule",
                current_password=PASSWORD,
                path="/admin/cms",
                ability="audit.read",
            ),
        )
        self.assertEqual(self.c.get("/admin/cms").status_code, 403)
        with self.assertRaises(Invalid):
            self.s.team(
                self.owner,
                dict(
                    action="rule",
                    current_password=PASSWORD,
                    path="/admin/team",
                    ability="cms.manage",
                ),
            )

    def test_audit_survives_restore(self):
        saved = self.s.backup(self.owner)
        with self.s.tx(True) as t:
            t.log(self.owner, "survives")
        for sql in ("DELETE FROM audit", "UPDATE audit SET target='edited'"):
            with self.assertRaises(Invalid), self.s.tx(True) as t:
                t.run(sql)
        self.s.restore(self.owner, saved)
        with self.s.tx() as t:
            self.assertTrue(t.one("SELECT 1 FROM audit WHERE event='survives'"))

    def test_ownerless_restore(self):
        saved = json.loads(self.s.backup(self.owner))
        data = json.loads(self.s.fernet.decrypt(saved["encrypted"]))
        for u in data["users"]:
            u["role"] = "student"
        saved["encrypted"] = self.s.fernet.encrypt(json.dumps(data).encode()).decode()
        with self.assertRaises(Invalid):
            self.s.restore(self.owner, json.dumps(saved))

    def test_versions_and_markup(self):
        first = self.publish()
        second = self.draft(title="Second")
        self.assertIn("First", self.c.get("/").text)
        self.s.cms(self.owner, dict(id=second, action="publish"))
        self.assertIn("Second", self.c.get("/").text)
        self.s.cms(self.owner, dict(id=first, action="rollback"))
        self.assertIn("First", self.c.get("/").text)
        self.publish(
            kind="faq", title="Safety", body="<script>alert(7)</script> {{7*8}}"
        )
        page = self.c.get("/").text
        self.assertNotIn("<script>alert(7)", page)
        self.assertIn("{{7*8}}", page)
        with self.assertRaises(Invalid):
            self.draft(url="javascript:alert(1)")

    def test_translation_schedule_and_graph(self):
        self.publish(kind="ui_overrides", title="Catalog", body="Directory")
        self.publish(kind="banner", title="Future", start="2099-01-01T12:00")
        self.publish(kind="growth", title="Enrollment", body="<script>,42")
        page = self.c.get("/").text
        self.assertIn("Directory", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("Manually entered", page)
        self.assertNotIn("Future", page)
        self.assertFalse(self.s.website("fr", False)["overrides"])

    def test_media_reencode_and_replace(self):
        metadata = PngImagePlugin.PngInfo()
        metadata.add_text("secret", "drop-me")
        f = BytesIO()
        Image.new("RGB", (80, 60)).save(f, "PNG", pnginfo=metadata)
        old = ""
        for n in range(2):
            self.s.cms(
                self.owner,
                dict(
                    action="media",
                    slot="hero",
                    crop="0,0,40,40",
                    size="20",
                    tags="campus",
                ),
                dict(image=BytesIO(f.getvalue())),
            )
            url = self.s.website("en", False)["media"]["hero"]
            if n:
                self.assertEqual(self.c.get(old).status_code, 404)
            old = url
            r = self.c.get(url)
            self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
            self.assertNotIn(b"drop-me", r.data)
            self.assertEqual(Image.open(BytesIO(r.data)).size, (20, 20))

    def test_reject_invalid_images(self):
        large = BytesIO()
        Image.new("RGB", (4097, 1)).save(large, "PNG")
        for raw in (
            b"<svg/>",
            b"\xff\xd8\xffnotjpeg",
            large.getvalue(),
            b"x" * 2097153,
        ):
            with self.assertRaises(Invalid):
                image_data(BytesIO(raw), {})

    def test_course_state_and_problem_catalog(self):
        with self.assertRaises(Invalid):
            self.s.catalog_admin(
                self.owner, dict(kind="course", id=self.cid, action="delete")
            )
        self.s.catalog_admin(
            self.owner, dict(kind="lesson", id=self.first["id"], action="unpublish")
        )
        with self.assertRaises(Invalid):
            self.s.catalog_admin(
                self.owner, dict(kind="course", id=self.cid, action="approve")
            )
        d = dict(
            slug="square-five",
            title="Square",
            mode="function",
            level="Beginner",
            tests="[[[2],4],[[3],9]]",
            hint1="Multiply",
            hint2="Use x twice",
            starter="def solve(x):\n    pass",
            task="Square x",
            action="save",
        )
        self.s.edit_problem(self.owner, d)
        self.assertEqual(self.c.get("/code/square-five").status_code, 404)
        self.s.edit_problem(self.owner, dict(d, action="approve"))
        self.assertIn("Square x", self.c.get("/code/square-five").text)
        self.s.edit_problem(self.owner, dict(d, action="delete"))
        with self.assertRaises(Missing):
            self.s.problem_for("square-five")

    def test_csv_confirm_and_export(self):
        self.s.catalog_admin(
            self.owner, dict(kind="course", id=self.cid, action="unpublish")
        )
        url = "/admin/data?table=courses"
        raw = ("id,title\n" + self.cid + ",=FORMULA\n").encode()
        response = self.post(url, action="import", csv=(BytesIO(raw), "update.csv"))
        token = re.search('name="preview" value="([^"]+)"', response.text)[1]
        self.assertNotIn("=FORMULA", self.s.records(self.owner, "courses", {}, True))
        self.assertEqual(
            self.post(
                url, action="confirm", preview=token, current_password=PASSWORD
            ).status_code,
            302,
        )
        self.assertIn("'=FORMULA", self.s.records(self.owner, "courses", {}, True))
        self.assertEqual(
            self.post(
                url, action="confirm", preview=token, current_password=PASSWORD
            ).status_code,
            400,
        )
        with self.s.tx() as t:
            entry = t.one("SELECT target FROM audit WHERE event='edit courses'")[
                "target"
            ]
            self.assertNotIn("FORMULA", entry)
            self.assertIn("old", json.loads(entry))

    def test_forbidden_imports_and_sort(self):
        for table in (
            "users",
            "manager_grants",
            "audit",
            "sessions",
            "profiles",
            "page_rules",
        ):
            with self.assertRaises((Invalid, Missing)):
                self.s.batch(self.owner, table, b"id,role\nx,owner")
        with self.assertRaises(Invalid):
            self.s.records(self.owner, "courses", dict(sort="title;DELETE"))
        data = self.s.records(self.owner, "users", {}, True)
        for field in ("password", "otp", "last_step", "scrypt:"):
            self.assertNotIn(field, data)

    def test_staff_two_factor_enrollment(self):
        import pyotp

        self.c.get("/admin/my-profile")
        with self.c.session_transaction() as session:
            seed = session["seed"]
        self.assertEqual(
            self.post(
                "/admin/my-profile",
                action="otp",
                code=pyotp.TOTP(seed).now(),
                current_password=PASSWORD,
            ).status_code,
            302,
        )
        self.assertIsNone(self.s.authenticate("admin@learnflow.demo", PASSWORD))
        with self.s.tx() as t:
            self.assertNotIn(seed, str(t.all("SELECT * FROM audit")))

    def test_manager_cannot_edit_other_profiles(self):
        uid = self.manager(["data.view", "data.edit"])
        self.assertEqual(
            self.post(
                "/admin/my-profile",
                id=self.owner,
                email="new@example.org",
                full_name="Me",
                current_password=PASSWORD,
            ).status_code,
            302,
        )
        with self.s.tx() as t:
            self.assertEqual(
                t.one("SELECT name FROM users WHERE id=?", (uid,))["name"], "Me"
            )
            self.assertNotEqual(
                t.one("SELECT name FROM users WHERE id=?", (self.owner,))["name"], "Me"
            )

    def test_feature_reorders_resume(self):
        self.s.catalog_admin(
            self.owner,
            dict(
                kind="lesson",
                id=self.second["id"],
                action="order",
                pos="2",
                featured="yes",
            ),
        )
        self.post("/logout")
        self.login()
        self.post(self.path)
        self.assertIn('href="/lesson/' + self.second["id"] + '"', self.c.get("/").text)

    def test_transactional_invalid_batch(self):
        self.s.catalog_admin(
            self.owner, dict(kind="course", id=self.cid, action="unpublish")
        )
        raw = f"id,title\n{self.cid},Change\nzzzz,Missing\n".encode()
        with self.assertRaises(Missing):
            self.s.batch(self.owner, "courses", raw, "bad")
        with self.s.tx() as t:
            self.assertNotEqual(
                t.one("SELECT title FROM courses WHERE id=?", (self.cid,))["title"],
                "Change",
            )
