"""Notices from new-country-1, computed when read and never stored (D83). They are not required
alerts: nothing here touches the alert tables, totals or order-1.

Kept per user and rebuilt only for users with new records, like the ordered view."""

from __future__ import annotations

import json
import sqlite3
import threading
from dataclasses import dataclass, field

from engine.new_country import NewCountry, new_country_notices
from engine.rules import RuleRecord


@dataclass
class NoticeCache:
    event_key: int | None = None
    per_user: dict[str, list[NewCountry]] = field(default_factory=dict)
    # every notice with its required alert (or None), uncaught first; for one state key
    ranked: list[tuple[NewCountry, int | None]] = field(default_factory=list)
    ranked_key: tuple[int, ...] | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)


def _records(conn: sqlite3.Connection, users: list[str] | None) -> dict[str, list[RuleRecord]]:
    sql = "SELECT id, user_key, ts_utc, place_id, success, city_raw FROM event"
    sql += " WHERE success = 1 AND place_id IS NOT NULL"
    args: tuple[object, ...] = ()
    if users is not None:
        sql += " AND user_key IN (SELECT value FROM json_each(?))"
        args = (json.dumps(users),)
    out: dict[str, list[RuleRecord]] = {u: [] for u in users or []}
    for r in conn.execute(sql, args):
        out.setdefault(r[1], []).append(RuleRecord(r[0], r[1], r[2], r[3], bool(r[4]), r[5]))
    return out


def current_notices(
    conn: sqlite3.Connection, tz: str, cache: NoticeCache | None = None
) -> list[NewCountry]:
    """Every notice, in (ts_utc, id) order."""
    cache = cache if cache is not None else NoticeCache()
    countries = {r[0]: r[1] for r in conn.execute("SELECT id, country FROM place")}
    with cache.lock:
        (key,) = conn.execute("SELECT coalesce(max(rowid), 0) FROM event").fetchone()
        if cache.event_key is None:
            todo = _records(conn, None)
        elif key != cache.event_key:
            users = [
                r[0]
                for r in conn.execute(
                    "SELECT DISTINCT user_key FROM event WHERE rowid > ?", (cache.event_key,)
                )
            ]
            todo = _records(conn, users)
        else:
            todo = {}
        for user, recs in todo.items():
            cache.per_user[user] = new_country_notices(recs, countries, tz)
        cache.event_key = key
        found = [n for ns in cache.per_user.values() for n in ns]
    return sorted(found, key=lambda n: (n.ts_utc, n.event_id))
