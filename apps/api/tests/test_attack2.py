"""The second round of the separate reviewer, on the fixes of the first. The `again` tests failed before the next fix
(docs/AUDIT.md); the `closed` tests never did."""

import asyncio
import gzip
import shutil
import threading
import tracemalloc
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx
import psycopg
import pytest
from langgraph.pregel import Pregel
from sqlalchemy import make_url, text

from src import worker
from src.config import settings
from src.db import psycopg_url, session_scope
from src.main import app
from src.migrate import APP_ROLE, MIGRATIONS, migrate
from src.modules.declaration import client, service
from src.modules.extraction import graph
from src.modules.extraction import service as extraction

from .cases import BL, PL, execute, reviews
from .declaration.test_submission import answers, drain, polled, shown, submissions  # noqa: F401
from .extraction.conftest import upload  # noqa: F401
from .extraction.test_flow import HAPPY, fixture_set
from .test_attack import retry


def second_declaration(c, answers, first_reply):  # noqa: F811
    """Customs keeps every number it is sent. Returns what it holds after the person tried to send a correction."""
    kept = []

    def reply(path, body):
        if body is None:
            return 200, {"ajuNumber": path.split("/")[-1], "status": "ACCEPTED"}
        new = body["ajuNumber"] not in kept
        if new:
            kept.append(body["ajuNumber"])
        return first_reply(body, new) if len(kept) == 1 else (200, {"ajuNumber": body["ajuNumber"], "status": "QUEUED"})

    answers(reply)
    c.approve()
    drain()
    state = c.now[1], shown(c)["reason"]
    if c.edit("NEW SHIP").status_code == 200:
        c.approve(2)
        drain()
    return kept, state


@pytest.mark.parametrize("echo", [lambda n: n.replace("-", ""), lambda n: n.lower(), lambda n: None],
                         ids=["without dashes", "lower case", "null"])
def test_again_an_accepted_send_with_another_spelling_of_the_bl_number(case, answers, echo):  # noqa: F811
    kept, state = second_declaration(case(), answers, lambda body, new: (
        200, {"ajuNumber": body["ajuNumber"], "status": "QUEUED", "nomorBl": echo(body["nomorBl"])}))
    assert len(kept) == 1, f"customs holds {len(kept)}; the first, which it took, was shown as {state}"


def test_again_a_rejection_at_the_send_that_customs_repairs(case, answers):  # noqa: F811
    kept, state = second_declaration(case(), answers, lambda body, new: (422, {
        "ajuNumber": body["ajuNumber"], "status": "REJECTED", "errorMessage": "NIB", "errorClassification": "AUTO_RECOVERABLE"}))
    assert len(kept) == 1, f"customs holds {len(kept)}; the first was shown as {state}"


def test_again_a_duplicate_answer_that_names_our_number(case, answers):  # noqa: F811
    kept, state = second_declaration(case(), answers, lambda body, new: (504, {}) if new else (422, {
        "ajuNumber": body["ajuNumber"], "status": "REJECTED", "errorMessage": "Nomor pengajuan sudah digunakan"}))
    assert len(kept) == 1, f"customs holds {len(kept)}; the first was shown as {state}"


def test_again_the_reason_of_customs_is_lost_while_waiting_for_a_repair(case, answers, monkeypatch):  # noqa: F811
    monkeypatch.setattr(service, "POLLS", 3)
    answers(polled(lambda aju: (200, {"ajuNumber": aju, "status": "REJECTED", "errorClassification": "AUTO_RECOVERABLE",
                                      "errorMessage": "NIB importir tidak ditemukan"})))
    c = case()
    c.approve()
    drain()
    assert "NIB importir" in shown(c)["reason"], f"{c.now}, edit gives {c.edit('X').status_code}, reason: {shown(c)['reason']}"


def test_again_a_retry_is_lost_when_the_first_worker_ends_late(case, simulator, monkeypatch):
    """Worker A saved its result but not yet its checkpoint. The person tries again; worker B takes that job."""
    monkeypatch.setattr(service, "SENDS", 1)
    monkeypatch.setattr(settings, "CEISA_BASE_URL", "http://127.0.0.1:9")
    monkeypatch.setattr(settings, "CEISA_TIMEOUT", 0.3)
    c = case()
    c.approve()
    real_submit, real_update = service.submit, Pregel.update_state
    saved, go, a_done = threading.Event(), threading.Event(), threading.Event()

    def submit(review_id):
        real_submit(review_id)
        saved.set()
        assert go.wait(10)

    def update_state(self, *args, **kwargs):
        answer = real_update(self, *args, **kwargs)
        go.set()
        assert a_done.wait(10)
        return answer

    def worker_a():
        worker.drain()
        a_done.set()

    monkeypatch.setattr(graph.declaration, "submit", submit)
    a = threading.Thread(target=worker_a)
    a.start()
    assert saved.wait(10)
    monkeypatch.setattr(graph.declaration, "submit", real_submit)
    monkeypatch.setattr(settings, "CEISA_BASE_URL", simulator.url)
    monkeypatch.setattr(settings, "CEISA_TIMEOUT", 15)
    assert (c.now[1], retry(c).status_code) == ("failed", 204)
    monkeypatch.setattr(Pregel, "update_state", update_state)
    worker._work("B")
    a.join(15)
    monkeypatch.setattr(Pregel, "update_state", real_update)
    drain()
    assert (c.now[1], len(simulator._submissions)) == ("accepted", 1), f"retry {retry(c).status_code}, edit {c.edit('X').status_code}"


def test_again_a_small_answer_that_unpacks_to_200_mb(answers):  # noqa: F811
    packed = gzip.compress(bytes(200 * 1024 * 1024))
    answers(lambda path, body: (200, packed, {"Content-Encoding": "gzip"}))
    client._certificates()
    tracemalloc.start()
    try:
        answer = client.send({"ajuNumber": "1"})
        peak = tracemalloc.get_traced_memory()[1] // 2**20
    finally:
        tracemalloc.stop()
    assert peak < 20, f"an answer of {len(packed) // 1024} KB took {peak} MB, then: {answer.kind}"


@pytest.mark.parametrize("blank", ["\ufe0f", "\u034f", "\u17b4", "\U000e0100"])
def test_again_a_needed_value_that_nobody_can_see(case, blank):
    c = case()
    answer = c.edit(blank, 1, BL, "bl_number"), c.edit(blank, 2, PL, "bl_number")
    assert answer[0].status_code == 422, f"saved {c.field(BL, 'bl_number')['value']!r}; approve gives {c.approve(3).status_code}"


def test_again_a_cancelled_approval_is_revived_although_the_history_knows_better(case, simulator):
    """With the rights of the api role only."""
    c = case()
    c.approve()
    c.edit("NEW SHIP")
    execute("UPDATE reviews SET cancelled_at = NULL")
    execute("UPDATE batches SET status = 'approved'")
    drain()
    sent = [record["body"]["namaKapal"] for record in simulator._submissions.values()]
    assert sent == [], f"customs got {sent}; the fields say {c.field(BL, 'vessel_name')['value']!r}"


def test_again_one_odd_history_row_stops_every_approval(case):
    """The number cannot be chosen any more, but the hash can: one that a row already follows."""
    c = case()
    with session_scope() as session:
        try:
            with session.begin_nested():
                session.execute(text("INSERT INTO audit_log (company_id, actor, action, at, prev_hash, hash) "
                                     "VALUES (:company, 'x', 'x', now(), 'x', 'x')"), {"company": c.user.company_id})
        except Exception:  # noqa: S110  refused is right
            pass
    try:
        got = c.approve().status_code
    except Exception as error:
        got = type(error).__name__
    assert got == 200


# --- closed ---

@pytest.mark.parametrize("typed", ["016.250", "0,016.250", "0016,250", "00016.250", "16.2500", "16,25"])
def test_closed_no_spelling_of_a_thousandth_passes(case, typed):
    c = case()
    c.edit(typed, 1, BL, "gross_weight")
    assert c.approve(2).status_code in (409, 422) and c.approve(1).status_code in (200, 409)
    assert all(r.data[BL]["gross_weight"] in ("16250.0", "16250") for r in reviews())


def test_closed_two_workers_without_help(case, simulator):
    for _ in range(20):
        c = case()
        c.approve()
        c.edit("NEW SHIP")
        c.approve(2)
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(lambda _: worker.drain(), range(2)))
        drain()
        assert c.now == (2, "accepted")


@pytest.mark.parametrize("start", [0, 1])
@pytest.mark.parametrize("dead", [False, True])
def test_closed_the_version_seen_while_extracting_is_never_approved(upload, monkeypatch, start, dead):  # noqa: F811
    c, url = upload(fixture_set("CIPL_HappyPath_CDP_01", HAPPY))
    execute("UPDATE batches SET version = :v", v=start)  # 1: made before the fix
    if dead:
        monkeypatch.setattr(extraction, "read_pages", lambda *_: 1 / 0)
    drain()
    batch = c.get(url).json()
    assert (batch["status"], batch["version"]) == ("needs_review", start + 1)
    assert c.post(url + "/approve", json={"version": start}).status_code in (409, 422)
    assert c.post(url + "/approve", json={"version": start + 1}).status_code == (422 if dead else 200)


def test_closed_an_endless_body_on_every_path(db):
    def taken(method, path, kind):
        count, status = 0, []

        async def receive():
            nonlocal count
            count += 1
            return {"type": "http.request", "body": b" " * 65536, "more_body": count < 200}

        async def send(message):
            if message["type"] == "http.response.start":
                status.append(message["status"])

        asyncio.run(app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
                         "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "",
                         "headers": [(b"content-type", kind), (b"transfer-encoding", b"chunked")],
                         "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 1)}, receive, send))
        return count, status[0]

    batch = f"/api/batches/{uuid.uuid4()}"
    for method, path in [("POST", batch + "/approve"), ("POST", batch + "/approve/"), ("PATCH", f"{batch}/fields/{uuid.uuid4()}"),
                         ("POST", "/api/auth/sign-in"), ("POST", "/api/users"), ("POST", batch + "/submission/retry"),
                         ("POST", "/api/batches"), ("POST", "/api/batches/"), ("POST", "//api/batches"), ("PUT", "/api/batches"),
                         ("GET", "/api/batches")]:
        for kind in (b"application/json", b"multipart/form-data; boundary=x", b"application/x-www-form-urlencoded"):
            count, status = taken(method, path, kind)
            assert count <= 17 and 300 <= status < 500, (method, path, kind, count, status)


def test_closed_large_upload_still_works(upload):  # noqa: F811
    files = fixture_set("CIPL_HappyPath_CDP_01", HAPPY)
    files[BL] += b"\n%" + b"x" * 3_000_000
    c, url = upload(files)
    assert c.get(url).json()["status"] == "extracting"


def test_closed_the_last_migrations_on_a_database_with_history(make_database, tmp_path):
    owner_url = make_database()
    for path in MIGRATIONS.glob("*.sql"):
        if "_010_" not in path.name and "_011_" not in path.name:
            shutil.copy(path, tmp_path)
    app_url = psycopg_url(make_url(owner_url).set(username=APP_ROLE).render_as_string(False))
    row = "INSERT INTO audit_log ({0}company_id, actor, action, at, prev_hash, hash) VALUES ({1}%s, 'a', 'a', now(), %s, %s)"
    migrate(owner_url, tmp_path)
    with psycopg.connect(app_url, autocommit=True) as connection:
        company = connection.execute("INSERT INTO companies (name) VALUES ('PT') RETURNING id").fetchone()[0]
        connection.execute(row.format("id, ", "5, "), (company, "p1", "h1"))
    assert len(migrate(owner_url)) == 2 and migrate(owner_url) == []
    with psycopg.connect(app_url, autocommit=True) as connection:
        connection.execute(row.format("", ""), (company, "h1", "h2"))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute(row.format("id, ", "9, "), (company, "h2", "h3"))
        assert connection.execute("SELECT count(*) FROM audit_log").fetchone()[0] == 2


@pytest.mark.parametrize("error,kind", [("refused", "unreached"), ("hang", "unclear"), ("cut", "unclear")])
def test_closed_the_new_call_still_tells_unreached_from_unclear(answers, monkeypatch, error, kind):  # noqa: F811
    release = threading.Event()
    monkeypatch.setattr(settings, "CEISA_TIMEOUT", 0.5)
    if error == "refused":
        monkeypatch.setattr(settings, "CEISA_BASE_URL", "http://127.0.0.1:9")
    else:
        answers(lambda path, body: (release.wait(3), (200, b"{", {"Content-Length": "50"}))[1] if error == "hang"
                else (200, b"{", {"Transfer-Encoding": "chunked"}))
    got = client.send({"ajuNumber": "1"})
    release.set()
    assert got.kind == kind, httpx.__version__
