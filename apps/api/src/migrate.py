"""Bring the database up to date: uv run python -m src.migrate"""

import time
from pathlib import Path

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row

from .config import REPO, settings
from .db import psycopg_url

MIGRATIONS = REPO / "packages/db/migrations"
_LOCK = 20261224  # any fixed number: only one process migrates at a time


def migrate(database_url: str, directory: Path = MIGRATIONS) -> list[str]:
    """Apply the new *.sql files in name order, each in its own transaction, and return their names."""
    applied = []
    # autocommit and dict_row are what PostgresSaver.setup() asks for
    with psycopg.connect(psycopg_url(database_url), autocommit=True, row_factory=dict_row) as conn:
        # Polling, not pg_advisory_lock(): a waiting statement would deadlock with the CREATE INDEX CONCURRENTLY
        # in PostgresSaver.setup(). The lock is released when the connection closes.
        while not conn.execute("SELECT pg_try_advisory_lock(%s) AS got", (_LOCK,)).fetchone()["got"]:
            time.sleep(0.2)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations "
            "(name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
        )
        done = {row["name"] for row in conn.execute("SELECT name FROM schema_migrations")}
        for path in sorted(directory.glob("*.sql")):
            if path.name in done:
                continue
            with conn.transaction():
                conn.execute(path.read_bytes())
                conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (path.name,))
            applied.append(path.name)
        PostgresSaver(conn).setup()  # keeps its own version table
    return applied


if __name__ == "__main__":
    print("\n".join(migrate(settings.DATABASE_URL)) or "nothing to do")
