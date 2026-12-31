"""Durable delivery. A lease is a fencing token, not a held network transaction."""

import json
from datetime import datetime, timezone
import secrets
import hashlib
import os
import re
import smtplib
import ssl
from email.message import EmailMessage
from urllib.parse import urlsplit
import requests
from db import Invalid, Missing, key, now
from cohorts import monday
from planner import ACTIVE_REVIEWS
from insights import admin_metrics

PLANNER_INSERT = """INSERT INTO outbox(id,uid,channel,event,body,state,attempts,available,created)
                SELECT ? || CAST(row_number() OVER () AS TEXT),p.uid,'inapp',?,?,
                       'sent',1,?,?
                FROM planner_alerts p JOIN users u ON u.id=p.uid
                WHERE u.role='student' AND u.active=1 AND (
                    EXISTS (SELECT 1 FROM active_reviews r WHERE r.uid=p.uid AND r.day=?)
                    OR EXISTS (SELECT 1 FROM personal_tasks a WHERE a.uid=p.uid AND a.day=?
                            AND a.completed IS NULL)
                    OR EXISTS (SELECT 1 FROM deadlines d JOIN lessons l ON l.id=d.lid
                        JOIN modules m ON m.id=l.mid JOIN courses c ON c.id=m.cid
                        JOIN enrollments e ON e.cid=c.id
                        WHERE e.uid=p.uid AND c.state='published' AND d.day=?
                        AND NOT EXISTS (SELECT 1 FROM completions x WHERE x.uid=p.uid AND x.lid=l.id)))
                ON CONFLICT DO NOTHING"""

PLANNER_ALERT_SQL = "WITH " + ACTIVE_REVIEWS + " " + PLANNER_INSERT

DELAYS = (60, 300, 1800, 7200)
CHANNELS = ("inapp", "email", "telegram", "push")


def configured_channels(push=None):
    configured = {"inapp"}
    if os.getenv("MAIL_FROM") and (os.getenv("BREVO_API_KEY") or all(
        os.getenv(k) for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD")
    )):
        configured.add("email")
    if os.getenv("TELEGRAM_BOT_TOKEN"):
        configured.add("telegram")
    if push or all(os.getenv(k) for k in ("VAPID_PUBLIC_KEY", "VAPID_PRIVATE_KEY", "VAPID_SUBJECT")):
        configured.add("push")
    return configured


def push_payload(raw):
    try:
        data = json.loads(raw)
        url = data["endpoint"]
        parts = urlsplit(url)
        if (
            not re.fullmatch(
                r"https://(?:fcm\.googleapis\.com|updates\.push\.services\.mozilla\.com|web\.push\.apple\.com)/[a-zA-Z0-9._:/%?=&+-]+",
                url,
            )
            or len(url) > 2500
            or parts.fragment
        ):
            raise Invalid()
        keys = {k: data["keys"][k] for k in ("auth", "p256dh")}
        if not all(
            re.fullmatch(r"[a-zA-Z0-9_-]{16,160}={0,2}", v) for v in keys.values()
        ):
            raise Invalid()
        return json.dumps(dict(endpoint=url, keys=keys))
    except (ValueError, AttributeError, TypeError, KeyError, RecursionError):
        raise Invalid() from None


class Reminders:
    push = None

    def setup_push(self, origin):
        # Never replace operator-managed credentials or mix partial settings.
        if not origin.startswith("https://") or any(os.getenv(k) for k in (
                "VAPID_PUBLIC_KEY","VAPID_PRIVATE_KEY","VAPID_SUBJECT")):
            return
        from py_vapid import Vapid
        from cryptography.fernet import InvalidToken
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        from base64 import urlsafe_b64encode
        with self.tx(True) as t:
            row = t.one("SELECT protected_key FROM push_identity WHERE id=1")
            if not row:
                pair = Vapid()
                pair.generate_keys()
                t.run("""INSERT INTO push_identity(id,protected_key) VALUES(1,?)
                         ON CONFLICT DO NOTHING""", (self.fernet.encrypt(pair.private_pem()).decode(),))
                row = t.one("SELECT protected_key FROM push_identity WHERE id=1")
        try:
            pair = Vapid.from_pem(self.fernet.decrypt(row["protected_key"]))
        except InvalidToken:
            # Keep the application available after a misconfigured key rotation.
            # Do not silently replace the key associated with existing subscriptions.
            return
        public = pair.public_key.public_bytes(Encoding.X962,PublicFormat.UncompressedPoint)
        self.push = dict(public=urlsafe_b64encode(public).decode().rstrip("="), private=pair, subject=origin)

    def push_check(self, uid, code=None):
        # A browser must read the one-time number from the external notification.
        bucket = "push-send:" if code is None else "push-confirm:"
        if not self.rate(bucket+uid, 1 if code is None else 5):
            raise Invalid()
        with self.tx(True) as t:
            pref = t.one("""SELECT p.token,p.destination FROM preferences p JOIN users u ON u.id=p.uid
                          WHERE p.uid=? AND p.channel='push' AND u.active=1""", (uid,), True)
            if not pref:
                raise Invalid()
            token = pref["token"]
            if code is not None:
                check = t.one("""SELECT proof FROM push_checks WHERE token=?
                                 AND confirmed=0 AND expires>?""", (token,now()), True)
                if not check or not secrets.compare_digest(
                        self.fernet.decrypt(check["proof"]),code.strip().encode()):
                    return False
                t.run("UPDATE push_checks SET proof='',confirmed=? WHERE token=?", (now(),token))
                return True
            number = str(10000000 + secrets.randbelow(90000000))
            proof = self.fernet.encrypt(number.encode()).decode()
            t.run("""INSERT INTO push_checks(token,proof,expires,confirmed) VALUES(?,?,?,0)
                     ON CONFLICT(token) DO UPDATE SET proof=excluded.proof,
                     expires=excluded.expires,confirmed=0""",
                  (token, proof, now()+600))
        try:
            send(dict(id=key(),channel="push",body="",check=number),
                 self.fernet.decrypt(pref["destination"]).decode(), "", self.push)
        except Exception:
            with self.tx(True) as t:
                t.run("DELETE FROM push_checks WHERE token=? AND proof=?", (token, proof))
            return False
        return True

    def push_status(self, uid):
        with self.tx() as t:
            return t.one("""SELECT c.confirmed,c.expires FROM push_checks c
                         JOIN preferences p ON p.token=c.token WHERE p.uid=? AND p.channel='push'
                         AND (c.confirmed>0 OR c.expires>?)""", (uid,now()))

    def request_chat_code(self, uid, chat):
        chat = chat.strip()
        token = os.getenv("TELEGRAM_BOT_TOKEN")
        if not token or not re.fullmatch("[1-9][0-9]{3,15}", chat):
            raise Invalid()
        bucket = hashlib.sha256(chat.encode()).hexdigest()
        if not self.rate("tg.user." + uid, 2) or not self.rate("tg.chat." + bucket, 1):
            raise Invalid()
        code = str(10000000 + secrets.randbelow(90000000))
        proof = self.fernet.encrypt((chat + ":" + code).encode()).decode()
        try:
            post("https://api.telegram.org/bot" + token + "/sendMessage",
                 dict(chat_id=chat, text="LearnFlow verification code: " + code +
                      ". Expires in five minutes. Do not share it."))
        except (requests.RequestException, RuntimeError):
            raise Invalid() from None
        with self.tx(True) as t:
            t.run("DELETE FROM telegram_challenges WHERE expires<=?", (now(),))
            t.run("""INSERT INTO telegram_challenges VALUES(?,?,?)
                     ON CONFLICT(uid) DO UPDATE SET proof=excluded.proof,expires=excluded.expires""",
                  (uid, proof, now() + 300))

    def preferences(self, uid, d, *, available=None):
        if "telegram" in d.getlist("channel") and d.get("chat", "").strip():
            if not self.rate("tg.verify." + uid, 5):
                raise Invalid()
        with self.tx(True) as t:
            user = t.one(
                "SELECT email,role FROM users WHERE id=? AND active=1", (uid,), True
            )
            if not user:
                raise PermissionError()
            selected = set(d.getlist("channel"))
            if not selected <= set(CHANNELS):
                raise Invalid()
            if available is not None:
                existing = {r["channel"] for r in t.all(
                    "SELECT channel FROM preferences WHERE uid=?", (uid,))}
                if selected - existing - available:
                    raise Invalid()
            for channel in CHANNELS:
                old = t.one(
                    "SELECT destination FROM preferences WHERE uid=? AND channel=?",
                    (uid, channel),
                )
                if channel not in selected:
                    t.run(
                        "DELETE FROM preferences WHERE uid=? AND channel=?",
                        (uid, channel),
                    )
                    cancel(t, uid, channel)
                    continue
                if available is not None and channel not in available:
                    continue
                destination = ""
                if channel == "telegram":
                    destination = d.get("chat", "").strip()
                    if not destination and old and self.fernet.decrypt(
                        old["destination"]).startswith(b"verified:"):
                        continue
                    challenge = t.one("SELECT proof FROM telegram_challenges WHERE uid=? AND expires>?",
                                      (uid, now()), True)
                    candidate = (destination + ":" + d.get("chat_code", "").strip()).encode()
                    if not challenge or not secrets.compare_digest(
                            self.fernet.decrypt(challenge["proof"]), candidate):
                        raise Invalid()
                    t.run("DELETE FROM telegram_challenges WHERE uid=?", (uid,))
                    destination = "verified:" + destination
                if channel == "push":
                    if not d.get("subscription") and old:
                        continue
                    destination = push_payload(d.get("subscription"))
                if channel == "email":
                    destination = user["email"]
                    if destination.endswith("@sso.invalid"):
                        raise Invalid()
                if (
                    old
                    and self.fernet.decrypt(old["destination"]).decode() == destination
                ):
                    continue
                cancel(t, uid, channel)
                if channel == "push" and old:
                    t.run("""DELETE FROM push_checks WHERE token IN
                             (SELECT token FROM preferences WHERE uid=? AND channel='push')""",(uid,))
                t.run(
                    """INSERT INTO preferences VALUES(?,?,?,?) ON CONFLICT(uid,channel)
                  DO UPDATE SET destination=excluded.destination,token=excluded.token""",
                    (
                        uid,
                        channel,
                        self.fernet.encrypt(destination.encode()).decode(),
                        key(),
                    ),
                )
            if "inapp" in selected and user["role"] == "student" and d.get("planner") == "1":
                t.run("""INSERT INTO planner_alerts(uid,channel) VALUES(?,'inapp')
                         ON CONFLICT DO NOTHING""", (uid,))
            elif "planner_form" in d or user["role"] != "student":
                t.run("DELETE FROM planner_alerts WHERE uid=?", (uid,))
            t.log(uid, "notification preferences")

    def unsubscribe(self, token):
        with self.tx(True) as t:
            r = t.one(
                "SELECT uid,channel FROM preferences WHERE token=?", (token,), True
            )
            if r:
                t.run("DELETE FROM preferences WHERE token=?", (token,))
                cancel(t, r["uid"], r["channel"])

    def mark_alert(self, uid, message_id, *, seen=True):
        if not message_id or len(message_id) > 64 or "\x00" in message_id:
            raise Invalid()
        with self.tx(True) as t:
            if not t.run("""UPDATE outbox SET seen=? WHERE uid=? AND id=? AND state='sent'
                         AND channel='inapp' AND (substr(event,1,6)<>'owner:' OR EXISTS
                         (SELECT 1 FROM users WHERE id=? AND role='owner' AND active=1))""",
                         (int(seen), uid, message_id, uid)).rowcount:
                raise Missing()

    def alerts(self, uid, page=0, unread=False, history=0):
        with self.tx() as t:
            # A former Owner loses access to previous private summaries too.
            inbox = """SELECT o.id,o.created,o.seen,o.body,o.event
                FROM outbox o JOIN users u ON u.id=o.uid
                WHERE o.uid=? AND u.active=1 AND o.state='sent' AND o.channel='inapp'
                AND (u.role='owner' OR substr(o.event,1,6)<>'owner:')
                AND (?=0 OR o.seen=0) ORDER BY o.created DESC,o.id DESC LIMIT 21 OFFSET ?"""
            rows = t.all(inbox, (uid, int(unread), page*20))
            if unread and page and not rows:
                # Marking the last unread message on a page can empty it.
                page = 0
                rows = t.all(inbox, (uid, 1, 0))
            deliveries = t.all("""SELECT o.channel,o.state,o.attempts,o.created,o.available
                FROM outbox o JOIN users u ON u.id=o.uid
                WHERE o.uid=? AND u.active=1 AND o.channel<>'inapp'
                AND (u.role='owner' OR substr(o.event,1,6)<>'owner:')
                AND o.state IN ('sent','pending','sending','dead')
                ORDER BY o.created DESC,o.id DESC LIMIT 11 OFFSET ?""", (uid, history*10))
            enabled = {r["channel"] for r in t.all(
                "SELECT channel FROM preferences WHERE uid=?", (uid,))}
            planner = bool(t.one("SELECT 1 FROM planner_alerts WHERE uid=?", (uid,)))
            # Show live counts when scheduled delivery falls behind. Reading the
            # inbox never enqueues or sends messages.
            fallback = None
            stamp = now()
            if enabled and not t.one(
                "SELECT 1 FROM reminder_status WHERE id=1 AND completed>=?", (stamp-7200,)
            ):
                fallback = t.one("""SELECT
                    (SELECT count(*) FROM study_reviews WHERE uid=? AND due<=?) cards,
                    (SELECT count(*) FROM tasks a JOIN members m ON m.room=a.room
                     JOIN rooms r ON r.id=m.room WHERE m.uid=? AND m.blocked=0
                     AND r.host<>m.uid AND a.due>? AND a.due<=?
                     AND NOT EXISTS (SELECT 1 FROM work w WHERE w.task=a.id AND w.uid=m.uid)) tasks""",
                    (uid, stamp, uid, stamp, stamp+86400))
            return dict(
                enabled=enabled, fallback=fallback, planner=planner,
                messages=rows[:20], page=page, more=len(rows)>20, unread_only=unread,
                deliveries=deliveries[:10], history=history, more_history=len(deliveries)>10,
                failed=t.all("""SELECT o.id,o.channel,o.created FROM outbox o
                    JOIN users u ON u.id=o.uid WHERE o.uid=? AND o.state='dead' AND u.active=1
                    AND (u.role='owner' OR substr(o.event,1,6)<>'owner:')
                    ORDER BY o.created DESC LIMIT 20""", (uid,)),
            )

    def schedule(self, stamp=None):
        stamp = now() if stamp is None else stamp
        day = stamp // 86400
        with self.tx(True) as t:
            # A private inbox entry needs no lease or external transport. Keep titles
            # and identifiers out of the message, even for users with email enabled.
            today = datetime.fromtimestamp(stamp, timezone.utc).date().isoformat()
            t.run(PLANNER_ALERT_SQL, (key(), "planner:"+today, "Study planner", stamp, stamp,
                                     today, today, today))
            # One insert per event family, independent of the number of recipients.
            # A random batch prefix keeps external message IDs free of account IDs.
            t.run("""INSERT INTO outbox(id,uid,channel,event,body,state,attempts,available,created)
                SELECT ? || CAST(row_number() OVER () AS TEXT), p.uid,p.channel,?,
                       CAST(r.n AS TEXT) || ' flashcards are due for review.','pending',0,?,?
                FROM (SELECT uid,count(*) n FROM study_reviews WHERE due<=? GROUP BY uid) r
                JOIN preferences p ON p.uid=r.uid JOIN users u ON u.id=p.uid
                WHERE u.active=1 ON CONFLICT DO NOTHING""",
                (key(), "cards:" + str(day), stamp, stamp, stamp))
            t.run("""INSERT INTO outbox(id,uid,channel,event,body,state,attempts,available,created)
                SELECT ? || CAST(row_number() OVER () AS TEXT),p.uid,p.channel,
                       'task:' || a.id || CASE WHEN x.task IS NULL THEN '' ELSE ':' || CAST(a.due AS TEXT) END,
                       'A cohort assignment is due within 24 hours. Open Cohorts for details.',
                       'pending',0,?,?
                FROM tasks a JOIN members m ON m.room=a.room JOIN preferences p ON p.uid=m.uid
                LEFT JOIN task_extensions x ON x.task=a.id
                JOIN users u ON u.id=p.uid
                JOIN rooms r ON r.id=m.room
                WHERE u.active=1 AND m.blocked=0 AND a.due>? AND a.due<=? AND r.host<>m.uid
                AND NOT EXISTS (SELECT 1 FROM work w WHERE w.task=a.id AND w.uid=m.uid)
                ON CONFLICT DO NOTHING""", (key(), stamp, stamp, stamp, stamp + 86400))
            week = monday(stamp)
            event = "owner:" + str(week)
            if t.one("""SELECT 1 FROM preferences p JOIN users u ON u.id=p.uid
                    WHERE u.active=1 AND u.role='owner' AND NOT EXISTS
                    (SELECT 1 FROM outbox o WHERE o.uid=p.uid AND o.channel=p.channel AND o.event=?)""",
                     (event,)):
                summary = admin_metrics(t, week * 86400 - 1, 7)
                body = "Weekly Owner summary · " + ", ".join(
                    r["label"] + " " + r["value"]
                    for c in summary[:2]
                    for r in c["rows"]
                )
                t.run("""INSERT INTO outbox(id,uid,channel,event,body,state,attempts,available,created)
                    SELECT ? || CAST(row_number() OVER () AS TEXT),p.uid,p.channel,?,?,
                           'pending',0,?,? FROM preferences p JOIN users u ON u.id=p.uid
                    WHERE u.active=1 AND u.role='owner' ON CONFLICT DO NOTHING""",
                    (key(), event, body, stamp, stamp))

    def claim(self, stamp):
        with self.tx(True) as t:
            sql = """SELECT id FROM outbox WHERE state IN ('pending','sending') AND available<=?
                ORDER BY available,id LIMIT 1"""
            if self.pg:
                sql += " FOR UPDATE SKIP LOCKED"
            row = t.one(sql, (stamp,))
            if not row:
                return None
            return t.one(
                """UPDATE outbox SET state='sending',lease=?,available=? WHERE id=? RETURNING *""",
                (key(), stamp + 180, row["id"]),
            )

    def deliver_one(self, origin, stamp=None, sender=None):
        stamp = now() if stamp is None else stamp
        job = self.claim(stamp)
        if not job:
            return False
        with self.tx() as t:
            pref = t.one(
                """SELECT p.*,u.email,u.role FROM preferences p JOIN users u ON u.id=p.uid
                JOIN outbox o ON o.uid=p.uid AND o.channel=p.channel WHERE o.lease=? AND o.id=? AND u.active=1""",
                (job["lease"], job["id"]),
            )
            if pref and job["event"].startswith("cards:"):
                due = t.one("SELECT count(*) n FROM study_reviews WHERE uid=? AND due<=?",
                            (job["uid"], stamp))["n"]
                if not due or stamp - job["created"] >= 86400:
                    pref = None
                else:
                    job["body"] = f"{due} flashcards are due for review."
            if pref and job["event"].startswith("owner:") and pref["role"] != "owner":
                pref = None
            if (
                pref
                and job["event"].startswith("task:")
                and not t.one(
                    """SELECT 1 FROM tasks a JOIN members m ON m.room=a.room
                JOIN rooms r ON r.id=m.room
                LEFT JOIN task_extensions x ON x.task=a.id
                WHERE a.id=? AND m.uid=? AND m.blocked=0 AND a.due>? AND a.due<=? AND r.host<>m.uid
                AND ?='task:' || a.id || CASE WHEN x.task IS NULL THEN '' ELSE ':' || CAST(a.due AS TEXT) END
                AND NOT EXISTS (SELECT 1 FROM work w WHERE w.task=a.id AND w.uid=m.uid)""",
                    (job["event"][5:].split(":",1)[0], job["uid"], stamp, stamp + 86400, job["event"]),
                )
            ):
                pref = None
        state = "cancelled"
        available = stamp
        attempt = job["attempts"] + 1
        if pref:
            try:
                dest = self.fernet.decrypt(pref["destination"]).decode()
                if job["channel"] == "telegram":
                    dest = dest.removeprefix("verified:") if dest.startswith("verified:") else ""
                if job["channel"] == "inapp" or (dest and (job["channel"] != "email" or dest == pref["email"])):
                    if job["channel"] != "inapp":
                        link = origin.rstrip("/") + "/unsubscribe/" + pref["token"]
                        if sender:
                            sender(job, dest, link)
                        else:
                            send(job, dest, link, self.push)
                    state = "sent"
            except Exception:
                # Do not log exceptions that may contain chat IDs, push URLs or provider keys.
                state = "dead"
                if attempt <= len(DELAYS):
                    available = stamp + DELAYS[attempt - 1]
                    state = "pending"
        with self.tx(True) as t:
            t.run(
                """UPDATE outbox SET attempts=?,available=?,state=?,body=?,lease=NULL WHERE id=? AND lease=?""",
                (attempt, available, state, job["body"], job["id"], job["lease"]),
            )
        return True


def cancel(t, uid, channel):
    t.run(
        """UPDATE outbox SET state='cancelled',lease=NULL WHERE uid=? AND channel=? AND state IN ('pending','sending')""",
        (uid, channel),
    )


def post(url, body, headers=None):
    r = requests.post(
        url, json=body, headers=headers, timeout=(3, 10), allow_redirects=False
    )
    if not 200 <= r.status_code < 300:
        raise RuntimeError("Delivery rejected")


def send(job, dest, unsubscribe, push=None):
    text = job["body"] + "\n\nManage this channel or unsubscribe\n" + unsubscribe
    if job["channel"] == "telegram":
        post(
            "https://api.telegram.org/bot"
            + os.environ["TELEGRAM_BOT_TOKEN"]
            + "/sendMessage",
            dict(chat_id=dest, text=text, disable_web_page_preview=True),
        )
    elif job["channel"] == "email":
        sender = os.environ["MAIL_FROM"]
        if os.getenv("BREVO_API_KEY"):
            post(
                "https://api.brevo.com/v3/smtp/email",
                dict(
                    sender={"email": sender},
                    to=[{"email": dest}],
                    subject="LearnFlow reminder",
                    textContent=text,
                    headers={"X-LearnFlow-Event": job["id"]},
                ),
                {"api-key": os.environ["BREVO_API_KEY"]},
            )
        else:
            msg = EmailMessage()
            msg["From"], msg["To"], msg["Subject"] = sender, dest, "LearnFlow reminder"
            msg["Message-ID"] = "<" + job["id"] + "@" + sender.split("@")[-1] + ">"
            msg.set_content(text)
            with smtplib.SMTP_SSL(
                os.environ["SMTP_HOST"],
                int(os.getenv("SMTP_PORT", "465")),
                context=ssl.create_default_context(),
                timeout=10,
            ) as smtp:
                smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
                smtp.send_message(msg)
    elif job["channel"] == "push":
        from pywebpush import webpush

        with requests.Session() as session:
            session.max_redirects = 0
            webpush(
                subscription_info=json.loads(push_payload(dest)),
                data=json.dumps(
                    dict(body="You have a new LearnFlow reminder.", id=job["id"], check=job.get("check"))
                ),
                vapid_private_key=push["private"] if push else os.environ["VAPID_PRIVATE_KEY"],
                vapid_claims={"sub": push["subject"] if push else os.environ["VAPID_SUBJECT"]},
                timeout=10,
                ttl=600 if job.get("check") else 3600,
                requests_session=session,
            )
    else:
        raise Invalid()
