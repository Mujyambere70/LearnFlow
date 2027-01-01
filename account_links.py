"""One-use provider proofs. Provider email never authorizes a connection."""
from core_store import password_credentials, field
from db import Invalid, key, now
from werkzeug.security import check_password_hash


class ActivationRequired(Invalid):
    pass


class ConnectionConflict(Invalid):
    pass


def require_method(t, uid, provider):
    if t.one("SELECT 1 FROM provider_blocks WHERE uid=? AND provider=?", (uid,provider)):
        raise PermissionError()


def linked_account(t, uid, provider, subject):
    return t.one("""SELECT 1 FROM identities WHERE uid=? AND provider=? AND subject=?
                 UNION ALL SELECT 1 FROM owner_routes r JOIN users u ON u.id=r.owner_id
                 WHERE r.owner_id=? AND r.provider=? AND r.subject=? AND u.role='owner'""",
                 (uid,provider,subject,uid,provider,subject))


def owner_candidate(t, provider, subject, bound, verified_email):
    # A provider-only student must keep access to their work. A matching address
    # only offers the choice. Owner credentials are still required to save it.
    if not (bound or verified_email):
        return None
    return t.one("""SELECT o.id FROM identities i JOIN users s ON s.id=i.uid
                    JOIN users o ON o.role='owner' AND o.active=1 AND o.password<>''
                    WHERE i.provider=? AND i.subject=? AND s.role='student'
                    AND s.active=1 AND s.password='' AND s.otp='' AND s.locked<=?
                    AND ((?<>'' AND o.id=?) OR (?='' AND o.email=?))
                    AND NOT EXISTS (SELECT 1 FROM identities x WHERE x.uid=o.id AND x.provider=i.provider)
                    AND NOT EXISTS (SELECT 1 FROM owner_routes r WHERE r.provider=i.provider
                                    AND (r.owner_id=o.id OR r.subject=i.subject))""",
                    (provider,subject,now(),bound,bound,bound,verified_email))


class AccountLinksMixin:
    def activate_password(self, data):
        """Complete first sign-in and password replacement in one transaction."""
        email = field(data, "email", 254).casefold()
        with self.tx(True) as t:
            user = t.one("SELECT * FROM users WHERE email=?", (email,), True)
            if not user or not t.one("SELECT 1 FROM password_resets WHERE uid=?", (user["id"],)):
                return None
            result = self.check_login(t, user, data.get("password"), data.get("code",""), prompt=True)
            if result is not True:
                return None
            return self._complete_reset(t,user,data)

    def replace_temporary(self, sid, data):
        with self.tx(True) as t:
            uid = self.actor(t,sid)
            user = t.one("SELECT id,email,password,active FROM users WHERE id=?", (uid,),True)
            if not user or not user["active"] or self.actor(t,sid)!=uid:
                raise PermissionError()
            current = data.get("password","")
            if len(current)>256 or not check_password_hash(user["password"],current):
                raise Invalid()
            return self._complete_reset(t,user,data)

    def _complete_reset(self, t, user, data):
        uid = user["id"]
        new = data.get("new_password","")
        if new == data.get("password"):
            raise Invalid()
        _, hashed = password_credentials(dict(email=user["email"], password=new,
                                              confirm=data.get("confirm","")))
        if not t.run("DELETE FROM password_resets WHERE uid=? AND expires>?", (uid,now())).rowcount:
            raise Invalid()
        t.run("UPDATE users SET password=? WHERE id=?", (hashed,uid))
        t.run("DELETE FROM login_help WHERE uid=?", (uid,))
        t.run("DELETE FROM login_proofs WHERE uid=?", (uid,))
        t.run("DELETE FROM sessions WHERE uid=?", (uid,))
        t.log(uid, "credentials")
        return self.open_session(t,uid)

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
                           'credentials','profile updated by Owner','sign-in updated by Owner',
                           'account disabled by Owner','account enabled by Owner') ORDER BY created DESC,id DESC LIMIT 10""", (uid,)),
                connected=[r["provider"] for r in t.all(
                    """SELECT provider FROM identities WHERE uid=? UNION
                       SELECT provider FROM owner_routes WHERE owner_id=? ORDER BY provider""", (uid,uid))],
                blocked=[r["provider"] for r in t.all(
                    "SELECT provider FROM provider_blocks WHERE uid=?", (uid,))],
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

    def provider_login(self, provider, subject, display, sid, verified_email="", original=False):
        """Called only after Authlib has checked the provider response and state."""
        with self.tx(True) as t:
            t.run("DELETE FROM login_proofs WHERE expires<=?", (now(),))
            bound = self.actor(t, sid) if sid else ""
            link = t.one("SELECT uid FROM identities WHERE provider=? AND subject=?",
                         (provider, subject))
            route = None
            candidate = None
            if bound:
                require_method(t,bound,provider)
            if link:
                require_method(t,link["uid"],provider)
            if original and (not link or not t.one("SELECT 1 FROM users WHERE id=? AND role='student'", (link["uid"],))):
                raise ConnectionConflict()
            if link and not original and bound != link["uid"]:
                route = t.one("""SELECT r.owner_id FROM owner_routes r JOIN users u ON u.id=r.owner_id
                                 WHERE provider=? AND subject=? AND u.role='owner'""", (provider,subject))
                if not route:
                    candidate = owner_candidate(t,provider,subject,bound,verified_email)
            uid = route["owner_id"] if route else link["uid"] if link else bound
            purpose = "choose"
            if not uid and verified_email:
                # A verified address can guide the user but cannot authenticate
                # them or attach a provider to an account awaiting activation.
                if t.one("""SELECT 1 FROM users u JOIN password_resets p ON p.uid=u.id
                            WHERE u.email=? AND u.active=1""", (verified_email,)):
                    raise ActivationRequired()
                match = t.one("""SELECT id FROM users WHERE role='owner' AND email=?
                                 AND active=1 AND password<>''""",(verified_email,))
                if match:
                    uid, purpose = match["id"], "owner_confirm"
            if candidate:
                uid, purpose = candidate["id"], "owner_link"
            elif uid and purpose!="owner_confirm":
                user = t.one("SELECT * FROM users WHERE id=?", (uid,), True)
                require_method(t,uid,provider)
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
                    if not linked_account(t,uid,provider,subject):
                        raise PermissionError()
                    result = self.check_login(t, user, None, "", True)
                    if result is True:
                        return self.provider_session(t, uid, provider), None
                    if result != "challenge":
                        raise PermissionError()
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
            if purpose == "owner_link":
                owner = t.one("SELECT * FROM users WHERE id=? AND role='owner' AND active=1",
                              (uid,),True)
                if not owner or not owner_candidate(t,provider,subject,uid,""):
                    raise ConnectionConflict()
                source = t.one("SELECT uid FROM identities WHERE provider=? AND subject=?",
                               (provider,subject),True)
                if not source:
                    raise ConnectionConflict()
                student = t.one("SELECT * FROM users WHERE id=?", (source["uid"],),True)
                require_method(t,student["id"],provider)
                require_method(t,uid,provider)
                if not owner_candidate(t,provider,subject,uid,""):
                    raise ConnectionConflict()
                if action == "student" and not sid:
                    t.run("DELETE FROM login_proofs WHERE id=?", (token,))
                    return self.provider_session(t,student["id"],provider)
                if action != "owner_link":
                    raise Invalid()
                if self.check_login(t,owner,data.get("password"),data.get("code",""),challenge=True) is not True:
                    return None
                if not t.run("""INSERT INTO owner_routes(owner_id,provider,subject)
                                VALUES(?,?,?) ON CONFLICT DO NOTHING""",(uid,provider,subject)).rowcount:
                    raise ConnectionConflict()
                t.run("DELETE FROM sessions WHERE uid=?", (student["id"],))
                t.run("DELETE FROM login_proofs WHERE provider=? AND subject=?", (provider,subject))
                t.log(uid, "sign-in method connected",provider)
            elif purpose == "choose" and action == "new":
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
                if action != ("link" if purpose in ("choose", "owner_confirm") else purpose):
                    raise Invalid()
                if uid:
                    user = t.one("SELECT * FROM users WHERE id=?", (uid,), True)
                else:
                    email = field(data, "email", 254).casefold()
                    user = t.one("SELECT * FROM users WHERE email=?", (email,), True)
                if not user:
                    return None
                if purpose=="owner_confirm" and user["role"]!="owner":
                    raise PermissionError()
                uid = user["id"]
                require_method(t,uid,provider)
                verified = purpose in ("otp", "setup")
                if verified and not linked_account(t,uid,provider,subject):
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
            if purpose in ("choose", "link", "owner_confirm"):
                if t.one("SELECT 1 FROM owner_routes WHERE owner_id=? AND provider=?", (uid,provider)):
                    raise ConnectionConflict()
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
                if t.one("""SELECT 1 FROM owner_routes r JOIN identities i
                            ON i.provider=r.provider AND i.subject=r.subject
                            WHERE i.uid=? AND i.provider=?""", (uid,provider)):
                    raise Invalid()
                if not (t.run("DELETE FROM owner_routes WHERE owner_id=? AND provider=?",
                              (uid,provider)).rowcount or
                        t.run("DELETE FROM identities WHERE uid=? AND provider=?", (uid, provider)).rowcount):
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
