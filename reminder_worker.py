"""Run independently of Gunicorn. No scheduling happens in HTTP request handlers."""

import logging
import sys
import time
from app import create_app


def cycle(app):
    app.store.schedule()
    for _ in range(250):
        if not app.store.deliver_one(app.config["ORIGIN"]):
            break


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
