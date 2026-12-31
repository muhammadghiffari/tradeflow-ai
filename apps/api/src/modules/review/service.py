"""A person corrects, confirms and approves. Rule 1: what is submitted is exactly the version that a person approved.

Every function here is one transaction that first locks the batch at the version the person saw.
"""

import hashlib
import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import DateTime, FetchedValue, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from ...db import Base, session_scope
from .. import jobs
from ..audit import service as audit
from ..auth.service import CurrentUser
from ..extraction import service as extraction
from ..intake import service as intake
from ..validation import service as validation

# Statuses in which nothing may change, with what the person is told
_CLOSED = {
    "extracting": "The documents are still being read. Wait until that is done.",
    "submitting": "The declaration is being submitted. Wait for the result.",
    "uncertain": "Customs may have this declaration already. Try the submission again first.",
    "accepted": "The declaration was accepted and cannot be changed any more.",
}


class NotFound(Exception):  # noqa: N818
    pass


class Conflict(Exception):  # noqa: N818
    """The batch is not in the state that the person saw."""


class Refused(Exception):  # noqa: N818
    """The person has to do something else first."""


class Review(Base):
    __tablename__ = "reviews"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=FetchedValue())
    batch_id: Mapped[uuid.UUID]
    version: Mapped[int]
    approved_by: Mapped[uuid.UUID]
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=FetchedValue())
    data: Mapped[dict[str, dict[str, Any]]] = mapped_column(JSONB)  # {doc_type: {key: value}}, for to_declaration()
    data_sha256: Mapped[str]
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


@contextmanager
def http_errors() -> Iterator[None]:
    """Around a call from a route: what the browser is answered."""
    try:
        yield
    except NotFound as error:
        raise HTTPException(404, str(error)) from error
    except Conflict as error:
        raise HTTPException(409, str(error)) from error
    except Refused as error:
        raise HTTPException(422, str(error)) from error


def data_sha256(data: dict) -> str:
    text = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()


def edit(batch_id: uuid.UUID, field_id: uuid.UUID, version: int, value: Any, user: CurrentUser) -> intake.Batch:
    """Save a typed value in the fixed form of the extraction checks. None or an empty text clears the field."""
    with _change("field.edited", batch_id, field_id, version, user) as (session, batch, document, field):
        if field.key == "line_items":
            try:
                if not isinstance(value, str) or len(value) > 200_000:
                    raise ValueError
                field.value = extraction.clean_items(document.doc_type, json.loads(value))
            except (json.JSONDecodeError, RecursionError, ValueError) as error:
                raise Refused("Check the item columns, numeric formats and tariff codes.") from error
        elif not (value.strip() if isinstance(value, str) else value):
            _check_may_be_empty(document, field)
            field.value = field.note = None
        else:
            try:
                currency = None
                if field.key.endswith("_value"):
                    currency = next((f.value for _, f in extraction.fields_of(session, batch) if f.key == "currency"), None)
                    if not currency:
                        raise Refused("Check the invoice currency first.")
                    if (field.note and field.note != currency or field.reason == "other_currency") and not (
                            isinstance(value, str) and value.strip().upper().startswith(currency + " ")):
                        raise Refused(f"Verify the amount and include its currency, for example {currency} 123.45.")
                field.value, note = extraction.edited_value(field.key, value, currency)
                field.note = currency or note
            except extraction.EditRefused as error:
                raise Refused(str(error)) from error
        field.status = "edited" if field.value is not None else "needs_check"
        field.reason = None if field.value is not None else "missing"
        field.source, field.page = "person", None
    return batch


def confirm(batch_id: uuid.UUID, field_id: uuid.UUID, version: int, user: CurrentUser,
            decision: str | None = None) -> intake.Batch:
    """The person says that a flagged value is right, or that the document really has none."""
    with _change("field.confirmed", batch_id, field_id, version, user) as (session, batch, document, field):
        if field.review_status != "needs_check":
            raise Refused("This field does not wait for a check.")
        if field.value is None:
            _check_may_be_empty(document, field)
            if decision not in extraction.EMPTY_DECISIONS:
                raise Refused("Choose not applicable or record an operator exception.")
        elif field.reason == "other_currency":
            raise Refused("Verify and enter the amount with the invoice currency.")
        elif decision is not None:
            raise Refused("An empty-field decision requires an empty value.")
        field.reason = decision
        field.status = "confirmed"
    return batch


def approve(batch_id: uuid.UUID, version: int, user: CurrentUser, view: str = "full") -> Review:
    """Store what is in the database now as the approved data, and queue its submission."""
    with session_scope() as session:
        batch = locked(session, batch_id, version, user)
        if batch.status != "needs_review":
            raise Conflict(_CLOSED.get(batch.status) or (
                "This version is already approved." if batch.status == "approved"
                else "This version was already submitted. Correct it first, then approve the new version."))
        readiness = validation.readiness_of(session, batch)
        _check_ready(readiness)
        if view == "compact" and not readiness.compact_review:
            raise Refused("This version needs full review. Reload the page.")

        data: dict[str, dict[str, Any]] = {}
        for document, field in extraction.fields_of(session, batch):
            data.setdefault(document.doc_type, {})[field.key] = field.value
        review = Review(batch_id=batch.id, version=batch.version, approved_by=user.id, data=data, data_sha256=data_sha256(data))
        session.add(review)
        before = {"status": batch.status, "version": batch.version}
        intake.set_status(batch, "approved")
        session.flush()
        session.refresh(review)
        jobs.enqueue(session, "submit", {"review_id": str(review.id)}, f"submit:{review.id}")
        audit.record(
            session, action="review.approved", actor=user.email, company_id=batch.company_id, batch_id=batch.id,
            user_id=user.id, before=before,
            after={"status": "approved", "version": batch.version, "review_id": str(review.id),
                   "data_sha256": review.data_sha256, "view": view})
        return review


def get(session: Session, review_id: uuid.UUID) -> Review:
    return session.get_one(Review, review_id)


def approved_in_history(session: Session, review: Review) -> bool:
    """Does the history say that this review was approved with this SHA-256, and not cancelled later?"""
    noted = [row.after["data_sha256"] for row in audit.of_action(session, review.batch_id, "review.approved")
             if row.after["review_id"] == str(review.id)]
    cancelled = [row.before["review_id"] for row in audit.of_action(session, review.batch_id, "review.cancelled")]
    return noted == [review.data_sha256] and str(review.id) not in cancelled


def lock(session: Session, review_id: uuid.UUID) -> tuple[intake.Batch, Review]:
    """For the submission: the review as it is once its batch is locked, so that no change can cross it."""
    review = get(session, review_id)
    batch = intake.lock_batch(session, review.batch_id)
    session.refresh(review)
    return batch, review


def latest_review(session: Session, batch: intake.Batch) -> Review | None:
    return session.scalar(
        select(Review).where(Review.batch_id == batch.id).order_by(Review.approved_at.desc()).limit(1))


@contextmanager
def _change(action: str, batch_id: uuid.UUID, field_id: uuid.UUID, version: int,
            user: CurrentUser) -> Iterator[tuple[Session, intake.Batch, intake.Document, extraction.Field]]:
    """Around the change of one field: a new version, no approval any more, and the history."""
    with session_scope() as session:
        batch = locked(session, batch_id, version, user)
        if batch.status in _CLOSED:
            raise Conflict(_CLOSED[batch.status])
        found = [pair for pair in extraction.fields_of(session, batch) if pair[1].id == field_id]
        if not found:
            raise NotFound("Field not found.")
        [(document, field)] = found
        before = _state(batch, document, field)

        yield session, batch, document, field

        field.updated_by, field.updated_at = user.id, func.now()
        who = {"actor": user.email, "company_id": batch.company_id, "batch_id": batch.id, "user_id": user.id}
        review = session.scalar(select(Review).where(Review.batch_id == batch.id, Review.cancelled_at.is_(None)))
        if review:
            review.cancelled_at = func.now()
            audit.record(session, action="review.cancelled", **who, before={
                "status": batch.status, "version": review.version, "review_id": str(review.id)})
        batch.version += 1
        intake.set_status(batch, "needs_review")
        audit.record(session, action=action, **who, before=before, after=_state(batch, document, field))


def locked(session: Session, batch_id: uuid.UUID, version: int, user: CurrentUser) -> intake.Batch:
    """The batch of this person, locked at the version that is on screen."""
    batch = intake.lock_version(session, user.company_id, batch_id, version)
    if batch is None:
        if intake.get_batch(session, user.company_id, batch_id) is None:  # also for another company's batch
            raise NotFound("Batch not found.")
        raise Conflict("This batch was changed after you opened it. Reload the page to see the newest version.")
    return batch


def _state(batch: intake.Batch, document: intake.Document, field: extraction.Field) -> dict[str, Any]:
    return {"doc_type": document.doc_type, "key": field.key, "value": audit.field_value(field.key, field.value),
            "status": field.status,
            "version": batch.version, "reason": field.reason}


def _check_may_be_empty(document: intake.Document, field: extraction.Field) -> None:
    if not extraction.may_be_empty(document.doc_type, field.key):
        raise Refused("The declaration needs this value, so it cannot stay empty. Type it from the document.")


def _check_ready(result: validation.Readiness) -> None:
    if result.status == "ready":
        return
    fields = len(result.open_fields)
    rules = len({finding.rule_id for finding in result.findings if finding.severity == validation.Severity.ERROR})
    parts = [f"{count} {word}{'' if count == 1 else 's'} {end}" for count, word, end in
             ((fields, "field", "to check"), (rules, "rule", "not met")) if count]
    raise Refused(f"This cannot be approved yet: {' and '.join(parts)}.")
