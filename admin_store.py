import csv
import io
import json
import re
from cryptography.fernet import InvalidToken
from db import Missing, TABLES, Invalid, BASE_TABLES, STUDY_TABLES, JUDGE_TABLES
from core_store import field, ROLES
from lms_store import upload
from i18n import LANGS


class AdminMixin:
    """Only SQL identifiers in the fixed TABLES list enter admin queries. Values use bindings."""

    @staticmethod
    def table_sql(name):
        if name not in TABLES:
            raise Missing()
        return "SELECT * FROM " + name  # nosec B608

    def dashboard(self, table=None, export=False, actor=None):
        if table and table not in TABLES:
            raise Missing()
        with self.tx(export) as t:
            rows = []
            if table:
                sql = self.table_sql(table)
                rows = t.all(sql if export else sql + " LIMIT 150")
            for row in rows:
                if table in STUDY_TABLES:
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
                    w.writerow(
                        (
                            "'" + v
                            if isinstance(v, str)
                            and v.lstrip().startswith(("=", "+", "-", "@"))
                            else v
                        )
                        for v in row.values()
                    )
                return out.getvalue()
            return dict(
                rows=rows,
                table=table,
                tables=TABLES,
                users=t.all(
                    "SELECT id,name,email,role,active FROM users ORDER BY name"
                ),
                queue=t.all("SELECT * FROM courses WHERE state='pending'"),
                events=t.all("SELECT * FROM audit ORDER BY created DESC LIMIT 100"),
            )

    def manage(self, u, data, files):
        action = field(data, "action")
        target = data.get("id", "site")
        with self.tx(True) as t:
            if action == "user":
                role = field(data, "role")
                if role not in ROLES or target == u["id"]:
                    raise Invalid()
                if not t.run(
                    "UPDATE users SET role=?,active=? WHERE id=?",
                    (role, int("active" in data), target),
                ).rowcount:
                    raise Invalid()
                t.run("DELETE FROM sessions WHERE uid=?", (target,))
            elif action in ("approve", "reject"):
                if not t.run(
                    "UPDATE courses SET state=? WHERE id=? AND state='pending'",
                    ("published" if action == "approve" else "draft", target),
                ).rowcount:
                    raise Invalid()
            elif action == "settings":
                accent = field(data, "accent")
                langs = [k for k in LANGS if k in data.getlist("languages")]
                if not langs or not re.fullmatch("#[a-fA-F0-9]{6}", accent):
                    raise Invalid()
                logo = upload(files.get("logo"), "logo")
                t.run(
                    "UPDATE settings SET brand=?,accent=?,languages=?,logo=COALESCE(?,logo)",
                    (
                        field(data, "brand", 36),
                        accent,
                        ",".join(langs),
                        logo[1] if logo else None,
                    ),
                )
            else:
                raise Invalid()
            t.log(u["id"], action, target)

    def backup(self, actor):
        with self.tx(True) as t:
            if self.pg:
                t.run("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            t.log(actor, "backup")
            data = {name: t.all(self.table_sql(name)) for name in TABLES}
            token = self.fernet.encrypt(json.dumps(data).encode()).decode()
            return json.dumps({"format": "learnflow-1", "encrypted": token})

    def restore(self, actor, blob):
        try:
            data = json.loads(self.fernet.decrypt(json.loads(blob)["encrypted"]))
            if set(data) == set(BASE_TABLES):
                data.update({name: [] for name in STUDY_TABLES})
            if set(data) == set(BASE_TABLES + STUDY_TABLES):
                data.update({name: [] for name in JUDGE_TABLES})
            if set(data) != set(TABLES) or not any(
                r["id"] == actor and r["role"] == "admin" and r["active"]
                for r in data["users"]
            ):
                raise Invalid()
        except (InvalidToken, KeyError, ValueError, TypeError):
            raise Invalid() from None
        with self.tx(True) as t:
            if self.pg:
                t.run("LOCK TABLE " + ",".join(TABLES) + " IN ACCESS EXCLUSIVE MODE")
            t.run("DELETE FROM sessions")
            for name in reversed(TABLES):
                t.run("DELETE FROM " + name)  # nosec B608
            for name in TABLES:
                cols = [
                    d[0] for d in t.run(self.table_sql(name) + " LIMIT 0").description
                ]
                marks = ",".join("?" for _ in cols)
                prefix = "INSERT INTO " + name
                sql = prefix + " VALUES(" + marks + ")"
                for row in data[name]:
                    t.run(sql, tuple(row[k] for k in cols))
            t.log(actor, "restore")
