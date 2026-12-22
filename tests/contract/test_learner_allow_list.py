"""Part A1/A5: the learner may do only what is on the allow-list; everything else, including
every future table, is denied by default."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from server.db import connection
from server.db.connection import Role, connect

# Written out here on purpose, independent of the code under test (the supervisor's list).
EXPECTED_INSERT = {
    "assessment",
    "case_file",
    "case_member",
    "case_alert",
    "case_link",
    "learning_state",
    "checkpoint",
    "blind_spot",
}
EXPECTED_UPDATE = {"assessment": {"is_current"}, "case_file": {"is_current"}}
EXPECTED_DELETE: set[str] = set()


def observed(
    core: sqlite3.Connection, learner: sqlite3.Connection
) -> tuple[set[str], dict[str, set[str]], set[str]]:
    tables = [
        r["name"]
        for r in core.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
            " AND name NOT IN ('sqlite_master','sqlite_schema')"
        )
    ]
    inserts: set[str] = set()
    updates: dict[str, set[str]] = {}
    deletes: set[str] = set()

    def allowed(sql: str) -> bool:
        learner.execute("BEGIN")
        try:
            learner.execute(sql)
            return True
        except sqlite3.DatabaseError as exc:
            return "not authorized" not in str(exc)  # a constraint error means it was permitted
        finally:
            learner.execute("ROLLBACK")

    for t in tables:
        if allowed(f'INSERT INTO "{t}" DEFAULT VALUES'):
            inserts.add(t)
        if allowed(f'DELETE FROM "{t}" WHERE 0'):
            deletes.add(t)
        cols = [r["name"] for r in core.execute(f'PRAGMA table_info("{t}")')]
        ok = {c for c in cols if allowed(f'UPDATE "{t}" SET "{c}" = "{c}" WHERE 0')}
        if ok:
            updates[t] = ok
    return inserts, updates, deletes


def test_learner_can_do_exactly_what_the_allow_list_says(seeded_path: Path) -> None:
    core, learner = connect(seeded_path, Role.CORE), connect(seeded_path, Role.LEARNER)
    inserts, updates, deletes = observed(core, learner)
    assert inserts == EXPECTED_INSERT
    assert updates == EXPECTED_UPDATE
    assert deletes == EXPECTED_DELETE
    core.close()
    learner.close()


def test_the_code_constants_are_the_allow_list() -> None:
    assert set(connection.LEARNER_INSERT_TABLES) == EXPECTED_INSERT
    assert {t: set(c) for t, c in connection.LEARNER_UPDATE_COLUMNS.items()} == EXPECTED_UPDATE


def test_a_table_added_in_the_future_is_denied_by_default(seeded_path: Path) -> None:
    core = connect(seeded_path, Role.CORE)
    core.execute("CREATE TABLE future_thing(id INTEGER PRIMARY KEY, x TEXT)")
    learner = connect(seeded_path, Role.LEARNER)
    inserts, updates, deletes = observed(core, learner)
    assert "future_thing" not in inserts | deletes | set(updates)
    core.close()
    learner.close()


NO_TABLE_NEEDED_OK = {
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_SELECT,
    sqlite3.SQLITE_FUNCTION,
    sqlite3.SQLITE_TRANSACTION,
    sqlite3.SQLITE_SAVEPOINT,
    33,  # SQLITE_RECURSIVE
}


@pytest.mark.parametrize("action", range(0, 40))
def test_unknown_and_unlisted_actions_are_denied(action: int) -> None:
    result = connection._learner_authorizer(action, "assessment", "is_current", None, None)
    if action in NO_TABLE_NEEDED_OK:
        assert result == sqlite3.SQLITE_OK
    elif action == sqlite3.SQLITE_INSERT or action == sqlite3.SQLITE_UPDATE:
        assert result == sqlite3.SQLITE_OK  # allowed for this very table and column
    else:
        assert result == sqlite3.SQLITE_DENY, f"action {action} should be denied"


def test_insert_and_update_are_denied_for_other_tables_and_columns() -> None:
    f = connection._learner_authorizer
    assert f(sqlite3.SQLITE_INSERT, "place", None, None, None) == sqlite3.SQLITE_DENY
    assert f(sqlite3.SQLITE_INSERT, "ASSESSMENT", None, None, None) == sqlite3.SQLITE_OK
    assert f(sqlite3.SQLITE_UPDATE, "assessment", "place_bits", None, None) == sqlite3.SQLITE_DENY
    assert f(sqlite3.SQLITE_UPDATE, "case_link", "reason", None, None) == sqlite3.SQLITE_DENY
    assert f(sqlite3.SQLITE_UPDATE, "case_file", "is_current", None, None) == sqlite3.SQLITE_OK
    assert f(sqlite3.SQLITE_UPDATE, "case_file", None, None, None) == sqlite3.SQLITE_DENY
    assert f(sqlite3.SQLITE_DELETE, "case_file", None, None, None) == sqlite3.SQLITE_DENY


def test_transactions_and_reads_work(seeded_path: Path) -> None:
    learner = connect(seeded_path, Role.LEARNER)
    learner.execute("BEGIN")
    learner.execute("SAVEPOINT s1")
    assert learner.execute("SELECT COUNT(*) FROM event").fetchone()[0] == 1
    learner.execute("ROLLBACK TO s1")
    learner.execute("COMMIT")
    learner.close()
