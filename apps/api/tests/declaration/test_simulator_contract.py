import importlib.util
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

path = Path(__file__).resolve().parents[3] / 'simulator/main.py'
spec = importlib.util.spec_from_file_location('simulator_main', path)
simulator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(simulator)


@pytest.fixture
def client(monkeypatch, tmp_path):
    simulator._submissions.clear()
    simulator._timeout_counts.clear()
    monkeypatch.setattr(simulator, 'STATE_PATH', tmp_path / 'state.json')
    return TestClient(simulator.app)


def payload():
    return {'kodeDokumen': '20', 'ajuNumber': '050100261200000001', 'nomorBl': 'BL-1',
            'tglBl': '2026-06-12', 'nomorInvoice': 'INV-1', 'namaKapal': 'SHIP',
            'voyageNumber': 'V1', 'pelabuhanMuat': 'SINGAPORE', 'pelabuhanBongkar': 'JAKARTA',
            'jumlahKemasan': 1, 'beratKotor': 10, 'beratBersih': 9, 'incoterm': 'CIF',
            'valuta': 'USD', 'nilaiCif': 100, 'entitas': [
                {'tipeEntitas': 'IMPORTIR', 'namaEntitas': 'IMPORT', 'nomorIdentitas': '1234567890123456',
                 'nibEntitas': '1234567890123'}, {'tipeEntitas': 'EKSPORTIR', 'namaEntitas': 'EXPORT'}],
            'barang': [{'seriBarang': 1, 'posTarif': '84713000'}]}


@pytest.mark.parametrize('bad', [[], {}, {'ajuNumber': '1', 'barang': [3]}])
def test_rejects_malformed(client, bad):
    assert client.post('/openapi/document', json=bad).status_code == 422


def test_same_aju_requires_same_payload_and_survives_restart(client):
    body = payload()
    first = client.post('/openapi/document', json=body)
    assert first.status_code == 200
    assert client.post('/openapi/document', json=body).json()['submissionId'] == first.json()['submissionId']
    assert client.post('/openapi/document', json=body | {'nomorBl': 'OTHER'}).status_code == 409
    simulator._submissions.clear()
    simulator.load_state()
    assert client.post('/openapi/document', json=body).json()['submissionId'] == first.json()['submissionId']
