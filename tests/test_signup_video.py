import os
from unittest.mock import patch, MagicMock
from pathlib import Path
from flask import redirect
from app import create_app
from db import key, Invalid
from lms_store import CLIPS
from sso import OIDC, OAUTH
from test_phase1 import PlatformCase, PASSWORD


class SignupVideo(PlatformCase):
    def test_registration_details_and_validation(self):
        self.assertEqual(self.c.get("/auth/").location, "/login")
        entry = dict(name="New Student", email="new@example.org", password=PASSWORD,
                     phone="+7 999 123 4567", bio="Learn Python")
        for change in (dict(confirm="wrong"), dict(phone="invalid"), dict(bio="x"*301)):
            r = self.post("/register", **(entry | change))
            self.assertEqual(r.status_code, 400)
            self.assertNotIn(PASSWORD, r.text)
        self.assertEqual(self.post("/register", **entry, confirm=PASSWORD).location, "/login")
        self.assertEqual(self.post("/login", email=entry["email"], password=PASSWORD).location, "/")
        self.assertIn("Learn Python", self.c.get("/profile").text)
        self.post("/profile", action="profile", name="New Student", phone="", bio="Study math")
        self.assertIn("Study math", self.c.get("/profile").text)

    def test_provider_registration_and_repeat_login(self):
        names = [*OAUTH, *OIDC]
        env = {n.upper()+"_CLIENT_"+k: key() for n in names for k in ("ID","SECRET")}
        clients = {n: MagicMock() for n in names}
        with (patch.dict(os.environ, env, clear=True), patch("sso.OAuth") as oauth,
              patch("sso.requests.get") as yandex):
            oauth.return_value.register.side_effect = lambda name, **opts: clients[name]
            self.app = create_app(dict(DATABASE_URL=self.s.url, TESTING=True, SECRET_KEY=key()))
            self.c = self.app.test_client()
            seen = set()
            for n in names:
                for path in ("/register","/login"):
                    self.assertIn('/auth/'+n+'"', self.c.get(path).text)
                client = clients[n]
                info = dict(sub="42", id=42, name="Learner", email="admin@learnflow.demo")
                client.authorize_access_token.return_value = {"userinfo": info, "access_token": "local"}
                if n == "Yandex":
                    yandex.return_value.json.return_value = info
                client.get.return_value.json.return_value = info
                client.authorize_redirect.return_value = redirect("/mock")
                ids = []
                for attempt in range(2):
                    self.post("/auth/"+n)
                    with self.c.session_transaction() as sess:
                        state = sess["oauth_start"][1]
                    url = "/auth/"+n+"/callback"
                    r = (self.c.post(url, data={"state":state,"code":"mock"}) if n=="Apple"
                         else self.c.get(url+"?state="+state+"&code=mock"))
                    self.assertEqual(r.status_code, 302)
                    if not attempt:
                        self.assertEqual(r.location, "/auth/finish")
                        with self.c.session_transaction() as sess:
                            self.assertNotIn("sid", sess)
                            proof = sess["pending_login"]
                        self.assertEqual(self.post("/auth/finish", proof=proof, action="new",
                                                  name="Learner").status_code, 302)
                    with self.c.session_transaction() as sess:
                        user = self.s.current(sess["sid"])
                    self.assertEqual(user["role"], "student")
                    ids.append(user["id"])
                    self.post("/logout")
                self.assertEqual(ids[0], ids[1])
                seen.add(ids[0])
            self.assertEqual(len(seen), len(names))
            self.assertEqual(yandex.call_count,2)
            self.assertEqual(yandex.call_args.kwargs["headers"]["Authorization"], "OAuth local")

    def test_clips_and_caption_files(self):
        for slug in CLIPS:
            base = Path(self.app.static_folder)/"lessons"/slug
            self.assertEqual(base.with_suffix(".mp4").read_bytes()[4:8], b"ftyp")
            self.assertTrue(base.with_suffix(".vtt").read_text().startswith("WEBVTT"))
        teacher = self.login("instructor")
        values = dict(action="lesson",mid=self.first["mid"],id=self.first["id"],
                      title="Test",notes="Test",pos=1,clip="../private")
        with self.assertRaises(Invalid):
            self.s.build(teacher, values, self.cid)
        self.s.build(teacher, values | {"clip":"variables"}, self.cid)
        page = self.c.get(self.lesson).text
        self.assertIn("/static/lessons/variables.mp4", page)
        self.assertIn("/static/lessons/variables.vtt", page)
        r = self.c.get("/static/lessons/variables.mp4",headers={"Range":"bytes=0-31"})
        self.assertEqual(r.status_code,206)
        r.close()
