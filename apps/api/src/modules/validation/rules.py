"""The kinds of rules. What each rule checks, and how strictly, is in packages/db/validation_rules.json."""

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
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
class DocumentEvidence:
    mime: str | None
    warning: str | None = None
    page_kinds: tuple[str, ...] | None = None


@dataclass(frozen=True)
class FieldEvidence:
    source: str | None
    page: int | None
    reason: str | None = None
    note: str | None = None
    status: str | None = None


@dataclass(frozen=True)
class BatchData:
    """The three documents as they are now, with the corrections of a person."""

    values: dict[FieldRef, Any]  # in the fixed forms of extraction/checks.py; null is left out or None
    open_fields: list[FieldRef]  # still waiting for a person
    documents: dict[str, DocumentEvidence] = field(default_factory=dict)
    evidence: dict[FieldRef, FieldEvidence] = field(default_factory=dict)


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


def _package_unit(rule: dict, batch: BatchData) -> Iterator[Finding]:
    refs = _places(rule["fields"][0])
    values = [_value(batch, ref) for ref in refs]
    if all(values):
        families = {_PACKAGE_FAMILIES.get(value.split()[-1].upper()) for value in values}
        if len(families) > 1 and "PACKAGE" in families:
            yield Finding(rule["id"], Severity(rule["generic_severity"]), refs, rule["generic_description"])
        elif None in families or len(families) != 1:
            yield _finding(rule, refs, rule["description"])


def _weight_order(rule: dict, batch: BatchData) -> Iterator[Finding]:
    refs = [FieldRef("packing_list", key) for key in rule["fields"]]
    net, gross = (_number(batch, ref) for ref in refs)
    if net is None or gross is None:
        yield _not_checked(rule, [ref for ref in refs if _number(batch, ref) is None])
    elif net > gross:
        yield _finding(rule, refs, rule["description"])


def _currency(rule: dict, batch: BatchData) -> Iterator[Finding]:
    currency, *amounts = [FieldRef("invoice", key) for key in rule["fields"]]
    wrong = [ref for ref in amounts if (proof := batch.evidence.get(ref)) and proof.note
             and proof.note != _value(batch, currency) and _value(batch, ref) is not None]
    if wrong:
        yield _finding(rule, [currency, *wrong], rule["description"])


KINDS = {"package_unit": _package_unit, "weight_order": _weight_order, "currency": _currency,
         "regex": _regex, "sum": _sum, "same_number": _same_number, "same_value": _same_value}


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


# --- compact review (D98) ---

_PACKAGE_FAMILIES = {
    "CTN": "CARTON", "CTNS": "CARTON", "CARTON": "CARTON", "CARTONS": "CARTON",
    "PKG": "PACKAGE", "PKGS": "PACKAGE", "PACKAGE": "PACKAGE", "PACKAGES": "PACKAGE",
    "PLT": "PALLET", "PLTS": "PALLET", "PALLET": "PALLET", "PALLETS": "PALLET",
}


def compact_review(config: dict, batch: BatchData, findings: list[Finding], ready: bool) -> tuple[bool, list[str]]:
    """Display eligibility only. Approval is always a separate action."""
    if not config.get("enabled", True):
        return False, ["Compact review is disabled in validation_rules.json."]
    reasons: list[str] = []
    if any(ref.key == "line_items" for ref in batch.values):
        reasons.append("Review the item rows in full.")
    _compact_evidence(config, batch, reasons)
    _compact_findings(config, findings, reasons)
    _compact_measurements(config, batch, reasons)
    if not ready and not reasons:
        reasons.append("Batch is not ready for approval.")
    return not reasons, reasons


def _compact_evidence(config: dict, batch: BatchData, reasons: list[str]) -> None:
    document_issues = []
    for doc_type in extraction.KEYS:
        document = batch.documents.get(doc_type)
        if document is None:
            document_issues.append(f"{doc_type}: metadata missing")
            continue
        if config.get("require_pdf", True) and document.mime != "application/pdf":
            document_issues.append(f"{doc_type}: mime is {document.mime!r}, not application/pdf")
        if document.warning:
            document_issues.append(f"{doc_type}: scan warning {document.warning!r}")
        if config.get("require_text_layer", True):
            kinds = document.page_kinds
            if not isinstance(kinds, tuple) or not kinds or any(not isinstance(kind, str) for kind in kinds):
                document_issues.append(f"{doc_type}: all-page metadata missing")
            elif any(kind != "text" for kind in kinds):
                pages = ", ".join(str(number) for number, kind in enumerate(kinds, 1) if kind != "text")
                label = "mixed text and image" if any(kind == "text" for kind in kinds) else "scanned or image"
                document_issues.append(f"{doc_type}: {label} pages in all-page metadata ({pages})")
    if document_issues:
        reasons.append("Text metadata is not complete for a digital PDF: " + "; ".join(document_issues) + ".")

    field_issues = []
    for doc_type, keys in extraction.KEYS.items():
        for key in keys:
            ref = FieldRef(doc_type, key)
            evidence = batch.evidence.get(ref)
            if evidence is None:
                field_issues.append(f"{doc_type}.{key}: metadata missing")
                continue
            problems = []
            if config.get("require_text_layer", True):
                if evidence.source is None:
                    problems.append("source missing")
                elif evidence.source != "text_layer":
                    problems.append(f"source is {evidence.source}, not text_layer")
            if config.get("require_page_metadata", True) and (
                    not isinstance(evidence.page, int) or isinstance(evidence.page, bool) or evidence.page < 1):
                problems.append("page missing")
            elif config.get("require_page_metadata", True):
                document = batch.documents.get(doc_type)
                if document and document.page_kinds and evidence.page > len(document.page_kinds):
                    problems.append("page out of range")
            if evidence.status != "ok" or _value(batch, ref) is None:
                problems.append("value missing or already reviewed")
            if evidence.reason:
                problems.append(f"reason is {evidence.reason}")
            if problems:
                field_issues.append(f"{doc_type}.{key}: {', '.join(problems)}")
    if field_issues:
        reasons.append("Text evidence metadata is missing or from an image/scan/mixed page: "
                       + "; ".join(field_issues) + ".")


def _compact_findings(config: dict, findings: list[Finding], reasons: list[str]) -> None:
    rejected = {str(severity).upper() for severity in config.get("reject_severities", ["WARNING", "NOT_CHECKED"])}
    for finding in findings:
        severity = str(finding.severity).upper()
        if severity == Severity.ERROR or severity in rejected:
            reasons.append(f"{finding.rule_id} {severity}: {finding.message}")


def _compact_measurements(config: dict, batch: BatchData, reasons: list[str]) -> None:
    _compact_weight(config, batch, reasons)
    _compact_packages(config, batch, reasons)
    _compact_cif(config, batch, reasons)
    _compact_containers(config, batch, reasons)


def _compact_weight(config: dict, batch: BatchData, reasons: list[str]) -> None:
    refs = _places("gross_weight")
    numbers = {ref: _number(batch, ref) for ref in refs}
    if len(refs) < 2 or any(number is None for number in numbers.values()):
        reasons.append("Gross weight is missing for the exact weight check.")
        return
    if _outside_tolerance(list(numbers.values()), config.get("weight_tolerance_pct", 0)):
        said = ", ".join(f"the {_document(ref)} says {_value(batch, ref)}" for ref in refs)
        reasons.append(f"Gross weight must match with zero difference for compact review: {said}.")


def _compact_packages(config: dict, batch: BatchData, reasons: list[str]) -> None:
    refs = _places("total_packages")
    parsed: dict[FieldRef, tuple[Decimal, str] | None] = {}
    for ref in refs:
        raw = _value(batch, ref)
        parts = raw.split() if isinstance(raw, str) else []
        number = _number(batch, ref)
        parsed[ref] = (number, parts[1].upper()) if len(parts) == 2 and number is not None else None
    if len(refs) < 2 or any(item is None for item in parsed.values()):
        reasons.append("Package count and unit are missing for the exact package check.")
        return
    items = [item for item in parsed.values() if item is not None]
    if _outside_tolerance([number for number, _ in items], config.get("package_tolerance_pct", 0)):
        said = ", ".join(f"the {_document(ref)} says {_value(batch, ref)}" for ref in refs)
        reasons.append(f"Package count must match with zero difference for compact review: {said}.")
    if config.get("same_package_unit", True):
        families = {_PACKAGE_FAMILIES.get(unit) for _, unit in items}
        if None in families or len(families) != 1:
            said = ", ".join(f"the {_document(ref)} says {_value(batch, ref)}" for ref in refs)
            reasons.append(f"Package unit must be the same for compact review: {said}.")


def _compact_cif(config: dict, batch: BatchData, reasons: list[str]) -> None:
    if not config.get("exact_cif", True):
        return
    refs = {key: FieldRef("invoice", key) for key in ("cif_value", "fob_value", "freight_value", "insurance_value")}
    numbers = {key: _number(batch, ref) for key, ref in refs.items()}
    if any(number is None for number in numbers.values()):
        reasons.append("CIF cannot be checked exactly for compact review: CIF, FOB, freight or insurance is missing.")
        return
    expected = numbers["fob_value"] + numbers["freight_value"] + numbers["insurance_value"]
    if numbers["cif_value"] != expected:
        reasons.append(f"CIF must equal FOB + freight + insurance exactly in Decimal for compact review: "
                       f"{numbers['cif_value']} != {expected}.")


def _compact_containers(config: dict, batch: BatchData, reasons: list[str]) -> None:
    if not config.get("container_check_digit", True):
        return
    numbers = set()
    for ref in _places("container_numbers"):
        value = _value(batch, ref)
        if isinstance(value, list):
            numbers.update(value)
        elif isinstance(value, str):
            numbers.add(value)
    if not numbers:
        reasons.append("Container number is missing for the ISO 6346 check digit check.")
        return
    invalid = []
    for number in sorted(numbers):
        expected = _container_check_digit(number)
        if expected is None or int(number[-1]) != expected:
            invalid.append(f"{number} (expected {expected})")
    if invalid:
        reasons.append("Container number has an invalid ISO 6346/BIC prefix or check digit: " + ", ".join(invalid) + ".")


def _outside_tolerance(numbers: list[Decimal], tolerance_pct: Any) -> bool:
    if len(set(numbers)) <= 1:
        return False
    tolerance = Decimal(str(tolerance_pct))
    if tolerance == 0:
        return True
    return (max(numbers) - min(numbers)) * 100 > tolerance * max(numbers)


def _container_check_digit(number: str) -> int | None:
    if not re.fullmatch(r"[A-Z]{3}U[0-9]{7}", number):
        return None
    values = {str(digit): digit for digit in range(10)}
    value = 10
    for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        while value % 11 == 0:
            value += 1
        values[letter] = value
        value += 1
    total = sum(values[char] * (2 ** index) for index, char in enumerate(number[:10]))
    remainder = total % 11
    return 0 if remainder == 10 else remainder


def item_findings(rule: dict, batch: BatchData) -> Iterator[Finding]:
    from decimal import localcontext

    invoice, packing = [FieldRef(kind, "line_items") for kind in ("invoice", "packing_list")]
    rows, packed = _value(batch, invoice), _value(batch, packing)
    fob, currency, codes = [FieldRef("invoice", key) for key in ("fob_value", "currency", "hs_codes")]
    if not rows or not packed:
        yield _finding(rule, [invoice if not rows else packing], "Complete both item lists.")
        return
    with localcontext() as context:
        context.prec = 42
        if any(Decimal(r["quantity"]) * Decimal(r["unit_price"]) != Decimal(r["amount"]) for r in rows):
            yield _finding(rule, [invoice], "Each quantity times its unit price must equal its amount.")
        if sum(Decimal(r["amount"]) for r in rows) != _number(batch, fob):
            yield _finding(rule, [invoice, fob], "Item amounts must sum to the invoice FOB value.")
        if any(r["currency"] != _value(batch, currency) for r in rows):
            yield _finding(rule, [invoice, currency], "Check the currency of every item.")
        if {r["hs_code"] for r in rows} != {re.sub(r"\D", "", code) for code in _value(batch, codes) or []}:
            yield _finding(rule, [invoice, codes], "Check the tariff codes against the invoice items.")

        def totals(items):
            result = {}
            for row in items:
                key = (row["sku"], row["unit"])
                result[key] = result.get(key, 0) + Decimal(row["quantity"])
            return result
        if totals(rows) != totals(packed):
            yield _finding(rule, [invoice, packing], "Match quantities by SKU and unit across both documents.")


def tariff_findings(rule: dict, batch: BatchData, path) -> Iterator[Finding]:
    import json
    from datetime import date, datetime
    from zoneinfo import ZoneInfo

    ref = FieldRef("invoice", "hs_codes")
    today = datetime.now(ZoneInfo("Asia/Jakarta")).date()
    try:
        versions = json.loads(path.read_text(encoding="utf-8"))
        [active] = [v for v in versions if date.fromisoformat(v["start"]) <= today <= date.fromisoformat(v["end"])]
        codes = active["codes"]
        if not active["version"] or not isinstance(codes, list) or not codes or not all(
                isinstance(c, str) and re.fullmatch("[0-9]{8}", c) for c in codes):
            raise ValueError
    except (OSError, ValueError, TypeError, KeyError):
        yield _finding(rule, [ref], "No unique valid BTKI edition for today. Check the reference file.")
        return
    if any(re.sub(r"\D", "", code) not in codes for code in _value(batch, ref) or []):
        yield _finding(rule, [ref], f"Code absent from BTKI edition {active['version']}.")
