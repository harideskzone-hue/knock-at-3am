"""Test 12: migrations run on an empty database and are safe to run twice."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from server.db.connection import Role, connect
from server.db.migrate import MIGRATIONS_DIR, MigrationError, current_version, migrate
from tests.db_helpers import ALL_TABLES, INSERT_ONLY


def schema(conn: sqlite3.Connection) -> list[tuple[str, str, str | None]]:
    return [
        (r[0], r[1], r[2])
        for r in conn.execute("SELECT type, name, sql FROM sqlite_master ORDER BY type, name")
    ]


def test_runs_on_an_empty_database(tmp_path: Path) -> None:
    conn = connect(tmp_path / "e.db", Role.CORE)
    assert current_version(conn) == 0
    assert migrate(conn) == [1, 2, 3, 4, 5]
    assert current_version(conn) == 5
    names = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert set(ALL_TABLES) <= names
    conn.close()


def test_running_twice_changes_nothing(tmp_path: Path) -> None:
    conn = connect(tmp_path / "t.db", Role.CORE)
    migrate(conn)
    first = schema(conn)
    rows = conn.execute("SELECT * FROM schema_migration").fetchall()
    assert migrate(conn) == []
    assert schema(conn) == first
    assert conn.execute("SELECT * FROM schema_migration").fetchall() == rows
    conn.close()


def test_a_second_connection_sees_it_as_already_migrated(tmp_path: Path) -> None:
    path = tmp_path / "t.db"
    for expected in ([1, 2, 3, 4, 5], []):
        conn = connect(path, Role.CORE)
        assert migrate(conn) == expected
        conn.close()


def test_every_insert_only_table_has_both_triggers(db_path: Path) -> None:
    conn = connect(db_path, Role.CORE)
    names = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
    for table in INSERT_ONLY:
        assert f"{table}_no_update" in names
        assert f"{table}_no_delete" in names
    extra = names - {f"{t}_no_{op}" for t in INSERT_ONLY for op in ("update", "delete")}
    learned = (
        "assessment",
        "case_file",
        "case_member",
        "case_alert",
        "case_link",
        "learning_state",
        "checkpoint",
        "blind_spot",
    )
    assert extra == {
        "case_link_verified_needs_not_them_insert",
        "case_link_verified_needs_not_them_update",
        "trust_needs_it_was_them_insert",
        "trust_needs_it_was_them_update",
        *(f"{t}_never_deleted" for t in learned),
    }
    conn.close()


def test_a_migration_that_was_edited_after_applying_is_refused(tmp_path: Path) -> None:
    directory = tmp_path / "m"
    directory.mkdir()
    (directory / "0001_a.sql").write_text("CREATE TABLE a (x INTEGER);\n")
    conn = connect(tmp_path / "t.db", Role.CORE)
    assert migrate(conn, directory) == [1]
    (directory / "0001_a.sql").write_text("CREATE TABLE a (x INTEGER, y INTEGER);\n")
    with pytest.raises(MigrationError, match="changed"):
        migrate(conn, directory)
    conn.close()


def test_a_failing_migration_leaves_nothing_behind(tmp_path: Path) -> None:
    directory = tmp_path / "m"
    directory.mkdir()
    (directory / "0001_a.sql").write_text(
        "CREATE TABLE a (x INTEGER);\nCREATE TABLE a (y INTEGER);\n"
    )
    conn = connect(tmp_path / "t.db", Role.CORE)
    with pytest.raises(sqlite3.OperationalError):
        migrate(conn, directory)
    assert current_version(conn) == 0
    assert not conn.execute("SELECT 1 FROM sqlite_master WHERE name='a'").fetchone()
    assert not conn.in_transaction
    conn.close()


def test_missing_version_numbers_are_refused(tmp_path: Path) -> None:
    directory = tmp_path / "m"
    directory.mkdir()
    (directory / "0002_a.sql").write_text("CREATE TABLE a (x INTEGER);\n")
    conn = connect(tmp_path / "t.db", Role.CORE)
    with pytest.raises(MigrationError, match="gaps"):
        migrate(conn, directory)
    conn.close()


def test_shipped_migrations_directory_is_the_one_tested() -> None:
    assert sorted(p.name for p in MIGRATIONS_DIR.glob("*.sql")) == [
        "0001_initial.sql",
        "0002_verified_needs_not_them.sql",
        "0003_close_learner_holes.sql",
        "0004_rule_coverage.sql",
        "0005_review_undo.sql",
    ]
