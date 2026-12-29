"""Private calendar of unfinished work. Date-only lessons stay all-day events."""
from datetime import datetime, timezone
from urllib.parse import quote


def pending(t, uid, stamp):
    today = datetime.fromtimestamp(stamp, timezone.utc).date().isoformat()
    entries = t.all(
        """SELECT l.id,l.title,d.day,c.title parent FROM deadlines d
           JOIN lessons l ON l.id=d.lid JOIN modules m ON m.id=l.mid
           JOIN courses c ON c.id=m.cid JOIN enrollments e ON e.cid=c.id
           WHERE e.uid=? AND c.state='published'
           AND NOT EXISTS (SELECT 1 FROM completions x WHERE x.uid=e.uid AND x.lid=l.id)""",
        (uid,))
    for item in entries:
        item.update(kind="lesson", overdue=item["day"] < today,
                    url="/lesson/" + quote(item["id"], safe=""))
    for item in t.all(
        """SELECT a.id,a.title,a.room,a.due,r.title parent FROM tasks a
           JOIN rooms r ON r.id=a.room JOIN members m ON m.room=r.id
           WHERE m.uid=? AND m.blocked=0 AND r.host<>m.uid
           AND NOT EXISTS (SELECT 1 FROM work w WHERE w.task=a.id AND w.uid=m.uid)""",
        (uid,)):
        day = datetime.fromtimestamp(item["due"], timezone.utc).date().isoformat()
        item.update(kind="task", day=day, overdue=item["due"] <= stamp,
                    url="/cohorts/" + quote(item["room"], safe="") + "#task-" + quote(item["id"], safe=""))
        entries.append(item)
    # Timed assignments precede the all-day lesson deadline on the same day.
    entries.sort(key=lambda r: (r["day"], r["kind"] == "lesson", r.get("due", 0), r["id"]))
    return entries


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
