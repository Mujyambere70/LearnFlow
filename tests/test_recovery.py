import os
import re
from unittest.mock import patch, Mock
from werkzeug.datastructures import MultiDict

from db import Invalid, now
from lms_views import transcript, CLIPS
from test_phase1 import PlatformCase


class Recovery(PlatformCase):
    def setUp(self):
        super().setUp()
        self.uid = self.login()["id"]
        with self.s.tx() as t:
            self.owner = t.one("SELECT id FROM users WHERE role='owner'")["id"]

    def queue(self):
        with self.s.tx(True) as t:
            t.run("INSERT INTO study_reviews VALUES(?,?,?,?,?,?)",
                  (self.uid, "test", now(), 1, 1, 250))
        self.s.schedule()

    def test_restore_keeps_evidence_and_respects_revocation(self):
        self.post(self.path)
        self.post(self.lesson, answer="75")
        self.s.save_portfolio(self.uid, dict(action="save", headline="Test"))
        self.s.save_portfolio(self.uid, dict(action="publish"))
        link = "/p/" + self.s.portfolio(self.uid)["public_id"]
        self.assertEqual(self.c.get(link).status_code, 200)
        self.s.preferences(self.uid, MultiDict({"channel":"email"}))
        self.queue()
        blob = self.s.backup(self.owner)
        self.s.save_portfolio(self.uid, dict(action="revoke"))
        with self.s.tx(True) as t:
            t.run("DELETE FROM lesson_checks")
        self.s.restore(self.owner, blob)
        self.s.schedule()
        sender = Mock()
        self.assertFalse(self.s.deliver_one("https://example.org", sender=sender))
        sender.assert_not_called()
        self.assertEqual(self.c.get(link).status_code, 404)
        self.assertEqual(self.c.get("/profile").status_code, 302)
        with self.s.tx() as t:
            self.assertEqual(t.one("SELECT method FROM lesson_checks WHERE uid=? AND lid=?",
                                   (self.uid, self.first["id"]))["method"], "question")
            self.assertEqual(t.one("SELECT state FROM outbox WHERE uid=?", (self.uid,))["state"], "cancelled")

    @patch.dict(os.environ, TELEGRAM_BOT_TOKEN="mock")
    @patch("reminders.post")
    def test_telegram_challenge_bound_to_user_and_destination(self, post):
        chat = "1234567"
        self.assertEqual(self.post("/notifications", action="chat_code", chat=chat).status_code,303)
        code = re.search(r"[0-9]{8}", post.call_args.args[1]["text"])[0]
        data = MultiDict(dict(channel="telegram", chat=chat, chat_code=code))
        with self.assertRaises(Invalid):
            self.s.preferences(self.owner, data)
        with self.assertRaises(Invalid):
            self.s.preferences(self.uid, MultiDict(dict(channel="telegram", chat="111111", chat_code=code)))
        with patch("reminders.now", return_value=now()+301), self.assertRaises(Invalid):
            self.s.preferences(self.uid, data)
        self.s.preferences(self.uid, data)
        with self.assertRaises(Invalid):
            self.s.preferences(self.uid, data)
        self.queue()
        sender = Mock()
        self.s.deliver_one("https://example.org", sender=sender)
        self.assertEqual(sender.call_args.args[1],chat)

    def test_no_synthetic_email_destination(self):
        uid = self.s.identity("Example","42","Reader")
        with self.assertRaises(Invalid):
            self.s.preferences(uid, MultiDict({"channel":"email"}))

    def test_transcripts_and_lesson_access(self):
        self.assertFalse(transcript("../db"))
        for clip in CLIPS:
            self.assertGreater(len(transcript(clip)),150)
            self.assertNotIn("-->",transcript(clip))
        with self.s.tx(True) as t:
            t.run("UPDATE lessons SET video='clip:variables' WHERE id=?",(self.first["id"],))
        self.assertEqual(self.c.get(self.lesson).status_code,403)
        self.post(self.path)
        self.assertIn(transcript("variables")[:40],self.c.get(self.lesson).text)
