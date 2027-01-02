"""Practice scores are client reports. Keep the reward rules server-owned."""

import hashlib
from collections import defaultdict
from db import Invalid, Missing, now
from problems import LEVELS
from similarity import code_vectors, code_similarity
from code_reviewer import review


class JudgeMixin:
    def code_library(self, q="", level=""):
        if level and level not in LEVELS:
            raise Invalid()
        return [
            p
            for p in self.problems().values()
            if (not level or p["level"] == level)
            and (
                q.casefold()
                in ("PyJudge Python " + p["title"] + " " + p["task"]).casefold()
                or q.casefold() in ("code", "coding", "coding problems")
            )
        ]

    @staticmethod
    def code_wallet(t, uid):
        events = t.all("SELECT event,xp FROM rewards WHERE uid=?", (uid,))
        return dict(
            balance=6 + sum(r["xp"] for r in events),
            events={r["event"] for r in events},
        )

    def code_profile(self, uid, slug=None, submission=None):
        with self.tx() as t:
            profile = self.code_wallet(t, uid)
            if slug:
                profile["lessons"] = t.all(
                    """SELECT l.id,l.title FROM lessons l JOIN modules m ON m.id=l.mid
                JOIN courses c ON c.id=m.cid JOIN enrollments e ON c.id=e.cid
                WHERE e.uid=? AND c.state='published' AND l.lab=? ORDER BY c.title,m.pos,l.pos""",
                    (uid, "code:" + slug),
                )
                if submission is not None:
                    profile["latest"] = t.one(
                        """SELECT source,passed,total,created FROM code_submissions
                           WHERE uid=? AND problem=? AND id=?""", (uid, slug, submission))
                    if not profile["latest"]:
                        raise Missing()
                    profile["historical"] = True
                else:
                    profile["latest"] = t.one(
                        """SELECT source,passed,total,created FROM code_submissions
                           WHERE uid=? AND problem=? ORDER BY created DESC,id DESC LIMIT 1""",
                        (uid, slug),
                    )
        return profile

    def problem_progress(self, uid, items, status):
        if status not in ("all", "new", "review", "solved"):
            raise Invalid()
        with self.tx() as t:
            profile = self.code_wallet(t, uid)
            counts = {r["problem"]: r["n"] for r in t.all(
                "SELECT problem,count(*) n FROM code_submissions WHERE uid=? GROUP BY problem",
                (uid,))}
        visible = []
        for problem in items:
            slug = problem["slug"]
            solved = "solve:" + slug in profile["events"]
            state = "solved" if solved else "review" if slug in counts else "new"
            if status in ("all", state):
                visible.append(dict(problem, tries=counts.get(slug, 0)))
        return dict(profile, items=visible, status=status)

    def submission_history(self, uid, slug, page, base, other):
        if other and not base:
            raise Invalid()
        with self.tx() as t:
            attempts = t.all("""SELECT s.id,s.created,s.passed,s.total,s.elapsed,c.revision,c.outcomes
                FROM code_submissions s LEFT JOIN submission_checks c ON c.submission=s.id
                WHERE s.uid=? AND s.problem=? ORDER BY s.created DESC,s.id DESC LIMIT 21 OFFSET ?""",
                (uid, slug, page*20))
            for attempt in attempts:
                attempt["failed"] = [i for i, result in enumerate(attempt.pop("outcomes") or "", 1)
                                     if result == "0"]
            selected = []
            for sid in (base, other):
                if not sid:
                    continue
                if len(sid) > 64 or "\x00" in sid:
                    raise Missing()
                row = t.one("""SELECT id,created,passed,total,elapsed,source FROM code_submissions
                              WHERE uid=? AND problem=? AND id=?""", (uid, slug, sid))
                if not row:
                    raise Missing()
                selected.append(row)
        return dict(attempts=attempts[:20], more=len(attempts)>20, selected=selected)

    @staticmethod
    def reward(t, uid, event, points):
        return t.run(
            "INSERT INTO rewards VALUES(?,?,?,?) ON CONFLICT DO NOTHING",
            (uid, event, points, now() // 86400),
        ).rowcount

    def study_reward(self, t, uid, mode, result):
        if mode in ("en", "ru"):
            kind = "typing"
            eligible = result["accuracy"] >= 90
        else:
            kind = "quiz"
            eligible = not result["expired"] and result["score"] == len(
                result["correct"]
            )
        if eligible:
            self.reward(t, uid, kind + ":" + str(now() // 86400), 5)

    def unlock_hint(self, uid, slug, level):
        problem = self.problem_for(slug)
        if level not in ("1", "2"):
            raise Invalid()
        with self.tx(True) as t:
            t.one("SELECT id FROM users WHERE id=?", (uid,), True)
            wallet = self.code_wallet(t, uid)
            prefix = "hint:" + slug + ":"
            if prefix + level not in wallet["events"]:
                if wallet["balance"] < 2 or (
                    level == "2" and prefix + "1" not in wallet["events"]
                ):
                    raise Invalid()
                self.reward(t, uid, prefix + level, -2)
            return problem["hints"][int(level) - 1]

    def submit_code(self, uid, data, ticket, *, offline=False):
        p = self.problem_for(data.get("problem"))
        source = data.get("source")
        if not review(source)["valid"] or source.strip() == p["starter"].strip():
            raise Invalid()
        if ticket[:4] != [
            uid,
            p["slug"],
            p["revision"],
            hashlib.sha256(source.encode()).hexdigest(),
        ]:
            raise Invalid()
        elapsed = data.get("ms")
        passed = data.get("passed")
        count = len(p["tests"])
        if (
            type(elapsed) is not int
            or not 0 <= elapsed <= 5000
            or not isinstance(passed, list)
            or len(passed) != count
            or not all(type(v) is bool for v in passed)
        ):
            raise Invalid()
        with self.tx(True) as t:
            user = t.one("SELECT role,active FROM users WHERE id=?", (uid,), True)
            if not user["active"] or user["role"] != "student":
                raise PermissionError()
            if not t.run(
                "INSERT INTO code_submissions VALUES(?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                (ticket[4], uid, p["slug"], source, sum(passed), count, elapsed, now()),
            ).rowcount:
                if offline and t.one(
                    "SELECT 1 FROM code_submissions WHERE uid=? AND id=?",
                    (uid, ticket[4]),
                ):
                    return dict(saved=True)
                raise Invalid()
            # Keep the original test positions. Neither student output nor inputs are needed.
            t.run("INSERT INTO submission_checks VALUES(?,?,?)",
                  (ticket[4], p["revision"], "".join("1" if ok else "0" for ok in passed)))
            xp = 0
            if all(passed) and self.reward(t, uid, "solve:" + p["slug"], p["xp"]):
                xp = p["xp"]
            if all(passed):
                self.finish_practice(t, uid, "code:" + p["slug"])
            return dict(
                id=ticket[4], xp=xp, passed=sum(passed), balance=self.code_wallet(t, uid)["balance"]
            )

    @staticmethod
    def require_lab(t, uid, lab):
        if lab.startswith("code:") and not t.one(
            "SELECT xp FROM rewards WHERE uid=? AND event=?", (uid, "solve:" + lab[5:])
        ):
            raise Invalid()

    def leaderboard(self):
        day = now() // 86400
        board = {}
        days = defaultdict(set)
        with self.tx() as t:
            rows = t.all(
                """SELECT u.id,u.name,r.day,r.xp,r.event FROM users u JOIN rewards r ON r.uid=u.id
            WHERE u.active=1 AND u.role='student' ORDER BY u.id"""
            )
        for r in rows:
            uid = r["id"]
            entry = board.setdefault(
                uid, dict(name=r["name"], solved=0, xp=6, study=0, streak=0)
            )
            entry["xp"] += r["xp"]
            entry["solved"] += r["event"].startswith("solve:")
            if r["event"].startswith(("quiz:", "typing:")):
                entry["study"] += r["xp"]
            if r["xp"] > 0:
                days[uid].add(r["day"])
        for uid, entry in board.items():
            current = day if day in days[uid] else day - 1
            while current in days[uid]:
                entry["streak"] += 1
                current -= 1
        return sorted(
            (e for e in board.values() if e["solved"] or e["study"]),
            key=lambda e: (
                -e["solved"],
                -e["streak"],
                -e["xp"],
                -e["study"],
                e["name"],
            ),
        )

    def lab_grades(self, user, slug):
        self.problem_for(slug)
        with self.tx() as check:
            actual = check.one(
                "SELECT role FROM users WHERE active=1 AND id=?", (user["id"],)
            )
        if (
            not actual
            or actual != dict(role=user["role"])
            or user["role"] not in ("owner", "instructor")
        ):
            raise PermissionError()
        with self.tx() as t:
            return t.all(
                """WITH ranked AS (
                    SELECT uid,passed,total,ROW_NUMBER() OVER (PARTITION BY uid ORDER BY
                        1.0*passed/NULLIF(total,0) DESC,created DESC,id DESC) AS seq
                    FROM code_submissions WHERE problem=? AND total>0
                )
                SELECT DISTINCT c.id,c.title,u.id AS learner,u.name,s.passed AS score,s.total
                FROM courses c JOIN modules m ON m.cid=c.id JOIN lessons l ON l.mid=m.id
                JOIN enrollments e ON e.cid=c.id JOIN users u ON e.uid=u.id
                LEFT JOIN ranked s ON s.uid=u.id AND s.seq=1
                WHERE l.lab=? AND (c.owner=? OR ?=1)
                ORDER BY c.title,u.name,c.id,learner""",
                (slug, "code:" + slug, user["id"], int(user["role"] == "owner")),
            )

    def code_flags(self, user, slug):
        self.problem_for(slug)
        with self.tx() as check:
            actual = check.one(
                "SELECT role FROM users WHERE active=1 AND id=?", (user["id"],)
            )
        if (
            not actual
            or actual != dict(role=user["role"])
            or user["role"] not in ("owner", "instructor")
        ):
            raise PermissionError()
        with self.tx() as t:
            rows = t.all(
                """SELECT * FROM (
                SELECT s.*,u.name,ROW_NUMBER() OVER (
                    PARTITION BY s.uid ORDER BY s.created DESC,s.id DESC
                ) AS attempt_rank FROM code_submissions s JOIN users u ON u.id=s.uid
              WHERE s.problem=? AND s.passed=s.total AND (?=1 OR EXISTS(
              SELECT 1 FROM courses c JOIN enrollments e ON c.id=e.cid
              JOIN modules m ON m.cid=c.id JOIN lessons l ON l.mid=m.id
              WHERE c.owner=? AND e.uid=s.uid AND l.lab=?))
              ) AS ranked WHERE attempt_rank <= 3
              ORDER BY attempt_rank,created DESC,id DESC LIMIT 100""",
                (slug, int(user["role"] == "owner"), user["id"], "code:" + slug),
            )
        flags = []
        seen = []
        for row in rows:
            vectors = code_vectors(row["source"])
            best = 0.85
            match = None
            for other, prior in seen:
                if row["uid"] == other["uid"]:
                    continue
                score = code_similarity(vectors, prior)
                if score > best:
                    best, match = score, other
            if match is not None:
                flags.append((row, match, round(best * 100, 1)))
            seen.append((row, vectors))
        return flags
