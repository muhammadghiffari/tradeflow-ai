import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from ...db import DbSession
from ..auth.service import CurrentUser, current_user
from ..intake import service as intake
from . import pages, service
from .reasons import REASONS

router = APIRouter(prefix="/api/batches", tags=["fields"])
SignedIn = Annotated[CurrentUser, Depends(current_user)]


class FieldOut(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID
    doc_type: str
    key: str
    value: str | list[str] | list[dict[str, str]] | None
    origins: list[int] | None
    page: int | None
    status: str
    reason: str | None
    message: str | None  # the reason as a sentence
    may_be_empty: bool  # a person may confirm that the document has no such value
    note: str | None
    source: str
    raw: Any
    updated_at: datetime


@router.get("/{batch_id}/fields")
def get_fields(batch_id: uuid.UUID, user: SignedIn, session: DbSession) -> list[FieldOut]:
    batch = _own_batch(session, user, batch_id)
    if batch.status == "extracting":  # what is stored now is not checked yet
        return []
    return [
        FieldOut(doc_type=document.doc_type, status=field.review_status, message=REASONS.get(field.reason),
                 may_be_empty=service.may_be_empty(document.doc_type, field.key),
                 **{name: getattr(field, name) for name in FieldOut.model_fields if name != "status" and hasattr(field, name)})
        for document, field in service.fields_of(session, batch)
    ]


@router.get("/{batch_id}/documents/{document_id}/pages")
def get_pages(
    batch_id: uuid.UUID, document_id: uuid.UUID, user: SignedIn, session: DbSession,
) -> list[dict[str, list[list[float]]]]:
    """One entry for each page: where the text that was read for a field is printed, as parts of the page."""
    batch = _own_batch(session, user, batch_id)
    document = _document(batch, document_id)
    texts = {field.key: [text for text in (field.raw if isinstance(field.raw, list) else [field.raw])
                         if isinstance(text, str) and text.strip()]
             for owner, field in service.fields_of(session, batch) if owner.id == document.id}
    return pages.find(intake.file_of(document), texts)


@router.get("/{batch_id}/documents/{document_id}/pages/{number}", response_class=Response)
def get_page(batch_id: uuid.UUID, document_id: uuid.UUID, number: int, user: SignedIn, session: DbSession) -> Response:
    """The page as a picture, so that it can stand beside the fields in every browser, also on a phone."""
    content = pages.picture(intake.file_of(_document(_own_batch(session, user, batch_id), document_id)), number)
    if content is None:
        raise HTTPException(404, "Page not found.")
    return Response(content, media_type="image/png", headers={"Cache-Control": "private, no-store"})


def _own_batch(session: DbSession, user: CurrentUser, batch_id: uuid.UUID) -> intake.Batch:
    batch = intake.get_batch(session, user.company_id, batch_id)
    if batch is None:  # also for another company's batch
        raise HTTPException(404, "Batch not found.")
    return batch


def _document(batch: intake.Batch, document_id: uuid.UUID) -> intake.Document:
    document = next((d for d in batch.documents if d.id == document_id), None)
    if document is None:
        raise HTTPException(404, "Document not found.")
    return document
