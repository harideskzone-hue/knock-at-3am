"""One connection factory; creating a connection anywhere else fails an automated check."""

from __future__ import annotations

from pathlib import Path

import pytest

from server.db.connection import ConnectionConfigError, Role, connect
from tools.check_connections import check_source, scan_repo

REPO = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("role", list(Role))
def test_every_role_gets_wal_foreign_keys_and_recursive_triggers(
    tmp_path: Path, role: Role
) -> None:
    from server.db.connection import effective_settings

    conn = connect(tmp_path / "x.db", role)
    assert effective_settings(conn) == {
        "journal_mode": "wal",
        "foreign_keys": 1,
        "recursive_triggers": 1,
    }
    conn.close()


def test_in_memory_databases_are_refused(tmp_path: Path) -> None:
    with pytest.raises(ConnectionConfigError):
        connect(":memory:", Role.CORE)


def test_repository_creates_connections_only_in_the_factory() -> None:
    assert scan_repo(REPO) == []


def test_checker_catches_connections_made_elsewhere() -> None:
    for src in (
        "import sqlite3\nc = sqlite3.connect('x.db')",
        "from sqlite3 import connect\n",
        "import sqlite3\nc = sqlite3.Connection('x')",
        "import aiosqlite",
        "from sqlalchemy import create_engine",
    ):
        assert check_source(src, "server/x.py") != [], src


def test_checker_allows_unrelated_sqlite3_use() -> None:
    assert check_source("import sqlite3\nclass E(sqlite3.DatabaseError): pass\n", "x.py") == []


def test_a_learner_connection_needs_a_migrated_database(tmp_path: Path) -> None:
    """No silent fallback: without the table the learner's protection cannot be installed."""
    with pytest.raises(ConnectionConfigError, match="migrate"):
        connect(tmp_path / "empty.db", Role.LEARNER)
