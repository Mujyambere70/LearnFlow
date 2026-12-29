"""Read-only lesson receipts. Never load answer keys or student source code."""
from datetime import datetime, timezone
import json
import re

from roles import authorize


def unpack(row):
    row["date"] = datetime.fromtimestamp(row["created"], timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    if row["kind"] == "code":
        row["passed"] = row["score"] == row["total"]
    elif row["kind"] == "deck":
        result = json.loads(row.pop("detail"))
        row.update(score=result["score"], total=len(result["correct"]), passed=all(result["correct"]))
    else:
        match = re.fullmatch(r"\S+ (\d+)/(\d+) written=([01]) pass=([01])", row.pop("detail"))
        if not match:
            return None
        score, total, written, passed = map(int, match.groups())
        row.update(score=score, total=total, written=written, passed=passed)
    return row


class QuizResultsMixin:
    def quiz_results(self, user, cid, lid="", page=0, receipt="", learner=""):
        uid = user["id"]
        owner = user["role"] == "owner"
        learner = learner.strip()[:100] if owner else ""
        with self.tx() as t:
            course = self.course(t, cid, user)
            if owner:
                authorize(t, uid, "owner")
            elif user["role"] != "student" or not t.one(
                "SELECT 1 FROM enrollments WHERE uid=? AND cid=?", (uid, cid)
            ):
                raise PermissionError()
            lessons = t.all("""SELECT l.id,l.title,l.lab FROM lessons l JOIN modules m ON m.id=l.mid
                WHERE m.cid=? ORDER BY m.pos,l.pos,l.id""", (cid,))
            selected = next((lesson for lesson in lessons if lesson["id"] == lid), None)
            # Older theory scores already exist in the append-only audit log.
            # Code practice belongs to a problem, so use the current lesson mapping.
            rows = t.all("""
                WITH units AS (
                    SELECT l.id,l.title,l.lab,e.uid FROM lessons l
                    JOIN modules m ON m.id=l.mid JOIN enrollments e ON e.cid=m.cid
                    JOIN users student ON student.id=e.uid
                    WHERE m.cid=? AND (?=1 OR e.uid=?) AND (?='' OR l.id=?)
                    AND (?='' OR lower(student.name) LIKE lower(?) ESCAPE '!')

                ), results AS (
                    SELECT l.id lid,l.title,l.uid,a.id,a.created,a.event kind,a.target detail,
                           0 score,0 total
                    FROM units l JOIN audit a ON a.actor=l.uid AND substr(a.target,1,length(l.id)+1)=l.id||' '
                    WHERE a.event IN ('lesson quiz','final exam') AND (?='' OR a.id=?)
                    UNION ALL
                    SELECT l.id,l.title,l.uid,s.id,s.created,'code','',s.passed,s.total
                    FROM units l JOIN code_submissions s ON s.uid=l.uid AND 'code:'||s.problem=l.lab
                    WHERE ?=''
                    UNION ALL
                    SELECT l.id,l.title,l.uid,d.id,d.finished,'deck',d.result,0,0
                    FROM units l JOIN attempts d ON d.uid=l.uid AND d.mode=l.lab||':'||l.id
                    WHERE ?='' AND l.lab LIKE 'deck:%' AND d.finished IS NOT NULL
                )
                SELECT r.*,u.name FROM results r JOIN users u ON u.id=r.uid
                ORDER BY r.created DESC,r.id DESC,r.lid LIMIT 21 OFFSET ?
            """, (cid, int(owner), uid, lid, lid, learner,
                  "%" + learner.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%",
                  receipt, receipt, receipt, receipt, page * 20))
            return dict(c=course, selected=selected, learner=learner, lessons=lessons, lid=lid, page=page, more=len(rows)>20,
                        results=list(filter(None, map(unpack, rows[:20]))), owner=owner)
