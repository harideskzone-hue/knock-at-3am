"""Append to and verify the hash-chained audit log. Core writes it; the learner cannot."""

from __future__ import annotations

import sqlite3

from engine.audit import AuditRow, ChainBreak, find_break, next_row


def read_all(conn: sqlite3.Connection) -> list[AuditRow]:
    return [
        AuditRow(*tuple(r))
        for r in conn.execute(
            "SELECT id, ts, actor, action, target, detail, prev_hash, hash"
            " FROM audit_log ORDER BY id"
        )
    ]


def append(
    conn: sqlite3.Connection, *, ts: int, actor: str, action: str, target: str, detail: str
) -> AuditRow:
    """Add one row, chained to the last. Safe inside or outside a caller's transaction."""
    own = not conn.in_transaction
    if own:
        conn.execute("BEGIN IMMEDIATE")
    try:
        last = conn.execute(
            "SELECT id, ts, actor, action, target, detail, prev_hash, hash"
            " FROM audit_log ORDER BY id DESC LIMIT 1"
        ).fetchone()
        row = next_row(
            AuditRow(*tuple(last)) if last else None,
            ts=ts,
            actor=actor,
            action=action,
            target=target,
            detail=detail,
        )
        conn.execute(
            "INSERT INTO audit_log(id, ts, actor, action, target, detail, prev_hash, hash)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (
                row.id,
                row.ts,
                row.actor,
                row.action,
                row.target,
                row.detail,
                row.prev_hash,
                row.hash,
            ),
        )
        if own:
            conn.execute("COMMIT")
    except BaseException:
        if own:
            conn.execute("ROLLBACK")
        raise
    return row


def verify(conn: sqlite3.Connection, expected_head: str | None = None) -> ChainBreak | None:
    """None if the chain is intact. Pass a hash saved elsewhere to also catch a cut-off tail."""
    return find_break(read_all(conn), expected_head)
