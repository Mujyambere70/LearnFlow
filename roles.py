"""One authorization policy for staff pages and transactional writes."""

import re
import json
import hashlib
import hmac
from datetime import datetime, timezone
from werkzeug.security import check_password_hash, generate_password_hash
from db import Invalid, Missing, now
from core_store import field, ROLES

ABILITIES = {
    "paths.manage": "Author learning paths",
    "cohorts.manage": "Host and moderate cohorts",
    "analytics.view": "View aggregate analytics",
    "cms.manage": "Website and media",
    "catalog.manage": "Course authoring and approval",
    "problems.manage": "Python exercises",
    "data.view": "Browse eligible records",
    "data.export": "Download eligible CSV",
    "data.edit": "Change eligible records",
    "audit.read": "Read activity history",
}
PAGES = {
    "/admin/analytics": "analytics.view",
    "/admin/cms": "cms.manage",
    "/admin/catalog": "catalog.manage",
    "/admin/problems": "problems.manage",
    "/admin/data": "data.view",
    "/admin/audit": "audit.read",
}


def authorize(t, uid, ability=None, path=None, lock=False):
    row = t.one("SELECT role,active FROM users WHERE id=?", (uid,), lock)
    if not row or not row["active"]:
        raise PermissionError()
    if row["role"] == "owner":
        return set(ABILITIES)
    if row["role"] != "manager" or ability == "owner":
        raise PermissionError()
    granted = (
        {
            r["ability"]
            for r in t.all(
                """SELECT ability FROM manager_grants WHERE uid=?
           AND (expires=0 OR expires>?)""",
                (uid, now()),
            )
        }
        & ABILITIES.keys()
    )
    if ability and ability not in granted:
        raise PermissionError()
    if path:
        rule = t.one("SELECT ability FROM page_rules WHERE path=?", (path,))
        if (
            path not in PAGES
            or PAGES[path] not in granted
            or (rule and rule["ability"] not in granted)
        ):
            raise PermissionError()
    return granted


def password_check(t, uid, pw):
    row = t.one("SELECT password FROM users WHERE id=?", (uid,), True)
    if (
        not row
        or not row["password"]
        or not pw
        or len(pw) > 256
        or not check_password_hash(row["password"], pw)
    ):
        raise PermissionError()


def audit_change(t, actor, event, target, before, after):
    t.log(
        actor,
        event,
        json.dumps(dict(id=target, old=before, new=after), ensure_ascii=False),
    )


def end_access(t, target, clear_email=False):
    t.run("DELETE FROM sessions WHERE uid=?", (target,))
    t.run("DELETE FROM login_proofs WHERE uid=?", (target,))
    if clear_email:
        t.run("DELETE FROM login_help WHERE uid=?", (target,))
        t.run("DELETE FROM preferences WHERE uid=? AND channel='email'", (target,))
        t.run("""UPDATE outbox SET state='cancelled',lease=NULL WHERE uid=? AND channel='email'
                 AND state IN ('sending','pending')""", (target,))


def team_change(t, uid, d):
    target = field(d, "id")
    old = t.one("SELECT role,active FROM users WHERE id=?", (target,), True)
    if not old:
        raise Missing()
    action = d.get("action")
    if target == uid and action != "designate":
        raise Invalid()
    if action == "delete":
        # Foreign keys reject accounts that still own learning records.
        end_access(t, target)
        t.run("DELETE FROM users WHERE id=?", (target,))
        new = None
    else:
        role = field(d, "role")
        if role not in ROLES:
            raise Invalid()
        # Old account forms must never silently undo a later suspension.
        if action == "user" and int("active" in d) != old["active"]:
            raise Invalid()
        if action == "role" and ("active" in d or d.get("previous_role") != old["role"]):
            raise Invalid()
        new = dict(role=role, active=old["active"])
        if role == "owner":
            t.run("DELETE FROM login_help WHERE uid=?", (target,))
        if role != "owner" or not new["active"]:
            t.run("DELETE FROM owner_routes WHERE owner_id=?", (target,))
        # A promotion must never reactivate a blocked provider or transfer a
        # shared sign-in route to another staff account.
        if role != "student" and t.one(
            """SELECT 1 FROM identities i JOIN owner_routes r
               ON r.provider=i.provider AND r.subject=i.subject WHERE i.uid=?""", (target,)
        ):
            raise Invalid()
        if role == "owner" and t.one(
            """SELECT 1 FROM password_resets WHERE uid=?
               UNION ALL SELECT 1 FROM provider_blocks WHERE uid=?""", (target,target)
        ):
            raise Invalid()
        if role == "owner" and not t.one(
            "SELECT id FROM users WHERE id=? AND password<>''", (target,)
        ):
            raise Invalid()
        t.run(
            "UPDATE users SET role=?,active=? WHERE id=?", (role, new["active"], target)
        )
        if role != "manager" or not new["active"] or old["role"] != "manager":
            t.run("DELETE FROM manager_grants WHERE uid=?", (target,))
        end_access(t, target)
    audit_change(t, uid, "team", target, old, new)


class StaffMixin:
    def designate(self, email):
        with self.tx(True) as t:
            guard = t.one("SELECT n FROM owner_guard WHERE id=1", (), True)
            if guard["n"]:
                raise Invalid("An Owner already exists")
            u = t.one(
                "SELECT id FROM users WHERE email=? AND active=1 AND password<>''",
                (email.strip().casefold(),),
                True,
            )
            if not u:
                raise Missing()
            team_change(
                t,
                u["id"],
                dict(action="designate", id=u["id"], role="owner", active=True),
            )
            t.log("console", "initial owner", u["id"])

    def staff(self, uid, ability=None, path=None):
        with self.tx() as t:
            return authorize(t, uid, ability, path)

    def dismiss_login_help(self, actor, ticket):
        with self.tx(True) as t:
            authorize(t, actor, "owner", lock=True)
            row = t.one("DELETE FROM login_help WHERE ticket=? RETURNING uid", (ticket,))
            if row:
                t.log(actor, "sign-in request closed", row["uid"])

    def team(self, uid, d=None):
        with self.tx(d is not None) as t:
            if d is not None:
                t.one("SELECT n FROM owner_guard WHERE id=1", (), True)
            authorize(t, uid, "owner", lock=d is not None)
            if d is None:
                rows = t.all(
                    """SELECT u.id,u.name,u.email,u.role,u.active,u.locked,r.expires,
                              h.ticket,h.requested,CASE WHEN u.password='' THEN 0 ELSE 1 END has_password
                       FROM users u LEFT JOIN password_resets r ON r.uid=u.id
                       LEFT JOIN login_help h ON h.uid=u.id AND h.requested>?
                       ORDER BY u.name,u.id""", (now()-7*86400,)
                )
                grants = t.all("SELECT * FROM manager_grants")
                return dict(
                    team=rows,
                    ability_matrix={(r["uid"], r["ability"]): r for r in grants},
                    rules={
                        r["path"]: r["ability"]
                        for r in t.all("SELECT * FROM page_rules")
                    },
                    stamp=now(),
                )
            password_check(t, uid, d.get("current_password"))
            action = field(d, "action")
            if action in ("role", "user", "delete"):
                return team_change(t, uid, d)
            if action == "rule":
                path, ability = field(d, "path"), field(d, "ability")
                if path not in PAGES or ability not in ABILITIES:
                    raise Invalid()
                t.run(
                    """INSERT INTO page_rules VALUES(?,?) ON CONFLICT(path)
                    DO UPDATE SET ability=excluded.ability""",
                    (path, ability),
                )
                t.log(uid, "rule", path + " " + ability)
                return
            target = field(d, "id")
            if not t.one(
                "SELECT 1 FROM users WHERE role='manager' AND id=? AND active=1",
                (target,),
                True,
            ):
                raise PermissionError()
            if action == "matrix":
                grants = set(d.getlist("ability"))
                if not grants <= ABILITIES.keys():
                    raise Invalid()
                t.run("DELETE FROM manager_grants WHERE uid=? AND expires=0", (target,))
                for ability in sorted(grants):
                    t.run(
                        """INSERT INTO manager_grants VALUES(?,?,0,'') ON CONFLICT(uid,ability)
                        DO UPDATE SET expires=0,reason=''""",
                        (target, ability),
                    )
                t.log(uid, "abilities", target + " " + ",".join(sorted(grants)))
            elif action in ("temporary", "revoke"):
                ability = field(d, "ability")
                if ability not in ABILITIES:
                    raise Invalid()
                if action == "temporary":
                    try:
                        expires = int(
                            datetime.strptime(field(d, "expires"), "%Y-%m-%dT%H:%M")
                            .replace(tzinfo=timezone.utc)
                            .timestamp()
                        )
                    except (ValueError, OverflowError):
                        raise Invalid() from None
                    if expires <= now():
                        raise Invalid()
                    t.run(
                        """INSERT INTO manager_grants VALUES(?,?,?,?) ON CONFLICT(uid,ability)
                        DO UPDATE SET expires=excluded.expires,reason=excluded.reason""",
                        (target, ability, expires, field(d, "reason", 300)),
                    )
                else:
                    t.run(
                        "DELETE FROM manager_grants WHERE uid=? AND ability=?",
                        (target, ability),
                    )
                t.log(uid, action, target + " " + ability)
            else:
                raise Invalid()
            end_access(t, target)

    def member_profile(self, actor, target, data=None, avatar=None):
        with self.tx(data is not None) as t:
            if data is not None:
                t.one("SELECT n FROM owner_guard WHERE id=1", (), True)
            authorize(t, actor, "owner", lock=data is not None)
            if data is not None:
                password_check(t, actor, data.get("current_password"))
            user = t.one("""SELECT id,name,email,role,active,locked,
                            CASE WHEN password='' THEN 0 ELSE 1 END has_password,
                            CASE WHEN otp='' THEN 0 ELSE 1 END secured
                            FROM users WHERE id=?""", (target,), data is not None)
            if not user:
                raise Missing()
            profile = t.one("SELECT phone,bio,avatar,preference FROM profiles WHERE uid=?",
                            (target,), data is not None)
            if user["role"]=="owner" and target!=actor:
                raise PermissionError()
            user.update(profile or dict(phone="",bio="",avatar="",preference="all"))
            # Recheck the actual data, including edits made from the member's own profile.
            state = json.dumps(user, sort_keys=True).encode()
            version = hmac.new(self.member_key, state, hashlib.sha256).hexdigest()
            if data is None:
                providers = t.all("""SELECT provider FROM identities WHERE uid=? UNION
                                  SELECT provider FROM owner_routes WHERE owner_id=? ORDER BY provider""", (target,target))
                return dict(member=user, version=version, linked=[r["provider"] for r in providers],
                            locked=user["locked"]>now())
            if not hmac.compare_digest(version.encode(), data.get("version","").encode()):
                return False
            if data.get("action") != "member" or (avatar and "remove_avatar" in data):
                raise Invalid()
            staff = user["role"] in ("owner","manager")
            email = field(data, "email", 254).casefold() if user["has_password"] else user["email"]
            phone = field(data, "phone", 48 if staff else 32, True)
            preference = data.get("preference",user["preference"])
            if (email != user["email"] and (email.endswith("@sso.invalid")
                    or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email))):
                raise Invalid()
            if (phone and phone != user["phone"] and not re.fullmatch(r"\+?[0-9][0-9 ().-]{5,46}",phone)):
                raise Invalid()
            if preference not in ("all","security") or (not staff and preference!=user["preference"]):
                raise Invalid()
            values = dict(name=field(data,"full_name",64), email=email, phone=phone,
                          bio=field(data,"bio",1500 if staff else 300,True),
                          avatar="" if "remove_avatar" in data else avatar or user["avatar"],
                          preference=preference)
            changed = [k for k,v in values.items() if user[k]!=v]
            if "unlock" in data and user["locked"]>now():
                t.run("UPDATE users SET locked=0,failed=0 WHERE id=?", (target,))
                changed.append("unlock")
            if changed or "revoke" in data:
                t.run("UPDATE users SET name=?,email=? WHERE id=?", (values["name"],email,target))
                t.run("""INSERT INTO profiles(uid,phone,bio,avatar,preference) VALUES(?,?,?,?,?)
                         ON CONFLICT(uid) DO UPDATE SET phone=excluded.phone,bio=excluded.bio,
                         avatar=excluded.avatar,preference=excluded.preference""",
                      (target,phone,values["bio"],values["avatar"],preference))
                end_access(t, target, "email" in changed)
                t.log(actor, "member profile", target+" "+",".join(changed+["sessions"]))
                t.log(target, "profile updated by Owner", ",".join(changed+["sessions"]))
            return True

    def staff_profile(self, uid, d=None, avatar=None):
        with self.tx(d is not None) as t:
            authorize(t, uid, lock=d is not None)
            profile = t.one("SELECT * FROM profiles WHERE uid=?", (uid,)) or dict(
                phone="", bio="", avatar="", preference="all"
            )
            if d is None:
                events = t.all(
                    "SELECT event,created FROM audit WHERE actor=? ORDER BY created DESC LIMIT 100",
                    (uid,),
                )
                if profile["preference"] == "security":
                    events = [
                        r
                        for r in events
                        if r["event"]
                        in (
                            "login",
                            "lock",
                            "login failed",
                            "2FA changed",
                            "sign-in method connected",
                            "sign-in method removed",
                            "password sign-in enabled",
                            "other sessions revoked",
                            "credentials",
                            "account access changed",
                            "member disabled",
                            "member enabled",
                            "account disabled by Owner",
                            "account enabled by Owner",
                            "profile updated by Owner",
                            "sign-in updated by Owner",
                            "team",
                        )
                    ]
                return dict(profile=profile, activity=events)
            password_check(t, uid, d.get("current_password"))
            name = field(d, "full_name", 64)
            email = field(d, "email", 254).casefold()
            previous = t.one("SELECT email FROM users WHERE id=?", (uid,))
            pw = d.get("password", "")
            pref = d.get("preference", "all")
            if (
                pref not in ("all", "security")
                or (email != previous["email"] and email.endswith("@sso.invalid"))
                or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
                or (pw and not 12 <= len(pw) <= 256)
            ):
                raise Invalid()
            t.run(
                "UPDATE users SET name=?,email=?,password=COALESCE(?,password) WHERE id=?",
                (name, email, generate_password_hash(pw) if pw else None, uid),
            )
            t.run(
                """INSERT INTO profiles VALUES(?,?,?,?,?) ON CONFLICT(uid) DO UPDATE SET
                    phone=excluded.phone,bio=excluded.bio,avatar=excluded.avatar,preference=excluded.preference""",
                (
                    uid,
                    field(d, "phone", 48, True),
                    field(d, "bio", 1500, True),
                    avatar or profile["avatar"],
                    pref,
                ),
            )
            end_access(t, uid, email!=previous["email"])
            t.log(uid, "credentials" if pw else "profile")
