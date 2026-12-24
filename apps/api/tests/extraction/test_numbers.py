from decimal import Decimal

import pytest

from src.modules.extraction.numbers import parse_field, parse_number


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


@pytest.mark.parametrize("field,text,value,flagged", [
    ("gross_weight", "12.500,75 KGS", 12500.75, False), ("gross_weight", "21.585", 21585.0, True),
    ("total_packages", "1.234", 1234, True), ("cif_value", "13.600.00", None, True),
    ("total_packages", "12.5", None, True),  # half a package
    ("gross_weight", None, None, False),
])
def test_parse_field_flags_what_a_person_must_check(field, text, value, flagged):
    ambiguous: set[str] = set()

    assert parse_field(field, text, ambiguous) == value
    assert ambiguous == ({field} if flagged else set())
