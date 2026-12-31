"""Aggregate UTC time buckets without disclosing individual records to staff."""

from datetime import datetime, timezone
from collections import defaultdict
from db import now, Invalid
from roles import authorize
from quiz_results import THEORY_SCOPE
from cohorts import monday

TOPICS = {
    "Strings": "hello crowsnest picnic jump howler count apples gashlycrumb telephone bottles ransom rhyme shuffle encode",
    "Numbers": "minutes score median coins",
    "Data structures": "streak brackets grid transpose ranges unique",
    "Console I/O": "roll-call running-balance word-podium",
}


def label(day):
    return datetime.fromtimestamp(day * 86400, timezone.utc).strftime("%d %b %Y")


def pct(n, d):
    return round(100 * n / d, 1) if d else None


def chart(title, description, entries, unit=""):
    entries = list(entries)
    maximum = (
        100 if unit == "%" else max([1] + [v for _, v in entries if v is not None])
    )
    return dict(
        title=title,
        description=description,
        rows=[
            dict(
                label=k,
                value="No data" if v is None else str(v) + unit,
                width=round(100 * (v or 0) / maximum, 2),
            )
            for k, v in entries
        ],
    )


def admin_metrics(t, stamp, days):
    day = stamp // 86400
    start = (day - days + 1) * 86400
    funnel = t.one(
        """SELECT COUNT(DISTINCT a.id) students,COUNT(DISTINCT e.uid) enrolled,COUNT(DISTINCT c.uid) finished
        FROM (SELECT id FROM users WHERE active=1 AND role='student') a
        LEFT JOIN enrollments e ON a.id=e.uid LEFT JOIN certificates c ON c.uid=e.uid AND c.cid=e.cid"""
    )
    counts = t.one(
        """SELECT count(*) n,count(c.id) done FROM enrollments e JOIN users u ON e.uid=u.id
        LEFT JOIN certificates c ON c.uid=e.uid AND c.cid=e.cid WHERE u.active=1 AND u.role='student'"""
    )
    quizzes = t.one(
        """SELECT count(*) n,COALESCE(sum(passed),0) done FROM quiz_events q JOIN users u ON q.uid=u.id
        WHERE u.active=1 AND u.role='student' AND q.stamp BETWEEN ? AND ?""",
        (start, stamp),
    )
    theory = t.one(
        """SELECT count(*) n,COALESCE(sum(CASE WHEN a.target LIKE '% pass=1' THEN 1 ELSE 0 END),0) done
           FROM audit a JOIN users u ON a.actor=u.id
           WHERE u.active=1 AND u.role='student' AND a.event IN ('lesson quiz','final exam')
           AND a.created BETWEEN ? AND ?""", (start, stamp))
    active = {
        r["day"]: r["n"]
        for r in t.all(
            """SELECT CAST(minute/1440 AS BIGINT) AS day,count(DISTINCT m.uid) n
        FROM study_minutes m JOIN users u ON u.id=m.uid WHERE u.active=1 AND u.role='student' AND minute BETWEEN ? AND ? GROUP BY 1""",
            (start // 60, stamp // 60),
        )
    }
    top = t.all(
        """SELECT problem,count(*) n FROM code_submissions s JOIN users u ON s.uid=u.id
        WHERE u.active=1 AND u.role='student' AND created BETWEEN ? AND ? GROUP BY problem ORDER BY n DESC,problem LIMIT 8""",
        (start, stamp),
    )
    return [
        chart(
            "Enrollment funnel",
            "Lifetime distinct active student accounts with at least one enrollment or certificate.",
            funnel.items(),
        ),
        chart(
            "Completion rates",
            f"Lifetime certificates / enrollments ({counts['done']}/{counts['n']}). Perfect, on-time StudyMate quizzes / non-typing attempts ({quizzes['done']}/{quizzes['n']}). Passed theory quizzes and finals / graded attempts ({theory['done']}/{theory['n']}). Both include retries in the selected period.",
            [
                ("Courses", pct(counts["done"], counts["n"])),
                ("StudyMate", pct(quizzes["done"], quizzes["n"])),
                ("Theory quiz", pct(theory["done"], theory["n"])),
            ],
            "%",
        ),
        chart(
            "Daily active learners",
            "Distinct active student accounts with at least one recorded study minute per UTC day.",
            [(label(d), active.get(d, 0)) for d in range(day - days + 1, day + 1)],
        ),
        chart(
            "Top coding problems",
            "Browser-reported submissions in the period, including retries.",
            [(r["problem"], r["n"]) for r in top],
        ),
    ]


class InsightMixin:
    def analytics(self, uid, days, admin=False):
        if days not in (7, 28, 84):
            raise Invalid()
        stamp = now()
        day = stamp // 86400
        start = (day - days + 1) * 86400
        with self.tx() as t:
            if admin:
                authorize(t, uid, path="/admin/analytics")
                return admin_metrics(t, stamp, days)
            if not t.one(
                "SELECT 1 FROM users WHERE id=? AND active=1 AND role='student'", (uid,)
            ):
                raise PermissionError()
            exams = t.all("""SELECT a.event,count(*) n,
                          SUM(CASE WHEN a.target LIKE '% pass=1' THEN 1 ELSE 0 END) done
                          """ + THEORY_SCOPE + """
                          AND a.created BETWEEN ? AND ? GROUP BY a.event ORDER BY a.event DESC""",
                          (uid, start, stamp))
            weeks = defaultdict(int)
            for r in t.all(
                "SELECT minute FROM study_minutes WHERE uid=? AND minute BETWEEN ? AND ?",
                (uid, start // 60, stamp // 60),
            ):
                weeks[monday(r["minute"] * 60)] += 1
            recall = t.one(
                """SELECT count(*) n, SUM(CASE WHEN grade>=3 THEN 1 ELSE 0 END) retained
            FROM recall_events WHERE uid=? AND stamp BETWEEN ? AND ?""",
                (uid, start, stamp),
            )
            groups = defaultdict(lambda: [0, 0])
            for r in t.all(
                """SELECT problem,sum(passed) passed,sum(total) total FROM code_submissions
                WHERE uid=? AND created BETWEEN ? AND ? GROUP BY problem""",
                (uid, start, stamp),
            ):
                topic = next(
                    (k for k, v in TOPICS.items() if r["problem"] in v.split()),
                    "Custom exercises",
                )
                groups[topic][0] += r["passed"]
                groups[topic][1] += r["total"]
        charts = [
            chart(
                "Weekly study hours",
                "Estimated from distinct active minutes on learning pages divided by 60. Weeks begin Monday. Partial weeks include only selected days.",
                [
                    (label(d), round(weeks[d] / 60, 2))
                    for d in range(monday(start), day + 1, 7)
                ],
                " h",
            ),
            chart(
                "Flashcard retention",
                f"Ratings of 3 or higher / all recorded reviews ({recall['retained'] or 0}/{recall['n']}). Self-rated, including synced reviews.",
                [("Recall", pct(recall["retained"], recall["n"]))],
                "%",
            ),
            chart(
                "Coding accuracy by topic",
                "Passed cases / all reported test cases across all attempts, including retries. Practice only.",
                [(k, pct(*v)) for k, v in sorted(groups.items())],
                "%",
            ),
        ]
        grades = defaultdict(list)
        for term in reversed(self.history(uid)):
            grades[term["scale"]].append((term["title"], float(term["average"])))
        for scale, rows in grades.items() or [("", [])]:
            charts.append(
                chart(
                    "GPA trajectory · " + scale,
                    "All saved semesters in save order, weighted by credits. Scales are shown separately.",
                    rows,
                )
            )
        charts.append(chart(
            "Quiz pass rates",
            "Each submission counts once, including retries. Only published courses you are enrolled in appear here.",
            [(("Final exam" if r["event"] == "final exam" else "Theory quiz") +
              f" ({r['done']}/{r['n']})", pct(r["done"], r["n"])) for r in exams], "%"
        ))
        return charts
