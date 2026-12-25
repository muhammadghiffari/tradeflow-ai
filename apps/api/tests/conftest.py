"""Database tests run on a real PostgreSQL; without one they fail, they are never skipped."""

import os
import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import make_url, text

# src.config needs a value at import; the `database` fixture sets the real one before the first connection.
os.environ["DATABASE_URL"] = "postgresql+psycopg://use-the-db-fixture.invalid/none"
os.environ["EXTRACTION_PROVIDER"] = "stub"  # also when the developer's .env says otherwise

import local_db  # noqa: E402  (scripts/local_db.py, see pythonpath in pyproject.toml)

from src import db as app_db  # noqa: E402
from src.config import settings  # noqa: E402
from src.main import app  # noqa: E402
from src.migrate import migrate  # noqa: E402
from src.modules.auth.service import COOKIE, CurrentUser, start_session  # noqa: E402


@pytest.fixture(scope="session")
def server():
    """URL of a server: TEST_DATABASE_URL if set, else the portable one (stopped again if we started it)."""
    if given := os.environ.get("TEST_DATABASE_URL"):
        yield given
        return
    was_running = local_db.running()
    yield local_db.start()
    if not was_running:
        local_db.stop()


@pytest.fixture(scope="session")
def make_database(server):
    """Creates empty throw-away databases next to the given one, which itself is never touched."""
    names: list[str] = []
    admin = psycopg.connect(app_db.psycopg_url(server), autocommit=True)

    def make() -> str:
        names.append(f"tradeflow_test_{uuid.uuid4().hex}")
        admin.execute(f"CREATE DATABASE {names[-1]} TEMPLATE template0")
        # a test that waits for its own lock fails instead of hanging
        admin.execute(f"ALTER DATABASE {names[-1]} SET lock_timeout = '15s'")
        return make_url(server).set(database=names[-1]).render_as_string(False)

    yield make
    for name in names:
        admin.execute(f"DROP DATABASE {name} WITH (FORCE)")
    admin.close()


@pytest.fixture(scope="session")
def database(make_database):
    """The migrated test database; settings and the environment (for subprocesses) point to it."""
    settings.DATABASE_URL = os.environ["DATABASE_URL"] = make_database()
    app_db.get_engine.cache_clear()
    migrate(settings.DATABASE_URL)
    yield settings.DATABASE_URL
    app_db.get_engine().dispose()


@pytest.fixture
def db(database):
    """Clean tables. Use src.db.session_scope() for as many real, separate connections as the test needs."""
    with app_db.session_scope() as session:
        # DELETE takes 10 ms and TRUNCATE 150 ms, because that makes new files. `replica` skips the triggers that keep
        # the audit log append-only, and the order of the foreign keys.
        session.execute(text("SET LOCAL session_replication_role = replica"))
        for table in session.scalars(text(
            "SELECT quote_ident(tablename) FROM pg_tables "
            "WHERE schemaname = 'public' AND tablename NOT IN ('schema_migrations', 'checkpoint_migrations')"
        )).all():
            session.execute(text(f"DELETE FROM {table}"))  # noqa: S608
        session.execute(text("SELECT setval(seqrelid, seqstart, false) FROM pg_sequence"))


@pytest.fixture
def session(db):
    """One session on clean tables; it commits when the test commits or ends."""
    with app_db.session_scope() as open_session:
        yield open_session


@pytest.fixture
def make_user(db):
    """Creates an operator, each in a new company unless one is given."""
    def make(company_id: uuid.UUID | None = None) -> CurrentUser:
        with app_db.session_scope() as session:
            company_id = company_id or session.scalar(
                text("INSERT INTO companies (name) VALUES ('PT Contoh Fiktif') RETURNING id"))
            email = f"{uuid.uuid4().hex[:8]}@example.test"
            user_id = session.scalar(
                text("INSERT INTO users (company_id, email, password_hash) VALUES (:company, :email, '!') RETURNING id"),
                {"company": company_id, "email": email})
        return CurrentUser(id=user_id, company_id=company_id, email=email, role="operator")

    return make


@pytest.fixture
def storage(tmp_path, monkeypatch):
    """An empty STORAGE_DIR."""
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "storage"))
    return tmp_path / "storage"


@pytest.fixture
def sign_in(storage):
    """sign_in(user) gives a browser of that user: a real session, without the slow password check."""
    def as_user(user: CurrentUser) -> TestClient:
        with app_db.session_scope() as session:
            token = start_session(session, user.id)
        return TestClient(app, cookies={COOKIE: token}, headers={"Origin": "http://localhost:3000"})

    return as_user
