import csv
import media_archive
import io
import json
import re
from cryptography.fernet import InvalidToken
from db import now, Missing, TABLES, Invalid, BASE_TABLES, STUDY_TABLES, JUDGE_TABLES
from core_store import field
from roles import authorize, team_change
from cms_store import ensure_ready, image_data, mark_course_edit
from study_store import replace_note
from records import safe_cell
from reminders import CHANNELS, configured_channels
from enterprise_schema import EXTRA
from i18n import LANGS


def restore_notes(t, rows):
    # Replacing every row would cascade delete opted-in histories and rewind
    # revision numbers still held by offline clients.
    live = {r["id"]:r for r in t.all("SELECT id,uid,revision FROM notes")}
    for row in rows:
        prior = live.pop(row["id"], None)
        if not prior:
            t.run("INSERT INTO notes(id,uid,title,body,updated,revision) VALUES(?,?,?,?,?,?)",
                  tuple(row[k] for k in ("id","uid","title","body","updated","revision")))
        elif prior["uid"] != row["uid"] or not replace_note(
            t,row["uid"],row["id"],prior["revision"],row["title"],row["body"],row["updated"]
        ):
            raise Invalid()
    for nid in live:
        t.run("DELETE FROM notes WHERE id=?", (nid,))


class AdminMixin:
    """Only SQL identifiers in the fixed TABLES list enter admin queries. Values use bindings."""

    @staticmethod
    def table_sql(name):
        if name not in TABLES:
            raise Missing()
        return "SELECT * FROM " + name  # nosec B608

    def delivery_report(self, actor, days):
        if days not in (7, 28):
            raise Invalid()
        end = now()
        start = end - days*86400
        with self.tx() as t:
            authorize(t, actor, "owner")
            counts = t.all("""SELECT channel,state,count(*) n
                FROM outbox WHERE created>? AND created<=?
                GROUP BY channel,state""", (start,end))
        rows = {channel: dict(channel=channel, sent=0, pending=0, sending=0,
                              dead=0, cancelled=0) for channel in CHANNELS}
        for row in counts:
            if row["channel"] in rows and row["state"] in ("sent","pending","sending","dead","cancelled"):
                rows[row["channel"]][row["state"]] = row["n"]
        return dict(start=start, end=end, days=days, rows=list(rows.values()))

    def dashboard(self, table=None, export=False, actor=None, page=0):
        if table and table not in TABLES:
            raise Missing()
        with self.tx(export) as t:
            authorize(t, actor, "owner")
            rows = []
            if table:
                sql = ("SELECT lid,kind,mime,'' AS content FROM files WHERE kind NOT LIKE 'part:%'"
                       if table == "files" else self.table_sql(table))
                if table == "media_assets":
                    sql = "SELECT slot,filename,tags,'' AS content FROM media_assets"
                if export:
                    rows = t.all(sql)
                else:
                    # These tables use the first two columns as a composite key.
                    composite = {"identities", "files", "enrollments", "completions", "reviews",
                                 "study_reviews", "rewards", "sync_receipts", "manager_grants",
                                 "cms_heads", "catalog_order", "hidden_items"}
                    order = " ORDER BY 1,2" if table in composite else " ORDER BY 1"
                    if table == "audit":
                        order = " ORDER BY created DESC,id DESC"
                    rows = t.all(sql + order + " LIMIT 151 OFFSET ?", (page*150,))
            for row in rows:
                if table in STUDY_TABLES or table in EXTRA:
                    for col in row.keys() - {
                        "id",
                        "uid",
                        "created",
                        "updated",
                        "started",
                        "finished",
                        "revision",
                        "mode",
                        "scale",
                        "due",
                        "repetitions",
                        "days",
                        "ease",
                    }:
                        row[col] = "[private]"
                for k in (
                    "password",
                    "otp",
                    "content",
                    "logo",
                    "subject",
                    "answer",
                    "source",
                ):
                    if k in row:
                        row[k] = "[private]"
            if export:
                t.log(actor, "csv", table)
                out = io.StringIO()
                w = csv.writer(out)
                if rows:
                    w.writerow(rows[0].keys())
                for row in rows:
                    w.writerow(safe_cell(v) for v in row.values())
                return out.getvalue()
            return dict(
                rows=rows[:150], page=page, more=len(rows)>150,
                table=table,
                tables=TABLES,
                worker=t.one("SELECT started,completed,processed FROM reminder_status WHERE id=1"),
                stale_before=now()-7200,
                login_requests=t.one("SELECT count(*) n FROM login_help WHERE requested>?", (now()-7*86400,))["n"],
                channels=CHANNELS,
                configured=configured_channels(self.push),
                verified_providers={r["provider"]:r["verified"] for r in t.all("SELECT * FROM provider_activity")},
                deliveries=t.all("""SELECT channel,state,count(*) total FROM outbox
                    WHERE state IN ('pending','sending','dead') GROUP BY channel,state
                    ORDER BY channel,state"""),
                queue=t.all("SELECT * FROM courses WHERE state='pending'"),
                events=t.all("SELECT * FROM audit ORDER BY created DESC,id DESC LIMIT 100"),
            )

    def manage(self, u, data, files):
        action = field(data, "action")
        target = "site" if action=="settings" else field(data,"id")
        with self.tx(True) as t:
            authorize(t, u["id"], "owner", lock=True)
            if action == "user":
                if target == u["id"]:
                    raise Invalid()
                return team_change(t, u["id"], data)
            elif action in ("approve", "reject"):
                if action == "approve":
                    ensure_ready(t, target)
                if not t.run(
                    "UPDATE courses SET state=? WHERE id=? AND state='pending'",
                    ("published" if action == "approve" else "draft", target),
                ).rowcount:
                    raise Invalid()
                mark_course_edit(t,target)
            elif action == "settings":
                accent = field(data, "accent")
                langs = [k for k in LANGS if k in data.getlist("languages")]
                if not langs or not re.fullmatch("#[a-fA-F0-9]{6}", accent):
                    raise Invalid()
                logo = image_data(files["logo"], {}) if files.get("logo") else None
                t.run(
                    "UPDATE settings SET brand=?,accent=?,languages=?,logo=COALESCE(?,logo)",
                    (
                        field(data, "brand", 36),
                        accent,
                        ",".join(langs),
                        logo,
                    ),
                )
            else:
                raise Invalid()
            t.log(u["id"], action, target)

    def backup(self, actor, download=False):
        with self.tx(True) as t:
            if self.pg:
                t.run("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            authorize(t, actor, "owner")
            t.log(actor, "backup")
            data = {name: t.all(self.table_sql(name)) for name in TABLES if name != "files"}
            data["files"] = []
            data["submission_checks"] = t.all("SELECT * FROM submission_checks")
            data["lesson_checks"] = t.all("SELECT * FROM lesson_checks")
            if t.one("SELECT 1 FROM files WHERE kind LIKE 'part:%'"):
                parts = t.one("SELECT count(*) AS total FROM files")["total"]
                handle = media_archive.archive(t, self.fernet, data, parts)
                if download:
                    return handle
                with handle:
                    return handle.read()
            data["files"] = t.all("SELECT * FROM files")
            token = self.fernet.encrypt(json.dumps(data).encode()).decode()
            return json.dumps({"format": "learnflow-1", "encrypted": token})

    def restore(self, actor, blob):
        try:
            data = media_archive.unpack(blob, self.fernet)
            checks = data.pop("lesson_checks", [])
            results = data.pop("submission_checks", [])
            if not isinstance(checks, list) or not isinstance(results, list):
                raise Invalid()
            if set(data) == set(BASE_TABLES):
                data.update({name: [] for name in STUDY_TABLES})
            if set(data) == set(BASE_TABLES + STUDY_TABLES):
                data.update({name: [] for name in JUDGE_TABLES})
            legacy = set(TABLES) - set(EXTRA)
            if set(data) == legacy - {"deadlines", "sync_receipts"}:
                data.update(deadlines=[], sync_receipts=[])
            if set(data) == legacy:
                data.update({name: [] for name in EXTRA})
                for u in data["users"]:
                    if u["role"] == "admin":
                        u["role"] = "manager"
                # A legacy archive carries no ownership. Keep the designated account.
                for u in data["users"]:
                    if u["id"] == actor and u["active"]:
                        u["role"] = "owner"
            if set(data) != set(TABLES) or not any(
                r["id"] == actor and r["role"] == "owner" and r["active"] == 1
                for r in data["users"]
            ):
                raise Invalid()
        except (InvalidToken, KeyError, ValueError, TypeError, AttributeError):
            raise Invalid() from None
        with self.tx(True) as t:
            if self.pg:
                t.run("LOCK TABLE " + ",".join(TABLES) + " IN ACCESS EXCLUSIVE MODE")
            authorize(t, actor, "owner", lock=True)
            # Restore application content only. Never replay old passwords, roles, grants,
            # provider identities or page rules. Refuse mismatched identity sets.
            live = {
                r["id"]: (r["role"], r["active"])
                for r in t.all("SELECT id,role,active FROM users")
            }
            if live != {u["id"]: (u["role"], u["active"]) for u in data["users"]}:
                raise Invalid()
            for u in data["users"]:
                t.run("UPDATE users SET name=? WHERE id=?", (u["name"], u["id"]))
            t.run("DELETE FROM sessions")
            t.run("DELETE FROM login_proofs")
            preserve = {
                "users",
                "identities",
                "audit",
                "manager_grants",
                "page_rules",
                "sync_receipts",
                "notes",
            }
            restore_notes(t,data["notes"])
            content = [n for n in TABLES if n not in preserve]
            for name in reversed(content):
                t.run("DELETE FROM " + name)  # nosec B608
            for name in content:
                cols = [
                    d[0] for d in t.run(self.table_sql(name) + " LIMIT 0").description
                ]
                prefix = "INSERT INTO " + name
                sql = prefix + " VALUES(" + ",".join("?" for _ in cols) + ")"
                for row in data[name]:
                    t.run(sql, tuple(row[k] for k in cols))
            # No open Builder form, including an initial edit, predates this restore safely.
            for course in data["courses"]:
                mark_course_edit(t, course["id"])
            for result in results:
                t.run("INSERT INTO submission_checks(submission,revision,outcomes) VALUES(?,?,?)",
                      (result["submission"], result["revision"], result["outcomes"]))
            # Deleting completions cascades to checks. Restore recorded evidence only.
            for check in checks:
                t.run("INSERT INTO lesson_checks(uid,lid,method,checked_at) VALUES(?,?,?,?)",
                      (check["uid"], check["lid"], check["method"], check["checked_at"]))
            t.run("DELETE FROM telegram_challenges")
            t.run("DELETE FROM push_checks WHERE confirmed=0")
            t.run("""UPDATE outbox SET state='cancelled',lease=NULL
                     WHERE state IN ('pending','sending')""")
            t.log(actor, "restore")
