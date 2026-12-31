"""Append-only history: every row carries the SHA-256 of its content and of the row before it."""

import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import DateTime, cast, func, literal, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from ...db import Base

GENESIS = "0" * 64  # prev_hash of the first row
_LOCK = 20261225  # any fixed number that no other advisory lock uses
_JSON = JSONB(none_as_null=True)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[uuid.UUID]
    batch_id: Mapped[uuid.UUID | None]
    user_id: Mapped[uuid.UUID | None]
    actor: Mapped[str]
    action: Mapped[str]
    before: Mapped[Any | None] = mapped_column(_JSON)
    after: Mapped[Any | None] = mapped_column(_JSON)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    prev_hash: Mapped[str]
    hash: Mapped[str]


def row_hash(row: AuditLog) -> str:
    """SHA-256 of the row as canonical JSON: every column except `id` and `hash`."""
    content = {
        "company_id": str(row.company_id),
        "batch_id": row.batch_id and str(row.batch_id),
        "user_id": row.user_id and str(row.user_id),
        "actor": row.actor,
        "action": row.action,
        "before": row.before,
        "after": row.after,
        "at": row.at.astimezone(UTC).isoformat(),
        "prev_hash": row.prev_hash,
    }
    text = json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()


def history(session: Session, company_id: uuid.UUID, batch_id: uuid.UUID | None = None, older_than: int | None = None,
            limit: int = 100) -> list[AuditLog]:
    """The newest rows of one company, or of one of its batches, newest first."""
    query = select(AuditLog).where(AuditLog.company_id == company_id).order_by(AuditLog.id.desc()).limit(limit)
    if batch_id is not None:
        query = query.where(AuditLog.batch_id == batch_id)
    if older_than is not None:
        query = query.where(AuditLog.id < older_than)
    return list(session.scalars(query))


def of_action(session: Session, batch_id: uuid.UUID, action: str) -> list[AuditLog]:
    return list(session.scalars(select(AuditLog).where(AuditLog.batch_id == batch_id, AuditLog.action == action)))


def field_value(key: str, value: Any) -> Any:
    if value is not None and (key == "line_items" or key.startswith(("importer_", "exporter_")) or key.endswith("_value")):
        return "[redacted]"
    return value


def record(
    session: Session, *, action: str, actor: str, company_id: uuid.UUID, batch_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None, before: Any = None, after: Any = None,
) -> None:
    """Add one row in the caller's transaction. `before` and `after` must be plain JSON values.

    Other writers wait until that transaction ends, so call this after slow work, not before it.
    """
    session.execute(select(func.pg_advisory_xact_lock(_LOCK)))
    # PostgreSQL rewrites JSON numbers (1e22, 1.50); hash the form that a later check will read back
    before, after, at = session.execute(select(
        cast(literal(before, _JSON), _JSON), cast(literal(after, _JSON), _JSON), func.clock_timestamp()
    )).one()
    last = session.scalar(select(AuditLog.hash).order_by(AuditLog.id.desc()).limit(1))
    row = AuditLog(
        company_id=company_id, batch_id=batch_id, user_id=user_id, actor=actor, action=action,
        before=before, after=after, at=at, prev_hash=last or GENESIS,
    )
    row.hash = row_hash(row)
    session.add(row)
    session.flush()
