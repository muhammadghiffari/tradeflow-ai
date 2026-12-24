"""Upload -> worker -> findings, through the API."""

import pytest
from fastapi.testclient import TestClient

from src.main import app

from ..extraction.test_flow import HAPPY, REJECTED, fixture_set, run_worker


@pytest.fixture
def upload(make_user, sign_in):
    def send(folder, names):
        client = sign_in(make_user())
        files = fixture_set(folder, names)
        answer = client.post("/api/batches", files=[("files", (f"{t}.pdf", content)) for t, content in files.items()],
                             data={"doc_types": list(files)})
        assert answer.status_code == 201, answer.text
        return client, f"/api/batches/{answer.json()['id']}/validation"

    return send


def test_nothing_is_judged_while_the_documents_are_being_read_and_then_the_happy_set_is_ready(upload):
    client, url = upload("CIPL_HappyPath_CDP_01", HAPPY)
    assert client.get(url).json() == {"status": "blocked", "open_fields": [], "findings": []}
    run_worker()
    assert client.get(url).json() == {"status": "ready", "open_fields": [], "findings": []}


def test_the_rejected_set_is_blocked_with_its_findings(upload):
    client, url = upload("CIPL_Rejected_CDP_01", REJECTED)
    run_worker()
    body = client.get(url).json()
    assert (body["status"], body["open_fields"]) == ("blocked", [])
    assert [finding["rule_id"] for finding in body["findings"]] == ["CV001", "CV002", "CV003", "CV008"]
    assert body["findings"][3]["severity"] == "ERROR"
    assert body["findings"][3]["fields"] == [{"doc_type": "bill_of_lading", "key": "total_packages"},
                                             {"doc_type": "packing_list", "key": "total_packages"}]


def test_another_company_gets_404_and_nobody_401(upload, make_user, sign_in):
    _, url = upload("CIPL_HappyPath_CDP_01", HAPPY)
    assert sign_in(make_user()).get(url).status_code == 404
    app.dependency_overrides.clear()
    assert TestClient(app).get(url).status_code == 401
