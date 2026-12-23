"""Shared helpers: a migrated database and one valid row in every table."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from engine.ordering import OrderKey
from server.db.audit import append as audit_append
from server.db.connection import Role, connect
from server.db.migrate import migrate

# Blueprint section 12, INSERT ONLY block, plus the migration ledger (decision D2).
INSERT_ONLY = (
    "import_batch",
    "event",
    "rejected_row",
    "alert",
    "alert_event",
    "alert_note",
    "review",
    "audit_log",
    "schema_migration",
    "rule_coverage",
    "review_undo",
)

# Every table in section 12 (plus schema_migration).
ALL_TABLES = (
    *INSERT_ONLY,
    "assessment",
    "case_file",
    "case_member",
    "case_alert",
    "case_link",
    "learning_state",
    "checkpoint",
    "trust",
    "blind_spot",
    "place",
    "place_alias",
    "eval_run",
    "setting",
)

# One harmless column per insert-only table that a tamper attempt would change.
TAMPER_COLUMN = {
    "import_batch": "file_name",
    "event": "city_raw",
    "rejected_row": "reason",
    "alert": "reason",
    "alert_event": "added_at",
    "alert_note": "detail",
    "review": "note",
    "audit_log": "detail",
    "schema_migration": "name",
    "rule_coverage": "covered_at",
    "review_undo": "reviewer",
}

KEY = OrderKey(1_700_000_000_000, "priya", "Chennai", True, 0).encode()


def new_db(tmp_path: Path, name: str = "vizhi.db") -> Path:
    path = tmp_path / name
    conn = connect(path, Role.CORE)
    try:
        migrate(conn)
    finally:
        conn.close()
    return path


@dataclass(frozen=True)
class Seeded:
    path: Path


def seed_all(conn: sqlite3.Connection) -> None:
    """One valid row in each insert-only table (and a place)."""
    conn.execute(
        "INSERT INTO place(id, city, country, lat, lon) VALUES (1,'Chennai','IN',13.08,80.27)"
    )
    conn.execute(
        "INSERT INTO import_batch(id, file_name, sha256, rows_ok, rows_bad, imported_at)"
        " VALUES (1,'logins.csv',?,1,1,1700000000000)",
        ("a" * 64,),
    )
    conn.execute(
        "INSERT INTO event(id, batch_id, line_no, raw_text, order_key, user_key, user_name,"
        " ts_utc, received_at, city_raw, place_id, success, event_id)"
        " VALUES (1,1,2,'Priya,2026-01-01,Chennai,ok',?,'priya','Priya',1700000000000,"
        "1700000000100,'Chennai',1,1,'e1')",
        (KEY,),
    )
    conn.execute(
        "INSERT INTO rejected_row(id, batch_id, line_no, raw_text, reason)"
        " VALUES (1,1,3,'bad,,','missing city')"
    )
    conn.execute(
        "INSERT INTO alert(id, alert_key, rule, user_key, trigger_event_id, fired_ts, created_at,"
        " reason, params_json, rule_version) VALUES (1,'BURST|priya|k','BURST','priya',1,"
        "1700000000000,1700000000200,'5 failures in 10 minutes','{}','1')"
    )
    conn.execute(
        "INSERT INTO alert_event(alert_id, seq, event_id, role, added_at)"
        " VALUES (1,0,1,'trigger',1700000000200)"
    )
    conn.execute(
        "INSERT INTO alert_note(id, alert_id, kind, detail, created_at)"
        " VALUES (1,1,'late_record','late row joined',1700000000300)"
    )
    conn.execute(
        "INSERT INTO review(id, case_key, decision, note, reviewer, ts)"
        " VALUES (1,'case-1','not_them','owner checked','Owner',1700000000400)"
    )
    has_coverage = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='rule_coverage'"
    ).fetchone()
    if has_coverage:  # migration 0004 and later; older schemas are seeded in upgrade tests
        conn.execute(
            "INSERT INTO rule_coverage(id, rule_version, from_event_id, to_event_id, covered_at)"
            " VALUES (1,'rules-1',1,1,1700000000450)"
        )
    has_undo = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='review_undo'"
    ).fetchone()
    if has_undo:  # migration 0005 and later
        conn.execute(
            "INSERT INTO review_undo(id, review_id, reviewer, ts)"
            " VALUES (1,1,'Owner',1700000000460)"
        )
    audit_append(conn, ts=1700000000500, actor="core", action="seed", target="alert:1", detail="{}")


def snapshot(conn: sqlite3.Connection, table: str) -> list[tuple[object, ...]]:
    return [tuple(r) for r in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]  # noqa: S608
