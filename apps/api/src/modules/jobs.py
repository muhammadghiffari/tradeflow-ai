"""Background work as rows in PostgreSQL. The worker loop is in src/worker.py."""

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import DateTime, FetchedValue, and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from ..db import Base

MAX_ATTEMPTS = 5


class LeaseLost(Exception):  # noqa: N818
    """The job is not, or no longer, held by this session: another worker may be doing it."""


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=FetchedValue())
    kind: Mapped[str]
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    unique_key: Mapped[str]
    status: Mapped[str] = mapped_column(server_default=FetchedValue())
    attempts: Mapped[int] = mapped_column(server_default=FetchedValue())
    run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=FetchedValue())
    locked_by: Mapped[str | None]
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=FetchedValue())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=FetchedValue())


_abandoned = and_(Job.status == "running", Job.locked_until <= func.now())


def enqueue(session: Session, kind: str, payload: dict, unique_key: str, delay: float = 0) -> uuid.UUID:
    """Add a job in the caller's transaction, due after `delay` seconds. A known unique_key returns the job that exists, done or dead too."""
    new_id = session.scalar(
        insert(Job).values(kind=kind, payload=payload, unique_key=unique_key, run_at=func.now() + timedelta(seconds=delay))
        .on_conflict_do_nothing(index_elements=[Job.unique_key]).returning(Job.id)
    )
    return new_id or session.scalars(select(Job.id).where(Job.unique_key == unique_key)).one()


def claim(session: Session, worker_id: str, lease_seconds: int = 300) -> Job | None:
    """Take the next job that is due. Commit at once, then finish() or fail() it with this same session."""
    due = (
        select(Job.id)
        .where(or_(
            and_(Job.status == "queued", Job.run_at <= func.now()),
            and_(_abandoned, Job.attempts < MAX_ATTEMPTS),
        ))
        .order_by(Job.run_at, Job.created_at).limit(1).with_for_update(skip_locked=True)
    )
    job = session.scalars(
        update(Job).where(Job.id == due.scalar_subquery()).values(
            status="running", attempts=Job.attempts + 1, locked_by=worker_id,
            locked_until=func.now() + timedelta(seconds=lease_seconds), updated_at=func.now(),
        ).returning(Job),
        execution_options={"synchronize_session": False, "populate_existing": True},
    ).one_or_none()
    if job:
        session.info[job.id] = (worker_id, job.attempts)  # the proof that _held() asks for
    return job


def renew(session: Session, job_id: uuid.UUID, worker_id: str, attempt: int, lease_seconds: int = 300) -> None:
    """Renew only the still-live claim with this worker and attempt number."""
    result = session.execute(
        update(Job).where(Job.id == job_id, Job.status == "running", Job.locked_by == worker_id,
                          Job.attempts == attempt, Job.locked_until > func.now())
        .values(locked_until=func.now() + timedelta(seconds=lease_seconds), updated_at=func.now())
    )
    if result.rowcount != 1:
        raise LeaseLost(f"job {job_id} lease expired or was taken")


def finish(session: Session, job_id: uuid.UUID) -> None:
    """Mark the job done. In one transaction with the job's own changes, a lost lease undoes those too."""
    _close(_held(session, job_id), "done")


def fail(session: Session, job_id: uuid.UUID, error: str) -> Job:
    """Queue the job again after a pause (10, 20, 40, 80 s), or end it as `dead` after MAX_ATTEMPTS."""
    job = _held(session, job_id)
    job.last_error = error.replace("\x00", "")  # PostgreSQL text cannot hold NUL
    _close(job, "queued" if job.attempts < MAX_ATTEMPTS else "dead")
    job.run_at = func.now() + timedelta(seconds=5 * 2**job.attempts)
    return job


def bury_abandoned(session: Session) -> list[Job]:
    """End jobs whose worker died on the last attempt; claim() does not hand those out again."""
    jobs = session.scalars(
        select(Job).where(_abandoned, Job.attempts >= MAX_ATTEMPTS).with_for_update(skip_locked=True)
    ).all()
    for job in jobs:
        job.last_error = f"the worker stopped before the lease ended, {job.attempts} times"
        _close(job, "dead")
    return list(jobs)


def _held(session: Session, job_id: uuid.UUID) -> Job:
    """The locked row, if the claim made with this session is still the latest one."""
    job = session.get(Job, job_id, with_for_update=True, populate_existing=True)
    if job is None or job.status != "running" or session.info.get(job_id) != (job.locked_by, job.attempts):
        raise LeaseLost(f"job {job_id} is not held by this session")
    return job


def _close(job: Job, status: str) -> None:
    job.status = status
    job.locked_by = job.locked_until = None
    job.updated_at = func.now()
