"""The history cannot be rewritten: not by the role of the api and the worker, and not by accident by the owner."""

import subprocess
import sys

import psycopg
import pytest
from sqlalchemy import make_url, select, text
from sqlalchemy.exc import DBAPIError

from src import migrate
from src.config import settings
from src.db import session_scope
from src.modules.audit.service import AuditLog, record, row_hash
from src.modules.audit.verify import check

CHANGES = ["UPDATE audit_log SET actor = 'x'", "UPDATE audit_log SET actor = 'x' WHERE false", "DELETE FROM audit_log",
           "TRUNCATE audit_log", "TRUNCATE companies CASCADE"]


@pytest.fixture
def rows(db):
    """rows(n) adds n rows to the history of a new company."""
    def write(count):
        with session_scope() as session:
            company = session.scalar(text("INSERT INTO companies (name) VALUES ('PT Contoh Fiktif') RETURNING id"))
            for number in range(count):
                record(session, action=f"a{number}", actor="op@example.test", company_id=company, after={"n": number})

    return write


def count():
    with session_scope() as session:
        return len(session.scalars(select(AuditLog.id)).all())


def test_api_and_worker_use_the_role_without_rights(db):
    with session_scope() as session:
        assert session.scalar(text("SELECT session_user")) == "tradeflow_app"
        assert session.execute(text(
            "SELECT rolsuper, rolcreaterole, rolcreatedb, rolbypassrls FROM pg_roles WHERE rolname = session_user"
        )).one() == (False, False, False, False)
        assert session.scalars(text(
            "SELECT privilege_type FROM information_schema.table_privileges "
            "WHERE table_name = 'audit_log' AND grantee = 'tradeflow_app'")).all() == ["SELECT"]
        assert set(session.scalars(text(  # the database gives the number
            "SELECT column_name FROM information_schema.column_privileges "
            "WHERE table_name = 'audit_log' AND grantee = 'tradeflow_app' AND privilege_type = 'INSERT'"
        ))) == {column.name for column in AuditLog.__table__.columns} - {"id"}


@pytest.mark.parametrize("sql", [
    *CHANGES, "DROP TABLE audit_log", "ALTER TABLE audit_log DISABLE TRIGGER ALL", "SET session_replication_role = replica",
    "DROP FUNCTION audit_log_is_append_only() CASCADE", "CREATE TABLE audit_log2 (a int)", "SET ROLE postgres",
    "INSERT INTO audit_log SELECT * FROM audit_log ON CONFLICT (id) DO UPDATE SET actor = 'x'",
    "SELECT setval('audit_log_id_seq', 1)", "SELECT 1 FROM audit_log FOR UPDATE",
    "DELETE FROM reviews", "DELETE FROM submissions", "DELETE FROM schema_migrations", "UPDATE schema_migrations SET name = 'x'"])
def test_the_app_role_is_not_allowed_to(rows, sql):
    rows(2)
    with pytest.raises(DBAPIError, match="permission denied|must be owner"), session_scope() as session:
        session.execute(text(sql))
    assert count() == 2


@pytest.mark.parametrize("sql", CHANGES)
def test_the_owner_is_stopped_by_the_trigger(rows, sql, owner):
    rows(2)
    with pytest.raises(psycopg.errors.RaiseException, match="append-only"), owner.transaction():
        owner.execute("SET LOCAL session_replication_role = origin")  # the test fixture switches the trigger off
        owner.execute(sql)
    assert count() == 2


# --- the check command ---

def test_an_untouched_history_passes_and_names_its_last_row(rows, capsys):
    rows(3)
    assert check() is True
    with session_scope() as session:
        last = session.scalars(select(AuditLog).order_by(AuditLog.id.desc())).first()
    printed = capsys.readouterr().out
    assert "3 rows" in printed and f"{last.id} {last.hash}" in printed


def test_an_empty_history_says_that_it_is_empty(db, capsys):
    assert check() is True
    assert "0 rows" in capsys.readouterr().out


@pytest.mark.parametrize("sql,first", [
    ("UPDATE audit_log SET actor = 'somebody else' WHERE id = 3", 3),
    ("UPDATE audit_log SET after = '{\"n\": 7}' WHERE id = 3", 3),
    ("UPDATE audit_log SET at = at - interval '1 second' WHERE id = 5", 5),
    ("UPDATE audit_log SET hash = repeat('0', 64) WHERE id = 3", 3),
    ("DELETE FROM audit_log WHERE id = 1", 2),
    ("DELETE FROM audit_log WHERE id = 3", 4),
    ("DELETE FROM audit_log WHERE id IN (2, 3)", 4),
    ("UPDATE audit_log SET id = CASE id WHEN 2 THEN 103 ELSE 102 END WHERE id IN (2, 3);"
     "UPDATE audit_log SET id = id - 100 WHERE id > 100", 2),  # two rows changed places
])
def test_a_changed_deleted_or_moved_row_is_found(rows, owner, capsys, sql, first):
    rows(5)
    owner.execute(sql)
    assert check() is False
    assert f"row {first} " in capsys.readouterr().out


def test_a_changed_row_with_a_new_hash_is_found_at_the_next_row(rows, owner, capsys):
    rows(3)
    with session_scope() as session:
        row = session.get_one(AuditLog, 2)
        session.expunge(row)
    row.actor = "somebody else"
    owner.execute("UPDATE audit_log SET actor = %s, hash = %s WHERE id = 2", (row.actor, row_hash(row)))
    assert check() is False
    assert "row 3 " in capsys.readouterr().out


def test_the_command_ends_with_0_or_1(rows, owner):
    def run():
        return subprocess.run([sys.executable, "-m", "src.modules.audit.verify"], capture_output=True, text=True)

    rows(2)
    owner.execute("UPDATE audit_log SET action = 'x' WHERE id = 1")
    bad = run()
    assert (bad.returncode, bad.stderr) == (1, "") and "row 1 " in bad.stdout
    owner.execute("UPDATE audit_log SET action = 'a0' WHERE id = 1")
    good = run()
    assert (good.returncode, good.stderr) == (0, "")


# --- the password of the role ---

def test_the_password_of_the_app_role_comes_from_its_own_address(database, monkeypatch):
    sent, real = [], psycopg.Connection.execute
    monkeypatch.setattr(psycopg.Connection, "execute", lambda self, query, *more: sent.append(query) or real(self, "SELECT 1"))
    app = make_url(database).set(password="top'secret").render_as_string(False)  # noqa: S106
    migrate.set_app_password(settings.OWNER_DATABASE_URL, app)
    [statement] = sent
    shown = statement.as_string(None)
    assert "SCRAM-SHA-256$" in shown and "secret" not in shown  # the log of the server never sees the password


def test_migrate_refuses_to_leave_the_api_with_the_owner(monkeypatch, database):
    owner = settings.OWNER_DATABASE_URL
    monkeypatch.setattr(settings, "OWNER_DATABASE_URL", None)
    with pytest.raises(SystemExit, match="OWNER_DATABASE_URL"):
        migrate.main()
    monkeypatch.setattr(settings, "OWNER_DATABASE_URL", owner)
    monkeypatch.setattr(settings, "DATABASE_URL", owner)
    with pytest.raises(SystemExit, match="tradeflow_app"):
        migrate.main()
