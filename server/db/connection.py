"""The ONLY place a SQLite connection may be created.

`tools/check_connections.py` fails `make check` if any other file creates one.

Every connection, whatever its role, gets WAL, foreign keys and recursive triggers, and the
factory reads them back. `recursive_triggers` matters: without it `INSERT OR REPLACE` overwrites a
protected row without firing the delete trigger (blueprint section 12).

Roles
-----
core     full access; the only role that may write facts, alerts, reviews and the audit log.
learner  an authorizer ALLOW-LIST: read, transactions, INSERT into the learned tables, and UPDATE
         of `is_current` on assessment and case_file. Everything else is denied by default. This
         protects against mistakes in learner code. It is not a sandbox against hostile code in
         the same process.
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


class DatabaseMissing(RuntimeError):
    """The database file is not there. Only start-up may create a database."""


class VizhiConnection(sqlite3.Connection):
    role: Role
    settings: dict[str, str | int]


# ALLOW-LIST. Anything not named here is denied, including every future table and every SQL
# action SQLite adds later. The learner may read, use transactions, add rows to the learned
# tables below, and flip `is_current` on two of them. Nothing else.
LEARNER_INSERT_TABLES = frozenset(
    {
        "assessment",
        "case_file",
        "case_member",
        "case_alert",
        "case_link",
        "learning_state",
        "checkpoint",
        "blind_spot",
    }
)
LEARNER_UPDATE_COLUMNS: dict[str, frozenset[str]] = {
    "assessment": frozenset({"is_current"}),
    "case_file": frozenset({"is_current"}),
}
_SQLITE_RECURSIVE = 33  # not named in Python's sqlite3 module
_ALWAYS_OK = {
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_SELECT,
    sqlite3.SQLITE_FUNCTION,
    sqlite3.SQLITE_TRANSACTION,
    sqlite3.SQLITE_SAVEPOINT,
    _SQLITE_RECURSIVE,
}


_LEARNER_TEMP_TRIGGER = """
CREATE TEMP TRIGGER learner_no_verified_link BEFORE INSERT ON main.case_link
WHEN NEW.strength = 'verified'
BEGIN
    SELECT RAISE(ABORT, 'the learner may not insert a verified link');
END
"""


def _learner_authorizer(
    action: int, arg1: str | None, arg2: str | None, db: str | None, source: str | None
) -> int:
    if action in _ALWAYS_OK:
        return sqlite3.SQLITE_OK
    table = (arg1 or "").lower()
    if action == sqlite3.SQLITE_INSERT and table in LEARNER_INSERT_TABLES:
        return sqlite3.SQLITE_OK
    if (
        action == sqlite3.SQLITE_UPDATE
        and arg2 is not None
        and arg2.lower() in LEARNER_UPDATE_COLUMNS.get(table, frozenset())
    ):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY  # deny by default


def effective_settings(conn: sqlite3.Connection) -> dict[str, str | int]:
    """Settings the factory verified when it created the connection."""
    if not isinstance(conn, VizhiConnection):
        raise ConnectionConfigError("this connection did not come from the factory")
    return dict(conn.settings)


def connect(
    path: str | Path, role: Role, busy_timeout: float = 5.0, *, create: bool = True
) -> VizhiConnection:
    """Open a connection. `busy_timeout` is how long a write waits for another writer.
    With `create=False` a missing file raises DatabaseMissing instead of being created
    (SQLite's `mode=rw`, so there is no gap between checking and opening)."""
    if str(path) in ("", ":memory:") or str(path).startswith("file::memory:"):
        raise ConnectionConfigError("in-memory databases cannot use WAL; give a file path")
    if create:
        conn = sqlite3.connect(
            str(path), isolation_level=None, factory=VizhiConnection, timeout=busy_timeout
        )
    else:
        try:
            conn = sqlite3.connect(
                Path(path).absolute().as_uri() + "?mode=rw",
                uri=True,
                isolation_level=None,
                factory=VizhiConnection,
                timeout=busy_timeout,
            )
        except sqlite3.OperationalError as exc:
            raise DatabaseMissing(f"the database file is missing: {Path(path).name}") from exc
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
            # Ruling R9: the learner never inserts a verified link, even with a matching review.
            # A TEMP trigger lives in this connection only, so it is not in the stored schema,
            # and the authorizer below stops the learner dropping it.
            try:
                conn.execute(_LEARNER_TEMP_TRIGGER)
            except sqlite3.OperationalError as exc:
                raise ConnectionConfigError(
                    f"cannot protect a learner connection ({exc}); migrate the database first"
                ) from exc
            conn.set_authorizer(_learner_authorizer)  # last: it also blocks PRAGMA
    except BaseException:
        conn.close()
        raise
    return conn
