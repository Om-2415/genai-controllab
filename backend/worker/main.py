"""Background worker: polls the database for queued runs and executes them.

Run with:  python -m worker.main
Several workers can run at once; runs are claimed atomically.
"""
from __future__ import annotations

import logging
import signal
import time

from app.db import SessionLocal
from app.services import run_service

log = logging.getLogger("controllab.worker")
_stop = False


def _handle(sig, _frame):
    global _stop
    log.info("received signal %s, finishing current run then exiting", sig)
    _stop = True


def main(poll_seconds: float = 1.0) -> None:
    signal.signal(signal.SIGTERM, _handle)
    signal.signal(signal.SIGINT, _handle)
    log.info("worker started")
    while not _stop:
        try:
            with SessionLocal() as db:
                run_id = run_service.next_queued(db)
        except Exception as exc:  # database not ready yet (the API creates the tables on start)
            log.warning("waiting for database: %s", str(exc).splitlines()[0])
            time.sleep(3)
            continue
        if run_id is None:
            time.sleep(poll_seconds)
            continue
        log.info("executing run %s", run_id)
        run_service.execute_run(run_id)
        log.info("run %s finished", run_id)


if __name__ == "__main__":
    main()
