"""Read the documents of a batch, check the answers, and hand the batch to a person."""

import asyncio
import json
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, FetchedValue, func, select, update
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from ...config import settings
from ...db import Base, session_scope
from ..audit import service as audit
from ..intake import service as intake
from ..jobs import Job
from .checks import EditRefused as EditRefused  # for the review
from .checks import check_extraction
from .checks import edited_value as edited_value
from .items import clean_items as clean_items
from .items import keys
from .pages import read_pages
from .providers import provider_for
from .schema import KEYS, FieldValue
from .schema import may_be_empty as may_be_empty
from .schema import to_declaration as to_declaration

_JSON = JSONB(none_as_null=True)
MAX_RAW = 2000  # characters of a strange answer that are kept


EMPTY_DECISIONS = {"not_applicable", "operator_exception"}


class Field(Base):
    __tablename__ = "fields"

    @property
    def review_status(self) -> str:
        if self.value is None and (self.status != "confirmed" or self.reason not in EMPTY_DECISIONS):
            return "needs_check"
        return self.status

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=FetchedValue())
    document_id: Mapped[uuid.UUID]
    batch_id: Mapped[uuid.UUID]
    key: Mapped[str]
    value: Mapped[Any | None] = mapped_column(_JSON)  # in the fixed form of checks.py, or null
    page: Mapped[int | None]
    status: Mapped[str]
    reason: Mapped[str | None]
    note: Mapped[str | None]
    source: Mapped[str]
    origins: Mapped[list[int] | None] = mapped_column(_JSON)
    raw: Mapped[Any | None] = mapped_column(_JSON)  # what the model answered
    updated_by: Mapped[uuid.UUID | None]
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=FetchedValue())


def fields_of(session: Session, batch: intake.Batch) -> list[tuple[intake.Document, Field]]:
    """Every field with its document, in the order of the batch and then of KEYS."""
    documents = {document.id: (place, document) for place, document in enumerate(batch.documents)}
    rows = session.scalars(select(Field).where(Field.batch_id == batch.id)).all()
    pairs = [(documents[row.document_id][1], row) for row in rows]
    return sorted(pairs, key=lambda pair: (documents[pair[0].id][0], (*KEYS[pair[0].doc_type], "line_items").index(pair[1].key)))


# The two steps of the graph. Each commits its own short transactions, so none is open while a model answers, and what
# is saved is saved before the graph notes the step as done. Both may run again after a crash: nothing is written twice,
# and nothing at all once the batch has left `extracting`, because a person may already be editing.

def read_batch(batch_id: uuid.UUID) -> None:
    """Ask the provider and keep its raw answers, one commit per document."""
    with session_scope() as session:
        if intake.lock_while_extracting(session, batch_id) is None:
            return
        documents = intake.documents_of(session, batch_id)
        done = set(session.scalars(select(Field.document_id).where(Field.batch_id == batch_id)))
    for document in documents:
        if document.id in done:
            continue
        pages = read_pages(intake.file_of(document))
        extraction = asyncio.run(provider_for(document.doc_type, document.sha256).extract(pages))
        for name in keys(document.doc_type):
            extraction.fields.setdefault(name, FieldValue(None, reason="missing"))
        with session_scope() as session:
            if intake.lock_while_extracting(session, batch_id) is None:
                return
            session.execute(insert(Field).on_conflict_do_nothing(), [
                {"document_id": document.id, "batch_id": batch_id, "key": key, "raw": storable(field.value),
                 "origins": field.origins or ([field.page] if field.page else None),
                 "page": field.page, "reason": field.reason, "status": "needs_check", "source": "image"}
                for key, field in extraction.fields.items()
            ])
            intake.set_page_kinds(session, document.id, [page.kind for page in pages])


def check_batch(batch_id: uuid.UUID) -> None:
    """Replace the raw answers by checked values and pass the batch to a person."""
    with session_scope() as session:
        if intake.lock_while_extracting(session, batch_id) is None:
            return
        documents = intake.documents_of(session, batch_id)
        rows = {(row.document_id, row.key): row
                for row in session.scalars(select(Field).where(Field.batch_id == batch_id))}
    checked = {}
    for document in documents:
        answers = {}
        for key in (*KEYS[document.doc_type], "line_items"):
            if key == "line_items" and (document.id, key) not in rows:
                continue
            row = rows[document.id, key]
            answers[key] = FieldValue(row.raw, page=row.page, reason=row.reason, origins=row.origins)
        for key, field in check_extraction(document.doc_type, answers, read_pages(intake.file_of(document))).items():
            checked[document.id, key] = {
                "value": field.value, "page": field.page, "note": field.note, "source": field.source, "reason": field.reason}
    with session_scope() as session:
        batch = intake.lock_while_extracting(session, batch_id)
        if batch is not None:
            _finish(session, batch, checked, "extraction.finished")


def give_up(session: Session, job: Job) -> None:
    """The job is dead. The batch still goes to a person: every field empty, with a reason."""
    batch = intake.lock_while_extracting(session, uuid.UUID(job.payload["batch_id"]))
    if batch is None:
        return
    empty = {"value": None, "page": None, "note": None, "source": "image", "reason": "extraction_failed"}
    fields = {(document.id, key): empty for document in batch.documents for key in keys(document.doc_type)}
    session.execute(insert(Field).on_conflict_do_nothing(), [
        {"document_id": document_id, "batch_id": batch.id, "key": key, "status": "needs_check", "source": "image"}
        for document_id, key in fields
    ])
    _finish(session, batch, fields, "extraction.failed")


def _finish(session: Session, batch: intake.Batch, fields: dict[tuple[uuid.UUID, str], dict], action: str) -> None:
    """Fields, status and history in one transaction. Every batch goes to a person, also when all fields are ok."""
    after: dict[str, dict] = {document.doc_type: {} for document in batch.documents}
    types = {document.id: document.doc_type for document in batch.documents}
    for (document_id, key), field in fields.items():
        status = "needs_check" if field["reason"] else "ok"
        session.execute(
            update(Field).where(Field.document_id == document_id, Field.key == key)
            .values(**field, status=status, updated_at=func.now()))
        after[types[document_id]][key] = {
            "value": audit.field_value(key, field["value"]), "status": status, "reason": field["reason"]}
    batch.version += 1
    intake.set_status(batch, "needs_review")
    audit.record(
        session, action=action, actor="worker", company_id=batch.company_id, batch_id=batch.id,
        before={"status": "extracting"},
        after={"status": "needs_review", "provider": settings.EXTRACTION_PROVIDER, "fields": after})


def storable(answer: Any) -> Any:
    """A raw answer that PostgreSQL accepts as JSON: no NUL, no half characters, no odd numbers, not endless."""
    def text(value: Any) -> str:
        value = value if isinstance(value, str) else json.dumps(value, default=str)
        return value.replace("\x00", "").encode("utf-8", "replace").decode()[:MAX_RAW]

    if answer is None or isinstance(answer, bool):
        return answer
    if isinstance(answer, list) and len(answer) <= 200 and all(
            isinstance(item, dict) and len(item) <= 8 and all(v is None or isinstance(v, str) and len(v) <= 300 for v in item.values())
            for item in answer):
        return [{text(k): None if v is None else text(v) for k, v in item.items()} for item in answer]
    if isinstance(answer, list) and len(answer) <= 200 and all(isinstance(item, str) for item in answer):
        return [text(item) for item in answer]
    return text(answer)
