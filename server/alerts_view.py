"""The current view of alerts (Phase 2, B5): what a reader should see now.

Alerts linked by `merged_with` notes are joined into one group, every record of the group is
listed, and the reason is built again from the records the group holds now. The reason stored
when each alert was created stays in the alert row and is listed as `original_reasons`.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections import defaultdict
from dataclasses import dataclass, field

from engine.alert_order import GUESS_AFTER_MS, Assessed, OrderInput, Placed, assess, positions
from engine.alerts import Rule
from engine.explain import ranking_fact
from engine.rules import RULE_VERSION, RuleRecord, describe
from server.alerts_store import load_places


@dataclass(frozen=True, slots=True)
class AlertView:
    id: int  # the lowest alert id of the group
    alert_ids: tuple[int, ...]
    rule: str
    user_key: str
    user_name: str
    pair: tuple[int, int] | None
    record_ids: tuple[int, ...]  # time order
    first_ts: int
    last_ts: int
    reason: str
    original_reasons: tuple[str, ...]


def _find(parent: dict[int, int], a: int) -> int:
    while parent[a] != a:
        parent[a] = parent[parent[a]]
        a = parent[a]
    return a


def current_view(
    conn: sqlite3.Connection,
    tz: str,
    *,
    rule: str | None = None,
    user: str | None = None,
    since: int | None = None,
    until: int | None = None,
) -> list[AlertView]:
    return [v for v, _ in _views(conn, tz, rule=rule, user=user, since=since, until=until)]


def _views(
    conn: sqlite3.Connection,
    tz: str,
    *,
    rule: str | None = None,
    user: str | None = None,
    since: int | None = None,
    until: int | None = None,
) -> list[tuple[AlertView, list[RuleRecord]]]:
    where, args = ["rule_version = ?"], [RULE_VERSION]
    if rule is not None:
        where.append("rule = ?")
        args.append(rule)
    if user is not None:
        where.append("user_key = ?")
        args.append(user)
    alerts = {
        r["id"]: r
        for r in conn.execute(
            # only fixed column names are joined here; every value is a bound parameter
            f"SELECT id, rule, user_key, reason FROM alert WHERE {' AND '.join(where)}",  # noqa: S608
            args,
        )
    }
    if not alerts:
        return []
    ids_json = json.dumps(sorted(alerts))
    members: dict[int, list[int]] = defaultdict(list)
    for a, e in conn.execute(
        "SELECT alert_id, event_id FROM alert_event WHERE alert_id IN"
        " (SELECT value FROM json_each(?)) ORDER BY alert_id, seq",
        (ids_json,),
    ):
        members[a].append(e)
    parent = {a: a for a in alerts}
    for (detail,) in conn.execute(
        "SELECT detail FROM alert_note WHERE kind = 'merged_with' AND alert_id IN"
        " (SELECT value FROM json_each(?))",
        (ids_json,),
    ):
        group = [a for a in json.loads(detail)["alerts"] if a in parent]
        for a in group[1:]:
            ra, rb = _find(parent, group[0]), _find(parent, a)
            if ra != rb:
                parent[max(ra, rb)] = min(ra, rb)
    groups: dict[int, list[int]] = defaultdict(list)
    for a in sorted(alerts):
        groups[_find(parent, a)].append(a)
    event_ids = sorted({e for es in members.values() for e in es})
    events = {
        r[0]: r
        for r in conn.execute(
            "SELECT id, user_key, ts_utc, place_id, success, city_raw, user_name FROM event"
            " WHERE id IN (SELECT value FROM json_each(?))",
            (json.dumps(event_ids),),
        )
    }
    places = load_places(conn)
    out: list[tuple[AlertView, list[RuleRecord]]] = []
    for root, ids in groups.items():
        rec_ids = {e for a in ids for e in members[a]}
        recs = sorted(
            (
                RuleRecord(e[0], e[1], e[2], e[3], bool(e[4]), e[5])
                for e in (events[i] for i in rec_ids)
            ),
            key=lambda r: (r.ts_utc, r.id),
        )
        first, last = recs[0].ts_utc, recs[-1].ts_utc
        if since is not None and last < since:
            continue
        if until is not None and first > until:
            continue
        the_rule = Rule(alerts[root]["rule"])
        pair = None
        if the_rule is Rule.TWO_CITY:
            pids = sorted({r.place_id for r in recs if r.place_id is not None})
            pair = (pids[0], pids[1])
        out.append(
            (
                AlertView(
                    id=root,
                    alert_ids=tuple(ids),
                    rule=the_rule.value,
                    user_key=alerts[root]["user_key"],
                    user_name=events[recs[-1].id][6],
                    pair=pair,
                    record_ids=tuple(r.id for r in recs),
                    first_ts=first,
                    last_ts=last,
                    reason=describe(the_rule, recs, places, tz, pair),
                    original_reasons=tuple(alerts[a]["reason"] for a in ids),
                ),
                recs,
            )
        )
    out.sort(key=lambda x: (x[0].last_ts, x[0].id), reverse=True)  # newest first
    return out


# ---- Phase 3: the ordered view, with a cache that can never be stale ---------------------------
@dataclass(frozen=True, slots=True)
class Entry:
    view: AlertView
    placed: Placed  # position is in the whole current view, worst first
    guessed_by: tuple[int, ...]
    fact: str  # the reason with the facts that placed it, built when read, never stored


# Every table the view reads is insert-only (update and delete are refused by triggers), so the
# largest rowid of each says exactly which rows exist. Read inside the same read transaction as
# the view itself, it names the snapshot the view was built from.
_STATE_TABLES = ("event", "alert", "alert_event", "alert_note", "place")


def state_key(conn: sqlite3.Connection) -> tuple[int, ...]:
    return tuple(
        int(conn.execute(f"SELECT coalesce(max(rowid), 0) FROM {t}").fetchone()[0])  # noqa: S608
        for t in _STATE_TABLES
    )


Assessment = tuple[AlertView, Assessed, str]  # the view, its facts, its ranking fact


@dataclass
class SnapshotCache:
    """The last ordered view built. Rebuilt per user when the state key moves on."""

    key: tuple[int, ...] | None = None
    per_user: dict[str, list[Assessment]] = field(default_factory=dict)
    entries: list[Entry] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)
    rebuilds: int = 0  # users recomputed, for tests and measurements


def _touched_users(conn: sqlite3.Connection, old: tuple[int, ...]) -> set[str]:
    ev, al, ae, an, _pl = old
    users = {
        r[0] for r in conn.execute("SELECT DISTINCT user_key FROM event WHERE rowid > ?", (ev,))
    }
    users |= {
        r[0] for r in conn.execute("SELECT DISTINCT user_key FROM alert WHERE rowid > ?", (al,))
    }
    users |= {
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT a.user_key FROM alert_event x JOIN alert a ON a.id = x.alert_id"
            " WHERE x.rowid > ?",
            (ae,),
        )
    }
    users |= {
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT a.user_key FROM alert_note n JOIN alert a ON a.id = n.alert_id"
            " WHERE n.rowid > ?",
            (an,),
        )
    }
    return users


def _assess_users(
    conn: sqlite3.Connection, tz: str, users: set[str] | None
) -> dict[str, list[Assessment]]:
    """Facts for these users' alerts (all users when None). Facts never cross users."""
    places = load_places(conn)
    found: list[tuple[AlertView, list[RuleRecord]]] = []
    if users is None:
        found = _views(conn, tz)
    else:
        for u in sorted(users):
            found += _views(conn, tz, user=u)
    by_user: dict[str, list[tuple[AlertView, list[RuleRecord]]]] = defaultdict(list)
    for v, recs in found:
        by_user[v.user_key].append((v, recs))
    out: dict[str, list[Assessment]] = {u: [] for u in users or ()}
    for u, items in by_user.items():
        inputs = []
        nearby_of: dict[int, tuple[RuleRecord, ...]] = {}
        for v, recs in items:
            nearby: tuple[RuleRecord, ...] = ()
            if v.rule == Rule.BURST.value:
                nearby = tuple(
                    RuleRecord(r[0], r[1], r[2], r[3], bool(r[4]), r[5])
                    for r in conn.execute(
                        "SELECT id, user_key, ts_utc, place_id, success, city_raw FROM event"
                        " WHERE user_key = ? AND success = 1 AND ts_utc BETWEEN ? AND ?"
                        " ORDER BY ts_utc, id",
                        (u, v.first_ts, v.last_ts + GUESS_AFTER_MS),
                    )
                )
            nearby_of[v.id] = nearby
            inputs.append(
                OrderInput(
                    id=v.id,
                    rule=Rule(v.rule),
                    user_key=v.user_key,
                    user_name=v.user_name,
                    pair=v.pair,
                    records=tuple(recs),
                    nearby_successes=nearby,
                )
            )
        facts = {a.id: a for a in assess(inputs, places, tz)}
        out[u] = []
        for v, recs in items:
            a = facts[v.id]
            guess_ids = set(a.guessed_by)
            guessed = [r for r in nearby_of[v.id] if r.id in guess_ids]
            text = ranking_fact(
                rule=Rule(v.rule),
                reason=v.reason,
                records=recs,
                guessed=guessed,
                too_fast_kmh=a.too_fast_kmh,
                repeats=a.repeats,
                user_name=v.user_name,
                places=places,
            )
            out[u].append((v, a, text))
    return out


def assess_users(conn: sqlite3.Connection, tz: str, users: set[str]) -> dict[str, list[Assessment]]:
    """Facts, levels and ranking facts for these users' alerts only (facts never cross users)."""
    return _assess_users(conn, tz, users)


def ordered_snapshot(
    conn: sqlite3.Connection, tz: str, *, cache: SnapshotCache | None
) -> list[Entry]:
    """The whole current view, worst first ("order-1"). Run it inside one read transaction:
    the state key and the rows are then read from the same snapshot, so a cached answer is
    used only when no row has been added since it was built."""
    own = not conn.in_transaction
    if own:
        conn.execute("BEGIN")
    try:
        key = state_key(conn)
        if cache is None:
            per_user = _assess_users(conn, tz, None)
            return _entries(per_user)
        with cache.lock:
            if cache.key == key:
                return cache.entries
            if cache.key is None or cache.key[4] != key[4]:  # first build, or places changed
                cache.per_user = _assess_users(conn, tz, None)
                cache.rebuilds += len(cache.per_user)
            else:
                users = _touched_users(conn, cache.key)
                cache.per_user.update(_assess_users(conn, tz, users))
                cache.rebuilds += len(users)
            cache.entries = _entries(cache.per_user)
            cache.key = key
            return cache.entries
    finally:
        if own:
            conn.execute("ROLLBACK")


def _entries(per_user: dict[str, list[Assessment]]) -> list[Entry]:
    views = {a.id: (v, f) for items in per_user.values() for v, a, f in items}
    assessed = [a for items in per_user.values() for _, a, _f in items]
    return [
        Entry(view=views[p.id][0], placed=p, guessed_by=p.guessed_by, fact=views[p.id][1])
        for p in positions(assessed)
    ]
