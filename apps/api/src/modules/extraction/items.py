"""Optional invoice and packing-list rows. The trained header schema stays unchanged."""

import re
from typing import Any

from ...config import settings
from .numbers import parse_number
from .schema import KEYS

COLUMNS = {
    "packing_list": ["sku", "quantity", "unit"],
    "invoice": ["sku", "quantity", "unit", "description", "hs_code", "unit_price", "amount", "currency"],
}


def keys(doc_type: str) -> list[str]:
    if settings.EXTRACT_LINE_ITEMS and doc_type in COLUMNS:
        return [*KEYS[doc_type], "line_items"]
    return KEYS[doc_type]


def clean_items(doc_type: str, rows: Any) -> list[dict[str, str]]:
    if not isinstance(rows, list) or not 1 <= len(rows) <= 200:
        raise ValueError("Enter between 1 and 200 item rows.")
    result = []
    for index, raw in enumerate(rows, 1):
        if not isinstance(raw, dict) or set(raw) != set(COLUMNS[doc_type]) or not all(
                isinstance(v, str) and v.strip() and len(v) <= 300 and v.isprintable() for v in raw.values()):
            raise ValueError(f"Complete all columns of item {index}.")
        row = {k: v.strip() for k, v in raw.items()}
        if doc_type == "invoice":
            row["hs_code"] = re.sub(r"[. ]", "", row["hs_code"])
            for money in ("amount", "unit_price"):
                row[money] = row[money].removeprefix(row["currency"] + " ")
        for key in ("quantity", "unit_price", "amount"):
            if key not in row:
                continue
            text = row[key]
            number = parse_number(text) if re.fullmatch(r"[0-9., ]{1,18}", text) else None
            if not number or number.ambiguous or number.value is None or (key == "quantity" and not number.value):
                raise ValueError(f"Check {key} of item {index}.")
            row[key] = format(number.value, "f")
        if doc_type == "invoice" and not re.fullmatch("[0-9]{8}", row["hs_code"]):
            raise ValueError(f"Check the tariff code of item {index}.")
        result.append(row)
    return result
