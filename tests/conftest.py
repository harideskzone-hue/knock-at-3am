from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from server.db.connection import Role, connect
from tests.db_helpers import new_db, seed_all


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return new_db(tmp_path)


@pytest.fixture
def seeded_path(db_path: Path) -> Path:
    conn = connect(db_path, Role.CORE)
    try:
        seed_all(conn)
    finally:
        conn.close()
    return db_path


@pytest.fixture
def core(seeded_path: Path) -> Iterator[sqlite3.Connection]:
    conn = connect(seeded_path, Role.CORE)
    yield conn
    conn.close()
