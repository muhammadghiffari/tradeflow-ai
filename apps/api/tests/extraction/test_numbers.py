from decimal import Decimal

import pytest

from src.ai.nodes.extract import _extract_digital_text_fields
from src.ai.nodes.fallback_ocr import _rule_based_candidates
from src.ai.nodes.validate import validation_node
from src.modules.extraction.numbers import parse_number
from src.services.ocr_engine_svc import extract_ceisa_fields_from_text


@pytest.mark.parametrize("text,value,ambiguous", [
    ("12.500,75", "12500.75", False), ("12,500.75", "12500.75", False),
    ("12500.75", "12500.75", False), ("11,603.000", "11603.000", False),
    ("1.234", "1234", True), ("1,234", "1234", True), ("USD 9 750,00", "9750.00", False),
    ("", None, False), ("N/A", None, False), ("-5", None, False),
    ("1.234.567", "1234567", False), ("1,234,567.89", "1234567.89", False),
    ("672 700.68", "672700.68", False), ("1.250,50 KGS", "1250.50", False),
    ("21.585", "21585", True), ("12 500", "12500", True),
    ("0.585", "0.585", False), ("1234.567", "1234.567", False), ("Rp.500", "500", False),
    # unsafe: something numeric is there, but no value may be taken from it
    ("13.600.00", None, True), ("1,23.45", None, True), ("12%", None, True),
    ("(500)", None, False), ("(1.250,50)", None, False), ("USD (500.00)", None, False),
    ("\u2212500", None, False), ("\u2013 12.500,75", None, False),
    ("480 CTNS / 3 PALLETS", None, True), ("42 1", None, True), (".5", None, True),
])
def test_parse_number(text, value, ambiguous):
    result = parse_number(text)

    assert result.value == (None if value is None else Decimal(value))
    assert str(result.value) == str(value)
    assert result.ambiguous is ambiguous


@pytest.mark.parametrize("text,field,value", [
    ("CIF USD 9 750,00", "cif_value", 9750.0),
    ("Gross Weight: 12.500,75 KGS", "gross_weight", 12500.75),
    ("Total Packages: 1.234", "total_packages", 1234),
])
def test_ocr_text_values_are_not_truncated(text, field, value):
    assert extract_ceisa_fields_from_text(text)[field] == value


def test_ocr_text_reports_ambiguous_and_drops_malformed():
    flags: set[str] = set()

    fields = extract_ceisa_fields_from_text("Total Packages: 1,234\nCIF USD 13.600.00", flags)

    assert fields["total_packages"] == 1234
    assert "cif_value" not in fields
    assert flags == {"total_packages", "cif_value"}


def test_rule_based_candidates_flag_the_document():
    doc = {"raw_text": "Gross Weight: 21.585 KGS"}

    assert _rule_based_candidates(doc)["fields"]["gross_weight"] == 21585.0
    assert doc["ambiguous_fields"] == ["gross_weight"]


def test_digital_text_parser_does_not_truncate_dotted_package_total():
    doc = {"doc_type": "bill_of_lading", "raw_text": "TOTAL: 1.234 CTNS 9 750,00 KGS"}

    fields = _extract_digital_text_fields(doc)

    assert (fields["total_packages"], fields["gross_weight"]) == (1234, 9750.0)
    assert doc["ambiguous_fields"] == ["total_packages"]


@pytest.mark.asyncio
async def test_ambiguous_number_sends_batch_to_review():
    state = {"batch_id": "b", "documents": [{"ambiguous_fields": ["gross_weight"]}], "combined_data": {}}

    result = await validation_node(state)

    assert result["needs_human_review"] is True
    flagged = [r for r in result["validation_results"] if r["rule_id"] == "AMBIGUOUS_NUMBER"]
    assert flagged[0]["affected_fields"] == ["gross_weight"]
