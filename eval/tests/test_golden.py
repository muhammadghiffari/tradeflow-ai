import pytest
from eval import run, score


def test_golden_corpus_is_ten_complete_batches():
    batches = run.golden_set()
    assert len(batches) == 10
    assert all({d['doc_type'] for d in batch['documents']} == set(score.KEYS) for batch in batches)
    assert len({d['file'] for batch in batches for d in batch['documents']}) == 30
    assert all((run.REPO / d['file']).read_bytes().startswith(b'%PDF-') for batch in batches for d in batch['documents'])
    assert {'clean', 'noisy', 'stamp', 'multipage', 'anomalies'} <= {tag for b in batches for tag in b['tags']}


def test_metrics_measure_defined_populations_and_ordered_events():
    metrics = score.golden_metrics(
        fields=[{'key': 'gross_weight', 'correct': False, 'flagged': False},
                {'key': 'currency', 'correct': True, 'flagged': False},
                {'key': 'vessel_name', 'correct': False, 'flagged': False},
                {'key': 'net_weight', 'correct': True, 'flagged': True}],
        validation=[{'expected': {'CV016'}, 'actual': {'CV016', 'CV007'}},
                    {'expected': {'CV015'}, 'actual': set()}],
        compact=[{'eligible': True, 'has_error': True}],
        batches=[{'valid': True, 'blocked': True}, {'valid': True, 'blocked': False},
                 {'valid': False, 'blocked': True}],
        seconds=[1, 2, 3, 4],
        events=[{'required': ['upload', 'approve', 'submit'], 'actual': ['upload', 'submit', 'approve']}])
    assert metrics['cfem'] == pytest.approx(2 / 3)
    assert metrics['ner'] == pytest.approx(0.5)
    assert metrics['silent_error_rate'] == pytest.approx(2 / 3)
    assert metrics['frr'] == pytest.approx(0.5)
    assert metrics['validation_precision'] == pytest.approx(0.5)
    assert metrics['validation_recall'] == pytest.approx(0.5)
    assert metrics['false_compact_rate'] == pytest.approx(1)
    assert metrics['atc'] == pytest.approx(2 / 3)
    assert metrics['latency_p95_seconds'] == 4


def test_currency_mismatch_is_labelled():
    assert any('CV017' in batch['expected_findings'] for batch in run.golden_set())


def test_golden_runs_real_checks_with_mock_provider(monkeypatch):
    from src.modules.extraction.schema import Extraction, FieldValue

    class Provider:
        async def extract(self, pages):
            return Extraction({key: FieldValue(None, reason='missing') for key in score.KEYS['invoice']})

    row = {'file': 'eval/fixtures/golden_v1/batch-001-invoice.pdf', 'doc_type': 'invoice'}
    monkeypatch.setattr(run, 'provider_for', lambda *args: Provider())
    result = __import__('asyncio').run(run._ask([row]))[0]
    assert result['pages']
    assert result['checked']['invoice_number']['reason']
    assert 'note' in result['checked']['fob_value']


def test_golden_flow_calls_provider_checks_and_validation(monkeypatch):
    from src.modules.extraction.schema import Extraction, FieldValue

    calls = []

    class Provider:
        def __init__(self, doc_type):
            self.doc_type = doc_type

        async def extract(self, pages):
            calls.append((self.doc_type, len(pages)))
            return Extraction({key: FieldValue(None, reason='missing') for key in score.KEYS[self.doc_type]})

    monkeypatch.setattr(run, 'golden_set', lambda: [run.json.loads(run.GOLDEN.read_text())[0]])
    monkeypatch.setattr(run, 'provider_for', lambda doc_type, sha: Provider(doc_type))
    monkeypatch.setattr(run, 'model_name', lambda: 'mock provider')
    result = run.golden()
    assert {kind for kind, _ in calls} == set(score.KEYS)
    assert len(result['batches'][0]['answers']) == 3
    assert result['batches'][0]['answers'][0]['checked']['bl_number']['reason']
    assert result['scores']['atc'] is None
    assert result["labels_verified"] is False


def test_no_stub_golden_scoring(monkeypatch):
    monkeypatch.setattr(run.settings, 'EXTRACTION_PROVIDER', 'stub')
    with pytest.raises(SystemExit, match='stub'):
        run.ask('golden')


def test_golden_has_scans_and_real_continuations():
    for batch in run.golden_set():
        for doc in batch["documents"]:
            pages = run.read_pages(run.REPO / doc["file"])
            if "noisy" in batch["tags"]:
                assert pages[0].kind == "image"
            if "multipage" in batch["tags"]:
                assert "Item" in pages[0].text and "Item" in pages[1].text
                assert all("Gross KG" in page.text for page in pages)


def test_numeric_scoring_keeps_package_units_and_decimal_scale():
    assert not score.golden_match("total_packages", "100 CTNS", "100 PLTS")
    assert not score.golden_match("gross_weight", "1250 KG", "1.250")
    assert score.golden_match("gross_weight", "1000 KG", "1000.00")


def test_line_f1_counts_duplicates_once_per_row():
    item = {"sku": "A", "quantity": "1"}
    assert score.line_item_f1([item, item], [item]) == pytest.approx(2 / 3)
    assert score.line_item_f1([], []) is None


def test_manifest_covers_per_item_labels():
    rows = [row for batch in run.golden_set() if "multipage" in batch["tags"]
            for row in batch["documents"] if row["doc_type"] == "invoice"]
    assert all(len(row["line_items"]) == 2 for row in rows)
