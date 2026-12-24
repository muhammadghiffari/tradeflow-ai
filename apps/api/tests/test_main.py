import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from src.db import DbSession
from src.main import app

pytestmark = pytest.mark.usefixtures("db")


def test_health_asks_the_database():
    response = TestClient(app).get("/health")

    assert (response.status_code, response.json()) == (200, {"status": "ok"})


def test_a_failed_commit_is_not_answered_as_a_success():
    broken = FastAPI()

    @broken.post("/save")
    def save(session: DbSession) -> str:
        session.execute(text("CREATE TEMP TABLE t (a int UNIQUE DEFERRABLE INITIALLY DEFERRED) ON COMMIT DROP"))
        session.execute(text("INSERT INTO t VALUES (1), (1)"))  # only the commit notices this
        return "saved"

    assert TestClient(broken, raise_server_exceptions=False).post("/save").status_code == 500
