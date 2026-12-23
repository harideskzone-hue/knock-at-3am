"""Part A2: migration 0003 (and the upgrade path from 0002)."""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

import pytest

from server.db.connection import Role, connect
from server.db.migrate import MIGRATIONS_DIR, current_version, migrate
from tests.db_helpers import seed_all


def test_import_batch_gains_rows_skipped_with_default_zero(seeded_path: Path) -> None:
    core = connect(seeded_path, Role.CORE)
    cols = {r["name"]: r for r in core.execute("PRAGMA table_info(import_batch)")}
    assert cols["rows_skipped"]["notnull"] == 1 and cols["rows_skipped"]["dflt_value"] == "0"
    assert core.execute("SELECT rows_skipped FROM import_batch").fetchone()[0] == 0
    core.execute(
        "INSERT INTO import_batch(file_name, sha256, rows_ok, rows_bad, imported_at, rows_skipped)"
        " VALUES ('b.csv', ?, 1, 0, 1, 7)",
        ("b" * 64,),
    )
    with pytest.raises(sqlite3.IntegrityError):
        core.execute(
            "INSERT INTO import_batch(file_name, sha256, rows_ok, rows_bad, imported_at,"
            " rows_skipped) VALUES ('c.csv', ?, 1, 0, 1, NULL)",
            ("c" * 64,),
        )
    core.close()


LEARNED = (
    "assessment",
    "case_file",
    "case_member",
    "case_alert",
    "case_link",
    "learning_state",
    "checkpoint",
    "blind_spot",
)


def test_every_learner_writable_table_refuses_deletes(seeded_path: Path) -> None:
    """INSERT OR REPLACE deletes the old row behind the authorizer's back; this closes it."""
    core = connect(seeded_path, Role.CORE)
    names = {r["name"] for r in core.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
    for table in LEARNED:
        assert f"{table}_never_deleted" in names
    core.execute(
        "INSERT INTO case_file(case_key, version, tier, points, tier_reason, status, is_current)"
        " VALUES ('c',1,'check_today',1,'r','open',1)"
    )
    with pytest.raises(sqlite3.DatabaseError, match="never deleted"):
        core.execute("DELETE FROM case_file")
    with pytest.raises(sqlite3.DatabaseError, match="never deleted"):
        core.execute(
            "INSERT OR REPLACE INTO case_file(id, case_key, version, tier, points, tier_reason,"
            " status, is_current) VALUES (1,'c',2,'act_now',1,'r','open',1)"
        )
    assert core.execute("SELECT COUNT(*) FROM case_file").fetchone()[0] == 1
    core.close()


def test_upgrade_from_version_2_keeps_data(tmp_path: Path) -> None:
    old = tmp_path / "old_migrations"
    old.mkdir()
    for name in ("0001_initial.sql", "0002_verified_needs_not_them.sql"):
        shutil.copy(MIGRATIONS_DIR / name, old / name)
    path = tmp_path / "upgrade.db"
    conn = connect(path, Role.CORE)
    assert migrate(conn, old) == [1, 2]
    seed_all(conn)
    assert migrate(conn) == [3, 4, 5]
    assert current_version(conn) == 5
    assert conn.execute("SELECT rows_skipped FROM import_batch").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM event").fetchone()[0] == 1
    conn.close()
