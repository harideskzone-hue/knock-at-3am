"""Part A3/A4: refuse a database newer than the code; refuse to start if the schema drifted."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from server.app import check_database
from server.db.connection import Role, connect
from server.db.migrate import MigrationError, expected_schema_version, migrate
from server.db.schema_check import verify_schema

REPO = Path(__file__).resolve().parents[2]


def start(db: Path) -> subprocess.CompletedProcess[str]:
    """Run the real start-up. A healthy server never returns, so a timeout means it started."""
    port = "0"
    try:
        return subprocess.run(
            [sys.executable, "-m", "server.main"],
            cwd=REPO,
            env={**os.environ, "VIZHI_DB": str(db), "VIZHI_PORT": port},
            capture_output=True,
            text=True,
            timeout=6,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        return subprocess.CompletedProcess(exc.cmd, 0, "STARTED", "")


def make_newer(db: Path) -> None:
    conn = connect(db, Role.CORE)
    conn.execute(
        "INSERT INTO schema_migration(version, name, sha256, applied_at) VALUES (?,?,?,0)",
        (expected_schema_version() + 1, "from_the_future", "f" * 64),
    )
    conn.close()


def test_migrate_refuses_a_database_newer_than_the_code(db_path: Path) -> None:
    make_newer(db_path)
    conn = connect(db_path, Role.CORE)
    with pytest.raises(MigrationError, match="newer"):
        migrate(conn)
    conn.close()


def test_server_refuses_to_start_on_a_newer_database(db_path: Path) -> None:
    make_newer(db_path)
    result = start(db_path)
    assert result.returncode != 0 and "STARTED" not in result.stdout
    assert "newer" in result.stdout + result.stderr


def test_health_says_the_database_is_newer(db_path: Path) -> None:
    make_newer(db_path)
    health = check_database(db_path)
    assert health.database.status == "error" and "newer" in (health.database.detail or "")


def test_a_fresh_database_matches_its_migrations(db_path: Path) -> None:
    conn = connect(db_path, Role.CORE)
    assert verify_schema(conn) == []
    conn.close()


DRIFTS = {
    "missing index": ("DROP INDEX event_user_ts", "missing index event_user_ts"),
    "missing trigger": ("DROP TRIGGER alert_no_update", "missing trigger alert_no_update"),
    "missing table": ("DROP TABLE place_alias", "missing table place_alias"),
    "extra table": ("CREATE TABLE sneaky(x)", "extra table sneaky"),
    "extra index": ("CREATE UNIQUE INDEX one_night ON alert(rule)", "extra index one_night"),
    "extra trigger": (
        "CREATE TRIGGER sneaky BEFORE INSERT ON alert BEGIN SELECT 1; END",
        "extra trigger sneaky",
    ),
    "changed table": ("ALTER TABLE place ADD COLUMN note TEXT", "changed table place"),
    "changed trigger": (
        "DROP TRIGGER review_no_update;"
        "CREATE TRIGGER review_no_update BEFORE UPDATE ON review"
        " BEGIN SELECT RAISE(ABORT, 'review is insert-only: UPDATE refused'); SELECT 1; END",
        "changed trigger review_no_update",
    ),
}


@pytest.mark.parametrize("name", DRIFTS)
def test_every_kind_of_drift_is_found_and_named(db_path: Path, name: str) -> None:
    sql, expected = DRIFTS[name]
    conn = connect(db_path, Role.CORE)
    conn.executescript(sql)
    assert verify_schema(conn) == [expected]
    conn.close()


def test_server_refuses_to_start_when_the_schema_drifted_and_names_it(db_path: Path) -> None:
    conn = connect(db_path, Role.CORE)
    conn.execute("DROP TRIGGER alert_no_delete")
    conn.execute("CREATE TABLE sneaky(x)")
    conn.close()
    result = start(db_path)
    out = result.stdout + result.stderr
    assert result.returncode != 0 and "STARTED" not in result.stdout
    assert "missing trigger alert_no_delete" in out and "extra table sneaky" in out


def test_a_healthy_database_does_start(db_path: Path) -> None:
    result = start(db_path)
    assert result.stdout == "STARTED" or result.returncode == 0


def test_health_reports_drift(db_path: Path) -> None:
    conn = connect(db_path, Role.CORE)
    conn.execute("DROP INDEX event_user_ts")
    conn.close()
    health = check_database(db_path)
    assert health.database.status == "error"
    assert "missing index event_user_ts" in (health.database.detail or "")
