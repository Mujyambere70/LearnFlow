"""Owner-managed account recovery. Never return credentials to the browser."""
import hashlib
import hmac
import json

from werkzeug.security import check_password_hash

from core_store import password_credentials
from db import Invalid, Missing, now
from roles import authorize, end_access


class StaleAccess(Invalid):
    pass


def member_access(store, actor, target, providers, data=None):
    writing = data is not None
    with store.tx(writing) as t:
        if writing:
            t.one("SELECT n FROM owner_guard WHERE id=1", (), True)
        authorize(t, actor, "owner", lock=writing)
        member = t.one("""SELECT id,name,email,role,active,password,otp FROM users
                          WHERE id=?""", (target,), writing)
        if not member:
            raise Missing()
        if member["role"] == "owner":
            raise PermissionError()
        links = t.all("SELECT provider,subject FROM identities WHERE uid=? ORDER BY provider", (target,))
        connected = [item["provider"] for item in links]
        blocked = [r["provider"] for r in t.all(
            "SELECT provider FROM provider_blocks WHERE uid=? ORDER BY provider", (target,))]
        available = set(connected).intersection(providers).difference(blocked)
        reset = t.one("SELECT expires FROM password_resets WHERE uid=?", (target,))
        # Bind the form to the actual credentials and connections without exposing them.
        state = json.dumps([member, links, reset, blocked], sort_keys=True).encode()
        version = hmac.new(store.member_key, b"access:"+state, hashlib.sha256).hexdigest()
        has_password = bool(member["password"])
        secured = bool(member["otp"])
        if not writing:
            return dict(member={k:member[k] for k in ("id","name","role","email","active")},
                        secured=secured, has_password=has_password, connected=connected,
                        version=version, reset=reset, stamp=now(),
                        blocked=blocked, options=sorted(set(providers)|set(connected)|set(blocked)),
                        can_remove_password=has_password and bool(available))
        if not hmac.compare_digest(version.encode(),data.get("version","").encode()):
            raise StaleAccess()
        if data.get("confirm_action")!="yes":
            raise Invalid()
        owner = t.one("SELECT * FROM users WHERE id=?", (actor,), True)
        if store.check_login(t,owner,data.get("current_password"),data.get("code",""),challenge=True) is not True:
            return False
        action = data.get("action")
        clear_email = False
        if action == "reset_password":
            email, hashed = password_credentials(dict(email=data.get("email",""),
                password=data.get("new_password",""),confirm=data.get("confirm","")))
            if has_password and check_password_hash(member["password"],data["new_password"]):
                raise Invalid()
            clear_email = email != member["email"]
            t.run("UPDATE users SET email=?,password=?,locked=0,failed=0 WHERE id=?",
                  (email,hashed,target))
            t.run("""INSERT INTO password_resets(uid,expires) VALUES(?,?)
                     ON CONFLICT(uid) DO UPDATE SET expires=excluded.expires""",(target,now()+86400))
            event = "temporary password issued"
        elif action == "remove_password":
            if not has_password or not available:
                raise Invalid()
            t.run("UPDATE users SET password='' WHERE id=?", (target,))
            t.run("DELETE FROM password_resets WHERE uid=?", (target,))
            clear_email = True
            event = "password sign-in disabled"
        elif action == "allow":
            provider = data.get("provider")
            if provider not in blocked:
                raise Invalid()
            t.run("DELETE FROM provider_blocks WHERE uid=? AND provider=?", (target,provider))
            event = "provider allowed"
        elif action in ("disconnect","block"):
            provider = data.get("provider")
            if not available - {provider} and (not has_password or reset):
                raise Invalid()
            if t.one("""SELECT 1 FROM owner_routes r JOIN identities i
                        ON i.provider=r.provider AND i.subject=r.subject
                        WHERE i.uid=? AND i.provider=?""", (target,provider)):
                raise Invalid()
            if action=="disconnect" and provider in connected:
                t.run("DELETE FROM identities WHERE uid=? AND provider=?", (target,provider))
                event = "sign-in method removed"
            elif action=="block" and provider in providers and provider not in blocked:
                t.run("INSERT INTO provider_blocks VALUES(?,?)",(target,provider))
                event = "provider blocked"
            else:
                raise Invalid()
        elif action == "reset_otp" and secured:
            t.run("UPDATE users SET otp='',last_step=0,locked=0,failed=0 WHERE id=?", (target,))
            event = "two-step verification reset"
        else:
            raise Invalid()
        if action in ("reset_password", "reset_otp"):
            t.run("DELETE FROM login_help WHERE uid=?", (target,))
        end_access(t,target,clear_email)
        t.log(actor, "account access changed", target+" "+event+(" "+provider if action in ("disconnect","block","allow") else ""))
        t.log(target, "sign-in updated by Owner", event)
        return True


def member_status(store, actor, target, data=None):
    """Review or change activation without changing credentials or assigning a role."""
    writing = data is not None
    with store.tx(writing) as t:
        if writing:
            t.one("SELECT n FROM owner_guard WHERE id=1", (), True)
        authorize(t, actor, "owner", lock=writing)
        if actor == target:
            raise PermissionError()
        member = t.one("SELECT id,name,email,role,active FROM users WHERE id=?", (target,), writing)
        if not member:
            raise Missing()
        # The count invalidates old confirmations even after a disable/enable cycle.
        changes = t.one("""SELECT count(*) n FROM audit WHERE target=?
                           AND event IN ('member disabled','member enabled')""", (target,))["n"]
        state = json.dumps([actor, member, changes], sort_keys=True).encode()
        version = hmac.new(store.member_key, b"status:"+state, hashlib.sha256).hexdigest()
        if not writing:
            history = t.all("""SELECT a.event,a.created,u.name FROM audit a
                               LEFT JOIN users u ON u.id=a.actor WHERE a.target=?
                               AND a.event IN ('member disabled','member enabled')
                               ORDER BY a.created DESC,a.id DESC LIMIT 10""", (target,))
            sessions = t.one("SELECT count(*) n FROM sessions WHERE uid=? AND expires>?",
                             (target,now()))["n"]
            return dict(member=member, version=version, history=history, sessions=sessions)
        if not hmac.compare_digest(version.encode(), data.get("version","").encode()):
            raise StaleAccess()
        active = 1 - member["active"]
        if data.get("action") != ("enable" if active else "disable") or data.get("confirm_action") != "yes":
            raise Invalid()
        owner = t.one("SELECT * FROM users WHERE id=?", (actor,), True)
        if store.check_login(t,owner,data.get("current_password"),data.get("code",""),challenge=True) is not True:
            return False
        t.run("UPDATE users SET active=? WHERE id=?", (active,target))
        end_access(t,target)
        if not active:
            t.run("DELETE FROM login_help WHERE uid=?", (target,))
            t.run("DELETE FROM manager_grants WHERE uid=?", (target,))
            t.run("DELETE FROM telegram_challenges WHERE uid=?", (target,))
            t.run("""DELETE FROM push_checks WHERE confirmed=0 AND token IN
                     (SELECT token FROM preferences WHERE uid=? AND channel='push')""", (target,))
            t.run("""UPDATE outbox SET state='cancelled',lease=NULL WHERE uid=?
                     AND state IN ('pending','sending')""", (target,))
            t.run("UPDATE rooms SET invite=NULL WHERE host=? AND invite IS NOT NULL", (target,))
        event = "member enabled" if active else "member disabled"
        t.log(actor, event, target)
        t.log(target, "account enabled by Owner" if active else "account disabled by Owner")
        return event
