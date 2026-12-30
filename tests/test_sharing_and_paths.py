import csv
from io import BytesIO, StringIO
from unittest.mock import patch
from zipfile import ZipFile

from werkzeug.datastructures import MultiDict

from db import key, now, Missing
from reminder_worker import cycle
from test_phase1 import PlatformCase, PASSWORD


class SharingAndPaths(PlatformCase):
    def setUp(self):
        super().setUp()
        self.user = self.login()
        self.uid = self.user["id"]
        with self.s.tx() as t:
            self.teacher = t.one("SELECT id FROM users WHERE role='instructor'")["id"]
            self.owner = t.one("SELECT id FROM users WHERE role='owner'")["id"]

    def portfolio(self):
        self.post("/portfolio",action="save",headline="Student engineer",
                  projects="An educational website",languages="Private score")
        return self.s.portfolio(self.uid)

    def share(self, **kwargs):
        data = dict(action="share",version=self.s.portfolio(self.uid)["version"],
                    section=["projects"],days="7")
        return self.post("/portfolio",**dict(data,**kwargs))

    def test_selective_preview_pdf_and_frozen_publication(self):
        self.portfolio()
        with self.s.tx(True) as t:
            self.s.reward(t,self.uid,"solve:howler",10)
        preview = self.share(action="preview")
        self.assertIn("An educational website",preview.text)
        self.assertNotIn("Private score",preview.text)
        self.assertNotIn("howler",preview.text)
        self.assertIsNone(self.s.portfolio(self.uid)["public_id"])
        pdf = self.share(action="selected_pdf")
        self.assertTrue(pdf.data.startswith(b"%PDF"))
        self.assertNotIn(b"/verify/",pdf.data)
        self.assertIsNone(self.s.portfolio(self.uid)["public_id"])
        self.assertEqual(self.share(section=["solved"]).status_code,303)
        code = self.s.portfolio(self.uid)["public_id"]
        with self.s.tx(True) as t:
            self.s.reward(t,self.uid,"solve:hello",10)
        page = self.app.test_client().get("/p/"+code)
        self.assertEqual(page.status_code,200)
        self.assertIn("noindex",page.headers["X-Robots-Tag"])
        self.assertIn("no-store",page.headers["Cache-Control"])
        self.assertIn("howler",page.text)
        for private in ("Private score","An educational website","hello",self.user["email"]):
            self.assertNotIn(private,page.text)
        self.assertEqual(self.share(section=[]).status_code,303)
        self.assertEqual(self.c.get("/p/"+code).status_code,404)
        public = self.s.portfolio(code=self.s.portfolio(self.uid)["public_id"])
        self.assertEqual(set(public),{"name","headline"})
        self.post("/portfolio",action="save",headline="Updated")
        self.assertIsNone(self.s.portfolio(self.uid)["public_id"])

    def test_expiry_cleanup_and_invalid_selections(self):
        self.portfolio()
        for invalid in (dict(days="-1"),dict(days="365"),dict(section=["email"]),dict(version="")):
            self.assertIn(self.share(**invalid).status_code,(400,409))
        self.assertIsNone(self.s.portfolio(self.uid)["public_id"])
        stamp = now()
        with patch("portfolio.now",return_value=stamp):
            self.assertEqual(self.share().status_code,303)
            data = self.s.portfolio(self.uid)
        url = "/p/"+data["public_id"]
        self.assertEqual(data["expires"],stamp+7*86400)
        with patch("portfolio.now",return_value=data["expires"]-1):
            self.assertEqual(self.c.get(url).status_code,200)
        with patch("portfolio.now",return_value=data["expires"]):
            self.assertEqual(self.c.get(url).status_code,404)
        with patch("reminder_worker.now",return_value=data["expires"]):
            cycle(self.app)
        with self.s.tx() as t:
            self.assertIsNone(t.one("SELECT 1 FROM portfolio_links WHERE uid=?",(self.uid,)))

    def test_old_links_and_conflicting_edits(self):
        self.portfolio()
        legacy = key()
        with self.s.tx(True) as t:
            t.run("UPDATE portfolios SET public_id=? WHERE uid=?",(legacy,self.uid))
        self.assertIn("Private score",self.c.get("/p/"+legacy).text)
        form = self.s.portfolio(self.uid)
        self.share(section=["projects"])
        self.assertEqual(self.c.get("/p/"+legacy).status_code,404)
        stale = self.post("/portfolio",action="save",version=form["version"],headline="Unsaved title")
        self.assertEqual(stale.status_code,409)
        self.assertIn("Unsaved title",stale.text)
        self.assertEqual(self.share(version=form["version"]).status_code,409)
        current = self.s.portfolio(self.uid)
        self.assertEqual(current["headline"],form["headline"])
        self.post("/portfolio",action="revoke",version=current["version"])
        self.assertEqual(self.c.get("/p/"+current["public_id"]).status_code,404)

    def test_preview_rejects_new_awards_and_excludes_certificate_qr(self):
        original = self.portfolio()
        self.post(self.path)
        self.post(self.lesson, answer="75")
        self.post("/lesson/"+self.second["id"], answer="100")
        self.assertEqual(self.share(version=original["version"]).status_code,409)
        self.assertIn(b"/verify/",self.share(action="selected_pdf",section=["courses"]).data)
        self.assertNotIn(b"/verify/",self.share(action="selected_pdf",section=[]).data)

    def draft(self):
        pid = self.s.path_action(self.teacher,dict(action="create",title="=Algebra"))
        for group, value in (("courses",self.cid),("problems","howler")):
            self.s.path_action(self.teacher,MultiDict(dict(
                action="stage",track=pid,title=group,**{group:value})))
        return pid

    def test_draft_order_edits_and_publication_lock(self):
        pid = self.draft()
        self.login("instructor")
        def read():
            return next(r for r in self.s.paths(dict(id=self.teacher,role="instructor"))["tracks"]
                        if r["id"] == pid)
        draft = read()
        first = draft["steps"][0]["id"]
        self.assertIn("Choose courses",self.c.get("/paths?edit="+first).text)
        change = dict(action="down",track=pid,stage=first,version=draft["version"])
        self.assertEqual(self.post("/paths",**change).status_code,303)
        self.assertEqual(self.post("/paths",**change).status_code,409)
        self.assertEqual(read()["steps"][1]["id"],first)
        self.assertEqual(self.post("/paths",action="edit",track=pid,stage=first,
                                   title="Математика",courses=self.cid,
                                   version=read()["version"]).status_code,303)
        self.assertEqual(read()["steps"][1]["title"],"Математика")
        self.assertEqual(self.post("/paths",action="publish",track=pid,version=read()["version"]).status_code,303)
        self.assertEqual(self.post("/paths",**change).status_code,403)
        self.login()
        self.assertIn("Математика",self.c.get("/paths?q=МАТЕМАТИКА&status=new").text)
        self.assertNotIn("Математика",self.c.get("/paths?status=active").text)

    def test_stage_report_counts_and_privacy(self):
        pid = self.draft()
        self.s.path_action(self.teacher,dict(action="publish",track=pid))
        self.s.path_action(self.uid,dict(action="join",track=pid))
        path = "/paths/"+pid+"/progress"
        self.assertEqual(self.c.get(path+".csv").status_code,403)
        self.assertIn("Current stage",self.c.get("/paths?status=active").text)
        self.post(self.path)
        self.post(self.lesson,answer="75")
        self.post("/lesson/"+self.second["id"],answer="100")
        self.assertIn("/verify/",self.c.get("/paths").text)
        rows = self.s.path_report(self.owner,pid)[1]
        self.assertEqual([(r["current"],r["completed"]) for r in rows],[(0,1),(1,0)])
        outsider = self.s.register(dict(name="Other",email="other@example.org",password=PASSWORD),"instructor")
        with self.assertRaises(Missing):
            self.s.path_report(outsider,pid)
        self.login("instructor")
        self.assertEqual(self.c.get(path).status_code,200)
        result = self.c.get(path+".csv")
        self.assertIn("no-store",result.headers["Cache-Control"])
        self.assertNotIn(self.user["email"],result.text)
        data = list(csv.reader(StringIO(result.data.decode("utf-8-sig"))))
        self.assertEqual(data[1][0],"'=Algebra")
        self.assertEqual(data[2][-3:],["1","0","1"])
        with self.s.tx(True) as t:
            t.run("UPDATE users SET active=0 WHERE id=?",(self.uid,))
        self.assertEqual(self.s.path_report(self.teacher,pid)[1][0]["learners"],0)

    def test_note_search_unicode_paging_and_account_scope(self):
        with self.s.tx(True) as t:
            for i in range(17):
                t.run("INSERT INTO notes VALUES(?,?,?,?,?,1)",
                      (f"id{i:02}",self.uid,f"Algebra {i}",("x"*500)+" Ёлка 100% _",12))
        self.s.save_note(self.teacher,dict(title="Private note",body="ёлка 100% _"))
        path = "/study/notes/library"
        result = self.post(path,q="ЕЛКА 100% _")
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.text.count('name="selected"'),15)
        self.assertIn("Ёлка",result.text)
        more = self.post(path,q="ЕЛКА 100% _",page=1)
        self.assertEqual(more.text.count('name="selected"'),2)
        self.assertNotIn("Private note",more.text)
        self.assertEqual(self.post(path,q="100% x").text.count('name="selected"'),0)
        self.assertIn("Algebra 16",self.post(path,q="algebra 16").text)

    def test_zip_uses_safe_names_and_current_private_revisions(self):
        path = "/study/notes/library"
        note = self.s.save_note(self.uid,dict(title="../example",body="Résumé"))
        other = self.s.save_note(self.teacher,dict(title="Test",body="Private"))
        result = self.post(path,action="export",selected=note+":1")
        self.assertEqual(result.mimetype,"application/zip")
        self.assertIn("no-store",result.headers["Cache-Control"])
        with ZipFile(BytesIO(result.data)) as archive:
            self.assertEqual(archive.namelist(),["LearnFlow-01.txt"])
            self.assertEqual(archive.read("LearnFlow-01.txt").decode(),"../example\n\nRésumé")
        self.assertEqual(self.post(path,action="export",selected=[note+":1",other+":1"]).status_code,404)
        self.s.save_note(self.uid,dict(title="Edited",body="Text",id=note,revision="1"))
        self.assertEqual(self.post(path,action="export",selected=note+":1").status_code,409)
        self.assertEqual(self.post(path,action="export",selected=[note+":2"]*16).status_code,409)

    def test_upgrade_and_private_sign_in_diagnostics(self):
        import os
        from app import create_app
        self.portfolio()
        legacy = key()
        with self.s.tx(True) as t:
            t.run("DROP TABLE portfolio_links")
            t.run("UPDATE portfolios SET public_id=? WHERE uid=?",(legacy,self.uid))
        client, secret = key(), key()
        with patch.dict(os.environ,dict(GOOGLE_CLIENT_ID=client,GOOGLE_CLIENT_SECRET=secret,
                                        GITHUB_CLIENT_ID=key(),GITHUB_CLIENT_SECRET="   "),clear=True):
            self.app = create_app(dict(TESTING=True,SECRET_KEY=key(),DATABASE_URL=self.s.url,
                                       ORIGIN="https://example.org"))
        self.c = self.app.test_client()
        self.s = self.app.store
        self.assertIn("Private score",self.c.get("/p/"+legacy).text)
        page = self.c.get("/login").text
        self.assertIn('/auth/Google',page)
        self.assertNotIn('/auth/GitHub',page)
        self.assertNotIn('GITHUB_CLIENT_SECRET',page)
        self.login()
        self.assertEqual(self.c.get("/admin").status_code,403)
        self.assertEqual(self.share().status_code,303)
        self.assertEqual(self.c.get("/p/"+legacy).status_code,404)
        self.login("admin")
        panel = self.c.get("/admin").text
        self.assertIn("https://example.org/auth/GitHub/callback",panel)
        self.assertIn("GITHUB_CLIENT_SECRET",panel)
        for value in (client,secret,"GOOGLE_CLIENT_SECRET","GITHUB_CLIENT_ID"):
            self.assertNotIn(value,panel)

    def test_lost_path_permission_hides_draft_and_report(self):
        pid = self.draft()
        self.s.path_action(self.teacher,dict(action="publish",track=pid))
        other = self.draft()
        self.login("instructor")
        self.assertIn(other,self.c.get("/paths").text)
        with self.s.tx(True) as t:
            t.run("UPDATE users SET role='student' WHERE id=?",(self.teacher,))
        self.assertNotIn(other,self.c.get("/paths").text)
        self.assertEqual(self.c.get("/paths/"+pid+"/progress.csv").status_code,403)

    def test_manager_needs_current_analytics_grant(self):
        pid = self.draft()
        self.s.path_action(self.teacher,dict(action="publish",track=pid))
        with self.s.tx(True) as t:
            t.run("UPDATE users SET role='manager' WHERE id=?",(self.teacher,))
        def permissions(grants):
            self.s.team(self.owner,MultiDict(dict(action="matrix",id=self.teacher,
                         ability=grants,current_password=PASSWORD)))
        permissions(["paths.manage"])
        with self.assertRaises(PermissionError):
            self.s.path_report(self.teacher,pid)
        permissions(["paths.manage","analytics.view"])
        self.assertEqual(self.s.path_report(self.teacher,pid)[0]["id"],pid)
        permissions(["analytics.view"])
        with self.assertRaises(PermissionError):
            self.s.path_report(self.teacher,pid)
