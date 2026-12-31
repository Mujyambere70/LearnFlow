"""Rooms use explicit snapshot sharing. A moderator never sees private drafts."""

import hashlib
import json
import secrets
from core_store import field, number
from db import Invalid, Missing, key, now
from cms_store import timestamp
from paths import author


class DeadlineConflict(Invalid):
    """The assignment changed while a host was editing it."""


class SubmissionConflict(Invalid):
    """The student needs to recover their text before retrying."""


def digest(code):
    return hashlib.sha256(code.encode()).hexdigest()


def monday(stamp):
    day = stamp // 86400
    return day - (day + 3) % 7


def access(t, room, uid, write=False):
    row = t.one("SELECT * FROM rooms WHERE id=?", (room,), write)
    if not row:
        raise Missing()
    if not t.one(
        """SELECT 1 FROM members m JOIN users u ON m.uid=u.id
        WHERE room=? AND uid=? AND blocked=0 AND u.active=1""",
        (room, uid),
    ):
        raise PermissionError()
    host = row["host"] == uid
    if host:
        author(t, uid, "cohorts.manage")
    return host


def withdraw(t, room, uid):
    t.run("DELETE FROM shares WHERE room=? AND uid=?", (room, uid))
    t.run(
        "UPDATE work SET shared=0 WHERE uid=? AND task IN (SELECT id FROM tasks WHERE room=?)",
        (uid, room),
    )
    t.run(
        """DELETE FROM feedback WHERE uid=? AND work_id IN
        (SELECT w.id FROM work w JOIN tasks a ON a.id=w.task WHERE a.room=?)""",
        (uid, room),
    )


class CohortMixin:
    def rooms(self, uid):
        with self.tx() as t:
            try:
                author(t, uid, "cohorts.manage")
            except PermissionError:
                create = False
            else:
                create = True
            return dict(
                can_create=create,
                rooms=t.all(
                    """SELECT r.id,r.title,r.host FROM rooms r JOIN members m ON r.id=m.room
                WHERE m.uid=? AND blocked=0 ORDER BY r.title""",
                    (uid,),
                ),
            )

    def enter(self, uid, d):
        with self.tx(True) as t:
            if d.get("action") == "create":
                author(t, uid, "cohorts.manage")
                rid = key()
                t.run(
                    "INSERT INTO rooms VALUES(?,?,?,NULL)",
                    (rid, uid, field(d, "title")),
                )
                t.log(uid, "create cohort", rid)
            elif d.get("action") == "join":
                r = t.one(
                    "SELECT id,host FROM rooms WHERE invite=?",
                    (digest(field(d, "code")),),
                    True,
                )
                if not r:
                    raise Invalid()
                # Old codes cannot admit new learners while a host lacks permission.
                author(t, r["host"], "cohorts.manage")
                if not t.one("SELECT 1 FROM users WHERE id=? AND active=1", (uid,)):
                    raise PermissionError()
                rid = r["id"]
                if t.one(
                    "SELECT 1 FROM members WHERE room=? AND uid=? AND blocked=1",
                    (rid, uid),
                ):
                    raise PermissionError()
            else:
                raise Invalid()
            t.run(
                "INSERT INTO members VALUES(?,?,?,0) ON CONFLICT DO NOTHING",
                (rid, uid, now()),
            )
            return rid

    def room(self, uid, rid):
        with self.tx() as t:
            host = access(t, rid, uid)
            r = t.one("SELECT id,title,host FROM rooms WHERE id=?", (rid,))
            board = t.all(
                """SELECT u.id,u.name,COALESCE(SUM(x.xp),0) xp FROM members m JOIN users u ON m.uid=u.id
                LEFT JOIN rewards x ON x.uid=m.uid AND x.day>=? AND x.day<=? AND x.day>=CAST(m.joined/86400 AS BIGINT) AND x.xp>0
                WHERE m.room=? AND m.blocked=0 AND u.active=1 GROUP BY u.id,u.name ORDER BY xp DESC,u.name,u.id""",
                (monday(now()), now() // 86400, rid),
            )
            shares = t.all(
                """SELECT s.*,u.name FROM shares s JOIN users u ON u.id=s.uid
                WHERE s.room=? AND u.active=1 ORDER BY s.title""",
                (rid,),
            )
            for s in shares:
                if s["kind"] == "deck":
                    s["cards"] = json.loads(s.pop("body"))
            assignments = t.all("""SELECT a.*,x.previous_due FROM tasks a
                LEFT JOIN task_extensions x ON x.task=a.id
                WHERE a.room=? ORDER BY a.due,a.id""", (rid,))
            works = t.all(
                """SELECT w.*,u.name FROM work w JOIN tasks a ON a.id=w.task JOIN users u ON u.id=w.uid
                WHERE a.room=? AND u.active=1 AND (w.uid=? OR w.shared=1)""",
                (rid, uid),
            )
            reviews = t.all(
                """SELECT f.*,u.name FROM feedback f JOIN work w ON w.id=f.work_id
                JOIN tasks a ON w.task=a.id JOIN users u ON u.id=f.uid WHERE a.room=? AND u.active=1
                AND EXISTS (SELECT 1 FROM users writer WHERE writer.id=w.uid AND writer.active=1)
                AND (w.uid=? OR (w.shared=1 AND (f.uid=? OR ?=1)))""",
                (rid, uid, uid, int(host)),
            )
            return dict(
                room=r,
                host=host,
                board=board,
                shares=shares,
                tasks=assignments,
                works=works,
                reviews=reviews,
                notes=t.all("SELECT id,title FROM notes WHERE uid=?", (uid,)),
                decks=t.all("SELECT id,title FROM decks WHERE uid=?", (uid,)),
                stamp=now(),
            )

    def my_submissions(self, uid, page, reviewed):
        with self.tx() as t:
            return t.all("""SELECT w.id,w.shared,a.title,a.due,a.room,a.id task,r.title cohort,
                            count(f.uid) reviews FROM work w
                JOIN tasks a ON a.id=w.task JOIN rooms r ON r.id=a.room
                JOIN members m ON m.room=r.id AND m.uid=w.uid
                LEFT JOIN feedback f ON f.work_id=w.id AND EXISTS (SELECT 1 FROM users reviewer WHERE reviewer.id=f.uid AND reviewer.active=1)
                WHERE w.uid=? AND m.blocked=0
                GROUP BY w.id,w.shared,a.title,a.due,a.room,a.id,r.title
                HAVING (?=0 OR count(f.uid)>0)
                ORDER BY a.due DESC,w.id LIMIT 21 OFFSET ?""", (uid,int(reviewed),page*20))

    def shared_report(self, uid, rid):
        with self.tx() as t:
            if not access(t,rid,uid):
                raise PermissionError()
            room = t.one("SELECT title,id FROM rooms WHERE id=?", (rid,))
            # Private submissions must be indistinguishable from no submission.
            rows = t.all("""WITH published AS (
                SELECT w.id,w.task FROM work w JOIN tasks a ON a.id=w.task
                JOIN members m ON m.uid=w.uid AND m.room=a.room
                JOIN users u ON u.id=w.uid WHERE a.room=? AND w.shared=1
                AND m.blocked=0 AND u.active=1 AND w.uid<>?
            )
            SELECT a.id,a.title,a.due,count(DISTINCT p.id) shared,
                   count(DISTINCT f.work_id) reviewed,count(f.uid) reviews
            FROM tasks a LEFT JOIN published p ON p.task=a.id
            LEFT JOIN feedback f ON f.work_id=p.id AND EXISTS (SELECT 1 FROM users reviewer WHERE reviewer.id=f.uid AND reviewer.active=1)
            WHERE a.room=?
            GROUP BY a.id,a.title,a.due ORDER BY a.due DESC,a.id""", (rid,uid,rid))
        return room, rows

    def room_action(self, uid, rid, d):
        action = field(d, "action")
        with self.tx(True) as t:
            host = access(t, rid, uid, True)
            if (
                action
                in ("issue", "revoke", "block", "assign", "extend", "moderate", "hide_review")
                and not host
            ):
                raise PermissionError()
            if action in ("issue", "revoke"):
                code = secrets.token_urlsafe(24) if action == "issue" else None
                t.run(
                    "UPDATE rooms SET invite=? WHERE id=?",
                    (digest(code) if code else None, rid),
                )
                t.log(uid, "invite " + action, rid)
                return code
            if action in ("leave", "block"):
                target = uid if action == "leave" else field(d, "id")
                if target == t.one("SELECT host FROM rooms WHERE id=?", (rid,))["host"]:
                    raise Invalid()
                withdraw(t, rid, target)
                if action == "block":
                    t.run(
                        "UPDATE members SET blocked=1 WHERE uid=? AND room=?",
                        (target, rid),
                    )
                else:
                    t.run("DELETE FROM members WHERE uid=? AND room=?", (target, rid))
            elif action == "share":
                kind, src = field(d, "kind"), field(d, "id")
                if kind == "note":
                    data = t.one(
                        "SELECT title,body FROM notes WHERE uid=? AND id=?", (uid, src)
                    )
                elif kind == "deck":
                    data = t.one(
                        "SELECT title FROM decks WHERE uid=? AND id=?", (uid, src)
                    )
                    if data:
                        pairs = self.deck_pairs(t, src)
                        if not pairs:
                            raise Invalid()
                        data["body"] = json.dumps(pairs)
                else:
                    raise Invalid()
                if not data:
                    raise Missing()
                t.run(
                    "INSERT INTO shares VALUES(?,?,?,?,?,?)",
                    (key(), rid, uid, kind, data["title"], data["body"]),
                )
            elif action == "unshare":
                if not t.run(
                    "DELETE FROM shares WHERE id=? AND room=? AND (uid=? OR ?=1)",
                    (field(d, "id"), rid, uid, int(host)),
                ).rowcount:
                    raise Missing()
            elif action == "assign":
                due = timestamp(d.get("due"))
                if due <= now():
                    raise Invalid()
                t.run(
                    "INSERT INTO tasks VALUES(?,?,?,?,?)",
                    (key(), rid, field(d, "title"), field(d, "brief", 4000), due),
                )
            elif action == "extend":
                task = field(d, "task")
                current = t.one("SELECT due FROM tasks WHERE room=? AND id=?", (rid, task), True)
                if not current:
                    raise Missing()
                due = timestamp(d.get("due"))
                previous = current["due"]
                if d.get("previous") != str(previous):
                    raise DeadlineConflict()
                if due <= max(now(), previous):
                    raise Invalid()
                t.run("UPDATE tasks SET due=? WHERE id=?", (due,task))
                t.run("""INSERT INTO task_extensions(task,previous_due) VALUES(?,?)
                         ON CONFLICT(task) DO UPDATE SET previous_due=excluded.previous_due""",
                      (task,previous))
                # The next reminder is keyed to the new deadline. Keep sent history.
                t.run("""UPDATE outbox SET state='cancelled',lease=NULL
                         WHERE event IN (?,?) AND state IN ('pending','sending')""",
                      ("task:"+task, f"task:{task}:{previous}"))
                t.log(uid, "cohort extend", f"{rid} {task} {previous} {due}")
                return
            elif action == "submit":
                task = field(d, "task")
                assignment = t.one("SELECT due FROM tasks WHERE room=? AND id=?", (rid, task))
                if not assignment:
                    raise Invalid()
                body = field(d, "body", 12000).replace("\r\n", "\n")
                previous = t.one("SELECT id,body FROM work WHERE uid=? AND task=?", (uid, task))
                # Repeated delivery must preserve sharing and all feedback.
                if previous and previous["body"].replace("\r\n", "\n") == body:
                    return
                if assignment["due"] <= now() or d.get("version", "") != (
                    previous["id"] if previous else ""
                ):
                    raise SubmissionConflict()
                if previous:
                    t.run("DELETE FROM work WHERE id=?", (previous["id"],))
                t.run("INSERT INTO work VALUES(?,?,?,?,0)", (key(), task, uid, body))
            elif action in ("open", "close", "moderate", "review", "hide_review"):
                wid = field(d, "id")
                w = t.one(
                    "SELECT w.*,a.due FROM work w JOIN tasks a ON a.id=w.task JOIN users u ON u.id=w.uid WHERE w.id=? AND a.room=? AND u.active=1",
                    (wid, rid),
                )
                if not w:
                    raise Missing()
                if action == "review":
                    if w["uid"] == uid or not w["shared"]:
                        raise PermissionError()
                    values = [
                        number(d.get(k), 5) for k in ("accuracy", "clarity", "evidence")
                    ]
                    t.run(
                        "INSERT INTO feedback VALUES(?,?,?,?,?,?)",
                        (wid, uid, *values, field(d, "comment", 1500)),
                    )
                elif action == "hide_review":
                    if not w["shared"]:
                        raise PermissionError()
                    t.run(
                        "DELETE FROM feedback WHERE work_id=? AND uid=?",
                        (wid, field(d, "reviewer")),
                    )
                else:
                    if action != "moderate" and w["uid"] != uid:
                        raise PermissionError()
                    if action == "moderate":
                        if not w["shared"]:
                            raise PermissionError()
                        t.run("DELETE FROM work WHERE id=?", (wid,))
                    else:
                        t.run(
                            "UPDATE work SET shared=? WHERE id=?",
                            (int(action == "open"), wid),
                        )
            else:
                raise Invalid()
            t.log(uid, "cohort " + action, rid)
