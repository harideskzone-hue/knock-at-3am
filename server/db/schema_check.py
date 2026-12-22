"""Compare a live database with what the shipped migrations produce.

Tables, triggers and indexes that are missing, extra or changed are reported by name. The
server refuses to start on any difference.
"""

from __future__ import annotations

import sqlite3
import tempfile
from functools import lru_cache
from pathlib import Path

from server.db.connection import Role, connect
from server.db.migrate import migrate

Schema = dict[tuple[str, str], str]


def _dump(conn: sqlite3.Connection) -> Schema:
    rows = conn.execute(
        "SELECT type, name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite\\_%' ESCAPE '\\'"
    )
    return {(r["type"], r["name"]): " ".join((r["sql"] or "").split()) for r in rows}


@lru_cache(maxsize=1)
def expected_schema() -> Schema:
    with tempfile.TemporaryDirectory() as tmp:
        conn = connect(Path(tmp) / "reference.db", Role.CORE)
        try:
            migrate(conn)
            return _dump(conn)
        finally:
            conn.close()


def verify_schema(conn: sqlite3.Connection) -> list[str]:
    want, have = expected_schema(), _dump(conn)
    problems = [f"missing {kind} {name}" for (kind, name) in sorted(want.keys() - have.keys())]
    problems += [f"extra {kind} {name}" for (kind, name) in sorted(have.keys() - want.keys())]
    problems += [
        f"changed {kind} {name}"
        for (kind, name) in sorted(want.keys() & have.keys())
        if want[(kind, name)] != have[(kind, name)]
    ]
    return problems
