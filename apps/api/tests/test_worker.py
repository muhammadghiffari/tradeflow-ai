import signal
import subprocess
import sys
import threading

import pytest
from sqlalchemy import func, select, text, update

from src import worker
from src.db import session_scope
from src.modules.jobs import MAX_ATTEMPTS, Job, claim, enqueue


@pytest.fixture(autouse=True)
def registry(db, monkeypatch):
    monkeypatch.setattr(worker, "HANDLERS", {})
    monkeypatch.setattr(worker, "ON_DEAD", {})


def add(key: str = "k", kind: str = "test"):
    with session_scope() as session:
        return enqueue(session, kind, {"key": key}, key)


def load(job_id) -> Job:
    with session_scope() as session:
        return session.get_one(Job, job_id)


def make_due() -> None:
    with session_scope() as session:
        session.execute(update(Job).values(run_at=func.now()))


def add_company(session, name: str) -> None:
    session.execute(text("INSERT INTO companies (name) VALUES (:name)"), {"name": name})


def companies() -> list[str]:
    with session_scope() as session:
        return list(session.scalars(text("SELECT name FROM companies")))


def test_drain_runs_every_due_job_and_saves_the_handlers_changes():
    jobs = [add("1"), add("2")]
    worker.HANDLERS["test"] = lambda session, job: add_company(session, job.payload["key"])

    assert worker.drain() == 2

    assert [load(job).status for job in jobs] == ["done", "done"]
    assert companies() == ["1", "2"]


def test_a_failing_handler_loses_its_changes_and_the_job_is_tried_again():
    job_id = add()

    def handler(session, job):
        add_company(session, "half done")
        if job.attempts == 1:
            raise ValueError("cannot read page 2")

    worker.HANDLERS["test"] = handler

    worker.drain()
    job = load(job_id)
    assert (job.status, job.last_error, companies()) == ("queued", "ValueError: cannot read page 2", [])

    make_due()
    worker.drain()
    assert (load(job_id).status, companies()) == ("done", ["half done"])


def test_a_handler_that_lost_its_lease_saves_nothing_and_the_worker_goes_on():
    job_id = add()

    def handler(session, job):
        add_company(session, "too late")
        with session_scope() as other:
            other.execute(update(Job).values(locked_until=func.now()))
            other.commit()
            assert claim(other, "other worker").id == job.id

    worker.HANDLERS["test"] = handler

    worker.drain()

    assert companies() == []
    assert (load(job_id).status, load(job_id).locked_by) == ("running", "other worker")


def test_dead_job_calls_its_hook_once_in_the_same_transaction():
    job_id = add()
    worker.ON_DEAD["test"] = lambda session, job: add_company(session, f"{job.payload['key']}: {job.last_error}")

    for _ in range(MAX_ATTEMPTS):  # no handler for this kind: that is a failure too, never a silent success
        assert companies() == []
        make_due()
        worker.drain()

    assert load(job_id).status == "dead"
    assert companies() == ["k: LookupError: no handler for job kind 'test'"]


def test_job_whose_worker_died_five_times_calls_the_hook():
    job_id = add()
    worker.ON_DEAD["test"] = lambda session, job: add_company(session, "seen")
    for _ in range(MAX_ATTEMPTS):
        with session_scope() as session:
            claim(session, "killed", lease_seconds=0)

    worker.drain()

    assert (load(job_id).status, companies()) == ("dead", ["seen"])


def test_a_broken_hook_does_not_keep_the_job_alive(caplog):
    job_id = add()
    worker.ON_DEAD["test"] = lambda session, job: session.execute(text("SELECT 1 / 0"))

    for _ in range(MAX_ATTEMPTS):
        make_due()
        worker.drain()

    assert load(job_id).status == "dead"
    assert "division by zero" in caplog.text


def test_loop_picks_up_new_jobs_until_it_is_told_to_stop():
    done, stop = threading.Event(), threading.Event()
    worker.HANDLERS["test"] = lambda session, job: done.set()
    loop = threading.Thread(target=worker.run, args=(stop,))
    loop.start()
    try:
        add()
        assert done.wait(timeout=10)
    finally:
        stop.set()
        loop.join(timeout=10)
    assert not loop.is_alive()


def test_ctrl_c_finishes_the_running_job_and_then_stops():
    first, second = add("1"), add("2")
    before = signal.getsignal(signal.SIGINT)
    worker.HANDLERS["test"] = lambda session, job: signal.raise_signal(signal.SIGINT)
    try:
        worker.main([])
    finally:
        signal.signal(signal.SIGINT, before)
        signal.signal(signal.SIGTERM, signal.SIG_DFL)

    assert (load(first).status, load(second).status) == ("done", "queued")


def test_two_worker_processes_share_the_queue_from_the_command_line():
    for n in range(6):
        add(str(n), kind="nobody handles this")

    processes = [
        subprocess.Popen([sys.executable, "-m", "src.worker", "--once"], stderr=subprocess.PIPE, text=True)
        for _ in range(2)
    ]
    for process in processes:
        _, errors = process.communicate(timeout=60)
        assert process.returncode == 0, errors

    with session_scope() as session:
        assert set(session.execute(select(Job.status, Job.attempts))) == {("queued", 1)}


def test_the_worker_survives_a_database_that_is_away_for_a_moment(monkeypatch, caplog):
    """A restarted PostgreSQL must not end the worker: without Docker nothing would start it again."""
    job_id, stop = add(), threading.Event()
    real, calls = worker.claim, []

    def claim_with_a_broken_connection(session, worker_id):
        calls.append(1)
        if len(calls) == 1:
            session.execute(text("SELECT pg_terminate_backend(pg_backend_pid())"))
        return real(session, worker_id)

    monkeypatch.setattr(worker, "claim", claim_with_a_broken_connection)
    monkeypatch.setattr(worker, "POLL_SECONDS", 0.01)
    worker.HANDLERS["test"] = lambda session, job: stop.set()

    worker.run(stop)

    assert load(job_id).status == "done"
    assert "the database is not available" in caplog.text
