import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from sqlalchemy import func, select, text, update

from src.db import session_scope
from src.modules.jobs import MAX_ATTEMPTS, Job, LeaseLost, bury_abandoned, claim, enqueue, fail, finish

pytestmark = pytest.mark.usefixtures("db")


def add(key: str = "k", kind: str = "test", payload: dict | None = None):
    with session_scope() as session:
        return enqueue(session, kind, payload or {}, key)


def load(job_id) -> Job:
    with session_scope() as session:
        return session.get_one(Job, job_id)


def change(job_id, **values) -> None:
    with session_scope() as session:
        session.execute(update(Job).where(Job.id == job_id).values(**values))


def die_holding_a_job(worker: str = "dead worker") -> Job | None:
    """What a killed worker leaves behind: a committed claim that nobody finishes, with its lease over."""
    with session_scope() as session:
        job = claim(session, worker)
    if job:
        change(job.id, locked_until=func.now() - timedelta(seconds=1))
    return job


def test_claim_returns_the_job_and_holds_it():
    job_id = add(payload={"batch_id": "b1"})

    with session_scope() as session:
        job = claim(session, "w1", lease_seconds=60)

    assert (job.id, job.kind, job.payload, job.attempts) == (job_id, "test", {"batch_id": "b1"}, 1)
    saved = load(job_id)
    assert (saved.status, saved.locked_by) == ("running", "w1")
    assert timedelta(seconds=59) < saved.locked_until - saved.updated_at <= timedelta(seconds=61)
    with session_scope() as session:
        assert claim(session, "w2") is None


def test_enqueue_is_part_of_the_callers_transaction():
    with pytest.raises(RuntimeError), session_scope() as session:
        enqueue(session, "test", {}, "k")
        raise RuntimeError

    with session_scope() as session:
        assert claim(session, "w1") is None


def test_same_unique_key_gives_one_job():
    assert add("same", payload={"n": 1}) == add("same", payload={"n": 2})

    with session_scope() as session:
        assert [job.payload for job in session.scalars(select(Job))] == [{"n": 1}]


def test_same_unique_key_from_parallel_connections_gives_one_job():
    barrier = threading.Barrier(8)

    def one(_):
        with session_scope() as session:
            session.execute(text("SELECT 1"))  # connected before the race starts
            barrier.wait(timeout=20)
            return enqueue(session, "test", {}, "same")

    with ThreadPoolExecutor(8) as pool:
        ids = set(pool.map(one, range(8)))

    assert len(ids) == 1


def test_two_open_transactions_never_hold_the_same_job():
    first, second = add("1"), add("2")

    with session_scope() as a, session_scope() as b, session_scope() as c:
        assert [claim(a, "a").id, claim(b, "b").id] == [first, second]
        assert claim(c, "c") is None  # returns at once instead of waiting for a or b


def test_parallel_workers_never_claim_the_same_job():
    ids = {add(str(n)) for n in range(40)}
    barrier = threading.Barrier(8)
    claimed = []

    def worker(name: int):
        barrier.wait(timeout=20)
        misses = 0
        while misses < 5:  # under contention a claim may come back empty while jobs are left
            with session_scope() as session:
                job = claim(session, f"w{name}")
                if job:
                    finish(session, job.id)
                    claimed.append(job.id)
                else:
                    misses += 1

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(worker, range(8)))

    assert len(claimed) == 40
    assert set(claimed) == ids


def test_expired_lease_is_claimed_again_and_the_old_worker_cannot_finish_or_fail_it():
    job_id = add()
    with session_scope() as old:
        claim(old, "old")
        old.commit()
        change(job_id, locked_until=func.now() - timedelta(seconds=1))
        with session_scope() as new:
            assert claim(new, "new").attempts == 2
            new.commit()

            for late in (lambda: finish(old, job_id), lambda: fail(old, job_id, "late")):
                with pytest.raises(LeaseLost):
                    late()
                old.rollback()
            assert (load(job_id).status, load(job_id).locked_by) == ("running", "new")

            finish(new, job_id)
    assert load(job_id).status == "done"


def test_a_slow_worker_may_still_finish_when_nobody_took_the_job():
    job_id = add()
    with session_scope() as session:
        claim(session, "slow")
        session.commit()
        change(job_id, locked_until=func.now() - timedelta(seconds=1))
        finish(session, job_id)

    assert load(job_id).status == "done"


def test_a_session_that_did_not_claim_the_job_cannot_finish_it():
    job_id = add()
    with session_scope() as session:
        claim(session, "w1")

    with pytest.raises(LeaseLost), session_scope() as other:
        finish(other, job_id)
    with pytest.raises(LeaseLost), session_scope() as other:
        fail(other, job_id, "not mine")


def test_fail_waits_longer_each_time_and_five_failures_mean_dead():
    job_id = add()
    waits = []

    for attempt in range(1, MAX_ATTEMPTS + 1):
        with session_scope() as session:
            assert claim(session, "w1").attempts == attempt
            fail(session, job_id, f"error {attempt}")
        job = load(job_id)
        assert (job.last_error, job.locked_by, job.locked_until) == (f"error {attempt}", None, None)
        if attempt < MAX_ATTEMPTS:
            assert job.status == "queued"
            waits.append(job.run_at - job.updated_at)
            with session_scope() as session:
                assert claim(session, "w1") is None  # not before run_at
            change(job_id, run_at=func.now())

    assert MAX_ATTEMPTS == 5
    assert load(job_id).status == "dead"
    assert timedelta(0) < waits[0] < waits[1] < waits[2] < waits[3]
    with session_scope() as session:
        assert claim(session, "w1") is None


def test_a_job_that_kills_its_worker_five_times_ends_dead():
    job_id = add()
    for _ in range(MAX_ATTEMPTS):
        with session_scope() as session:
            assert bury_abandoned(session) == []
        assert die_holding_a_job().id == job_id

    assert die_holding_a_job() is None  # no sixth attempt
    with session_scope() as session:
        assert [job.id for job in bury_abandoned(session)] == [job_id]
    assert load(job_id).status == "dead"
    assert "lease" in load(job_id).last_error


def test_error_text_that_postgres_cannot_store_does_not_block_fail():
    job_id = add()
    with session_scope() as session:
        claim(session, "w1")
        fail(session, job_id, "bad\x00bytes")

    assert load(job_id).last_error == "badbytes"
