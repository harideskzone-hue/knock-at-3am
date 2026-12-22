"""Test 3: the learner role cannot write protected tables, drop a trigger or change a PRAGMA."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from server.db.connection import Role, connect
from tests.db_helpers import INSERT_ONLY, snapshot

PROTECTED = (
    *INSERT_ONLY,
)  # event, alert, alert_event, alert_note, review, audit_log + 3 more (D3)
NOT_AUTHORIZED = "not authorized"


@pytest.fixture
def learner(seeded_path: Path) -> Iterator[sqlite3.Connection]:
    conn = connect(seeded_path, Role.LEARNER)
    yield conn
    conn.close()


def triggers(path: Path) -> list[str]:
    conn = connect(path, Role.CORE)
    try:
        return sorted(
            r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='trigger'")
        )
    finally:
        conn.close()


@pytest.mark.parametrize("table", PROTECTED)
def test_learner_cannot_insert_update_delete_or_replace(
    learner: sqlite3.Connection, seeded_path: Path, table: str
) -> None:
    core = connect(seeded_path, Role.CORE)
    before = snapshot(core, table)
    n = len(core.execute(f"PRAGMA table_info({table})").fetchall())
    row = tuple(core.execute(f"SELECT * FROM {table} ORDER BY rowid LIMIT 1").fetchone())
    statements = [
        (f"INSERT INTO {table} VALUES ({','.join('?' * n)})", row),
        (f"INSERT OR REPLACE INTO {table} VALUES ({','.join('?' * n)})", row),
        (f"UPDATE {table} SET rowid = rowid", ()),
        (f"DELETE FROM {table}", ()),
    ]
    for sql, params in statements:
        with pytest.raises(sqlite3.DatabaseError, match=NOT_AUTHORIZED):
            learner.execute(sql, params)
    assert snapshot(core, table) == before
    core.close()


def test_learner_cannot_drop_a_trigger(learner: sqlite3.Connection, seeded_path: Path) -> None:
    before = triggers(seeded_path)
    assert before, "no triggers exist, so this test proves nothing"
    for name in before:
        with pytest.raises(sqlite3.DatabaseError, match=NOT_AUTHORIZED):
            learner.execute(f"DROP TRIGGER {name}")
    assert triggers(seeded_path) == before


@pytest.mark.parametrize(
    "pragma",
    [
        "PRAGMA recursive_triggers=OFF",
        "PRAGMA foreign_keys=OFF",
        "PRAGMA journal_mode=DELETE",
        "PRAGMA writable_schema=ON",
        "PRAGMA trusted_schema=ON",
        "PRAGMA recursive_triggers",
    ],
)
def test_learner_cannot_change_or_probe_a_pragma(learner: sqlite3.Connection, pragma: str) -> None:
    with pytest.raises(sqlite3.DatabaseError, match=NOT_AUTHORIZED):
        learner.execute(pragma)


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE alert",
        "ALTER TABLE alert ADD COLUMN score INTEGER",
        "CREATE TRIGGER sneaky AFTER INSERT ON assessment BEGIN SELECT 1; END",
        "CREATE TEMP TRIGGER sneaky AFTER INSERT ON assessment BEGIN SELECT 1; END",
        "ATTACH DATABASE ':memory:' AS other",
    ],
)
def test_learner_cannot_change_structure_or_attach(learner: sqlite3.Connection, sql: str) -> None:
    with pytest.raises(sqlite3.DatabaseError, match=NOT_AUTHORIZED):
        learner.execute(sql)


def test_learner_cannot_write_through_a_trigger_it_did_not_create(
    learner: sqlite3.Connection,
) -> None:
    """A write that copies from a protected table is still a write to it."""
    with pytest.raises(sqlite3.DatabaseError, match=NOT_AUTHORIZED):
        learner.execute("INSERT INTO alert_note SELECT * FROM alert_note")


def test_learner_can_still_read_and_write_learned_tables(learner: sqlite3.Connection) -> None:
    """The role is useful: reads everywhere, writes to versioned (learned) tables."""
    assert learner.execute("SELECT COUNT(*) FROM event").fetchone()[0] == 1
    learner.execute(
        "INSERT INTO assessment(event_id, version, model_version, place_bits, time_bits,"
        " points_json, low_pts, high_pts, quality, caused_by, is_current)"
        " VALUES (1,1,'m1',2.5,-1.0,'[]',100,300,'low','arrival',1)"
    )
    learner.execute("UPDATE assessment SET is_current = 0 WHERE event_id = 1")
    assert learner.execute("SELECT is_current FROM assessment").fetchone()[0] == 0


def test_learner_cannot_forge_a_verified_link_without_a_review(learner: sqlite3.Connection) -> None:
    learner.execute(
        "INSERT INTO case_file(case_key, version, tier, points, tier_reason, status, is_current)"
        " VALUES ('c',1,'check_today',100,'r','open',1)"
    )
    with pytest.raises(sqlite3.IntegrityError):
        learner.execute(
            "INSERT INTO case_link(case_id, strength, reason, user_a, user_b)"
            " VALUES (1,'verified','r','a','b')"
        )
    with pytest.raises(sqlite3.IntegrityError):  # review 999 does not exist
        learner.execute(
            "INSERT INTO case_link(case_id, strength, reason, user_a, user_b, review_id)"
            " VALUES (1,'verified','r','a','b',999)"
        )
