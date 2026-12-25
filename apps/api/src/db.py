"""One PostgreSQL connection pool and the two ways to get a session from it."""

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy import Engine, create_engine, make_url
from sqlalchemy.orm import DeclarativeBase, Session

from .config import settings


class Base(DeclarativeBase):
    """Each module maps only its own tables; the schema itself is in packages/db/migrations."""


@lru_cache
def get_engine() -> Engine:
    # hide_parameters: error texts go to logs and to jobs.last_error, document values must not
    return create_engine(settings.DATABASE_URL, pool_pre_ping=True, hide_parameters=True)


def psycopg_url(url: str) -> str:
    """The same address for code that uses psycopg without SQLAlchemy (the LangGraph checkpointer)."""
    return make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)


@contextmanager
def session_scope() -> Iterator[Session]:
    """Commit at the end; on any exception roll back what is not committed yet."""
    with Session(get_engine(), expire_on_commit=False) as session:
        yield session
        session.commit()


def get_session() -> Iterator[Session]:
    with session_scope() as session:
        yield session


# scope="function" commits before the answer is sent, so a failed commit can never look like a success
DbSession = Annotated[Session, Depends(get_session, scope="function")]
