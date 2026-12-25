"""Database tests run on a real PostgreSQL; without one they fail, they are never skipped."""

import importlib.util
import os
import sys
import threading
import time
import uuid

import psycopg
import pytest
import uvicorn
from fastapi.testclient import TestClient
from sqlalchemy import make_url, text

# src.config needs a value at import; the `database` fixture sets the real one before the first connection.
os.environ["DATABASE_URL"] = "postgresql+psycopg://use-the-db-fixture.invalid/none"
os.environ["EXTRACTION_PROVIDER"] = "stub"  # also when the developer's .env says otherwise
os.environ["CEISA_BASE_URL"] = "http://127.0.0.1:9"  # nobody; never a simulator that is running here

import local_db  # noqa: E402  (scripts/local_db.py, see pythonpath in pyproject.toml)

from src import db as app_db  # noqa: E402
from src.config import REPO, settings  # noqa: E402
from src.main import app  # noqa: E402
from src.migrate import APP_ROLE, migrate, set_app_password  # noqa: E402
from src.modules.auth.service import COOKIE, CurrentUser, start_session  # noqa: E402


@pytest.fixture(scope="session")
def server():
    """Owner URL of a server: TEST_DATABASE_URL if set, else the portable one (stopped again if we started it)."""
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
        # no waiting for the disk at every commit; this only matters when the computer itself loses power
        admin.execute(f"ALTER DATABASE {names[-1]} SET synchronous_commit = off")
        return make_url(server).set(database=names[-1]).render_as_string(False)

    yield make
    for name in names:
        admin.execute(f"DROP DATABASE {name} WITH (FORCE)")
    admin.close()


@pytest.fixture(scope="session")
def database(make_database):
    """The migrated test database. Settings and the environment (for subprocesses) use the role of the api and the
    worker, so that a missing permission is noticed. On a given server that role gets the password of its owner."""
    settings.OWNER_DATABASE_URL = os.environ["OWNER_DATABASE_URL"] = make_database()
    migrate(settings.OWNER_DATABASE_URL)
    settings.DATABASE_URL = os.environ["DATABASE_URL"] = (
        make_url(settings.OWNER_DATABASE_URL).set(username=APP_ROLE).render_as_string(False))
    set_app_password(settings.OWNER_DATABASE_URL, settings.DATABASE_URL)
    app_db.get_engine.cache_clear()
    yield settings.DATABASE_URL
    app_db.get_engine().dispose()


@pytest.fixture(scope="session")
def owner(database):
    """A connection as the owner, for what the api and the worker may not do. `replica` skips the trigger that keeps the
    audit log append-only, and the order of the foreign keys."""
    with psycopg.connect(app_db.psycopg_url(settings.OWNER_DATABASE_URL), autocommit=True) as connection:
        connection.execute("SET session_replication_role = replica")
        yield connection


@pytest.fixture
def db(owner):
    """Clean tables. Use src.db.session_scope() for as many real, separate connections as the test needs."""
    with owner.transaction():
        # DELETE takes 10 ms and TRUNCATE 150 ms, because that makes new files
        for (table,) in owner.execute(
            "SELECT quote_ident(tablename) FROM pg_tables "
            "WHERE schemaname = 'public' AND tablename NOT IN ('schema_migrations', 'checkpoint_migrations')"
        ).fetchall():
            owner.execute(f"DELETE FROM {table}")  # noqa: S608
        owner.execute("SELECT setval(seqrelid, seqstart, false) FROM pg_sequence")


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


@pytest.fixture
def case(make_user, sign_in):
    """case(changes) gives a batch that is ready for a person, and the browser of its owner."""
    from .cases import make_case

    def make(changes=()):
        user = make_user()
        return make_case(user, sign_in(user), changes)

    return make


@pytest.fixture(scope="session")
def simulator_server():
    """The real simulator app, on a real port of this computer."""
    spec = importlib.util.spec_from_file_location("ceisa_simulator", REPO / "apps/simulator/main.py")
    module = sys.modules[spec.name] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    server = uvicorn.Server(uvicorn.Config(module.app, port=0, log_level="warning", ws="none"))
    thread = threading.Thread(target=server.run)
    thread.start()
    while not server.started:
        assert thread.is_alive(), "the simulator did not start"
        time.sleep(0.01)
    module.url = f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    yield module
    server.should_exit = True
    thread.join()


@pytest.fixture
def simulator(simulator_server, monkeypatch):
    """An empty simulator that this process submits to, without pauses."""
    simulator_server._submissions.clear()
    simulator_server._timeout_counts.clear()
    monkeypatch.setattr(settings, "CEISA_BASE_URL", simulator_server.url)
    monkeypatch.setattr(settings, "CEISA_RETRY_SECONDS", 0)
    monkeypatch.setattr(settings, "CEISA_POLL_SECONDS", 0)
    return simulator_server
