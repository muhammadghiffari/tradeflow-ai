"""Approve -> worker -> the real simulator over HTTP. Whatever breaks on the way, customs gets one declaration."""

import threading
import uuid
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import func, select, text, update

from src import worker
from src.config import settings
from src.db import session_scope
from src.modules.audit.service import AuditLog
from src.modules.declaration import client, service
from src.modules.declaration.service import Submission
from src.modules.extraction import graph
from src.modules.intake import service as intake
from src.modules.jobs import MAX_ATTEMPTS, Job
from src.modules.review import service as review

from ..cases import BL, INVOICE, PL, actions, at_once, execute, reviews
from ..extraction.fake_server import fake_server


def drain():
    """Until nothing is left to do, without the pause after a crash."""
    while True:
        execute("UPDATE jobs SET run_at = now(), locked_until = CASE WHEN status = 'running' THEN now() END "
                "WHERE status IN ('queued', 'running')")
        if not worker.drain():
            return


def submissions():
    with session_scope() as session:
        return session.scalars(select(Submission).order_by(Submission.created_at)).all()


def history(prefix="submission."):
    with session_scope() as session:
        rows = session.scalars(select(AuditLog).where(AuditLog.action.startswith(prefix)).order_by(AuditLog.id))
        return [(row.action.removeprefix(prefix), row.after) for row in rows]


def names():
    return [name for name, _ in history()]


def shown(c):
    return c.client.get(c.url + "/submission").json()


def customs(reply, monkeypatch):
    """A customs system that gives strange answers."""
    context = fake_server(reply)
    server = context.__enter__()
    monkeypatch.setattr(settings, "CEISA_BASE_URL", server.url)
    return SimpleNamespace(stop=lambda: context.__exit__(None, None, None), server=server)


@pytest.fixture
def answers(simulator, monkeypatch):
    """answers(reply) puts reply(path, body) in the place of the simulator."""
    started = []

    def start(reply):
        started.append(customs(reply, monkeypatch))
        return started[-1].server

    yield start
    for one in started:
        one.stop()


# --- the normal way ---

def test_customs_receives_what_was_approved(case, simulator):
    c = case()
    c.approve()
    drain()

    [record] = simulator._submissions.values()
    body = record["body"]
    assert (body["nomorBl"], body["beratKotor"], body["nilaiCif"]) == ("MAEU-CT-08842", 16250.0, 155450.0)
    [row] = submissions()
    assert (row.payload, row.aju, row.review_id, row.status) == (body, body["ajuNumber"], reviews()[0].id, "accepted")
    assert c.now == (1, "accepted")
    assert names() == ["attempt", "received", "accepted"]
    answer = shown(c)
    assert (answer["aju"], answer["status"], answer["version"], answer["reason"]) == (row.aju, "accepted", 1, None)
    assert answer["reference"] == f"PIB-{row.aju}-ACCEPTED"


def test_the_path_of_the_request(case, answers):
    server = answers(lambda path, body: (200, {"ajuNumber": body["ajuNumber"]}) if body else
                     (200, {"ajuNumber": path.split("/")[-1], "status": "ACCEPTED"}))
    c = case()
    c.approve()
    drain()
    [row] = submissions()
    assert [path for path, *_ in server.requests] == ["/openapi/document", f"/openapi/document/status/{row.aju}"]
    assert c.now[1] == "accepted"


def test_the_graph_ends_after_the_submission_and_again_for_the_next_version(case, simulator):
    from langgraph.checkpoint.postgres import PostgresSaver

    from src.db import psycopg_url
    c = case({(INVOICE, "hs_codes"): (["84800000"], None)})
    c.approve()
    drain()
    c.edit("84807900", 1, INVOICE, "hs_codes")
    c.approve(2)
    drain()
    with PostgresSaver.from_conn_string(psycopg_url(settings.DATABASE_URL)) as saver:
        with session_scope() as session:
            threads = [f"{job.id}:1" for job in session.scalars(
                select(Job).where(Job.kind == "submit").order_by(Job.created_at))]
        states = [graph._flow.compile(checkpointer=saver).get_state(graph._config(thread)) for thread in threads]
    assert [(state.next, state.values["review_id"]) for state in states] == [((), str(r.id)) for r in reviews()]


def test_no_transaction_is_open_while_customs_answers(case, answers):
    seen = []

    def reply(path, body):
        with session_scope() as session:
            seen.append(session.scalar(text(
                "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                "AND pid <> pg_backend_pid() AND xact_start IS NOT NULL")))
        return 200, {"ajuNumber": body["ajuNumber"] if body else path.split("/")[-1], "status": "ACCEPTED"}

    answers(reply)
    case().approve()
    drain()
    assert seen == [0, 0]


# --- exactly the approved version ---

def test_two_submit_calls_give_one_record(case, simulator):
    c = case()
    c.approve()
    [approved] = reviews()
    service.submit(approved.id)
    service.submit(approved.id)
    drain()
    service.submit(approved.id)
    assert (len(simulator._submissions), len(submissions()), names().count("attempt")) == (1, 1, 1)


def test_an_approval_that_was_cancelled_is_not_sent(case, simulator):
    c = case()
    c.approve()
    c.edit("NEW SHIP")
    drain()
    assert (simulator._submissions, submissions(), names(), c.now) == ({}, [], [], (2, "needs_review"))


def test_a_cancelled_approval_does_not_take_the_new_one_with_it(case, simulator):
    """The job of the old approval runs when the new approval is already there."""
    c = case()
    c.approve()
    c.edit("NEW SHIP")
    c.approve(2)
    drain()
    [record] = simulator._submissions.values()
    assert record["body"]["namaKapal"] == "NEW SHIP"
    assert ([row.review_id for row in submissions()], c.now) == ([reviews()[1].id], (2, "accepted"))


def test_a_new_approval_just_before_the_lock_does_not_send_the_old_one(case, simulator, monkeypatch):
    c = case()
    c.approve()
    real = intake.lock_batch

    def late(session, batch_id):
        monkeypatch.setattr(intake, "lock_batch", real)
        assert (c.edit("NEW SHIP").status_code, c.approve(2).status_code) == (200, 200)
        return real(session, batch_id)

    monkeypatch.setattr(intake, "lock_batch", late)
    service.submit(reviews()[0].id)
    assert (simulator._submissions, submissions(), c.now) == ({}, [], (2, "approved"))


def test_the_simulator_keeps_the_first_declaration_of_a_number(simulator):
    from src.modules.declaration.payload import build

    from .test_payload import AJU, data

    body = build(data(), AJU)
    first, second, conflict = (httpx.post(simulator.url + "/openapi/document", trust_env=False,
                                          json=body | {"nomorBl": number}) for number in ("A", "A", "B"))
    assert first.json()["submissionId"] == second.json()["submissionId"]
    assert conflict.status_code == 409
    assert [record["nomorBl"] for record in simulator._submissions.values()] == ["A"]


def test_nothing_changes_once_the_submission_has_started(case, simulator, monkeypatch):
    c = case()
    c.approve()
    real, refused = client.send, []

    def send(payload):
        refused.extend([c.edit("NEW SHIP").status_code, c.approve().status_code])
        return real(payload)

    monkeypatch.setattr(client, "send", send)
    drain()
    assert (refused, c.now) == ([409, 409], (1, "accepted"))


@pytest.mark.parametrize("edit_first", [True, False])
def test_an_edit_and_the_submission_at_the_same_moment(case, simulator, edit_first):
    c = case()
    c.approve()
    field, approved = uuid.UUID(c.field(BL, "vessel_name")["id"]), reviews()[0].id
    calls = [lambda: review.edit(c.id, field, 1, "NEW SHIP", c.user), lambda: service.submit(approved)]
    edited = (at_once(c.id, *calls) if edit_first else at_once(c.id, *calls[::-1])[::-1])[0]
    drain()
    if isinstance(edited, review.Conflict):
        [record] = simulator._submissions.values()
        assert (record["body"]["namaKapal"], c.now) == ("MAERSK NINGBO", (1, "accepted"))
    else:
        assert (simulator._submissions, submissions(), c.now) == ({}, [], (2, "needs_review"))


def test_fields_changed_in_the_database_after_the_approval_are_not_sent(case, simulator):
    c = case()
    c.approve()
    execute("UPDATE fields SET value = '\"TAMPERED\"'")
    drain()
    [record] = simulator._submissions.values()
    assert "TAMPERED" not in str(record["body"])
    assert record["body"]["nomorBl"] == "MAEU-CT-08842"


def test_approved_data_that_was_changed_is_refused(case, simulator):
    c = case()
    c.approve()
    execute("UPDATE reviews SET data = jsonb_set(data, '{invoice,cif_value}', '\"1.00\"')")
    drain()
    [row] = submissions()
    assert (simulator._submissions, row.status, row.payload, c.now) == ({}, "failed", None, (1, "failed"))
    assert "changed after the approval" in shown(c)["reason"]
    assert names() == ["failed"]


def test_a_missing_required_value_stops_the_submission_with_the_reason(case, simulator, monkeypatch):
    monkeypatch.setattr(review, "approved_in_history", lambda *_: True)  # that check would stop it earlier
    c = case()
    c.approve()
    data = reviews()[0].data
    data[BL]["bl_number"] = None
    execute("UPDATE reviews SET data = jsonb_set(data, '{bill_of_lading,bl_number}', 'null'), data_sha256 = :sha",
            sha=review.data_sha256(data))
    drain()
    assert (simulator._submissions, c.now) == ({}, (1, "failed"))
    assert "bl number" in shown(c)["reason"]


# --- customs says no ---

def test_a_rejection_shows_the_reason_and_leads_to_a_new_version_with_a_new_number(case, simulator):
    c = case({(INVOICE, "hs_codes"): (["84800000"], None)})  # the simulator refuses codes with 0000
    c.approve()
    drain()
    assert c.now == (1, "rejected")
    first = shown(c)
    assert first["status"] == "rejected"
    assert "Kode HS tidak valid" in first["reason"] and "E_PIB_001" in first["reason"]
    assert history()[-1][0] == "rejected" and "Kode HS tidak valid" in history()[-1][1]["reason"]
    assert c.approve().status_code == 409
    assert c.client.post(c.url + "/submission/retry", json={"version": 1}).status_code == 409

    assert c.edit("84807900", 1, INVOICE, "hs_codes").status_code == 200
    assert c.approve(2).status_code == 200
    drain()

    assert c.now == (2, "accepted")
    old, new = submissions()
    assert (old.status, old.aju, new.status) == ("rejected", first["aju"], "accepted")
    assert old.aju != new.aju and list(simulator._submissions) == [new.aju]
    assert old.payload["barang"][0]["posTarif"] == "84800000"
    assert (shown(c)["aju"], shown(c)["version"]) == (new.aju, 2)


def test_a_later_rejection_goes_to_the_person(case, simulator, monkeypatch):
    monkeypatch.setattr(simulator, "detect_scenario", lambda body: "REJECTED_MANUAL")
    c = case()
    c.approve()
    drain()
    assert (c.now[1], submissions()[0].status) == ("rejected", "rejected")
    assert "E_HS_007" in shown(c)["reason"]


def test_a_slow_check_is_asked_again_until_there_is_a_result(case, simulator, monkeypatch):
    monkeypatch.setattr(simulator, "detect_scenario", lambda body: "PENDING_LONG")
    c = case()
    c.approve()
    drain()
    [record] = simulator._submissions.values()
    assert (record["pollCount"], c.now[1], names()) == (4, "accepted", ["attempt", "received", "accepted"])


# --- no answer, or a strange one ---

def test_two_gateway_timeouts_and_then_success(case, simulator):
    number = "TIMEOUT-08842"
    c = case({(BL, "bl_number"): (number, None), (PL, "bl_number"): (number, None)})
    c.approve()
    drain()
    assert (c.now[1], len(simulator._submissions), len(submissions())) == ("accepted", 1, 1)
    assert names() == ["attempt", "no_answer", "attempt", "no_answer", "attempt", "received", "accepted"]
    attempts = [after for name, after in history() if name == "attempt"]
    assert [after["attempt"] for after in attempts] == [1, 2, 3]
    assert {after["aju"] for after in attempts} == {submissions()[0].aju}


SENT = {
    "not JSON": lambda path, body: (200, b"<html>welcome</html>"),
    "a list": lambda path, body: (200, []),
    "no AJU": lambda path, body: (200, {"status": "QUEUED"}),
    "another AJU": lambda path, body: (200, {"status": "QUEUED", "ajuNumber": "050100261299999999"}),
    "AJU as a number": lambda path, body: (200, {"ajuNumber": int(body["ajuNumber"])}),
    "rejected for another AJU": lambda path, body: (422, {"status": "REJECTED", "ajuNumber": "050100261299999999"}),
    "server error": lambda path, body: (500, b"\x00\xff"),
    "gateway timeout": lambda path, body: (504, b""),
    "too many requests": lambda path, body: (429, {}),
    "redirect": lambda path, body: (307, b"", {"Location": "/somewhere/else"}),
    "see other": lambda path, body: (303, b"", {"Location": "/openapi/document/status/1"}),
}


@pytest.mark.parametrize("reply", SENT.values(), ids=SENT)
def test_only_a_clear_answer_about_our_number_counts(answers, reply):
    server = answers(reply)
    assert client.send({"ajuNumber": "050100261200000001"}).kind == "unclear"
    assert [path for path, *_ in server.requests] == ["/openapi/document"]  # a redirect is not followed


def test_an_unclear_answer_is_told_as_unclear_and_can_be_tried_again(case, answers, simulator, monkeypatch):
    server = answers(SENT["another AJU"])
    c = case()
    c.approve()
    drain()

    assert [path for path, *_ in server.requests] == ["/openapi/document"] * service.SENDS
    assert c.now == (1, "uncertain")
    [row] = submissions()
    assert row.status == "uncertain"
    assert "not known" in shown(c)["reason"]
    assert names() == ["attempt", "no_answer"] * service.SENDS + ["uncertain"]
    assert c.edit("NEW SHIP").status_code == 409  # customs may have it: a second declaration must not be possible
    assert c.approve().status_code == 409

    monkeypatch.setattr(settings, "CEISA_BASE_URL", simulator.url)
    assert c.client.post(c.url + "/submission/retry", json={"version": 1}).status_code == 204
    assert c.now[1] == "submitting"
    drain()
    assert (c.now, [r.aju for r in submissions()], list(simulator._submissions)) == ((1, "accepted"), [row.aju], [row.aju])


def test_customs_took_it_but_the_answer_got_lost(case, simulator, monkeypatch):
    c = case()
    c.approve()
    real, sent = client._call, []

    def lost(method, path, payload=None):
        answer = real(method, path, payload)
        sent.append(method)
        if len(sent) == 1:
            raise httpx.ReadTimeout("no answer")
        return answer

    monkeypatch.setattr(client, "_call", lost)
    drain()
    assert (sent[:2], len(simulator._submissions), c.now[1]) == (["POST", "POST"], 1, "accepted")
    assert names() == ["attempt", "no_answer", "attempt", "received", "accepted"]


def test_a_real_timeout_is_unclear(case, answers, monkeypatch):
    release = threading.Event()
    monkeypatch.setattr(settings, "CEISA_TIMEOUT", 0.1)
    monkeypatch.setattr(service, "SENDS", 1)
    answers(lambda path, body: (release.wait(10), (200, {}))[1])
    c = case()
    c.approve()
    drain()
    release.set()
    assert (c.now[1], submissions()[0].status) == ("uncertain", "uncertain")


def test_customs_that_cannot_be_reached_got_nothing(case, simulator, monkeypatch):
    monkeypatch.setattr(service, "SENDS", 2)
    monkeypatch.setattr(settings, "CEISA_TIMEOUT", 0.3)
    monkeypatch.setattr(settings, "CEISA_BASE_URL", "http://127.0.0.1:9")
    c = case()
    c.approve()
    drain()
    assert (c.now, submissions()[0].status) == ((1, "failed"), "failed")
    assert "Nothing was sent" in shown(c)["reason"]

    monkeypatch.setattr(settings, "CEISA_BASE_URL", simulator.url)
    assert c.client.post(c.url + "/submission/retry", json={"version": 1}).status_code == 204
    drain()
    assert (c.now[1], len(submissions()), len(simulator._submissions)) == ("accepted", 1, 1)


def test_unreachable_after_an_unclear_answer_stays_unclear(case, simulator, monkeypatch):
    c = case()
    c.approve()
    answers = [httpx.ReadTimeout("slow")]
    monkeypatch.setattr(client, "_call", lambda *_: (_ for _ in ()).throw(answers.pop() if answers else httpx.ConnectError("x")))
    drain()
    assert c.now[1] == "uncertain"


@pytest.mark.parametrize("status", [400, 401, 403, 404, 413, 422])
def test_a_refusal_is_told_apart_from_a_rejection(answers, status):
    answers(lambda path, body: (status, {"detail": "x"}))
    assert client.send({"ajuNumber": "1"}).kind == "refused"


def test_a_refusal_without_a_customs_reason(case, answers):
    server = answers(lambda path, body: (403, {"detail": "secret-token"}))
    c = case()
    c.approve()
    drain()
    assert (len(server.requests), c.now[1]) == (1, "failed")  # asking the same again does not help
    assert "403" in shown(c)["reason"] and "secret-token" not in shown(c)["reason"]
    assert c.edit("NEW SHIP").status_code == 200


def test_a_refusal_after_an_unclear_answer_stays_unclear(case, answers):
    """The first one may have been taken; a gateway that says 403 now does not know."""
    replies = [(503, {}), *[(403, {})] * 10]
    answers(lambda path, body: replies.pop(0))
    c = case()
    c.approve()
    drain()
    assert c.now[1] == "uncertain"


def polled(reply):
    return lambda path, body: (200, {"ajuNumber": body["ajuNumber"], "status": "QUEUED"}) if body else reply(path.split("/")[-1])


POLLS = {
    "never ready": lambda aju: (200, {"ajuNumber": aju, "status": "PROCESSING"}),
    "not JSON": lambda aju: (200, b"{"),
    "another AJU": lambda aju: (200, {"ajuNumber": "1", "status": "ACCEPTED"}),
    "no AJU": lambda aju: (200, {"status": "REJECTED"}),
    "strange status": lambda aju: (200, {"ajuNumber": aju, "status": ["ACCEPTED"]}),
    "error with a result": lambda aju: (500, {"ajuNumber": aju, "status": "ACCEPTED"}),
    "redirect": lambda aju: (302, b"", {"Location": "/x"}),
}


@pytest.mark.parametrize("name", POLLS)
def test_only_a_clear_result_about_our_number_counts(answers, name):
    answers(polled(POLLS[name]))
    assert client.ask("050100261200000001").kind == ("waiting" if name in ("never ready", "strange status") else "unclear")


def test_asking_for_the_result_ends_in_a_state_that_a_person_can_retry(case, answers, monkeypatch):
    monkeypatch.setattr(service, "POLLS", 3)
    server = answers(polled(POLLS["never ready"]))
    c = case()
    c.approve()
    drain()
    assert [body is None for _, body, _ in server.requests] == [False, True, True, True]
    assert (c.now, submissions()[0].status) == ((1, "uncertain"), "received")
    assert "Customs has the declaration" in shown(c)["reason"]
    assert c.edit("NEW SHIP").status_code == 409
    assert names() == ["attempt", "received", "uncertain"]

    later = answers(polled(lambda aju: (200, {"ajuNumber": aju, "status": "ACCEPTED", "ceiSaReference": "R1"})))
    assert c.client.post(c.url + "/submission/retry", json={"version": 1}).status_code == 204
    drain()
    assert (c.now[1], [body for _, body, _ in later.requests]) == ("accepted", [None])  # asked, not sent again


def test_customs_that_forgot_the_declaration_gets_the_same_one_again(case, simulator, monkeypatch):
    c = case()
    c.approve()
    real = client.send

    def forget(payload):
        answer = real(payload)
        simulator._submissions.clear()  # the simulator was restarted
        return answer

    monkeypatch.setattr(client, "send", forget)
    drain()
    assert (c.now[1], submissions()[0].status) == ("uncertain", "uncertain")
    assert "does not know" in shown(c)["reason"]
    monkeypatch.setattr(client, "send", real)
    c.client.post(c.url + "/submission/retry", json={"version": 1})
    drain()
    assert (c.now[1], list(simulator._submissions)) == ("accepted", [submissions()[0].aju])


def test_strange_text_from_customs_is_stored_safely(case, answers):
    answers(lambda path, body: (422, {"status": "REJECTED", "errorCode": 7, "errorMessage": "a\x00b\ud800" + "c" * 9000}))
    c = case()
    c.approve()
    drain()
    assert c.now[1] == "rejected"
    assert shown(c)["reason"].startswith("ab?c") and len(shown(c)["reason"]) < 1000


# --- a crash between any two steps ---

class Killed(BaseException):
    """The process is gone: no handler, no cleanup."""


def before(function):
    def call(*args):
        raise Killed
    return call


def after(function):
    def call(*args):
        function(*args)
        raise Killed
    return call


@pytest.mark.parametrize("module,name,how", [
    (service, "submit", before), (client, "send", before), (client, "send", after), (service, "_save", after),
    (service, "ask_result", before), (client, "ask", before), (client, "ask", after), (service, "ask_result", after),
    (worker, "finish", before), (worker, "finish", after)])
def test_a_worker_that_is_killed_twice_never_makes_a_second_declaration(case, simulator, monkeypatch, module, name, how):
    c = case()
    c.approve()
    real = getattr(module, name)
    if module is service and name in ("submit", "ask_result"):  # the registry and the graph keep the function itself
        monkeypatch.setitem(worker.HANDLERS, "ask_result", lambda *args: service.ask_result(*args))
    for _ in range(2):
        monkeypatch.setattr(module, name, how(real))
        with pytest.raises(Killed):
            drain()
        monkeypatch.setattr(module, name, real)
    drain()
    assert c.now == (1, "accepted")
    assert (len(simulator._submissions), len(submissions())) == (1, 1)
    assert names()[-1] == "accepted" and names().count("accepted") == names().count("received") == 1
    with session_scope() as session:
        assert set(session.scalars(select(Job.status))) == {"done"}


def test_two_workers_with_the_same_job(case, simulator, monkeypatch):
    """Worker A waits for customs so long that its lease ends. B does everything. Then A gets its answer."""
    c = case()
    c.approve()
    real, waiting, go = client.send, threading.Event(), threading.Event()

    def slow(payload):
        monkeypatch.setattr(client, "send", real)
        answer = real(payload)
        waiting.set()
        go.wait(20)
        return answer

    monkeypatch.setattr(client, "send", slow)
    a = threading.Thread(target=worker.drain)
    a.start()
    assert waiting.wait(20)
    drain()
    assert c.now[1] == "accepted"
    before_a_ends = actions()
    go.set()
    a.join(20)
    assert (actions(), c.now[1]) == (before_a_ends, "accepted")
    assert (len(simulator._submissions), len(submissions())) == (1, 1)


def test_a_late_answer_does_not_undo_what_another_worker_learned(case, simulator, monkeypatch):
    c = case()
    c.approve()
    [approved], real = reviews(), client.send

    def slow(payload):
        monkeypatch.setattr(client, "send", real)
        service.submit(approved.id)  # the other worker, meanwhile
        return client.Answer("unreached", "Customs could not be reached.")

    monkeypatch.setattr(client, "send", slow)
    service.submit(approved.id)
    assert (submissions()[0].status, names()) == ("received", ["attempt", "attempt", "received"])


@pytest.mark.parametrize("kind,broken,status", [("submit", "build", "failed"), ("ask_result", "ask", "uncertain")])
def test_an_error_in_our_own_code_ends_in_a_visible_state(case, simulator, monkeypatch, caplog, kind, broken, status):
    def bug(*_):
        raise RuntimeError("bug")

    monkeypatch.setattr(service if broken == "build" else client, broken, bug)
    c = case()
    c.approve()
    drain()
    assert c.now[1] == status
    assert "error in TradeFlow" in shown(c)["reason"]
    with session_scope() as session:
        job = session.scalars(select(Job).where(Job.kind == kind)).one()
        assert (job.status, job.attempts) == ("dead", MAX_ATTEMPTS)

    monkeypatch.undo()
    monkeypatch.setattr(settings, "CEISA_BASE_URL", simulator.url)
    monkeypatch.setattr(settings, "CEISA_POLL_SECONDS", 0)
    assert c.client.post(c.url + "/submission/retry", json={"version": 1}).status_code == 204
    drain()
    assert (c.now[1], len(simulator._submissions)) == ("accepted", 1)


# --- the pauses ---

def test_the_pauses_get_longer_and_never_keep_a_worker_busy(case, simulator, answers, monkeypatch):
    monkeypatch.setattr(settings, "CEISA_RETRY_SECONDS", 5)
    answers(lambda path, body: (503, {}))
    case().approve()
    waits = []
    while worker.drain():
        with session_scope() as session:
            waits += session.scalars(select(func.round(func.extract("epoch", Job.run_at - func.now())))
                                     .where(Job.status == "queued")).all()
            session.execute(update(Job).values(run_at=func.now()))
    assert [int(wait) for wait in waits] == [5, 10, 20, 40]


# --- who may see and do what ---

def test_retry_needs_the_right_state_and_version_and_works_once(case, simulator, monkeypatch):
    c = case()
    retry = lambda version=1: c.client.post(c.url + "/submission/retry", json={"version": version})  # noqa: E731
    assert shown(c) is None
    assert retry().status_code == 409
    c.approve()
    assert retry().status_code == 409
    execute("UPDATE reviews SET data_sha256 = 'x'")
    drain()
    assert c.now[1] == "failed"
    assert retry(2).status_code == 409
    assert (retry().status_code, retry().status_code) == (204, 409)
    with session_scope() as session:
        row = session.scalars(select(AuditLog).where(AuditLog.action == "submission.retried")).one()
        assert (row.user_id, row.actor) == (c.user.id, c.user.email)


def test_another_company_sees_nothing(case, simulator):
    mine, theirs = case(), case()
    mine.approve()
    drain()
    assert theirs.client.get(mine.url + "/submission").status_code == 404
    assert theirs.client.post(mine.url + "/submission/retry", json={"version": 1}).status_code == 404
