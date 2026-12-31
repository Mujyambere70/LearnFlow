import re
import hashlib
import hmac
import base64
import pyotp
from cryptography.fernet import Fernet
from werkzeug.security import generate_password_hash, check_password_hash
from db import Invalid, now, key

ROLES = ("student", "instructor", "manager", "owner")


def field(data, k, size=120, optional=False):
    v = data.get(k, "").strip()
    if (not optional and not v) or len(v) > size or "\0" in v:
        raise Invalid()
    return v


def number(v, high=9999):
    if (
        not str(v).isascii()
        or not str(v).isdigit()
        or len(str(v)) > 5
        or not 1 <= int(v) <= high
    ):
        raise Invalid()
    return int(v)


def password_credentials(data):
    email = field(data, "email", 254).casefold()
    pw = data.get("password", "")
    if (not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
            or email.endswith("@sso.invalid")
            or not 12 <= len(pw) <= 256 or data.get("confirm", pw) != pw):
        raise Invalid()
    return email, generate_password_hash(pw)


class CoreMixin:
    def protect(self, secret):
        self.member_key = hmac.digest(secret.encode(), b"member-edit-v1", "sha256")
        self.quiz_key = hmac.digest(secret.encode(), b"quiz-version-v1", "sha256")
        self.fernet = Fernet(
            base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest())
        )

    def settings(self):
        with self.tx() as t:
            return t.one("SELECT * FROM settings")

    def rate(self, bucket, maximum):
        with self.tx(True) as t:
            t.run("DELETE FROM limits WHERE expires<=?", (now(),))
            return (
                t.run(
                    "INSERT INTO limits VALUES(?,1,?) ON CONFLICT(bucket) DO UPDATE SET hits=limits.hits+1 RETURNING hits",
                    (bucket, now() + 60),
                ).fetchone()["hits"]
                <= maximum
            )

    def learner_details(self, uid):
        with self.tx() as t:
            return t.one("SELECT phone,bio,avatar FROM profiles WHERE uid=?", (uid,)) or {}

    @staticmethod
    def save_details(t, uid, data):
        if "phone" not in data and "bio" not in data:
            return
        phone = field(data, "phone", 32, True)
        if phone and not re.fullmatch(r"\+?[0-9][0-9 ().-]{5,30}", phone):
            raise Invalid()
        t.run("""INSERT INTO profiles(uid,phone,bio,avatar,preference)
                 VALUES(?,?,?,'','all') ON CONFLICT(uid) DO UPDATE SET
                 phone=excluded.phone,bio=excluded.bio""",
              (uid, phone, field(data, "bio", 300, True)))

    def register(self, data, role="student"):
        name = field(data, "name", 64)
        email, password_hash = password_credentials(data)
        if role not in ROLES or role == "owner":
            raise Invalid()
        uid = key()
        with self.tx(True) as t:
            if not t.run(
                "INSERT INTO users(id,email,name,password,role) VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING",
                (uid, email, name, password_hash, role),
            ).rowcount:
                raise Invalid()
            self.save_details(t, uid, data)
            t.log(uid, "register", role)
        return uid

    def identity(self, provider, subject, name):
        # A provider subject is not proof of control of a local account with the same email.
        with self.tx(True) as t:
            row = t.one(
                "SELECT uid FROM identities WHERE provider=? AND subject=?",
                (provider, subject),
            )
            if row:
                return row["uid"]
            uid = key()
            t.run(
                "INSERT INTO users(id,email,name,password,role) VALUES(?,?,?,'','student')",
                (uid, uid + "@sso.invalid", name[:64]),
            )
            t.run("INSERT INTO identities VALUES(?,?,?)", (provider, subject, uid))
            t.log(uid, "sso", provider)
            return uid

    def authenticate(
        self, email="", password=None, code="", identity=None, challenge=False
    ):
        with self.tx(True) as t:
            u = t.one(
                (
                    "SELECT * FROM users WHERE id=?"
                    if identity
                    else "SELECT * FROM users WHERE email=?"
                ),
                (identity or email.strip().casefold(),),
                True,
            )
            ok = self.check_login(t, u, password, code, identity, challenge)
            return self.open_session(t, u["id"]) if ok is True else ok

    def check_login(self, t, u, password, code, identity=False, challenge=False):
        if not u or not u["active"] or u["locked"] > now():
            return None
        ok = bool(
            identity
            or (
                u["password"]
                and check_password_hash(u["password"], (password or "")[:257])
            )
        )
        reset = t.one("SELECT expires FROM password_resets WHERE uid=?", (u["id"],))
        if reset and (reset["expires"] <= now() or challenge and not identity):
            return None
        step = now() // 30
        if ok and u["otp"]:
            if identity and not challenge:
                return "challenge"
            otp = pyotp.TOTP(self.fernet.decrypt(u["otp"]).decode())
            ok = (
                step > u["last_step"]
                and len(code) == 6 and code.isascii()
                and otp.verify(code, for_time=step * 30)
            )
        if not ok:
            count = u["failed"] + 1
            t.run(
                "UPDATE users SET failed=?,locked=? WHERE id=?",
                (count % 5, now() + 900 if count >= 5 else 0, u["id"]),
            )
            t.log(u["id"], "lock" if count >= 5 else "login failed")
            return None
        t.run(
            "UPDATE users SET failed=0,locked=0,last_step=? WHERE id=?",
            (step if u["otp"] else 0, u["id"]),
        )
        return True

    @staticmethod
    def open_session(t, uid):
        sid = key()
        t.run("DELETE FROM sessions WHERE expires<=?", (now(),))
        reset = t.one("SELECT expires FROM password_resets WHERE uid=?", (uid,))
        expiry = now() + 3600
        if reset:
            expiry = min(expiry, reset["expires"])
        t.run("INSERT INTO sessions VALUES(?,?,?)", (sid, uid, expiry))
        t.log(uid, "login")
        return sid

    def current(self, sid):
        with self.tx() as t:
            return t.one(
                """SELECT u.id,u.email,u.name,u.role,
                   EXISTS(SELECT 1 FROM password_resets p WHERE p.uid=u.id) reset_required,
                   CASE WHEN u.otp='' THEN 0 ELSE 1 END AS secured,
                   EXISTS(SELECT 1 FROM outbox o WHERE o.uid=u.id AND o.channel='inapp'
                          AND o.state='sent' AND o.seen=0
                          AND (u.role='owner' OR substr(o.event,1,6)<>'owner:')) AS unread
                   FROM sessions s JOIN users u ON u.id=s.uid
                   WHERE s.id=? AND s.expires>? AND u.active=1""",
                (sid, now()),
            )

    def logout(self, sid):
        with self.tx(True) as t:
            t.run("DELETE FROM sessions WHERE id=?", (sid,))

    def profile(self, u, data, seed):
        with self.tx(True) as t:
            if data.get("action") == "otp":
                old = t.one(
                    "SELECT otp,last_step FROM users WHERE id=?", (u["id"],), True
                )
                secret = (
                    self.fernet.decrypt(old["otp"]).decode() if old["otp"] else seed
                )
                code = data.get("code", "")
                if (
                    not secret
                    or now() // 30 <= old["last_step"]
                    or not code.isascii()
                    or not pyotp.TOTP(secret).verify(code)
                ):
                    raise Invalid()
                t.run(
                    "UPDATE users SET otp=?,last_step=? WHERE id=?",
                    (
                        (
                            ""
                            if old["otp"]
                            else self.fernet.encrypt(secret.encode()).decode()
                        ),
                        now() // 30,
                        u["id"],
                    ),
                )
                t.run("DELETE FROM sessions WHERE uid=?", (u["id"],))
                t.log(u["id"], "2FA changed")
            else:
                t.run(
                    "UPDATE users SET name=? WHERE id=?",
                    (field(data, "name", 64), u["id"]),
                )
                self.save_details(t, u["id"], data)
                t.log(u["id"], "profile")
