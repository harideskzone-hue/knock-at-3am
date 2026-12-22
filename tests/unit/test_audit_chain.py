"""Test 8: changing, removing or reordering one audit row is detected."""

from __future__ import annotations

import dataclasses
import sqlite3
from pathlib import Path

import pytest

from engine.audit import GENESIS, AuditRow, find_break, next_row
from server.db.audit import append, read_all, verify
from server.db.connection import Role, connect


def chain(n: int = 6) -> list[AuditRow]:
    rows: list[AuditRow] = []
    prev: AuditRow | None = None
    for i in range(n):
        prev = next_row(
            prev, ts=1000 + i, actor="core", action=f"act{i}", target=f"t{i}", detail="{}"
        )
        rows.append(prev)
    return rows


def test_a_good_chain_verifies_and_starts_at_genesis() -> None:
    rows = chain()
    assert rows[0].prev_hash == GENESIS
    assert find_break(rows) is None
    assert find_break([]) is None


@pytest.mark.parametrize("field", ["ts", "actor", "action", "target", "detail"])
@pytest.mark.parametrize("index", [0, 2, 5])
def test_changing_any_field_of_any_row_is_detected(field: str, index: int) -> None:
    rows = chain()
    old = getattr(rows[index], field)
    changes: dict[str, object] = {field: old + 1 if isinstance(old, int) else old + "x"}
    rows[index] = dataclasses.replace(rows[index], **changes)  # type: ignore[arg-type]
    found = find_break(rows)
    assert found is not None and found.position == index


def test_changing_a_row_and_its_own_hash_is_still_detected_by_the_next_row() -> None:
    rows = chain()
    r = rows[2]
    from engine.audit import compute_hash

    forged = dataclasses.replace(r, detail="forged")
    forged = dataclasses.replace(
        forged, hash=compute_hash(r.prev_hash, r.id, r.ts, r.actor, r.action, r.target, "forged")
    )
    rows[2] = forged
    found = find_break(rows)
    assert found is not None and found.position == 3


@pytest.mark.parametrize("index", [0, 2, 4])
def test_removing_a_row_is_detected(index: int) -> None:
    rows = chain()
    del rows[index]
    found = find_break(rows)
    assert found is not None and found.position == index


def test_reordering_two_rows_is_detected() -> None:
    rows = chain()
    rows[1], rows[3] = rows[3], rows[1]
    assert find_break(rows) is not None


def test_removing_the_last_row_needs_a_saved_head_hash() -> None:
    """Honest limit (blueprint section 12): a chain cannot see a cut-off tail on its own."""
    rows = chain()
    head = rows[-1].hash
    assert find_break(rows[:-1]) is None  # undetectable alone
    found = find_break(rows[:-1], expected_head=head)
    assert found is not None and "missing" in found.reason
    assert find_break(rows, expected_head=head) is None
    assert find_break([], expected_head=head) is not None


# ---- the same, against a real database ----


@pytest.fixture
def conn(db_path: Path) -> sqlite3.Connection:
    c = connect(db_path, Role.CORE)
    for i in range(5):
        append(c, ts=2000 + i, actor="core", action=f"a{i}", target="alert:1", detail="{}")
    return c


def test_database_chain_verifies(conn: sqlite3.Connection) -> None:
    assert len(read_all(conn)) == 5
    assert verify(conn) is None


def test_tampering_is_refused_by_the_triggers(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.DatabaseError, match="insert-only"):
        conn.execute("UPDATE audit_log SET detail='x' WHERE id=3")


def test_tampering_outside_the_app_is_detected(conn: sqlite3.Connection) -> None:
    """Someone who removes the trigger (outside the app) and edits a row is still caught."""
    conn.execute("DROP TRIGGER audit_log_no_update")
    conn.execute("UPDATE audit_log SET detail='edited' WHERE id=3")
    found = verify(conn)
    assert found is not None and found.row_id == 3


def test_deleting_a_middle_row_outside_the_app_is_detected(conn: sqlite3.Connection) -> None:
    conn.execute("DROP TRIGGER audit_log_no_delete")
    conn.execute("DELETE FROM audit_log WHERE id=3")
    assert verify(conn) is not None


def test_reordering_outside_the_app_is_detected(conn: sqlite3.Connection) -> None:
    conn.execute("DROP TRIGGER audit_log_no_update")
    conn.execute("UPDATE audit_log SET id = 30 WHERE id = 3")
    conn.execute("UPDATE audit_log SET id = 3 WHERE id = 4")
    conn.execute("UPDATE audit_log SET id = 4 WHERE id = 30")
    assert verify(conn) is not None


def test_deleting_the_last_row_is_detected_with_a_saved_head(conn: sqlite3.Connection) -> None:
    head = read_all(conn)[-1].hash
    conn.execute("DROP TRIGGER audit_log_no_delete")
    conn.execute("DELETE FROM audit_log WHERE id=5")
    assert verify(conn) is None
    assert verify(conn, expected_head=head) is not None


def test_append_continues_the_chain_across_connections(db_path: Path) -> None:
    for i in range(3):
        c = connect(db_path, Role.CORE)
        append(c, ts=i, actor="core", action="x", target="t", detail="{}")
        c.close()
    c = connect(db_path, Role.CORE)
    assert [r.id for r in read_all(c)] == [1, 2, 3]
    assert verify(c) is None
    c.close()
