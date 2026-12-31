import asyncio

import pytest
from eval import run, score


def test_page_model_selection_preserves_original_page_kind(monkeypatch):
    from src.modules.extraction.pages import Page

    monkeypatch.setattr(run.settings, "OLMOCR_TYPED_MODEL", "typed")
    base = run.settings.OLMOCR_MODEL
    for kind, expected in (("image", base), ("text", "typed")):
        page = Page(1, "", b"image", kind)
        assert [run.RoutingProvider("invoice", mode).model_for(page)
                for mode in ("base", "adapter", "current")] == [base, "typed", expected]
        assert page.kind == kind


def test_cost_requires_complete_real_token_usage_and_both_prices():
    pages = [{'input_tokens': 1000, 'output_tokens': 500}, {'input_tokens': 2000, 'output_tokens': 1000}]
    assert score.routing_cost(pages, 2.0, 4.0) == pytest.approx(0.012)
    assert score.routing_cost(pages, None, 4.0) is None
    assert score.routing_cost([{'input_tokens': None, 'output_tokens': 3}], 2.0, 4.0) is None
    assert score.routing_cost([], 2.0, 4.0) is None


def test_routing_reports_only_matched_successes_and_records_failures(monkeypatch):
    monkeypatch.setattr(run.settings, 'EXTRACTION_PROVIDER', 'olmocr')
    monkeypatch.setattr(run.settings, 'OLMOCR_TYPED_MODEL', 'adapter')
    batches = [{'id': '1', 'tags': ['clean'], 'documents': []},
               {'id': '2', 'tags': ['noisy'], 'documents': []}]
    monkeypatch.setattr(run, 'golden_set', lambda: batches)
    async def run_batch(batch, mode):
        if mode == 'adapter' and batch['id'] == '2':
            return {'id': batch['id'], 'tags': batch['tags'], 'status': 'failed', 'error': 'provider_timeout'}
        return {'id': batch['id'], 'tags': batch['tags'], 'status': 'ok', 'fields': [
            {'key': 'currency', 'correct': True, 'flagged': False}],
            'valid': True, 'blocked': False, 'seconds': 1, 'documents': []}
    monkeypatch.setattr(run, '_routing_batch', run_batch)
    result = run.routing()
    for mode in ('base', 'adapter', 'current'):
        assert result['strategies'][mode]['categories']['clean']['batches'] == 1
        assert result['strategies'][mode]['categories'].get('noisy') is None
    assert result['strategies']['adapter']['failures'][0]['id'] == '2'
    assert result['matched_batch_ids'] == ['1']


def test_routing_rejects_stub_and_missing_adapter(monkeypatch):
    monkeypatch.setattr(run.settings, 'EXTRACTION_PROVIDER', 'stub')
    with pytest.raises(SystemExit, match='olmocr'):
        run.routing()
    monkeypatch.setattr(run.settings, 'EXTRACTION_PROVIDER', 'olmocr')
    monkeypatch.setattr(run.settings, 'OLMOCR_TYPED_MODEL', '')
    with pytest.raises(SystemExit, match='adapter'):
        run.routing()


def test_real_golden_flow_with_mocked_provider(monkeypatch):
    from src.modules.extraction.schema import Extraction, FieldValue

    batch = run.golden_set()[0]
    labels = {row['doc_type']: row['answer'] for row in batch['documents']}

    class Provider:
        def __init__(self, doc_type, strategy):
            self.doc_type = doc_type

        async def extract(self, pages):
            return Extraction({key: FieldValue(value, page=1) for key, value in labels[self.doc_type].items()},
                              tuple({'model': 'mock', 'result': 'ok', 'input_tokens': 5, 'output_tokens': 2}
                                    for page in pages))

    monkeypatch.setattr(run, 'RoutingProvider', Provider)
    result = asyncio.run(run._routing_batch(batch, 'base'))
    assert result['status'] == 'ok'
    assert len(result['documents']) == 3
    assert result['fields']
    assert all(doc['page_metrics'][0]['model'] == 'mock' for doc in result['documents'])


def test_provider_failure_cannot_be_scored(monkeypatch):
    from src.modules.extraction.schema import Extraction

    class Provider:
        def __init__(self, doc_type, strategy):
            self.doc_type = doc_type

        async def extract(self, pages):
            return Extraction.failed(self.doc_type, 'provider_timeout')

    monkeypatch.setattr(run, 'RoutingProvider', Provider)
    result = asyncio.run(run._routing_batch(run.golden_set()[0], 'base'))
    assert result['status'] == 'failed'
    assert result['error'] == 'provider_timeout'
    assert 'fields' not in result


def test_comparison_requires_distinct_models(monkeypatch):
    monkeypatch.setattr(run.settings, "EXTRACTION_PROVIDER", "olmocr")
    monkeypatch.setattr(run.settings, "OLMOCR_TYPED_MODEL", run.settings.OLMOCR_MODEL)
    monkeypatch.setattr(run, "golden_set", lambda: [])
    with pytest.raises(SystemExit, match="distinct"):
        run.routing()
