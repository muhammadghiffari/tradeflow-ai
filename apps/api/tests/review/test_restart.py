"""R7: an unfinished review survives when both processes are killed and started again. So does a submission."""

import os
import socket
import subprocess
import sys
import time

import httpx
import pytest
from sqlalchemy import text

from src.config import REPO
from src.db import session_scope
from src.modules.auth.service import create_user

from ..extraction.test_flow import HAPPY, fixture_set

PASSWORD = "a long test phrase"  # noqa: S105


def until(check, seconds=40):
    end = time.monotonic() + seconds
    while not (result := check()):
        assert time.monotonic() < end, "waited too long"
        time.sleep(0.1)
    return result


@pytest.fixture
def programs(db, tmp_path, simulator):
    """start() gives the web address of a new api, with a new worker beside it; kill() ends both without warning."""
    running = []
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    env = {**os.environ, "STORAGE_DIR": str(tmp_path / "storage"), "EXTRACTION_PROVIDER": "stub",
           "CEISA_BASE_URL": simulator.url, "CEISA_POLL_SECONDS": "0"}

    def start():
        for args in (["uvicorn", "src.main:app", "--port", str(port), "--log-level", "warning"], ["src.worker"]):
            running.append(subprocess.Popen(  # noqa: S603
                [sys.executable, "-m", *args], cwd=REPO / "apps/api", env=env, stderr=subprocess.DEVNULL))
        until(lambda: answers(port))
        return f"http://127.0.0.1:{port}"

    def kill():
        while running:
            process = running.pop()
            process.kill()
            process.wait(timeout=10)

    yield start, kill
    kill()


def answers(port):
    try:
        return httpx.get(f"http://127.0.0.1:{port}/health", timeout=0.3, trust_env=False).status_code == 200
    except httpx.HTTPError:
        return False


def test_an_unfinished_review_is_the_same_after_both_processes_were_killed(programs, simulator):
    start, kill = programs
    with session_scope() as session:
        company = session.scalar(text("INSERT INTO companies (name) VALUES ('PT Contoh Fiktif') RETURNING id"))
        create_user(session, company, "op@example.test", PASSWORD, "operator")

    with httpx.Client(base_url=start(), headers={"Origin": "http://localhost:3000"}, timeout=20, trust_env=False) as client:
        assert client.post("/api/auth/sign-in", json={"email": "op@example.test", "password": PASSWORD}).status_code == 200
        files = fixture_set("CIPL_HappyPath_CDP_01", HAPPY)
        batch = client.post("/api/batches", files=[("files", (f"{t}.pdf", content)) for t, content in files.items()],
                            data={"doc_types": list(files)}).json()
        url = f"/api/batches/{batch['id']}"
        until(lambda: client.get(url).json()["status"] == "needs_review")
        vessel = next(f for f in client.get(url + "/fields").json() if f["key"] == "vessel_name")
        assert client.patch(f"{url}/fields/{vessel['id']}", json={"version": 1, "value": "MV CONTOH"}).status_code == 200
        before = [client.get(url + part).json() for part in ("", "/fields", "/validation")]

        kill()
        with pytest.raises(httpx.HTTPError):
            client.get(url, timeout=1)
        start()

        assert [client.get(url + part).json() for part in ("", "/fields", "/validation")] == before
        assert before[0]["version"] == 2
        assert client.post(url + "/approve", json={"version": 2}).status_code == 200

        until(lambda: client.get(url).json()["status"] == "accepted")
        [record] = simulator._submissions.values()
        assert (record["body"]["namaKapal"], record["ajuNumber"]) == (
            "MV CONTOH", client.get(url + "/submission").json()["aju"])
