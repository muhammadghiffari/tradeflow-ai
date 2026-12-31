from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.modules import jobs
from src.modules.audit import verify


def test_export_is_exclusive_and_reads_independent_checkpoint(tmp_path):
    path = tmp_path / 'checkpoint.json'
    verify.export_checkpoint(path, {'id': 1, 'hash': 'a'})
    assert verify.read_checkpoint(path) == {'id': 1, 'hash': 'a'}
    with pytest.raises(FileExistsError):
        verify.export_checkpoint(path, {'id': 2, 'hash': 'b'})


def test_renew_rejects_a_lost_lease():
    session = Mock()
    session.execute.return_value.rowcount = 0
    with pytest.raises(jobs.LeaseLost):
        jobs.renew(session, 'job', 'worker', 1, 300)


def test_renew_loop_uses_a_separate_session_and_stops_on_loss(monkeypatch):
    from contextlib import contextmanager
    from threading import Event

    from src import worker

    session = object()
    calls = []

    @contextmanager
    def scope():
        yield session

    def lost(*args):
        calls.append(args)
        raise jobs.LeaseLost()

    class Stop:
        def wait(self, timeout):
            return False

    monkeypatch.setattr(worker, 'session_scope', scope)
    monkeypatch.setattr(worker, 'renew', lost)
    failure = Event()
    worker._renew_loop(Stop(), failure, 'id', 'worker', 2)
    assert failure.is_set()
    assert calls == [(session, 'id', 'worker', 2, worker.LEASE_SECONDS)]


def test_chain_check_refuses_to_export_when_trusted_row_was_removed(tmp_path, monkeypatch):
    from contextlib import contextmanager

    row = SimpleNamespace(id=1, prev_hash=verify.GENESIS, hash='a')

    @contextmanager
    def scope():
        yield SimpleNamespace(scalars=lambda query: [row])

    monkeypatch.setattr(verify, 'session_scope', scope)
    monkeypatch.setattr(verify, 'row_hash', lambda value: value.hash)
    path = tmp_path / 'new.json'
    assert verify.check({"id": 1, "hash": "a"})
    assert not verify.check({"id": 1, "hash": "b"})
    assert not verify.check({'id': 2, 'hash': 'b'}, path)
    assert not path.exists()
