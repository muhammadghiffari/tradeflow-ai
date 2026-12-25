"""Editing, confirming and approving through the API, on real rows in PostgreSQL."""

import hashlib
import json
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select, text

from src import worker
from src.db import session_scope
from src.modules.audit.service import AuditLog
from src.modules.extraction.schema import KEYS, may_be_empty, to_declaration
from src.modules.extraction.service import Field, edited_value
from src.modules.intake.service import DOC_TYPES, Batch, Document, set_status
from src.modules.jobs import Job
from src.modules.review import service
from src.modules.review.service import Review

from ..validation.test_rules import rows

BL, PL, INVOICE = "bill_of_lading", "packing_list", "invoice"


class Case:
    """One batch and a browser of its owner."""

    def __init__(self, user, client, batch_id):
        self.user, self.client, self.id, self.url = user, client, batch_id, f"/api/batches/{batch_id}"

    def field(self, doc_type, key):
        return next(f for f in self.client.get(self.url + "/fields").json() if (f["doc_type"], f["key"]) == (doc_type, key))

    @property
    def now(self):
        batch = self.client.get(self.url).json()
        return batch["version"], batch["status"]

    def edit(self, value, version=1, doc_type=BL, key="vessel_name"):
        return self.client.patch(f"{self.url}/fields/{self.field(doc_type, key)['id']}", json={"version": version, "value": value})

    def confirm(self, version=1, doc_type=BL, key="vessel_name"):
        return self.client.post(f"{self.url}/fields/{self.field(doc_type, key)['id']}/confirm", json={"version": version})

    def approve(self, version=1):
        return self.client.post(self.url + "/approve", json={"version": version})


def execute(sql, **values):
    with session_scope() as session:
        session.execute(text(sql), values)


def reviews():
    with session_scope() as session:
        return session.scalars(select(Review).order_by(Review.approved_at)).all()


def actions():
    with session_scope() as session:
        return session.scalars(select(AuditLog.action).order_by(AuditLog.id)).all()


@pytest.fixture
def case(make_user, sign_in):
    """The happy set as the worker leaves it; changes = {(doc_type, key): (value, reason)}"""
    def make(changes=()):
        user = make_user()
        changes_ = dict(changes)
        with session_scope() as session:
            batch = Batch(company_id=user.company_id, created_by=user.id, status="needs_review", documents=[
                Document(doc_type=t, filename=f"{t}.pdf", sha256=hashlib.sha256(t.encode()).hexdigest(),
                         mime="application/pdf", size=1) for t in DOC_TYPES])
            session.add(batch)
            session.flush()
            ids = {d.doc_type: d.id for d in batch.documents}
            for document, field in rows():
                value, reason = changes_.get((document.doc_type, field.key), (field.value, None))
                session.add(Field(batch_id=batch.id, document_id=ids[document.doc_type], key=field.key, value=value,
                                  reason=reason, status="needs_check" if reason else "ok", source="text_layer"))
        return Case(user, sign_in(user), batch.id)

    return make


# --- approve ---

def test_approval_stores_the_whole_approved_data_with_its_hash_and_queues_the_submission(case):
    c = case()
    answer = c.approve()
    assert answer.status_code == 200, answer.text
    [review] = reviews()
    assert (review.batch_id, review.version, review.approved_by, review.cancelled_at) == (c.id, 1, c.user.id, None)
    assert {t: sorted(fields) for t, fields in review.data.items()} == {t: sorted(keys) for t, keys in KEYS.items()}
    assert review.data[BL]["bl_number"] == "MAEU-CT-08842"
    assert to_declaration(review.data).total_packages == 480
    assert review.data_sha256 == service.data_sha256(review.data) == hashlib.sha256(json.dumps(
        review.data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
    shown = {"version": 1, "approved_by": c.user.email, "data_sha256": review.data_sha256, "cancelled_at": None}
    assert answer.json().items() >= shown.items()
    assert c.client.get(c.url + "/review").json() == answer.json()
    assert c.now == (1, "approved")
    with session_scope() as session:
        [job] = session.scalars(select(Job))
        assert (job.kind, job.unique_key, job.payload) == ("submit", f"submit:{review.id}", {"review_id": str(review.id)})
        [row] = session.scalars(select(AuditLog))
        assert (row.action, row.actor, row.user_id, row.before, row.after) == (
            "review.approved", c.user.email, c.user.id, {"status": "needs_review", "version": 1},
            {"status": "approved", "version": 1, "review_id": str(review.id), "data_sha256": review.data_sha256})


def test_the_worker_leaves_the_submission_waiting(case):
    c = case()
    c.approve()
    worker.drain()
    with session_scope() as session:
        assert session.execute(select(Job.status, Job.attempts)).all() == [("queued", 0)]
    assert c.now == (1, "approved")


def test_a_batch_without_an_approval_says_so(case):
    c = case()
    assert c.client.get(c.url + "/review").json() is None


@pytest.mark.parametrize("changes,words", [
    ({(BL, "vessel_name"): ("MAERSK SELETAR", "read_from_image")}, "1 field"),
    ({(PL, "total_packages"): ("400 CARTONS", None)}, "1 rule"),
    ({(INVOICE, "importer_nib"): ("123", None), (BL, "bl_date"): (None, "missing")}, "1 field"),
])
def test_an_open_field_or_error_blocks_the_approval(case, changes, words):
    c = case(changes)
    answer = c.approve()
    assert answer.status_code == 422 and words in answer.json()["detail"]
    assert (c.now, reviews(), actions()) == ((1, "needs_review"), [], [])


def test_the_state_of_the_fields_is_read_again_when_approving(case):
    c = case()
    assert c.client.get(c.url + "/validation").json()["status"] == "ready"
    execute("UPDATE fields SET value = '\"1 CTNS\"' WHERE key = 'total_packages' AND document_id IN "
            "(SELECT id FROM documents WHERE doc_type = 'packing_list')")
    assert c.approve().status_code == 422


def test_an_old_or_future_version_cannot_be_approved(case):
    c = case()
    assert c.edit("NEW SHIP").status_code == 200
    for version in (1, 3):
        assert c.approve(version).status_code == 409
    assert reviews() == []
    assert c.approve(2).status_code == 200
    assert c.approve(2).status_code == 409


@pytest.mark.parametrize("version", [0, -1, 2**31, 10**30, "x", None, 1.5])
def test_a_version_that_is_no_version(case, version):
    assert case().approve(version).status_code == 422


def test_an_error_in_the_middle_of_an_approval_leaves_nothing(case, monkeypatch):
    c = case()
    monkeypatch.setattr(service.audit, "record", lambda *_, **__: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        c.approve()
    assert (c.now, reviews()) == ((1, "needs_review"), [])
    with session_scope() as session:
        assert session.scalars(select(Job)).all() == []


# --- edit and confirm ---

def test_an_edit_is_saved_in_the_fixed_form_with_its_owner_and_history(case):
    c = case({(BL, "gross_weight"): (None, "ambiguous_number")})
    assert c.edit("9.750,50 kg", doc_type=BL, key="gross_weight").json() == {"version": 2, "status": "needs_review"}
    field = c.field(BL, "gross_weight")
    assert (field["value"], field["status"], field["source"], field["reason"]) == ("9750.50", "edited", "person", None)
    with session_scope() as session:
        assert session.get_one(Field, uuid.UUID(field["id"])).updated_by == c.user.id
        [row] = session.scalars(select(AuditLog))
        same = {"doc_type": BL, "key": "gross_weight"}
        assert (row.action, row.user_id, row.before, row.after) == (
            "field.edited", c.user.id, same | {"value": None, "status": "needs_check", "version": 1},
            same | {"value": "9750.50", "status": "edited", "version": 2})


def test_an_edit_after_approval_cancels_it_and_a_new_approval_is_a_new_review(case):
    c = case()
    c.approve()
    assert c.edit("NEW SHIP").json() == {"version": 2, "status": "needs_review"}
    [old] = reviews()
    assert old.cancelled_at is not None and old.data[BL]["vessel_name"] != "NEW SHIP"  # what was approved stays
    assert c.client.get(c.url + "/review").json()["cancelled_at"]
    assert actions() == ["review.approved", "review.cancelled", "field.edited"]
    assert c.approve(1).status_code == 409

    assert c.approve(2).status_code == 200
    _, new = reviews()
    assert (new.version, new.cancelled_at, new.data[BL]["vessel_name"]) == (2, None, "NEW SHIP")
    with session_scope() as session:
        assert set(session.scalars(select(Job.unique_key))) == {f"submit:{old.id}", f"submit:{new.id}"}


def test_the_older_of_two_browser_tabs_is_refused(case):
    c = case()
    assert c.edit("FIRST TAB").status_code == 200
    stale = c.edit("SECOND TAB")
    assert stale.status_code == 409 and "Reload" in stale.json()["detail"]
    assert c.confirm().status_code == 409
    assert c.field(BL, "vessel_name")["value"] == "FIRST TAB"


@pytest.mark.parametrize("status,allowed", [
    ("extracting", False), ("submitting", False), ("accepted", False), ("rejected", True), ("failed", True)])
def test_edits_wait_for_the_result_of_a_submission(case, status, allowed):
    c = case()
    c.approve()
    field = c.field(BL, "vessel_name")["id"]
    execute("UPDATE batches SET status = :status", status=status)
    answer = c.client.patch(f"{c.url}/fields/{field}", json={"version": 1, "value": "NEW SHIP"})
    assert answer.status_code == (200 if allowed else 409)
    assert c.now == ((2, "needs_review") if allowed else (1, status))
    assert (reviews()[0].cancelled_at is not None) == allowed
    assert c.approve(1).status_code == 409


def test_confirming_a_flagged_value(case):
    c = case({(BL, "vessel_name"): ("MAERSK SELETAR", "read_from_image")})
    assert c.field(BL, "vessel_name")["message"].endswith(".")
    assert c.confirm().json() == {"version": 2, "status": "needs_review"}
    field = c.field(BL, "vessel_name")
    assert (field["value"], field["status"], field["reason"]) == ("MAERSK SELETAR", "confirmed", None)
    assert actions() == ["field.confirmed"]
    assert c.confirm(2).status_code == 422  # nothing is waiting there
    assert c.now[0] == 2
    assert c.approve(2).status_code == 200


def test_only_what_the_declaration_can_miss_may_be_empty(case):
    c = case({(PL, "packing_list_number"): (None, "missing"), (BL, "bl_number"): (None, "missing")})
    assert c.confirm(doc_type=PL, key="packing_list_number").status_code == 200
    assert c.confirm(2, BL, "bl_number").status_code == 422
    for empty in (None, "", "  ", []):
        assert c.edit(empty, 2, BL, "bl_number").status_code == 422
    assert c.edit(None, 2, PL, "bl_number").status_code == 200
    assert (c.field(PL, "bl_number")["value"], c.field(PL, "bl_number")["status"]) == (None, "edited")
    assert [f["key"] for f in c.client.get(c.url + "/fields").json() if f["doc_type"] == INVOICE and f["may_be_empty"]] == [
        "document_date", "exporter_name", "importer_name", "fob_value", "freight_value", "insurance_value"]
    assert [key for key in KEYS[BL] if may_be_empty(BL, key)] == ["container_numbers"]
    assert [key for key in KEYS[PL] if not may_be_empty(PL, key)] == ["net_weight"]


@pytest.mark.parametrize("key,typed,saved", [
    ("vessel_name", "  MV   Contoh\n", "MV Contoh"), ("bl_number", "BK 12345", "BK 12345"),
    ("total_packages", "480 ctns", "480 CTNS"), ("gross_weight", "12.500,75", "12500.75"), ("gross_weight", "9750", "9750"),
    ("cif_value", "155,450.00", "155450.00"), ("bl_date", "12 June 2026", "2026-06-12"), ("bl_date", "2026-06-12", "2026-06-12"),
    ("container_numbers", "mrku 123456-7; TCLU7654321", ["MRKU1234567", "TCLU7654321"]),
    ("container_numbers", ["MRKU1234567"], ["MRKU1234567"]), ("hs_codes", "8504.40.90", ["8504.40.90"]),
    ("currency", "usd", "USD"), ("incoterms", "CIF Jakarta", "CIF Jakarta"),
])
def test_typed_values_get_the_fixed_form(key, typed, saved):
    assert edited_value(key, typed)[0] == saved
    assert edited_value(key, saved)[0] == saved


@pytest.mark.parametrize("key,typed,words", [
    ("gross_weight", "4.500", "two ways"), ("cif_value", "1.234", "two ways"), ("total_packages", "1.234 CTNS", "two ways"),
    ("gross_weight", "-5", "KG"), ("gross_weight", "100 LBS", "KG"), ("gross_weight", "heavy", "number"), ("gross_weight", "9" * 31, "length"),
    ("cif_value", "EUR 500", "number only"), ("total_packages", "480 SET", "CTNS"), ("total_packages", "480", "CTNS"),
    ("bl_date", "08/01/2022", "YYYY-MM-DD"), ("bl_date", "2026-02-30", "YYYY-MM-DD"),
    ("container_numbers", "MRKU123456", "4 letters"), ("container_numbers", ["MRKU1234567", "x"], "4 letters"), ("hs_codes", "85", "digits"),
    ("currency", "DOLLAR", "USD"), ("incoterms", "SOON", "FOB"), ("vessel_name", "x" * 501, "length"), ("vessel_name", ["A"], "one value"),
    ("vessel_name", "SHIP\u202eGNP", "cannot be seen"), ("vessel_name", "a\u0000b", "cannot be seen"), ("vessel_name", "n/a", "document"),
])
def test_an_unclear_or_wrong_value_is_refused_with_a_reason(case, key, typed, words):
    c = case()
    doc_type = next(t for t in (BL, INVOICE) if key in KEYS[t])
    answer = c.edit(typed, 1, doc_type, key)
    assert answer.status_code == 422 and words in answer.json()["detail"], answer.text
    assert (c.now, actions()) == ((1, "needs_review"), [])


def test_half_characters_are_refused(case):
    c = case()
    answer = c.client.patch(f"{c.url}/fields/{c.field(BL, 'vessel_name')['id']}", headers={"content-type": "application/json"},
                            content='{"version": 1, "value": "\\ud800"}')
    assert answer.status_code == 422


# --- company ---

def test_another_company_gets_404_everywhere_and_changes_nothing(case, make_user, sign_in):
    mine, theirs = case(), case()
    stranger = Case(theirs.user, theirs.client, mine.id)
    field = mine.field(BL, "vessel_name")["id"]
    body = {"version": 1, "value": "STOLEN"}
    assert theirs.client.patch(f"{mine.url}/fields/{field}", json=body).status_code == 404
    assert theirs.client.post(f"{mine.url}/fields/{field}/confirm", json=body | {}).status_code in (404, 422)
    assert theirs.client.post(f"{mine.url}/fields/{field}/confirm", json={"version": 1}).status_code == 404
    assert theirs.client.patch(f"{theirs.url}/fields/{field}", json=body).status_code == 404  # own batch, foreign field
    assert (stranger.approve().status_code, stranger.approve(9).status_code) == (404, 404)
    assert theirs.client.get(mine.url + "/review").status_code == 404
    assert (mine.now, theirs.now, reviews(), actions()) == ((1, "needs_review"), (1, "needs_review"), [], [])


# --- at the same time ---

def at_once(batch_id, *calls):
    """Start all calls while the batch is locked, and let go when every one of them waits for it."""
    def result(call):
        try:
            return call()
        except (service.Conflict, service.Refused) as error:
            return error

    with ThreadPoolExecutor(len(calls)) as pool, session_scope() as holder:
        holder.execute(text("SELECT 1 FROM batches WHERE id = :id FOR UPDATE"), {"id": batch_id})
        futures = [pool.submit(result, call) for call in calls]
        waiting, end = 0, time.monotonic() + 10
        while waiting < len(calls):
            assert time.monotonic() < end, "the calls never met"
            threading.Event().wait(0.01)
            with session_scope() as look:
                waiting = look.scalar(text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                                           "AND wait_event_type = 'Lock'"))
        holder.commit()
        return [future.result(timeout=15) for future in futures]


@pytest.mark.parametrize("edit_first", [True, False])
def test_approve_and_edit_at_once_never_leave_an_approval_of_other_data(case, edit_first):
    c = case()
    field = uuid.UUID(c.field(BL, "vessel_name")["id"])
    calls = [lambda: service.edit(c.id, field, 1, "NEW SHIP", c.user), lambda: service.approve(c.id, 1, c.user)]
    edited, approved = at_once(c.id, *calls) if edit_first else at_once(c.id, *calls[::-1])[::-1]

    assert edited.version == 2  # the edit wins in both orders: it comes first, or it cancels the approval
    assert c.now == (2, "needs_review")
    assert isinstance(approved, service.Conflict | Review)
    assert [review.cancelled_at is not None for review in reviews()] == ([True] if isinstance(approved, Review) else [])


def test_two_edits_at_once_save_one(case):
    c = case()
    field = uuid.UUID(c.field(BL, "vessel_name")["id"])
    results = at_once(c.id, *[lambda name=name: service.edit(c.id, field, 1, name, c.user) for name in ("SHIP A", "SHIP B")])
    [refused] = [r for r in results if isinstance(r, service.Conflict)]
    assert c.field(BL, "vessel_name")["value"] == ("SHIP B" if results[0] is refused else "SHIP A")
    assert (c.now[0], actions()) == (2, ["field.edited"])


def test_two_approvals_at_once_make_one_review_and_one_job(case):
    c = case()
    results = at_once(c.id, *[lambda: service.approve(c.id, 1, c.user)] * 2)
    assert sorted(type(r).__name__ for r in results) == ["Conflict", "Review"]
    assert (len(reviews()), actions()) == (1, ["review.approved"])
    with session_scope() as session:
        assert len(session.scalars(select(Job)).all()) == 1


def test_a_status_never_takes_a_step_that_is_not_in_the_list():
    with pytest.raises(ValueError, match="accepted"):
        set_status(Batch(status="accepted"), "needs_review")
