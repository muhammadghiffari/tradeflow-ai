from decimal import Decimal

import pytest

from src.modules.extraction.numbers import parse_number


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
    ("016.250", "16250", True), ("0.500", "0.500", False),
    ("(500)", None, False), ("(1.250,50)", None, False), ("USD (500.00)", None, False),
    ("\u2212500", None, False), ("\u2013 12.500,75", None, False),
    ("480 CTNS / 3 PALLETS", None, True), ("42 1", None, True), (".5", None, True),
])
def test_parse_number(text, value, ambiguous):
    result = parse_number(text)

    assert result.value == (None if value is None else Decimal(value))
    assert str(result.value) == str(value)
    assert result.ambiguous is ambiguous


@pytest.mark.parametrize("amount", ["USD.50", "EUR,75", "USD .50"])
def test_currency_prefix_does_not_hide_a_leading_decimal(amount):
    assert parse_number(amount).value is None
