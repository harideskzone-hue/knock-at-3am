"""Helpers for Phase 2 storage tests."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from server.db.connection import Role, connect
from server.places_seed import seed_places

ALERT_TABLES = [
    "event",
    "import_batch",
    "alert",
    "alert_event",
    "alert_note",
    "audit_log",
    "rule_coverage",
    "rejected_row",
]


def seeded_db(db_path: Path) -> Path:
    conn = connect(db_path, Role.CORE)
    try:
        seed_places(conn)
    finally:
        conn.close()
    return db_path


def iso(ms: int) -> str:
    return (
        datetime.fromtimestamp(ms / 1000, UTC).strftime("%Y-%m-%dT%H:%M:%S.") + f"{ms % 1000:03d}Z"
    )


def live(user: str, ms: int, city: str, ok: bool) -> dict[str, Any]:
    return {"user": user, "time": iso(ms), "city": city, "success": ok}


def q(db: Path, sql: str, *args: object) -> list[sqlite3.Row]:
    conn = connect(db, Role.CORE)
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def counts(db: Path) -> dict[str, int]:
    return {t: int(q(db, f"SELECT count(*) FROM {t}")[0][0]) for t in ALERT_TABLES}


def state(db: Path) -> dict[str, list[tuple[object, ...]]]:
    return {t: [tuple(r) for r in q(db, f"SELECT * FROM {t} ORDER BY rowid")] for t in ALERT_TABLES}
