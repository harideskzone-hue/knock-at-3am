"""Reviews (Phase 7): "it was them", "not them", "not sure", with undo and the audit log.

A review is about the alerts of one case as they were when reviewed (case_key lists their
alert ids). Undo is a new row in review_undo. Reviews never remove, hide, reorder or lower a
required alert: nothing in the Alert centre reads them. "It was them" releases that case's
logins to the ledger (K-9): a new country then teaches that person, and only that person.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass

from server.alerts_view import Entry

PREFIX = "alerts:"


def case_key(alert_ids: Iterable[int]) -> str:
    return PREFIX + ",".join(str(i) for i in sorted(alert_ids))


def key_alerts(key: str) -> frozenset[int]:
    if not key.startswith(PREFIX):
        return frozenset()
    return frozenset(int(x) for x in key[len(PREFIX) :].split(",") if x)


@dataclass(frozen=True, slots=True)
class Review:
    id: int
    case_key: str
    decision: str
    note: str
    reviewer: str
    ts: int
    undone_by: str | None
    undone_ts: int | None


def all_reviews(conn: sqlite3.Connection) -> list[Review]:
    return [
        Review(r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7])
        for r in conn.execute(
            "SELECT r.id, r.case_key, r.decision, r.note, r.reviewer, r.ts, u.reviewer, u.ts"
            " FROM review r LEFT JOIN review_undo u ON u.review_id = r.id ORDER BY r.id"
        )
    ]


def current_decisions(reviews: Iterable[Review]) -> dict[str, Review]:
    """For each case key, its latest review that is not undone."""
    out: dict[str, Review] = {}
    for r in reviews:
        if r.undone_ts is None:
            out[r.case_key] = r
    return out


def released_records(conn: sqlite3.Connection, entries: Iterable[Entry]) -> frozenset[int]:
    """Record ids of the alerts in every case whose current decision is "it was them"."""
    trusted: set[int] = set()
    for r in current_decisions(all_reviews(conn)).values():
        if r.decision == "it_was_them":
            trusted |= key_alerts(r.case_key)
    if not trusted:
        return frozenset()
    return frozenset(i for e in entries if e.view.id in trusted for i in e.view.record_ids)


def review_state(conn: sqlite3.Connection) -> tuple[int, int]:
    a = conn.execute("SELECT coalesce(max(rowid), 0) FROM review").fetchone()[0]
    b = conn.execute("SELECT coalesce(max(rowid), 0) FROM review_undo").fetchone()[0]
    return int(a), int(b)
