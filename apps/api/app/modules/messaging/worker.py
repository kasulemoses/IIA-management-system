"""Background thread inside the API process: sends queued messages and, once a
day, runs the reminder jobs. No separate worker service or cron is needed.

Several API instances can run it at once: messages are claimed with SKIP LOCKED
and each daily job is claimed with a unique (job, date) row.
"""

import logging
import threading
import time

from app.core.config import Settings
from app.core.db import get_sessionmaker
from app.core.email import get_email_transport
from app.core.sms import get_sms_transport
from app.modules.messaging.delivery import deliver_due
from app.modules.messaging.jobs import jobs_due, run_daily_jobs
from app.modules.messaging.outbox import wake_worker

logger = logging.getLogger(__name__)

# How often to look at the clock for the daily jobs.
_JOBS_CHECK_SECONDS = 300.0
# After an unexpected error, wait this long before trying again.
_ERROR_PAUSE_SECONDS = 30.0

_running = threading.Event()


def is_running() -> bool:
    """Whether this API process is sending messages and running the daily jobs."""
    return _running.is_set()


class BackgroundWorker:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._next_jobs_check = 0.0

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="message-worker", daemon=True)
        self._thread.start()
        _running.set()
        logger.info("Message worker started")

    def stop(self, timeout: float = 10) -> None:
        self._stop.set()
        _running.clear()
        wake_worker.set()
        if self._thread is not None:
            self._thread.join(timeout)
            self._thread = None

    def _run(self) -> None:
        sessions = get_sessionmaker()
        while not self._stop.is_set():
            try:
                deliver_due(
                    sessions,
                    email=get_email_transport(),
                    sms=get_sms_transport(),
                    settings=self._settings,
                )
                if time.monotonic() >= self._next_jobs_check:
                    self._next_jobs_check = time.monotonic() + _JOBS_CHECK_SECONDS
                    with sessions() as db:
                        due = jobs_due(db, self._settings)
                    if due:
                        results = run_daily_jobs(sessions, self._settings)
                        if results:
                            logger.info("Daily jobs: %s", results)
            except Exception:
                logger.exception("Message worker error")
                self._stop.wait(_ERROR_PAUSE_SECONDS)
                continue
            # Sleep until the poll interval passes or a commit queues something new.
            wake_worker.wait(self._settings.outbox_poll_seconds)
            wake_worker.clear()
