import os
import re
from unittest.mock import patch

import pyotp

from app import create_app
from db import key, now
from test_phase1 import PlatformCase, PASSWORD


class Recovery(PlatformCase):
    def setUp(self):
        super().setUp()
        with patch.dict(os.environ,dict(GOOGLE_CLIENT_ID=key(),GOOGLE_CLIENT_SECRET=key()),clear=True):
            self.app=create_app(dict(DATABASE_URL=self.s.url,TESTING=True,SECRET_KEY=self.app.secret_key))
        self.c=self.app.test_client()
        self.s=self.app.store
        self.email="student@learnflow.demo"
        self.member=self.login()["id"]
        self.post(self.path)
        self.url="/admin/team/"+self.member+"/access"
        self.temp=key()

    def version(self):
        page=self.c.get(self.url)
        self.assertEqual(page.status_code,200)
        return re.search('name="version" value="([^"]+)"',page.text)[1]

    def change(self,action,**values):
        settings=dict(action=action,confirm_action="yes",current_password=PASSWORD)
        if "version" not in values:
            settings["version"]=self.version()
        return self.post(self.url,**(settings|values))

    def issue(self,**values):
        return self.change("reset_password",**(dict(email=self.email,new_password=self.temp,
                                                     confirm=self.temp)|values))

    def test_password_reset_revokes_sessions_and_requires_replacement(self):
        old=self.s.authenticate(self.email,PASSWORD)
        owner=self.login("admin")
        self.assertIn(self.url,self.c.get("/admin/team").text)
        self.assertEqual(self.issue().status_code,303)
        self.assertIsNone(self.s.current(old))
        self.assertIsNone(self.s.authenticate(self.email,PASSWORD))
        self.assertNotIn(self.temp,self.c.get(self.url).text)
        with self.s.tx() as t:
            self.assertNotIn(self.temp,str(t.all("SELECT * FROM audit")))
            self.assertTrue(t.one("SELECT 1 FROM audit WHERE actor=? AND event='account access changed'",
                                  (owner["id"],)))
        self.post("/logout")
        path="/password/change"
        self.assertEqual(self.post("/login", email=self.email,password=self.temp).location,path)
        for url in ("/","/profile","/connections","/admin/team","/study/notes"):
            self.assertEqual(self.c.get(url).location,path)
        self.assertEqual(self.post("/profile",action="profile",name="Invalid").location,path)
        self.assertEqual(self.post(path,password=self.temp,new_password=self.temp,confirm=self.temp).status_code,400)
        new=key()
        self.assertEqual(self.post(path,password=self.temp,new_password=new,confirm=new).location,"/")
        self.assertIsNone(self.s.authenticate(self.email,self.temp))
        self.assertTrue(self.s.authenticate(self.email,new))
        self.assertEqual(self.c.get(self.path).status_code,200)

    def test_credentials_and_version_are_required(self):
        self.assertEqual(self.c.get(self.url).status_code,403)
        self.assertEqual(self.issue(version="bad").status_code,403)
        owner=self.login("admin")
        self.assertEqual(self.c.get("/admin/team/"+owner["id"]+"/access").status_code,403)
        self.assertEqual(self.issue(current_password="wrong").status_code,403)
        self.assertEqual(self.issue(confirm_action="").status_code,400)
        self.assertEqual(self.issue(confirm="wrong").status_code,400)
        self.assertEqual(self.issue(email=owner["email"]).status_code,400)
        self.assertEqual(self.change("remove_password").status_code,400)
        token=self.version()
        self.assertEqual(self.issue(version=token).status_code,303)
        self.assertEqual(self.issue(version=token).status_code,409)

    def test_expired_password_and_promotion_guard(self):
        self.login("admin")
        self.assertEqual(self.issue().status_code,303)
        self.assertEqual(self.post("/admin/team",action="user",id=self.member,role="owner",
                                   active="on",current_password=PASSWORD).status_code,400)
        with self.s.tx(True) as t:
            t.run("UPDATE password_resets SET expires=? WHERE uid=?", (now()-1,self.member))
        self.assertIsNone(self.s.authenticate(self.email,self.temp))
        self.assertIn("Temporary password expired",self.c.get(self.url).text)
        self.temp=key()
        self.assertEqual(self.issue().status_code,303)

    def test_temporary_session_cannot_outlive_the_password(self):
        self.login("admin")
        self.assertEqual(self.issue().status_code,303)
        cutoff=now()+180
        with self.s.tx(True) as t:
            t.run("INSERT INTO identities VALUES('Google','limited',?)",(self.member,))
            t.run("UPDATE password_resets SET expires=? WHERE uid=?", (cutoff,self.member))
        sid,_=self.s.provider_login("Google","limited","Reader","")
        self.assertTrue(self.s.current(sid)["reset_required"])
        with patch("core_store.now",return_value=cutoff):
            self.assertIsNone(self.s.current(sid))
            with self.assertRaises(PermissionError):
                self.s.provider_login("Google","limited","Reader","")

    def test_provider_only_recovery_and_last_method(self):
        self.login("admin")
        with self.s.tx(True) as t:
            t.run("INSERT INTO identities VALUES('Google','original',?)",(self.member,))
        self.assertEqual(self.change("remove_password").status_code,303)
        self.assertIsNone(self.s.authenticate(self.email,PASSWORD))
        self.assertEqual(self.change("disconnect",provider="Google").status_code,400)
        self.assertEqual(self.issue(email="corrected@example.org").status_code,303)
        self.assertTrue(self.s.authenticate("corrected@example.org",self.temp))
        self.assertEqual(self.change("disconnect",provider="Google").status_code,400)

    def test_owner_authenticator_required_and_secrets_private(self):
        owner=self.login("admin")
        secret=pyotp.random_base32()
        with self.s.tx(True) as t:
            t.run("UPDATE users SET otp=? WHERE id IN (?,?)",
                  (self.s.fernet.encrypt(secret.encode()).decode(),self.member,owner["id"]))
        self.assertNotIn(secret,self.c.get(self.url).text)
        self.assertEqual(self.change("reset_otp").status_code,403)
        clock=now()
        with patch("core_store.now",return_value=clock):
            code=pyotp.TOTP(secret).at(clock)
            self.assertEqual(self.change("reset_otp",code=code).status_code,303)
            self.assertEqual(self.issue(code=code).status_code,403)
        with self.s.tx() as t:
            self.assertEqual(t.one("SELECT otp FROM users WHERE id=?", (self.member,))["otp"],"")
            self.assertTrue(t.one("SELECT otp FROM users WHERE id=?", (owner["id"],))["otp"])

    def test_disconnect_removes_pending_proof(self):
        self.login("admin")
        with self.s.tx(True) as t:
            t.run("INSERT INTO identities VALUES('Google','first',?)",(self.member,))
            t.run("INSERT INTO login_proofs VALUES(?,?,?,?,?,?,?,?)",
                  ("old","Google","first","Name","otp",self.member,"",now()+300))
        self.assertEqual(self.change("disconnect",provider="Google").status_code,303)
        self.assertFalse(self.s.sign_in_methods(self.member)["connected"])
        self.assertIsNone(self.s.pending_login("old",""))

    def test_block_and_allow_provider_without_unlinking(self):
        self.login("admin")
        with self.s.tx(True) as t:
            t.run("INSERT INTO identities VALUES('Google','original',?)",(self.member,))
        self.assertEqual(self.change("block",provider="Google").status_code,303)
        with self.assertRaises(PermissionError):
            self.s.provider_login("Google","original","Reader","")
        self.assertEqual(self.change("remove_password").status_code,400)
        self.assertEqual(self.post("/admin/team",action="user",id=self.member,role="owner",
                                   active="on",current_password=PASSWORD).status_code,400)
        self.assertEqual(self.s.sign_in_methods(self.member)["blocked"],["Google"])
        self.assertEqual(self.change("allow",provider="Google").status_code,303)
        sid,_=self.s.provider_login("Google","original","Reader","")
        self.assertEqual(self.s.current(sid)["id"],self.member)
        self.assertEqual(self.change("remove_password").status_code,303)
        self.assertEqual(self.change("block",provider="Google").status_code,400)
