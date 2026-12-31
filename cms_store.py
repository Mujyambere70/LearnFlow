"""Versioned content is data only. Templates are always application-owned."""

import base64
import json
import re
from io import BytesIO
from datetime import datetime, timezone
from PIL import Image, ImageOps, UnidentifiedImageError
from db import Invalid, Missing, key, now
from core_store import field, number
from i18n import LANGS, CATALOGS
from roles import authorize
from problems import PROBLEMS, LEVELS

SLOTS = (
    "hero",
    "section",
    "announcement",
    "banner",
    "faq",
    "footer",
    "terms",
    "privacy",
    "dashboard",
    "ui_overrides",
    "kpi",
    "growth",
    "completion",
    "skills",
    "countries",
)
CHARTS = SLOTS[-4:]
LOCATIONS = ("public", "dashboard", "both")


def image_data(file, d):
    raw = file.read(2097153)
    fmt = (
        "PNG"
        if raw.startswith(b"\x89PNG\r\n\x1a\n")
        else (
            "JPEG"
            if raw.startswith(b"\xff\xd8\xff")
            else "WEBP" if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP" else ""
        )
    )
    if not fmt or len(raw) > 2097152:
        raise Invalid()
    try:
        with Image.open(BytesIO(raw), formats=[fmt]) as im:
            if (
                im.format != fmt
                or max(im.size) > 4096
                or im.width * im.height > 12000000
                or getattr(im, "n_frames", 1) != 1
            ):
                raise Invalid()
            im.verify()
        with Image.open(BytesIO(raw), formats=[fmt]) as im:
            clean = ImageOps.exif_transpose(im).convert("RGBA")
            if d.get("crop"):
                box = [int(x) for x in field(d, "crop").split(",")]
                if len(box) != 4 or not (
                    0 <= box[0] < box[2] <= clean.width
                    and 0 <= box[1] < box[3] <= clean.height
                ):
                    raise Invalid()
                clean = clean.crop(box)
            limit = number(d.get("size") or 1600, 2048)
            clean.thumbnail((limit, limit), Image.Resampling.LANCZOS)
            clean.info.clear()
            out = BytesIO()
            clean.save(out, "PNG")
            return base64.b64encode(out.getvalue()).decode()
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
        SyntaxError,
        EOFError,
    ) as exc:
        raise Invalid() from exc


def timestamp(v):
    if not v:
        return 0
    try:
        return int(
            datetime.strptime(v, "%Y-%m-%dT%H:%M")
            .replace(tzinfo=timezone.utc)
            .timestamp()
        )
    except (ValueError, OverflowError):
        raise Invalid() from None


def payload(d, kind, lang):
    title = field(d, "title", 160)
    body = field(d, "body", 12000, True)
    scope = field(d, "scope") if d.get("scope") else "both"
    start, end = timestamp(d.get("start")), timestamp(d.get("end"))
    url = field(d, "url", 500, True)
    if scope not in LOCATIONS or (end and end <= start):
        raise Invalid()
    if url and not re.fullmatch(
        r"https://[a-zA-Z0-9.-]+(?:/[^\s\\]*)?|/(?!/)[^\s\\]*", url
    ):
        raise Invalid()
    if kind == "ui_overrides" and (
        title not in CATALOGS[lang] or not body or len(body) > 600
    ):
        raise Invalid()
    points = []
    if kind in CHARTS:
        for line in body.splitlines():
            label, _, value = line.rpartition(",")
            if (
                not label.strip()
                or len(label) > 40
                or not re.fullmatch(r"[0-9]{1,9}", value.strip())
            ):
                raise Invalid()
            points.append([label.strip(), int(value)])
        if not 1 <= len(points) <= 16:
            raise Invalid()
    return dict(
        kind=kind,
        title=title,
        body=body,
        scope=scope,
        start=start,
        end=end,
        url=url,
        points=points,
        position=number(d.get("position") or 1),
        start_text=d.get("start", ""),
        end_text=d.get("end", ""),
    )


def mark_course_edit(t, cid):
    t.run("""INSERT INTO course_edits(cid,version) VALUES(?,?)
             ON CONFLICT(cid) DO UPDATE SET version=excluded.version""", (cid,key()))


def catalog_problems(t, staff=False):
    items = PROBLEMS.copy()
    for r in t.all("SELECT * FROM problem_edits"):
        if r["state"] == "deleted" or (not staff and r["state"] != "published"):
            items.pop(r["slug"], None)
        else:
            items[r["slug"]] = dict(
                json.loads(r["payload"]), revision=r["revision"], state=r["state"]
            )
    ordering = {
        r["item"]: (-r["featured"], r["pos"])
        for r in t.all("SELECT * FROM catalog_order WHERE kind='problem'")
    }
    return dict(sorted(items.items(), key=lambda x: ordering.get(x[0], (0, 10000))))


class CMSMixin:
    def cms(self, uid, d=None, files=None):
        with self.tx(d is not None) as t:
            authorize(t, uid, path="/admin/cms", lock=d is not None)
            if d is None:
                versions = t.all(
                    """SELECT v.*,h.draft,h.published FROM cms_versions v JOIN cms_heads h
                    ON h.slot=v.slot AND h.lang=v.lang ORDER BY v.created DESC,v.id"""
                )
                for v in versions:
                    v["data"] = json.loads(v.pop("payload"))
                return dict(
                    versions=versions,
                    assets=t.all(
                        "SELECT slot,filename,tags FROM media_assets ORDER BY slot"
                    ),
                    courses=t.all("SELECT id,title FROM courses ORDER BY title"),
                )
            action = field(d, "action")
            if action == "media":
                slot = field(d, "slot")
                if slot not in ("logo", "hero", "banner") and not (
                    slot.startswith("course:")
                    and t.one("SELECT 1 FROM courses WHERE id=?", (slot[7:],))
                ):
                    raise Invalid()
                if not files or not files.get("image"):
                    raise Invalid()
                encoded = image_data(files["image"], d)
                t.run(
                    """INSERT INTO media_assets VALUES(?,?,?,?) ON CONFLICT(slot) DO UPDATE SET
                    filename=excluded.filename,tags=excluded.tags,content=excluded.content""",
                    (slot, key() + ".png", field(d, "tags", 200, True), encoded),
                )
                t.log(uid, "media", slot)
                return
            if action == "draft":
                lang, kind = field(d, "lang"), field(d, "kind")
                if lang not in LANGS or kind not in SLOTS:
                    raise Invalid()
                name = d.get("name") or "main"
                if not re.fullmatch("[a-z0-9-]{1,48}", name):
                    raise Invalid()
                slot = kind + ":" + name
                data = payload(d, kind, lang)
                vid = key()
                t.run(
                    "INSERT INTO cms_versions VALUES(?,?,?,?,?,?)",
                    (vid, slot, lang, json.dumps(data), uid, now()),
                )
                t.run(
                    """INSERT INTO cms_heads(slot,lang,draft) VALUES(?,?,?) ON CONFLICT(slot,lang)
                        DO UPDATE SET draft=excluded.draft""",
                    (slot, lang, vid),
                )
            elif action in ("publish", "rollback", "unpublish"):
                vid = field(d, "id")
                v = t.one("SELECT * FROM cms_versions WHERE id=?", (vid,))
                if not v:
                    raise Missing()
                slot, lang = v["slot"], v["lang"]
                head = t.one(
                    "SELECT * FROM cms_heads WHERE slot=? AND lang=?",
                    (slot, lang),
                    True,
                )
                if action == "publish" and head["draft"] != vid:
                    raise Invalid()
                t.run(
                    "UPDATE cms_heads SET published=? WHERE slot=? AND lang=?",
                    (None if action == "unpublish" else vid, slot, lang),
                )
            else:
                raise Invalid()
            t.log(uid, action, vid)

    def website(self, lang, dashboard):
        with self.tx() as t:
            rows = t.all(
                """SELECT v.slot,v.lang,v.payload FROM cms_heads h JOIN cms_versions v
                ON v.id=h.published WHERE v.lang IN ('en',?) ORDER BY CASE WHEN v.lang=? THEN 1 ELSE 0 END""",
                (lang, lang),
            )
            media = {
                r["slot"]: "/media/" + r["filename"]
                for r in t.all("SELECT slot,filename FROM media_assets")
            }
            measured = (
                t.one(
                    """SELECT (SELECT count(*) FROM users WHERE role='student' AND active=1) learners,
                    (SELECT count(*) FROM certificates) completions"""
                )
                if rows
                else {}
            )
        blocks = {}
        for r in rows:
            b = json.loads(r["payload"])
            if b["kind"] == "ui_overrides" and r["lang"] != lang:
                continue
            if (
                b["scope"] in ("both", "dashboard" if dashboard else "public")
                and b["start"] <= now()
                and (not b["end"] or b["end"] > now())
            ):
                blocks[r["slot"]] = b
        ordered = sorted(blocks.values(), key=lambda b: b["position"])
        return dict(
            media=media,
            measured=measured,
            blocks=ordered,
            overrides={
                b["title"]: b["body"] for b in ordered if b["kind"] == "ui_overrides"
            },
            single={b["kind"]: b for b in ordered},
        )

    def problems(self):
        with self.tx() as t:
            return catalog_problems(t)

    def problem_for(self, slug):
        if not isinstance(slug, str) or not (p := self.problems().get(slug)):
            raise Missing()
        return p

    def edit_problem(self, uid, d=None):
        with self.tx(d is not None) as t:
            authorize(t, uid, path="/admin/problems", lock=d is not None)
            if d is None:
                return catalog_problems(t, True)
            slug = field(d, "slug", 48)
            if not re.fullmatch("[a-z][a-z0-9-]*", slug) or slug in (
                "runtime",
                "leaderboard",
                "review",
            ):
                raise Invalid()
            active_problems = catalog_problems(t)
            old = catalog_problems(t, True).get(slug)
            action = field(d, "action")
            if action == "order":
                if not old:
                    raise Missing()
                return self.order(t, uid, "problem", slug, d)
            if action not in ("save", "approve", "unpublish", "delete"):
                raise Invalid()
            state = dict(
                save="draft", approve="published", unpublish="draft", delete="deleted"
            )[action]
            if state != "published" and referenced(t, "problems", slug):
                raise Invalid()
            if state != "published" and t.one(
                "SELECT 1 FROM lessons WHERE lab=?", ("code:" + slug,)
            ):
                raise Invalid()
            if action == "delete" and t.one(
                "SELECT 1 FROM code_submissions WHERE problem=?", (slug,)
            ):
                raise Invalid()
            if action == "save":
                level, mode = field(d, "level"), field(d, "mode")
                if level not in LEVELS or mode not in ("function", "stdio"):
                    raise Invalid()
                try:
                    tests = json.loads(field(d, "tests", 20000))
                except (ValueError, RecursionError):
                    raise Invalid() from None
                if not isinstance(tests, list) or not 2 <= len(tests) <= 30:
                    raise Invalid()
                for case in tests:
                    if (
                        not isinstance(case, list)
                        or len(case) != 2
                        or not isinstance(case[0], list)
                        or len(case[0]) != 1
                    ):
                        raise Invalid()
                    if mode == "stdio" and not all(
                        isinstance(v, str) for v in (case[0][0], case[1])
                    ):
                        raise Invalid()
                try:
                    json.dumps(tests, allow_nan=False)
                except (ValueError, RecursionError):
                    raise Invalid() from None
                old = dict(
                    slug=slug,
                    title=field(d, "title"),
                    task=field(d, "task", 3000),
                    level=level,
                    mode=mode,
                    xp=(LEVELS.index(level) + 1) * 10,
                    tests=tests,
                    hints=[field(d, "hint1", 400), field(d, "hint2", 400)],
                    starter=field(d, "starter", 4000) + "\n",
                )
            if not old:
                raise Missing()
            if (
                state != "published"
                and slug in active_problems
                and len(active_problems) == 1
            ):
                raise Invalid()
            if action == "approve" and old.get("state", "published") == "published":
                raise Invalid()
            if action == "delete":
                t.run(
                    "DELETE FROM catalog_order WHERE kind='problem' AND item=?", (slug,)
                )
            t.run(
                """INSERT INTO problem_edits VALUES(?,?,?,2) ON CONFLICT(slug) DO UPDATE SET
                payload=excluded.payload,state=excluded.state,revision=problem_edits.revision+1""",
                (slug, json.dumps(old), state),
            )
            t.log(uid, "problem " + action, slug)

    @staticmethod
    def order(t, uid, kind, item, d):
        t.run(
            """INSERT INTO catalog_order VALUES(?,?,?,?) ON CONFLICT(kind,item) DO UPDATE SET
            featured=excluded.featured,pos=excluded.pos""",
            (kind, item, int("featured" in d), number(d.get("pos"))),
        )
        t.log(uid, "order " + kind, item)

    def catalog_admin(self, uid, d=None):
        with self.tx(d is not None) as t:
            authorize(t, uid, path="/admin/catalog", lock=d is not None)
            if d is None:
                return dict(
                    courses=t.all(
                        """SELECT c.*,o.featured,o.pos FROM courses c LEFT JOIN catalog_order o
                    ON o.item=c.id AND o.kind='course' ORDER BY COALESCE(o.featured,0) DESC,COALESCE(o.pos,10000),c.title"""
                    ),
                    units=t.all(
                        """SELECT m.cid,m.title,m.id,'module' kind FROM modules m UNION ALL
                        SELECT m.cid,l.title,l.id,'lesson' FROM lessons l JOIN modules m ON l.mid=m.id"""
                    ),
                    ordering={
                        (r["kind"], r["item"]): r
                        for r in t.all("SELECT * FROM catalog_order")
                    },
                    quizzes={
                        r["id"]
                        for r in t.all("SELECT id FROM lessons WHERE question<>''")
                    },
                    hidden={
                        r["kind"] + ":" + r["item"]
                        for r in t.all("SELECT kind,item FROM hidden_items")
                    },
                )
            kind, item, action = field(d, "kind"), field(d, "id"), field(d, "action")
            if kind not in ("course", "module", "lesson", "quiz"):
                raise Invalid()
            row = t.one(
                {
                    "course": "SELECT id cid FROM courses WHERE id=?",
                    "module": "SELECT cid FROM modules WHERE id=?",
                    "lesson": "SELECT m.cid FROM modules m JOIN lessons l ON l.mid=m.id WHERE l.id=?",
                    "quiz": "SELECT m.cid FROM modules m JOIN lessons l ON l.mid=m.id WHERE l.id=?",
                }[kind],
                (item,),
            )
            if not row:
                raise Missing()
            cid = row["cid"]
            # Lock in the same order as Builder before editing modules or lessons.
            if not t.one("SELECT id FROM courses WHERE id=?", (cid,), True):
                raise Missing()
            if kind == "module" and not t.one("SELECT 1 FROM modules WHERE id=? AND cid=?", (item,cid)):
                raise Missing()
            if kind in ("lesson","quiz") and not t.one(
                "SELECT 1 FROM lessons l JOIN modules m ON m.id=l.mid WHERE l.id=? AND m.cid=?", (item,cid)
            ):
                raise Missing()
            mark_course_edit(t,cid)
            if kind == "quiz" and not t.one(
                "SELECT 1 FROM lessons WHERE id=? AND question<>''", (item,)
            ):
                raise Missing()
            if action == "order":
                if kind in ("module", "lesson"):
                    t.run(
                        {
                            "module": "UPDATE modules SET pos=? WHERE id=?",
                            "lesson": "UPDATE lessons SET pos=? WHERE id=?",
                        }[kind],
                        (number(d.get("pos")), item),
                    )
                return self.order(t, uid, kind, item, d)
            if action in ("approve", "unpublish"):
                if (
                    kind == "course"
                    and action == "unpublish"
                    and referenced(t, "courses", item)
                ):
                    raise Invalid()
                if kind == "course":
                    if action == "approve" and not t.one(
                        "SELECT 1 FROM lessons l JOIN modules m ON l.mid=m.id WHERE m.cid=?",
                        (cid,),
                    ):
                        raise Invalid()
                    t.run(
                        "UPDATE courses SET state=? WHERE id=?",
                        ("published" if action == "approve" else "draft", cid),
                    )
                else:
                    if action == "unpublish":
                        t.run(
                            "INSERT INTO hidden_items VALUES(?,?) ON CONFLICT DO NOTHING",
                            (kind, item),
                        )
                        t.run("UPDATE courses SET state='draft' WHERE id=?", (cid,))
                    else:
                        t.run(
                            "DELETE FROM hidden_items WHERE kind=? AND item=?",
                            (kind, item),
                        )
            elif action == "delete":
                if referenced(t, "courses", cid):
                    raise Invalid()
                if kind == "quiz":
                    if t.one("SELECT 1 FROM completions WHERE lid=?", (item,)):
                        raise Invalid()
                    t.run("DELETE FROM files WHERE lid=? AND kind='assessment'", (item,))
                    t.run(
                        "UPDATE lessons SET question='',answer='' WHERE id=?", (item,)
                    )
                elif kind == "lesson":
                    t.run("DELETE FROM deadlines WHERE lid=?", (item,))
                    t.run("DELETE FROM files WHERE lid=?", (item,))
                    t.run("DELETE FROM lessons WHERE id=?", (item,))
                elif kind == "module":
                    t.run("DELETE FROM modules WHERE id=?", (item,))
                else:
                    t.run("DELETE FROM courses WHERE id=?", (item,))
                    t.run("DELETE FROM media_assets WHERE slot=?", ("course:" + item,))
                    t.run(
                        "DELETE FROM catalog_order WHERE kind='course' AND item=?",
                        (item,),
                    )
                t.run("DELETE FROM hidden_items WHERE kind=? AND item=?", (kind, item))
                t.run("DELETE FROM catalog_order WHERE kind=? AND item=?", (kind, item))
                if kind == "lesson":
                    t.run(
                        "DELETE FROM hidden_items WHERE kind='quiz' AND item=?", (item,)
                    )
                    t.run(
                        "DELETE FROM catalog_order WHERE kind='quiz' AND item=?",
                        (item,),
                    )
                t.run("UPDATE courses SET state='draft' WHERE id=?", (cid,))
            else:
                raise Invalid()
            if action == "approve" and kind == "course":
                ensure_ready(t, cid)
            t.log(uid, action + " " + kind, item)


def ensure_ready(t, cid):
    if not t.one(
        "SELECT 1 FROM lessons l JOIN modules m ON l.mid=m.id WHERE m.cid=?", (cid,)
    ):
        raise Invalid()
    if t.one(
        """SELECT 1 FROM hidden_items h JOIN modules m ON m.cid=?
        LEFT JOIN lessons l ON l.mid=m.id WHERE h.item=m.id OR h.item=l.id""",
        (cid,),
    ):
        raise Invalid()


def referenced(t, kind, item):
    return any(
        item in json.loads(r["requirements"])[kind]
        for r in t.all(
            "SELECT requirements FROM stages s JOIN tracks p ON p.id=s.track WHERE p.published=1"
        )
    )
