"""Tests 1 and 2: insert-only tables refuse UPDATE, DELETE and INSERT OR REPLACE,
and recursive_triggers is what stops INSERT OR REPLACE."""

from __future__ import annotations

import sqlite3

import pytest

from tests.db_helpers import INSERT_ONLY, TAMPER_COLUMN, snapshot


def columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [r["name"] for r in conn.execute(f"PRAGMA table_info({table})")]


def tampered_row(conn: sqlite3.Connection, table: str) -> tuple[object, ...]:
    """The first row of the table, with one column changed."""
    cols = columns(conn, table)
    row = list(conn.execute(f"SELECT * FROM {table} ORDER BY rowid LIMIT 1").fetchone())  # noqa: S608
    i = cols.index(TAMPER_COLUMN[table])
    row[i] = row[i] + 1 if isinstance(row[i], int) else f"{row[i]}-TAMPERED"
    return tuple(row)


def replace_sql(table: str, n: int) -> str:
    return f"INSERT OR REPLACE INTO {table} VALUES ({','.join('?' * n)})"  # noqa: S608


def test_every_insert_only_table_exists_and_is_seeded(core: sqlite3.Connection) -> None:
    for table in INSERT_ONLY:
        assert snapshot(core, table), f"{table} has no seeded row, test would prove nothing"


@pytest.mark.parametrize("table", INSERT_ONLY)
def test_update_is_refused(core: sqlite3.Connection, table: str) -> None:
    before = snapshot(core, table)
    col = TAMPER_COLUMN[table]
    with pytest.raises(sqlite3.DatabaseError, match="insert-only"):
        core.execute(f"UPDATE {table} SET {col} = {col}")  # noqa: S608
    assert snapshot(core, table) == before


@pytest.mark.parametrize("table", INSERT_ONLY)
def test_delete_is_refused(core: sqlite3.Connection, table: str) -> None:
    before = snapshot(core, table)
    with pytest.raises(sqlite3.DatabaseError, match="insert-only"):
        core.execute(f"DELETE FROM {table}")  # noqa: S608
    assert snapshot(core, table) == before


@pytest.mark.parametrize("table", INSERT_ONLY)
def test_insert_or_replace_is_refused(core: sqlite3.Connection, table: str) -> None:
    before = snapshot(core, table)
    row = tampered_row(core, table)
    with pytest.raises(sqlite3.DatabaseError, match="insert-only"):
        core.execute(replace_sql(table, len(row)), row)
    assert snapshot(core, table) == before


@pytest.mark.parametrize("table", INSERT_ONLY)
def test_replace_into_is_refused(core: sqlite3.Connection, table: str) -> None:
    before = snapshot(core, table)
    row = tampered_row(core, table)
    sql = replace_sql(table, len(row)).replace("INSERT OR REPLACE", "REPLACE")
    with pytest.raises(sqlite3.DatabaseError, match="insert-only"):
        core.execute(sql, row)
    assert snapshot(core, table) == before


def test_plain_insert_still_works(core: sqlite3.Connection) -> None:
    core.execute(
        "INSERT INTO rejected_row(batch_id, line_no, raw_text, reason) VALUES (1,9,'x','y')"
    )
    assert len(snapshot(core, "rejected_row")) == 2


# ---- Test 2: switching recursive_triggers OFF opens exactly one hole ----


def test_factory_turns_recursive_triggers_on(core: sqlite3.Connection) -> None:
    assert core.execute("PRAGMA recursive_triggers").fetchone()[0] == 1


@pytest.mark.parametrize("table", INSERT_ONLY)
def test_with_recursive_triggers_off_insert_or_replace_overwrites_protected_rows(
    core: sqlite3.Connection, table: str
) -> None:
    """Proves the setting matters: with it OFF the same statement silently succeeds."""
    core.execute("PRAGMA recursive_triggers=OFF")
    assert core.execute("PRAGMA recursive_triggers").fetchone()[0] == 0
    before = snapshot(core, table)
    row = tampered_row(core, table)
    core.execute(replace_sql(table, len(row)), row)  # no error: the protection is gone
    after = snapshot(core, table)
    assert after != before, f"{table}: the row was NOT overwritten, so the test proves nothing"
    assert after[0] == row


@pytest.mark.parametrize("table", INSERT_ONLY)
def test_with_recursive_triggers_off_update_and_delete_are_still_refused(
    core: sqlite3.Connection, table: str
) -> None:
    """The hole is only INSERT OR REPLACE; this shows the test above isolates the setting."""
    core.execute("PRAGMA recursive_triggers=OFF")
    col = TAMPER_COLUMN[table]
    with pytest.raises(sqlite3.DatabaseError, match="insert-only"):
        core.execute(f"UPDATE {table} SET {col} = {col}")  # noqa: S608
    with pytest.raises(sqlite3.DatabaseError, match="insert-only"):
        core.execute(f"DELETE FROM {table}")  # noqa: S608
