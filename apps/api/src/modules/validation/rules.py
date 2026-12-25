"""The kinds of rules. What each rule checks, and how strictly, is in packages/db/validation_rules.json."""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any

from ..extraction import service as extraction
from ..intake import service as intake

_NAMES = {"bl_number": "B/L number", "cif_value": "CIF value", "container_numbers": "container number",
          "fob_value": "FOB value", "hs_codes": "HS code", "importer_nib": "NIB", "importer_npwp": "NPWP",
          "total_packages": "package count"}


class Severity(StrEnum):
    ERROR = "ERROR"  # blocks approval
    WARNING = "WARNING"
    NOT_CHECKED = "NOT_CHECKED"  # a comparison without one of its values


@dataclass(frozen=True)
class FieldRef:
    doc_type: str
    key: str


@dataclass(frozen=True)
class BatchData:
    """The three documents as they are now, with the corrections of a person."""

    values: dict[FieldRef, Any]  # in the fixed forms of extraction/checks.py; null is left out or None
    open_fields: list[FieldRef]  # still waiting for a person


@dataclass(frozen=True)
class Finding:
    rule_id: str
    severity: Severity
    fields: list[FieldRef]
    message: str


def _regex(rule: dict, batch: BatchData) -> Iterator[Finding]:
    ignored = str.maketrans("", "", rule.get("ignore", ""))
    for key in rule["fields"]:
        for ref in _places(key):
            value = _value(batch, ref)
            if value is None:  # the declaration itself needs these values, so this is not only NOT_CHECKED
                yield _finding(rule, [ref], f"Not checked: {_missing(ref)}. {rule['description']}")
                continue
            items = value if isinstance(value, list) else [value]
            bad = [item for item in items if not re.fullmatch(rule["regex"], item.translate(ignored), re.ASCII)]
            if bad:
                yield _finding(rule, [ref], f"The {_document(ref)} says {_name(key)} {_shown(bad)}. {rule['description']}")


def _sum(rule: dict, batch: BatchData) -> Iterator[Finding]:
    for total in _places(rule["total"]):
        parts = [FieldRef(total.doc_type, key) for key in rule["fields"]]
        numbers = {ref: _number(batch, ref) for ref in [total, *parts]}
        if missing := [ref for ref, number in numbers.items() if number is None]:
            yield _not_checked(rule, missing)
            continue
        added = sum(numbers[ref] for ref in parts)
        if _differ([numbers[total], added], rule):
            terms = " + ".join(f"{_name(ref.key)} {_value(batch, ref)}" for ref in parts)
            yield _finding(rule, [total, *parts], f"The {_document(total)} says {_name(total.key)} {_value(batch, total)}, "
                                                  f"but {terms} = {added}. {rule['description']}")


def _same_number(rule: dict, batch: BatchData) -> Iterator[Finding]:
    return _same(rule, batch, _number, lambda numbers: _differ(numbers, rule))


def _same_value(rule: dict, batch: BatchData) -> Iterator[Finding]:
    return _same(rule, batch, _comparable, lambda values: len(set(values)) > 1)


KINDS = {"regex": _regex, "sum": _sum, "same_number": _same_number, "same_value": _same_value}


def _same(rule: dict, batch: BatchData, read: Any, differ: Any) -> Iterator[Finding]:
    for key in rule["fields"]:
        values = {ref: read(batch, ref) for ref in _places(key)}
        if missing := [ref for ref, value in values.items() if value is None]:
            yield _not_checked(rule, missing)
        present = [ref for ref, value in values.items() if value is not None]
        if differ([values[ref] for ref in present]):
            said = "; ".join(f"the {_document(ref)} says {_shown(_value(batch, ref))}" for ref in present)
            subject = f"{_name(key)}s are" if any(isinstance(_value(batch, ref), list) for ref in present) else f"{_name(key)} is"
            yield _finding(rule, present, f"The {subject} not the same: {said}. {rule['description']}")


def _places(key: str) -> list[FieldRef]:
    return [FieldRef(doc_type, key) for doc_type, keys in extraction.KEYS.items() if key in keys]


def _value(batch: BatchData, ref: FieldRef) -> Any:
    """The value, or None when there is nothing in it."""
    value = batch.values.get(ref)
    return value if (value.strip() if isinstance(value, str) else value) else None


def _number(batch: BatchData, ref: FieldRef) -> Decimal | None:
    """The value is stored in one fixed form, "16250.5" or "480 CTNS". It is not read as printed text again: a stored
    16.250 is what the declaration sends, so the rules must compare exactly that."""
    try:
        return Decimal(str(_value(batch, ref) or "").split(" ")[0])
    except InvalidOperation:
        return None


def _comparable(batch: BatchData, ref: FieldRef) -> Any:
    """Letters and digits only, and a list in any order: MAEU-CT-08842 is maeu ct 08842."""
    def form(text: str) -> str:
        return re.sub(r"[\W_]+", "", text).upper()

    value = _value(batch, ref)
    return frozenset(map(form, value)) if isinstance(value, list) else value and form(value)


def _differ(numbers: list[Decimal], rule: dict) -> bool:
    if len(numbers) < 2:
        return False
    return (max(numbers) - min(numbers)) * 100 > rule["tolerance_pct"] * max(numbers)


def _finding(rule: dict, refs: list[FieldRef], message: str) -> Finding:
    return Finding(rule["id"], Severity(rule["severity"]), refs, message)


def _not_checked(rule: dict, missing: list[FieldRef]) -> Finding:
    return Finding(rule["id"], Severity.NOT_CHECKED, missing,
                   f"Not checked: {' and '.join(map(_missing, missing))}. {rule['description']}")


def _missing(ref: FieldRef) -> str:
    return f"the {_document(ref)} has no clear {_name(ref.key)}"


def _document(ref: FieldRef) -> str:
    return intake.DOC_TYPES[ref.doc_type].lower()


def _name(key: str) -> str:
    return _NAMES.get(key) or key.replace("_", " ")


def _shown(value: str | list[str]) -> str:
    return ", ".join(value) if isinstance(value, list) else value
