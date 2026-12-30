"""Private assessment material. Only prompts and sorted options go to learners."""
import hmac
import json
from db import Invalid


def revision(secret, uid, lesson, items, final):
    # Include the grading key without exposing a guessable digest in the form.
    values = [uid, lesson["id"], lesson["lab"], lesson["question"], lesson["answer"], items, final]
    return hmac.digest(secret, json.dumps(values).encode(), "sha256").hex()


def parse(text):
    if not text:
        return False, []
    if len(text) > 16000 or "\x00" in text:
        raise Invalid()
    lines = text.strip().splitlines()
    final = lines[:1] == ["!final"]
    if final:
        lines.pop(0)
    if not 1 <= len(lines) <= 30:
        raise Invalid()
    items = []
    for line in lines:
        fields = [s.strip() for s in line.split("|")]
        if len(fields) != 4 or any(not s or len(s) > 250 for s in fields):
            raise Invalid()
        if len(set(fields[1:])) != 3:
            raise Invalid()
        items.append(fields)
    return final, items


def save(t, lid, question, form):
    if "choices" not in form and question:
        return
    text = form.get("choices", "").strip()
    if text:
        if not question:
            raise Invalid()
        parse(text)
        t.run("""INSERT INTO files VALUES(?,'assessment','text/plain',?)
                 ON CONFLICT(lid,kind) DO UPDATE SET content=excluded.content""", (lid, text))
    else:
        t.run("DELETE FROM files WHERE lid=? AND kind='assessment'", (lid,))


def read(t, lesson, uid):
    row = t.one("SELECT content FROM files WHERE lid=? AND kind='assessment'", (lesson["id"],))
    final, items = parse(row["content"] if row else "")
    locked = final and bool(t.one(
        """SELECT 1 FROM lessons l JOIN modules m ON m.id=l.mid
        WHERE m.cid=? AND l.id<>?
        AND NOT EXISTS (SELECT 1 FROM files f WHERE f.lid=l.id AND f.kind='assessment'
                        AND f.content LIKE ?)
        AND NOT EXISTS (SELECT 1 FROM completions d WHERE d.lid=l.id AND d.uid=?)""",
        (lesson["cid"], lesson["id"], "!final%", uid)))
    return items, dict(final=final, locked=locked,
                       options=[(q, sorted(answers)) for q, *answers in items])


def edition(secret, lesson, items, final):
    # Unlike a form revision this is shared across learners and stays on the server.
    return revision(secret, "", lesson, items, final)


def prompts(lesson, items):
    return [lesson["question"]] + [item[0] for item in items]


def review_prompts(t, secret, uid, cid, result):
    saved = t.one("SELECT edition,mistakes FROM quiz_editions WHERE receipt=? AND lid=?",
                  (result["id"], result["lid"]))
    if not saved:
        return None
    lesson = t.one("""SELECT l.id,l.question,l.answer,l.lab,m.cid FROM lessons l
                      JOIN modules m ON m.id=l.mid WHERE l.id=? AND m.cid=?""",
                   (result["lid"], cid))
    if not lesson:
        return None
    items, quiz = read(t, lesson, uid)
    if quiz["locked"] or saved["edition"] != edition(secret, lesson, items, quiz["final"]):
        return None
    return [(i, prompt) for i, prompt in enumerate(prompts(lesson, items))
            if saved["mistakes"][i] == "1"]


def grade(t, uid, lid, items, final, form, written, receipt=None, *, edition_id):
    missed = [i for i, (_, correct, *_) in enumerate(items, 1)
              if form.get("choice" + str(i)) != correct]
    score = len(items) - len(missed)
    complete = all(form.get("choice" + str(i)) in row[1:] for i, row in enumerate(items, 1))
    passed = written and complete and (score * 5 >= len(items) * 4 if final else not missed)
    # Record positions only. Preserve the pass suffix for historical analytics.
    positions = " missed=" + ",".join(map(str, missed)) if missed else ""
    event_id = t.log(uid, "final exam" if final else "lesson quiz",
          f"{lid} {score}/{len(items)} written={int(written)}{positions} pass={int(passed)}",
          event_id=receipt.get("key") if receipt else None)
    # Position zero is the written question. No answers or prompt text are saved.
    mistakes = ("0" if written else "1") + "".join(
        "1" if i in missed else "0" for i in range(1, len(items)+1))
    t.run("INSERT INTO quiz_editions(receipt,lid,edition,mistakes) VALUES(?,?,?,?)",
          (event_id, lid, edition_id, mistakes))
    if receipt is not None:
        receipt["id"] = event_id
    if not passed:
        return dict(missed=missed, written=written, score=score)
