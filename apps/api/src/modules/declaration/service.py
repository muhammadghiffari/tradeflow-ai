"""Send exactly what was approved to customs, once.

Every step is: a short transaction that notes what is about to happen, one HTTP call without a transaction, and a short
transaction for the result. A crash between any two of them is safe, because the same application number (AJU) is sent
again and customs returns the record it has (D13). `calls` tells whether another worker went on in the meantime.
"""

import secrets
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import DateTime, FetchedValue, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from ...config import settings
from ...db import Base, session_scope
from .. import jobs
from ..audit import service as audit
from ..auth.service import CurrentUser
from ..intake import service as intake
from ..review import service as review
from . import client
from .payload import PayloadRefused, build

SENDS, POLLS = 5, 60  # calls until a person has to decide


class Submission(Base):
    """One for each approved review. Its status says what is known about customs, the batch says who has to act."""

    __tablename__ = "submissions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=FetchedValue())
    review_id: Mapped[uuid.UUID]
    batch_id: Mapped[uuid.UUID]
    aju: Mapped[str]
    status: Mapped[str] = mapped_column(server_default=FetchedValue())
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    reason: Mapped[str | None]
    response: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    calls: Mapped[int] = mapped_column(server_default=FetchedValue())
    calls_left: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=FetchedValue())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=FetchedValue())


def submit(review_id: uuid.UUID) -> None:
    """Send once. Does nothing when the approval was cancelled or customs already has the declaration."""
    with session_scope() as session:
        batch, approved, submission = _open(session, review_id)
        if submission is None or submission.status not in {"queued", "uncertain"}:
            return
        try:
            data_sha256 = review.data_sha256(approved.data)
            # the history can be added to, but not changed, so it also shows data and code that were changed together
            if data_sha256 != approved.data_sha256 or not review.approved_in_history(session, approved):
                raise PayloadRefused("The approved data was changed after the approval, so it is not sent. "
                                     "Check the fields and approve again.")
            submission.payload = payload = build(approved.data, submission.aju)
        except PayloadRefused as error:
            _stop(session, batch, submission, str(error))
            return
        may_have_it = submission.status == "uncertain"
        submission.status = "uncertain"  # from here on, also when this process is killed
        call = _count(submission)
        _record(session, batch, "attempt", {"aju": submission.aju, "attempt": call, "data_sha256": data_sha256})
    answer = client.send(payload)
    if answer.kind == "rejected" and may_have_it:
        answer = _what_customs_has(payload["ajuNumber"], answer)
    _save(review_id, call, answer, may_have_it)


def _what_customs_has(aju: str, rejected: client.Answer) -> client.Answer:
    """Is the declaration of an earlier, unclear call there? Only when customs does not know it, the rejection counts."""
    found = client.ask(aju)
    if found.kind == "forgotten":
        return rejected
    if found.kind in {"accepted", "rejected"}:
        return found
    return client.Answer("received" if found.kind == "waiting" else "unclear", found.reason)


def ask_result(session: Session, job: jobs.Job) -> None:
    """The `ask_result` job: ask once whether customs is done."""
    review_id = uuid.UUID(job.payload["review_id"])
    with session_scope() as own:  # committed before the call
        submission = _open(own, review_id)[2]
        if submission is None or submission.status != "received":
            return
        call = _count(submission)
    _save(review_id, call, client.ask(submission.aju))


def give_up(session: Session, job: jobs.Job) -> None:
    """The job is dead: say so where a person sees it."""
    batch, _, submission = _open(session, uuid.UUID(job.payload["review_id"]))
    if submission is not None:
        _stop(session, batch, submission, "An error in TradeFlow stopped the submission.")


def retry(batch_id: uuid.UUID, version: int, user: CurrentUser) -> Submission:
    """A person tries again: the same approval, the same data, the same number."""
    with session_scope() as session:
        batch = review.locked(session, batch_id, version, user)
        if batch.status not in {"uncertain", "failed"}:
            raise review.Conflict("There is no submission to try again.")
        submission = latest(session, batch)
        before = {"status": batch.status, "aju": submission.aju}
        if submission.status == "failed":
            submission.status = "queued"
        submission.calls_left = POLLS if submission.status == "received" else SENDS
        submission.reason, submission.updated_at = None, func.now()
        intake.set_status(batch, "submitting")
        _enqueue(session, submission, str(uuid.uuid4()))
        audit.record(session, action="submission.retried", actor=user.email, company_id=batch.company_id,
                     batch_id=batch.id, user_id=user.id, before=before, after={"status": batch.status, "aju": submission.aju})
        return submission


def latest(session: Session, batch: intake.Batch) -> Submission | None:
    return session.scalar(
        select(Submission).where(Submission.batch_id == batch.id).order_by(Submission.created_at.desc()).limit(1))


def _open(session: Session, review_id: uuid.UUID) -> tuple[intake.Batch, review.Review, Submission | None]:
    """With the batch locked: the submission that is under way, made now for a fresh approval. None when there is
    nothing to do, whatever the graph or an old job says."""
    batch, approved = review.lock(session, review_id)
    if approved.cancelled_at is not None or batch.status not in {"approved", "submitting"}:
        return batch, approved, None
    if batch.status == "approved":
        intake.set_status(batch, "submitting")
        # the form of the simulator: office, year, month, sequence; the office is the simulator's own example
        aju = f"050100{datetime.now(UTC):%y%m}{secrets.randbelow(10**8):08}"
        session.add(Submission(review_id=review_id, batch_id=batch.id, aju=aju, calls_left=SENDS))
        session.flush()
    return batch, approved, session.scalars(select(Submission).where(Submission.review_id == review_id)).one()


def _count(submission: Submission) -> int:
    submission.calls += 1
    submission.calls_left -= 1
    submission.updated_at = func.now()
    return submission.calls


def _save(review_id: uuid.UUID, call: int, answer: client.Answer, may_have_it: bool = True) -> None:
    """may_have_it: customs may have the declaration from an earlier call, whatever this answer says."""
    with session_scope() as session:
        batch, _, submission = _open(session, review_id)
        if submission is None or submission.calls != call:
            return  # another worker went on
        asking, reason = submission.status == "received", answer.reason
        submission.response = answer.body or submission.response
        submission.reason, submission.updated_at = reason, func.now()

        if answer.kind == "received":
            submission.status, submission.calls_left = "received", POLLS
            _record(session, batch, "received", {"aju": submission.aju})
            _enqueue(session, submission, f"{review_id}:{call}", settings.CEISA_POLL_SECONDS)
            return
        if answer.kind in {"accepted", "rejected"}:
            submission.status = answer.kind
            intake.set_status(batch, answer.kind)
            _record(session, batch, answer.kind, {
                "status": batch.status, "aju": submission.aju, "reason": reason,
                "reference": answer.body.get("ceiSaReference")})
            return
        if answer.kind in {"refused", "unreached"} and not may_have_it:
            submission.status = "queued"
        if answer.kind == "unreached" and not may_have_it:
            reason += " Nothing was sent."
        if answer.kind == "forgotten":
            submission.status = "uncertain"  # so that trying again sends it, with the same number
        if not asking:
            _record(session, batch, "no_answer", {"aju": submission.aju, "attempt": call, "reason": reason})

        if submission.calls_left <= 0 or answer.kind == "forgotten" or (answer.kind == "refused" and not may_have_it):
            _stop(session, batch, submission, reason)
            return
        pause = settings.CEISA_POLL_SECONDS if asking else (
            settings.CEISA_RETRY_SECONDS * 2 ** (SENDS - submission.calls_left - 1))
        _enqueue(session, submission, f"{review_id}:{call}", pause)


def _stop(session: Session, batch: intake.Batch, submission: Submission, reason: str) -> None:
    """No more calls. `failed` only when customs cannot have the declaration, because a person may change it then."""
    if submission.status == "queued":
        submission.status = "failed"
        intake.set_status(batch, "failed")
    else:
        intake.set_status(batch, "uncertain")
        reason += (" Customs has the declaration, but the result is not known yet." if submission.status == "received" else
                   " It is not known whether customs has the declaration. Trying again uses the same number, "
                   "so it cannot count twice.")
    submission.reason, submission.updated_at = reason, func.now()
    _record(session, batch, batch.status, {"status": batch.status, "aju": submission.aju, "reason": reason})


def _enqueue(session: Session, submission: Submission, key: str, delay: float = 0) -> None:
    kind = "ask_result" if submission.status == "received" else "submit"
    jobs.enqueue(session, kind, {"review_id": str(submission.review_id)}, f"{kind}:{key}", delay)


def _record(session: Session, batch: intake.Batch, action: str, after: dict[str, Any]) -> None:
    audit.record(session, action=f"submission.{action}", actor="worker", company_id=batch.company_id,
                 batch_id=batch.id, after=after)
