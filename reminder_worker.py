"""Run independently of Gunicorn. No scheduling happens in HTTP request handlers."""

import logging
import sys
import time
from app import create_app
from db import key, now


def cycle(app):
    run_id = key()
    with app.store.tx(True) as t:
        # Expiry is checked on every read, independently of this cleanup.
        t.run("DELETE FROM login_help WHERE requested<=?", (now()-7*86400,))
        t.run("DELETE FROM login_proofs WHERE expires<=?", (now(),))
        t.run("DELETE FROM push_checks WHERE confirmed=0 AND expires<=?", (now(),))
        t.run("DELETE FROM portfolio_links WHERE expires<=?", (now(),))
        t.run("""INSERT INTO reminder_status(id,run_id,started) VALUES(1,?,?)
            ON CONFLICT(id) DO UPDATE SET run_id=excluded.run_id,started=excluded.started""",
            (run_id, now()))
    app.store.schedule()
    processed = 0
    while processed < 250 and app.store.deliver_one(app.config["ORIGIN"]):
        processed += 1
    with app.store.tx(True) as t:
        t.run("""UPDATE reminder_status SET completed=?,processed=?
                 WHERE id=1 AND run_id=?""", (now(), processed, run_id))


if __name__ == "__main__":
    app = create_app()
    if "--once" in sys.argv:
        cycle(app)
    else:
        while True:
            try:
                cycle(app)
            except Exception as exc:
                logging.error("Reminder cycle interrupted (%s)", type(exc).__name__)
            time.sleep(60)
