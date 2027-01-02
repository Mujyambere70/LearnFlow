"""Private study records. The course access predicate is shared by every tool."""

import hashlib
import json
import math
import re
import secrets
from collections import Counter
from contextlib import nullcontext
from decimal import Decimal, ROUND_HALF_UP, ROUND_CEILING
from difflib import SequenceMatcher
from pathlib import Path
from core_store import field
from sql_params import postgres_sql
from db import Invalid, Missing, key, now
from similarity import compare


class SemesterConflict(Invalid):
    """The original semester has been updated or removed."""


def semester_version(term):
    content = json.dumps([term[k] for k in ("id", "title", "scale", "grades")])
    return hashlib.sha256(content.encode()).hexdigest()


class NoteConflict(Invalid):
    """A newer version of the learner's own note exists."""


def replace_note(t, uid, nid, revision, title, body, stamp):
    """Lock the current text before recording it. Offline and online saves use the same path."""
    current = t.one("SELECT * FROM notes WHERE uid=? AND id=?", (uid,nid), True)
    if not current:
        raise Missing()
    if current["revision"] != revision:
        return False
    if (title, body) != (current["title"], current["body"]) and t.one(
        "SELECT 1 FROM note_history_settings WHERE nid=? AND uid=?", (nid,uid)
    ):
        t.run("INSERT INTO note_versions(nid,revision,title,body,updated) VALUES(?,?,?,?,?)",
              (nid,revision,current["title"],current["body"],current["updated"]))
        t.run("""DELETE FROM note_versions WHERE nid=? AND revision NOT IN (
                 SELECT revision FROM note_versions WHERE nid=? ORDER BY revision DESC LIMIT 5)""",
              (nid,nid))
    t.run("""UPDATE notes SET title=?,body=?,updated=?,revision=revision+1
             WHERE id=? AND uid=?""", (title,body,stamp,nid,uid))
    return True


WORDS = json.loads(
    Path(__file__).with_name("study_words.json").read_text(encoding="utf-8")
)
BUILTIN = {"academic": "Academic", "everyday": "Everyday"}
SCALES = {
    "us": "US · 4.0",
    "ru": "Russia · 5.0",
    "percent": "Percentage",
    "ects": "ECTS",
}
MAXIMUM = {"us": 4, "ru": 5, "percent": 100, "ects": 100}
TRIVIA = {
    "general": [
        ("How many days are in a leap year?", "366"),
        ("How many minutes are in two hours?", "120"),
        ("How many continents in the seven-continent model?", "7"),
        ("How many months are in a year?", "12"),
    ],
    "academic": [
        ("What is the median of 3, 5 and 10?", "5"),
        ("How many bits are in a byte?", "8"),
        ("What is the square root of 144?", "12"),
        ("What is 25% of 80?", "20"),
    ],
}
PASSAGES = {
    "en": "Learning a language takes patience. Read a page each morning and write down three new words.",
    "ru": "Изучение языка требует терпения. Читайте по странице каждое утро и записывайте три новых слова.",
}
STOP = set(
    "the of on are was in is but for to this from and with that you have can not our как при для или это его что она они был будет этом чтобы после так под над".split()
)


def summarize(text):
    sentences = list(
        dict.fromkeys(
            x.strip()
            for x in re.split(r"(?<=[.!?。！？])\s+|\n+|(?<=[。！？])", text)
            if x.strip()
        )
    )
    if not sentences:
        raise Invalid()
    counts = [
        Counter(w for w in re.findall(r"\w{2,}", x.casefold()) if w not in STOP)
        for x in sentences
    ]
    df = Counter(w for c in counts for w in c)
    ranked = []
    for i, c in enumerate(counts):
        weights = {
            k: (1 + math.log(v)) * (1 + math.log((1 + len(counts)) / (1 + df[k])))
            for k, v in c.items()
        }
        score = sum(weights.values()) / math.sqrt(max(1, sum(c.values())))
        term = max(weights, key=weights.get) if weights else sentences[i][:30]
        ranked.append((score, i, term))
    size = min(5, max(3, math.ceil(len(sentences) / 4)))
    chosen = sorted(ranked, key=lambda row: (-row[0], row[1]))[:size]
    return [
        (
            re.sub(
                r"(?<!\w)" + re.escape(term) + r"(?!\w)",
                "____",
                sentences[i],
                flags=re.I,
            ),
            sentences[i],
        )
        for _, i, term in sorted(chosen, key=lambda row: row[1])
    ]


def schedule(old, grade):
    if grade not in ("1", "3", "4", "5"):
        raise Invalid()
    q = int(grade)
    reps = old["repetitions"] if old else 0
    ease = old["ease"] if old else 250
    days = (
        1
        if q < 3 or reps == 0
        else 6 if reps == 1 else min(36500, round(old["days"] * ease / 100))
    )
    return (
        now() + days * 86400,
        0 if q < 3 else reps + 1,
        days,
        max(130, ease + 10 - (5 - q) * (8 + (5 - q) * 2)),
    )


def decimal(value, top):
    raw = str(value).strip().replace(",", ".")
    if not re.fullmatch(r"\d{1,4}(?:\.\d{1,3})?", raw):
        raise Invalid()
    x = Decimal(raw)
    if x > top:
        raise Invalid()
    return x


def rounded(x):
    return str(x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def grade_plan(scale, rows, target="", remaining=""):
    if scale not in SCALES or not 1 <= len(rows) <= 60:
        raise Invalid()
    top = MAXIMUM[scale]
    total = points = Decimal(0)
    for title, grade, weight in rows:
        if not title.strip() or len(title) > 120 or "\x00" in title:
            raise Invalid()
        w = decimal(weight, 500)
        if not w:
            raise Invalid()
        if scale == "ects":
            g = {"A": 95, "B": 85, "C": 75, "D": 65, "E": 55, "FX": 45, "F": 0}.get(
                grade.strip().upper()
            )
            if g is None:
                raise Invalid()
        else:
            g = decimal(grade, top)
        if scale == "ru" and g not in (2, 3, 4, 5):
            raise Invalid()
        points += g * w
        total += w
    avg = points / total
    result = dict(
        average=rounded(avg),
        points=points,
        credits=total,
        letter=None,
        required=None,
        possible=True,
    )
    if scale in ("percent", "ects"):
        result["letter"] = next(
            k
            for a, k in [
                (90, "A"),
                (80, "B"),
                (70, "C"),
                (60, "D"),
                (50, "E"),
                (40, "FX"),
                (0, "F"),
            ]
            if avg >= a
        )
    if target or remaining:
        result.update(grade_target(scale, total, points, target, remaining))
    return result


def grade_target(scale, total, points, target, remaining):
    top = MAXIMUM[scale]
    aim = decimal(target, top)
    future = decimal(remaining, 1000)
    floor = Decimal(2 if scale == "ru" else 0)
    if not future or aim < floor:
        raise Invalid()
    need = (aim * (total + future) - points) / future
    # Rounding down could leave the student short of the target.
    required = max(floor, need).quantize(Decimal("0.01"), rounding=ROUND_CEILING)
    return dict(required=str(required), possible=need <= top)


def typing_score(expected, actual, seconds):
    errors = Counter()
    spans = []
    correct = 0
    for op, a, b, x, y in SequenceMatcher(
        None, expected, actual, autojunk=False
    ).get_opcodes():
        spans.append((expected[a:b] or actual[x:y], op != "equal"))
        if op == "equal":
            correct += b - a
        else:
            errors.update(expected[a:b])
            errors.update(actual[x + (b - a) : y])
    return dict(
        wpm=round(correct * 12 / max(seconds, 1), 1),
        accuracy=round(100 * correct / max(1, correct + sum(errors.values())), 1),
        errors=errors.most_common(),
        spans=spans,
    )


class StudyMixin:
    def study_courses(self, uid):
        with self.tx() as t:
            return t.all(
                """SELECT c.id,c.title, EXISTS(
     SELECT 1 FROM modules m JOIN lessons l ON l.mid=m.id JOIN files f ON f.lid=l.id
     WHERE m.cid=c.id AND l.question<>'' AND f.kind='assessment' AND f.content NOT LIKE '!final%'
     ) AS has_choices, (
     SELECT count(*) FROM modules m JOIN lessons l ON l.mid=m.id
     WHERE m.cid=c.id AND l.question<>'' AND NOT EXISTS
     (SELECT 1 FROM files f WHERE f.lid=l.id AND f.kind='assessment' AND f.content LIKE '!final%')) AS has_quiz FROM courses c LEFT JOIN enrollments e ON c.id=e.cid AND e.uid=?
     WHERE c.state='published' AND (e.uid IS NOT NULL OR (c.owner=? AND EXISTS
     (SELECT 1 FROM users u WHERE u.id=c.owner AND u.role IN ('instructor','owner')))) ORDER BY c.title""",
                (uid, uid),
            )

    def course_material(self, uid, cid):
        with self.tx() as t:
            rows = t.all(
                """SELECT l.title,l.notes FROM lessons l JOIN modules m ON m.id=l.mid
   JOIN courses c ON c.id=m.cid LEFT JOIN enrollments e ON e.cid=c.id AND e.uid=?
   LEFT JOIN catalog_order qo ON qo.kind='quiz' AND qo.item=l.id
   WHERE c.id=? AND c.state='published' AND (e.uid IS NOT NULL OR (c.owner=? AND EXISTS
   (SELECT 1 FROM users u WHERE u.id=c.owner AND u.role IN ('instructor','owner'))))
   ORDER BY COALESCE(qo.featured,0) DESC,COALESCE(qo.pos,10000),m.pos,l.pos,l.id""",
                (uid, cid, uid),
            )
            if not rows:
                raise PermissionError()
            return rows

    def decks(self, uid):
        with self.tx() as t:
            return [dict(id=k, title=v, cid=None) for k, v in BUILTIN.items()] + t.all(
                "SELECT * FROM decks WHERE uid=? ORDER BY title", (uid,)
            )

    def new_deck(self, uid, data, pairs=()):
        title = field(data, "title", 80)
        cid = data.get("cid") or None
        if cid and cid not in {r["id"] for r in self.study_courses(uid)}:
            raise PermissionError()
        deck = key()
        with self.tx(True) as t:
            if not t.run(
                "INSERT INTO decks VALUES(?,?,?,?) ON CONFLICT DO NOTHING",
                (deck, uid, title, cid),
            ).rowcount:
                raise Invalid()
            for front, back in pairs:
                t.run(
                    "INSERT INTO cards VALUES(?,?,?,?) ON CONFLICT DO NOTHING",
                    (key(), deck, front, back),
                )
            return deck

    def dictionary_card(self, uid, data):
        word = field(data, "word")
        for _, ru, en, *_ in WORDS:
            if word == ru:
                return self.add_card(
                    uid, {"deck": field(data, "deck"), "front": ru, "back": en}
                )
        raise Invalid()

    def add_card(self, uid, data):
        with self.tx(True) as t:
            deck = field(data, "deck")
            if not t.one("SELECT id FROM decks WHERE uid=? AND id=?", (uid, deck)):
                raise PermissionError()
            if not t.run(
                "INSERT INTO cards VALUES(?,?,?,?) ON CONFLICT DO NOTHING",
                (key(), deck, field(data, "front", 500), field(data, "back", 3000)),
            ).rowcount:
                raise Invalid()
            return deck

    def manage_card(self, uid, deck, card, data=None):
        with self.tx(data is not None) as t:
            if not t.one("SELECT id FROM decks WHERE uid=? AND id=?", (uid, deck), data is not None):
                raise Missing()
            if t.one("SELECT 1 FROM lessons WHERE lab=?", ("deck:"+deck,)):
                raise PermissionError()
            row = t.one("SELECT * FROM cards WHERE id=? AND deck=?", (card, deck), data is not None)
            if not row:
                raise Missing()
            if data is None:
                return row
            if data.get("action") == "delete" and data.get("confirm") == "yes":
                t.run("DELETE FROM cards WHERE id=? AND deck=?", (card,deck))
            elif data.get("action") == "edit":
                front, back = (field(data, k, 30000) for k in ("front", "back"))
                if (front,back) == (row["front"],row["back"]):
                    return
                # A new ID prevents old offline ratings from applying to new content.
                t.run("UPDATE cards SET id=?,front=?,back=? WHERE id=? AND deck=?",
                      (key(),front,back,card,deck))
            else:
                raise Invalid()
            t.run("DELETE FROM study_reviews WHERE uid=? AND card=?", (uid,card))

    def deck_cards(self, uid, deck, term=""):
        decks = self.decks(uid)
        selected = next((d for d in decks if d["id"] == deck), None)
        if not selected:
            raise Missing()
        with self.tx() as t:
            cards = (
                [
                    dict(id=deck + ":" + ru, front=ru, back=en)
                    for k, ru, en, *_ in WORDS
                    if k == deck
                ]
                if deck in BUILTIN
                else t.all("SELECT * FROM cards WHERE deck=? ORDER BY id", (deck,))
            )
            reviews = {
                r["card"]: r
                for r in t.all("SELECT * FROM study_reviews WHERE uid=?", (uid,))
            }
        for c in cards:
            c["due"] = reviews.get(c["id"], {}).get("due", 0)
        cards.sort(key=lambda c: c["due"])
        due = [c for c in cards if c["due"] <= now()]
        return dict(
            decks=decks,
            selected=selected,
            cards=cards,
            due=due,
            term=term,
            words=[
                w
                for w in WORDS
                if term.casefold().replace("ё", "е")
                in " ".join(w[1:]).casefold().replace("ё", "е")
            ],
        )

    def rate_card(self, uid, data):
        deck = field(data, "deck")
        card = field(data, "card", 160)
        with self.tx(True) as t:
            if deck in BUILTIN:
                if not any(k == deck and card == k + ":" + ru for k, ru, *_ in WORDS):
                    raise Invalid()
            elif not t.one("""SELECT id FROM cards WHERE id=? AND deck=? AND EXISTS
                        (SELECT 1 FROM decks d WHERE d.id=cards.deck AND d.uid=?)""", (card,deck,uid), True):
                raise Missing()
            old = t.one(
                "SELECT * FROM study_reviews WHERE uid=? AND card=?", (uid, card), True
            )
            args = schedule(old, data.get("grade"))
            if not t.run(
                """INSERT INTO study_reviews VALUES(?,?,?,?,?,?) ON CONFLICT(uid,card) DO UPDATE SET
   due=excluded.due,repetitions=excluded.repetitions,days=excluded.days,ease=excluded.ease WHERE study_reviews.due<=?""",
                (uid, card, *args, now()),
            ).rowcount:
                raise Invalid()
            t.run(
                "INSERT INTO recall_events VALUES(?,?,?,?)",
                (key(), uid, now(), int(data["grade"])),
            )
        return deck

    def search_notes(self, uid, query, page):
        # Use a server cursor on PostgreSQL so a search through long notes
        # does not buffer every private document in the web process.
        needle = query.casefold().replace("ё", "е")
        matches = []
        offset = page * 15
        with self.tx() as t:
            sql = """SELECT id,title,body,updated,revision FROM notes WHERE uid=?
                     ORDER BY updated DESC,id"""
            if t.pg:
                cursor = t.conn.cursor(name="note_search")
                cursor.itersize = 25
                cursor.execute(postgres_sql(sql)[0], (uid,))
            else:
                cursor = t.run(sql, (uid,))
            try:
                for record in cursor:
                    row = dict(record)
                    body = row.pop("body")
                    index = body.casefold().replace("ё", "е").find(needle)
                    if index < 0 and needle not in row["title"].casefold().replace("ё", "е"):
                        continue
                    if offset:
                        offset -= 1
                        continue
                    start = max(0, index-45)
                    row["excerpt"] = ("…" if start else "") + body[start:start+200]
                    if start+200 < len(body):
                        row["excerpt"] += "…"
                    matches.append(row)
                    if len(matches) == 16:
                        break
            finally:
                cursor.close()
        return matches[:15], len(matches)>15

    def selected_notes(self, uid, choices):
        if not 1 <= len(choices) <= 15:
            raise Invalid()
        selected = []
        seen = set()
        with self.tx() as t:
            for choice in choices:
                nid, _, revision = choice.rpartition(":")
                if not nid or len(nid)>64 or "\x00" in nid or nid in seen:
                    raise Invalid()
                seen.add(nid)
                row = t.one("SELECT title,body,revision FROM notes WHERE id=? AND uid=?",
                            (nid,uid))
                if not row:
                    raise Missing()
                if str(row["revision"]) != revision:
                    raise NoteConflict()
                selected.append(row)
        return selected

    def notebook(self, uid, nid=None):
        with self.tx() as t:
            note = (
                t.one("SELECT * FROM notes WHERE uid=? AND id=?", (uid, nid))
                if nid
                else {}
            )
            if note is None:
                raise Missing()
            return dict(
                note=note,
                notes=t.all(
                    "SELECT id,title FROM notes WHERE uid=? ORDER BY updated DESC,id",
                    (uid,),
                ),
            )

    def note_history(self, uid, nid, form=None):
        with self.tx(form is not None) as t:
            note = t.one("SELECT * FROM notes WHERE id=? AND uid=?", (nid,uid), form is not None)
            if not note:
                raise Missing()
            settings = t.one("SELECT token FROM note_history_settings WHERE nid=? AND uid=?", (nid,uid))
            token = settings["token"] if settings else ""
            if form is None:
                rows = t.all("""SELECT * FROM note_versions WHERE nid=? ORDER BY revision DESC LIMIT 5""",
                             (nid,)) if settings else []
                return dict(note=note, versions=rows, history_token=token)
            if form.get("revision") != str(note["revision"]) or form.get("history_token") != token:
                raise NoteConflict()
            action = form.get("action")
            if action == "enable" and not settings:
                t.run("INSERT INTO note_history_settings(nid,uid,token) VALUES(?,?,?)", (nid,uid,key()))
            elif action == "disable" and settings and form.get("confirm") == "yes":
                t.run("DELETE FROM note_history_settings WHERE nid=? AND uid=?", (nid,uid))
            elif action == "restore" and settings:
                if not re.fullmatch(r"[1-9][0-9]{0,8}", form.get("version","")):
                    raise Invalid()
                version = int(form["version"])
                old = t.one("SELECT title,body FROM note_versions WHERE nid=? AND revision=?", (nid,version))
                if not old:
                    raise Missing()
                if not replace_note(t,uid,nid,note["revision"],old["title"],old["body"],now()):
                    raise NoteConflict()
            else:
                raise Invalid()

    def save_note(self, uid, data):
        nid = None if data.get("action") == "copy" else data.get("id")
        fields = (field(data, "title"), field(data, "body", 30000), now())
        with self.tx(True) as t:
            if nid:
                revision = str(data.get("revision"))
                if not re.fullmatch(r"[1-9][0-9]{0,8}", revision):
                    raise Invalid()
                try:
                    saved = replace_note(t, uid, nid, int(revision), *fields)
                except Missing:
                    raise Invalid() from None
                if not saved:
                    raise NoteConflict()
            else:
                nid = key()
                t.run(
                    "INSERT INTO notes(id,uid,title,body,updated) VALUES(?,?,?,?,?)",
                    (nid, uid, *fields),
                )
            return nid

    @staticmethod
    def archive_writing(t, uid, draft):
        digest = hashlib.sha256(draft.encode()).hexdigest()
        t.run("""INSERT INTO essays VALUES(?,?,?,?,?)
                 ON CONFLICT(uid,digest) DO NOTHING""", (key(), uid, draft, now(), digest))
        return t.one("SELECT id FROM essays WHERE uid=? AND digest=?", (uid,digest))["id"]

    def saved_writing(self, uid, draft_id):
        with self.tx() as t:
            row = t.one("SELECT id,body,created FROM essays WHERE uid=? AND id=?", (uid,draft_id))
            if not row:
                raise Missing()
            return row

    def writing(self, uid, data):
        draft = field(data, "body", 30000)
        if data.get("action") == "save_draft":
            with self.tx(True) as t:
                return self.archive_writing(t, uid, draft)
        if not re.search(r"\w", draft):
            raise Invalid()
        if data.get("action") == "generate":
            return self.new_deck(uid, data, summarize(draft))
        if data.get("action") == "summary":
            return dict(summary=summarize(draft))
        sources = []
        refs = field(data, "reference", 30000, True)
        if refs:
            sources.extend(
                (("Reference", i), r)
                for i, r in enumerate(re.split(r"\n\s*\n", refs), 1)
                if r.strip()
            )
        if data.get("cid"):
            sources.extend(
                (r["title"], r["notes"]) for r in self.course_material(uid, data["cid"])
            )
        with self.tx(True) as t:
            prior = t.all(
                "SELECT body FROM essays WHERE uid=? ORDER BY created DESC,id LIMIT 30",
                (uid,),
            )
            sources.extend((("Draft", i), r["body"]) for i, r in enumerate(prior, 1))
            if data.get("archive"):
                self.archive_writing(t, uid, draft)
        if not sources:
            return dict(no_sources=True)
        scores, parts, original = compare(draft, sources)
        return dict(scores=scores, parts=parts, original=original)

    def topics(self, uid):
        with self.tx() as t:
            return t.all("""SELECT topic,count(*) total FROM questions
                            WHERE uid=? GROUP BY topic ORDER BY topic""", (uid,))

    def open_practice(self, uid):
        # Only show active, untimed work. Recheck access again when it opens.
        with self.tx() as t:
            rows = t.run("""SELECT a.id,a.mode,a.started FROM attempts a
                WHERE a.uid=? AND a.finished IS NULL AND a.started>=?
                AND (a.mode='topic' OR a.mode LIKE 'topic:%' OR a.mode LIKE 'course:%' OR a.mode LIKE 'deck:%')
                ORDER BY a.started DESC,a.id DESC""", (uid, now()-86400))
            available = []
            for row in rows:
                try:
                    quiz = self.attempt(uid, row["id"], tx=t)
                except (Missing, PermissionError):
                    continue
                if quiz["questions"]:
                    available.append(dict(row, prompt=quiz["questions"][0][:80]))
                    if len(available) == 5:
                        break
            return available

    def add_question(self, uid, data):
        with self.tx(True) as t:
            t.run(
                """INSERT INTO questions VALUES(?,?,?,?,?) ON CONFLICT(uid,topic,question)
   DO UPDATE SET answer=excluded.answer""",
                (
                    key(),
                    uid,
                    field(data, "topic", 80),
                    field(data, "question", 400),
                    field(data, "answer", 200),
                ),
            )

    @staticmethod
    def compact_attempts(t, uid):
        cutoff = now() - 86400
        t.run("DELETE FROM attempts WHERE uid=? AND finished IS NULL AND started<?", (uid, cutoff))
        # Keep aggregate scores, without retaining old questions or answer keys.
        t.run("""UPDATE attempts SET payload='[]' WHERE uid=? AND finished<?
                 AND payload<>'[]'""", (uid, cutoff))

    @staticmethod
    def practice_items(t, uid, cid, batch=0, prompts=None):
        if not t.one("""SELECT 1 FROM courses c WHERE c.id=? AND c.state='published'
            AND (EXISTS (SELECT 1 FROM enrollments e WHERE e.cid=c.id AND e.uid=?)
            OR (c.owner=? AND EXISTS (SELECT 1 FROM users u WHERE u.id=c.owner
            AND u.role IN ('instructor','owner'))))""", (cid, uid, uid)):
            raise PermissionError()
        sql = """SELECT l.question,l.answer FROM lessons l JOIN modules m ON m.id=l.mid
            LEFT JOIN catalog_order qo ON qo.kind='quiz' AND qo.item=l.id
            WHERE m.cid=? AND l.question<>'' AND NOT EXISTS
            (SELECT 1 FROM files f WHERE f.lid=l.id AND f.kind='assessment' AND f.content LIKE '!final%')"""
        if prompts is None:
            rows = t.all(sql + """
                ORDER BY COALESCE(qo.featured,0) DESC,COALESCE(qo.pos,10000),m.pos,m.id,l.pos,l.id
                LIMIT 20 OFFSET ?""", (cid, batch * 20))
        else:
            # Only fetch the questions on this attempt. It stays valid after
            # reordering, but removing an item or changing its key invalidates it.
            if not 1 <= len(prompts) <= 20:
                raise Missing()
            rows = t.all(sql + """ AND l.question IN (?,?,?,?,?,?,?,?,?,?,
                                                      ?,?,?,?,?,?,?,?,?,?)""",
                         (cid, *prompts, *([None] * (20-len(prompts)))))
        return [(r["question"], r["answer"]) for r in rows]

    def start_attempt(self, uid, data):
        mode = field(data, "mode")
        batch = 0
        if mode in ("course", "topic") and "selection" in data:
            position, separator, name = data["selection"].partition(":")
            if not separator or not re.fullmatch(r"[0-9]{1,7}", position):
                raise Invalid()
            batch = int(position)
            data = {"cid" if mode == "course" else "topic": name}
        if mode == "course":
            cid = field(data, "cid")
            with self.tx() as t:
                items = self.practice_items(t, uid, cid, batch)
            mode = "course:" + cid
        elif mode == "topic":
            topic = field(data, "topic", 80)
            mode = "topic:" + topic
            with self.tx() as t:
                items = [
                    (r["question"], r["answer"])
                    for r in t.all(
                        """SELECT question,answer FROM questions WHERE uid=? AND topic=?
                           ORDER BY question,id LIMIT 20 OFFSET ?""",
                        (uid, topic, batch*20),
                    )
                ]
        elif mode in TRIVIA:
            items = secrets.SystemRandom().sample(TRIVIA[mode], 3)
        elif mode in PASSAGES:
            items = [(PASSAGES[mode], "")]
        else:
            raise Invalid()
        if not items:
            raise Invalid()
        attempt = key()
        with self.tx(True) as t:
            self.compact_attempts(t, uid)
            t.run(
                "INSERT INTO attempts(id,uid,mode,payload,started) VALUES(?,?,?,?,?)",
                (attempt, uid, mode, json.dumps(items[:20]), now()),
            )
        return attempt

    def attempt_material(self, t, uid, mode, items):
        if mode.startswith("topic:"):
            prompts = [q for q, _ in items]
            if not 1 <= len(prompts) <= 20:
                raise Missing()
            pairs = t.all("""SELECT question,answer FROM questions WHERE uid=? AND topic=?
                         AND question IN (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                          (uid, mode[6:], *prompts, *([None] * (20-len(prompts)))))
            return {(r["question"],r["answer"]) for r in pairs}
        if mode.startswith("course:"):
            return set(self.practice_items(t, uid, mode.split(":", 1)[1],
                                           prompts=[q for q, _ in items]))
        if mode.startswith("deck:"):
            _, deck, lid = mode.split(":")
            self.check_deck_access(t, uid, deck, lid)
            return set(self.deck_pairs(t, deck))
        # Legacy course attempts lack an enrollment reference.
        raise Missing()

    def retry_missed(self, uid, aid):
        # Only written course and personal topic sets may be shortened. Lesson decks must
        # always use the complete assigned sample to earn completion credit.
        with self.tx(True) as t:
            row = t.one("""SELECT mode,payload,result FROM attempts
                         WHERE uid=? AND id=? AND finished>=? AND (mode LIKE 'course:%' OR mode LIKE 'topic:%')""",
                        (uid, aid, now()-86400))
            if not row:
                raise Missing()
            old = json.loads(row["payload"])
            correct = json.loads(row["result"])["correct"]
            if not old or len(old) != len(correct):
                raise Missing()
            current = self.attempt_material(t, uid, row["mode"], old)
            answers = {}
            for prompt, answer in current:
                answers.setdefault(prompt, set()).add(answer)
            retry = []
            for (prompt, _), passed in zip(old, correct):
                if not passed:
                    if len(answers.get(prompt, ())) != 1:
                        raise Missing()
                    retry.append((prompt, next(iter(answers[prompt]))))
            if not retry:
                raise Invalid()
            new_id = key()
            self.compact_attempts(t, uid)
            t.run("INSERT INTO attempts(id,uid,mode,payload,started) VALUES(?,?,?,?,?)",
                  (new_id, uid, row["mode"], json.dumps(retry), now()))
            return new_id

    def attempt(self, uid, aid, data=None, *, reuse_finished=False, tx=None):
        with (nullcontext(tx) if tx else self.tx(data is not None)) as t:
            a = t.one(
                "SELECT * FROM attempts WHERE uid=? AND id=?",
                (uid, aid),
                data is not None,
            )
            if not a:
                raise Missing()
            mode = a["mode"]
            items = json.loads(a["payload"])
            elapsed = now() - a["started"]
            if a["finished"] is None and elapsed > 86400:
                raise Missing()
            if a["finished"] is not None and a["finished"] < now()-86400:
                items = []
            if items and (mode == "course" or mode.startswith(("course:", "deck:", "topic:"))):
                try:
                    current = self.attempt_material(t, uid, mode, items)
                    if a["finished"] is None:
                        if not all(tuple(pair) in current for pair in items):
                            raise Missing()
                    elif not {q for q, _ in items}.issubset({q for q, _ in current}):
                        items = []
                except (PermissionError, Missing):
                    if a["finished"] is None:
                        raise
                    # Keep a completed score private to its learner after a source is removed.
                    items = []
            result = json.loads(a["result"]) if a["result"] else None
            retryable = False
            if items and result and mode.startswith(("course:", "topic:")) and a["finished"] >= now()-86400:
                counts = Counter(q for q, _ in current)
                missed = [q for (q, _), ok in zip(items, result["correct"]) if not ok]
                retryable = bool(missed) and all(counts[q] == 1 for q in missed)
            timed = mode in TRIVIA
            typing = mode in PASSAGES
            if data is not None:
                if a["finished"] is not None:
                    if reuse_finished:
                        return aid
                    raise Invalid()
                if typing:
                    typed = data.get("typed", "")
                    if not typed.strip() or len(typed) > 500 or "\0" in typed:
                        raise Invalid()
                    result = typing_score(items[0][0], typed, elapsed)
                else:
                    correct = [
                        data.get("answer" + str(i), "").strip().casefold()
                        == v.casefold()
                        for i, (_, v) in enumerate(items)
                    ]
                    result = dict(
                        score=0 if timed and elapsed > 60 else sum(correct),
                        expired=timed and elapsed > 60,
                        correct=correct,
                    )
                if not t.run(
                    """UPDATE attempts SET result=?,finished=?,payload=?
                       WHERE uid=? AND id=? AND finished IS NULL""",
                    (json.dumps(result), now(), json.dumps([(q, "") for q, _ in items]), uid, aid),
                ).rowcount:
                    raise Invalid()
                if mode.startswith("deck:") and all(result["correct"]):
                    _, deck, lid = mode.split(":")
                    if lid:
                        self.reward(t, uid, "pass:" + lid + ":deck:" + deck, 0)
                        self.finish_practice(t, uid, "deck:" + deck, lid)
                if not typing:
                    t.run(
                        "INSERT INTO quiz_events VALUES(?,?,?,?)",
                        (
                            aid,
                            uid,
                            now(),
                            int(not result["expired"] and all(result["correct"])),
                        ),
                    )
                self.study_reward(t, uid, mode, result)
                return aid
            return dict(
                id=aid,
                questions=[x[0] for x in items],
                preview=(
                    items if not a["finished"] and mode.startswith("deck:") and mode.endswith(":") else []
                ),
                mode=mode,
                typing=typing,
                timed=timed,
                left=max(0, 60 - elapsed),
                retryable=retryable,
                result=result,
            )

    @staticmethod
    def current_term(t, uid, data):
        term = t.one("SELECT * FROM semesters WHERE uid=? AND id=?",
                     (uid, field(data, "term")), True)
        if not term or semester_version(term) != data.get("version"):
            raise SemesterConflict()
        return term["id"]

    def grades(self, uid, data):
        if data.get("action") == "delete":
            if data.get("confirm") != "yes":
                raise Invalid()
            with self.tx(True) as t:
                tid = self.current_term(t, uid, data)
                t.run("DELETE FROM semesters WHERE uid=? AND id=?", (uid, tid))
            return {}
        scale = field(data, "scale")
        columns = [data.getlist(k) for k in ("subject", "grade", "credits")]
        if len({len(c) for c in columns}) != 1:
            raise Invalid()
        rows = [r for r in zip(*columns) if any(x.strip() for x in r)]
        result = grade_plan(scale, rows, data.get("target"), data.get("remaining"))
        if data.get("action") == "update":
            with self.tx(True) as t:
                tid = self.current_term(t, uid, data)
                t.run("""UPDATE semesters SET title=?,scale=?,grades=?
                         WHERE uid=? AND id=?""",
                      (field(data, "title"), scale, json.dumps(rows), uid, tid))
        elif data.get("action") == "save":
            with self.tx(True) as t:
                if not t.run(
                    "INSERT INTO semesters VALUES(?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                    (key(), uid, field(data, "title"), scale, json.dumps(rows), now()),
                ).rowcount:
                    raise Invalid()
        return dict(plan=result, rows=rows)

    def grade_overview(self, uid):
        history = self.history(uid)
        totals = {}
        for term in history:
            group = totals.setdefault(
                term["scale"], {"credits": Decimal(0), "points": Decimal(0)}
            )
            group["credits"] += term["credits"]
            group["points"] += term["points"]
        for group in totals.values():
            group["average"] = rounded(group["points"] / group["credits"])
        return dict(history=history, totals=totals)

    def history(self, uid):
        with self.tx() as t:
            terms = t.all(
                "SELECT * FROM semesters WHERE uid=? ORDER BY created DESC,id", (uid,)
            )
        for term in terms:
            term["version"] = semester_version(term)
            term["rows"] = json.loads(term.pop("grades"))
            term.update(grade_plan(term["scale"], term["rows"]))
        return terms
