"""Cross-tool learning records, available only to the enrolled learner."""

import json
import re
from datetime import date
from planner import pending, weekly_progress
from db import Invalid, Missing, key, now
from study_store import BUILTIN, WORDS, grade_plan


class FlowMixin:
    @staticmethod
    def deck_available(t, uid, deck, *, lock=False):
        return deck in BUILTIN or bool(
            t.one(
                "SELECT id FROM decks WHERE uid=? AND id=?",
                (uid, deck), lock,
            ) and t.one(
                "SELECT 1 FROM cards WHERE deck=? LIMIT 1", (deck,),
            )
        )

    @staticmethod
    def deck_pairs(t, deck):
        if deck in BUILTIN:
            pairs = [(ru, en) for k, ru, en, *_ in WORDS if k == deck]
        else:
            pairs = [
                (r["front"], r["back"])
                for r in t.all(
                    "SELECT front,back FROM cards WHERE deck=? ORDER BY id", (deck,)
                )
            ]
        return pairs

    def check_deck_access(self, t, uid, deck, lid):
        if lid:
            lesson = t.one(
                """SELECT l.lab FROM lessons l JOIN modules m ON l.mid=m.id
                JOIN courses c ON m.cid=c.id JOIN enrollments e ON c.id=e.cid
                WHERE e.uid=? AND c.state='published' AND l.id=?""",
                (uid, lid),
            )
            if not lesson or lesson["lab"] != "deck:" + deck:
                raise PermissionError()
        elif not self.deck_available(t, uid, deck):
            raise Missing()

    def start_deck(self, uid, deck, lid="", batch=None):
        with self.tx(True) as t:
            self.check_deck_access(t, uid, deck, lid)
            pairs = self.deck_pairs(t, deck)
            if not pairs:
                raise Invalid()
            import secrets

            if batch is None:
                items = secrets.SystemRandom().sample(pairs, min(len(pairs), 20))
            else:
                # Numbered sets are for personal practice only.
                if lid or not re.fullmatch(r"[0-9]{1,7}", str(batch)):
                    raise Invalid()
                offset = int(batch) * 20
                items = pairs[offset:offset+20]
                if not items:
                    raise Invalid()
            aid = key()
            self.compact_attempts(t, uid)
            mode = "deck:" + deck + ":" + lid
            t.run(
                "INSERT INTO attempts(id,uid,mode,payload,started) VALUES(?,?,?,?,?)",
                (aid, uid, mode, json.dumps(items), now()),
            )
            return aid

    def finish_practice(self, t, uid, lab, lid=""):
        # A separate lesson question always requires its own server check.
        t.run(
            """INSERT INTO completions(uid,lid)
            SELECT e.uid,l.id FROM enrollments e JOIN courses c ON c.id=e.cid
            JOIN modules m ON m.cid=c.id JOIN lessons l ON l.mid=m.id
            JOIN users u ON e.uid=u.id
            WHERE e.uid=? AND c.state='published' AND l.question='' AND l.lab=?
            AND (?='' OR l.id=?) AND u.active=1 AND u.role='student'
            ON CONFLICT DO NOTHING""",
            (uid, lab, lid, lid),
        )
        if (
            lid
            and lab.startswith("deck:")
            and t.one("SELECT 1 FROM completions WHERE uid=? AND lid=?", (uid, lid))
        ):
            self.record_check(t, uid, lid, "deck")
        for course in t.all(
            """SELECT DISTINCT m.cid FROM modules m
            JOIN lessons l ON l.mid=m.id JOIN completions d ON d.lid=l.id
            WHERE d.uid=? AND l.lab=? AND (?='' OR l.id=?)""",
            (uid, lab, lid, lid),
        ):
            self.issue_course(t, uid, course["cid"])

        from paths import progress

        progress(t, uid)

    @staticmethod
    def deadline(t, lid, value):
        if not value:
            t.run("DELETE FROM deadlines WHERE lid=?", (lid,))
            return
        try:
            day = date.fromisoformat(value).isoformat()
        except ValueError:
            raise Invalid() from None
        t.run(
            """INSERT INTO deadlines VALUES(?,?) ON CONFLICT(lid)
            DO UPDATE SET day=excluded.day""",
            (lid, day),
        )

    def today(self, uid):
        choices = list(self.problems().values())
        stamp = now()
        day = stamp // 86400
        with self.tx() as t:
            weekly = weekly_progress(t, uid, stamp)
            entries, _, overdue_count = pending(t, uid, stamp)
            upcoming = [item for item in entries if not item["overdue"]]
            late = [item for item in entries if item["overdue"]]
            counts = t.all(
                """SELECT d.id,d.title,count(*) n FROM decks d JOIN cards c ON c.deck=d.id
                LEFT JOIN study_reviews r ON r.uid=d.uid AND r.card=c.id
                WHERE d.uid=? AND COALESCE(r.due,0)<=? GROUP BY d.id,d.title ORDER BY d.title""",
                (uid, stamp),
            )
            future = {
                r["card"]
                for r in t.all(
                    "SELECT card FROM study_reviews WHERE uid=? AND due>?", (uid, stamp)
                )
            }
            days = {
                r["day"]
                for r in t.all(
                    "SELECT DISTINCT day FROM rewards WHERE uid=? AND xp>0", (uid,)
                )
            }
            term = t.one(
                "SELECT * FROM semesters WHERE uid=? ORDER BY created DESC,id LIMIT 1",
                (uid,),
            )
        for k, title in BUILTIN.items():
            n = sum(k + ":" + ru not in future for group, ru, *_ in WORDS if group == k)
            if n:
                counts.append(dict(id=k, title=title, n=n, builtin=True))
        if term:
            term.update(grade_plan(term["scale"], json.loads(term.pop("grades"))))
        streak = 0
        start = day if day in days else day - 1
        while start - streak in days:
            streak += 1
        return dict(
            weekly=weekly, deadlines=upcoming,
            overdue=late,
            overdue_count=overdue_count,
            due=counts,
            term=term,
            streak=streak,
            challenge=choices[day % len(choices)] if choices else None,
        )

    def offline_data(self, uid):
        with self.tx() as t:
            notes = t.all(
                "SELECT id,title,body,revision FROM notes WHERE uid=? ORDER BY updated DESC",
                (uid,),
            )
            cards = t.all(
                """SELECT d.title,c.id,c.deck,c.front,c.back FROM cards c
                JOIN decks d ON d.id=c.deck WHERE d.uid=? ORDER BY d.title,c.id""",
                (uid,),
            )
            reviews = {
                r["card"]: r["due"]
                for r in t.all("SELECT card,due FROM study_reviews WHERE uid=?", (uid,))
            }
        cards.extend(
            dict(title=BUILTIN[k], id=k + ":" + ru, deck=k, front=ru, back=en)
            for k, ru, en, *_ in WORDS
            if k in BUILTIN
        )
        for card in cards:
            card["due"] = reviews.get(card["id"], 0)
        return dict(
            uid=uid,
            notes=notes,
            cards=cards,
            problems=[
                dict(
                    {
                        k: p[k]
                        for k in (
                            "slug",
                            "title",
                            "task",
                            "starter",
                            "mode",
                            "revision",
                        )
                    },
                    testJSON=json.dumps(p["tests"]),
                )
                for p in self.problems().values()
            ],
        )

    def sync_study(self, uid, op, data):
        from core_store import field
        from study_store import schedule

        with self.tx(True) as t:
            if not t.run(
                "INSERT INTO sync_receipts VALUES(?,?,?) ON CONFLICT DO NOTHING",
                (uid, op, now()),
            ).rowcount:
                # Reconstruct the conflict response if the original reply
                # was lost. Only the owner can see the resulting note.
                if data.get("kind") == "note" and data.get("id") and t.one(
                    "SELECT 1 FROM notes WHERE id=? AND uid=?", (op, uid)
                ):
                    return dict(saved=True, conflict=True, copy_id=op)
                return dict(saved=True)
            if data.get("kind") == "note":
                title, body = field(data, "title"), field(data, "body", 30000)
                nid = data.get("id")
                if data.get("newNote") == "yes":
                    if not re.fullmatch("[0-9a-f]{32}", nid or ""):
                        raise Invalid()
                    if t.run(
                        "INSERT INTO notes(id,uid,title,body,updated) VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING",
                        (nid, uid, title, body, now()),
                    ).rowcount:
                        return dict(saved=True)
                if nid:
                    revision = data.get("revision", "")
                    if not revision.isdecimal() or len(revision) > 9:
                        raise Invalid()
                    if not t.one(
                        "SELECT 1 FROM notes WHERE uid=? AND id=?", (uid, nid), True
                    ):
                        raise Missing()
                    if t.run(
                        """UPDATE notes SET title=?,body=?,updated=?,revision=revision+1
                        WHERE id=? AND uid=? AND revision=?""",
                        (title, body, now(), nid, uid, int(revision)),
                    ).rowcount:
                        return dict(saved=True)
                    # Preserve both versions when another device changed the note.
                    title = title[:107] + " (offline)"
                # op is already scoped to this user by the sync endpoint.
                copy_id = op if nid else key()
                if not t.run(
                    "INSERT INTO notes(id,uid,title,body,updated) VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING",
                    (copy_id, uid, title, body, now()),
                ).rowcount:
                    raise Invalid()
                return dict(saved=True, conflict=bool(nid), copy_id=copy_id)
            if data.get("kind") != "card":
                raise Invalid()
            card, deck = field(data, "card", 160), field(data, "deck")
            if deck in BUILTIN:
                if not any(k == deck and card == k + ":" + ru for k, ru, *_ in WORDS):
                    raise Invalid()
            elif not t.one(
                """SELECT id FROM cards WHERE id=? AND deck=? AND EXISTS
                    (SELECT 1 FROM decks d WHERE d.id=cards.deck AND d.uid=?)""",
                (card, deck, uid), True,
            ):
                raise Missing()
            old = t.one(
                "SELECT * FROM study_reviews WHERE uid=? AND card=?", (uid, card), True
            )
            if old and (old["due"] > now() or str(old["due"]) != data.get("due")):
                return dict(saved=True, stale=True)
            if not t.run(
                """INSERT INTO study_reviews VALUES(?,?,?,?,?,?) ON CONFLICT(uid,card)
                DO UPDATE SET due=excluded.due,repetitions=excluded.repetitions,
                days=excluded.days,ease=excluded.ease WHERE study_reviews.due<=?""",
                (uid, card, *schedule(old, data.get("grade")), now()),
            ).rowcount:
                # Another client may have finished the first review while
                # this transaction was waiting to insert the same card.
                return dict(saved=True, stale=True)
            t.run(
                "INSERT INTO recall_events VALUES(?,?,?,?)",
                (key(), uid, now(), int(data["grade"])),
            )
            return dict(saved=True)
