"""Written by a separate reviewer who tried to break approval and submission. The `broke` tests failed before the fix
(docs/AUDIT.md); the `holds` tests never did."""

import asyncio
import json
import socket
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from langgraph.pregel import Pregel
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import ProgrammingError

from src import worker
from src.config import settings
from src.db import session_scope
from src.main import app
from src.modules import jobs
from src.modules.audit import verify
from src.modules.audit.service import AuditLog
from src.modules.declaration import client, service
from src.modules.jobs import Job
from src.modules.review import service as review

from .cases import BL, INVOICE, PL, actions, at_once, execute, reviews
from .declaration.test_submission import answers, drain, history, names, submissions  # noqa: F401
from .extraction.conftest import upload  # noqa: F401
from .extraction.test_flow import HAPPY, fixture_set


def job(kind, payload, key=None):
    with session_scope() as session:
        jobs.enqueue(session, kind, payload, key or f"forged:{uuid.uuid4()}")


def retry(c, version=1):
    return c.client.post(c.url + "/submission/retry", json={"version": version})


# --- what broke, and is fixed ---

@pytest.mark.parametrize("doc_type,key,typed,rule,sent", [
    (BL, "gross_weight", "016.250", "CV007", "beratKotor"),  # the packing list says 16250
    (INVOICE, "cif_value", "0155.450", "CV002", "nilaiCif"),  # FOB + freight + insurance is about 155450
])
def test_broke_leading_zero_hides_a_conflict_and_sends_a_thousandth(case, simulator, doc_type, key, typed, rule, sent):
    c = case()
    edited = c.edit(typed, 1, doc_type, key)
    if edited.status_code == 422:
        return  # refused as readable in two ways, like 16.250
    stored = c.field(doc_type, key)["value"]
    findings = [(f["rule_id"], f["severity"]) for f in c.client.get(c.url + "/validation").json()["findings"]]
    approved = c.approve(2)
    drain()
    bodies = [record["body"][sent] for record in simulator._submissions.values()]
    assert (approved.status_code, bodies) == (422, []), f"stored {stored!r}, findings {findings}, customs got {sent}={bodies}"


def test_broke_two_workers_lose_an_approved_declaration(case, simulator, monkeypatch):
    """Approve, correct, approve again; two workers take the two `submit` jobs. Both use one LangGraph thread.
    The order is forced here; without that it happened in 5 of 100 rounds."""
    c = case()
    c.approve()
    c.edit("NEW SHIP")
    c.approve(2)
    old, new = (str(r.id) for r in reviews())
    real, new_put, old_put = Pregel.update_state, threading.Event(), threading.Event()

    def update_state(self, config, values, *args, **kwargs):
        if values["review_id"] == old:
            assert new_put.wait(10)
        answer = real(self, config, values, *args, **kwargs)
        (old_put if values["review_id"] == old else new_put).set()
        if values["review_id"] == new:
            assert old_put.wait(10)
        return answer

    monkeypatch.setattr(Pregel, "update_state", update_state)
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda _: worker.drain(), range(2)))
    monkeypatch.setattr(Pregel, "update_state", real)
    drain()
    with session_scope() as session:
        states = session.execute(select(Job.kind, Job.status, Job.last_error)).all()
    assert (c.now, len(simulator._submissions)) == ((2, "accepted"), 1), f"jobs {states}, retry {retry(c, 2).status_code}"


def test_broke_approval_of_a_version_seen_before_it_was_read(upload):  # noqa: F811
    client_, url = upload(fixture_set("CIPL_HappyPath_CDP_01", HAPPY))
    seen = client_.get(url).json()
    assert (seen["version"], seen["status"], client_.get(url + "/fields").json()) == (0, "extracting", [])
    worker.drain()
    answer = client_.post(url + "/approve", json={"version": seen["version"]})
    assert answer.status_code in (409, 422), f"approved version {seen['version']}, which was empty when it was seen"
    assert reviews() == []
    assert client_.post(url + "/approve", json={"version": 1}).status_code == 200


def test_broke_rejection_without_our_number_after_a_lost_answer(case, answers):  # noqa: F811
    taken = []

    def reply(path, body):
        if body is None:
            return 200, {"ajuNumber": path.split("/")[-1], "status": "ACCEPTED"}
        if body["ajuNumber"] in taken:
            return 422, {"status": "REJECTED", "errorCode": "E_DUP", "errorMessage": "Nomor pengajuan sudah digunakan"}
        taken.append(body["ajuNumber"])
        return (504, {}) if len(taken) == 1 else (200, {"ajuNumber": body["ajuNumber"], "status": "QUEUED"})

    answers(reply)
    c = case()
    c.approve()
    drain()
    after_first = c.now
    if c.edit("NEW SHIP").status_code == 200:
        c.approve(2)
        drain()
    assert len(taken) == 1, f"customs holds {len(taken)} declarations; after the lost answer the batch was {after_first}"


def test_broke_customs_repairs_a_rejection_and_accepts_twice(case, simulator, monkeypatch):
    monkeypatch.setattr(simulator, "detect_scenario", lambda body: "REJECTED_AUTO")
    c = case()
    c.approve()
    drain()  # ends as `rejected` at the first question
    monkeypatch.setattr(simulator, "detect_scenario", lambda body: "ACCEPTED")
    if c.edit("NEW SHIP").status_code == 200:
        c.approve(2)
        drain()
    final = {}
    for aju in list(simulator._submissions):
        for _ in range(4):
            final[aju] = httpx.get(f"{simulator.url}/openapi/document/status/{aju}", trust_env=False).json()["status"]
    assert list(final.values()).count("ACCEPTED") == 1, f"customs says {final}"


def test_broke_a_slow_answer_holds_the_worker_past_the_timeout(monkeypatch):
    """CEISA_TIMEOUT is for each read, so one byte now and then keeps the only worker busy without end."""
    listener = socket.create_server(("127.0.0.1", 0))
    size = 30

    def drip():
        connection, _ = listener.accept()
        with connection:
            connection.recv(65536)
            connection.sendall(f"HTTP/1.1 200 OK\r\nContent-Length: {size}\r\n\r\n".encode())
            try:
                for _ in range(size):
                    connection.sendall(b" ")
                    time.sleep(0.1)
            except OSError:
                pass

    thread = threading.Thread(target=drip)
    thread.start()
    monkeypatch.setattr(settings, "CEISA_BASE_URL", f"http://127.0.0.1:{listener.getsockname()[1]}")
    monkeypatch.setattr(settings, "CEISA_TIMEOUT", 0.5)
    client._certificates()
    start = time.monotonic()
    answer = client.send({"ajuNumber": "1"})
    took = time.monotonic() - start
    thread.join()
    listener.close()
    assert took < 1.5, f"timeout 0.5 s, but the call took {took:.1f} s and ended as {answer.kind}"


def test_broke_a_signed_out_person_can_fill_the_memory(db):
    """The body of approve is read completely before the origin and the session are looked at."""
    taken, status = 0, []
    chunk, chunks = b" " * 1024 * 1024, 64

    async def receive():
        nonlocal taken
        taken += 1
        return {"type": "http.request", "body": chunk, "more_body": taken < chunks}

    async def send(message):
        if message["type"] == "http.response.start":
            status.append(message["status"])

    asyncio.run(app({
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http",
        "path": f"/api/batches/{uuid.uuid4()}/approve", "raw_path": b"", "query_string": b"", "root_path": "",
        "headers": [(b"content-type", b"application/json")], "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 1),
    }, receive, send))
    assert taken < 5, f"{taken} MB taken from a stranger without Origin and cookie, then answered {status}"


def test_broke_importer_name_and_tax_number_of_two_companies(case, simulator):
    c = case({(INVOICE, "importer_name"): ("PT PERUSAHAAN LAIN", None)})
    findings = c.client.get(c.url + "/validation").json()
    on_bl = c.field(BL, "importer_name")["value"]
    c.approve()
    drain()
    sent = [record["body"]["entitas"][0] for record in simulator._submissions.values()]
    assert findings["status"] == "blocked" or findings["findings"], (
        f"B/L says {on_bl!r}, invoice says 'PT PERUSAHAAN LAIN', no finding at all; customs got {sent}")


@pytest.mark.parametrize("blank", ["\u2800", "\u3164"])
def test_broke_a_needed_value_that_nobody_can_see(case, blank):
    c = case()
    answer = c.edit(blank, 1, BL, "bl_number"), c.edit(blank, 2, PL, "bl_number")
    assert answer[0].status_code == 422, f"saved {c.field(BL, 'bl_number')['value']!r}; approve gives {c.approve(3).status_code}"


def test_broke_data_and_hash_changed_together_although_the_history_knows_better(case, simulator):
    """With the rights of the api role only. The history keeps the approved hash, but nobody compares."""
    c = case()
    c.approve()
    data = reviews()[0].data
    data[BL]["bl_number"] = "FORGED-1"
    execute("UPDATE reviews SET data = jsonb_set(data, '{bill_of_lading,bl_number}', '\"FORGED-1\"'), data_sha256 = :sha",
            sha=review.data_sha256(data))
    drain()
    sent = [record["nomorBl"] for record in simulator._submissions.values()]
    assert sent == [], f"customs got {sent}; history: {history('review.')[0][1]['data_sha256'][:8]}, sent {review.data_sha256(data)[:8]}"


def test_broke_the_number_of_a_stranger_counts_as_ours(case, simulator, monkeypatch):
    """The number is random and only unique in our own database; another installation can have used it."""
    monkeypatch.setattr(service.secrets, "randbelow", lambda _: 7)
    aju = f"050100{service.datetime.now(service.UTC):%y%m}00000007"
    from src.modules.declaration.payload import build

    from .declaration.test_payload import data

    other = build(data(), aju) | {"nomorBl": "OF-A-STRANGER"}
    assert httpx.post(simulator.url + "/openapi/document", trust_env=False, json=other).status_code == 200
    c = case()
    c.approve()
    drain()
    [record] = simulator._submissions.values()
    assert c.now[1] == "uncertain", f"we show {c.now[1]}, customs holds B/L {record['nomorBl']}"
    assert record["nomorBl"] == "OF-A-STRANGER"
    assert "AJU" in submissions()[0].reason and "OF-A-STRANGER" not in submissions()[0].reason


def test_broke_one_odd_history_row_stops_every_approval(case):
    """With the rights of the api role: a row with a very high id stays the "last" one for ever."""
    c, other = case(), case()
    with pytest.raises(ProgrammingError, match="permission denied"):
        execute("INSERT INTO audit_log (id, company_id, actor, action, at, prev_hash, hash) "
                "VALUES (9000000000000000000, :company, 'x', 'x', now(), 'x', 'y')", company=c.user.company_id)
    assert (c.approve().status_code, other.approve().status_code) == (200, 200)


# --- what held ---

def test_holds_true_and_text_only_mean_version_1(case):
    """Lax, but harmless: `true` and "1" are read as 1, and 1 is still compared in the database."""
    assert (case().approve(True).status_code, case().approve("1").status_code) == (200, 200)


def test_holds_forged_jobs_without_an_approval(case, simulator):
    c = case()
    for payload in ({}, {"review_id": None}, {"review_id": str(uuid.uuid4())}, {"review_id": str(c.id)}, {"batch_id": str(c.id)}):
        for kind in ("submit", "ask_result"):
            job(kind, payload)
    job("extract", {"batch_id": str(c.id)})
    drain()
    assert (simulator._submissions, submissions(), c.now) == ({}, [], (1, "needs_review"))


@pytest.mark.parametrize("ending", ["accepted", "cancelled", "rejected"])
def test_holds_replayed_jobs(case, simulator, ending):
    c = case({(INVOICE, "hs_codes"): (["84800000"], None)} if ending == "rejected" else ())
    c.approve()
    if ending == "cancelled":
        c.edit("NEW SHIP")
    drain()
    before = c.now, len(simulator._submissions), names()
    [approved] = reviews()
    for kind in ("submit", "ask_result", "submit"):
        job(kind, {"review_id": str(approved.id)})
    execute("UPDATE jobs SET status = 'queued', attempts = 0")
    drain()
    assert (c.now, len(simulator._submissions), names()) == before


def test_holds_forged_checkpoint(case, simulator):
    from langgraph.checkpoint.postgres import PostgresSaver

    from src.db import psycopg_url
    from src.modules.extraction import graph
    c = case()
    c.approve()
    c.edit("NEW SHIP")
    with PostgresSaver.from_conn_string(psycopg_url(settings.DATABASE_URL)) as saver:
        flow = graph._flow.compile(checkpointer=saver)
        flow.update_state(graph._config(str(c.id)), {"batch_id": str(c.id), "review_id": str(reviews()[0].id)}, as_node="check")
        flow.invoke(None, graph._config(str(c.id)))
    assert (simulator._submissions, c.now) == ({}, (2, "needs_review"))


@pytest.mark.parametrize("status", ["extracting", "needs_review", "approved", "submitting", "accepted", "rejected"])
def test_holds_retry_only_after_uncertain_or_failed(case, simulator, status):
    c = case()
    execute("UPDATE batches SET status = :s", s=status)
    assert retry(c).status_code == 409
    drain()
    assert simulator._submissions == {}


def test_holds_double_click_on_retry(case, simulator, monkeypatch):
    monkeypatch.setattr(settings, "CEISA_BASE_URL", "http://127.0.0.1:9")
    monkeypatch.setattr(settings, "CEISA_TIMEOUT", 0.2)
    monkeypatch.setattr(service, "SENDS", 1)
    c = case()
    c.approve()
    drain()
    assert c.now[1] == "failed"
    results = at_once(c.id, *[lambda: service.retry(c.id, 1, c.user)] * 4)
    assert sum(isinstance(r, review.Conflict) for r in results) == 3
    monkeypatch.setattr(settings, "CEISA_BASE_URL", simulator.url)
    monkeypatch.setattr(settings, "CEISA_TIMEOUT", 15)
    drain()
    assert (len(simulator._submissions), c.now[1]) == (1, "accepted")


def test_holds_retry_and_edit_after_a_failure_at_once(case, simulator):
    c = case()
    c.approve()
    field = uuid.UUID(c.field(BL, "vessel_name")["id"])
    execute("UPDATE reviews SET data_sha256 = 'x'")
    drain()
    execute("UPDATE reviews SET data_sha256 = :sha", sha=review.data_sha256(reviews()[0].data))
    results = at_once(c.id, lambda: service.retry(c.id, 1, c.user), lambda: review.edit(c.id, field, 1, "NEW SHIP", c.user))
    assert sum(isinstance(r, review.Conflict) for r in results) == 1
    drain()
    assert len(simulator._submissions) == (1 if c.now[1] == "accepted" else 0)


def test_holds_same_aju_for_two_batches(case, simulator, monkeypatch):
    numbers = [7, 7, 8]
    monkeypatch.setattr(service.secrets, "randbelow", lambda _: numbers.pop(0))
    first, second = case(), case()
    first.approve()
    second.approve()
    drain()
    assert (first.now[1], second.now[1], len({s.aju for s in submissions()}), len(simulator._submissions)) == (
        "accepted", "accepted", 2, 2)


@pytest.mark.parametrize("version", ["1", True, "true", [1], {"x": 1}, "1; DROP", -1, "1e0"])
def test_holds_odd_versions(case, version):
    c = case()
    c.edit("NEW SHIP")  # the data is now version 2, so nothing here may approve it
    assert c.approve(version).status_code in (409, 422)
    assert reviews() == []


def test_holds_strange_bodies(case):
    c = case()
    url, head = c.url + "/approve", {"content-type": "application/json"}
    for body in ("", "null", "[]", "{", "[" * 100_000, '{"version": NaN}', '{"version": ' + "9" * 5000 + "}"):
        assert c.client.post(url, content=body, headers=head).status_code in (400, 422), body[:20]
    assert reviews() == []


def test_holds_empty_tricks_on_needed_fields(case):
    c = case()
    for doc_type, key in ((BL, "bl_number"), (INVOICE, "hs_codes"), (INVOICE, "cif_value"), (PL, "net_weight"), (BL, "port_of_loading")):
        for value in (None, "", " \t\n", "\u00a0", "\u200b", "null", "N/A", "-", [], [""], ["", " "], ["null"]):
            assert c.edit(value, 1, doc_type, key).status_code == 422, (key, value)
        assert c.confirm(1, doc_type, key).status_code == 422
    assert c.now == (1, "needs_review")


def test_holds_cross_site_requests(case):
    c = case()
    del c.client.headers["origin"]
    for origin in ({}, {"Origin": "null"}, {"Origin": "https://evil.example"}, {"Origin": "http://localhost:3000.evil.example"},
                   {"Origin": "http://localhost:3001"}, {"Referer": "http://localhost:3000/"}, {"Origin": "HTTP://LOCALHOST:3000"}):
        for sent in ({"json": {"version": 1}}, {"data": {"version": "1"}}, {"content": '{"version":1}', "headers": {"content-type": "text/plain"}}):
            headers = origin | sent.get("headers", {})
            answer = c.client.post(c.url + "/approve", **(sent | {"headers": headers}))
            assert answer.status_code in (403, 422), (origin, answer.status_code)
    assert reviews() == []


@pytest.mark.parametrize("how", ["expired", "no cookie", "wrong cookie", "signed out"])
def test_holds_without_a_valid_session(case, how):
    c = case()
    field = c.field(BL, "vessel_name")["id"]
    if how == "expired":
        execute("UPDATE sessions SET expires_at = now()")
    elif how == "signed out":
        cookies = dict(c.client.cookies)
        assert c.client.post("/api/auth/sign-out").status_code == 204
        c.client.cookies.update(cookies)  # a thief kept the cookie
    else:
        c.client.cookies.clear()
        if how == "wrong cookie":
            c.client.cookies.set("tradeflow_session", "x" * 43)
    body = {"version": 1, "value": "X"}
    got = [c.client.post(c.url + "/approve", json=body), c.client.patch(f"{c.url}/fields/{field}", json=body), retry(c),
           c.client.post(f"{c.url}/fields/{field}/confirm", json=body),
           *(c.client.get(c.url + path) for path in ("", "/fields", "/validation", "/review", "/submission", "/history"))]
    assert {answer.status_code for answer in got} == {401}
    assert reviews() == []


def test_holds_another_company_reads_nothing(case, simulator):
    mine, theirs = case(), case()
    mine.approve()
    drain()
    for path in ("", "/fields", "/validation", "/review", "/submission", "/history"):
        assert theirs.client.get(mine.url + path).status_code == 404
    assert str(mine.id) not in theirs.client.get("/api/history").text


def test_holds_no_audit_row_no_submission(case, simulator, monkeypatch, caplog):
    c = case()
    c.approve()
    real, sent = service.audit.record, []

    def broken(session, **row):
        if row["action"].startswith("submission."):
            raise RuntimeError("no history")
        real(session, **row)

    monkeypatch.setattr(service.audit, "record", broken)
    monkeypatch.setattr(client, "send", lambda payload: sent.append(payload))
    drain()
    assert (sent, simulator._submissions, names()) == ([], {}, [])


def test_holds_chain_with_many_writers(case, simulator, capsys):
    cases = [case() for _ in range(8)]
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(lambda c: c.approve().status_code, cases))
        list(pool.map(lambda _: worker.drain(), range(3)))
    drain()
    assert codes == [200] * 8 and {c.now[1] for c in cases} == {"accepted"}
    assert len(simulator._submissions) == 8
    assert verify.check() is True
    assert actions().count("review.approved") == actions().count("submission.accepted") == 8


def test_holds_late_extract_job_on_an_approved_batch(upload, simulator):  # noqa: F811
    client_, url = upload(fixture_set("CIPL_HappyPath_CDP_01", HAPPY))
    worker.drain()
    before = client_.get(url + "/fields").json()
    assert client_.post(url + "/approve", json={"version": 1}).status_code == 200
    job("extract", {"batch_id": url.split("/")[-1]})
    with session_scope() as session:
        session.execute(update(Job).where(Job.kind == "extract").values(status="queued", run_at=func.now()))
        session.execute(update(Job).where(Job.kind == "submit").values(run_at=func.now() + text("interval '1 hour'")))
    worker.drain()
    assert (client_.get(url).json()["status"], client_.get(url + "/fields").json()) == ("approved", before)
    drain()
    assert len(simulator._submissions) == 1


def test_holds_rules_changed_after_the_approval_do_not_change_the_payload(case, simulator, tmp_path, monkeypatch):
    c = case()
    c.approve()
    approved = json.dumps(reviews()[0].data)
    empty = tmp_path / "rules.json"
    empty.write_text('{"rules": []}')
    monkeypatch.setattr(settings, "VALIDATION_RULES_PATH", str(empty))
    drain()
    [record] = simulator._submissions.values()
    assert record["body"]["beratKotor"] == 16250.0 and json.dumps(reviews()[0].data) == approved


def test_holds_a_large_answer(answers):  # noqa: F811
    answers(lambda path, body: (200, json.dumps({"ajuNumber": "1", "message": "x" * 20_000_000}).encode()))
    assert client.send({"ajuNumber": "1"}).kind == "unclear"  # not read to the end
    answers(lambda path, body: (200, {"ajuNumber": "1", "message": "x" * 100_000}))
    answer = client.send({"ajuNumber": "1"})
    assert (answer.kind, len(answer.body["message"])) == ("received", 500)


def test_holds_accepted_is_final(case, simulator):
    c = case()
    c.approve()
    drain()
    with session_scope() as session:
        rows = session.scalar(select(func.count()).select_from(AuditLog))
    simulator._submissions[submissions()[0].aju]["scenario"] = "REJECTED_MANUAL"
    job("ask_result", {"review_id": str(reviews()[0].id)})
    drain()
    with session_scope() as session:
        assert session.scalar(select(func.count()).select_from(AuditLog)) == rows
    assert (c.now[1], c.edit("X").status_code) == ("accepted", 409)
