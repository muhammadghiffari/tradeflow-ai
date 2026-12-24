import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest
from sqlalchemy import select, text

from src.db import session_scope
from src.modules.audit.service import GENESIS, AuditLog, record, row_hash


@pytest.fixture
def company_id(db) -> uuid.UUID:
    with session_scope() as session:
        return session.scalar(text("INSERT INTO companies (name) VALUES ('PT Contoh Fiktif') RETURNING id"))


def rows() -> list[AuditLog]:
    with session_scope() as session:
        return list(session.scalars(select(AuditLog).order_by(AuditLog.id)))


def assert_chain(saved: list[AuditLog]) -> None:
    assert [row.prev_hash for row in saved] == [GENESIS, *(row.hash for row in saved[:-1])]
    assert [row_hash(row) for row in saved] == [row.hash for row in saved]


def test_each_row_stores_what_happened_and_the_hash_of_the_row_before(company_id):
    with session_scope() as session:
        record(session, action="batch.created", actor="operator@example.test", company_id=company_id)
        record(session, action="field.edited", actor="operator@example.test", company_id=company_id,
               before={"gross_weight": None}, after={"gross_weight": "12500.75"})

    saved = rows()

    assert_chain(saved)
    assert [(row.action, row.before, row.after) for row in saved] == [
        ("batch.created", None, None),
        ("field.edited", {"gross_weight": None}, {"gross_weight": "12500.75"}),
    ]
    assert abs((datetime.now(UTC) - saved[0].at).total_seconds()) < 60


@pytest.mark.parametrize("change", [
    {"actor": "x"}, {"action": "x"}, {"before": {"a": 2}}, {"after": None}, {"company_id": uuid.uuid4()},
    {"batch_id": uuid.uuid4()}, {"user_id": uuid.uuid4()}, {"at": datetime(2026, 1, 1, tzinfo=UTC)}, {"prev_hash": "x"},
])
def test_every_column_is_part_of_the_hash(company_id, change):
    with session_scope() as session:
        record(session, action="a", actor="a", company_id=company_id, before={"a": 1}, after={"a": 1})
    row = rows()[0]

    for name, value in change.items():
        setattr(row, name, value)

    assert row_hash(row) != row.hash


def test_hash_still_matches_after_postgres_rewrites_the_json(company_id):
    value = {"z": 1e22, "a": 1.50, "tiny": 1e-7, "nested": [{"b": None, "a": "Müller 株式会社"}]}
    with session_scope() as session:
        record(session, action="a", actor="a", company_id=company_id, after=value)

    with session_scope() as session:
        session.execute(text("SET LOCAL TIME ZONE 'America/New_York'"))
        assert_chain(list(session.scalars(select(AuditLog))))


def test_parallel_writers_keep_one_chain(company_id):
    barrier = threading.Barrier(8)

    def write(writer: int):
        with session_scope() as session:
            session.execute(text("SELECT 1"))
            barrier.wait(timeout=20)
            for n in range(5):
                record(session, action=f"w{writer}.{n}", actor="a", company_id=company_id)
                session.commit()

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(write, range(8)))

    assert len(rows()) == 40
    assert_chain(rows())


def test_a_rolled_back_change_leaves_no_row_and_no_gap_in_the_chain(company_id):
    with session_scope() as session:
        record(session, action="1", actor="a", company_id=company_id)
    with pytest.raises(RuntimeError), session_scope() as session:
        record(session, action="lost", actor="a", company_id=company_id)
        raise RuntimeError
    with session_scope() as session:
        record(session, action="2", actor="a", company_id=company_id)

    assert [row.action for row in rows()] == ["1", "2"]
    assert_chain(rows())
