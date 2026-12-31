"""Upload -> worker -> review, on a real PostgreSQL with the real graph."""

import io
import json

import pymupdf
import pytest
from langgraph.checkpoint.postgres import PostgresSaver
from PIL import Image
from sqlalchemy import func, select, text, update

from src import worker
from src.config import REPO, settings
from src.db import psycopg_url, session_scope
from src.modules.audit.service import AuditLog
from src.modules.extraction import graph, service
from src.modules.extraction.schema import KEYS, to_declaration
from src.modules.jobs import MAX_ATTEMPTS, Job

from .fake_server import fake_server, ollama

SETS = REPO / "eval/integration_fixtures"
HAPPY = {"bill_of_lading": "BL_MAEU-CT-08842.pdf", "packing_list": "PL_ZSI-2026-0614.pdf", "invoice": "Invoice_ZSI-2026-0614.pdf"}
REJECTED = {"bill_of_lading": "BL_EGLV560500223104.pdf", "packing_list": "PL_GEC-2026-0311.pdf", "invoice": "Invoice_GEC-2026-0311.pdf"}


def fixture_set(folder, names):
    return {doc_type: (SETS / folder / name).read_bytes() for doc_type, name in names.items()}


def scans():
    files = {}
    for shade, doc_type in enumerate(KEYS):
        picture = io.BytesIO()
        Image.new("L", (600, 850), 200 + shade).save(picture, "PNG")
        with pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_image(page.rect, stream=picture.getvalue())
            files[doc_type] = doc.tobytes()
    return files


def run_worker(times=1):
    for _ in range(times):
        with session_scope() as session:
            session.execute(update(Job).values(run_at=func.now()))
        worker.drain()


def by_key(client, batch):
    return {(field["doc_type"], field["key"]): field for field in client.get(batch + "/fields").json()}


@pytest.mark.parametrize("folder,names,packages", [
    ("CIPL_HappyPath_CDP_01", HAPPY, ("480 CTNS", "480 CARTONS")), ("CIPL_Rejected_CDP_01", REJECTED, ("500 CTNS", "480 CARTONS"))])
def test_both_fictional_sets_pass_through_the_stub(folder, names, packages, upload):
    client, batch = upload(fixture_set(folder, names))
    assert client.get(batch + "/fields").json() == []

    run_worker()

    fields = by_key(client, batch)
    assert client.get(batch).json()["status"] == "needs_review"
    assert list(fields) == [(doc_type, key) for doc_type in sorted(KEYS) for key in KEYS[doc_type]]
    assert {(key, field["reason"]) for key, field in fields.items() if field["status"] != "ok"} == set()
    assert {field["source"] for field in fields.values()} == {"text_layer"}
    assert tuple(fields[doc_type, "total_packages"]["value"] for doc_type in ("bill_of_lading", "packing_list")) == packages
    assert fields["invoice", "cif_value"]["value"] in ("155450.00", "12500.00")
    documents = {}
    for (doc_type, key), field in fields.items():
        documents.setdefault(doc_type, {})[key] = field["value"]
    assert to_declaration(documents).total_packages == int(packages[0].split()[0])


def test_history_and_checkpoint(upload):
    _, batch = upload(fixture_set("CIPL_HappyPath_CDP_01", HAPPY))
    run_worker()

    with session_scope() as session:
        [row] = session.scalars(select(AuditLog).where(AuditLog.action == "extraction.finished"))
        assert (row.actor, str(row.batch_id), row.after["status"]) == ("worker", batch.split("/")[-1], "needs_review")
        assert row.after["fields"]["bill_of_lading"]["bl_number"] == {"value": "MAEU-CT-08842", "status": "ok", "reason": None}
        for key in ("importer_npwp", "exporter_name", "cif_value"):
            assert row.after["fields"]["invoice"][key]["value"] == "[redacted]"
        assert session.scalars(select(Job.status)).all() == ["done"]
        stored = "".join(map(str, session.execute(text(
            "SELECT checkpoint::text, metadata::text FROM checkpoints UNION ALL "
            "SELECT encode(blob, 'escape'), '' FROM checkpoint_blobs UNION ALL "
            "SELECT encode(blob, 'escape'), '' FROM checkpoint_writes"))))
    assert batch.split("/")[-1] in stored
    assert "MAEU-CT-08842" not in stored and "CAKRA" not in stored  # ids only
    with PostgresSaver.from_conn_string(psycopg_url(settings.DATABASE_URL)) as saver:
        from src.modules.extraction.graph import _flow
        state = _flow.compile(checkpointer=saver).get_state({"configurable": {"thread_id": batch.split("/")[-1]}})
    assert state.next == ("submit",)


def test_scans_without_a_vision_model_go_to_review_with_the_reason(upload, monkeypatch):
    with fake_server(ollama("{}")) as server:
        monkeypatch.setattr(settings, "EXTRACTION_PROVIDER", "ollama")
        monkeypatch.setattr(settings, "OLLAMA_BASE_URL", server.url)
        client, batch = upload(scans())
        run_worker()

    fields = by_key(client, batch)
    assert client.get(batch).json()["status"] == "needs_review"
    assert {(f["status"], f["reason"], f["value"], f["source"]) for f in fields.values()} == {
        ("needs_check", "no_text_layer", None, "image")}


def mixed_packing_list(*typed_lines):
    """Page 1 has text, page 2 is a full-page scan."""
    picture = io.BytesIO()
    Image.new("L", (600, 850), 220).save(picture, "PNG")
    with pymupdf.open() as doc:
        page = doc.new_page()
        for i, line in enumerate([*typed_lines, "FICTIONAL DOCUMENT FOR MODEL TESTING, NOT A REAL SHIPMENT OR COMPANY"]):
            page.insert_text((40, 100 + 20 * i), line, fontsize=9)
        scan = doc.new_page()
        scan.insert_image(scan.rect, stream=picture.getvalue())
        return doc.tobytes()


@pytest.mark.parametrize("vision,typed_answer,reason", [
    (True, None, "read_from_image"),  # the model read it on the scan; the same text on page 1 is another number
    (False, "480 CTNS", "page_not_read"),
])
def test_a_scanned_page_in_a_typed_document_is_never_trusted_or_forgotten(vision, typed_answer, reason, upload, monkeypatch):
    def answer(body):
        scanned = any(message.get("images") for message in body["messages"])
        return json.dumps({"total_packages": "480 CTNS" if scanned else typed_answer})

    files = fixture_set("CIPL_HappyPath_CDP_01", HAPPY) | {"packing_list": mixed_packing_list("Total Pkgs 480 CTNS")}
    with fake_server(ollama(answer)) as server:
        monkeypatch.setattr(settings, "EXTRACTION_PROVIDER", "ollama")
        monkeypatch.setattr(settings, "OLLAMA_VISION", vision)
        monkeypatch.setattr(settings, "OLLAMA_BASE_URL", server.url)
        client, batch = upload(files)
        run_worker()

    fields = by_key(client, batch)
    total = fields["packing_list", "total_packages"]
    assert (total["value"], total["status"], total["reason"]) == ("480 CTNS", "needs_check", reason)
    assert {field["status"] for (doc_type, _), field in fields.items() if doc_type == "packing_list"} == {"needs_check"}


def test_a_late_worker_does_not_move_the_flow_back(upload, monkeypatch):
    """Worker A is slow and its lease ends. B finishes and `submit` runs. Then A ends."""
    submitted = []
    monkeypatch.setattr(graph._flow.nodes["submit"].runnable, "func", lambda state: submitted.append(state))
    _, batch = upload(fixture_set("CIPL_HappyPath_CDP_01", HAPPY))
    batch_id = batch.split("/")[-1]
    config = {"configurable": {"thread_id": batch_id}}
    real, calls = service.read_batch, []

    def slow(batch_id):
        calls.append(batch_id)
        if len(calls) == 1:  # A waits here while B does everything
            with session_scope() as session:
                graph.run_to_review(session, job)
            flow.invoke(None, config, durability="sync")
        real(batch_id)

    monkeypatch.setattr(service, "read_batch", slow)
    with PostgresSaver.from_conn_string(psycopg_url(settings.DATABASE_URL)) as saver, session_scope() as session:
        flow = graph._flow.compile(checkpointer=saver)
        job = session.scalars(select(Job)).one()
        graph.run_to_review(session, job)

        assert len(calls) == 2 and len(submitted) == 1
        assert flow.get_state(config).next == ()


def test_a_provider_timeout_ends_in_review(upload, monkeypatch):
    monkeypatch.setattr(settings, "EXTRACTION_PROVIDER", "ollama")
    monkeypatch.setattr(settings, "EXTRACTION_TIMEOUT", 0.2)
    import threading
    release = threading.Event()
    with fake_server(ollama(lambda body: release.wait(10) and "{}")) as server:
        monkeypatch.setattr(settings, "OLLAMA_BASE_URL", server.url)
        client, batch = upload(fixture_set("CIPL_HappyPath_CDP_01", HAPPY))
        run_worker()
        release.set()

    assert client.get(batch).json()["status"] == "needs_review"
    assert {field["reason"] for field in by_key(client, batch).values()} == {"provider_timeout"}


def test_hostile_answers_are_stored_and_flagged(upload, monkeypatch):
    bad = json.dumps({"bl_number": "A\x00B\ud800", "total_packages": {"a": [1]}, "gross_weight": True, "vessel_name": "v" * 9000,
                      "container_numbers": [None, 5], "cif_value": 1e400, "hs_codes": ["1"] * 5000, "surprise": 1})
    with fake_server(ollama(bad)) as server:
        monkeypatch.setattr(settings, "EXTRACTION_PROVIDER", "ollama")
        monkeypatch.setattr(settings, "OLLAMA_BASE_URL", server.url)
        client, batch = upload(fixture_set("CIPL_HappyPath_CDP_01", HAPPY))
        run_worker()

    fields = by_key(client, batch)
    assert client.get(batch).json()["status"] == "needs_review"
    assert {field["status"] for field in fields.values()} == {"needs_check"}
    assert len(fields["bill_of_lading", "vessel_name"]["raw"]) == 2000
    assert "surprise" not in {key for _, key in fields}


def test_a_crash_after_reading_does_not_ask_the_model_again_or_double_the_fields(upload, monkeypatch):
    client, batch = upload(fixture_set("CIPL_HappyPath_CDP_01", HAPPY))
    asked, real, check = [], service.provider_for, service.check_extraction
    monkeypatch.setattr(service, "provider_for", lambda *args: asked.append(args) or real(*args))

    def crash(*_):
        raise RuntimeError("power cut")

    monkeypatch.setattr(service, "check_extraction", crash)
    run_worker()
    assert client.get(batch).json()["status"] == "extracting"
    assert client.get(batch + "/fields").json() == []  # not checked yet, so not shown

    monkeypatch.setattr(service, "check_extraction", check)
    run_worker()

    assert client.get(batch).json()["status"] == "needs_review"
    assert (len(asked), len(client.get(batch + "/fields").json())) == (3, sum(map(len, KEYS.values())))


def test_a_crash_between_two_documents_keeps_the_answers_that_are_there(upload, monkeypatch):
    client, batch = upload(fixture_set("CIPL_HappyPath_CDP_01", HAPPY))
    asked, real = [], service.provider_for

    def crash_once(doc_type, sha256):
        asked.append(doc_type)
        if asked == ["bill_of_lading", "invoice"]:
            raise RuntimeError("power cut")
        return real(doc_type, sha256)

    monkeypatch.setattr(service, "provider_for", crash_once)
    run_worker(2)

    assert asked == ["bill_of_lading", "invoice", "invoice", "packing_list"]
    assert client.get(batch).json()["status"] == "needs_review"


def test_a_late_second_run_does_not_touch_what_a_person_edited(upload, owner):
    client, batch = upload(fixture_set("CIPL_HappyPath_CDP_01", HAPPY))
    run_worker()
    with session_scope() as session:
        session.execute(text("UPDATE fields SET value = '\"EDITED\"', status = 'edited' WHERE key = 'vessel_name'"))
        session.execute(update(Job).values(status="queued"))
    owner.execute("DELETE FROM checkpoints")  # as if the graph never noted its steps

    run_worker()

    assert by_key(client, batch)["bill_of_lading", "vessel_name"]["value"] == "EDITED"
    with session_scope() as session:
        assert session.scalar(select(func.count()).where(AuditLog.action == "extraction.finished")) == 1


def test_a_job_that_keeps_failing_gives_the_batch_to_a_person(upload, storage):
    client, batch = upload(fixture_set("CIPL_HappyPath_CDP_01", HAPPY))
    for file in storage.iterdir():
        file.unlink()

    run_worker(MAX_ATTEMPTS)

    fields = by_key(client, batch)
    assert client.get(batch).json()["status"] == "needs_review"
    assert len(fields) == sum(map(len, KEYS.values()))
    assert {(f["value"], f["status"], f["reason"]) for f in fields.values()} == {(None, "needs_check", "extraction_failed")}
    with session_scope() as session:
        assert session.scalar(select(func.count()).where(AuditLog.action == "extraction.failed")) == 1


def test_no_transaction_is_open_while_the_model_answers(upload, monkeypatch):
    seen = []

    def answer(body):
        with session_scope() as session:
            seen.append(session.scalar(text(
                "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                "AND pid <> pg_backend_pid() AND (xact_start IS NOT NULL)")))
        return "{}"

    with fake_server(ollama(answer)) as server:
        monkeypatch.setattr(settings, "EXTRACTION_PROVIDER", "ollama")
        monkeypatch.setattr(settings, "OLLAMA_BASE_URL", server.url)
        upload(fixture_set("CIPL_HappyPath_CDP_01", HAPPY))
        run_worker()
    assert seen == [0, 0, 0]


def test_fields_of_another_company_are_not_found(upload, make_user, sign_in):
    _, batch = upload(fixture_set("CIPL_HappyPath_CDP_01", HAPPY))
    run_worker()
    assert sign_in(make_user()).get(batch + "/fields").status_code == 404


def test_fields_need_a_signed_in_user(db):
    from fastapi.testclient import TestClient

    from src.main import app
    assert TestClient(app).get("/api/batches/00000000-0000-0000-0000-000000000000/fields").status_code == 401
