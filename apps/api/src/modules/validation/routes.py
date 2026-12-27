import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from ...db import DbSession
from ..auth.service import CurrentUser, current_user
from ..intake import service as intake
from . import service

router = APIRouter(prefix="/api/batches", tags=["validation"])


@router.get("/{batch_id}/validation")
def get_validation(
    batch_id: uuid.UUID, user: Annotated[CurrentUser, Depends(current_user)], session: DbSession,
) -> service.Readiness:
    batch = intake.get_batch(session, user.company_id, batch_id)
    if batch is None:  # also for another company's batch
        raise HTTPException(404, "Batch not found.")
    return service.readiness_of(session, batch)
