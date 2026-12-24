"""Who is asking. Sign-in itself comes with Task 7; until then nobody is signed in (D06)."""

import uuid
from dataclasses import dataclass

from fastapi import HTTPException


@dataclass(frozen=True)
class CurrentUser:
    id: uuid.UUID
    company_id: uuid.UUID
    email: str
    role: str


def current_user() -> CurrentUser:
    raise HTTPException(401, "Sign in first.")
