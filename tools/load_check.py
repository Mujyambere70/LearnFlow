"""Small reproducible load sample. Uses a disposable local database only."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
import resource
import sys
import secrets
from werkzeug.datastructures import MultiDict

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app
from db import now
from demo_data import seed


def sample(folder):
    app = create_app(dict(TESTING=True, DATABASE_URL=folder+"/test.db",
                          SECRET_KEY=secrets.token_hex(32)))
    store = app.store
    password = secrets.token_urlsafe(24)
    seed(store, password)
    clients = []
    for i in range(8):
        email = f"reader{i}@example.org"
        uid = store.register(dict(name=f"Reader {i}", email=email, password=password))
        client = app.test_client()
        sid = store.authenticate(email, password)
        with client.session_transaction() as session:
            session["sid"] = sid
        clients.append(client)
        store.preferences(uid, MultiDict({"channel":"inapp"}))
        with store.tx(True) as tx:
            tx.run("INSERT INTO study_reviews VALUES(?,?,?,?,?,?)",(uid,"sample",now(),1,1,250))

    def browse(client):
        times = []
        for url in ("/", "/analytics", "/paths", "/notifications") * 5:
            start = perf_counter()
            result = client.get(url)
            if result.status_code != 200:
                raise RuntimeError(url)
            times.append(1000 * (perf_counter()-start))
        return times

    start = perf_counter()
    store.schedule()
    queued = perf_counter()
    with ThreadPoolExecutor(8) as pool:
        tasks = [pool.submit(browse, client) for client in clients]
        delays = []
        while store.deliver_one("https://example.org"):
            delays.append(1000*(perf_counter()-queued))
        times = sorted(t for task in tasks for t in task.result())
    if len(delays) != len(clients):
        raise RuntimeError("Unexpected reminder count")
    print(f"{len(clients)} students, {len(times)} requests, {perf_counter()-start:.2f} s")
    print(f"Median {median(times):.1f} ms, p95 {times[len(times)*95//100-1]:.1f} ms")
    print(f"Last of {len(delays)} in-app reminders delivered after {max(delays):.1f} ms")
    print(f"Peak process RSS {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024:.1f} MiB on Linux")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        sample(folder)
