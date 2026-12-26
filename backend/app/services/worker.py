"""Background worker. `python -m app.services.worker` in Docker, or a thread in lite mode."""
import logging
import signal
import threading
import time

from app.core.config import configure_logging
from app.core.db import session_factory
from app.services import documents

log = logging.getLogger("recallx.worker")


def loop(stop: threading.Event) -> None:
    next_purge = 0.0
    try:
        with session_factory()() as db:
            if count := documents.requeue_outdated(db):
                log.info("%d documents will be read again by the improved pipeline", count)
    except Exception:
        log.exception("Could not look for outdated documents")
    while not stop.is_set():
        try:
            if time.monotonic() >= next_purge:
                with session_factory()() as db:
                    documents.purge_expired(db)
                next_purge = time.monotonic() + 3600
            if not documents.run_one():
                stop.wait(1.0)
        except Exception:  # a database restart must not kill the worker
            log.exception("Worker iteration failed")
            stop.wait(5)


def main() -> None:
    configure_logging()
    stop = threading.Event()
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: stop.set())
    log.info("Worker started")
    loop(stop)


if __name__ == "__main__":
    main()
