"""Disposable SQLite or CI-only PostgreSQL load and recovery sample."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
import os
import resource
import psycopg
import sys
import secrets
from werkzeug.datastructures import MultiDict

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app
from db import now
from demo_data import seed


def sample(url, readers):
    app = create_app(dict(TESTING=True, DATABASE_URL=url,
                          SECRET_KEY=secrets.token_hex(32)))
    store = app.store
    password = secrets.token_urlsafe(24)
    seed(store, password)
    cid = next(c["id"] for c in store.catalog()[0] if c["tags"] == "Programming")
    first, second = store.detail(cid, None)["lessons"]
    lid = first["id"]
    with store.tx(True) as tx:
        # Keep the graded write on the first lesson independent of revision.
        tx.run("INSERT INTO files VALUES(?,'assessment','text/plain',?)",
               (second["id"], "Warm up|a|b|c"))
    teacher = store.current(store.authenticate("instructor@learnflow.demo", password))["id"]
    room = store.enter(teacher, dict(action="create", title="Load rehearsal"))
    invite = store.room_action(teacher, room, dict(action="issue"))
    stamp = now()
    today = datetime.fromtimestamp(stamp, timezone.utc).date().isoformat()
    with store.tx(True) as tx:
        for n in range(100):
            # Outside the reminder window so the number of sends is deterministic.
            tx.run("INSERT INTO tasks VALUES(?,?,?,?,?)",
                   (str(n), room, f"Task {n}", "Review", stamp + (n-50)*172800 - 900))
    clients = []
    for i in range(readers):
        email = f"reader{i}@example.org"
        uid = store.register(dict(name=f"Reader {i}", email=email, password=password))
        client = app.test_client()
        sid = store.authenticate(email, password)
        with client.session_transaction() as session:
            session["sid"] = sid
        store.join(store.current(sid), cid, {})
        store.enter(uid, dict(action="join", code=invite))
        client.notebook_marker = f"private-notebook-{i:04}"
        nid = store.save_note(uid,dict(title="Draft",body=f"past-version-{i:04}"))
        store.note_history(uid,nid,dict(action="enable",revision="1",history_token=""))
        store.save_note(uid,dict(id=nid,revision="1",title="Study note",body=client.notebook_marker))
        client.history_url = f"/study/notes/{nid}/history"
        client.past = f"past-version-{i:04}"
        store.save_portfolio(uid,dict(action="save",headline=f"Student {i}",
                                      projects=f"Portfolio project {i}",languages=client.notebook_marker))
        store.save_portfolio(uid,MultiDict(dict(action="share",section="projects",days="7",
                                                version=store.portfolio(uid)["version"])))
        client.public_page = "/p/" + store.portfolio(uid)["public_id"]
        clients.append(client)
        store.preferences(uid, MultiDict({"channel":"inapp", "planner":"1"}))
        with store.tx(True) as tx:
            tx.run("INSERT INTO weekly_goals VALUES(?,?)", (uid, 120))
            tx.run("INSERT INTO personal_tasks(id,uid,title,day) VALUES(?,?,?,?)",
                   (f"private{i}", uid, f"Private revision {i}", today))
            tx.run("INSERT INTO study_reviews VALUES(?,?,?,?,?,?)",(uid,"sample",stamp,1,1,250))

    def browse(client):
        times = []
        with client.session_transaction() as session:
            session["csrf"] = csrf = secrets.token_hex(32)
        for url in ("/", "/study/notes/library", client.history_url, "/results/review", client.public_page, "/analytics", "/paths", "/notifications", "/lesson/"+lid,
                    "/planner?page=1", "/planner?view=overdue&page=1", "/planner?day="+today,
                    "/study/practice", "/study/revision/"+cid, "/results", "/course/"+cid+"/results", "/code/howler") * 4:
            start = perf_counter()
            result = client.get(url)
            if url.startswith("/study/revision/") and "Warm up" not in result.text:
                raise RuntimeError("Missing practice questions")
            if url == client.history_url:
                if client.past not in result.text or result.text.count("past-version-") != 1:
                    raise RuntimeError("Incorrect note history")
            elif "past-version-" in result.text:
                raise RuntimeError("Earlier note appeared outside history")
            if url == client.public_page and "private-notebook-" in result.text:
                raise RuntimeError("Unselected section appeared in a public copy")
            if url == "/study/notes/library" and (
                    result.text.count("private-notebook-") != 1 or client.notebook_marker not in result.text):
                raise RuntimeError("Notebook isolation failed")
            if result.status_code != 200:
                raise RuntimeError(url)
            if url.startswith(("/planner?page=", "/planner?view=")) and result.text.count('class="deadline-link"') != 20:
                raise RuntimeError("Missing deadlines")
            times.append(1000 * (perf_counter()-start))
        # Include a graded write and the redirected receipt in the same workload.
        start = perf_counter()
        response = client.post("/lesson/"+lid, data=dict(action="finish",answer="75",csrf=csrf),
                               follow_redirects=True)
        if response.status_code != 200 or 'id="quiz-result"' not in response.text:
            raise RuntimeError("Missing receipt")
        times.append(1000 * (perf_counter()-start))
        return times

    start = perf_counter()
    store.schedule(stamp)
    store.schedule(stamp)
    queued = perf_counter()
    with ThreadPoolExecutor(readers) as pool:
        tasks = [pool.submit(browse, client) for client in clients]
        delays = []
        while store.deliver_one("https://example.org"):
            delays.append(1000*(perf_counter()-queued))
        times = sorted(t for task in tasks for t in task.result())
    with store.tx() as tx:
        if tx.one("SELECT count(*) n FROM completions WHERE lid=?", (lid,))["n"] != readers:
            raise RuntimeError("Missing or repeated completion")
        if tx.one("SELECT count(*) n FROM quiz_editions WHERE lid=?", (lid,))["n"] != readers:
            raise RuntimeError("Missing or repeated quiz receipt")
        if tx.one("""SELECT count(*) n FROM outbox WHERE channel='inapp'
                     AND state='sent' AND event=?""", ("planner:"+today,))["n"] != readers:
            raise RuntimeError("Missing or repeated planner alert")
    if len(delays) != len(clients):
        raise RuntimeError("Unexpected reminder count")
    print(f"{len(clients)} students, {len(times)} timed operations, {perf_counter()-start:.2f} s")
    print(f"Median {median(times):.1f} ms, p95 {times[len(times)*95//100-1]:.1f} ms")
    print(f"Last of {len(delays)} in-app reminders delivered after {max(delays):.1f} ms")
    print(f"Peak process RSS {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024:.1f} MiB on Linux")


def rehearsal(mode):
    if os.getenv("GITHUB_ACTIONS") != "true" or mode not in ("seed", "verify"):
        raise RuntimeError("The PostgreSQL rehearsal requires an isolated CI service")
    base = os.environ["TEST_DATABASE_URL"]
    if not base.endswith("@127.0.0.1/postgres"):
        raise RuntimeError("Expected the local test service")
    url = base.rsplit("/", 1)[0] + "/"
    if mode == "seed":
        sample(url+"lf_sample", 16)
        return
    with psycopg.connect(url+"lf_sample") as before, psycopg.connect(url+"lf_recovered") as after:
        tables = before.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'").fetchall()
        for (table,) in tables:
            query = psycopg.sql.SQL("SELECT * FROM {}").format(psycopg.sql.Identifier(table))
            # This database only contains the small synthetic sample.
            if sorted(before.execute(query).fetchall(), key=repr) != sorted(after.execute(query).fetchall(), key=repr):
                raise RuntimeError("Restore mismatch in " + table)
        if after.execute("SELECT n FROM owner_guard").fetchone() != (1,):
            raise RuntimeError("Owner count mismatch")
        try:
            with after.transaction():
                after.execute("UPDATE users SET active=0 WHERE role='owner'")
        except psycopg.errors.CheckViolation:
            pass
        else:
            raise RuntimeError("Restored Owner guard missing")
        print("Native PostgreSQL restore checked", len(tables), "tables row by row and the last Owner guard")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        rehearsal(sys.argv[1])
    else:
        with TemporaryDirectory() as folder:
            sample(folder+"/test.db", 8)
