"""Upload -> worker -> findings, through the API."""

import io
import json

import pymupdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import text

from src.config import settings
from src.db import session_scope
from src.main import app
from src.modules.extraction.service import Field
from src.modules.intake.service import Batch, Document

from ..extraction.fake_server import fake_server, ollama
from ..extraction.test_flow import HAPPY, REJECTED, fixture_set, run_worker
from .test_rules import clean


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
    before = client.get(url).json()
    assert (before["status"], before["open_fields"], before["findings"]) == ("blocked", [], [])
    assert before["compact_review"] is False
    run_worker()
    after = client.get(url).json()
    assert (after["status"], after["open_fields"], after["findings"]) == ("ready", [], [])
    assert after["compact_review"] is False  # the demo containers have wrong check digits (D27)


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
    assert TestClient(app).get(url).status_code == 401


# --- shadow compact review ---

def stored(make_user, sign_in, prepare=None, **changes):
    user = make_user()
    client = sign_in(user)
    pairs = clean(**changes)
    if prepare:
        prepare(pairs)
    with session_scope() as session:
        batch = Batch(company_id=user.company_id, created_by=user.id, status="needs_review")
        documents = {}
        for document, _ in pairs:
            if document.doc_type not in documents:
                documents[document.doc_type] = Document(
                    doc_type=document.doc_type, filename=document.filename, sha256=document.sha256,
                    mime=document.mime, size=document.size, warning=document.warning,
                    page_kinds=document.page_kinds)
        batch.documents = list(documents.values())
        session.add(batch)
        session.flush()
        for document, field in pairs:
            session.add(Field(
                batch_id=batch.id, document_id=documents[document.doc_type].id, key=field.key,
                value=field.value, page=field.page, status=field.status, reason=field.reason,
                source=field.source))
        batch_id = batch.id
    return client, f"/api/batches/{batch_id}/validation"


def reason_text(body):
    return " ".join(body["reasons"]).lower()


def test_validation_route_compact_review_is_true_for_a_clean_digital_batch(make_user, sign_in):
    client, url = stored(make_user, sign_in)
    body = client.get(url).json()
    assert (body["status"], body["open_fields"], body["findings"]) == ("ready", [], [])
    assert body["compact_review"] is True
    assert body["reasons"] == []


@pytest.mark.parametrize("changes,status,words", [
    ({"packing_list__gross_weight": "16251.0"}, "ready", ("weight",)),
    ({"packing_list__total_packages": "479 CARTONS"}, "blocked", ("package",)),
    ({"packing_list__total_packages": "480 PALLETS"}, "blocked", ("unit", "pallet")),
    ({"invoice__fob_value": "100.10", "invoice__freight_value": "200.20",
      "invoice__insurance_value": "50.00", "invoice__cif_value": "350.31"}, "ready", ("cif",)),
    ({"bill_of_lading__container_numbers": ["CSQU3054380"],
      "packing_list__container_numbers": ["CSQU3054380"]}, "ready", ("check digit", "container", "6346", "bic")),
    ({"packing_list__exporter_name": "OTHER TRADING LTD"}, "ready", ("warning", "cv014")),
    ({"packing_list__bl_number": None}, "blocked", ("not checked", "not_checked", "cv006")),
])
def test_validation_route_compact_review_explains_each_reason(changes, status, words, make_user, sign_in):
    client, url = stored(make_user, sign_in, **changes)
    body = client.get(url).json()
    assert body["status"] == status
    if status == "blocked":
        assert body["open_fields"] or any(finding["severity"] == "ERROR" for finding in body["findings"])
    else:
        assert all(finding["severity"] != "ERROR" for finding in body["findings"])
    assert body["compact_review"] is False
    assert any(word in reason_text(body) for word in words)


def test_validation_route_compact_review_needs_page_metadata(make_user, sign_in):
    def drops_page(pairs):
        _, field = pairs[0]
        field.page = None

    client, url = stored(make_user, sign_in, prepare=drops_page)
    body = client.get(url).json()
    assert body["status"] == "ready"
    assert body["compact_review"] is False
    assert any(word in reason_text(body) for word in ("metadata", "page", "source", "text"))


def test_validation_route_compact_review_rejects_an_image_page(make_user, sign_in):
    def turns_to_image(pairs):
        for document, field in pairs:
            if document.doc_type == "packing_list":
                field.source = "image"
                field.reason = "read_from_image"
                field.status = "needs_check"

    client, url = stored(make_user, sign_in, prepare=turns_to_image)
    body = client.get(url).json()
    assert body["status"] == "blocked"
    assert body["compact_review"] is False
    assert any(word in reason_text(body) for word in ("image", "scan", "photo", "text"))


def test_validation_route_compact_review_rejects_mixed_pages_even_when_ready(make_user, sign_in):
    def mixes(pairs):
        field = next(field for document, field in pairs
                     if document.doc_type == "packing_list" and field.key == "total_packages")
        field.source = "image"

    client, url = stored(make_user, sign_in, prepare=mixes)
    body = client.get(url).json()
    assert (body["status"], body["findings"]) == ("ready", [])
    assert body["compact_review"] is False
    assert any(word in reason_text(body) for word in ("mixed", "image", "scan", "text"))


# --- shadow compact review through upload, extraction and validation ---

_CONTAINER = "CSQU3054383"
_CLEAN_FIELDS = {
    "bill_of_lading": {
        "bl_number": "MAEU-CT-08842", "bl_date": "12-JUN-2026",
        "exporter_name": "ZHEJIANG SUNRISE INDUSTRIAL CO., LTD.",
        "importer_name": "PT. CAKRA MANUFAKTUR INDONESIA", "vessel_name": "MAERSK NINGBO",
        "voyage_number": "118W", "port_of_loading": "NINGBO, CHINA (CNNGB)",
        "port_of_discharge": "CIKARANG DRY PORT, INDONESIA (IDJBK)",
        "container_numbers": [_CONTAINER], "total_packages": "480 CTNS", "gross_weight": "16250.0 KGS",
    },
    "packing_list": {
        "packing_list_number": "ZSI-2026-0614-PL", "document_date": "10-JUN-2026",
        "exporter_name": "ZHEJIANG SUNRISE INDUSTRIAL CO., LTD.",
        "importer_name": "PT. CAKRA MANUFAKTUR INDONESIA", "bl_number": "MAEU-CT-08842",
        "container_numbers": [_CONTAINER], "total_packages": "480 CARTONS",
        "net_weight": "15290.0 KGS", "gross_weight": "16250.0 KGS",
    },
    "invoice": {
        "invoice_number": "ZSI-2026-0614", "document_date": "10-JUN-2026",
        "exporter_name": "ZHEJIANG SUNRISE INDUSTRIAL CO., LTD.",
        "importer_name": "PT. CAKRA MANUFAKTUR INDONESIA", "importer_npwp": "01.234.567.8-407.000",
        "importer_nib": "8120012345678", "incoterms": "CIF CIKARANG DRY PORT", "currency": "USD",
        "fob_value": "USD 150,625.00", "freight_value": "USD 4,500.00",
        "insurance_value": "USD 325.00", "cif_value": "USD 155,450.00", "hs_codes": ["84807900"],
    },
}
_CLEAN_LINES = {
    "bill_of_lading": [
        "BILL OF LADING", "B/L No. MAEU-CT-08842", "Date 12-JUN-2026",
        "Shipper ZHEJIANG SUNRISE INDUSTRIAL CO., LTD.", "Consignee PT. CAKRA MANUFAKTUR INDONESIA",
        "Vessel MAERSK NINGBO", "Voyage No. 118W", "Port of Loading NINGBO, CHINA (CNNGB)",
        "Port of Discharge CIKARANG DRY PORT, INDONESIA (IDJBK)", f"Container No. {_CONTAINER}",
        "Total Packages 480 CTNS", "Gross Weight 16250.0 KGS",
        "SYNTHETIC TEST DOCUMENT FOR COMPACT REVIEW TESTING",
    ],
    "packing_list": [
        "PACKING LIST", "Packing List No. ZSI-2026-0614-PL", "Date 10-JUN-2026",
        "Exporter ZHEJIANG SUNRISE INDUSTRIAL CO., LTD.", "Consignee PT. CAKRA MANUFAKTUR INDONESIA",
        "B/L No. MAEU-CT-08842", f"Container No. {_CONTAINER}", "Total Packages 480 CARTONS",
        "Net Weight 15290.0 KGS", "Gross Weight 16250.0 KGS",
        "SYNTHETIC TEST DOCUMENT FOR COMPACT REVIEW TESTING",
    ],
    "invoice": [
        "COMMERCIAL INVOICE", "Invoice No. ZSI-2026-0614", "Date 10-JUN-2026",
        "Seller / Exporter ZHEJIANG SUNRISE INDUSTRIAL CO., LTD.",
        "Buyer / Importer PT. CAKRA MANUFAKTUR INDONESIA", "Importer NIB 8120012345678",
        "Importer NPWP 01.234.567.8-407.000", "Incoterm CIF CIKARANG DRY PORT", "Currency USD",
        "HS Code 84807900", "FOB Value USD 150,625.00", "Freight USD 4,500.00",
        "Insurance USD 325.00", "CIF Value USD 155,450.00",
        "SYNTHETIC TEST DOCUMENT FOR COMPACT REVIEW TESTING",
    ],
}


def clean_pdf(doc_type, mixed=False):
    with pymupdf.open() as doc:
        page = doc.new_page(width=595, height=842)
        for index, line in enumerate(_CLEAN_LINES[doc_type]):
            page.insert_text((50, 70 + 18 * index), line, fontsize=10)
        if mixed:
            picture = io.BytesIO()
            Image.new("L", (600, 850), 255).save(picture, "PNG")
            scan = doc.new_page(width=595, height=842)
            scan.insert_image(scan.rect, stream=picture.getvalue())
        return doc.tobytes()


def upload_and_extract(make_user, sign_in, monkeypatch, mixed=None, page_kinds_missing=False):
    files = {doc_type: clean_pdf(doc_type, mixed=doc_type == mixed) for doc_type in _CLEAN_FIELDS}

    def answer(body):
        if body["messages"][1].get("images"):
            return "{}"
        prompt = body["messages"][0]["content"]
        doc_type = next(name for name in _CLEAN_FIELDS if name.replace("_", " ") in prompt)
        return json.dumps(_CLEAN_FIELDS[doc_type])

    with fake_server(ollama(answer)) as server:
        monkeypatch.setattr(settings, "EXTRACTION_PROVIDER", "ollama")
        monkeypatch.setattr(settings, "OLLAMA_VISION", True)
        monkeypatch.setattr(settings, "OLLAMA_BASE_URL", server.url)
        client = sign_in(make_user())
        answer = client.post(
            "/api/batches",
            files=[("files", (f"{doc_type}.pdf", content)) for doc_type, content in files.items()],
            data={"doc_types": list(files)})
        assert answer.status_code == 201, answer.text
        batch = f"/api/batches/{answer.json()['id']}"
        run_worker()
    if page_kinds_missing:
        with session_scope() as session:
            session.execute(text("UPDATE documents SET page_kinds = NULL"))
    return client, batch


def test_compact_review_is_true_through_upload_extraction_and_validation(make_user, sign_in, monkeypatch):
    client, batch = upload_and_extract(make_user, sign_in, monkeypatch)
    body = client.get(batch + "/validation").json()
    assert (body["status"], body["open_fields"], body["findings"]) == ("ready", [], [])
    assert (body["compact_review"], body["reasons"]) == (True, [])


def test_mixed_pdf_with_only_text_layer_fields_is_not_compact(make_user, sign_in, monkeypatch):
    client, batch = upload_and_extract(make_user, sign_in, monkeypatch, mixed="packing_list")
    fields = client.get(batch + "/fields").json()
    assert {(field["source"], field["page"], field["reason"]) for field in fields} == {("text_layer", 1, None)}
    body = client.get(batch + "/validation").json()
    assert (body["status"], body["open_fields"], body["findings"]) == ("ready", [], [])
    assert body["compact_review"] is False
    assert any(word in reason_text(body) for word in ("mixed", "image", "scan", "text", "page"))


def test_missing_all_page_metadata_fails_closed_through_the_api(make_user, sign_in, monkeypatch):
    client, batch = upload_and_extract(make_user, sign_in, monkeypatch, page_kinds_missing=True)
    body = client.get(batch + "/validation").json()
    assert (body["status"], body["open_fields"], body["findings"]) == ("ready", [], [])
    assert body["compact_review"] is False
    assert any(word in reason_text(body) for word in ("metadata", "page"))


def test_compact_approval_checks_eligibility_and_records_view(make_user, sign_in):
    client, url = stored(make_user, sign_in)
    base = url.removesuffix("/validation")
    payload = {"version": 1, "view": "compact"}
    assert client.post(base + "/approve", json=payload).status_code == 200
    assert client.get(base + "/history").json()[0]["after"]["view"] == "compact"
    client, url = stored(make_user, sign_in, packing_list__gross_weight="16251.0")
    base = url.removesuffix("/validation")
    assert client.post(base + "/approve", json=payload).status_code == 422
    assert client.post(base + "/approve", json={"version": 1}).status_code == 200
