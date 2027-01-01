import os
import re
from unittest.mock import patch, MagicMock

import pyotp
from flask import redirect
from requests.exceptions import Timeout

from app import create_app
from db import Invalid, key, now
from test_phase1 import PlatformCase, PASSWORD


class Login(PlatformCase):
    def setUp(self):
        super().setUp()
        with self.s.tx() as t:
            self.ids = {r["role"]:r["id"] for r in t.all("SELECT id,role FROM users")}
        self.email = "instructor@learnflow.demo"
        self.uid = self.ids["instructor"]

    def enroll(self, uid):
        secret = pyotp.random_base32()
        with self.s.tx(True) as t:
            t.run("UPDATE users SET otp=? WHERE id=?",(self.s.fernet.encrypt(secret.encode()).decode(),uid))
        return pyotp.TOTP(secret)

    def start_code(self, email):
        result = self.post("/login", email=email, password=PASSWORD)
        self.assertEqual(result.location, "/login/code")
        with self.c.session_transaction() as session:
            self.assertNotIn("sid", session)
            self.assertNotIn(PASSWORD, str(session))
            return session["challenge"]

    def activate(self, **overrides):
        data = dict(email=self.email.upper(), password=PASSWORD, new_password=self.new,
                    confirm=self.new)
        return self.post("/login/activate", **(data | overrides))

    def test_instructor_activation_requires_live_reset_and_is_single_use(self):
        self.new = key()
        self.assertIn("/login/activate",self.c.get("/login").text)
        self.assertEqual(self.activate().status_code,401)
        old = self.s.authenticate(self.email,PASSWORD)
        with self.s.tx(True) as t:
            t.run("INSERT INTO password_resets VALUES(?,?)",(self.uid,now()+3600))
        self.assertEqual(self.activate(password="wrong").status_code,401)
        self.assertEqual(self.activate(new_password=PASSWORD,confirm=PASSWORD).status_code,400)
        response = self.activate(confirm="wrong")
        self.assertEqual(response.status_code,400)
        self.assertNotIn(PASSWORD,response.text)
        self.assertNotIn(self.new,response.text)
        self.assertEqual(self.activate().location,"/builder")
        self.assertIsNone(self.s.current(old))
        self.assertEqual(self.c.get("/builder").status_code,200)
        self.assertEqual(self.c.get("/admin/team").status_code,403)
        self.post("/logout")
        self.assertEqual(self.activate().status_code,401)
        self.assertIsNone(self.s.authenticate(self.email,PASSWORD))
        self.assertTrue(self.s.authenticate(self.email,self.new))

    def test_activation_checks_expiry_disabled_and_authenticator(self):
        self.new = key()
        otp = self.enroll(self.uid)
        with self.s.tx(True) as t:
            t.run("INSERT INTO password_resets VALUES(?,?)",(self.uid,now()-5))
        self.assertIn("temporary password expired",self.activate().text)
        with self.s.tx(True) as t:
            t.run("UPDATE password_resets SET expires=? WHERE uid=?",(now()+300,self.uid))
            t.run("UPDATE users SET active=0 WHERE id=?",(self.uid,))
        self.assertEqual(self.activate(code=otp.now()).status_code,401)
        with self.s.tx(True) as t:
            t.run("UPDATE users SET active=1 WHERE id=?",(self.uid,))
        self.assertEqual(self.activate().status_code,401)
        self.assertEqual(self.activate(code="invalid").status_code,401)
        clock = now()
        with patch("core_store.now",return_value=clock):
            self.assertEqual(self.activate(code=otp.at(clock)).location,"/builder")

    def test_password_then_code_with_spaces_and_no_replay(self):
        otp = self.enroll(self.uid)
        self.assertEqual(self.post("/login",email=self.email,password="bad").status_code,401)
        token = self.start_code("  INSTRUCTOR@LEARNFLOW.DEMO  ")
        with self.s.tx() as t:
            self.assertEqual(t.one("SELECT failed FROM users WHERE id=?",(self.uid,))["failed"],1)
        self.assertIn("Two-step verification",self.c.get("/login/code").text)
        self.assertEqual(self.post("/login/code",proof="stale",code="123456").status_code,400)
        self.assertEqual(self.post("/login/code",proof=token,code="bad").status_code,401)
        clock = now()
        code = otp.at(clock)
        with patch("core_store.now",return_value=clock):
            response = self.post("/login/code",proof=token,code=code[:3]+" "+code[3:])
            self.assertEqual(response.location,"/")
            self.assertEqual(self.c.get("/profile").status_code,200)
            with self.assertRaises(Invalid):
                self.s.finish_password(token,"",code)
            self.assertIsNone(self.s.authenticate(self.email,PASSWORD,code))

    def test_owner_code_cancel_expire_and_switch(self):
        otp = self.enroll(self.ids["owner"])
        email = "admin@learnflow.demo"
        first = self.start_code(email)
        self.assertEqual(self.post("/login/code",proof=first,action="cancel").location,"/login")
        self.assertIsNone(self.s.pending_login(first,""))
        second = self.start_code(email)
        with patch("account_links.now",return_value=now()+301):
            self.assertEqual(self.post("/login/code",proof=second,code=otp.now()).status_code,400)
        token = self.start_code(email)
        clock = now()
        with patch("core_store.now",return_value=clock):
            self.assertEqual(self.post("/login/code",proof=token,code=otp.at(clock)).location,"/admin")
        self.assertIn("Switch account",self.c.get("/login").text)
        with self.c.session_transaction() as session:
            sid = session["sid"]
        self.assertEqual(self.post("/logout",action="switch").location,"/login")
        self.assertIsNone(self.s.current(sid))
        self.assertEqual(self.login()["role"],"student")

    def test_old_proof_revoked_by_recovery(self):
        otp = self.enroll(self.uid)
        token = self.start_code(self.email)
        pending = self.c
        self.c = self.app.test_client()
        self.login("admin")
        url = "/admin/team/"+self.uid+"/access"
        version = re.search('name="version" value="([^"]+)"',self.c.get(url).text)[1]
        self.assertEqual(self.post(url, action="reset_otp", confirm_action="yes",
                                   version=version,current_password=PASSWORD).status_code,303)
        self.c = pending
        self.assertEqual(self.post("/login/code",proof=token,code=otp.now()).status_code,400)

    def test_expired_password_help_and_reissue_for_instructor(self):
        with self.s.tx(True) as t:
            t.run("INSERT INTO password_resets VALUES(?,?)",(self.uid,now()-5))
        for pw, expired in ((PASSWORD, True),("wrong",False)):
            response = self.post("/login",email=self.email,password=pw)
            self.assertEqual(response.status_code,401)
            self.assertEqual("Your temporary password expired" in response.text,expired)
        self.post("/login/help",identifier=self.email)
        self.login("admin")
        page = self.c.get("/admin/team?status=help").text
        self.assertIn("Temporary password expired",page)
        url = "/admin/team/"+self.uid+"/access"
        version = re.search('name="version" value="([^"]+)"',self.c.get(url).text)[1]
        temp = key()
        self.assertEqual(self.post(url,action="reset_password",version=version,email=self.email,
                                   new_password=temp,confirm=temp,confirm_action="yes",
                                   current_password=PASSWORD).status_code,303)
        self.assertNotIn(self.email,self.c.get("/admin/team?status=help").text)
        self.post("/logout")
        self.assertEqual(self.post("/login",email=self.email,password=temp).location,"/password/change")
        replacement = key()
        self.assertEqual(self.post("/password/change",password=temp,new_password=replacement,
                                   confirm=replacement).location,"/")
        self.assertEqual(self.c.get("/builder").status_code,200)
        self.post("/logout")
        self.assertEqual(self.post("/login",email=self.email,password=replacement).location,"/")
        self.assertIsNone(self.s.authenticate(self.email,temp))

    def test_help_private_deduplicated_and_expiring(self):
        for identifier in ("other@example.org","admin@learnflow.demo",self.uid,self.email.upper()):
            response = self.post("/login/help",identifier=identifier)
            self.assertEqual((response.status_code,response.location),(303,"/login/help?requested=1"))
            self.assertNotIn(identifier,self.c.get(response.location).text)
        with self.s.tx() as t:
            rows = t.all("SELECT uid,ticket FROM login_help")
        self.assertEqual([r["uid"] for r in rows],[self.uid])
        ticket = rows[0]["ticket"]
        self.assertTrue(self.s.authenticate(self.email,PASSWORD))
        self.login()
        self.assertEqual(self.post("/admin/team/requests/close",ticket=ticket).status_code,403)
        self.login("admin")
        self.assertIn(ticket,self.c.get("/admin/team?status=help").text)
        self.assertIn("Sign-in requests",self.c.get("/admin").text)
        with patch("roles.now",return_value=now()+8*86400):
            self.assertNotIn(ticket,self.c.get("/admin/team?status=help").text)
        self.assertEqual(self.post("/admin/team/requests/close",ticket=ticket).status_code,303)
        self.assertNotIn(ticket,self.c.get("/admin/team?status=help").text)

    def test_stale_tab_and_language_return(self):
        response = self.c.post("/login",data=dict(csrf="stale",password=PASSWORD))
        self.assertEqual(response.status_code,400)
        self.assertIn("same browser",response.text)
        self.assertNotIn(PASSWORD,response.text)
        self.assertEqual(self.post("/language",lang="ru",return_to="/login").location,"/login")
        self.assertEqual(self.post("/language",lang="en",return_to="//other.example").location,"/")


class Providers(PlatformCase):
    def setUp(self):
        super().setUp()
        env = {p+"_"+k:key() for p in ("GOOGLE","GITHUB") for k in ("CLIENT_ID","CLIENT_SECRET")}
        self.clients = {p:MagicMock() for p in ("Google","GitHub")}
        with patch.dict(os.environ,env,clear=True),patch("sso.OAuth") as oauth:
            oauth.return_value.register.side_effect = lambda name,**opts:self.clients[name]
            self.app = create_app(dict(DATABASE_URL=self.s.url,TESTING=True,SECRET_KEY=self.app.secret_key))
        self.c = self.app.test_client()
        self.s = self.app.store

    def begin(self,name):
        client = self.clients[name]
        client.authorize_redirect.return_value = redirect("/local")
        self.assertEqual(self.post("/auth/"+name).location,"/local")
        options = client.authorize_redirect.call_args.kwargs
        self.assertEqual(options["prompt"],"select_account")
        return "/auth/"+name+"/callback?state="+options["state"]

    def test_account_picker_two_tabs_retry_cancel_and_replay(self):
        google = self.begin("Google")
        github = self.begin("GitHub")
        self.assertEqual(self.c.get(github+"&error=access_denied").status_code,400)
        self.clients["GitHub"].authorize_access_token.assert_not_called()
        self.clients["Google"].authorize_access_token.return_value = dict(userinfo=dict(sub="reader"))
        self.assertEqual(self.c.get(google+"&code=ok").location,"/auth/finish")
        self.assertEqual(self.c.get(google+"&code=ok").status_code,400)
        self.clients["Google"].authorize_access_token.assert_called_once()
        self.assertIn("Connect existing account",self.c.get("/auth/finish").text)

    def test_google_pending_instructor_goes_to_activation_without_linking(self):
        profile = dict(sub="teacher", email="INSTRUCTOR@learnflow.demo", email_verified=True)
        self.clients["Google"].authorize_access_token.return_value = dict(userinfo=profile)
        with self.s.tx(True) as t:
            uid = t.one("SELECT id FROM users WHERE role='instructor'")["id"]
            t.run("INSERT INTO password_resets VALUES(?,?)",(uid,now()+300))
        self.assertEqual(self.c.get(self.begin("Google")+"&code=local").location,"/login/activate")
        with self.c.session_transaction() as session:
            self.assertNotIn("sid",session)
            self.assertNotIn("pending_login",session)
        self.assertEqual(self.s.sign_in_methods(uid)["connected"],[])
        profile["email_verified"] = False
        self.assertEqual(self.c.get(self.begin("Google")+"&code=local").location,"/auth/finish")

    def test_timeout_start_and_callback(self):
        google = self.clients["Google"]
        google.authorize_redirect.side_effect = Timeout()
        self.assertEqual(self.post("/auth/Google").status_code,503)
        google.authorize_redirect.side_effect = None
        google.authorize_access_token.side_effect = Timeout()
        self.assertEqual(self.c.get(self.begin("Google")+"&code=local").status_code,503)
        with self.c.session_transaction() as session:
            self.assertNotIn("sid",session)

    def test_unused_password_form_cannot_lock_a_provider_only_member(self):
        uid = self.s.identity("Google","reader","Reader")
        with self.s.tx(True) as t:
            t.run("UPDATE users SET email='reader@example.org' WHERE id=?",(uid,))
        for _ in range(5):
            self.assertEqual(self.post("/login", email="reader@example.org",password="wrong").status_code,401)
        self.clients["Google"].authorize_access_token.return_value = dict(userinfo=dict(sub="reader"))
        self.assertEqual(self.c.get(self.begin("Google")+"&code=local").location,"/")
        with self.c.session_transaction() as session:
            self.assertEqual(self.s.current(session["sid"])["id"],uid)

    def test_owner_and_student_google_accounts_remain_distinct(self):
        original = self.s.identity("Google","original","Original")
        other = self.s.identity("Google","other","Reader")
        with self.s.tx(True) as t:
            owner = t.one("SELECT id FROM users WHERE role='owner'")["id"]
            t.run("INSERT INTO owner_routes VALUES(?,'Google','original')",(owner,))
        for subject,expected,landing in (("original",owner,"/admin"),("other",other,"/")):
            self.clients["Google"].authorize_access_token.return_value = dict(userinfo=dict(sub=subject))
            self.assertEqual(self.c.get(self.begin("Google")+"&code=local").location,landing)
            with self.c.session_transaction() as session:
                self.assertEqual(self.s.current(session["sid"])["id"],expected)
            self.post("/logout",action="switch")
        self.assertNotEqual(original, other)
