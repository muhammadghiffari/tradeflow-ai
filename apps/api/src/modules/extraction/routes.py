import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ...db import DbSession
from ..auth.service import CurrentUser, current_user
from ..intake import service as intake
from . import service
from .reasons import REASONS

router = APIRouter(prefix="/api/batches", tags=["fields"])


class FieldOut(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID
    doc_type: str
    key: str
    value: str | list[str] | None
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
def get_fields(
    batch_id: uuid.UUID, user: Annotated[CurrentUser, Depends(current_user)], session: DbSession,
) -> list[FieldOut]:
    batch = intake.get_batch(session, user.company_id, batch_id)
    if batch is None:  # also for another company's batch
        raise HTTPException(404, "Batch not found.")
    if batch.status == "extracting":  # what is stored now is not checked yet
        return []
    return [
        FieldOut(doc_type=document.doc_type, message=REASONS.get(field.reason),
                 may_be_empty=service.may_be_empty(document.doc_type, field.key),
                 **{name: getattr(field, name) for name in FieldOut.model_fields if hasattr(field, name)})
        for document, field in service.fields_of(session, batch)
    ]
