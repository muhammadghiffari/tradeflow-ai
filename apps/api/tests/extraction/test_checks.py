import json
import re
from dataclasses import replace
from unittest.mock import patch

import pymupdf
import pytest

from src.config import REPO
from src.modules.extraction import pages as pages_module
from src.modules.extraction.checks import check_document, check_extraction
from src.modules.extraction.pages import Page, read_pages
from src.modules.extraction.providers.base import _merge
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


BESIDE = {"total_packages": "Total Pkgs", "gross_weight": "Gross Weight", "fob_value": "FOB Value", "freight_value": "Freight",
          "bl_date": "Date of Issue", "incoterms": "Incoterm"}


def on_paper(key, printed, tmp_path, answer=None, doc_type="bill_of_lading"):
    """The checked field when the document shows `printed` and the model answers `answer`."""
    answer = printed if answer is None else answer
    printed = printed if isinstance(printed, list) else [printed]
    label = [(40, 80 + 20 * len(printed), BESIDE[key])] if key in BESIDE else []
    pages = typed(*label, *[(200, 100 + 20 * i, text) for i, text in enumerate(printed)], tmp_path=tmp_path)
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


SCAN = Page(2, "", b"", "image")


@pytest.mark.parametrize("read_on,reason", [(1, None), (2, "read_from_image"), (None, "read_from_image")])
def test_in_a_mixed_document_only_a_value_read_on_a_typed_page_can_pass(read_on, reason, tmp_path):
    """The same text is on typed page 1 every time; what counts is the page that the model read."""
    pages = [*typed((40, 100, "Total Pkgs"), (150, 100, "480 CTNS"), tmp_path=tmp_path), SCAN]
    field = check_document("packing_list", {"total_packages": "480 CTNS"}, pages, {"total_packages": read_on})["total_packages"]

    assert (field.value, field.reason) == ("480 CTNS", reason)
    assert (field.source, field.page) == (("text_layer", 1) if reason is None else ("image", read_on))


def test_a_list_joined_over_a_typed_and_a_scanned_page_goes_to_a_person(tmp_path):
    pages = [*typed((40, 100, "Container"), (150, 100, "MRKU1234567"), tmp_path=tmp_path), SCAN]
    answers = [(1, {"container_numbers": ["MRKU1234567"]}), (2, {"container_numbers": ["MRKU1234567"]})]
    merged = _merge("packing_list", answers, None, {2})

    assert check_extraction("packing_list", merged.fields, pages)["container_numbers"].reason == "read_from_image"


def test_a_page_that_no_one_read_makes_every_field_uncertain(tmp_path):
    pages = [*typed((40, 100, "Container"), (150, 100, "MRKU1234567"), (40, 120, "Packages"), (150, 120, "480 CTNS"),
                    tmp_path=tmp_path), SCAN]
    answer = {"total_packages": "480 CTNS", "container_numbers": ["MRKU1234567"]}
    fields = check_extraction("packing_list", _merge("packing_list", [(1, answer)], "no_text_layer", {2}).fields, pages)

    assert {f.status for f in fields.values()} == {"needs_check"}
    assert (fields["total_packages"].value, fields["total_packages"].reason) == ("480 CTNS", "page_not_read")
    assert fields["container_numbers"].reason == "page_not_read"


def test_containers_may_be_spread_over_typed_pages(tmp_path):
    first, second = (typed((40, 100, "Container"), (150, 100, number), tmp_path=tmp_path)[0]
                     for number in ("MRKU1234567", "MRKU2345678"))
    pages = [first, replace(second, number=2)]
    field = check_document("packing_list", {"container_numbers": ["MRKU1234567", "MRKU2345678"]}, pages)["container_numbers"]

    assert (field.reason, field.page) == (None, 1)


# --- the label says what a value is ---

PACKING = [("Net Weight", "11,800.00 KGS"), ("Gross Weight", "12,500.75 KGS"), ("Volume", "25.50 CBM"), ("Item 1", "480 CTNS"),
           ("Item 2", "500 CTNS"), ("TOTAL", "980 CTNS"), ("Container", "MRKU1234567"), ("B/L No.", "MEDU7654321"),
           ("Tare", "3,900.00 KGS"), ("Page", "1"), ("Shipper", "PT SATU"), ("Consignee", "PT DUA")]
INVOICE = [("Seller", "PT SATU"), ("Buyer", "PT DUA"), ("FOB Value", "EUR 10,000.00"), ("CIF Value", "EUR 12,500.00"),
           ("Freight", "USD 500.00"), ("Insurance", "EUR 20.00"), ("Terms", "CIF JAKARTA"), ("Invoice Date", "12-JUN-2026"),
           ("Payment due", "30-JUL-2026"), ("Phone", "021 5551234"), ("HS Code", "8480.79.00"),
           ("Proforma Invoice No.", "PF-77"), ("Invoice No.", "CI-1")]
LADING = [("No. of Original B/L", "3"), ("B/L Date", "12-JUN-2026"), ("B/L No.", "NVL-8020676")]


def on_form(form, doc_type, key, answer, tmp_path):
    lines = [(x, 100 + 20 * i, text) for i, line in enumerate(form) for x, text in zip((40, 200), line, strict=True)]
    return check_document(doc_type, {key: answer}, typed(*lines, tmp_path=tmp_path))[key]


@pytest.mark.parametrize("form,doc_type,key,right,wrong", [
    (PACKING, "packing_list", "gross_weight", "12,500.75 KGS",
     ["11,800.00 KGS", "3,900.00 KGS", "25.50", "25.50 KGS", "1"]),
    (PACKING, "packing_list", "net_weight", "11,800.00 KGS", ["12,500.75 KGS", "3,900.00 KGS"]),
    (PACKING, "packing_list", "total_packages", "980 CTNS", ["480 CTNS", "500 CTNS"]),
    (PACKING, "packing_list", "container_numbers", ["MRKU1234567"], [["MEDU7654321"]]),
    (PACKING, "packing_list", "exporter_name", "PT SATU", ["PT DUA"]),
    (PACKING, "packing_list", "importer_name", "PT DUA", ["PT SATU"]),
    (INVOICE, "invoice", "fob_value", "10,000.00", ["12,500.00", "500.00"]),
    (INVOICE, "invoice", "cif_value", "EUR 12,500.00", ["USD 12,500.00", "EUR 10,000.00"]),
    (INVOICE, "invoice", "freight_value", "USD 500.00", ["20.00", "EUR 500.00"]),
    (INVOICE, "invoice", "insurance_value", "20.00", ["500.00"]),
    (INVOICE, "invoice", "incoterms", "CIF JAKARTA", ["FOB"]),
    (INVOICE, "invoice", "document_date", "12-JUN-2026", ["30-JUL-2026"]),
    (INVOICE, "invoice", "hs_codes", ["8480.79.00"], [["021 5551234"]]),
    (INVOICE, "invoice", "invoice_number", "CI-1", ["12-JUN-2026", "PF-77"]),
    (INVOICE, "invoice", "currency", None, ["USD", "EUR"]),
    (LADING, "bill_of_lading", "bl_number", "NVL-8020676", ["3", "12-JUN-2026"]),
], ids=lambda value: value if isinstance(value, str) else "")
def test_a_value_printed_for_something_else_goes_to_a_person(form, doc_type, key, right, wrong, tmp_path):
    if right:
        assert on_form(form, doc_type, key, right, tmp_path).reason is None
    passed = [answer for answer in wrong if on_form(form, doc_type, key, answer, tmp_path).status == "ok"]
    assert passed == []


def test_the_currency_label_decides_between_two_printed_currencies(tmp_path):
    form = [("Currency", "EUR"), ("Freight", "USD 500.00")]
    assert [on_form(form, "invoice", "currency", answer, tmp_path).reason for answer in ("EUR", "USD")] == [
        None, "other_currency"]
    assert on_form([("Freight", "US$ 500.00")], "invoice", "freight_value", "USD 500.00", tmp_path).reason is None


def table(tmp_path, *rows):
    xs = (40, 200, 300, 400)
    return typed(*[(x, 100 + 20 * i, text) for i, row in enumerate(rows) for x, text in zip(xs, row, strict=True) if text],
                 tmp_path=tmp_path)


def test_a_column_total_passes_and_a_line_item_does_not(tmp_path):
    header = ("Container", "Pkgs", "Net Wt (KG)", "Gross Wt (KG)")
    items = [("MRKU1234567", "480 CTNS", "100.5", "200.5"), ("MRKU2345678", "500 CTNS", "110.5", "210.5")]
    whole = table(tmp_path, header, *items, ("TOTAL (2 CNTRS)", "980 CTNS", "211.0", "411.0"))
    no_total = table(tmp_path, header, *items)

    def reasons(pages, *answers):
        keys = ("total_packages", "net_weight", "gross_weight")
        fields = check_document("packing_list", dict(zip(keys, answers, strict=True)), pages)
        return [fields[key].reason for key in keys]

    assert reasons(whole, "980 CTNS", "211.0", "411.0") == [None] * 3
    assert reasons(whole, "980 CTNS", "411.0", "211.0") == [None, "other_number", "other_number"]
    assert reasons(whole, "480 CTNS", "100.5", "210.5") == ["not_the_total"] * 3
    assert reasons(no_total, "480 CTNS", "100.5", "210.5") == ["not_the_total"] * 3


def test_a_label_right_above_its_total(tmp_path):
    pages = typed((40, 100, "Gross Weight"), (40, 111, "12,500.5 KGS"), (200, 100, "Net Weight"), (200, 111, "11,000.5 KGS"),
                  tmp_path=tmp_path)
    right = check_document("packing_list", {"gross_weight": "12,500.5", "net_weight": "11,000.5"}, pages)
    swapped = check_document("packing_list", {"gross_weight": "11,000.5", "net_weight": "12,500.5"}, pages)
    assert [fields[key].reason for fields in (right, swapped) for key in ("gross_weight", "net_weight")] == [
        None, None, "other_number", "other_number"]


def test_a_package_count_beside_a_larger_or_a_total_count_goes_to_a_person(tmp_path):
    for other in (("Pallet 2", "500 CTNS"), ("TOTAL", "980")):
        field = on_form([("Packages", "480 CTNS"), other], "packing_list", "total_packages", "480 CTNS", tmp_path)
        assert field.reason == "not_the_total", other
    fine = [("Packages", "480 CTNS"), ("TOTAL GROSS WEIGHT", "12,500 KGS")]
    assert on_form(fine, "packing_list", "total_packages", "480 CTNS", tmp_path).reason is None


@pytest.mark.parametrize("label,printed,answers", [
    ("Gross Weight", "25.5MT", ["25.5", "25.5 KGS"]), ("Gross Weight", "25.5 M.TONS", ["25.5", "25.5 KGS"]),
    ("Gross Weight", "25.5 MTON", ["25.5", "25.5 KGS"]), ("Gross Weight", "25.5 T", ["25.5", "25.5 KGS"]),
    ("Gross Weight", "56,000 CWT", ["56,000", "56,000 KGS"]), ("G.W.(LBS)", "35,825.50", ["35,825.50", "35,825.50 KGS"]),
    ("GROSS WT/LBS", "35,825.50", ["35,825.50", "35,825.50 KGS"]), ("GROSS WEIGHT(LB)", "35,825.50", ["35,825.50"]),
    ("Gross Weight", "35,825.50", ["35,825.50 KGS"]),  # the model made the unit up
])
def test_a_weight_in_another_unit_is_never_taken_as_kilograms(label, printed, answers, tmp_path):
    for answer in answers:
        field = on_form([(label, printed)], "bill_of_lading", "gross_weight", answer, tmp_path)
        assert (field.value, field.reason) == (None, "weight_unit"), answer


@pytest.mark.parametrize("printed", ["TGHU7654321", "TGHU 7654321", "TGHU 765432-1", "TGHU-765432 1", "TGHU7654321/SL001234"])
def test_a_printed_container_that_is_not_in_the_answer_is_reported(printed, tmp_path):
    form = [("Container", "MRKU1234567"), ("", printed)]
    field = on_form(form, "packing_list", "container_numbers", ["MRKU1234567"], tmp_path)
    both = on_form(form, "packing_list", "container_numbers", ["MRKU1234567", "TGHU7654321"], tmp_path)

    assert (field.value, field.reason, both.reason) == (["MRKU1234567"], "container_missing", None)


def test_a_bl_number_or_a_seal_is_not_a_missing_container(tmp_path):
    form = [("Container", "MRKU1234567"), ("B/L No.", "MEDU7654321"), ("", "SEAL 1234567")]
    assert on_form(form, "packing_list", "container_numbers", ["MRKU1234567"], tmp_path).reason is None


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
    # What code cannot see: a name with its address, and the only net weight of a document that prints no net total.
    assert [key for _, key, _ in passed["base-dev"]] == ["importer_name", "net_weight"]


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


@pytest.mark.parametrize("key,text", [("insurance_value", ".50"), ("gross_weight", ".75 KG"), ("cif_value", "USD .50")])
def test_no_leading_decimal_is_lost(key, text):
    from src.modules.extraction.checks import EditRefused, edited_value

    with pytest.raises(EditRefused):
        edited_value(key, text)
    doc = "packing_list" if key == "gross_weight" else "invoice"
    result = check_document(doc, {key: text}, PHOTO)[key]
    assert result.value is None and result.reason


def test_bare_amount_retains_printed_currency(tmp_path):
    field = on_form([("Currency", "EUR"), ("Freight", "USD 500.00")], "invoice", "freight_value", "500.00", tmp_path)
    assert field.note == "USD"
