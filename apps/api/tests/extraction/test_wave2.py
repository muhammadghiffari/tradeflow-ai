import asyncio
import json

import pytest

from src.config import settings
from src.modules.declaration.payload import build
from src.modules.extraction.checks import check_extraction
from src.modules.extraction.providers.base import ModelProvider
from src.modules.validation.service import FieldRef, batch_data, validate

from ..declaration.test_payload import AJU, data
from ..validation.test_rules import rows
from .test_providers import MORE, PHOTO, TEXT

ITEM = {"sku": "A", "description": "Tool", "hs_code": "84807900", "quantity": "2", "unit": "PCS",
        "unit_price": "75312.50", "amount": "150625.00", "currency": "USD"}
PACK = {"sku": "A", "quantity": "2", "unit": "PCS"}


def test_partial_timeout_keeps_page_provenance_and_usage(monkeypatch, caplog):
    class Pages(ModelProvider):
        async def ask(self, client, page):
            if page.number == 3:
                raise TimeoutError
            return json.dumps({"line_items": [ITEM], "invoice_number": "INV-1"})

    monkeypatch.setattr(settings, "EXTRACT_LINE_ITEMS", True, raising=False)
    with caplog.at_level("INFO"):
        result = asyncio.run(Pages("invoice").extract([TEXT, MORE, PHOTO]))
    assert result.fields["invoice_number"].value == "INV-1"
    assert result.fields["invoice_number"].reason == "page_not_read"
    assert result.fields["line_items"].origins == [1, 2]
    assert check_extraction("invoice", result.fields, [TEXT, MORE, PHOTO])["line_items"].status == "needs_check"
    assert "provider_timeout" in caplog.text and "INV-1" not in caplog.text


def test_item_reconciliation_and_payload():
    batch = batch_data(rows())
    batch.values[FieldRef("invoice", "line_items")] = [ITEM]
    batch.values[FieldRef("packing_list", "line_items")] = [PACK]
    assert not validate(batch)
    for change in ({"unit": "SET"}, {"quantity": "3"}, {"currency": "EUR"}, {"amount": "1"},
                   {"hs_code": "12345678"}, {"amount": "2", "unit_price": "1"}):
        batch.values[FieldRef("invoice", "line_items")] = [ITEM | change]
        assert "CV018" in {f.rule_id for f in validate(batch)}
    docs = data()
    docs["invoice"]["line_items"] = [ITEM]
    docs["packing_list"]["line_items"] = [PACK]
    assert build(docs, AJU)["barang"][0]["uraian"] == "Tool"


def test_versioned_tariff(monkeypatch, tmp_path):
    path = tmp_path / "tariff.json"
    monkeypatch.setattr(settings, "BTKI_PATH", str(path), raising=False)
    for end, codes, allowed in [("2099-12-31", ["84807900"], True), ("2020-12-31", ["84807900"], False),
                                ("2099-12-31", ["12345678"], False)]:
        path.write_text(json.dumps([{"version": "synthetic", "start": "2019-01-01", "end": end, "codes": codes}]))
        assert any(f.rule_id == "CV019" for f in validate(batch_data(rows()))) != allowed


def test_item_review_round_trip(case):
    from src.db import session_scope
    from src.modules.extraction.service import Field
    from src.modules.intake.service import Batch

    c = case()
    with session_scope() as session:
        for doc in session.get(Batch, c.id).documents:
            if doc.doc_type != "bill_of_lading":
                session.add(Field(document_id=doc.id, batch_id=c.id, key="line_items",
                                  status="needs_check", reason="missing", source="image"))
    assert c.approve().status_code == 422
    assert c.edit(json.dumps([ITEM]), 1, "invoice", "line_items").status_code == 200
    assert c.edit(json.dumps([PACK]), 2, "packing_list", "line_items").status_code == 200
    assert c.approve(3).status_code == 200


def test_broken_item_output_fails_closed_without_discarding_headers(monkeypatch):
    from src.modules.extraction.providers.base import _merge
    from src.modules.extraction.service import storable

    monkeypatch.setattr(settings, "EXTRACT_LINE_ITEMS", True)
    raw = _merge("invoice", [(1, {"line_items": [ITEM | {"quantity": "0"}], "invoice_number": "A"})], None, set())
    assert storable(raw.fields["line_items"].value)[0]["sku"] == "A"
    checked = check_extraction("invoice", raw.fields, [TEXT])
    assert checked["line_items"].value is None
    assert checked["invoice_number"].value == "A"


def test_per_page_metrics_include_retry_usage_and_failure():
    class Pages(ModelProvider):
        async def ask(self, client, page):
            self.model = "local-test"
            self.usage = {"prompt_tokens": 10, "completion_tokens": 5, "secret": "NO"}
            return "oops" if self.attempts == 1 else "{}"

    result = asyncio.run(Pages("invoice").extract([TEXT]))
    [metric] = result.metrics
    assert metric["input_tokens"] == 20 and metric["output_tokens"] == 10
    assert metric["model"] == "local-test" and metric["attempts"] == 2
    assert "secret" not in metric


def test_live_lease_can_only_be_renewed_by_its_owner(db):
    from src.db import session_scope
    from src.modules.jobs import Job, LeaseLost, claim, enqueue, renew

    with session_scope() as session:
        job_id = enqueue(session, "test", {}, "lease")
    with session_scope() as session:
        old = claim(session, "A", 30).locked_until
    with session_scope() as session:
        renew(session, job_id, "A", 1, 300)
        assert session.get_one(Job, job_id).locked_until > old
        with pytest.raises(LeaseLost):
            renew(session, job_id, "B", 1, 300)


def test_items_accept_printed_codes_and_preserve_invalid_cells_for_review():
    from src.modules.extraction.items import clean_items
    from src.modules.extraction.service import storable

    incomplete = [ITEM, ITEM | {"quantity": None}]
    assert storable(incomplete) == incomplete
    with pytest.raises(ValueError):
        clean_items("invoice", incomplete)
    assert clean_items("invoice", [ITEM | {"hs_code": "8480.79.00", "amount": "USD 150625.00"}]) == [ITEM]


def test_item_mode_keeps_trained_olmocr_header_prompt(monkeypatch):
    from src.modules.extraction.providers.base import page_prompt
    from src.modules.extraction.schema import prompt

    monkeypatch.setattr(settings, "EXTRACT_LINE_ITEMS", True)
    monkeypatch.setattr(settings, "EXTRACTION_PROVIDER", "olmocr")
    assert page_prompt("invoice") == prompt("invoice")
