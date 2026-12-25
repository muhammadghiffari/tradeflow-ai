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
