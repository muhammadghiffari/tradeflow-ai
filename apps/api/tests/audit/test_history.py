"""Who did what: the whole way of a batch, as the history page gets it."""

import pytest
from sqlalchemy import select

from src.db import session_scope
from src.modules.audit.service import AuditLog
from src.modules.audit.verify import check
from src.modules.declaration import client as customs
from src.modules.declaration import service as declaration

from ..cases import BL, INVOICE, Case
from ..declaration.test_submission import drain
from ..extraction.test_flow import HAPPY, fixture_set


def test_every_step_of_a_batch_is_in_the_history(make_user, sign_in, simulator):
    user = make_user()
    client = sign_in(user)
    client.post("/api/auth/sign-in", json={"email": user.email, "password": "wrong"})
    files = fixture_set("CIPL_HappyPath_CDP_01", HAPPY)
    answer = client.post("/api/batches", files=[("files", (f"{t}.pdf", content)) for t, content in files.items()],
                         data={"doc_types": list(files)})
    c = Case(user, client, answer.json()["id"])
    drain()
    c.edit("MV CONTOH")
    c.approve(2)
    c.edit("84800000", 2, INVOICE, "hs_codes")  # the simulator refuses this code
    c.approve(3)
    drain()
    c.edit("84807900", 3, INVOICE, "hs_codes")
    c.approve(4)
    drain()

    rows = client.get(c.url + "/history").json()[::-1]  # the newest comes first
    assert [row["action"] for row in rows] == [
        "batch.created", "extraction.finished", "field.edited", "review.approved",
        "review.cancelled", "field.edited", "review.approved", "submission.attempt", "submission.rejected",
        "review.cancelled", "field.edited", "review.approved", "submission.attempt", "submission.received", "submission.accepted"]
    assert {row["actor"] for row in rows if row["action"].startswith(("batch", "field", "review"))} == {user.email}
    assert {row["actor"] for row in rows if row["action"].startswith(("extraction", "submission"))} == {"worker"}
    edit = rows[2]
    assert (edit["before"]["value"], edit["after"]["value"], edit["after"]["key"]) == ("MAERSK NINGBO", "MV CONTOH", "vessel_name")
    assert "Kode HS" in rows[8]["after"]["reason"]
    assert rows[7]["after"]["aju"] != rows[12]["after"]["aju"]
    company = client.get("/api/history").json()
    assert (company[-1]["action"], company[-1]["batch_id"], len(company)) == ("sign_in.failed", None, len(rows) + 1)
    assert check() is True


@pytest.mark.parametrize("action,answer,status", [
    ("submission.attempt", "received", "failed"), ("submission.received", "received", "uncertain"),
    ("submission.rejected", "rejected", "uncertain")])
def test_a_step_without_its_history_row_does_not_happen(case, monkeypatch, action, answer, status):
    """The row and the change are one transaction. Here the row can never be written, until the job gives up."""
    sent, real = [], declaration.audit.record

    def broken(session, **row):
        if row["action"] == action:
            raise RuntimeError("no history")
        real(session, **row)

    monkeypatch.setattr(declaration.audit, "record", broken)
    monkeypatch.setattr(customs, "send", lambda payload: sent.append(1) or customs.Answer(answer, body={}))
    c = case()
    c.approve()
    drain()
    assert c.now[1] == status
    assert bool(sent) == (action != "submission.attempt")  # nothing is sent before it is written down
    with session_scope() as session:
        assert action not in session.scalars(select(AuditLog.action)).all()


def test_the_history_of_another_company_is_not_shown(case, make_user, sign_in):
    mine, theirs = case(), case()
    mine.edit("NEW SHIP")
    assert theirs.client.get(mine.url + "/history").status_code == 404
    assert theirs.client.get("/api/history").json() == []
    colleague = sign_in(make_user(mine.user.company_id))
    assert [row["action"] for row in colleague.get("/api/history").json()] == ["field.edited"]


def test_a_long_history_comes_in_parts(case):
    c = case()
    for version in range(1, 4):
        c.edit(f"SHIP {version}", version)
    for url in ("/api/history", c.url + "/history"):
        first = c.client.get(url, params={"limit": 2}).json()
        rest = c.client.get(url, params={"limit": 2, "older_than": first[-1]["id"]}).json()
        assert [row["after"]["value"] for row in first + rest] == ["SHIP 3", "SHIP 2", "SHIP 1"]
    for wrong in ({"limit": 0}, {"limit": 501}, {"older_than": 2**63}, {"older_than": "x"}):
        assert c.client.get("/api/history", params=wrong).status_code == 422


def test_no_secret_is_in_the_history(case, simulator):
    c = case()
    c.edit(["MRKU1234567", "MRKU2345678", "MRKU3456789"], 1, BL, "container_numbers")
    c.approve(2)
    drain()
    shown = c.client.get("/api/history").text.lower()
    assert "submission.accepted" in shown
    for secret in ("password", "token", "postgresql"):
        assert secret not in shown
