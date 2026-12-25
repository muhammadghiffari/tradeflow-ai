"""One batch that is ready for a person, and what the tests of the later steps do with it."""

import hashlib
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select, text

from src.db import session_scope
from src.modules.audit.service import AuditLog
from src.modules.extraction.service import Field
from src.modules.intake.service import DOC_TYPES, Batch, Document
from src.modules.review import service
from src.modules.review.service import Review

from .validation.test_rules import rows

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


def make_case(user, client, changes=()):
    """The happy set as the worker leaves it; changes = {(doc_type, key): (value, reason)}"""
    changes = dict(changes)
    with session_scope() as session:
        batch = Batch(company_id=user.company_id, created_by=user.id, status="needs_review", documents=[
            Document(doc_type=t, filename=f"{t}.pdf", sha256=hashlib.sha256(t.encode()).hexdigest(),
                     mime="application/pdf", size=1) for t in DOC_TYPES])
        session.add(batch)
        session.flush()
        ids = {d.doc_type: d.id for d in batch.documents}
        for document, field in rows():
            value, reason = changes.get((document.doc_type, field.key), (field.value, None))
            session.add(Field(batch_id=batch.id, document_id=ids[document.doc_type], key=field.key, value=value,
                              reason=reason, status="needs_check" if reason else "ok", source="text_layer"))
    return Case(user, client, batch.id)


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
