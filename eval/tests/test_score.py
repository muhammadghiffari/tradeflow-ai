import json

import pytest
from eval import run
from eval.score import KEYS, report, similarity


def label(**values):
    return {"image": "a", "doc_type": "invoice", "answer": dict.fromkeys(KEYS["invoice"]) | values}


@pytest.mark.parametrize("truth,answer,result", [
    ("PT. ANGIN TIMUR", "pt angin timur", 1.0),
    ("ANGIN", "ANGIM", 0.8),
    ("ANGIN", "LAUT", 0.0),  # below the cut-off of 0.5
    ("PT. ANGIN TIMUR INDONESIA", "PT", 0.0),  # a part of the text earns nothing
    ("ANGIN", None, 0.0),
    (None, "ANGIN", 0.0),
    (None, None, 1.0),
])
def test_similarity_of_names(truth, answer, result):
    assert similarity("importer_name", truth, answer) == pytest.approx(result)


def test_report_counts_wrong_missing_and_made_up_apart():
    labels = [label(invoice_number="INV-1", currency="USD", importer_name="PT ANGIN", cif_value="USD 10.00")]
    result = report(labels, {"a": {"invoice_number": "INV-2", "importer_name": "PT ANGIM", "cif_value": "10",
                                   "importer_nib": "8120012345678"}})
    assert (result["documents"], result["fields"], result["documents_all_right"]) == (1, 13, 0)
    # right: the CIF value and the 8 fields that are empty on both sides
    assert {key: result[key] for key in ("right", "wrong", "missing", "made_up")} == {
        "right": 9, "wrong": 2, "missing": 1, "made_up": 1}
    assert result["names_similarity"] == {"fields": 2, "average": pytest.approx(0.938)}  # 1.0 for the empty exporter


def test_an_unreadable_answer_is_wrong_in_every_field():
    result = report([label()], {"a": None})
    assert (result["readable"], result["right"], result["wrong"]) == (0, 0, 13)


def test_a_document_without_an_answer_stops_the_report():
    with pytest.raises(KeyError):
        report([label()], {})


def test_the_saved_answers_give_the_published_scores():
    results = run.saved()["scores"]
    assert {name: (r["right"], r["fields"], r["made_up"], r["documents_all_right"]) for name, r in results.items()} == {
        "base-dev": (567, 660, 21, 12), "v2-dev": (642, 660, 1, 44),
        "base-smoke": (60, 66, 0, 2), "v2-smoke": (61, 66, 0, 2)}


def test_the_final_test_stays_closed_with_too_few_documents(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "GROUND_TRUTH", tmp_path / "v6.json")
    assert len(run.test_set()) == 5  # the handwritten ones; every picture exists
    with pytest.raises(SystemExit, match="5 of 20 .*15 are missing"):
        run.require_enough(run.test_set())


def test_labels_of_the_owner_are_counted_and_must_be_complete(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "GROUND_TRUTH", tmp_path / "v6.json")
    row = {"file": "eval/integration_fixtures/CIPL_HappyPath_CDP_01/Invoice_ZSI-2026-0614.pdf", "doc_type": "invoice",
           "answer": label()["answer"]}
    run.GROUND_TRUTH.write_text(json.dumps([row]), encoding="utf-8")
    assert len(run.test_set()) == 6
    del row["answer"]["cif_value"]
    run.GROUND_TRUTH.write_text(json.dumps([row]), encoding="utf-8")
    with pytest.raises(SystemExit, match="cif_value"):
        run.test_set()


def test_the_final_test_runs_once_for_each_model(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "RESULTS", tmp_path)
    run.require_first_time("gemini", "m1")
    (tmp_path / "x.json").write_text(json.dumps({"group": "test", "provider": "gemini", "model": "m1"}), encoding="utf-8")
    run.require_first_time("gemini", "m2")
    with pytest.raises(SystemExit, match="x.json"):
        run.require_first_time("gemini", "m1")


def test_recorded_answers_are_not_scored(monkeypatch):
    monkeypatch.setattr(run.settings, "EXTRACTION_PROVIDER", "stub")
    with pytest.raises(SystemExit, match="stub"):
        run.model_name()
