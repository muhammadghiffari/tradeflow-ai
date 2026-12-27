import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ...db import DbSession
from ..auth.service import CurrentUser, current_user
from ..intake import service as intake
from ..review import service as review
from . import service

router = APIRouter(prefix="/api/batches/{batch_id}/submission", tags=["submission"])
SignedIn = Annotated[CurrentUser, Depends(current_user)]


class Again(BaseModel):
    version: int = Field(ge=1, lt=2**31, description="the version of the batch that the person had on screen")


class SubmissionOut(BaseModel):
    aju: str
    status: str
    version: int  # of the approved data
    reason: str | None
    reference: str | None  # given by customs
    created_at: datetime
    updated_at: datetime


@router.get("")
def get_submission(batch_id: uuid.UUID, user: SignedIn, session: DbSession) -> SubmissionOut | None:
    """The latest one; null when nothing was submitted yet. Older ones are in the history."""
    batch = intake.get_batch(session, user.company_id, batch_id)
    if batch is None:  # also for another company's batch
        raise HTTPException(404, "Batch not found.")
    found = service.latest(session, batch)
    if found is None:
        return None
    return SubmissionOut(
        aju=found.aju, status=found.status, reason=found.reason, reference=(found.response or {}).get("ceiSaReference"),
        version=review.get(session, found.review_id).version, created_at=found.created_at, updated_at=found.updated_at)


@router.post("/retry", status_code=204)
def retry(batch_id: uuid.UUID, body: Again, user: SignedIn) -> None:
    with review.http_errors():
        service.retry(batch_id, body.version, user)
