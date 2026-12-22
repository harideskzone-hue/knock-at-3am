"""The current view of alerts (Phase 2, B5): what a reader should see now.

Alerts linked by `merged_with` notes are joined into one group, every record of the group is
listed, and the reason is built again from the records the group holds now. The reason stored
when each alert was created stays in the alert row and is listed as `original_reasons`.
"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from dataclasses import dataclass

from engine.alerts import Rule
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
    out = []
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
            )
        )
    out.sort(key=lambda v: (v.last_ts, v.id), reverse=True)  # newest first
    return out
