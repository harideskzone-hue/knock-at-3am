"""Store what the rules find (Phase 2, B4). Runs INSIDE the caller's transaction, so a record
and the alerts it causes commit together or not at all.

For every user touched by new records, the rules are run over each ISLAND that holds a new
record: the user's records reached from it without a gap of more than ISLAND_GAP_MS (Phase 3,
A2). No group can cross such a gap, so this equals running them over the whole history. The
island is found with range queries, never by loading the history, and only the stored alerts
holding records of the island are reconciled:
- a new group becomes a new alert (its records are `trigger` rows in alert_event);
- records that grow an existing group are added as `extension` rows; the alert row never
  changes;
- a group that now spans several stored alerts keeps them all and gives each a `merged_with`
  note (once);
- a new record that is late (an earlier time than records already stored for that user, not
  counting records with a clock problem) and creates or extends an alert adds a `late_record`
  note.
Every alert, extension and note gets an audit row in the same transaction.
"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field

from engine.alerts import Rule
from engine.rules import (
    ISLAND_GAP_MS,
    RULE_VERSION,
    Group,
    PlacePoint,
    RuleRecord,
    describe,
    evaluate,
    params,
)
from server.db import audit

# A record more than this after the moment it was received has a clock problem (future time).
FUTURE_MS = 5 * 60 * 1000


class RulesInconsistent(RuntimeError):
    """A stored alert is not inside any group the rules find now. Never silently repaired."""


@dataclass
class RulesOutcome:
    records_checked: int = 0
    records_evaluated: int = 0  # records the rules looked at: the islands, not whole histories
    created: int = 0
    extended: int = 0
    notes: int = 0
    alert_ids: list[int] = field(default_factory=list)  # created or extended, in order


@dataclass
class _Stored:
    id: int
    rule: Rule
    records: set[int]
    next_seq: int


def load_places(conn: sqlite3.Connection) -> dict[int, PlacePoint]:
    return {
        r["id"]: PlacePoint(r["id"], r["city"], r["lat"], r["lon"])
        for r in conn.execute("SELECT id, city, lat, lon FROM place")
    }


def _island(conn: sqlite3.Connection, user: str, t: int) -> tuple[int, int]:
    """Earliest and latest time of the island holding time t. Each step is one index lookup."""
    lo = hi = t
    while True:
        (step,) = conn.execute(
            "SELECT min(ts_utc) FROM event WHERE user_key = ? AND ts_utc >= ? AND ts_utc < ?",
            (user, lo - ISLAND_GAP_MS, lo),
        ).fetchone()
        if step is None:
            break
        lo = step
    while True:
        (step,) = conn.execute(
            "SELECT max(ts_utc) FROM event WHERE user_key = ? AND ts_utc > ? AND ts_utc <= ?",
            (user, hi, hi + ISLAND_GAP_MS),
        ).fetchone()
        if step is None:
            break
        hi = step
    return lo, hi


def _records(conn: sqlite3.Connection, user: str, lo: int, hi: int) -> list[RuleRecord]:
    return [
        RuleRecord(r[0], r[1], r[2], r[3], bool(r[4]), r[5])
        for r in conn.execute(
            "SELECT id, user_key, ts_utc, place_id, success, city_raw FROM event"
            " WHERE user_key = ? AND ts_utc BETWEEN ? AND ?",
            (user, lo, hi),
        )
    ]


def _stored_alerts(conn: sqlite3.Connection, user: str, lo: int, hi: int) -> dict[int, _Stored]:
    """Alerts of this rule version holding at least one record of the island."""
    out: dict[int, _Stored] = {}
    for r in conn.execute(
        "SELECT a.id, a.rule, ae.event_id, ae.seq FROM alert a"
        " JOIN alert_event ae ON ae.alert_id = a.id"
        " WHERE a.rule_version = ? AND a.id IN ("
        "   SELECT x.alert_id FROM event e JOIN alert_event x ON x.event_id = e.id"
        "   WHERE e.user_key = ? AND e.ts_utc BETWEEN ? AND ?)"
        " ORDER BY a.id, ae.seq",
        (RULE_VERSION, user, lo, hi),
    ):
        s = out.setdefault(r[0], _Stored(r[0], Rule(r[1]), set(), 0))
        s.records.add(r[2])
        s.next_seq = max(s.next_seq, r[3] + 1)
    return out


def _latest_before(conn: sqlite3.Connection, user: str, new_json: str) -> int | None:
    """The latest time among this user's records stored before this transaction, leaving out
    records with a clock problem (a future time must not make every later record late)."""
    row = conn.execute(
        "SELECT ts_utc FROM event WHERE user_key = ? AND ts_utc <= received_at + ?"
        " AND id NOT IN (SELECT value FROM json_each(?)) ORDER BY ts_utc DESC LIMIT 1",
        (user, FUTURE_MS, new_json),
    ).fetchone()
    return None if row is None else int(row[0])


def _merged_pairs(conn: sqlite3.Connection, ids: Iterable[int]) -> set[frozenset[int]]:
    pairs: set[frozenset[int]] = set()
    for (detail,) in conn.execute(
        "SELECT detail FROM alert_note WHERE kind = 'merged_with'"
        " AND alert_id IN (SELECT value FROM json_each(?))",
        (json.dumps(sorted(ids)),),
    ):
        group = json.loads(detail)["alerts"]
        pairs.update(frozenset((a, b)) for a in group for b in group if a < b)
    return pairs


def _note(
    conn: sqlite3.Connection,
    alert_id: int,
    kind: str,
    detail: dict[str, object],
    now: int,
    out: RulesOutcome,
) -> None:
    text = json.dumps(detail, sort_keys=True)
    conn.execute(
        "INSERT INTO alert_note(alert_id, kind, detail, created_at) VALUES (?,?,?,?)",
        (alert_id, kind, text, now),
    )
    audit.append(
        conn,
        ts=now,
        actor="rules",
        action="alert_note",
        target=f"alert:{alert_id}",
        detail=json.dumps({"kind": kind, **detail}, sort_keys=True),
    )
    out.notes += 1


def _apply_user(
    conn: sqlite3.Connection,
    user: str,
    new: set[int],
    new_json: str,
    places: dict[int, PlacePoint],
    tz: str,
    now: int,
    out: RulesOutcome,
) -> None:
    times = sorted(
        r[0]
        for r in conn.execute(
            "SELECT ts_utc FROM event WHERE user_key = ?"
            " AND id IN (SELECT value FROM json_each(?))",
            (user, new_json),
        )
    )
    latest_before = _latest_before(conn, user, new_json)
    reach: list[tuple[int, int]] = []
    for t in times:
        if not reach or t > reach[-1][1]:
            reach.append(_island(conn, user, t))
    for lo, hi in reach:
        _apply_island(conn, user, lo, hi, new, latest_before, places, tz, now, out)


def _apply_island(
    conn: sqlite3.Connection,
    user: str,
    lo: int,
    hi: int,
    new: set[int],
    latest_before: int | None,
    places: dict[int, PlacePoint],
    tz: str,
    now: int,
    out: RulesOutcome,
) -> None:
    recs = _records(conn, user, lo, hi)
    out.records_evaluated += len(recs)
    by_id = {r.id: r for r in recs}
    late = {
        r.id for r in recs if r.id in new and latest_before is not None and r.ts_utc < latest_before
    }
    groups = evaluate(recs, places, tz).groups
    stored = _stored_alerts(conn, user, lo, hi)
    # A record is in at most one group per (rule, pair); it can be in several city pairs.
    home: dict[tuple[Rule, tuple[int, int] | None, int], int] = {}
    for gi, g in enumerate(groups):
        for rid in g.record_ids:
            home[(g.rule, g.pair, rid)] = gi
    owners: dict[int, list[_Stored]] = defaultdict(list)
    for s in stored.values():
        # Every stored alert must sit inside one group found now (the rules only ever grow).
        at = _home_of(s, by_id, home)
        if at is None or not s.records <= set(groups[at].record_ids):
            raise RulesInconsistent(f"stored alert #{s.id} is not inside any current group")
        owners[at].append(s)
    merged = _merged_pairs(conn, stored) if stored else set()

    for gi, g in enumerate(groups):
        mine = sorted(owners.get(gi, []), key=lambda s: s.id)
        if not mine:
            _create(conn, g, by_id, places, tz, now, late, out)
            continue
        primary = mine[0]
        held = set().union(*(s.records for s in mine))
        missing = [rid for rid in g.record_ids if rid not in held]
        if missing:
            conn.executemany(
                "INSERT INTO alert_event(alert_id, seq, event_id, role, added_at)"
                " VALUES (?,?,?,'extension',?)",
                [(primary.id, primary.next_seq + i, rid, now) for i, rid in enumerate(missing)],
            )
            primary.next_seq += len(missing)
            primary.records.update(missing)
            audit.append(
                conn,
                ts=now,
                actor="rules",
                action="alert_extended",
                target=f"alert:{primary.id}",
                detail=json.dumps({"added_event_ids": missing}),
            )
            out.extended += 1
            out.alert_ids.append(primary.id)
            late_here = [rid for rid in missing if rid in late]
            if late_here:
                _note(
                    conn,
                    primary.id,
                    "late_record",
                    {
                        "event_ids": late_here,
                        "text": "record(s) arrived after later records of this user",
                    },
                    now,
                    out,
                )
        ids = [s.id for s in mine]
        if len(ids) > 1 and any(frozenset((a, b)) not in merged for a in ids for b in ids if a < b):
            for s in mine:
                _note(
                    conn,
                    s.id,
                    "merged_with",
                    {
                        "alerts": ids,
                        "joined_by_event_ids": missing,
                        "text": "these alerts are one group now",
                    },
                    now,
                    out,
                )
            merged.update(frozenset((a, b)) for a in ids for b in ids if a < b)


def _home_of(
    s: _Stored,
    by_id: dict[int, RuleRecord],
    home: dict[tuple[Rule, tuple[int, int] | None, int], int],
) -> int | None:
    if not s.records <= by_id.keys():
        return None  # holds a record outside this island: no group can contain it
    pair: tuple[int, int] | None = None
    if s.rule is Rule.TWO_CITY:
        pids = sorted({p for r in s.records if (p := by_id[r].place_id) is not None})
        if len(pids) != 2 or len(s.records) < 2:
            return None
        pair = (pids[0], pids[1])
    return home.get((s.rule, pair, min(s.records)))


def _create(
    conn: sqlite3.Connection,
    g: Group,
    by_id: dict[int, RuleRecord],
    places: dict[int, PlacePoint],
    tz: str,
    now: int,
    late: set[int],
    out: RulesOutcome,
) -> None:
    recs = [by_id[i] for i in g.record_ids]
    trigger = recs[-1]  # the last record in time order completed the group
    reason = describe(g.rule, recs, places, tz, g.pair)
    pair = "-" if g.pair is None else f"{g.pair[0]}-{g.pair[1]}"
    key = f"{RULE_VERSION}/{g.rule.value}/{pair}/{g.record_ids[0]}"
    cur = conn.execute(
        "INSERT INTO alert(alert_key, rule, user_key, trigger_event_id, fired_ts, created_at,"
        " reason, params_json, rule_version) VALUES (?,?,?,?,?,?,?,?,?)",
        (
            key,
            g.rule.value,
            g.user_key,
            trigger.id,
            trigger.ts_utc,
            now,
            reason,
            json.dumps(params(g.rule), sort_keys=True),
            RULE_VERSION,
        ),
    )
    alert_id = int(cur.lastrowid or 0)
    conn.executemany(
        "INSERT INTO alert_event(alert_id, seq, event_id, role, added_at)"
        " VALUES (?,?,?,'trigger',?)",
        [(alert_id, i, rid, now) for i, rid in enumerate(g.record_ids)],
    )
    audit.append(
        conn,
        ts=now,
        actor="rules",
        action="alert_created",
        target=f"alert:{alert_id}",
        detail=json.dumps(
            {
                "rule": g.rule.value,
                "user_key": g.user_key,
                "event_ids": list(g.record_ids),
                "reason": reason,
            }
        ),
    )
    out.created += 1
    out.alert_ids.append(alert_id)
    late_here = [rid for rid in g.record_ids if rid in late]
    if late_here:
        _note(
            conn,
            alert_id,
            "late_record",
            {"event_ids": late_here, "text": "record(s) arrived after later records of this user"},
            now,
            out,
        )


def _ranges(ids: Iterable[int]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for i in sorted(set(ids)):
        if out and i == out[-1][1] + 1:
            out[-1] = (out[-1][0], i)
        else:
            out.append((i, i))
    return out


def apply_rules(
    conn: sqlite3.Connection, new_event_ids: Collection[int], *, tz: str, now: int
) -> RulesOutcome:
    """Run the rules for these new records and store the result. Caller holds the transaction."""
    if not conn.in_transaction:
        raise RuntimeError("apply_rules must run inside the caller's write transaction")
    out = RulesOutcome(records_checked=len(set(new_event_ids)))
    if not new_event_ids:
        return out
    ids_json = json.dumps(sorted(set(new_event_ids)))
    users = [
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT user_key FROM event WHERE id IN (SELECT value FROM json_each(?))"
            " ORDER BY user_key",
            (ids_json,),
        )
    ]
    places = load_places(conn)
    new = set(new_event_ids)
    for user in users:
        _apply_user(conn, user, new, ids_json, places, tz, now, out)
    conn.executemany(
        "INSERT INTO rule_coverage(rule_version, from_event_id, to_event_id, covered_at)"
        " VALUES (?,?,?,?)",
        [(RULE_VERSION, a, b, now) for a, b in _ranges(new)],
    )
    return out


def uncovered_event_ids(conn: sqlite3.Connection) -> list[int]:
    return [
        r[0]
        for r in conn.execute(
            "SELECT id FROM event e WHERE NOT EXISTS (SELECT 1 FROM rule_coverage c"
            " WHERE c.rule_version = ? AND e.id BETWEEN c.from_event_id AND c.to_event_id)"
            " ORDER BY id",
            (RULE_VERSION,),
        )
    ]


def catch_up(conn: sqlite3.Connection, *, tz: str, now: int) -> RulesOutcome:
    """Check every record this rule version has not covered yet. Running it twice adds nothing."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        out = apply_rules(conn, uncovered_event_ids(conn), tz=tz, now=now)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return out


def distance_not_checked(conn: sqlite3.Connection) -> int:
    """Records with an unknown city: TWO_CITY could not check their distance."""
    return int(conn.execute("SELECT count(*) FROM event WHERE place_id IS NULL").fetchone()[0])
