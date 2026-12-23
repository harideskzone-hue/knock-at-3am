"""The learned order (Phase 5): evidence for every login from engine/ledger.py, computed when
read and cached until a record is added. Any error or non-finite number turns learning off: the
caller gets the message and the fixed rules continue unchanged (D94)."""

from __future__ import annotations

import sqlite3
import threading
from dataclasses import dataclass, field

from engine.ledger import Evidence, LedgerError, evidence
from engine.rules import RuleRecord
from server.alerts_store import load_places

OFF = "Learned order is off: {why}. The fixed rules continue."


@dataclass
class LearnedCache:
    key: tuple[int, frozenset[int]] | None = None
    ev: dict[int, Evidence] = field(default_factory=dict)
    error: str | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)


def current_evidence(
    conn: sqlite3.Connection,
    tz: str,
    cache: LearnedCache,
    released: frozenset[int] = frozenset(),
) -> tuple[dict[int, Evidence], str | None]:
    """released: logins the owner confirmed ("it was them"); see server/reviews.py."""
    (last,) = conn.execute("SELECT coalesce(max(rowid), 0) FROM event").fetchone()
    key = (int(last), released)
    with cache.lock:
        if cache.key == key:
            return cache.ev, cache.error
        try:
            places = load_places(conn)
            country = {r[0]: r[1] for r in conn.execute("SELECT id, country FROM place")}
            recs = [
                RuleRecord(r[0], r[1], r[2], r[3], bool(r[4]), r[5])
                for r in conn.execute(
                    "SELECT id, user_key, ts_utc, place_id, success, city_raw FROM event"
                )
            ]
            cache.ev = evidence(recs, places, country, tz, released)
            cache.error = None
        except (LedgerError, ArithmeticError, ValueError) as exc:
            cache.ev, cache.error = {}, OFF.format(why=str(exc) or type(exc).__name__)
        cache.key = key
        return cache.ev, cache.error
