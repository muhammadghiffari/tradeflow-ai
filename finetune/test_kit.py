import json
from decimal import Decimal

import pytest

from make_data import LABELS, WORDS, build
from schema import KEYS
from score import judge, number, parse, score


@pytest.mark.parametrize("text,value", [("12.500,75 KGS", "12500.75"), ("USD 12,500.75", "12500.75"), ("12 500.75", "12500.75"), ("9750", "9750"), ("1.234", "1234"), ("480 CTNS", "480"), ("15290.0", "15290")])
def test_number(text, value):
    assert number(text) == Decimal(value)


@pytest.mark.parametrize("key,truth,predicted,result", [
    ("bl_number", "MAEU-CT-08842", "MAEU", "wrong"), ("bl_number", "MAEU-CT-08842", "maeu ct 08842", "right"),
    ("gross_weight", "12.500,75 KGS", "12500.75", "right"), ("gross_weight", "12.500,75 KGS", "1250075", "wrong"),
    ("importer_nib", None, "8120012345678", "invented"), ("importer_nib", "8120012345678", None, "missing"), ("importer_nib", None, None, "right"),
    ("container_numbers", ["ABCU 1234567", "KSTU7654321"], ["KSTU7654321", "ABCU1234567"], "right"), ("container_numbers", ["ABCU1234567", "KSTU7654321"], ["ABCU1234567"], "wrong"),
    ("bl_date", "12-JUN-2026", "2026-06-12", "right"), ("bl_date", "03/04/2025", "2025-04-03", "right")])
def test_judge(key, truth, predicted, result):
    assert judge(key, truth, predicted) == result


def test_broken_json_scores_zero():
    labels = [{"image": "a", "doc_type": "invoice", "answer": {k: None for k in KEYS["invoice"]}}]
    fields, valid = score(labels, {"a": "sorry, I cannot"}); assert valid == 0 and set(fields.values()) == {"wrong"}
    assert parse('```json\n{"a": 1}\n```') == {"a": 1}


def test_splits_do_not_share_names_or_labels():
    for k in WORDS["train"]:
        assert not set(WORDS["train"][k]) & set(WORDS["dev"][k])
    assert all(not set(train) & set(dev) for train, dev in LABELS.values())


def test_data_is_repeatable(tmp_path):
    build(tmp_path / "a", "train", 6, 7); build(tmp_path / "b", "train", 6, 7)
    a, b = [(tmp_path / x / "train.jsonl").read_text() for x in "ab"]; assert a == b
    for row in map(json.loads, a.splitlines()):
        assert list(row["answer"]) == KEYS[row["doc_type"]]
