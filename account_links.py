"""One-use provider proofs. Provider email never authorizes a connection."""
from core_store import password_credentials, field
from db import Invalid, key, now


class ConnectionConflict(Invalid):
    pass


class AccountLinksMixin:
    def provider_session(self, t, uid, provider):
        t.run("""INSERT INTO provider_activity(provider,verified) VALUES(?,?)
                 ON CONFLICT(provider) DO UPDATE SET verified=excluded.verified""", (provider,now()))
        return self.open_session(t, uid)

    def sign_in_methods(self, uid):
        with self.tx() as t:
            return dict(
                recent=t.all("""SELECT event,created FROM audit WHERE actor=? AND event IN
                          ('login','login failed','lock','2FA changed','sign-in method connected',
                           'sign-in method removed','password sign-in enabled','other sessions revoked',
                           'credentials','profile updated by Owner') ORDER BY created DESC,id DESC LIMIT 10""", (uid,)),
                connected=[r["provider"] for r in t.all(
                    "SELECT provider FROM identities WHERE uid=? ORDER BY provider", (uid,))],
                has_password=bool(t.one("SELECT 1 FROM users WHERE id=? AND password<>''", (uid,))),
                sessions=t.one("SELECT count(*) AS n FROM sessions WHERE uid=? AND expires>?",
                               (uid, now()))["n"],
            )

    @staticmethod
    def actor(t, sid):
        row = t.one("SELECT uid FROM sessions WHERE id=? AND expires>?", (sid, now()))
        if not row:
            raise PermissionError()
        return row["uid"]

    def provider_login(self, provider, subject, display, sid):
        """Called only after Authlib has checked the provider response and state."""
        with self.tx(True) as t:
            t.run("DELETE FROM login_proofs WHERE expires<=?", (now(),))
            bound = self.actor(t, sid) if sid else ""
            link = t.one("SELECT uid FROM identities WHERE provider=? AND subject=?",
                         (provider, subject))
            uid = link["uid"] if link else bound
            purpose = "choose"
            if uid:
                user = t.one("SELECT * FROM users WHERE id=?", (uid,), True)
                if not user or not user["active"] or user["locked"] > now():
                    raise PermissionError()
                if bound:
                    if link and (bound != uid or user["password"]):
                        raise ConnectionConflict()
                    if not link and not user["password"]:
                        raise PermissionError()
                    purpose = "setup" if link else "link"
                else:
                    # Check again under the same user lock used for disconnection.
                    if not t.one("SELECT 1 FROM identities WHERE provider=? AND subject=? AND uid=?",
                                 (provider, subject, uid)):
                        raise PermissionError()
                    if self.check_login(t, user, None, "", True) is True:
                        return self.provider_session(t, uid, provider), None
                    purpose = "otp"
            token = key()
            t.run("INSERT INTO login_proofs VALUES(?,?,?,?,?,?,?,?)",
                  (token, provider, subject, display, purpose, uid, sid, now()+300))
            return None, token

    def pending_login(self, token, sid):
        with self.tx() as t:
            return t.one("""SELECT provider,display,purpose FROM login_proofs
                            WHERE id=? AND sid=? AND expires>?""", (token, sid, now()))

    def finish_login(self, token, sid, data):
        with self.tx(True) as t:
            proof = t.one("SELECT * FROM login_proofs WHERE id=? AND sid=? AND expires>?",
                          (token, sid, now()), True)
            if not proof:
                raise PermissionError()
            uid, purpose = proof["uid"], proof["purpose"]
            provider, subject = proof["provider"], proof["subject"]
            action = data.get("action")
            if action == "cancel":
                t.run("DELETE FROM login_proofs WHERE id=?", (token,))
                return "cancel"
            if sid and self.actor(t, sid) != uid:
                raise PermissionError()
            if purpose == "choose" and action == "new":
                uid = key()
                email, password = uid + "@sso.invalid", ""
                if any(data.get(k) for k in ("email", "password", "confirm")):
                    email, password = password_credentials(data)
                t.run("""INSERT INTO users(id,email,name,password,role)
                         VALUES(?,?,?,?,'student')""",
                      (uid, email, field(data, "name", 64), password))
                self.save_details(t, uid, data)
                t.log(uid, "register", "student")
            else:
                if action != ("link" if purpose == "choose" else purpose):
                    raise Invalid()
                if uid:
                    user = t.one("SELECT * FROM users WHERE id=?", (uid,), True)
                else:
                    email = field(data, "email", 254).casefold()
                    user = t.one("SELECT * FROM users WHERE email=?", (email,), True)
                if not user:
                    return None
                uid = user["id"]
                verified = purpose in ("otp", "setup")
                if verified and not t.one(
                    "SELECT 1 FROM identities WHERE uid=? AND provider=? AND subject=?",
                    (uid, provider, subject)
                ):
                    raise PermissionError()
                if purpose == "otp" and not user["otp"]:
                    raise PermissionError()
                if purpose == "setup" and user["password"]:
                    raise PermissionError()
                result = self.check_login(t, user, data.get("password"), data.get("code", ""),
                                          verified, True)
                if result is not True:
                    return None
                if purpose == "setup":
                    email, password = password_credentials(data)
                    t.run("UPDATE users SET email=?,password=? WHERE id=?", (email, password, uid))
                    t.log(uid, "password sign-in enabled")
            if purpose in ("choose", "link"):
                if not t.run("""INSERT INTO identities VALUES(?,?,?)
                                ON CONFLICT DO NOTHING""", (provider, subject, uid)).rowcount:
                    raise ConnectionConflict()
                t.log(uid, "sign-in method connected", provider)
            t.run("DELETE FROM login_proofs WHERE id=?", (token,))
            if purpose != "otp":
                t.run("DELETE FROM sessions WHERE uid=?", (uid,))
                t.run("DELETE FROM login_proofs WHERE uid=?", (uid,))
            return self.provider_session(t, uid, provider)

    def manage_login(self, sid, data):
        with self.tx(True) as t:
            uid = self.actor(t, sid)
            user = t.one("SELECT * FROM users WHERE id=?", (uid,), True)
            if not user["password"]:
                raise PermissionError()
            if self.check_login(t, user, data.get("password"), data.get("code", "")) is not True:
                return None
            if data.get("action") == "disconnect":
                provider = field(data, "provider", 32)
                if not t.run("DELETE FROM identities WHERE uid=? AND provider=?",
                             (uid, provider)).rowcount:
                    raise Invalid()
                t.log(uid, "sign-in method removed", provider)
            elif data.get("action") == "password":
                if user["role"] not in ("student", "instructor"):
                    raise PermissionError()
                new = data.get("new_password", "")
                if new == data.get("password"):
                    raise Invalid()
                _, password = password_credentials(dict(email=user["email"], password=new,
                                                        confirm=data.get("confirm", "")))
                t.run("UPDATE users SET password=? WHERE id=?", (password, uid))
                t.log(uid, "credentials")
            elif data.get("action") == "sessions":
                t.log(uid, "other sessions revoked")
            else:
                raise Invalid()
            t.run("DELETE FROM login_proofs WHERE uid=?", (uid,))
            t.run("DELETE FROM sessions WHERE uid=?", (uid,))
            return self.open_session(t, uid)
