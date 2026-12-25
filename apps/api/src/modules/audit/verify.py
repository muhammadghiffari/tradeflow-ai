"""Check the whole history: uv run python -m src.modules.audit.verify   (exit code 0: in order, 1: broken)

Finds a row that was changed, taken out of the middle, or moved. It cannot find that the newest rows were deleted: the
rest is still a right chain. So write the printed last row down in another place and compare it later."""

import sys

from sqlalchemy import select

from ...db import session_scope
from .service import GENESIS, AuditLog, row_hash


def check() -> bool:
    """Prints the first broken row, or how many rows there are and the last one. Never prints contents."""
    count, last_id, last_hash = 0, None, GENESIS
    with session_scope() as session:
        for row in session.scalars(select(AuditLog).order_by(AuditLog.id).execution_options(yield_per=500)):
            if row.prev_hash != last_hash:
                before = "the start" if last_id is None else f"row {last_id}"
                print(f"BROKEN: row {row.id} does not follow {before}; a row was changed, deleted or moved there")
                return False
            if row_hash(row) != row.hash:
                print(f"BROKEN: row {row.id} was changed")
                return False
            count, last_id, last_hash = count + 1, row.id, row.hash
    print(f"In order: {count} rows")
    if count:
        print(f"Last row: {last_id} {last_hash}")
    return True


if __name__ == "__main__":
    sys.exit(0 if check() else 1)
