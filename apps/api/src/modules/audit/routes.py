import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict

from ...db import DbSession
from ..auth.service import CurrentUser, current_user
from ..intake import service as intake
from . import service

router = APIRouter(prefix="/api", tags=["history"])
SignedIn = Annotated[CurrentUser, Depends(current_user)]
OlderThan = Annotated[int | None, Query(ge=0, lt=2**63, description="only rows before this id, for the next page")]
Limit = Annotated[int, Query(ge=1, le=500)]


class HistoryRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    at: datetime
    actor: str
    action: str
    batch_id: uuid.UUID | None
    before: Any
    after: Any


@router.get("/history")
def company_history(user: SignedIn, session: DbSession, older_than: OlderThan = None, limit: Limit = 100) -> list[HistoryRow]:
    """Everything that happened in the own company, the newest first."""
    return service.history(session, user.company_id, older_than=older_than, limit=limit)


@router.get("/batches/{batch_id}/history")
def batch_history(batch_id: uuid.UUID, user: SignedIn, session: DbSession, older_than: OlderThan = None,
                  limit: Limit = 100) -> list[HistoryRow]:
    if intake.get_batch(session, user.company_id, batch_id) is None:  # also for another company's batch
        raise HTTPException(404, "Batch not found.")
    return service.history(session, user.company_id, batch_id, older_than, limit)
