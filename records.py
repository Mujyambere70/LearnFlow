"""CSV is a bounded batch of changes to existing, explicitly editable records."""

import csv
import hashlib
import io
import json
from db import Invalid, Missing
from roles import authorize, audit_change
from cms_store import mark_course_edit

# Table, readable fields, editable field lengths. Never derive identifiers from request text.
FIELDS = {
    "users": ("id name role active", {}),
    "courses": ("id title summary tags state", dict(title=120, summary=700, tags=120)),
    "modules": ("id cid title", dict(title=120)),
    "lessons": ("id mid title", dict(title=120)),
    "posts": ("id lid uid body", dict(body=2000)),
    "certificates": ("id uid cid title issued", {}),
    "code_submissions": ("id uid problem passed total elapsed created", {}),
    "cms_versions": ("id slot lang created", {}),
}


def safe_cell(v):
    return (
        "'" + v
        if isinstance(v, str)
        and (
            v.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠"))
            or v.startswith(("\r", "\n", "\t"))
        )
        else v
    )


def data_access(t, uid, table, ability):
    if table not in FIELDS:
        raise Missing()
    grants = authorize(t, uid, ability, path="/admin/data", lock=ability == "data.edit")
    if table in ("users", "posts", "certificates", "code_submissions", "cms_versions"):
        authorize(t, uid, "owner")
    elif ability == "data.edit" and "catalog.manage" not in grants:
        raise PermissionError()
    elif ability == "data.edit":
        authorize(t, uid, path="/admin/catalog")
    return FIELDS[table]


def read_csv(raw, table):
    if table not in FIELDS:
        raise Missing()
    if not raw or len(raw) > 500000:
        raise Invalid()
    try:
        reader = csv.reader(
            io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True
        )
        header = next(reader)
        if (
            not header
            or header[0] != "id"
            or len(header) < 2
            or len(set(header)) != len(header)
            or not set(header[1:]) <= FIELDS[table][1].keys()
        ):
            raise Invalid()
        rows = []
        for values in reader:
            if (
                len(values) != len(header)
                or len(rows) >= 200
                or any("\0" in x for x in values)
            ):
                raise Invalid()
            rows.append(dict(zip(header, values)))
        if not rows or len(set(r["id"] for r in rows)) != len(rows):
            raise Invalid()
        return rows
    except (UnicodeError, StopIteration, csv.Error) as exc:
        raise Invalid() from exc


class RecordsMixin:
    def records(self, uid, table, args, export=False):
        with self.tx(export) as t:
            cols, editable = data_access(
                t, uid, table, "data.export" if export else "data.view"
            )
            fields = cols.split()
            sort = args.get("sort", "id")
            if sort not in fields:
                raise Invalid()
            q = args.get("q", "").casefold()[:120]
            direction = " DESC" if args.get("dir") == "desc" else " ASC"
            where = " OR ".join("lower(CAST(" + k + " AS TEXT)) LIKE ?" for k in fields)
            sql = f"SELECT {','.join(fields)} FROM {table} WHERE {where} ORDER BY {sort}{direction},id"  # nosec B608
            args_sql = ["%" + q + "%"] * len(fields)
            if not export:
                page = args.get("page", "1")
                if not page.isdecimal() or len(page) > 6 or int(page) < 1:
                    raise Invalid()
                return t.all(
                    sql + " LIMIT 50 OFFSET ?", args_sql + [(int(page) - 1) * 50]
                )
            rows = t.all(sql, args_sql)
            t.log(uid, "csv", table)
            out = io.StringIO()
            w = csv.writer(out)
            fields = ["id", *editable] if editable else fields
            w.writerow(fields)
            for row in rows:
                w.writerow(safe_cell(row[k]) for k in fields)
            return out.getvalue()

    def batch(self, uid, table, raw, confirm=None):
        rows = read_csv(raw, table)
        with self.tx(True) as t:
            _, allowed = data_access(t, uid, table, "data.edit")
            changes = []
            touched = set()
            for row in sorted(rows, key=lambda r: r["id"]):
                rid = row.pop("id")
                if len(rid) > 100:
                    raise Invalid()
                keys = [k for k in allowed if k in row]
                # Lock the parent first, like Builder and catalog moderation.
                if table != "posts":
                    parent = t.one({
                        "courses": "SELECT id cid FROM courses WHERE id=?",
                        "modules": "SELECT cid FROM modules WHERE id=?",
                        "lessons": "SELECT m.cid FROM modules m JOIN lessons l ON l.mid=m.id WHERE l.id=?",
                    }[table], (rid,))
                    if not parent:
                        raise Missing()
                    cid = parent["cid"]
                    if cid not in touched:
                        course = t.one("SELECT state FROM courses WHERE id=?", (cid,), True)
                        if not course or course["state"] != "draft":
                            raise Invalid()
                        touched.add(cid)
                old = t.one(
                    f"SELECT {','.join(keys)} FROM {table} WHERE id=?", (rid,), True  # nosec B608
                )
                if not old:
                    raise Missing()
                new = {k: row[k].strip() for k in keys}
                if any(not v or len(v) > allowed[k] for k, v in new.items()):
                    raise Invalid()
                changes.append((rid, old, new))
            digest = hashlib.sha256(
                json.dumps([uid, table, changes], sort_keys=True).encode()
            ).hexdigest()
            if confirm is not None:
                if digest != confirm:
                    raise Invalid()
                for cid in touched:
                    mark_course_edit(t,cid)
                for rid, old, new in changes:
                    assignments = ",".join(k + "=?" for k in new)
                    t.run(
                        f"UPDATE {table} SET {assignments} WHERE id=?",  # nosec B608
                        (*new.values(), rid),
                    )

                    # Hash free text instead of retaining sensitive user content in the audit trail.
                    def redacted(values):
                        return {
                            k: "sha256:" + hashlib.sha256(v.encode()).hexdigest()
                            for k, v in values.items()
                        }

                    audit_change(
                        t, uid, "edit " + table, rid, redacted(old), redacted(new)
                    )
            return changes, digest
