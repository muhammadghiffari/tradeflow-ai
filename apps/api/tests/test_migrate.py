import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest

from src.db import psycopg_url
from src.migrate import MIGRATIONS, migrate


def tables(url: str) -> set[str]:
    with psycopg.connect(psycopg_url(url)) as conn:
        return {row[0] for row in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")}


def test_real_migrations_create_the_v6_schema_and_run_once(make_database):
    url = make_database()

    assert migrate(url) == [path.name for path in sorted(MIGRATIONS.glob("*.sql"))]
    assert {"companies", "users", "sessions", "batches", "documents", "fields", "reviews", "submissions", "jobs",
            "audit_log", "schema_migrations", "checkpoints"} <= tables(url)
    assert migrate(url) == []


def test_files_run_in_name_order_and_only_new_ones(make_database, tmp_path):
    url = make_database()
    (tmp_path / "002.sql").write_text("ALTER TABLE t ADD COLUMN b int;")
    (tmp_path / "001.sql").write_text("CREATE TABLE t (a int);")
    assert migrate(url, tmp_path) == ["001.sql", "002.sql"]

    (tmp_path / "003.sql").write_text("ALTER TABLE t ADD COLUMN c text DEFAULT '100%';")
    assert migrate(url, tmp_path) == ["003.sql"]


@pytest.mark.parametrize("broken", [
    "SELECT 1 / 0;",
    "INSERT INTO schema_migrations (name) VALUES ('001.sql');",  # the file runs, but recording it fails
])
def test_a_failing_file_leaves_nothing_behind_and_can_be_retried(make_database, tmp_path, broken):
    url = make_database()
    (tmp_path / "001.sql").write_text("CREATE TABLE half (a int); " + broken)
    with pytest.raises(psycopg.DatabaseError):
        migrate(url, tmp_path)
    assert "half" not in tables(url)

    (tmp_path / "001.sql").write_text("CREATE TABLE half (a int);")
    assert migrate(url, tmp_path) == ["001.sql"]


def test_api_and_worker_may_migrate_at_the_same_moment(make_database):
    url = make_database()

    with ThreadPoolExecutor(3) as pool:
        applied = list(pool.map(migrate, [url] * 3))

    assert sorted(map(len, applied)) == [0, 0, len(list(MIGRATIONS.glob("*.sql")))]


def test_command_line(database):
    result = subprocess.run([sys.executable, "-m", "src.migrate"], capture_output=True, text=True)

    assert (result.returncode, result.stdout.strip()) == (0, "nothing to do"), result.stderr
