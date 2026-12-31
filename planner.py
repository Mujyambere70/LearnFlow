"""Private calendar of unfinished work. Date-only lessons stay all-day events."""
from datetime import date, datetime, timedelta, timezone
import hmac
import json
import re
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
# Shared by the planner, calendar and reminder worker. Always recheck access and
# completion, even if a course or exercise was unpublished after scheduling.
ACTIVE_REVIEWS = """active_reviews AS (
        SELECT p.uid,p.kind,p.target,p.day,l.title,c.title parent
        FROM review_plans p JOIN lessons l ON l.id=p.target
        JOIN modules m ON m.id=l.mid JOIN courses c ON c.id=m.cid
        JOIN enrollments e ON e.cid=c.id AND e.uid=p.uid
        WHERE p.kind='theory' AND c.state='published' AND l.question<>''
        AND NOT EXISTS (SELECT 1 FROM completions x WHERE x.uid=p.uid AND x.lid=l.id)
        UNION ALL
        SELECT p.uid,p.kind,p.target,p.day,p.target,'PyJudge'
        FROM review_plans p WHERE p.kind='code'
        AND EXISTS (SELECT 1 FROM code_submissions s WHERE s.uid=p.uid
                    AND s.problem=p.target AND s.passed<s.total)
        AND NOT EXISTS (SELECT 1 FROM problem_edits z WHERE z.slug=p.target AND z.state<>'published')
        AND NOT EXISTS (SELECT 1 FROM rewards r WHERE r.uid=p.uid AND r.event='solve:'||p.target)
    )"""
ALL_WORK = """, all_work AS (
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
        UNION ALL
        SELECT r.kind,r.target,r.title,r.day,r.parent,NULL,NULL,
               CASE WHEN r.day<? THEN 1 ELSE 0 END
        FROM active_reviews r WHERE r.uid=?
    )"""
PENDING = ", " + ACTIVE_REVIEWS + ALL_WORK
EXPORT = """ SELECT * FROM pending_work WHERE overdue=0 ORDER BY day,kind DESC,due,id"""
DAY = """
, summary AS (SELECT count(*) total,coalesce(sum(overdue),0) late FROM pending_work)
SELECT s.*,p.* FROM summary s LEFT JOIN (
    SELECT * FROM pending_work ORDER BY overdue,kind DESC,due,id LIMIT 20 OFFSET ?
) p ON 1=1 ORDER BY overdue,kind DESC,due,id"""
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


def pending(t, uid, stamp, *, view="dashboard", page=0, window=None):
    today = datetime.fromtimestamp(stamp, timezone.utc).date().isoformat()
    source = (PG_TIMED if t.pg else SQLITE_TIMED) + PENDING
    params = (today, uid, stamp, uid, today, uid, today, uid)
    if view == "day":
        # Keep unfinished items on their original date after the deadline passes.
        source += ", pending_work AS (SELECT * FROM all_work WHERE day=?)"
        params += (window[0],)
    elif window:
        # Limit the result before ranking, including for the matching calendar.
        source += """, pending_work AS (
            SELECT * FROM all_work WHERE overdue=0 AND day BETWEEN ? AND ?
        )"""
        params += window
    else:
        source += ", pending_work AS (SELECT * FROM all_work)"
    if view == "day":
        rows = t.all(source + DAY, (*params, page*20))
        total, late = rows[0]["total"], rows[0]["late"]
        if rows[0]["id"] is None:
            rows = []
    elif view == "calendar":
        rows = t.all(source + EXPORT, params)
        total, late = len(rows), 0
    else:
        upcoming, overdue = {"dashboard": (8, 3), "upcoming": (20, 0), "overdue": (0, 20)}[view]
        offset = page * 20
        rows = t.all(source + WINDOW, (*params, offset, offset+overdue, offset, offset+upcoming))
        total, late = rows[0]["total"], rows[0]["late"]
        if rows[0]["id"] is None:
            rows = []
    problems = {}
    if any(item["kind"] == "code" for item in rows):
        from cms_store import catalog_problems
        problems = catalog_problems(t)
    for item in rows:
        if item["kind"] in ("theory","code"):
            if item["kind"] == "code":
                item["title"] = problems.get(item["id"], {}).get("title", item["id"])
            item["url"] = "/results/review#"+item["kind"]+"-"+quote(item["id"],safe="")
        elif item["kind"] == "lesson":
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


def calendar(entries, origin, stamp, alarm=False):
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
                      "SUMMARY:" + escape(("Review · " if item["kind"] in ("theory","code") else "") +
                                          item["parent"] + " · " + item["title"]),
                      "URL:" + origin + item["url"]])
        if alarm:
            lines.extend(["BEGIN:VALARM", "ACTION:DISPLAY", "TRIGGER:-P1D",
                          "DESCRIPTION:LearnFlow", "END:VALARM"])
        lines.append("END:VEVENT")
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


def task_dates(first, form):
    count = number(form.get("count", "1"), 16)
    step = form.get("interval", "7")
    if step not in ("1", "7", "14"):
        raise Invalid()
    try:
        start = date.fromisoformat(first)
        return [(start + timedelta(days=i*int(step))).isoformat() for i in range(count)]
    except (OverflowError, ValueError):
        raise Invalid() from None


def record_series(t, uid, form, title, days, stamp, secret):
    # Use one private receipt for the whole operation. A repeat after a lost
    # response must not duplicate the series or recreate deleted dates.
    nonce = form.get("series_id")
    if nonce is None:
        return True
    if not re.fullmatch("[0-9a-f]{32}", nonce):
        raise Invalid()
    payload = json.dumps(["planner-v1", uid, nonce, title, days]).encode()
    if isinstance(secret, str):
        secret = secret.encode()
    op = "planner:" + hmac.digest(secret, payload, "sha256").hex()
    return t.run("INSERT INTO sync_receipts VALUES(?,?,?) ON CONFLICT DO NOTHING",
                 (uid, op, stamp)).rowcount


def change_task(t, uid, task, form, stamp, secret):
    action = form.get("action")
    if task and str(task["revision"]) != form.get("revision"):
        return None
    if action == "save":
        title = field(form, "title", 160)
        days = task_dates(field(form, "day", 10), form)
        day = days[0]
        if task:
            if len(days) != 1:
                raise Invalid()
            t.run("""UPDATE personal_tasks SET title=?,day=?,revision=revision+1
                     WHERE uid=? AND id=?""", (title, day, uid, task["id"]))
            if task["completed"] is not None:
                return "completed"
        elif record_series(t, uid, form, title, days, stamp, secret):
            for due in days:
                t.run("INSERT INTO personal_tasks(id,uid,title,day) VALUES(?,?,?,?)",
                      (key(), uid, title, due))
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
