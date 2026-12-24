"""Server evidence for courses with optional browser-reported labs."""

from db import key, now


class V151Mixin:
    @staticmethod
    def record_check(t, uid, lid, method):
        t.run(
            """INSERT INTO lesson_checks(uid,lid,method,checked_at)
                 VALUES(?,?,?,?) ON CONFLICT(uid,lid,method) DO NOTHING""",
            (uid, lid, method, now()),
        )

    @staticmethod
    def issue_course(t, uid, cid):
        # Practice alone can finish a lesson. A coding course additionally
        # needs an actual server check, even when the last step was a reading.
        record = key()
        if t.run(
            """INSERT INTO certificates(id,uid,cid,learner,title,issued)
           SELECT ?,u.id,c.id,u.name,c.title,? FROM enrollments e
           JOIN users u ON e.uid=u.id JOIN courses c ON c.id=e.cid
           WHERE u.id=? AND c.id=? AND u.active=1 AND u.role='student'
             AND c.state='published'
             AND EXISTS (SELECT 1 FROM modules m JOIN lessons l ON l.mid=m.id WHERE m.cid=c.id)
             AND NOT EXISTS (SELECT 1 FROM modules m JOIN lessons l ON l.mid=m.id
               WHERE m.cid=c.id AND NOT EXISTS (SELECT 1 FROM completions d
                 WHERE d.uid=u.id AND d.lid=l.id))
             AND (NOT EXISTS (SELECT 1 FROM modules m JOIN lessons l ON l.mid=m.id
                    WHERE m.cid=c.id AND l.lab LIKE 'code:%')
               OR EXISTS (SELECT 1 FROM lesson_checks a JOIN lessons l ON l.id=a.lid
                 JOIN modules m ON m.id=l.mid WHERE a.uid=u.id AND m.cid=c.id
                 AND ((a.method='question' AND l.question<>'') OR
                      (a.method='deck' AND l.lab LIKE 'deck:%'))))
           ON CONFLICT DO NOTHING""",
            (record, now(), uid, cid),
        ).rowcount:
            t.log(uid, "certificate", cid)
