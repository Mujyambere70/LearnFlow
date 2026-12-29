"""Private calendar of unfinished work. Date-only lessons stay all-day events."""
from datetime import date, datetime, timezone
from cohorts import monday
from core_store import field, number
from db import Invalid, key
from urllib.parse import quote


# These two fixed expressions convert task deadlines to the same UTC day
# on both backends. All user data and paging values are bound parameters.
SQLITE_TIMED = "WITH timed AS (SELECT *,date(due,'unixepoch') utc_day FROM tasks)"
PG_TIMED = """WITH timed AS (
    SELECT *,to_char(to_timestamp(due) AT TIME ZONE 'UTC','YYYY-MM-DD') utc_day FROM tasks
)"""
PENDING = """, pending_work AS (
        SELECT 'lesson' kind,l.id,l.title,d.day,c.title parent,NULL AS due,NULL AS room,
               CASE WHEN d.day<? THEN 1 ELSE 0 END overdue
        FROM deadlines d JOIN lessons l ON l.id=d.lid JOIN modules m ON m.id=l.mid
        JOIN courses c ON c.id=m.cid JOIN enrollments e ON e.cid=c.id
        WHERE e.uid=? AND c.state='published'
        AND NOT EXISTS (SELECT 1 FROM completions x WHERE x.uid=e.uid AND x.lid=l.id)
        UNION ALL
        SELECT 'task',a.id,a.title,a.utc_day,r.title,a.due,a.room,
               CASE WHEN a.due<=? THEN 1 ELSE 0 END
        FROM timed a JOIN rooms r ON r.id=a.room JOIN members m ON m.room=r.id
        WHERE m.uid=? AND m.blocked=0 AND r.host<>m.uid
        AND NOT EXISTS (SELECT 1 FROM work w WHERE w.task=a.id AND w.uid=m.uid)
        UNION ALL
        SELECT 'personal',p.id,p.title,p.day,'LearnFlow',NULL,NULL,
               CASE WHEN p.day<? THEN 1 ELSE 0 END
        FROM personal_tasks p WHERE p.uid=? AND p.completed IS NULL
    )"""
EXPORT = """ SELECT * FROM pending_work WHERE overdue=0 ORDER BY day,kind DESC,due,id"""
WINDOW = """, summary AS (
    SELECT count(*) total,coalesce(sum(overdue),0) late FROM pending_work
), ranked AS (
    SELECT *,row_number() OVER (PARTITION BY overdue ORDER BY day,kind DESC,due,id) pos
    FROM pending_work
)
SELECT s.total,s.late,r.*
FROM summary s LEFT JOIN ranked r ON
    (r.overdue=1 AND s.late-r.pos>=? AND s.late-r.pos<?)
    OR (r.overdue=0 AND r.pos>? AND r.pos<=?)
ORDER BY r.overdue,CASE WHEN r.overdue=1 THEN -r.pos ELSE r.pos END"""


def pending(t, uid, stamp, *, view="dashboard", page=0):
    today = datetime.fromtimestamp(stamp, timezone.utc).date().isoformat()
    source = (PG_TIMED if t.pg else SQLITE_TIMED) + PENDING
    params = (today, uid, stamp, uid, today, uid)
    if view == "calendar":
        rows = t.all(source + EXPORT, params)
        total, late = len(rows), 0
    else:
        upcoming, overdue = {"dashboard": (8, 3), "upcoming": (20, 0), "overdue": (0, 20)}[view]
        offset = page * 20
        rows = t.all(source + WINDOW, (*params, offset, offset+overdue, offset, offset+upcoming))
        total, late = rows[0]["total"], rows[0]["late"]
        if rows[0]["id"] is None:
            rows = []
    for item in rows:
        if item["kind"] == "lesson":
            item["url"] = "/lesson/" + quote(item["id"], safe="")
        elif item["kind"] == "personal":
            item["url"] = "/planner/task/" + quote(item["id"], safe="")
        else:
            item["url"] = ("/cohorts/" + quote(item["room"], safe="") +
                           "#task-" + quote(item["id"], safe=""))
    return rows, total, late


def escape(value):
    clean = "".join(c if c >= " " else " " for c in value)
    return clean.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;")


def fold(line):
    # The 75-octet limit includes the space starting a continuation line.
    width = 0
    pieces = []
    for char in line:
        size = len(char.encode("utf-8"))
        if width + size > 75:
            pieces.append("\r\n ")
            width = 1
        pieces.append(char)
        width += size
    return "".join(pieces)


def calendar(entries, origin, stamp):
    def utc(value):
        return datetime.fromtimestamp(value, timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//LearnFlow//Study planner//EN",
             "CALSCALE:GREGORIAN"]
    for item in entries:
        if item["overdue"]:
            continue
        start = ("DTSTART:" + utc(item["due"]) if item["kind"] == "task"
                 else "DTSTART;VALUE=DATE:" + item["day"].replace("-", ""))
        lines.extend(["BEGIN:VEVENT", "UID:learnflow-" + item["kind"] + "-" +
                      quote(item["id"], safe="") + "@learnflow", "DTSTAMP:" + utc(stamp),
                      start, "TRANSP:TRANSPARENT",
                      "SUMMARY:" + escape(item["parent"] + " · " + item["title"]),
                      "URL:" + origin + item["url"], "END:VEVENT"])
    lines.append("END:VCALENDAR")
    return "\r\n".join(map(fold, lines)) + "\r\n"


def weekly_progress(t, uid, stamp):
    start = monday(stamp)
    stats = t.one("""SELECT count(*) minutes, count(DISTINCT CAST(minute/1440 AS BIGINT)) days,
                   (SELECT minutes FROM weekly_goals WHERE uid=?) AS target
                   FROM study_minutes WHERE uid=? AND minute BETWEEN ? AND ?""",
                  (uid, uid, start*1440, stamp//60))
    stats["start"] = start*86400
    stats["end"] = (start+6)*86400
    stats["left"] = max(0, (stats["target"] or 0)-stats["minutes"])
    return stats


def set_goal(t, uid, form):
    if form.get("action") == "clear":
        t.run("DELETE FROM weekly_goals WHERE uid=?", (uid,))
    elif form.get("action") == "set":
        t.run("""INSERT INTO weekly_goals VALUES(?,?) ON CONFLICT(uid)
                 DO UPDATE SET minutes=excluded.minutes""", (uid, number(form.get("minutes"), 10080)))
    else:
        raise Invalid()


def change_task(t, uid, task, form, stamp):
    action = form.get("action")
    if task and str(task["revision"]) != form.get("revision"):
        return None
    if action == "save":
        title = field(form, "title", 160)
        try:
            day = date.fromisoformat(field(form, "day", 10)).isoformat()
        except ValueError:
            raise Invalid() from None
        if task:
            t.run("""UPDATE personal_tasks SET title=?,day=?,revision=revision+1
                     WHERE uid=? AND id=?""", (title, day, uid, task["id"]))
            if task["completed"] is not None:
                return "completed"
        else:
            t.run("INSERT INTO personal_tasks(id,uid,title,day) VALUES(?,?,?,?)",
                  (key(), uid, title, day))
    elif task and action in ("complete", "reopen"):
        completed = stamp if action == "complete" else None
        t.run("""UPDATE personal_tasks SET completed=?,revision=revision+1 WHERE uid=? AND id=?""",
              (completed, uid, task["id"]))
        if completed:
            return "completed"
        day = task["day"]
    elif task and action == "delete" and form.get("confirm") == "yes":
        t.run("DELETE FROM personal_tasks WHERE uid=? AND id=?", (uid, task["id"]))
        return "upcoming"
    else:
        raise Invalid()
    return "overdue" if day < datetime.fromtimestamp(stamp, timezone.utc).date().isoformat() else "upcoming"
