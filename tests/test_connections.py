from concurrent.futures import ThreadPoolExecutor
import os
from unittest.mock import patch, MagicMock

from flask import redirect
import pyotp

from app import create_app
from db import key, now
from test_phase1 import PlatformCase, PASSWORD


class Connections(PlatformCase):
    def setUp(self):
        super().setUp()
        env = {p+"_"+k:key() for p in ("GOOGLE","GITHUB") for k in ("CLIENT_ID","CLIENT_SECRET")}
        self.clients = {p:MagicMock() for p in ("Google","GitHub")}
        with patch.dict(os.environ, env, clear=True), patch("sso.OAuth") as oauth:
            oauth.return_value.register.side_effect = lambda name, **opts: self.clients[name]
            self.app = create_app(dict(DATABASE_URL=self.s.url, TESTING=True, SECRET_KEY=self.app.secret_key))
        self.c = self.app.test_client()
        self.s = self.app.store

    def session_value(self, name):
        with self.c.session_transaction() as sess:
            return sess.get(name)

    def start(self, name="Google", subject="person", verified=False):
        client = self.clients[name]
        profile = dict(sub=subject, id=subject, name="Reader",
                       email="admin@learnflow.demo", email_verified=verified)
        client.authorize_access_token.return_value = {"userinfo":profile}
        client.get.return_value.json.return_value = profile
        client.authorize_redirect.return_value = redirect("/mock")
        self.assertEqual(self.post("/auth/"+name, action="connect").location, "/mock")
        state = self.session_value("oauth_start")[1]
        return self.c.get("/auth/"+name+"/callback?code=mock&state="+state)

    def finish(self, action="link", **data):
        return self.post("/auth/finish", proof=self.session_value("pending_login"), action=action, **data)

    def current(self):
        return self.s.current(self.session_value("sid"))

    def test_password_first_and_provider_repeat_keep_progress(self):
        uid = self.login()["id"]
        self.post(self.path)
        self.post(self.lesson, answer="75")
        self.post("/logout")
        self.assertEqual(self.start().location, "/auth/finish")
        self.assertIn("Connect existing account", self.c.get("/auth/finish").text)
        self.assertIsNone(self.session_value("sid"))
        self.assertEqual(self.finish(email="admin@learnflow.demo", password="wrong").status_code, 400)
        self.assertEqual(self.finish(email="STUDENT@learnflow.demo", password=PASSWORD).location, "/")
        self.assertEqual(self.current()["id"], uid)
        self.post("/logout")
        self.assertEqual(self.start().location, "/")
        self.assertEqual(self.current()["id"], uid)
        self.assertIn("/lesson/"+self.second["id"], self.c.get("/").text)
        self.assertEqual(self.s.sign_in_methods(uid)["connected"], ["Google"])
        with self.s.tx() as t:
            self.assertEqual(t.one("SELECT count(*) n FROM users")["n"], 3)

    def test_staff_binding_and_session_revocation(self):
        uid = self.login("admin")["id"]
        old = self.session_value("sid")
        self.assertIn("/connections",self.c.get("/admin/my-profile").text)
        self.assertEqual(self.start("GitHub").location, "/auth/finish")
        self.assertEqual(self.finish(password="wrong").status_code, 400)
        self.assertEqual(self.finish(password=PASSWORD).location, "/admin")
        self.assertIsNone(self.s.current(old))
        self.post("/logout")
        self.assertEqual(self.start("GitHub").location, "/admin")
        self.assertEqual(self.current()["id"], uid)
        self.assertEqual(self.current()["role"], "owner")
        old = self.session_value("sid")
        self.assertEqual(self.post("/connections", action="disconnect", provider="GitHub",
                                   password=PASSWORD).status_code, 302)
        self.assertIsNone(self.s.current(old))
        self.post("/logout")
        self.assertEqual(self.start("GitHub").location, "/auth/finish")
        self.assertEqual(self.login("admin")["id"], uid)

    def test_provider_first_add_password_and_connect_second(self):
        self.start()
        self.assertEqual(self.finish("new", name="First").location, "/connections")
        uid = self.current()["id"]
        self.assertIn("Add email and password", self.c.get("/connections").text)
        self.assertEqual(self.post("/connections",action="disconnect",provider="Google").status_code,403)
        self.assertEqual(self.start().location, "/auth/finish")
        self.assertEqual(self.finish("setup",email="student@learnflow.demo",
                                     password=PASSWORD, confirm=PASSWORD).status_code, 400)
        self.assertEqual(self.finish("setup",email="other@example.org",
                                     password=PASSWORD, confirm=PASSWORD).status_code,302)
        self.post("/logout")
        self.post("/login", email="other@example.org", password=PASSWORD)
        self.assertEqual(self.current()["id"], uid)
        self.start("GitHub")
        self.finish(password=PASSWORD)
        self.assertEqual(self.s.sign_in_methods(uid)["connected"], ["GitHub","Google"])

    def test_registration_then_connection_and_cancel(self):
        self.assertEqual(self.post("/register", email="me@example.org", name="User", next="connections",
                                   password=PASSWORD, confirm=PASSWORD).location,"/connections")
        self.assertIn("Google",self.c.get("/connections").text)
        self.start()
        token = self.session_value("pending_login")
        self.assertEqual(self.finish("cancel").location, "/connections")
        self.assertIsNone(self.s.pending_login(token,self.session_value("sid")))
        self.assertEqual(self.post("/connections",action="sessions",password=PASSWORD).status_code,302)

    def test_otp_cannot_be_skipped_or_replayed(self):
        uid = self.login()["id"]
        secret = pyotp.random_base32()
        with self.s.tx(True) as t:
            t.run("UPDATE users SET otp=? WHERE id=?", (self.s.fernet.encrypt(secret.encode()).decode(),uid))
        self.start()
        self.assertEqual(self.finish(password=PASSWORD).status_code, 400)
        clock = now()
        otp = pyotp.TOTP(secret)
        with patch("core_store.now", return_value=clock):
            self.assertEqual(self.finish(password=PASSWORD, code=otp.at(clock)).status_code,302)
            self.post("/logout")
            self.assertEqual(self.start().location,"/auth/finish")
            self.assertEqual(self.finish("otp",code=otp.at(clock)).status_code,400)
        with patch("core_store.now",return_value=clock+60):
            self.assertEqual(self.finish("otp",code=otp.at(clock+60)).status_code,302)
        self.assertEqual(self.current()["id"],uid)

    def test_expiry_duplicate_and_wrong_session(self):
        self.start()
        token = self.session_value("pending_login")
        with self.assertRaises(PermissionError):
            self.s.finish_login(token, key(), {"action":"new","name":"Bad"})
        with patch("account_links.now",return_value=now()+301):
            self.assertEqual(self.finish("new",name="Late").status_code,400)
        self.finish("new",name="Original")
        original = self.current()["id"]
        self.post("/logout")
        self.login()
        self.assertEqual(self.start().status_code,409)
        self.assertEqual(self.s.sign_in_methods(original)["connected"],["Google"])

    def test_concurrent_replay(self):
        self.start()
        token = self.session_value("pending_login")
        def attempt(_):
            try:
                return bool(self.s.finish_login(token, "", dict(action="new", name="Only once")))
            except PermissionError:
                return False
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(attempt,range(2))),1)

    def test_forbidden_provider_callback_and_session_logout(self):
        self.assertEqual(self.c.get("/auth/Google/callback?state=bad&code=x").status_code,400)
        self.login()
        self.start()
        self.s.logout(self.session_value("sid"))
        self.assertEqual(self.finish(password=PASSWORD).status_code,400)

    def test_password_change_replaces_sessions(self):
        uid = self.login()["id"]
        stale = self.s.authenticate("student@learnflow.demo", PASSWORD)
        new = key()
        self.assertEqual(self.post("/connections", action="password", password=PASSWORD,
                                   new_password=new, confirm="typo").status_code, 400)
        self.assertTrue(self.s.current(stale))
        self.assertEqual(self.post("/connections", action="password", password=PASSWORD,
                                   new_password=new, confirm=new).status_code, 302)
        self.assertIsNone(self.s.current(stale))
        self.assertIsNone(self.s.authenticate("student@learnflow.demo", PASSWORD))
        self.assertEqual(self.current()["id"],uid)
        self.assertTrue(self.s.authenticate("student@learnflow.demo", new))
        self.assertNotIn(new, self.c.get("/connections").text)

    def test_new_provider_account_with_password_and_lockout(self):
        self.start()
        self.finish("new", email="unique@example.org", name="New",
                    password=PASSWORD, confirm=PASSWORD, role="owner")
        user = self.current()
        self.assertEqual(user["role"], "student")
        self.post("/logout")
        self.post("/login", email="unique@example.org",password=PASSWORD)
        self.assertEqual(self.current()["id"],user["id"])
        self.post("/logout")
        for _ in range(5):
            self.s.authenticate(user["email"], "wrong")
        self.assertEqual(self.start().status_code,403)

    def test_verified_owner_email_needs_password_then_routes_to_admin(self):
        self.assertEqual(self.start(verified=True).location,"/auth/finish")
        page=self.c.get("/auth/finish").text
        self.assertIn("Connect to your Owner account",page)
        self.assertNotIn("Create a separate student account",page)
        self.assertEqual(self.finish("new", name="Wrong role").status_code,400)
        self.assertEqual(self.finish(password="incorrect").status_code,400)
        self.assertIsNone(self.session_value("sid"))
        self.assertEqual(self.finish(password=PASSWORD).location,"/admin")
        self.assertEqual(self.current()["role"],"owner")
        self.post("/logout")
        self.assertEqual(self.start(verified=True).location,"/admin")

    def test_provider_only_student_can_keep_original_work_and_link_owner(self):
        self.start()
        self.finish("new",name="Original student")
        student=self.current()["id"]
        self.post(self.path)
        self.post("/logout")
        self.assertEqual(self.start(verified=True).location,"/auth/finish")
        self.assertEqual(self.finish("student").location,"/")
        self.assertEqual(self.current()["id"],student)
        self.post("/logout")
        self.start(verified=True)
        self.assertEqual(self.finish("owner_link", password="bad").status_code,400)
        self.assertEqual(self.finish("owner_link", password=PASSWORD).location,"/admin")
        owner=self.current()["id"]
        self.assertNotEqual(owner,student)
        self.assertEqual(self.s.sign_in_methods(owner)["connected"],["Google"])
        self.assertEqual(self.post("/admin/team",action="user",id=student,role="instructor",
                                   active="on",current_password=PASSWORD).status_code,400)
        self.post("/logout")
        self.assertEqual(self.start().location,"/admin")
        self.assertEqual(self.current()["id"],owner)
        self.post("/logout")
        self.post("/auth/Google",action="original")
        state=self.session_value("oauth_start")[1]
        self.assertEqual(self.c.get("/auth/Google/callback?code=mock&state="+state).location,"/")
        self.assertEqual(self.current()["id"],student)
        with self.s.tx() as t:
            self.assertTrue(t.one("SELECT 1 FROM enrollments WHERE uid=? AND cid=?",(student,self.cid)))
        self.post("/logout")
        self.start()
        self.post("/connections",action="disconnect",provider="Google",password=PASSWORD)
        self.post("/logout")
        self.assertEqual(self.start().location,"/")
        self.assertEqual(self.current()["id"],student)

    def test_owner_initiated_duplicate_and_otp(self):
        self.start("GitHub")
        self.finish("new",name="Original")
        self.post("/logout")
        uid=self.login("admin")["id"]
        secret=pyotp.random_base32()
        with self.s.tx(True) as t:
            t.run("UPDATE users SET otp=? WHERE id=?", (self.s.fernet.encrypt(secret.encode()).decode(),uid))
        self.start("GitHub")
        self.assertEqual(self.finish("owner_link",password=PASSWORD).status_code,400)
        clock=now()
        otp=pyotp.TOTP(secret)
        with patch("core_store.now",return_value=clock):
            self.assertEqual(self.finish("owner_link",password=PASSWORD,code=otp.at(clock)).location,"/admin")
            self.post("/logout")
            self.assertEqual(self.start("GitHub").location,"/auth/finish")
            self.assertEqual(self.finish("otp",code=otp.at(clock)).status_code,400)
        with patch("core_store.now",return_value=clock+60):
            self.assertEqual(self.finish("otp",code=otp.at(clock+60)).location,"/admin")
        self.assertEqual(self.current()["id"],uid)
