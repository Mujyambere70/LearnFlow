import os
import json
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch, Mock
import requests
from werkzeug.datastructures import MultiDict

from db import Invalid, Missing, key, now
from test_phase1 import PlatformCase, PASSWORD
from reminders import push_payload
from assistant_search import ask


class Ecosystem(PlatformCase):
    def setUp(self):
        super().setUp()
        with self.s.tx() as t:
            people = {r["role"]: r["id"] for r in t.all("SELECT id,role FROM users")}
        self.teacher = people["instructor"]
        self.owner = people["owner"]
        self.user = self.login()
        self.uid = self.user["id"]

    def peer(self, role="student"):
        return self.s.register(
            dict(name="Peer", email=key() + "@example.org", password=PASSWORD), role
        )

    def roadmap(self):
        p = self.s.path_action(self.teacher, dict(action="create", title="Backend"))
        for k, v in [("courses", self.cid), ("problems", "howler")]:
            self.s.path_action(
                self.teacher,
                MultiDict(dict(track=p, action="stage", title=k, **{k: v})),
            )
        self.s.path_action(self.teacher, dict(track=p, action="publish"))
        self.s.path_action(self.uid, dict(track=p, action="join"))
        return p

    def solve(self):
        import hashlib

        source = "def solve(text): return text.upper()"
        self.s.submit_code(
            self.uid,
            dict(problem="howler", source=source, passed=[True] * 4, ms=1),
            [self.uid, "howler", 1, hashlib.sha256(source.encode()).hexdigest(), key()],
        )

    def complete(self):
        self.post(self.path)
        for l in [self.first, self.second]:
            self.post("/lesson/" + l["id"], answer=l["answer"])

    def test_staff_delegation(self):
        mid = self.peer("manager")
        for uid in (self.uid, mid):
            with self.assertRaises(PermissionError):
                self.s.path_action(uid, dict(action="create", title="No"))
            with self.assertRaises(PermissionError):
                self.s.enter(uid, dict(action="create", title="No"))
            with self.assertRaises(PermissionError):
                self.s.analytics(uid, 7, True)
        grants = ["paths.manage", "cohorts.manage", "analytics.view"]
        self.s.team(
            self.owner,
            MultiDict(
                dict(id=mid, ability=grants, current_password=PASSWORD, action="matrix")
            ),
        )
        self.assertTrue(self.s.path_action(mid, dict(action="create", title="Yes")))
        self.assertTrue(self.s.enter(mid, dict(action="create", title="Yes")))
        self.assertTrue(self.s.analytics(mid, 7, True))

    def test_path_ownership_and_freeze(self):
        pid = self.s.path_action(self.teacher, dict(action="create", title="Track"))
        with self.assertRaises(PermissionError):
            self.s.path_action(self.owner, dict(track=pid, action="undo"))
        with self.assertRaises(Invalid):
            self.s.path_action(self.teacher, dict(track=pid, action="publish"))
        with self.assertRaises(Missing):
            self.s.path_action(self.uid, dict(track=pid, action="join"))
        published = self.roadmap()
        with self.assertRaises(PermissionError):
            self.s.path_action(self.teacher, dict(track=published, action="undo"))
        with self.assertRaises(Invalid):
            self.s.edit_problem(self.owner, dict(slug="howler", action="unpublish"))

    def test_milestones_and_qr(self):
        pid = self.roadmap()
        self.solve()

        def info():
            return next(iter(self.s.paths(self.user)["tracks"]))

        self.assertFalse(any(step["earned"] for step in info()["steps"]))
        self.complete()
        self.assertTrue(all(step["earned"] for step in info()["steps"]))
        code = info()["cert"]
        self.s.path_action(self.uid, dict(action="join", track=pid))
        self.assertEqual(info()["cert"], code)
        response = self.c.get("/paths/certificate/" + code + ".pdf")
        self.assertTrue(response.data.startswith(b"%PDF"))
        self.assertIn(b"/verify/track/", response.data)
        self.assertIn(
            "Browser-reported", self.app.test_client().get("/verify/track/" + code).text
        )
        with self.assertRaises(PermissionError):
            self.s.track_cert(code, self.peer())

    def test_code_last(self):
        self.roadmap()
        self.complete()
        track = next(iter(self.s.paths(self.user)["tracks"]))
        self.assertTrue(track["steps"][0]["earned"])
        self.assertFalse(track["cert"])
        self.solve()
        self.assertTrue(next(iter(self.s.paths(self.user)["tracks"]))["cert"])

    def room(self):
        rid = self.s.enter(
            self.teacher, dict(action="create", title="Academic writing")
        )
        code = self.s.room_action(self.teacher, rid, dict(action="issue"))
        self.s.enter(self.uid, dict(action="join", code=code))
        return rid, code

    def test_invite_and_moderation(self):
        rid, code = self.room()
        outsider = self.peer()
        self.s.room_action(self.teacher, rid, dict(action="revoke"))
        with self.assertRaises(Invalid):
            self.s.enter(outsider, dict(action="join", code=code))
        with self.assertRaises(PermissionError):
            self.s.room(outsider, rid)
        with self.assertRaises(PermissionError):
            self.s.room_action(self.uid, rid, dict(action="issue"))
        self.s.room_action(self.teacher, rid, dict(action="block", id=self.uid))
        fresh = self.s.room_action(self.teacher, rid, dict(action="issue"))
        with self.assertRaises(PermissionError):
            self.s.enter(self.uid, dict(action="join", code=fresh))
        self.assertEqual(self.c.get("/cohorts/" + rid).status_code, 403)
        with self.s.tx() as t:
            self.assertNotIn(code, str(t.all("SELECT * FROM audit")))

    def test_explicit_snapshots(self):
        rid, _ = self.room()
        note = self.s.save_note(self.uid, dict(title="Optics", body="A prism"))
        deck = self.s.new_deck(self.uid, dict(title="Units"), [("Frequency", "Hz")])
        self.assertFalse(self.s.room(self.teacher, rid)["shares"])
        for src, kind in [(note, "note"), (deck, "deck")]:
            with self.assertRaises(Missing):
                self.s.room_action(
                    self.teacher, rid, dict(action="share", id=src, kind=kind)
                )
            self.s.room_action(self.uid, rid, dict(action="share", id=src, kind=kind))
        self.assertEqual(len(self.s.room(self.teacher, rid)["shares"]), 2)
        self.s.room_action(self.uid, rid, dict(action="leave"))
        self.assertFalse(self.s.room(self.teacher, rid)["shares"])

    def test_peer_privacy_scores_and_withdrawal(self):
        rid, code = self.room()
        peer = self.peer()
        self.s.enter(peer, dict(action="join", code=code))
        self.s.room_action(
            self.teacher,
            rid,
            dict(action="assign", title="Lab", brief="Discuss", due="2099-01-01T10:00"),
        )
        task = self.s.room(self.uid, rid)["tasks"][0]["id"]
        self.s.room_action(
            self.uid, rid, dict(action="submit", task=task, body="My private draft")
        )
        wid = self.s.room(self.uid, rid)["works"][0]["id"]
        self.assertFalse(self.s.room(self.teacher, rid)["works"])
        review = dict(
            action="review",
            id=wid,
            accuracy="5",
            clarity="4",
            evidence="3",
            comment="Cite your example.",
        )
        with self.assertRaises(PermissionError):
            self.s.room_action(peer, rid, review)
        self.s.room_action(self.uid, rid, dict(action="open", id=wid))
        with self.assertRaises(PermissionError):
            self.s.room_action(self.uid, rid, review)
        with self.assertRaises(Invalid):
            self.s.room_action(peer, rid, dict(review, clarity="6"))
        self.s.room_action(peer, rid, review)
        self.assertIn("Cite your example.", self.c.get("/cohorts/" + rid).text)
        self.s.room_action(self.uid, rid, dict(action="close", id=wid))
        self.assertFalse(self.s.room(peer, rid)["works"])
        self.assertFalse(self.s.room(peer, rid)["reviews"])

    def test_leaderboard_utc(self):
        rid, _ = self.room()
        with self.s.tx(True) as t:
            self.s.reward(t, self.uid, "current", 12)
            self.s.reward(t, self.uid, "cost", -2)
            t.run(
                "INSERT INTO rewards VALUES(?,?,?,?)",
                (self.uid, "last", 80, now() // 86400 - 8),
            )
        self.assertEqual(self.s.room(self.uid, rid)["board"][0]["xp"], 12)

    def test_analytics_scope_and_denominators(self):
        self.assertEqual(self.c.get("/admin/analytics").status_code, 403)
        self.assertEqual(self.c.get("/analytics?days=-1").status_code, 400)
        self.assertIn("No data", self.c.get("/analytics").text)
        self.post("/api/study-minute")
        self.post("/api/study-minute")
        self.solve()
        with self.s.tx(True) as t:
            for grade in (1, 4):
                t.run(
                    "INSERT INTO recall_events VALUES(?,?,?,?)",
                    (key(), self.uid, now(), grade),
                )
            t.run(
                "INSERT INTO quiz_events VALUES(?,?,?,?)", (key(), self.uid, now(), 1)
            )
        charts = self.s.analytics(self.uid, 7)
        self.assertEqual(charts[1]["rows"][0]["value"], "50.0%")
        self.assertEqual(charts[2]["rows"][0]["value"], "100.0%")
        admin = self.s.analytics(self.owner, 7, True)
        self.assertEqual(admin[1]["rows"][1]["value"], "100.0%")
        self.assertNotIn(self.user["email"], str(admin))
        self.assertEqual(admin[2]["rows"][-1]["value"], "1")

    def test_portfolio_privacy_and_resume(self):
        self.complete()
        self.solve()
        self.post(
            "/portfolio",
            action="save",
            headline="Student",
            projects="Study app",
            languages="B1",
        )
        self.assertIsNone(self.s.portfolio(self.uid)["public_id"])
        self.post("/portfolio", action="publish")
        code = self.s.portfolio(self.uid)["public_id"]
        guest = self.app.test_client()
        page = guest.get("/p/" + code)
        self.assertIn("Self-reported", page.text)
        self.assertIn("howler", page.text)
        self.assertNotIn(self.user["email"], page.text)
        pdf = self.c.get("/portfolio/resume.pdf")
        self.assertTrue(pdf.data.startswith(b"%PDF"))
        self.assertIn(b"/verify/", pdf.data)
        self.post("/portfolio", action="revoke")
        self.assertEqual(guest.get("/p/" + code).status_code, 404)

    def test_assistant_isolation_and_consent(self):
        self.s.save_note(
            self.peer(), dict(title="Physics", body="Confidential physics draft")
        )
        self.s.save_note(
            self.uid, dict(title="Physics", body="Physics notes password=do-not-send")
        )
        d = dict(question="physics", provider="groq")
        with patch("assistant_search.remote") as call:
            result = ask(self.s, self.user, d, "en")
            call.assert_not_called()
            self.assertNotIn("Confidential", str(result))
            self.assertNotIn("do-not-send", str(result))
            self.assertIn("Physics notes", str(result))
        with patch.dict(
            os.environ, dict(GROQ_API_KEY="test", GROQ_MODEL="sample")
        ), patch(
            "assistant_search.requests.post", side_effect=requests.Timeout
        ) as send:
            result = ask(
                self.s,
                self.user,
                dict(d, question="physics token=hidden", consent="yes"),
                "en",
            )
            self.assertEqual(result["provider"], "local")
            self.assertNotIn("hidden", str(send.call_args.kwargs["json"]))
            self.assertNotIn("Physics notes", str(send.call_args.kwargs["json"]))
            self.assertIn("timeout", send.call_args.kwargs)

    def test_gemini_quota_and_scope(self):
        self.post(self.path)
        response = Mock(status_code=200)
        response.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "Read the introduction"}]}}]
        }
        with patch.dict(
            os.environ, dict(GEMINI_API_KEY="test", GEMINI_MODEL="sample")
        ), patch("assistant_search.requests.post", return_value=response) as send:
            for _ in range(4):
                r = self.post(
                    "/api/ask", question="Python", provider="gemini", consent="yes"
                )
            self.assertEqual(send.call_count, 3)
            self.assertEqual(r.json["provider"], "local")
            self.assertNotIn(self.first["notes"], str(send.call_args.kwargs["json"]))

    def queue(self, *channels):
        self.s.preferences(self.uid, MultiDict(dict(channel=list(channels))))
        stamp = now()
        with self.s.tx(True) as t:
            t.run(
                "INSERT INTO study_reviews VALUES(?,?,?,?,?,?)",
                (self.uid, "test", stamp, 1, 1, 250),
            )
        self.s.schedule(stamp)
        self.s.schedule(stamp)
        return stamp

    def test_inbox_paging_read_and_privacy(self):
        with self.s.tx(True) as t:
            for i in range(22):
                uid = self.teacher if i==21 else self.uid
                t.run("""INSERT INTO outbox(id,uid,channel,event,body,state,attempts,available,created)
                    VALUES(?,?,'inapp',?,?,'sent',1,0,?)""",
                    (str(i), uid, "cards:"+str(i), "Message #"+str(i)+"!", i))
        page = self.c.get("/notifications").text
        self.assertIn("Message #20!", page)
        self.assertNotIn("Message #0!", page)
        self.assertNotIn("Message #21!", page)
        self.assertIn("Message #0!", self.c.get("/notifications?page=1").text)
        self.assertEqual(self.post("/notifications", action="read_one", message_id="21").status_code,404)
        self.assertEqual(self.post("/notifications", action="read_one", message_id="20").status_code,303)
        unseen = self.c.get("/notifications?unread=1").text
        self.assertNotIn("Message #20!", unseen)
        self.assertIn("Message #0!", unseen)
        self.post("/notifications", action="read")
        self.assertNotIn("Message #", self.c.get("/notifications?unread=1").text)

    def test_former_owner_cannot_read_private_summaries(self):
        with self.s.tx(True) as t:
            t.run("UPDATE users SET role='owner' WHERE id=?", (self.uid,))
            t.run("""INSERT INTO outbox(id,uid,channel,event,body,state,attempts,available,created)
                VALUES('private',?,'inapp','owner:123','PRIVATE SUMMARY','sent',1,0,0)""",(self.uid,))
        self.assertIn("PRIVATE SUMMARY", self.c.get("/notifications").text)
        with self.s.tx(True) as t:
            t.run("UPDATE users SET role='student' WHERE id=?", (self.uid,))
        self.assertNotIn("PRIVATE SUMMARY", self.c.get("/notifications").text)
        with self.c.session_transaction() as state:
            self.assertFalse(self.s.current(state["sid"])["unread"])
        self.assertEqual(self.post("/notifications", action="read_one", message_id="private").status_code,404)

    def test_delivery_pages_respect_account_and_role(self):
        with self.s.tx(True) as t:
            for i in range(13):
                uid = self.teacher if i == 12 else self.uid
                event = "owner:123" if i == 11 else "cards:"+str(i)
                t.run("""INSERT INTO outbox(id,uid,channel,event,body,state,attempts,available,created)
                    VALUES(?,?,'email',?,'PRIVATE','sent',1,0,?)""", (str(i), uid, event, i))
        first = self.s.alerts(self.uid)
        self.assertTrue(first["more_history"])
        self.assertEqual([r["created"] for r in first["deliveries"]], list(range(10,0,-1)))
        last = self.c.get("/notifications?unread=1&history=1").text
        self.assertIn("unread=1&amp;history=0#history", last)
        self.assertEqual(last.count("Accepted by provider"), 1)
        self.assertNotIn("PRIVATE",last)

    def test_delivery_status_has_no_destination_or_provider_error(self):
        stamp = self.queue("email")
        self.s.deliver_one("https://example.org", stamp, Mock(side_effect=RuntimeError("SECRET_ERROR")))
        with self.s.tx() as t:
            token = t.one("SELECT token FROM preferences WHERE uid=?", (self.uid,))["token"]
        page = self.c.get("/notifications").text
        self.assertIn("Next retry from", page)
        self.assertNotIn("SECRET_ERROR", page)
        self.assertNotIn(token, page)
        self.s.deliver_one("https://example.org", stamp+60, Mock())
        self.assertIn("Accepted by provider", self.c.get("/notifications").text)

    def test_outbox_retry_dead_letter(self):
        stamp = self.queue("email")
        send = Mock(side_effect=RuntimeError("test"))
        for delay in [1, 5, 30, 120]:
            self.assertTrue(self.s.deliver_one("https://example.org", stamp, send))
            stamp += delay * 60
            self.assertFalse(self.s.deliver_one("https://example.org", stamp - 1, send))
        self.s.deliver_one("https://example.org", stamp, send)
        self.assertEqual(len(self.s.alerts(self.uid)["failed"]), 1)
        self.assertEqual(send.call_count, 5)

    def test_claim_race_and_lease_recovery(self):
        stamp = self.queue("inapp")
        with ThreadPoolExecutor(2) as pool:
            jobs = list(pool.map(self.s.claim, [stamp, stamp]))
        self.assertEqual(sum(bool(x) for x in jobs), 1)
        self.assertFalse(self.s.claim(stamp + 179))
        self.s.deliver_one("https://example.org", stamp + 180)
        self.assertEqual(len(self.s.alerts(self.uid)["messages"]), 1)

    def test_opt_out_and_push_restrictions(self):
        stamp = self.queue("email")
        with self.s.tx() as t:
            token = t.one("SELECT token FROM preferences WHERE uid=?", (self.uid,))[
                "token"
            ]
        self.post("/unsubscribe/" + token)
        send = Mock()
        self.assertFalse(self.s.deliver_one("https://example.org", stamp, send))
        send.assert_not_called()
        for endpoint in (
            "http://127.0.0.1/",
            "https://fcm.googleapis.com.example.org/test",
        ):
            with self.assertRaises(Invalid):
                push_payload(json.dumps(dict(endpoint=endpoint, keys={})))

    def test_weekly_summary_and_deadline(self):
        rid, _ = self.room()
        stamp = now()
        from datetime import datetime, timezone
        from cohorts import monday

        due = datetime.fromtimestamp(stamp + 3600, timezone.utc).strftime(
            "%Y-%m-%dT%H:%M"
        )
        self.s.room_action(
            self.teacher,
            rid,
            dict(action="assign", title="Lab", brief="Practice", due=due),
        )
        for uid in (self.owner, self.uid):
            self.s.preferences(uid, MultiDict(dict(channel="inapp")))
        self.s.schedule(stamp)
        self.s.schedule(monday(stamp) * 86400)
        while self.s.deliver_one("https://example.org", stamp):
            pass
        self.assertIn("Owner summary", self.s.alerts(self.owner)["messages"][0]["body"])
        self.assertEqual(len(self.s.alerts(self.uid)["messages"]), 1)

    def test_mock_brevo_and_telegram(self):
        from reminders import send

        link = "https://example.org/unsubscribe/sample"
        env = dict(
            MAIL_FROM="alerts@example.org",
            BREVO_API_KEY="test",
            TELEGRAM_BOT_TOKEN="test",
        )
        with patch.dict(os.environ, env), patch(
            "reminders.requests.post", return_value=Mock(status_code=201)
        ) as post:
            send(
                dict(id="one", body="Reminder", channel="email"),
                "learner@example.org",
                link,
            )
            self.assertIn(link, post.call_args.kwargs["json"]["textContent"])
            self.assertFalse(post.call_args.kwargs["allow_redirects"])
            send(dict(id="two", body="Reminder", channel="telegram"), "123456", link)
            self.assertEqual(post.call_args.kwargs["json"]["chat_id"], "123456")
            self.assertIn(link, post.call_args.kwargs["json"]["text"])

    def test_mock_smtp_and_push(self):
        from reminders import send

        env = dict(
            MAIL_FROM="alerts@example.org",
            SMTP_HOST="smtp.example.org",
            SMTP_USER="test",
            SMTP_PASSWORD="test",
            VAPID_PRIVATE_KEY="test",
            VAPID_SUBJECT="mailto:ops@example.org",
        )
        with patch.dict(os.environ, env, clear=True), patch(
            "reminders.smtplib.SMTP_SSL"
        ) as smtp, patch("pywebpush.webpush") as push:
            send(
                dict(id="one", body="Reminder", channel="email"), "a@example.org", "url"
            )
            smtp.return_value.__enter__.return_value.send_message.assert_called_once()
            dest = json.dumps(
                dict(
                    endpoint="https://fcm.googleapis.com/fcm/send/testing",
                    keys=dict(auth="a" * 20, p256dh="b" * 80),
                )
            )
            send(dict(id="two", body="Private summary", channel="push"), dest, "url")
            self.assertNotIn("Private summary", push.call_args.kwargs["data"])
            self.assertEqual(push.call_args.kwargs["requests_session"].max_redirects, 0)

    def test_removed_member_does_not_get_queued_deadline(self):
        from datetime import datetime, timezone

        rid, _ = self.room()
        stamp = now()
        due = datetime.fromtimestamp(stamp + 3600, timezone.utc).strftime(
            "%Y-%m-%dT%H:%M"
        )
        self.s.preferences(self.uid, MultiDict(dict(channel="email")))
        self.s.room_action(
            self.teacher,
            rid,
            dict(action="assign", title="Review", brief="Discuss", due=due),
        )
        self.s.schedule(stamp)
        self.s.room_action(self.teacher, rid, dict(action="block", id=self.uid))
        sender = Mock()
        self.assertTrue(self.s.deliver_one("https://example.org", stamp, sender))
        sender.assert_not_called()

    def test_search_transcript_requires_course_and_excludes_secrets(self):
        from base64 import b64encode
        body = "en\n0 3 Refraction in a prism\n4 6 пароль PRIVATE_VALUE"
        with self.s.tx(True) as t:
            t.run("INSERT INTO files VALUES(?,'transcript','text/plain',?)",
                  (self.first["id"],b64encode(body.encode()).decode()))
        url = self.lesson + "#transcript"
        def query():
            return self.post("/api/ask", question="refraction", provider="local").json["results"]
        self.assertFalse(any(item["url"]==url for item in query()))
        self.post(self.path)
        results = query()
        self.assertTrue(any(item["url"]==url for item in results))
        self.assertNotIn("PRIVATE_VALUE", str(results))
        with self.s.tx(True) as t:
            t.run("UPDATE courses SET state='draft' WHERE id=?",(self.cid,))
        self.assertFalse(any(item["url"]==url for item in query()))

    def test_assistant_shortcuts_in_six_languages(self):
        for lang, question, url in [
            ("en","My PyJudge results","/results?tab=code"),
            ("ru","Где результаты экзамена?","/results?tab=theory"),
            ("fr","Mes résultats de frappe","/results?tab=study"),
            ("es","Mis notificaciones","/notifications"),
            ("ar","النتائج","/results"),
            ("zh","我的理论考试成绩在哪里","/results?tab=theory"),
        ]:
            response = ask(self.s, self.user, dict(question=question), lang)
            self.assertEqual(response["results"][0]["url"],url)

    def test_assistant_card_and_course_scope(self):
        self.s.new_deck(
            self.peer(), dict(title="Outside"), [("isotope", "Hidden answer")]
        )
        self.s.new_deck(self.uid, dict(title="Mine"), [("isotope", "Allowed answer")])
        response = self.post("/api/ask", question="isotope")
        self.assertIn("Allowed answer", response.text)
        self.assertNotIn("Hidden answer", response.text)
        self.assertNotIn(
            self.lesson, self.post("/api/ask", question=self.first["title"]).text
        )
        self.post(self.path)
        self.assertIn(
            self.lesson, self.post("/api/ask", question=self.first["title"]).text
        )

    def test_real_quiz_and_review_feed(self):
        card = self.s.offline_data(self.uid)["cards"][0]
        self.s.rate_card(self.uid, dict(deck=card["deck"], card=card["id"], grade="4"))
        deck = self.s.new_deck(self.uid, dict(title="Units"), [("Voltage", "V")])
        aid = self.s.start_deck(self.uid, deck)
        self.s.attempt(self.uid, aid, dict(answer0="V"))
        self.assertEqual(self.s.analytics(self.uid, 7)[1]["rows"][0]["value"], "100.0%")
        self.assertEqual(
            self.s.analytics(self.owner, 7, True)[1]["rows"][1]["value"], "100.0%"
        )
