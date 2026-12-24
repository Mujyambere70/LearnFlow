"""Freeze published paths. Progress is a contiguous prefix of completed stages."""

import json
from db import Invalid, Missing, key, now
from core_store import field
from cms_store import catalog_problems
from roles import authorize


def author(t, uid, ability):
    row = t.one("SELECT role FROM users WHERE id=? AND active=1", (uid,))
    if not row:
        raise PermissionError()
    if row["role"] != "instructor":
        authorize(t, uid, ability)


def student(t, uid):
    if not t.one(
        "SELECT id FROM users WHERE id=? AND active=1 AND role='student'", (uid,), True
    ):
        raise PermissionError()


def progress(t, uid):
    if not t.one("SELECT 1 FROM journeys WHERE uid=?", (uid,)):
        return
    t.one("SELECT id FROM users WHERE id=?", (uid,), True)
    rows = t.all(
        """SELECT s.*,p.title path_title,u.name FROM journeys j JOIN tracks p ON j.track=p.id
        JOIN stages s ON s.track=p.id JOIN users u ON u.id=j.uid
        LEFT JOIN track_certs c ON c.uid=j.uid AND c.track=p.id
        WHERE j.uid=? AND c.id IS NULL AND u.active=1 AND u.role='student' ORDER BY p.id,s.pos""",
        (uid,),
    )
    if not rows:
        return
    courses = {
        r["cid"]: r["id"]
        # Legacy certificates stay available to their owners. A coding course
        # without an independent check cannot unlock a new track certificate.
        for r in t.all(
            """SELECT c.id,c.cid FROM certificates c WHERE c.uid=? AND (
                NOT EXISTS (SELECT 1 FROM modules m JOIN lessons l ON l.mid=m.id
                            WHERE m.cid=c.cid AND l.lab LIKE 'code:%')
                OR EXISTS (SELECT 1 FROM lesson_checks a JOIN lessons l ON l.id=a.lid
                           JOIN modules m ON m.id=l.mid WHERE a.uid=c.uid AND m.cid=c.cid
                           AND ((a.method='question' AND l.question<>'') OR
                                (a.method='deck' AND l.lab LIKE 'deck:%'))))""",
            (uid,),
        )
    }
    solved = {
        r["event"][6:]
        for r in t.all(
            "SELECT event FROM rewards WHERE uid=? AND event LIKE 'solve:%'", (uid,)
        )
    }
    from itertools import groupby

    for track, steps in groupby(rows, lambda r: r["track"]):
        evidence = []
        for step in steps:
            req = json.loads(step["requirements"])
            if (
                not set(req["courses"]) <= courses.keys()
                or not set(req["problems"]) <= solved
            ):
                break
            if t.run(
                "INSERT INTO badges VALUES(?,?,?) ON CONFLICT DO NOTHING",
                (uid, step["id"], now()),
            ).rowcount:
                t.log(uid, "milestone", step["id"])
            evidence.append(
                dict(
                    title=step["title"],
                    courses=[courses[c] for c in req["courses"]],
                    practice=req["problems"],
                )
            )
        else:
            if t.run(
                "INSERT INTO track_certs VALUES(?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                (
                    key(),
                    uid,
                    track,
                    step["name"],
                    step["path_title"],
                    now(),
                    json.dumps(evidence),
                ),
            ).rowcount:
                t.log(uid, "track certificate", track)


class PathMixin:
    def paths(self, u):
        uid = u["id"]
        with self.tx() as t:
            try:
                author(t, uid, "paths.manage")
            except PermissionError:
                manage = False
            else:
                manage = True
            rows = t.all(
                """SELECT p.*,j.started,c.id cert FROM tracks p
            LEFT JOIN journeys j ON j.track=p.id AND j.uid=? LEFT JOIN track_certs c ON c.uid=j.uid AND c.track=p.id
            WHERE p.published=1 OR (p.author=? AND ?=1) ORDER BY p.title""",
                (uid, uid, int(manage)),
            )
            paths = {r["id"]: dict(r, steps=[]) for r in rows}
            for step in t.all(
                """SELECT s.*,b.earned FROM stages s JOIN tracks p ON p.id=s.track
            LEFT JOIN badges b ON b.stage=s.id AND b.uid=? WHERE p.published=1 OR (p.author=? AND ?=1)
            ORDER BY s.pos""",
                (uid, uid, int(manage)),
            ):
                step.update(json.loads(step.pop("requirements")))
                paths[step["track"]]["steps"].append(step)
            return dict(
                tracks=paths.values(),
                manage=manage,
                courses={
                    r["id"]: r["title"]
                    for r in t.all(
                        "SELECT id,title FROM courses WHERE state='published' ORDER BY title"
                    )
                },
                exercises=catalog_problems(t),
            )

    def path_action(self, uid, d):
        action = field(d, "action")
        with self.tx(True) as t:
            if action == "join":
                student(t, uid)
                pid = field(d, "track")
                if not t.one("SELECT 1 FROM tracks WHERE id=? AND published=1", (pid,)):
                    raise Missing()
                t.run(
                    "INSERT INTO journeys VALUES(?,?,?) ON CONFLICT DO NOTHING",
                    (uid, pid, now()),
                )
                progress(t, uid)
                return pid
            author(t, uid, "paths.manage")
            if action == "create":
                pid = key()
                t.run(
                    "INSERT INTO tracks VALUES(?,?,?,0)", (pid, uid, field(d, "title"))
                )
            else:
                pid = field(d, "track")
                if not t.one(
                    "SELECT 1 FROM tracks WHERE id=? AND author=? AND published=0",
                    (pid, uid),
                    True,
                ):
                    raise PermissionError()
                stages = t.all("SELECT requirements FROM stages WHERE track=?", (pid,))
                valid = {
                    c["id"]
                    for c in t.all("SELECT id FROM courses WHERE state='published'")
                }
                problems = catalog_problems(t)
                if action == "stage":
                    req = {
                        k: list(dict.fromkeys(d.getlist(k)))
                        for k in ("courses", "problems")
                    }
                    if (
                        not any(req.values())
                        or not set(req["courses"]) <= valid
                        or not set(req["problems"]) <= problems.keys()
                    ):
                        raise Invalid()
                    t.run(
                        "INSERT INTO stages VALUES(?,?,?,?,?)",
                        (
                            key(),
                            pid,
                            len(stages) + 1,
                            field(d, "title"),
                            json.dumps(req),
                        ),
                    )
                elif action == "publish":
                    requirements = [json.loads(r["requirements"]) for r in stages]
                    if len(stages) < 2 or not any(r["courses"] for r in requirements):
                        raise Invalid()
                    for r in requirements:
                        if (
                            not set(r["courses"]) <= valid
                            or not set(r["problems"]) <= problems.keys()
                        ):
                            raise Invalid()
                    t.run("UPDATE tracks SET published=1 WHERE id=?", (pid,))
                elif action == "undo":
                    t.run(
                        "DELETE FROM stages WHERE track=? AND pos=?", (pid, len(stages))
                    )
                else:
                    raise Invalid()
            t.log(uid, "path " + action, pid)
            return pid

    def track_cert(self, code, uid=None):
        with self.tx() as t:
            row = t.one("SELECT * FROM track_certs WHERE id=?", (code,))
            if not row:
                raise Missing()
            if uid is not None and row["uid"] != uid:
                raise PermissionError()
            row["evidence"] = json.loads(row["evidence"])
            return row
