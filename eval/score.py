"""Scores for every provider: the rules of finetune/score.py, plus text similarity for names."""

import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parents[1] / "apps/api"))

from tests.extraction.dev_set import finetune

_schema, rules, _ = finetune()
KEYS = _schema.KEYS
NAMES = {"exporter_name", "importer_name", "vessel_name", "port_of_loading", "port_of_discharge"}


def similarity(key: str, truth: Any, answer: Any) -> float:
    """ANLS of one field: 1 minus the share of letters to change, and 0 when that is below 0.5."""
    a, b = rules.norm(key, truth), rules.norm(key, answer)
    if a == b:
        return 1.0
    if a is None or b is None:
        return 0.0
    row = list(range(len(b) + 1))  # edit distance, one row at a time
    for i, x in enumerate(a, 1):
        before, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            before, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, before + (x != y))
    share = 1 - row[-1] / max(len(a), len(b))
    return share if share >= 0.5 else 0.0


def judge(label: dict, answer: dict | None) -> dict[str, str]:
    """right, wrong, missing or invented for each field. An unreadable answer (None) is wrong everywhere."""
    return {key: "wrong" if answer is None else rules.judge(key, label["answer"][key], answer.get(key))
            for key in KEYS[label["doc_type"]]}


def report(labels: list[dict], answers: dict[str, dict | None]) -> dict:
    judged = [(label, answers[label["image"]], judge(label, answers[label["image"]])) for label in labels]
    count = Counter(verdict for *_, fields in judged for verdict in fields.values())
    names = [similarity(key, label["answer"][key], answer.get(key)) if answer is not None else 0.0
             for label, answer, fields in judged for key in fields if key in NAMES]
    by_field: dict[str, list[bool]] = {}
    for *_, fields in judged:
        for key, verdict in fields.items():
            by_field.setdefault(key, []).append(verdict == "right")
    return {
        "documents": len(labels), "readable": sum(answer is not None for _, answer, _ in judged),
        "documents_all_right": sum(set(fields.values()) == {"right"} for *_, fields in judged),
        "fields": count.total(), "right": count["right"], "wrong": count["wrong"], "missing": count["missing"],
        "made_up": count["invented"],
        "names_similarity": {"fields": len(names), "average": round(sum(names) / len(names), 3)},
        "right_by_field": {key: f"{sum(right)}/{len(right)}" for key, right in sorted(by_field.items())},
    }



CRITICAL = _schema.NUMBERS | {"bl_number", "importer_npwp", "importer_nib", "hs_codes", "currency", "container_numbers"}


def golden_match(key, expected, checked):
    from decimal import Decimal

    from src.modules.extraction.numbers import parse_number

    if expected is None or checked is None:
        return expected == checked
    if key in _schema.NUMBERS:
        number = parse_number(expected)
        if key == "total_packages" and expected.split()[-1] != checked.split()[-1]:
            return False
        return not number.ambiguous and number.value == Decimal(checked.split()[0])
    if key in _schema.LISTS:
        return sorted(expected) == sorted(checked)
    return expected == checked


def golden_metrics(*, fields: list[dict], validation: list[dict], compact: list[dict], batches: list[dict],
                   seconds: list[float], events: list[dict] | None) -> dict:
    """Undefined rates are null. Audit matching uses the longest ordered subsequence."""
    from math import ceil

    def rate(numerator: int, denominator: int) -> float | None:
        return numerator / denominator if denominator else None

    critical = [f for f in fields if f["key"] in CRITICAL]
    numeric = [f for f in fields if f["key"] in _schema.NUMBERS]
    unflagged = [f for f in fields if not f["flagged"]]
    valid = [b for b in batches if b["valid"]]
    true_positive = sum(len(item["expected"] & item["actual"]) for item in validation)
    predicted = sum(len(item["actual"]) for item in validation)
    expected = sum(len(item["expected"]) for item in validation)
    eligible = [item for item in compact if item["eligible"]]
    matched = required = 0
    for scenario in events or []:
        row = [0] * (len(scenario["actual"]) + 1)
        for wanted in scenario["required"]:
            previous = 0
            for index, actual in enumerate(scenario["actual"], 1):
                before = row[index]
                row[index] = previous + 1 if wanted == actual else max(row[index], row[index - 1])
                previous = before
        matched += row[-1]
        required += len(scenario["required"])
    return {
        "cfem": rate(sum(f["correct"] for f in critical), len(critical)),
        "ner": rate(sum(not f["correct"] for f in numeric), len(numeric)),
        "silent_error_rate": rate(sum(not f["correct"] for f in unflagged), len(unflagged)),
        "frr": rate(sum(b["blocked"] for b in valid), len(valid)),
        "validation_precision": rate(true_positive, predicted),
        "validation_recall": rate(true_positive, expected),
        "false_compact_rate": rate(sum(bool(item["has_error"]) for item in eligible), len(eligible)),
        "atc": rate(matched, required) if events is not None else None,
        "latency_p95_seconds": sorted(seconds)[ceil(len(seconds) * .95) - 1] if seconds else None,
    }


def line_item_f1(expected: list[dict], actual: list[dict]) -> float | None:
    def counts(rows):
        return Counter(tuple(sorted(row.items())) for row in rows)
    matches = (counts(expected) & counts(actual)).total()
    return 2 * matches / (len(expected) + len(actual)) if expected or actual else None


def routing_cost(page_metrics: list[dict], input_price: float | None, output_price: float | None) -> float | None:
    """USD for a document only when every page reports both token counts and both prices exist."""
    import math

    prices = (input_price, output_price)
    if any(isinstance(p, bool) or not isinstance(p, (int, float)) or not math.isfinite(p) or p < 0 for p in prices):
        return None
    if not page_metrics or any(type(page.get(key)) is not int or page[key] < 0
                               for page in page_metrics for key in ("input_tokens", "output_tokens")):
        return None
    return sum(page["input_tokens"] * input_price + page["output_tokens"] * output_price
               for page in page_metrics) / 1_000_000
