"""Background worker: uv run python -m src.worker (add --once to stop when no job is due)."""

import logging
import os
import signal
import socket
import sys
import threading
import uuid
from collections.abc import Callable

from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from . import private_mode
from .config import settings
from .db import session_scope
from .modules.declaration.service import ask_result
from .modules.declaration.service import give_up as submission_failed
from .modules.extraction.graph import run_submission, run_to_review
from .modules.extraction.service import give_up as extraction_failed
from .modules.jobs import Job, LeaseLost, bury_abandoned, claim, fail, finish, renew

log = logging.getLogger(__name__)

POLL_SECONDS = 1.0
LEASE_SECONDS = 300
RENEW_SECONDS = 60

# kind -> handler(session, job). The handler's changes and "done" are saved in one transaction; an exception undoes
# them and the job is tried again later. So a handler may run more than once, and what must survive a failed attempt
# goes in its own session_scope().
HANDLERS: dict[str, Callable[[Session, Job], None]] = {
    "extract": run_to_review, "submit": run_submission, "ask_result": ask_result}
# kind -> hook(session, job), called when a job is given up: put the batch in a state that a person can see.
ON_DEAD: dict[str, Callable[[Session, Job], None]] = {
    "extract": extraction_failed, "submit": submission_failed, "ask_result": submission_failed}


def drain() -> int:
    """Run jobs until none is due and return how many were run."""
    worker_id, count = _new_worker_id(), 0
    while _work(worker_id):
        count += 1
    return count


def run(stop: threading.Event) -> None:
    worker_id = _new_worker_id()
    log.info("worker %s started", worker_id)
    while not stop.is_set():
        try:
            busy = _work(worker_id)
        except OperationalError as error:  # a restarted database; an open job is taken again when its lease ends
            log.error("the database is not available: %s", type(error.orig).__name__)
            busy = False
        if not busy:
            stop.wait(POLL_SECONDS)
    log.info("worker %s stopped", worker_id)


def main(args: list[str]) -> None:
    if settings.private:
        private_mode.install(settings.service_hosts)
    if args == ["--once"]:
        drain()
        return
    if args:
        sys.exit(__doc__)
    stop = threading.Event()

    def ask_to_stop(*_: object) -> None:
        stop.set()  # the running job is finished first
        signal.signal(signal.SIGINT, signal.default_int_handler)  # a second Ctrl+C stops at once

    signal.signal(signal.SIGINT, ask_to_stop)
    signal.signal(signal.SIGTERM, ask_to_stop)
    run(stop)


def _new_worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"


def _renew_loop(stop: threading.Event, lost: threading.Event, job_id: uuid.UUID, worker_id: str, attempt: int) -> None:
    while not stop.wait(RENEW_SECONDS):
        try:
            with session_scope() as session:
                renew(session, job_id, worker_id, attempt, LEASE_SECONDS)
        except Exception as error:
            log.error("lease renewal failed for job %s: %s", job_id, type(error).__name__)
            lost.set()
            return


def _work(worker_id: str) -> bool:
    """Run one job; False when none is due."""
    with session_scope() as session:
        for abandoned in bury_abandoned(session):
            _give_up(session, abandoned)
        job = claim(session, worker_id)
        session.commit()
        if job is None:
            return False

        job_id, kind = job.id, job.kind
        stop, lost = threading.Event(), threading.Event()
        heartbeat = threading.Thread(target=_renew_loop, args=(stop, lost, job_id, worker_id, job.attempts), daemon=True)
        heartbeat.start()
        try:
            if kind not in HANDLERS:
                raise LookupError(f"no handler for job kind {kind!r}")
            try:
                HANDLERS[kind](session, job)
            finally:
                stop.set()
                heartbeat.join()
            if lost.is_set():
                raise LeaseLost(f"job {job_id} renewal failed")
            finish(session, job_id)
            session.commit()
        except Exception as error:
            stop.set()
            heartbeat.join()
            session.rollback()
            if lost.is_set():
                log.warning("job %s (%s) lease renewal failed; transaction rolled back", job_id, kind)
                return True
            log.error("job %s (%s) failed: %s", job_id, kind, type(error).__name__)
            try:
                job = fail(session, job_id, type(error).__name__)
            except LeaseLost:
                log.warning("job %s (%s) now belongs to another worker", job_id, kind)
                return True
            if job.status == "dead":
                _give_up(session, job)
        return True


def _give_up(session: Session, job: Job) -> None:
    log.error("job %s (%s) is dead: %s", job.id, job.kind, job.last_error)
    if job.kind in ON_DEAD:
        try:
            with session.begin_nested():
                ON_DEAD[job.kind](session, job)
        except Exception as error:  # the job must still end, or it would come back forever
            log.error("dead job hook %s (%s) failed: %s", job.id, job.kind, type(error).__name__)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    main(sys.argv[1:])
