import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict

from ...db import DbSession
from ..auth.service import CurrentUser, current_user
from ..intake import service as intake
from . import service

router = APIRouter(prefix="/api/batches", tags=["validation"])


class FieldRefOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    doc_type: str
    key: str


class FindingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    rule_id: str
    severity: str
    fields: list[FieldRefOut]
    message: str


class ValidationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: str
    open_fields: list[FieldRefOut]
    findings: list[FindingOut]
    compact_review: bool
    reasons: list[str]


@router.get("/{batch_id}/validation")
def get_validation(
    batch_id: uuid.UUID, user: Annotated[CurrentUser, Depends(current_user)], session: DbSession,
) -> ValidationOut:
    batch = intake.get_batch(session, user.company_id, batch_id)
    if batch is None:  # also for another company's batch
        raise HTTPException(404, "Batch not found.")
    return ValidationOut.model_validate(service.readiness_of(session, batch))
