import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ...db import DbSession
from ..auth import service as auth
from ..auth.service import CurrentUser, current_user
from ..intake import service as intake
from . import service

router = APIRouter(prefix="/api/batches", tags=["review"])
SignedIn = Annotated[CurrentUser, Depends(current_user)]


class Seen(BaseModel):
    version: int = Field(ge=1, lt=2**31, description="the version of the batch that the person had on screen")


class Approval(Seen):
    view: Literal["full", "compact"] = "full"


class Confirmation(Seen):
    decision: Literal["not_applicable", "operator_exception"] | None = None


class Edit(Seen):
    value: str | list[str] | None


class Changed(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    version: int
    status: str


class ReviewOut(BaseModel):
    id: uuid.UUID
    version: int
    approved_by: str
    approved_at: datetime
    data_sha256: str
    cancelled_at: datetime | None


@router.patch("/{batch_id}/fields/{field_id}")
def edit_field(batch_id: uuid.UUID, field_id: uuid.UUID, body: Edit, user: SignedIn) -> Changed:
    with service.http_errors():
        return Changed.model_validate(service.edit(batch_id, field_id, body.version, body.value, user))


@router.post("/{batch_id}/fields/{field_id}/confirm")
def confirm_field(batch_id: uuid.UUID, field_id: uuid.UUID, body: Confirmation, user: SignedIn) -> Changed:
    with service.http_errors():
        return Changed.model_validate(service.confirm(batch_id, field_id, body.version, user, body.decision))


@router.post("/{batch_id}/approve")
def approve(batch_id: uuid.UUID, body: Approval, user: SignedIn) -> ReviewOut:
    with service.http_errors():
        return _shown(service.approve(batch_id, body.version, user, body.view), user.email)


@router.get("/{batch_id}/review")
def get_review(batch_id: uuid.UUID, user: SignedIn, session: DbSession) -> ReviewOut | None:
    """The latest approval, also when it was cancelled; null when there never was one."""
    batch = intake.get_batch(session, user.company_id, batch_id)
    if batch is None:  # also for another company's batch
        raise HTTPException(404, "Batch not found.")
    review = service.latest_review(session, batch)
    return review and _shown(review, auth.email_of(session, review.approved_by))


def _shown(review: service.Review, email: str) -> ReviewOut:
    return ReviewOut(id=review.id, version=review.version, approved_by=email, approved_at=review.approved_at,
                     data_sha256=review.data_sha256, cancelled_at=review.cancelled_at)

