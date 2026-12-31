"""Is the batch ready for approval? Blocked while a rule with severity ERROR fails or a field waits for a person."""

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

from sqlalchemy.orm import Session

from ...config import REPO, settings
from ..extraction import service as extraction
from ..intake import service as intake
from .rules import (
    KINDS,
    BatchData,
    DocumentEvidence,
    FieldEvidence,
    FieldRef,
    Finding,
    Severity,
    item_findings,
    tariff_findings,
)
from .rules import compact_review as compact_shadow


@dataclass(frozen=True)
class Readiness:
    status: Literal["blocked", "ready"]
    open_fields: list[FieldRef]
    findings: list[Finding]
    compact_review: bool = False
    reasons: list[str] = field(default_factory=list)


def batch_data(rows: Iterable[tuple[intake.Document, extraction.Field]]) -> BatchData:
    """From the stored fields, as extraction.fields_of() gives them. A field without a row is open."""
    pairs = list(rows)
    fields = {FieldRef(document.doc_type, field.key): field for document, field in pairs}
    expected = [FieldRef(doc_type, key) for doc_type, keys in extraction.KEYS.items() for key in keys]
    expected.extend(ref for ref in fields if ref.key == "line_items")
    documents: dict[str, DocumentEvidence] = {}
    for document, _ in pairs:
        kinds = getattr(document, "page_kinds", None)
        page_kinds = tuple(kinds) if isinstance(kinds, (list, tuple)) else None
        evidence = DocumentEvidence(mime=document.mime, warning=document.warning, page_kinds=page_kinds)
        if previous := documents.get(document.doc_type):
            evidence = DocumentEvidence(
                mime=previous.mime if previous.mime == evidence.mime else None,
                warning=previous.warning or evidence.warning,
                page_kinds=previous.page_kinds if previous.page_kinds == evidence.page_kinds else None)
        documents[document.doc_type] = evidence
    return BatchData(
        values={ref: field.value for ref, field in fields.items()},
        open_fields=[ref for ref in expected if ref not in fields or fields[ref].review_status == "needs_check"
                     or (fields[ref].value is None and not extraction.may_be_empty(ref.doc_type, ref.key))],
        documents=documents,
        evidence={FieldRef(document.doc_type, field.key):
                  FieldEvidence(source=field.source, page=field.page, reason=field.reason, note=field.note, status=field.status)
                  for document, field in pairs})


def load_rules() -> dict:
    content = (REPO / settings.VALIDATION_RULES_PATH).read_text(encoding="utf-8")
    return json.loads(content, parse_float=Decimal)


def validate(batch: BatchData) -> list[Finding]:
    """What the active rules found, in the order of the file."""
    config = load_rules()
    findings = [finding for rule in config["rules"] if rule["active"] for finding in KINDS[rule["type"]](rule, batch)]
    if any(ref.key == "line_items" for ref in batch.values):
        findings.extend(item_findings(config["line_items"], batch))
    if settings.BTKI_PATH:
        findings.extend(tariff_findings(config["tariff"], batch, REPO / settings.BTKI_PATH))
    return findings


def readiness(findings: list[Finding], batch: BatchData) -> Readiness:
    blocked = batch.open_fields or any(finding.severity == Severity.ERROR for finding in findings)
    status: Literal["blocked", "ready"] = "blocked" if blocked else "ready"
    compact, reasons = compact_shadow(load_rules().get("compact_review", {}), batch, findings, status == "ready")
    return Readiness(status, batch.open_fields, findings, compact, reasons)


def readiness_of(session: Session, batch: intake.Batch) -> Readiness:
    if batch.status == "extracting":  # what is stored now is not checked yet
        return Readiness("blocked", [], [], False, ["The batch is still being extracted."])
    data = batch_data(extraction.fields_of(session, batch))
    return readiness(validate(data), data)
