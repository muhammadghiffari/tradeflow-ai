import json
import re
from unittest.mock import patch

import pymupdf
import pytest

from src.config import REPO
from src.modules.extraction import pages as pages_module
from src.modules.extraction.checks import check_document
from src.modules.extraction.pages import Page, read_pages
from src.modules.extraction.schema import KEYS

from .dev_set import dev_documents, finetune, saved_answers

PHOTO = [Page(1, "", b"", "image")]
FIXTURES = REPO / "eval/integration_fixtures"
SMOKE = ["CIPL_HappyPath_CDP_01/BL_MAEU-CT-08842.pdf", "CIPL_HappyPath_CDP_01/PL_ZSI-2026-0614.pdf",
         "CIPL_HappyPath_CDP_01/Invoice_ZSI-2026-0614.pdf", "CIPL_Rejected_CDP_01/BL_EGLV560500223104.pdf",
         "CIPL_Rejected_CDP_01/PL_GEC-2026-0311.pdf", "CIPL_Rejected_CDP_01/Invoice_GEC-2026-0311.pdf"]


def typed(*lines, tmp_path=None):
    """Pages of a real PDF with one (x, y, text) per item; filler keeps it above the text-layer minimum."""
    with pymupdf.open() as doc:
        page = doc.new_page()
        for x, y, text in lines:
            page.insert_text((x, y), text, fontsize=9)
        page.insert_text((40, 800), "FICTIONAL DOCUMENT FOR MODEL TESTING, NOT A REAL SHIPMENT OR COMPANY", fontsize=6)
        path = tmp_path / "typed.pdf"
        path.write_bytes(doc.tobytes())
    return read_pages(path)


def on_paper(key, printed, tmp_path, answer=None, doc_type="bill_of_lading"):
    """The checked field when the document shows `printed` and the model answers `answer`."""
    answer = printed if answer is None else answer
    printed = printed if isinstance(printed, list) else [printed]
    pages = typed(*[(200, 100 + 20 * i, text) for i, text in enumerate(printed)], tmp_path=tmp_path)
    return check_document(doc_type, {key: answer}, pages)[key]


@pytest.mark.parametrize("answer,value,note", [
    (["MRKU1234567"], ["MRKU1234567"], None),
    (["mrku 123456-7"], ["MRKU1234567"], None),
    (["MRKU1234567/SL001234"], ["MRKU1234567"], "seal SL001234"),
    (["MRKU1234567SL001234"], ["MRKU1234567"], "seal SL001234"),
    (["MRKU1234567 Seal: SL001234", "MRKU2345678"], ["MRKU1234567", "MRKU2345678"], "seal SL001234"),
    (["MRKU1234567/123456"], ["MRKU1234567"], "seal 123456"),
    ("MRKU1234567, MRKU2345678", ["MRKU1234567", "MRKU2345678"], None),
    (["MRKU1234567", "MRKU1234567"], ["MRKU1234567"], None),
])
def test_container_numbers_are_cleaned_and_a_seal_is_split_off(answer, value, note):
    field = check_document("bill_of_lading", {"container_numbers": answer}, PHOTO)["container_numbers"]

    assert (field.value, field.note, field.reason) == (value, note, "read_from_image")


@pytest.mark.parametrize("answer", [
    ["STMTU721249"], ["TJCUB446351"], ["MRKU12345678"], ["MRKU123456"], ["SL001234"], ["1"], ["MRKU1234567", "SL001234"],
    ["MRKU1234567/MRKU2345678"], ["MRKU1234567MRKU2345678"], ["MRKU1234567 40HC"],
])
def test_any_other_container_shape_goes_to_a_person_without_a_value(answer):
    field = check_document("bill_of_lading", {"container_numbers": answer}, PHOTO)["container_numbers"]

    assert (field.value, field.reason) == (None, "container_shape")


@pytest.mark.parametrize("answer,value,reason", [
    ("480 CTNS", "480 CTNS", None), ("480CARTONS", "480 CARTONS", None), ("3 pallets", "3 PALLETS", None),
    ("1,900.00 PKGS", "1900 PKGS", None), ("1.234 CTNS", "1234 CTNS", "ambiguous_number"),
    ("12,050 SET", None, "package_unit"), ("16,000 PCS", None, "package_unit"), ("480", None, "package_unit"),
    ("480 CTNS / 3 PALLETS", None, "package_unit"), ("CTNS", None, "package_unit"),
    ("12.5 CTNS", None, "ambiguous_number"), ("0 CTNS", None, "ambiguous_number"),
])
def test_a_package_total_needs_a_package_unit(answer, value, reason, tmp_path):
    field = on_paper("total_packages", answer, tmp_path)

    assert (field.value, field.reason) == (value, reason)


@pytest.mark.parametrize("answer,value,reason", [
    ("16250.0 KGS", "16250.0", None), ("16250.0", "16250.0", None), ("12.500,75 KGM", "12500.75", None),
    ("21.585", "21585", "ambiguous_number"), ("16,000 PCS", None, "weight_unit"), ("35,825.50 LBS", None, "weight_unit"),
    ("12% KGS", None, "weight_unit"), ("heavy", None, "not_a_number"),
])
def test_weight(answer, value, reason, tmp_path):
    field = on_paper("gross_weight", answer, tmp_path)

    assert (field.value, field.reason) == (value, reason)


def test_a_weight_without_a_unit_is_not_taken_from_a_document_in_pounds(tmp_path):
    field = on_paper("gross_weight", ["GROSS WEIGHT (LBS)", "35825.5"], tmp_path, answer="35825.5")

    assert (field.value, field.reason) == (None, "weight_unit")


@pytest.mark.parametrize("answer,value,reason", [
    ("USD 13,600.00", "13600.00", None), ("USD 672 700.68", "672700.68", None), ("$ 950.00", "950.00", None),
    ("13.600.00", None, "ambiguous_number"), ("1.886.43", None, "ambiguous_number"), ("12,050 SET", None, "money_unit"),
    ("-500.00", None, "money_unit"),
])
def test_money(answer, value, reason, tmp_path):
    field = on_paper("fob_value", answer, tmp_path, doc_type="invoice")

    assert (field.value, field.reason) == (value, reason)


@pytest.mark.parametrize("answer,value,reason", [
    ("12-JUN-2026", "2026-06-12", None), ("2026-06-12", "2026-06-12", None), ("Jun 28, 2025", "2025-06-28", None),
    ("17 Agustus 2026", "2026-08-17", None), ("28/06/2025", "2025-06-28", None), ("05.05.2025", "2025-05-05", None),
    ("08/01/2022", None, "ambiguous_date"), ("31-FEB-2026", None, "ambiguous_date"), ("June", None, "ambiguous_date"),
    ("12/06/26", None, "ambiguous_date"),
])
def test_date(answer, value, reason, tmp_path):
    field = on_paper("bl_date", answer, tmp_path)

    assert (field.value, field.reason) == (value, reason)


def test_incoterms_start_with_a_known_code(tmp_path):
    assert on_paper("incoterms", "CIF CIKARANG", tmp_path, doc_type="invoice").reason is None
    assert on_paper("incoterms", "FCL/FCL", tmp_path, doc_type="invoice").reason == "incoterms_code"


def test_an_id_without_its_label_goes_to_a_person(tmp_path):
    assert on_paper("bl_number", ["Vessel", "947E"], tmp_path, answer="947E").reason == "label_not_found"


def test_swapped_ports_are_seen(tmp_path):
    pages = typed((40, 100, "Port of Loading"), (150, 100, "KAOHSIUNG"), (300, 100, "Port of Discharge"),
                  (400, 100, "BELAWAN"), tmp_path=tmp_path)
    fields = check_document("bill_of_lading", {"port_of_loading": "BELAWAN", "port_of_discharge": "BELAWAN"}, pages)
    assert (fields["port_of_loading"].reason, fields["port_of_discharge"].reason) == ("other_number", None)


@pytest.mark.parametrize("answer,value,reason", [
    (["8480.79.00", "731990"], ["8480.79.00", "731990"], None), (["HS 84807900"], ["84807900"], None),
    (['["84807900"'], None, "hs_shape"), (["T8807900"], None, "hs_shape"), (["84"], None, "hs_shape"),
])
def test_hs_codes(answer, value, reason, tmp_path):
    field = on_paper("hs_codes", answer, tmp_path, doc_type="invoice")

    assert (field.value, field.reason) == (value, reason)


def test_currency_is_a_known_code(tmp_path):
    assert on_paper("currency", "usd", tmp_path, doc_type="invoice").value == "USD"
    assert on_paper("currency", "US DOLLAR", tmp_path, doc_type="invoice").reason == "currency_code"


# --- against the text layer ---

def test_a_value_that_is_not_printed_goes_to_a_person(tmp_path):
    good, bad = (on_paper("vessel_name", "MV MAERSK NINGBO", tmp_path, answer=a) for a in ("Maersk Ningbo", "MAERSK"))
    invented = on_paper("vessel_name", "MAERSK NINGBO", tmp_path, answer="EVER GIVEN")
    cut_off = on_paper("bl_number", ["B/L No.", "NVL-8020676"], tmp_path, answer="8020676")

    assert (good.reason, good.page, bad.reason) == (None, 1, None)
    assert (invented.value, invented.reason) == ("EVER GIVEN", "not_in_text")
    assert cut_off.reason == "not_in_text"


def test_a_number_is_compared_with_its_separators(tmp_path):
    assert on_paper("fob_value", "13600.00", tmp_path, "1360000", "invoice").reason == "not_in_text"
    assert on_paper("fob_value", "13,600.00", tmp_path, "13600.00", "invoice").reason is None  # same amount
    assert on_paper("freight_value", "IDR 4 705.93", tmp_path, "705.93", "invoice").reason == "not_in_text"  # cut off
    assert on_paper("freight_value", "IDR 4 705.93", tmp_path, "IDR 4 705.93", "invoice").reason is None
    assert on_paper("total_packages", "12050 SET", tmp_path, "12050 CTNS").reason == "not_in_text"


@pytest.mark.parametrize("label", ["Booking No.", "PO No.", "P.O. Number", "Job File", "Reference", "Invoice No."])
@pytest.mark.parametrize("beside", [True, False])
def test_the_number_of_something_else_is_not_the_bl_number(label, beside, tmp_path):
    def pages(name, value):
        spot = (120, 100, value) if beside else (40, 111, value)
        return typed((40, 100, name), spot, (300, 100, "B/L No."), (380, 100, "NVL-8020676"), tmp_path=tmp_path)

    check = check_document("bill_of_lading", {"bl_number": "ZX-78103438"}, pages(label, "ZX-78103438"))["bl_number"]
    right = check_document("bill_of_lading", {"bl_number": "NVL-8020676"}, pages(label, "ZX-78103438"))["bl_number"]

    assert (check.value, check.reason) == ("ZX-78103438", "other_number")
    assert right.reason is None


def test_a_booking_prefix_is_suspicious_even_on_a_photo():
    fields = check_document("invoice", {"importer_nib": "BK53482289", "invoice_number": "CI-1"}, PHOTO)

    assert (fields["importer_nib"].reason, fields["invoice_number"].reason) == ("other_number", "read_from_image")


# --- pages without a text layer ---

def test_everything_read_from_a_picture_goes_to_a_person():
    fields = check_document("bill_of_lading", {"bl_number": "MAEU-1", "total_packages": "480 CTNS"}, PHOTO)

    assert {f.status for f in fields.values()} == {"needs_check"} and {f.source for f in fields.values()} == {"image"}
    assert (fields["bl_number"].reason, fields["vessel_name"].reason) == ("read_from_image", "missing")


def test_mixed_pages_trust_only_what_a_text_page_shows(tmp_path):
    pages = [*typed((40, 100, "B/L No. MAEU-1"), tmp_path=tmp_path), Page(2, "", b"", "image")]
    fields = check_document("bill_of_lading", {"bl_number": "MAEU-1", "vessel_name": "EVER GIVEN"}, pages)

    assert (fields["bl_number"].reason, fields["bl_number"].source, fields["bl_number"].page) == (None, "text_layer", 1)
    assert (fields["vessel_name"].reason, fields["vessel_name"].source) == ("read_from_image", "image")


# --- hostile answers ---

@pytest.mark.parametrize("bad", [
    {"a": 1}, True, [["x"]], [{}], [None], "x" * 100_000, ["ABCU1234567"] * 5_000, "\x00", "\ud800", float("nan"), 10**400,
    float("inf"), -1, "9" * 400, "1e999", "((((", [""], "٣٤٥ CTNS",
], ids=lambda bad: ascii(bad)[:20])
def test_a_strange_answer_never_crashes_and_never_passes(bad, tmp_path):
    pages = typed((40, 100, "Vessel EVER GIVEN"), tmp_path=tmp_path)
    for doc_type, keys in KEYS.items():
        fields = check_document(doc_type, dict.fromkeys(keys, bad) | {"extra": bad}, pages)
        assert list(fields) == keys
        assert {field.status for field in fields.values()} == {"needs_check"}


@pytest.mark.parametrize("empty", [None, "", "  ", [], "null", "N/A"])
def test_no_answer_is_missing(empty):
    assert check_document("invoice", {"cif_value": empty}, PHOTO)["cif_value"].reason == "missing"


# --- the saved answers of the real models (finetune/results) ---

def test_the_rebuilt_dev_labels_are_the_original_ones():
    _, score, _ = finetune()
    right = {name: list(score.score(dev_documents(), saved_answers(f"{name}-dev"))[0].values()).count("right")
             for name in ("base", "v2")}
    assert right == {"base": 567, "v2": 642}  # as in HASIL-V2.md


@pytest.fixture(scope="module")
def judged(tmp_path_factory):
    # the pictures are not needed here, and drawing them small takes most of the time
    with patch.object(pages_module, "_jpeg", return_value=b""):
        return _judge(tmp_path_factory.mktemp("dev") / "dev.pdf")


def _judge(path):
    """[(set, image, key, raw answer, right/wrong/..., checked field)] on typed pages and again as photos."""
    score, rows = finetune()[1], []
    for document in dev_documents():
        path.write_bytes(document["pdf"])
        pages = read_pages(path)
        assert pages[0].kind == "text"
        for name in ("base-dev", "v2-dev"):
            answer = score.parse(saved_answers(name)[document["image"]]) or {}
            fields = check_document(document["doc_type"], answer, pages)
            for key in KEYS[document["doc_type"]]:
                verdict = score.judge(key, document["answer"][key], answer.get(key))
                rows.append((name, document["image"], key, answer.get(key), verdict, fields[key]))
    return rows


@pytest.mark.parametrize("name", ["base-dev", "v2-dev", "base-smoke", "v2-smoke"])
def test_every_wrong_container_and_every_set_or_pcs_total_is_flagged(name):
    score = finetune()[1]
    for image, raw in saved_answers(name).items():
        answer = score.parse(raw) or {}
        for doc_type in KEYS:
            fields = check_document(doc_type, answer, PHOTO)
            boxes = answer.get("container_numbers")
            if boxes and "container_numbers" in fields and not all(
                    re.fullmatch(r"[A-Z]{4}\d{7}", re.sub(r"[\s-]", "", str(box))) for box in boxes):
                field = fields["container_numbers"]  # a joined seal is split off, all else has no value
                assert field.reason == "container_shape" or field.note.count("seal") == len(field.value), (image, boxes)
            if "total_packages" in fields and re.search(r"SET|PCS", str(answer.get("total_packages"))):
                assert fields["total_packages"].reason == "package_unit", image


def test_no_wrong_answer_of_v2_passes_on_a_typed_page(judged):
    passed = {name: [(image, key, raw) for n, image, key, raw, verdict, field in judged
                     if n == name and verdict != "right" and field.status == "ok"] for name in ("base-dev", "v2-dev")}
    assert passed["v2-dev"] == []  # all 18 mistakes are flagged
    # What code cannot see: another printed amount, a name with its address, two swapped ports without a label.
    assert len(passed["base-dev"]) == 6


def test_right_answers_mostly_pass_so_the_flags_mean_something(judged):
    flagged = [(name, key, raw, field.reason) for name, _, key, raw, verdict, field in judged
               if verdict == "right" and raw is not None and field.reason]
    assert {reason for name, *_, reason in flagged if name == "v2-dev"} == {"ambiguous_date", "ambiguous_number"}
    assert len(flagged) < 0.05 * len(judged)


def test_smoke_answers_on_the_real_pdfs():
    """The five v2 mistakes on the two fictional sets are caught; the right values pass."""
    score = finetune()[1]
    flagged = {}
    for i, raw in enumerate(saved_answers("v2-smoke").values()):
        doc_type = ["bill_of_lading", "packing_list", "invoice"][i % 3]
        for key, field in check_document(doc_type, score.parse(raw), read_pages(FIXTURES / SMOKE[i])).items():
            if field.reason:
                flagged[i, key] = field.reason
    assert flagged == {(1, "total_packages"): "package_unit", (1, "net_weight"): "missing",
                       (2, "hs_codes"): "hs_shape", (4, "net_weight"): "weight_unit", (5, "hs_codes"): "hs_shape"}


def test_values_are_plain_json():
    json.dumps([field.value for field in check_document("invoice", {"cif_value": "USD 1.00"}, PHOTO).values()])
