import re
from unittest.mock import patch

import pyotp
from werkzeug.datastructures import MultiDict

from db import Invalid, Missing, key, now
from test_phase1 import PlatformCase, PASSWORD


class MemberStatus(PlatformCase):
    def setUp(self):
        super().setUp()
        self.student = self.login()
        self.uid = self.student["id"]
        self.post(self.path)
        self.owner = self.login("admin")["id"]
        self.url = "/admin/team/"+self.uid+"/status"

    def version(self, url):
        response = self.c.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store",response.headers["Cache-Control"])
        return re.search('name="version" value="([^"]+)"',response.text)[1]

    def change(self, action="disable", url=None, **data):
        url = url or self.url
        if "version" not in data:
            data["version"] = self.version(url)
        return self.post(url, **(dict(action=action, current_password=PASSWORD, confirm_action="yes") | data))

    def test_suspend_all_sessions_and_resume_without_losing_work(self):
        email = self.student["email"]
        sid = self.s.authenticate(email,PASSWORD)
        with self.s.tx(True) as t:
            t.run("INSERT INTO identities VALUES('Google','original',?)",(self.uid,))
            t.run("INSERT INTO login_proofs VALUES(?,?,?,?,?,?,?,?)",
                  ("old","Google","original","Name","otp",self.uid,"",now()+300))
        linked,_ = self.s.provider_login("Google","original","Student","")
        self.assertIn(self.url,self.c.get("/admin/team?status=active").text)
        self.assertEqual(self.change().status_code,303)
        self.assertIn("Enable member",self.c.get(self.url).text)
        self.assertNotIn(self.url,self.c.get("/admin/team?status=active").text)
        self.assertIn(self.url,self.c.get("/admin/team?status=disabled").text)
        for token in (sid,linked):
            self.assertIsNone(self.s.current(token))
        self.assertIsNone(self.s.pending_login("old",""))
        self.assertIsNone(self.s.authenticate(email,PASSWORD))
        with self.assertRaises(PermissionError):
            self.s.provider_login("Google","original","Student","")
        self.assertEqual(self.change("enable").status_code,303)
        self.assertIsNone(self.s.current(sid))
        self.assertEqual(self.s.current(self.s.authenticate(email,PASSWORD))["id"],self.uid)
        fresh,_ = self.s.provider_login("Google","original","Student","")
        self.assertEqual(self.s.current(fresh)["id"],self.uid)
        with self.s.tx() as t:
            self.assertTrue(t.one("SELECT 1 FROM enrollments WHERE uid=? AND cid=?",(self.uid,self.cid)))
            events=t.all("SELECT event FROM audit WHERE target=? AND actor=?",(self.uid,self.owner))
        self.assertEqual({e["event"] for e in events},{"member disabled","member enabled"})
        self.assertIn("account enabled by Owner",[e["event"] for e in self.s.sign_in_methods(self.uid)["recent"]])

    def test_confirmations_and_replays(self):
        version = self.version(self.url)
        self.assertEqual(self.change(current_password="wrong").status_code,403)
        self.assertEqual(self.change(confirm_action="").status_code,400)
        self.assertEqual(self.change("enable").status_code,400)
        self.assertEqual(self.change(version="old").status_code,409)
        self.assertEqual(self.change(version=version).status_code,303)
        self.assertEqual(self.change(version=version).status_code,409)
        self.assertEqual(self.change("enable").status_code,303)
        self.assertEqual(self.change(version=version).status_code,409)
        self.assertTrue(self.s.authenticate(self.student["email"],PASSWORD))

    def test_owner_only_no_self_disable_or_legacy_toggle(self):
        own = "/admin/team/"+self.owner+"/status"
        self.assertEqual(self.c.get(own).status_code,403)
        self.assertEqual(self.change(url=own,version="old").status_code,403)
        self.assertEqual(self.change().status_code,303)
        for path in ("/admin","/admin/abilities","/admin/team"):
            self.assertEqual(self.post(path,action="user",id=self.uid,role="student",
                                       active="on",current_password=PASSWORD).status_code,400)
        self.assertEqual(self.post("/admin/team",action="role",previous_role="student",role="instructor",
                                   id=self.uid,current_password=PASSWORD).status_code,302)
        self.assertIsNone(self.s.authenticate(self.student["email"],PASSWORD))
        self.assertEqual(self.change("enable").status_code,303)
        self.assertEqual(self.login()["role"],"instructor")
        self.assertEqual(self.change(version="old").status_code,403)
        self.s.register(dict(name="Manager",email="manager@learnflow.demo",password=PASSWORD),"manager")
        self.login("manager")
        self.assertEqual(self.c.get(self.url).status_code,403)
        self.assertEqual(self.change(version="old").status_code,403)

    def test_second_factor_and_cancellation(self):
        secret = pyotp.random_base32()
        with self.s.tx(True) as t:
            t.run("UPDATE users SET otp=? WHERE id=?",(self.s.fernet.encrypt(secret.encode()).decode(),self.owner))
            t.run("INSERT INTO telegram_challenges VALUES(?,?,?)",(self.uid,"proof",now()+300))
            t.run("INSERT INTO preferences VALUES(?,'push','example','token')",(self.uid,))
            t.run("INSERT INTO push_checks VALUES('token','proof',?,0)",(now()+300,))
            for state in ("pending","sending","sent"):
                t.run("INSERT INTO outbox VALUES(?,?,'email',?,'Test',?,0,0,'leased',0,0)",
                      (key(),self.uid,state,state))
        self.assertEqual(self.change().status_code,403)
        clock = now()
        with patch("core_store.now",return_value=clock):
            code = pyotp.TOTP(secret).at(clock)
            self.assertEqual(self.change(code=code).status_code,303)
            self.assertEqual(self.change("enable",code=code).status_code,403)
        with self.s.tx() as t:
            for event in ("pending","sending"):
                self.assertEqual(t.one("SELECT state,lease FROM outbox WHERE event=?",(event,)),
                                 dict(state="cancelled",lease=None))
            self.assertTrue(t.one("SELECT 1 FROM outbox WHERE event='sent' AND state='sent'"))
            self.assertIsNone(t.one("SELECT 1 FROM telegram_challenges WHERE uid=?",(self.uid,)))
            self.assertIsNone(t.one("SELECT 1 FROM push_checks WHERE token='token'"))
            self.assertTrue(t.one("SELECT 1 FROM preferences WHERE uid=?",(self.uid,)))

    def test_disabled_manager_grants_and_invitations_do_not_reappear(self):
        uid = self.s.register(dict(name="Host",email="host@example.org",password=PASSWORD),"manager")
        url = "/admin/team/"+uid+"/status"
        grant = dict(action="matrix",id=uid,current_password=PASSWORD)
        self.s.team(self.owner,MultiDict(dict(grant,ability="cohorts.manage")))
        room = self.s.enter(uid,dict(action="create", title="New room"))
        invite = self.s.room_action(uid,room,dict(action="issue"))
        self.s.team(self.owner,MultiDict(grant))
        with self.assertRaises(PermissionError):
            self.s.enter(self.uid,dict(action="join",code=invite))
        self.s.team(self.owner,MultiDict(dict(grant,ability="cohorts.manage")))
        self.assertEqual(self.change(url=url).status_code,303)
        self.assertEqual(self.change("enable",url).status_code,303)
        self.assertEqual(self.s.staff(uid),set())
        with self.assertRaises(Invalid):
            self.s.enter(self.uid,dict(action="join",code=invite))

    def test_cohort_reviews_follow_account_availability(self):
        rid = self.s.enter(self.owner, dict(action="create",title="Review"))
        reviewer = self.s.register(dict(name="Reviewer",email="review@example.org",password=PASSWORD))
        invite = self.s.room_action(self.owner,rid,dict(action="issue"))
        for uid in (self.uid,reviewer):
            self.s.enter(uid,dict(action="join",code=invite))
        with self.s.tx(True) as t:
            t.run("INSERT INTO tasks VALUES('task',?,'Task','Brief',?)",(rid,now()+3600))
            t.run("INSERT INTO work VALUES('work','task',?,'Shared',1)",(self.uid,))
            t.run("INSERT INTO feedback VALUES('work',?,4,5,4,'Feedback')",(reviewer,))
        url = "/admin/team/"+reviewer+"/status"
        self.assertEqual(self.change(url=url).status_code,303)
        self.assertEqual(self.s.room(self.uid,rid)["reviews"],[])
        self.assertEqual(self.s.my_submissions(self.uid,0,True),[])
        self.assertEqual(self.s.shared_report(self.owner,rid)[1][0]["reviews"],0)
        self.assertEqual(self.change("enable",url).status_code,303)
        self.assertEqual(self.s.shared_report(self.owner,rid)[1][0]["reviews"],1)
        self.assertEqual(self.change().status_code,303)
        self.assertEqual(self.s.room(self.owner,rid)["reviews"],[])
        with self.assertRaises(Missing):
            self.s.room_action(self.owner,rid,dict(action="review",id="work"))
