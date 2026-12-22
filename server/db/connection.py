"""The ONLY place a SQLite connection may be created.

`tools/check_connections.py` fails `make check` if any other file creates one.

Every connection, whatever its role, gets WAL, foreign keys and recursive triggers, and the
factory reads them back. `recursive_triggers` matters: without it `INSERT OR REPLACE` overwrites a
protected row without firing the delete trigger (blueprint section 12).

Roles
-----
core     full access; the only role that may write facts, alerts, reviews and the audit log.
learner  an authorizer refuses every write to the protected tables and refuses dropping or
         creating triggers, tables, attaching databases and every PRAGMA. This guards against
         mistakes in learner code. It is not a sandbox against hostile code in the same process.
"""

from __future__ import annotations

import sqlite3
from enum import StrEnum
from pathlib import Path


class Role(StrEnum):
    CORE = "core"
    LEARNER = "learner"


class ConnectionConfigError(RuntimeError):
    """A connection could not be given the settings every connection must have."""


class VizhiConnection(sqlite3.Connection):
    role: Role
    settings: dict[str, str | int]


# Insert-only fact tables (blueprint section 12). The Phase 0 brief names six for the learner;
# the other three are also insert-only, so the learner is denied them too (decision D3).
PROTECTED_TABLES = frozenset(
    {
        "event",
        "alert",
        "alert_event",
        "alert_note",
        "review",
        "audit_log",
        "import_batch",
        "rejected_row",
        "schema_migration",
    }
)

_WRITES_TO_TABLE = {sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE}
_ALWAYS_DENIED = {
    sqlite3.SQLITE_PRAGMA,
    sqlite3.SQLITE_DROP_TRIGGER,
    sqlite3.SQLITE_DROP_TEMP_TRIGGER,
    sqlite3.SQLITE_CREATE_TRIGGER,
    sqlite3.SQLITE_CREATE_TEMP_TRIGGER,
    sqlite3.SQLITE_DROP_TABLE,
    sqlite3.SQLITE_DROP_TEMP_TABLE,
    sqlite3.SQLITE_ALTER_TABLE,
    sqlite3.SQLITE_ATTACH,
    sqlite3.SQLITE_DETACH,
    sqlite3.SQLITE_DROP_VIEW,
    sqlite3.SQLITE_DROP_TEMP_VIEW,
}


def _learner_authorizer(
    action: int, arg1: str | None, arg2: str | None, db: str | None, source: str | None
) -> int:
    if action in _ALWAYS_DENIED:
        return sqlite3.SQLITE_DENY
    if action in _WRITES_TO_TABLE and (arg1 or "").lower() in PROTECTED_TABLES:
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


def effective_settings(conn: sqlite3.Connection) -> dict[str, str | int]:
    """Settings the factory verified when it created the connection."""
    if not isinstance(conn, VizhiConnection):
        raise ConnectionConfigError("this connection did not come from the factory")
    return dict(conn.settings)


def connect(path: str | Path, role: Role) -> VizhiConnection:
    if str(path) in ("", ":memory:") or str(path).startswith("file::memory:"):
        raise ConnectionConfigError("in-memory databases cannot use WAL; give a file path")
    conn = sqlite3.connect(str(path), isolation_level=None, factory=VizhiConnection, timeout=5.0)
    try:
        conn.role = Role(role)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA recursive_triggers=ON")
        settings: dict[str, str | int] = {
            "journal_mode": str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower(),
            "foreign_keys": int(conn.execute("PRAGMA foreign_keys").fetchone()[0]),
            "recursive_triggers": int(conn.execute("PRAGMA recursive_triggers").fetchone()[0]),
        }
        if settings != {"journal_mode": "wal", "foreign_keys": 1, "recursive_triggers": 1}:
            raise ConnectionConfigError(f"could not apply required settings: {settings}")
        conn.settings = settings
        if conn.role is Role.LEARNER:
            conn.set_authorizer(_learner_authorizer)  # last: it also blocks PRAGMA
    except BaseException:
        conn.close()
        raise
    return conn
