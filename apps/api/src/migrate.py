"""Bring the database up to date: uv run python -m src.migrate

Needs OWNER_DATABASE_URL, the owner of the tables. Gives the role in DATABASE_URL its password."""

import sys
import time
from pathlib import Path

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import sql
from psycopg.rows import dict_row
from sqlalchemy import make_url

from .config import REPO, settings
from .db import psycopg_url

MIGRATIONS = REPO / "packages/db/migrations"
APP_ROLE = "tradeflow_app"  # made by a migration; may not change or delete the history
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


def set_app_password(owner_url: str, app_url: str) -> None:
    """Without a password in the address nothing is changed (the portable server asks for none)."""
    if (password := make_url(app_url).password) is None:
        return
    with psycopg.connect(psycopg_url(owner_url)) as conn:
        # hashed here, so that the password itself is never in a statement, which a server may log
        hashed = conn.pgconn.encrypt_password(password.encode(), APP_ROLE.encode(), b"scram-sha-256").decode()
        conn.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(APP_ROLE), sql.Literal(hashed)))


def main() -> None:
    if not settings.OWNER_DATABASE_URL:
        sys.exit("Set OWNER_DATABASE_URL: the address of the database with its owner. See .env.example.")
    if make_url(settings.DATABASE_URL).username != APP_ROLE:
        sys.exit(f"DATABASE_URL must use the role {APP_ROLE}, which cannot change the history. See .env.example.")
    applied = migrate(settings.OWNER_DATABASE_URL)
    set_app_password(settings.OWNER_DATABASE_URL, settings.DATABASE_URL)
    print("\n".join(applied) or "nothing to do")


if __name__ == "__main__":
    main()
