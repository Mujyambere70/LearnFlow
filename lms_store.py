import base64
from contextlib import closing
from db import postgres_sql
import hmac
import course_quiz
import python_track
import theory
import lesson_media
from io import BytesIO
from urllib.parse import urlsplit
from PIL import Image, UnidentifiedImageError
from db import Missing, key, now, Invalid
from core_store import field, number
from i18n import LANGS
from cms_store import mark_course_edit

CLIPS = {
    "variables": "Variables and values", "lists": "Sum a week of study",
    "decisions": "Check a study goal", "loops": "Count focused sessions",
    "functions": "Write a reusable function", "planner": "Project: a weekly planner",
    "median": "Mean and outliers", "chart": "Choose a chart",
    "research": "Find the research question", "change": "Describe a change",
}

ALL_CLIPS = CLIPS | python_track.CLIP_NAMES

LEVELS = ("Beginner", "Intermediate", "Advanced")


class BuilderConflict(Invalid):
    """The course changed since this form was opened."""


def edit_version(t, cid):
    row = t.one("SELECT version FROM course_edits WHERE cid=?", (cid,))
    return row["version"] if row else "initial"


def upload(file, kind):
    if not file or not file.filename:
        return
    if kind == "video":
        return lesson_media.check_mp4(file.stream), file.stream
    b = file.read(4_000_001)
    if not b or len(b) > 4_000_000:
        raise Invalid()
    if b.startswith(b"%PDF-") and kind == "attachment" and b"%%EOF" in b[-1024:]:
        mime = "application/pdf"
    else:
        try:
            with Image.open(BytesIO(b), formats=["JPEG", "PNG"]) as im:
                if im.width * im.height > 12000000:
                    raise Invalid()
                if kind == "logo":
                    im.thumbnail((150, 150))
                out = BytesIO()
                im.convert("RGB").save(out, "PNG")
                b = out.getvalue()
                mime = "image/png"
        except (
            UnidentifiedImageError,
            OSError,
            Image.DecompressionBombError,
            ValueError,
        ):
            raise Invalid() from None
    return mime, base64.b64encode(b).decode()


class LmsMixin:
    def install_python_track(self):
        """One transaction for this edition, including the immutable release receipt."""
        with self.tx(True) as t:
            receipt = python_track.identity("installed")
            if t.pg:
                t.run("SELECT pg_advisory_xact_lock(7214962)")
            if t.one("SELECT 1 FROM audit WHERE id=?", (receipt,)):
                return theory.upgrade(t)
            author = t.one("SELECT id FROM users WHERE email=? AND active=0 AND role='instructor'",
                           ("catalog@learnflow.invalid",))
            if not author:
                raise Invalid("Missing disabled catalog instructor")
            created = now()
            modules, lessons, quizzes = [], [], []
            for n, (title, summary, units) in enumerate(python_track.COURSES, 1):
                cid = python_track.identity(str(n))
                t.run("INSERT INTO courses VALUES(?,?,?,?,?,?,?,?,?)",
                      (cid, author["id"], title, summary + " Includes 14 coding labs, two projects and a final exam.",
                       LEVELS[n-1], "en", "Python, Programming, PyJudge", "published", created))
                for i, unit in enumerate(units):
                    mid = python_track.identity(f"{n}/{i}")
                    modules.append((mid, cid, unit, i+1))
                    for pos, lesson in enumerate(python_track.TRACK[n][4*i:4*i+4], 1):
                        lid = python_track.identity(lesson["slug"])
                        lessons.append((lid, mid, lesson["title"], pos, lesson["notes"],
                                        "clip:"+lesson["slug"], lesson["question"], lesson["answer"], lesson["lab"]))
                        course_quiz.parse(lesson["quiz"])
                        quizzes.append((lid, "assessment", "text/plain", lesson["quiz"]))
                t.log("system", "publish Python course", cid)
            for sql, rows in [("INSERT INTO modules VALUES(?,?,?,?)", modules),
                              ("INSERT INTO lessons VALUES(?,?,?,?,?,?,?,?,?)", lessons),
                              ("INSERT INTO files VALUES(?,?,?,?)", quizzes)]:
                with closing(t.conn.cursor()) as cursor:
                    cursor.executemany(postgres_sql(sql)[0] if t.pg else sql, rows)
            t.run("INSERT INTO audit VALUES(?,?,?,?,?)",
                  (receipt, "system", "install catalog", python_track.EDITION, created))
            theory.upgrade(t)
            return True

    @staticmethod
    def can_manage_course(user, owner):
        return bool(
            user
            and (
                user["role"] == "owner"
                or (user["role"] == "manager" and user.get("catalog_access"))
                or (user["role"] == "instructor" and user["id"] == owner)
            )
        )

    def catalog(self, u=None, q="", mine=False, *, offset=0, limit=50):
        uid = u["id"] if u else ""
        with self.tx() as t:
            rows = t.all(
                """WITH progress AS (
       SELECT m.cid,l.id,d.lid,
       ROW_NUMBER() OVER (PARTITION BY m.cid ORDER BY d.lid IS NOT NULL,exam.lid IS NOT NULL,
           COALESCE(mo.featured,0) DESC,COALESCE(lo.featured,0) DESC,m.pos,m.id,l.pos,l.id) seq
       FROM modules m JOIN lessons l ON l.mid=m.id
       LEFT JOIN catalog_order mo ON mo.kind='module' AND mo.item=m.id
       LEFT JOIN catalog_order lo ON lo.kind='lesson' AND lo.item=l.id
       LEFT JOIN files exam ON exam.lid=l.id AND exam.kind='assessment' AND exam.content LIKE '!final%'
       LEFT JOIN completions d ON d.lid=l.id AND d.uid=?
   )
   SELECT c.*,u.name,e.started,r.rating,r.reviews,
   CASE WHEN e.uid IS NOT NULL THEN p.next_id END AS resume_id,
   COALESCE(p.total,0) total,COALESCE(p.done,0) done FROM courses c JOIN users u ON u.id=c.owner
   LEFT JOIN enrollments e ON c.id=e.cid AND e.uid=?
   LEFT JOIN (SELECT cid,AVG(rating) rating,COUNT(*) reviews FROM reviews GROUP BY cid) r ON r.cid=c.id
   LEFT JOIN (SELECT cid,COUNT(*) total,COUNT(lid) done,
       MAX(CASE WHEN seq=1 AND lid IS NULL THEN id END) next_id
       FROM progress GROUP BY cid) p ON p.cid=c.id
   LEFT JOIN catalog_order co ON co.kind='course' AND co.item=c.id
   WHERE ((?=1 AND (c.owner=? OR ?=1)) OR (?=0 AND c.state='published'))
   ORDER BY COALESCE(co.featured,0) DESC,COALESCE(co.pos,10000),e.started IS NULL,e.started DESC,c.created,c.title""",
                (uid, uid, int(mine), uid, int(self.can_manage_course(u, None)), int(mine)),
            )
            if not q:
                return rows, []
            # Public results include syllabus fields only. Check access again in lesson().
            matches = t.run(
                """SELECT l.id,l.title,l.lab,c.title course,c.id cid,c.owner,e.uid enrolled
                FROM lessons l JOIN modules m ON l.mid=m.id JOIN courses c ON c.id=m.cid
                LEFT JOIN enrollments e ON e.cid=c.id AND e.uid=?
                WHERE c.state='published' ORDER BY c.title,c.id,m.pos,m.id,l.pos,l.id""",
                (uid,),
            )
            needle = q.casefold()
            lab_search = needle in {
                "pyjudge",
                "code",
                "coding",
                "python lab",
                "coding problems",
                "код",
                "программирование",
                "programmation",
                "programación",
                "برمجة",
                "编程",
            }

            def contains(row, keys):
                return any(needle in row[k].casefold() for k in keys)

            hits = []
            for record in matches:
                lesson = dict(record)
                deck = lesson["lab"].startswith("deck:")
                if deck:
                    match = needle in {"flashcards", "studymate", "карточки", "cartes",
                                       "tarjetas", "بطاقات", "闪卡"}
                else:
                    match = bool(lesson["lab"]) and (lab_search or contains(lesson, ("lab",)))
                if not (match or contains(lesson, ("title",))):
                    continue
                if offset:
                    offset -= 1
                    continue
                lesson["can_open"] = bool(lesson["enrolled"]) or self.can_manage_course(
                    u, lesson["owner"]
                )
                hits.append(lesson)
                if len(hits) == limit:
                    break
            return [
                c for c in rows if contains(c, ("title", "tags", "name", "summary"))
            ], hits

    def course(self, t, cid, u, edit=False, lock=False):
        c = t.one("SELECT * FROM courses WHERE id=?", (cid,), lock)
        if not c:
            raise Missing()
        if edit or c["state"] != "published":
            if not self.can_manage_course(u, c["owner"]):
                raise PermissionError()
        return c

    def build(self, u, data, cid=None, files=None):
        if u["role"] not in ("instructor", "owner", "manager"):
            raise PermissionError()
        action = data.get("action")
        media = (
            {k: upload(files.get(k), k) for k in ("video", "attachment")}
            if action == "lesson" and files
            else {}
        )
        with self.tx(True) as t:
            if u["role"] in ("owner", "manager"):
                from roles import authorize

                authorize(t, u["id"], path="/admin/catalog", lock=True)
            if cid:
                self.course(t, cid, u, True, True)
                if "edit_version" in data and data["edit_version"] != edit_version(t,cid):
                    raise BuilderConflict()
            elif action != "course":
                raise Invalid()
            if action == "submit":
                if not t.one(
                    "SELECT l.id FROM lessons l JOIN modules m ON m.id=l.mid WHERE m.cid=?",
                    (cid,),
                ):
                    raise Invalid()
                if not t.run(
                    "UPDATE courses SET state='pending' WHERE id=? AND state='draft'",
                    (cid,),
                ).rowcount:
                    raise Invalid()
            else:
                title = field(data, "title")
                if action == "course":
                    values = (
                        title,
                        field(data, "summary", 700),
                        field(data, "level"),
                        field(data, "language"),
                        field(data, "tags"),
                    )
                    if values[2] not in LEVELS or values[3] not in LANGS:
                        raise Invalid()
                    if not cid:
                        cid = key()
                        t.run(
                            "INSERT INTO courses VALUES(?,?,?,?,?,?,?,'draft',?)",
                            (cid, u["id"], *values, now()),
                        )
                    else:
                        t.run(
                            "UPDATE courses SET title=?,summary=?,level=?,language=?,tags=? WHERE id=?",
                            (*values, cid),
                        )
                elif action == "module":
                    pos = number(data.get("pos"))
                    if data.get("id"):
                        if not t.run(
                            "UPDATE modules SET title=?,pos=? WHERE id=? AND cid=?",
                            (title, pos, data["id"], cid),
                        ).rowcount:
                            raise PermissionError()
                    else:
                        t.run(
                            "INSERT INTO modules VALUES(?,?,?,?)",
                            (key(), cid, title, pos),
                        )
                elif action == "lesson":
                    mid = field(data, "mid")
                    if not t.one(
                        "SELECT id FROM modules WHERE id=? AND cid=?", (mid, cid)
                    ):
                        raise PermissionError()
                    lid = data.get("id") or key()
                    old = None
                    if data.get("id"):
                        old = t.one("SELECT l.lab FROM lessons l JOIN modules m ON l.mid=m.id WHERE l.id=? AND m.cid=?", (lid, cid))
                        if not old:
                            raise PermissionError()
                    video = field(data, "url", 500, True)
                    clip = field(data, "clip", 40, True)
                    if clip:
                        if clip not in ALL_CLIPS or video:
                            raise Invalid()
                        video = "clip:" + clip
                    elif video:
                        try:
                            v = urlsplit(video)
                        except ValueError:
                            raise Invalid() from None
                        if v.scheme != "https" or v.netloc not in (
                            "www.youtube.com",
                            "youtu.be",
                            "vimeo.com",
                        ):
                            raise Invalid()
                    question, answer = (
                        field(data, k, 250, True) for k in ("question", "answer")
                    )
                    if bool(question) != bool(answer):
                        raise Invalid()
                    lab = field(data, "lab", 200, True)
                    if lab.startswith("code:"):
                        from cms_store import catalog_problems

                        if lab[5:] not in catalog_problems(t):
                            raise Invalid()
                    if lab.startswith("deck:") and (not old or old["lab"] != lab) and not self.deck_available(
                        t, u["id"], lab[5:], lock=True
                    ):
                        raise Invalid()
                    values = (
                        title,
                        number(data.get("pos")),
                        field(data, "notes", 30000),
                        video,
                        question,
                        answer,
                        lab,
                    )
                    if data.get("id"):
                        if not t.run(
                            "UPDATE lessons SET title=?,pos=?,notes=?,video=?,question=?,answer=?,lab=?,mid=? WHERE id=?",
                            (*values, mid, lid),
                        ).rowcount:
                            raise PermissionError()
                    else:
                        t.run(
                            "INSERT INTO lessons VALUES(?,?,?,?,?,?,?,?,?)",
                            (lid, mid, *values),
                        )
                    course_quiz.save(t, lid, question, data)
                    if not question:
                        t.run(
                            "DELETE FROM hidden_items WHERE kind='quiz' AND item=?",
                            (lid,),
                        )
                    if "deadline" in data:
                        self.deadline(t, lid, data["deadline"])
                    lesson_media.save_media(t, lid, data, media, video)
                else:
                    raise Invalid()
                if data.get("publish"):
                    if u["role"] not in ("owner", "manager"):
                        raise PermissionError()
                    from cms_store import ensure_ready
                    ensure_ready(t, cid)
                    t.run("UPDATE courses SET state='published' WHERE id=?", (cid,))
                    t.log(u["id"], "approve course", cid)
                else:
                    t.run("UPDATE courses SET state='draft' WHERE id=?", (cid,))
            mark_course_edit(t,cid)
            t.log(u["id"], action, cid)
        return cid

    def detail(self, cid, u, edit=False):
        uid = u["id"] if u else ""
        with self.tx() as t:
            c = self.course(t, cid, u, edit, lock=edit)
            if edit:
                c["edit_version"] = edit_version(t,cid)
            enrolled = t.one(
                "SELECT * FROM enrollments WHERE uid=? AND cid=?", (uid, cid)
            )
            modules = t.all(
                """SELECT m.* FROM modules m LEFT JOIN catalog_order mo ON mo.item=m.id AND mo.kind='module'
             WHERE cid=? ORDER BY COALESCE(mo.featured,0) DESC,m.pos,m.id""",
                (cid,),
            )
            rows = t.all(
                """SELECT l.*,d.uid done,COALESCE(dl.day,'') deadline FROM lessons l LEFT JOIN deadlines dl ON dl.lid=l.id JOIN modules m ON m.id=l.mid
   LEFT JOIN catalog_order mo ON mo.kind='module' AND mo.item=m.id
   LEFT JOIN catalog_order lo ON lo.kind='lesson' AND lo.item=l.id
   LEFT JOIN completions d ON d.lid=l.id AND d.uid=? WHERE m.cid=?
   ORDER BY COALESCE(mo.featured,0) DESC,COALESCE(lo.featured,0) DESC,m.pos,m.id,l.pos,l.id""",
                (uid, cid),
            )
            assets = t.all(
                """SELECT f.lid,f.kind,
                CASE WHEN f.kind='assessment' AND f.content LIKE '!final%' THEN 1 ELSE 0 END AS is_final,
                CASE WHEN f.kind IN ('transcript','assessment') AND ?=1 THEN f.content END AS text_data
                FROM files f JOIN lessons l ON l.id=f.lid JOIN modules m ON m.id=l.mid WHERE m.cid=? AND f.kind NOT LIKE 'part:%'""",
                (int(edit), cid),
            )
            by_id = {row["id"]: row for row in rows}
            for asset in assets:
                row = by_id[asset["lid"]]
                row["has_" + asset["kind"]] = True
                if asset["kind"] == "assessment":
                    row["choices"] = asset["text_data"]
                    row["final"] = bool(asset["is_final"])
                elif asset["text_data"]:
                    row["speech_language"], row["transcript"] = lesson_media.decode(asset["text_data"])
            reviews = t.all(
                "SELECT r.*,u.name FROM reviews r JOIN users u ON u.id=r.uid WHERE cid=?",
                (cid,),
            )
            cert = t.one("SELECT * FROM certificates WHERE uid=? AND cid=?", (uid, cid))
            return dict(
                c=c,
                modules=modules,
                lessons=rows,
                has_choices=any(x.get("has_assessment") and not x.get("final") for x in rows),
                enrolled=enrolled,
                can_manage=self.can_manage_course(u, c["owner"]),
                reviews=reviews,
                cert=cert,
                resume=min((x for x in rows if not x["done"]),
                           key=lambda x: x.get("final", False), default=None),
                done=sum(bool(x["done"]) for x in rows),
            )

    def join(self, u, cid, data):
        with self.tx(True) as t:
            c = self.course(t, cid, u, lock=True)
            if c["state"] != "published" or u["role"] != "student":
                raise PermissionError()
            args = (u["id"], cid)
            if "rating" in data:
                if not t.one("SELECT uid FROM enrollments WHERE uid=? AND cid=?", args):
                    raise PermissionError()
                t.run(
                    "INSERT INTO reviews VALUES(?,?,?,?) ON CONFLICT(uid,cid) DO UPDATE SET rating=excluded.rating,body=excluded.body",
                    (*args, number(data["rating"], 5), field(data, "body", 1500)),
                )
                t.log(u["id"], "review", cid)
            else:
                if t.run(
                    "INSERT INTO enrollments VALUES(?,?,?) ON CONFLICT DO NOTHING",
                    (*args, now()),
                ).rowcount:
                    t.log(u["id"], "enroll", cid)

    def lesson(self, u, lid, data=None, kind=None, receipt=None):
        uid = u["id"]
        with self.tx(data is not None) as t:
            l = t.one(
                "SELECT l.*,m.cid,d.day deadline FROM lessons l JOIN modules m ON m.id=l.mid LEFT JOIN deadlines d ON d.lid=l.id WHERE l.id=?",
                (lid,),
            )
            if not l:
                raise Missing()
            cid = l["cid"]
            c = self.course(t, cid, u, lock=data is not None)
            if data is not None and t.pg:
                # The course lock can wait for an editor. Re-read after that wait.
                l = t.one("""SELECT l.*,m.cid FROM lessons l JOIN modules m ON m.id=l.mid
                             WHERE l.id=? AND m.cid=?""", (lid, cid))
                if not l:
                    raise Missing()
            args = (uid, cid)
            enrolled = t.one(
                "SELECT * FROM enrollments WHERE uid=? AND cid=?",
                args,
                data is not None,
            )
            if not enrolled:
                self.course(t, cid, u, True)
            if kind:
                if kind not in ("video", "attachment", "captions"):
                    raise Missing()
                if kind == "captions":
                    r = t.one("SELECT content FROM files WHERE lid=? AND kind='transcript'", (lid,))
                    if not r:
                        raise Missing()
                    vtt = lesson_media.parse(lesson_media.decode(r["content"])[1])[1]
                    if not vtt:
                        raise Missing()
                    return vtt
                f = t.one("SELECT * FROM files WHERE lid=? AND kind=?", (lid, kind))
                if not f:
                    raise Missing()
                return f
            items, quiz = course_quiz.read(t, l, uid)
            quiz["revision"] = course_quiz.revision(self.quiz_key, uid, l, items, quiz["final"])
            if data is None:
                l.pop("answer")
                saved = t.one("SELECT content FROM files WHERE lid=? AND kind='transcript'", (lid,))
                if saved:
                    l["speech_language"], text = lesson_media.decode(saved["content"])
                    l["transcript"], l["captions"] = lesson_media.parse(text)
            if data is not None:
                if data.get("action") == "post":
                    parent = data.get("parent") or None
                    if parent and not t.one(
                        "SELECT id FROM posts WHERE id=? AND lid=? AND parent IS NULL",
                        (parent, lid),
                    ):
                        raise Invalid()
                    t.run(
                        "INSERT INTO posts VALUES(?,?,?,?,?,?)",
                        (key(), uid, lid, parent, field(data, "body", 2000), now()),
                    )
                    t.log(uid, "post", lid)
                else:
                    if (
                        not enrolled
                        or u["role"] != "student"
                        or c["state"] != "published"
                    ):
                        raise PermissionError()
                    if "quiz_revision" in data and data["quiz_revision"] != quiz["revision"]:
                        return dict(changed=True)
                    if quiz["locked"]:
                        return dict(locked=True)
                    if (items or l["question"]) and l["lab"].startswith("code:") and not t.one(
                        "SELECT 1 FROM rewards WHERE uid=? AND event=?", (uid, "solve:"+l["lab"][5:])
                    ):
                        return dict(practice=True)
                    self.require_lab(t, uid, l["lab"])
                    if l["lab"].startswith("deck:") and not t.one(
                        "SELECT 1 FROM rewards WHERE uid=? AND event=?",
                        (uid, "pass:" + lid + ":" + l["lab"]),
                    ):
                        return dict(practice=True)
                    written = not l["question"] or hmac.compare_digest(
                        l["answer"].casefold().encode(),
                        data.get("answer", "").strip().casefold().encode(),
                    )
                    if items or l["question"]:
                        # The course and enrollment locks serialize concurrent retries.
                        if receipt and receipt.get("key") and t.one(
                            "SELECT 1 FROM audit WHERE id=? AND actor=?", (receipt["key"], uid)
                        ):
                            receipt["id"] = receipt["key"]
                            return cid
                        feedback = course_quiz.grade(
                            t, uid, lid, items, quiz["final"], data, written, receipt,
                            edition_id=course_quiz.edition(self.quiz_key, l, items, quiz["final"]))
                        if feedback:
                            return feedback
                    t.run(
                        "INSERT INTO completions VALUES(?,?) ON CONFLICT DO NOTHING",
                        (uid, lid),
                    )
                    if l["question"] and l["answer"].strip():
                        self.record_check(t, uid, lid, "question")
                    self.issue_course(t, uid, cid)
                    from paths import progress

                    progress(t, uid)
                return cid
            files = t.all("""SELECT kind, CASE WHEN kind='video' AND substr(content,1,7)='blocks:'
                              THEN substr(content,8,32) ELSE '' END AS media_version
                              FROM files WHERE lid=? AND kind NOT LIKE 'part:%'""", (lid,))
            # Course pages group lessons by module, including pinned items.
            syllabus = t.all("""SELECT l.id,l.title FROM lessons l JOIN modules m ON m.id=l.mid
                LEFT JOIN catalog_order mo ON mo.kind='module' AND mo.item=m.id
                LEFT JOIN catalog_order lo ON lo.kind='lesson' AND lo.item=l.id
                WHERE m.cid=? ORDER BY COALESCE(mo.featured,0) DESC,m.pos,m.id,
                COALESCE(lo.featured,0) DESC,l.pos,l.id""", (cid,))
            index = next((i for i, row in enumerate(syllabus) if row["id"] == lid), None)
            if index is None:
                raise Missing()
            return dict(
                previous_lesson=syllabus[index-1] if index else None,
                next_lesson=syllabus[index+1] if index+1<len(syllabus) else None,
                l=l, quiz=quiz,
                pairs=(
                    self.deck_pairs(t, l["lab"][5:])
                    if l["lab"].startswith("deck:")
                    else []
                ),
                deck_passed=bool(
                    t.one(
                        "SELECT 1 FROM rewards WHERE uid=? AND event=?",
                        (uid, "pass:" + lid + ":" + l["lab"]),
                    )
                ),
                lab_passed=l["lab"].startswith("code:")
                and bool(
                    t.one(
                        "SELECT 1 FROM rewards WHERE uid=? AND event=?",
                        (uid, "solve:" + l["lab"][5:]),
                    )
                ),
                c=c,
                enrolled=enrolled,
                media=[r["kind"] for r in files],
                video_version=next((r["media_version"] for r in files if r["kind"]=="video"), ""),
                posts=t.all(
                    "SELECT p.*,u.name FROM posts p JOIN users u ON u.id=p.uid WHERE lid=? ORDER BY p.created,p.id",
                    (lid,),
                ),
            )

    def certificate(self, code, owner=None):
        with self.tx() as t:
            r = t.one("SELECT * FROM certificates WHERE id=?", (code,))
        if not r:
            raise Missing()
        if owner and owner != r["uid"]:
            raise PermissionError()
        return r
