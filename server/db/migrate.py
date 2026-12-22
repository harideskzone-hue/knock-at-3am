"""Versioned, re-runnable migrations."""

from __future__ import annotations

import hashlib
import re
import sqlite3
import time
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
_NAME = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")

_BOOTSTRAP = """
CREATE TABLE IF NOT EXISTS schema_migration (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    applied_at INTEGER NOT NULL
)
"""

# The ledger exists before any migration runs, so its protection lives here.
_BOOTSTRAP_TRIGGERS = (
    """CREATE TRIGGER IF NOT EXISTS schema_migration_no_update BEFORE UPDATE ON schema_migration
    BEGIN SELECT RAISE(ABORT, 'schema_migration is insert-only: UPDATE refused'); END""",
    """CREATE TRIGGER IF NOT EXISTS schema_migration_no_delete BEFORE DELETE ON schema_migration
    BEGIN SELECT RAISE(ABORT, 'schema_migration is insert-only: DELETE refused'); END""",
)


class MigrationError(RuntimeError):
    pass


def _statements(script: str) -> list[str]:
    out: list[str] = []
    buf = ""
    for line in script.splitlines(keepends=True):
        buf += line
        if sqlite3.complete_statement(buf):
            if buf.strip():
                out.append(buf.strip())
            buf = ""
    if buf.strip() and not all(
        ln.strip().startswith("--") or not ln.strip() for ln in buf.splitlines()
    ):
        raise MigrationError("migration ends with an incomplete statement")
    return out


def current_version(conn: sqlite3.Connection) -> int:
    has = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migration'"
    ).fetchone()
    if not has:
        return 0
    row = conn.execute("SELECT COALESCE(MAX(version), 0) AS v FROM schema_migration").fetchone()
    return int(row["v"])


def migrate(conn: sqlite3.Connection, directory: Path = MIGRATIONS_DIR) -> list[int]:
    """Apply pending migrations in order; return the versions applied."""
    conn.execute(_BOOTSTRAP)
    for trigger in _BOOTSTRAP_TRIGGERS:
        conn.execute(trigger)
    files = sorted(directory.glob("*.sql"))
    versions: list[tuple[int, str, Path]] = []
    for f in files:
        m = _NAME.match(f.name)
        if not m:
            raise MigrationError(f"bad migration file name: {f.name}")
        versions.append((int(m.group(1)), m.group(2), f))
    if [v for v, _, _ in versions] != list(range(1, len(versions) + 1)):
        raise MigrationError("migration versions must run 1, 2, 3 ... without gaps")
    applied = {
        int(r["version"]): str(r["sha256"])
        for r in conn.execute("SELECT version, sha256 FROM schema_migration")
    }
    known = len(versions)
    if applied and max(applied) > known:
        raise MigrationError(
            f"this database is at schema version {max(applied)}, newer than this code "
            f"(which knows up to version {known}); refusing to run. Use the newer code."
        )
    done: list[int] = []
    for version, name, path in versions:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if version in applied:
            if applied[version] != digest:
                raise MigrationError(f"migration {version} was changed after it was applied")
            continue
        conn.execute("BEGIN IMMEDIATE")
        try:
            for stmt in _statements(path.read_text()):
                conn.execute(stmt)
            conn.execute(
                "INSERT INTO schema_migration(version, name, sha256, applied_at) VALUES (?,?,?,?)",
                (version, name, digest, int(time.time() * 1000)),
            )
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        done.append(version)
    return done


def expected_schema_version(directory: Path = MIGRATIONS_DIR) -> int:
    """The newest version the shipped migration files bring a database to."""
    return len(list(directory.glob("*.sql")))
