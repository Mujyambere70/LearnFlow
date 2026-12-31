import json
import os
import re
from io import BytesIO
from unittest.mock import patch, MagicMock

from flask import redirect
from PIL import Image
from werkzeug.datastructures import MultiDict

from app import create_app
from db import key, now
from test_phase1 import PlatformCase, PASSWORD


class MemberEditing(PlatformCase):
    def setUp(self):
        super().setUp()
        self.student = self.login()
        self.uid = self.student["id"]
        self.path = "/admin/team/"+self.uid
        self.data = dict(full_name="New name",email="Updated@Example.org",phone="+70123456789",
                         bio="Private learning goals",action="member",current_password=PASSWORD)

    def form(self):
        self.owner = self.login("admin")["id"]
        html = self.c.get(self.path).text
        self.assertIn(self.path, self.c.get("/admin/team").text)
        self.data["version"] = re.search('name="version" value="([^"]+)"',html)[1]

    def test_owner_edit_and_notification_privacy(self):
        session = self.s.authenticate(self.student["email"],PASSWORD)
        self.s.preferences(self.uid, MultiDict(dict(channel="email")))
        with self.s.tx(True) as t:
            t.run("INSERT INTO outbox VALUES(?,?, 'email','sample','Test','pending',0,0,NULL,0,0)",(key(),self.uid))
        self.form()
        file = BytesIO()
        Image.new("RGB",(36,36),"red").save(file,"PNG")
        file.seek(0)
        self.assertEqual(self.post(self.path,avatar=(file,"avatar.png"),**self.data).status_code,303)
        self.assertIsNone(self.s.current(session))
        with self.s.tx() as t:
            member=t.one("SELECT name,email,role FROM users WHERE id=?", (self.uid,))
            self.assertEqual(member,dict(name="New name",email="updated@example.org",role="student"))
            self.assertFalse(t.one("SELECT * FROM preferences WHERE uid=? AND channel='email'",(self.uid,)))
            self.assertEqual(t.one("SELECT state FROM outbox WHERE event='sample'")["state"],"cancelled")
            log=t.one("SELECT target FROM audit WHERE actor=? AND event='member profile'",(self.owner,))["target"]
            self.assertIn("email",log)
            self.assertNotIn(member["email"],log)
            self.assertNotIn(self.data["bio"],log)
        self.assertTrue(self.s.learner_details(self.uid)["avatar"])
        self.assertTrue(self.s.authenticate(member["email"],PASSWORD))
        self.assertEqual(self.post(self.path,**self.data).status_code,409)
        self.data["version"]=self.s.member_profile(self.owner,self.uid)["version"]
        self.assertEqual(self.post(self.path,remove_avatar="on",**self.data).status_code,303)
        self.assertFalse(self.s.learner_details(self.uid)["avatar"])

    def test_permissions_conflicts_and_reserved_fields(self):
        self.assertEqual(self.c.get(self.path).status_code,403)
        self.assertEqual(self.post(self.path,**self.data).status_code,403)
        self.form()
        self.assertEqual(self.post(self.path,**dict(self.data,current_password="bad")).status_code,403)
        self.assertEqual(self.post(self.path,**dict(self.data,email="admin@learnflow.demo")).status_code,400)
        self.assertEqual(self.post(self.path,**dict(self.data,email="new@sso.invalid")).status_code,400)
        self.assertEqual(self.post(self.path,**dict(self.data,phone="invalid")).status_code,400)
        self.s.profile(self.student,dict(name="Concurrent edit"),None)
        self.assertEqual(self.post(self.path,**self.data).status_code,409)
        self.assertIn("Concurrent edit",self.c.get(self.path).text)
        self.data["version"]=self.s.member_profile(self.owner,self.uid)["version"]
        self.assertEqual(self.post(self.path,**self.data,role="owner",password="other",otp="other").status_code,303)
        self.assertTrue(self.s.authenticate(self.data["email"],PASSWORD))
        with self.s.tx() as t:
            self.assertEqual(t.one("SELECT role,otp FROM users WHERE id=?", (self.uid,)),dict(role="student",otp=""))

    def test_revoke_and_unlock_keep_provider_access(self):
        with self.s.tx(True) as t:
            t.run("UPDATE users SET locked=?,password='' WHERE id=?", (now()+120,self.uid))
            t.run("INSERT INTO identities VALUES('Google','123',?)",(self.uid,))
        self.form()
        self.assertIn("Google",self.c.get(self.path).text)
        self.assertEqual(self.post(self.path,**self.data,unlock="1").status_code,303)
        with self.s.tx() as t:
            self.assertEqual(t.one("SELECT locked,email FROM users WHERE id=?",(self.uid,)),
                             dict(locked=0,email=self.student["email"]))
            self.assertTrue(t.one("SELECT 1 FROM identities WHERE uid=?",(self.uid,)))

    def test_manager_cannot_edit_member(self):
        with self.s.tx(True) as t:
            t.run("UPDATE users SET role='manager' WHERE id=?",(self.uid,))
            t.run("INSERT INTO manager_grants VALUES(?, 'data.edit', 0, '')",(self.uid,))
        self.assertEqual(self.c.get(self.path).status_code,403)
        self.assertEqual(self.post(self.path,**self.data).status_code,403)


class Delivery(PlatformCase):
    def setUp(self):
        super().setUp()
        self.uid=self.login()["id"]
        self.dest=json.dumps(dict(endpoint="https://fcm.googleapis.com/fcm/send/testing",
                                  keys=dict(auth="a"*22,p256dh="b"*87)))
        self.url="/notifications"

    def test_persistent_identity_and_partial_settings(self):
        with patch.dict(os.environ,{},clear=True):
            self.s.setup_push("https://example.org")
            second=create_app(dict(DATABASE_URL=self.s.url,TESTING=True,SECRET_KEY=self.app.secret_key))
            second.store.setup_push("https://example.org")
            self.assertEqual(second.store.push["public"],self.s.push["public"])
            self.assertIn(self.s.push["public"],self.c.get(self.url).text)
            with self.s.tx() as t:
                self.assertNotIn("PRIVATE KEY",t.one("SELECT protected_key FROM push_identity")["protected_key"])
            other=create_app(dict(DATABASE_URL=self.s.url,TESTING=True,SECRET_KEY=self.app.secret_key))
            os.environ["VAPID_PUBLIC_KEY"]="operator"
            other.store.setup_push("https://example.org")
            self.assertIsNone(other.store.push)

    def test_push_receipt_and_replay(self):
        self.s.setup_push("https://example.org")
        self.assertEqual(self.post(self.url,action="preferences",channel="push",subscription=self.dest).status_code,303)
        with patch("pywebpush.webpush") as send:
            self.assertEqual(self.post(self.url,action="test_push").status_code,303)
            number=json.loads(send.call_args.kwargs["data"])["check"]
            self.assertEqual(len(number),8)
            self.assertNotIn(number,self.c.get(self.url).text)
            self.post(self.url,action="test_push")
            send.assert_called_once()
        self.assertFalse(self.s.push_check(self.uid,"wrong"))
        self.assertEqual(self.post(self.url,action="confirm_push",receipt=number).status_code,303)
        self.assertIn("Receipt confirmed",self.c.get(self.url).text)
        self.assertFalse(self.s.push_check(self.uid,number))
        self.post(self.url,action="preferences",channel="push",subscription=self.dest.replace("testing","second"))
        self.assertFalse(self.s.push_status(self.uid))

    def test_rejected_request_has_no_receipt_and_key_change_preserves_identity(self):
        self.s.setup_push("https://example.org")
        self.post(self.url,action="preferences",channel="push",subscription=self.dest)
        with patch("pywebpush.webpush",side_effect=RuntimeError("unavailable")):
            self.assertFalse(self.s.push_check(self.uid))
        self.assertIsNone(self.s.push_status(self.uid))
        other=create_app(dict(DATABASE_URL=self.s.url,TESTING=True,SECRET_KEY=key()))
        other.store.setup_push("https://example.org")
        self.assertIsNone(other.store.push)
        self.assertEqual(other.test_client().get("/login").status_code,200)

    def test_unsubscribed_browser_cannot_send(self):
        self.s.setup_push("https://example.org")
        with patch("pywebpush.webpush") as send:
            self.post(self.url,action="test_push",subscription=self.dest)
            send.assert_not_called()
        self.assertFalse(self.s.push_status(self.uid))

    def test_yandex_profile_and_completed_provider_session(self):
        with patch.dict(os.environ,dict(YANDEX_CLIENT_ID=key(),YANDEX_CLIENT_SECRET=key()),clear=True), \
                patch("sso.OAuth") as oauth, patch("sso.requests.get") as get:
            client=MagicMock()
            oauth.return_value.register.return_value=client
            client.authorize_redirect.return_value=redirect("/mock")
            client.authorize_access_token.return_value={"access_token":"sample"}
            get.return_value.json.return_value=dict(id="demo",display_name="Test")
            app=create_app(dict(DATABASE_URL=self.s.url,TESTING=True,SECRET_KEY=self.app.secret_key))
            self.c=app.test_client()
            self.post("/auth/Yandex")
            with self.c.session_transaction() as state:
                token=state["oauth_start"][1]
            response=self.c.get("/auth/Yandex/callback?state="+token+"&code=sample")
            self.assertEqual(response.location,"/auth/finish")
            self.assertEqual(get.call_args.kwargs["headers"],dict(Authorization="OAuth sample"))
            with app.store.tx() as t:
                self.assertIsNone(t.one("SELECT * FROM provider_activity"))
            with self.c.session_transaction() as state:
                proof=state["pending_login"]
            self.assertEqual(self.post("/auth/finish",proof=proof,action="new",name="A student").status_code,302)
            with app.store.tx() as t:
                self.assertTrue(t.one("SELECT verified FROM provider_activity WHERE provider='Yandex'"))

    def test_push_through_real_library_with_local_transport(self):
        import base64
        import secrets
        from py_vapid import Vapid
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        browser=Vapid()
        browser.generate_keys()
        dest=json.loads(self.dest)
        raw=browser.public_key.public_bytes(Encoding.X962,PublicFormat.UncompressedPoint)
        dest["keys"]={"auth":secrets.token_urlsafe(16),"p256dh":base64.urlsafe_b64encode(raw).decode().rstrip("=")}
        self.s.setup_push("https://example.org")
        self.post(self.url,action="preferences",channel="push",subscription=json.dumps(dest))
        with patch("requests.Session.post") as transport:
            transport.return_value.status_code=201
            self.assertTrue(self.s.push_check(self.uid))
            transport.assert_called_once()
            self.assertEqual(transport.call_args.args[0],dest["endpoint"])
            fields=transport.call_args.kwargs
            self.assertTrue(fields["headers"]["Authorization"].startswith("vapid "))
            self.assertNotIn(b'"check"',fields["data"])
        self.assertFalse(self.s.push_status(self.uid)["confirmed"])
