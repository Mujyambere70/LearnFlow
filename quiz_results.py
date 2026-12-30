"""Read-only lesson receipts. Never load answer keys or student source code."""
from datetime import datetime, timezone
import json
import re

from roles import authorize
from course_quiz import review_prompts
from db import Missing


def unpack(row):
    row["date"] = datetime.fromtimestamp(row["created"], timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    if row["kind"] == "code":
        row["passed"] = row["score"] == row["total"]
    elif row["kind"] == "deck":
        result = json.loads(row.pop("detail"))
        row.update(score=result["score"], total=len(result["correct"]), passed=all(result["correct"]))
    else:
        match = re.fullmatch(
            r"\S+ (\d+)/(\d+) written=([01])(?: missed=(?P<missed>[0-9,]+))? pass=([01])",
            row.pop("detail"))
        if not match:
            return None
        score, total, written, passed = map(int, match.group(1, 2, 3, 5))
        row["missed"] = (match["missed"] or "").replace(",", ", ")
        row.update(score=score, total=total, written=written, passed=passed)
    return row


# The receipt starts with a lesson ID and a space. Use the same visibility
# rules for the learner's progress report and their individual receipts.
THEORY_SCOPE = """
    FROM audit a JOIN lessons l ON substr(a.target,1,length(l.id)+1)=l.id||' '
    JOIN modules m ON m.id=l.mid JOIN courses c ON c.id=m.cid
    JOIN enrollments e ON e.cid=c.id AND e.uid=a.actor
    WHERE a.actor=? AND a.event IN ('lesson quiz','final exam') AND c.state='published'
"""


def result_filter(tab, outcome):
    if outcome in ("passed", "review") or tab == "study" and outcome in ("typing", "expired"):
        return outcome
    return ""


def practice_query(t, uid, tab, outcome):
    """One filter for the full download and the paginated results page."""
    outcome = result_filter(tab, outcome)
    if tab == "code":
        sql = """SELECT id,problem,passed score,total,elapsed,created
                 FROM code_submissions WHERE uid=?"""
        if outcome:
            sql += " AND passed=total" if outcome == "passed" else " AND passed<total"
    else:
        sql = """SELECT id,mode,result,finished created FROM attempts
                 WHERE uid=? AND finished IS NOT NULL"""
        if outcome == "typing":
            sql += " AND mode IN ('en','ru')"
        elif outcome:
            # Restored archives can contain scores without a matching quiz_events row.
            expired = ("COALESCE((result::json->>'expired')::boolean,false)" if t.pg else
                       "COALESCE(json_extract(result,'$.expired'),0)")
            full = ("(result::json->>'score')::integer=json_array_length(result::json->'correct')" if t.pg else
                    "json_extract(result,'$.score')=json_array_length(result,'$.correct')")
            sql += " AND mode NOT IN ('en','ru') AND "
            if outcome == "expired":
                sql += expired
            else:
                sql += ("NOT " if outcome == "review" else "") + "(" + full + " AND NOT " + expired + ")"
    return sql + " ORDER BY created DESC,id DESC", (uid,)


class QuizResultsMixin:
    def theory_history(self, uid, page=0, limit=20, outcome=""):
        if outcome not in ("passed", "review"):
            outcome = ""
        suffix = "% pass=1" if outcome == "passed" else "% pass=0"
        with self.tx() as t:
            rows = t.all("""SELECT a.id,a.created,a.event kind,a.target detail,
                                l.id lid,l.title,c.id cid,c.title course
                         """ + THEORY_SCOPE + """
                         AND (?='' OR a.target LIKE ?)
                         ORDER BY a.created DESC,a.id DESC LIMIT ? OFFSET ?""",
                         (uid, outcome, suffix, limit+1, page*limit))
        return dict(rows=list(filter(None, map(unpack, rows[:limit]))), more=len(rows)>limit,
                    page=page, tab="theory", outcome=outcome)

    def personal_results(self, uid, tab, page, limit=20, outcome=""):
        if tab == "theory":
            return self.theory_history(uid, page, limit, outcome)
        with self.tx() as t:
            if tab == "courses":
                rows = t.all("""SELECT c.id,c.title FROM courses c JOIN enrollments e ON c.id=e.cid
                    WHERE e.uid=? AND c.state='published'
                    ORDER BY e.started DESC,c.id LIMIT ? OFFSET ?""", (uid, limit+1, page*limit))
            elif tab in ("code", "study"):
                outcome = result_filter(tab, outcome)
                sql, args = practice_query(t, uid, tab, outcome)
                rows = t.all(sql + " LIMIT ? OFFSET ?", (*args, limit+1, page*limit))
            else:
                raise Missing()
        problems = self.problems() if tab == "code" else {}
        for row in rows[:limit]:
            if tab == "courses":
                continue
            row["date"] = datetime.fromtimestamp(row["created"], timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            if tab == "code":
                problem = problems.get(row["problem"])
                row["title"] = problem["title"] if problem else row["problem"]
                row["available"] = bool(problem)
                row["passed"] = row["score"] == row["total"]
            else:
                data = json.loads(row.pop("result"))
                if "wpm" in data:
                    row.update(label="Typing speed", wpm=data["wpm"], accuracy=data["accuracy"])
                else:
                    label = {"course": "Course quiz", "topic": "Topic", "deck": "Flashcards"}.get(
                        row["mode"].split(":")[0], "Trivia")
                    row.update(label=label, score=data["score"], total=len(data["correct"]),
                               expired=data.get("expired", False),
                               passed=all(data["correct"]) and not data.get("expired"),
                               missed=", ".join(str(i) for i, ok in enumerate(data["correct"], 1) if not ok))
                    if row["mode"].startswith("topic:"):
                        row["topic"] = row["mode"][6:]
        return dict(tab=tab, rows=rows[:limit], more=len(rows)>limit, page=page,
                    outcome=outcome if tab != "courses" else "")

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
                SELECT r.*,u.name,lesson.lab FROM results r JOIN users u ON u.id=r.uid
                JOIN lessons lesson ON lesson.id=r.lid
                ORDER BY r.created DESC,r.id DESC,r.lid LIMIT 21 OFFSET ?
            """, (cid, int(owner), uid, lid, lid, learner,
                  "%" + learner.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%",
                  receipt, receipt, receipt, receipt, page * 20))
            results = list(filter(None, map(unpack, rows[:20])))
            if receipt and not owner and results:
                result = results[0]
                if result["missed"] or not result["written"]:
                    result["review"] = review_prompts(t, self.quiz_key, uid, cid, result)
            return dict(c=course, selected=selected, learner=learner, lessons=lessons, lid=lid, page=page, more=len(rows)>20,
                        results=results, owner=owner)
