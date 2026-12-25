import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated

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
    with _errors():
        return Changed.model_validate(service.edit(batch_id, field_id, body.version, body.value, user))


@router.post("/{batch_id}/fields/{field_id}/confirm")
def confirm_field(batch_id: uuid.UUID, field_id: uuid.UUID, body: Seen, user: SignedIn) -> Changed:
    with _errors():
        return Changed.model_validate(service.confirm(batch_id, field_id, body.version, user))


@router.post("/{batch_id}/approve")
def approve(batch_id: uuid.UUID, body: Seen, user: SignedIn) -> ReviewOut:
    with _errors():
        return _shown(service.approve(batch_id, body.version, user), user.email)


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


@contextmanager
def _errors() -> Iterator[None]:
    try:
        yield
    except service.NotFound as error:
        raise HTTPException(404, str(error)) from error
    except service.Conflict as error:
        raise HTTPException(409, str(error)) from error
    except service.Refused as error:
        raise HTTPException(422, str(error)) from error
