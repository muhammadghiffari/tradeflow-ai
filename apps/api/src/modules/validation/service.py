"""Is the batch ready for approval? Blocked while a rule with severity ERROR fails or a field waits for a person."""

import json
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from sqlalchemy.orm import Session

from ...config import REPO, settings
from ..extraction import service as extraction
from ..intake import service as intake
from .rules import KINDS, BatchData, FieldRef, Finding, Severity


@dataclass(frozen=True)
class Readiness:
    status: Literal["blocked", "ready"]
    open_fields: list[FieldRef]
    findings: list[Finding]


def batch_data(rows: Iterable[tuple[intake.Document, extraction.Field]]) -> BatchData:
    """From the stored fields, as extraction.fields_of() gives them. A field without a row is open."""
    fields = {FieldRef(document.doc_type, field.key): field for document, field in rows}
    expected = [FieldRef(doc_type, key) for doc_type, keys in extraction.KEYS.items() for key in keys]
    return BatchData(
        values={ref: field.value for ref, field in fields.items()},
        open_fields=[ref for ref in expected if ref not in fields or fields[ref].status == "needs_check"])


def validate(batch: BatchData) -> list[Finding]:
    """What the active rules found, in the order of the file."""
    content = (REPO / settings.VALIDATION_RULES_PATH).read_text(encoding="utf-8")
    rules = json.loads(content, parse_float=Decimal)["rules"]
    return [finding for rule in rules if rule["active"] for finding in KINDS[rule["type"]](rule, batch)]


def readiness(findings: list[Finding], batch: BatchData) -> Readiness:
    blocked = batch.open_fields or any(finding.severity == Severity.ERROR for finding in findings)
    return Readiness("blocked" if blocked else "ready", batch.open_fields, findings)


def readiness_of(session: Session, batch: intake.Batch) -> Readiness:
    if batch.status == "extracting":  # what is stored now is not checked yet
        return Readiness("blocked", [], [])
    data = batch_data(extraction.fields_of(session, batch))
    return readiness(validate(data), data)
