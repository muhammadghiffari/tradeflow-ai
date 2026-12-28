"""Batches of three shipping documents: upload, list, open."""

import re
import uuid
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import DateTime, FetchedValue, ForeignKey, func, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship, selectinload

from ...db import Base
from .. import jobs
from ..audit import service as audit
from ..auth.service import CurrentUser
from . import storage
from .storage import PDF_LOCK as PDF_LOCK  # for every other use of PyMuPDF in this process

# From each status, where a batch may go. A correction leads back to needs_review and so to a new approval.
STEPS = {
    "extracting": {"needs_review"},
    "needs_review": {"needs_review", "approved"},
    "approved": {"needs_review", "submitting"},
    "submitting": {"accepted", "rejected", "failed", "uncertain"},
    "uncertain": {"submitting"},  # no correction: customs may have the declaration already
    "accepted": set(),
    "rejected": {"needs_review"},
    "failed": {"needs_review", "submitting"},
}
DOC_TYPES = {"bill_of_lading": "Bill of lading", "packing_list": "Packing list", "invoice": "Invoice"}


class UploadRefused(Exception):  # noqa: N818
    """Nothing was saved; the text is for the user."""


class Batch(Base):
    __tablename__ = "batches"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=FetchedValue())
    company_id: Mapped[uuid.UUID]
    created_by: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(server_default=FetchedValue())
    version: Mapped[int] = mapped_column(server_default=FetchedValue())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=FetchedValue())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=FetchedValue())
    documents: Mapped[list["Document"]] = relationship(order_by="Document.doc_type")


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=FetchedValue())
    batch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("batches.id"))
    doc_type: Mapped[str]
    filename: Mapped[str]
    sha256: Mapped[str]
    mime: Mapped[str]
    size: Mapped[int]
    warning: Mapped[str | None]  # what makes this scan or photo hard to read, and what helps
    page_kinds: Mapped[list[str] | None] = mapped_column(JSONB(none_as_null=True))  # all pages, in order: text or image


def create_batch(session: Session, user: CurrentUser, uploads: Sequence[tuple[str, str, BinaryIO]]) -> Batch:
    """Save (doc_type, filename, content) of the three documents, and queue the extraction."""
    if sorted(doc_type for doc_type, _, _ in uploads) != sorted(DOC_TYPES):
        raise UploadRefused("Upload exactly one bill of lading, one packing list and one invoice.")

    documents: dict[str, Document] = {}  # by SHA-256
    with storage.staging() as folder:
        for doc_type, filename, content in uploads:
            staged = folder / doc_type
            try:
                sha256, mime, warning = storage.stage(content, staged)
            except storage.BadFile as error:
                raise UploadRefused(f"{DOC_TYPES[doc_type]}: {error}") from error
            if same := documents.get(sha256):
                raise UploadRefused(f"{DOC_TYPES[same.doc_type]} and {DOC_TYPES[doc_type].lower()} are the same file. "
                                    "Choose a different file for one.")
            documents[sha256] = Document(
                doc_type=doc_type, filename=_shown_name(filename), sha256=sha256, mime=mime, size=staged.stat().st_size,
                warning=warning)
        # files first: a file without a row is harmless, a row without its file is not
        for sha256, document in documents.items():
            storage.keep(folder / document.doc_type, sha256)

    in_order = sorted(documents.values(), key=lambda document: document.doc_type)  # as a later read gives them
    # version 0 has no data yet; the first one that a person can approve is 1
    batch = Batch(company_id=user.company_id, created_by=user.id, version=0, documents=in_order)
    session.add(batch)
    session.flush()
    jobs.enqueue(session, "extract", {"batch_id": str(batch.id)}, f"extract:{batch.id}")
    audit.record(
        session, action="batch.created", actor=user.email, company_id=user.company_id, batch_id=batch.id,
        user_id=user.id, after={"documents": [
            {"doc_type": d.doc_type, "filename": d.filename, "sha256": d.sha256, "size": d.size,
             "warning": d.warning}
            for d in batch.documents
        ]},
    )
    return batch


def list_batches(session: Session, company_id: uuid.UUID) -> Sequence[Batch]:
    # shortcut: only the newest 100, add paging when a company has more
    return session.scalars(
        select(Batch).where(Batch.company_id == company_id).order_by(Batch.created_at.desc()).limit(100)
        .options(selectinload(Batch.documents))
    ).all()


def get_batch(session: Session, company_id: uuid.UUID, batch_id: uuid.UUID) -> Batch | None:
    return session.scalar(select(Batch).where(Batch.id == batch_id, Batch.company_id == company_id))


def documents_of(session: Session, batch_id: uuid.UUID) -> list[Document]:
    """For the worker, which acts for every company."""
    return session.get_one(Batch, batch_id).documents


def set_page_kinds(session: Session, document_id: uuid.UUID, kinds: Sequence[str]) -> None:
    """Record what every page of the document is, as extraction read it."""
    session.execute(update(Document).where(Document.id == document_id).values(page_kinds=list(kinds)))


def file_of(document: Document) -> Path:
    return storage.path_of(document.sha256)


def lock_batch(session: Session, batch_id: uuid.UUID) -> Batch:
    """For the worker: the batch as it is now, locked until the transaction ends."""
    return session.get_one(Batch, batch_id, with_for_update=True, populate_existing=True)


def lock_while_extracting(session: Session, batch_id: uuid.UUID) -> Batch | None:
    """The batch, locked until the transaction ends; None once extraction is over, so nothing late is written."""
    batch = lock_batch(session, batch_id)
    return batch if batch.status == "extracting" else None


def lock_version(session: Session, company_id: uuid.UUID, batch_id: uuid.UUID, version: int) -> Batch | None:
    """The batch, locked until the transaction ends, only if it still has this version. The database compares after it
    got the lock, so of two people with the same version one gets None."""
    return session.scalar(
        select(Batch).where(Batch.id == batch_id, Batch.company_id == company_id, Batch.version == version)
        .with_for_update().execution_options(populate_existing=True))


def set_status(batch: Batch, status: str) -> None:
    if status not in STEPS[batch.status]:
        raise ValueError(f"a batch cannot go from {batch.status} to {status}")
    batch.status = status
    batch.updated_at = func.now()


def _shown_name(filename: str) -> str:
    """The user's file name for display: last part only, no control or direction characters."""
    name = re.split(r"[/\\]", filename)[-1]
    return "".join(char for char in name if char.isprintable()).strip()[:200] or "unnamed"
