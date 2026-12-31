"""Check the whole history: uv run python -m src.modules.audit.verify   (exit code 0: in order, 1: broken)

Finds a row that was changed, taken out of the middle, or moved. It cannot find that the newest rows were deleted: the
rest is still a right chain. Use --export PATH to save a checkpoint independently, then --compare PATH later.
Keep the checkpoint somewhere an attacker who can alter the database cannot also alter."""

import json
import sys
from pathlib import Path

from sqlalchemy import select

from ...db import session_scope
from .service import GENESIS, AuditLog, row_hash


def check(checkpoint: dict | None = None, export: Path | None = None) -> bool:
    """Prints the first broken row, or how many rows there are and the last one. Never prints contents."""
    count, last_id, last_hash = 0, None, GENESIS
    matched = checkpoint is None or checkpoint == {"id": None, "hash": GENESIS}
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
            if checkpoint == {"id": row.id, "hash": row.hash}:
                matched = True
    if not matched:
        print("BROKEN: trusted checkpoint is missing or differs")
        return False
    if export is not None:
        export_checkpoint(export, {"id": last_id, "hash": last_hash})
    print(f"In order: {count} rows")
    if count:
        print(f"Last row: {last_id} {last_hash}")
    return True



def export_checkpoint(path: Path, checkpoint: dict) -> None:
    """Create an immutable-by-convention external anchor; never overwrite one."""
    with path.open("x", encoding="utf-8") as file:
        json.dump(checkpoint, file)
        file.write("\n")


def read_checkpoint(path: Path) -> dict:
    checkpoint = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(checkpoint, dict) or set(checkpoint) != {"id", "hash"}
            or (checkpoint["id"] is not None and (type(checkpoint["id"]) is not int or checkpoint["id"] < 1))
            or not isinstance(checkpoint["hash"], str) or not checkpoint["hash"]):
        raise ValueError("invalid checkpoint")
    return checkpoint


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Verify the audit chain and an externally stored checkpoint.")
    parser.add_argument("--compare", type=Path, help="previous trusted checkpoint file")
    parser.add_argument("--export", type=Path, help="new checkpoint file; must not exist")
    args = parser.parse_args()
    try:
        sys.exit(0 if check(read_checkpoint(args.compare) if args.compare else None, args.export) else 1)
    except (OSError, ValueError) as error:
        print(f"Checkpoint error: {error}", file=sys.stderr)
        sys.exit(1)
