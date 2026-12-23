"""The three systems compared (blueprint section 11). Each sees only records, never labels, and
only what had arrived by the end of the week it is ranking.

- order-1: the real required rules (`engine.rules.evaluate`) and the real fixed order
  (`engine.alert_order.place_alerts`). A case is one alert.
- newest first: the same alerts, newest last record first.
- Isolation Forest: trained on every record before the week, scoring the week's records from
  features that use only each person's earlier records. A case is one record.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime

from engine.alert_order import OrderInput, place_alerts
from engine.alerts import Rule
from engine.rules import PlacePoint, RuleRecord, evaluate, km
from evals.iforest import IsolationForest
from evals.worlds import PLACES, TZ, ZONE, Record

POINTS = {i: PlacePoint(i, c, lat, lon) for i, (c, _country, lat, lon) in PLACES.items()}


@dataclass(frozen=True, slots=True)
class Case:
    record_ids: frozenset[int]
    last_ts: int


Ranker = Callable[[Sequence[Record], int, int], list[Case]]  # records, week start, week end


def _rr(r: Record) -> RuleRecord:
    return RuleRecord(r.id, r.user, r.ts_utc, r.place_id, r.success, f"city{r.place_id}")


def _alerts(records: Sequence[Record], until: int) -> list[tuple[OrderInput, int]]:
    seen = [_rr(r) for r in records if r.ts_utc < until]
    successes: dict[str, list[RuleRecord]] = defaultdict(list)
    for r in sorted(seen, key=lambda r: (r.ts_utc, r.id)):
        if r.success:
            successes[r.user_key].append(r)
    by_id = {r.id: r for r in seen}
    out = []
    for i, g in enumerate(evaluate(seen, POINTS, TZ).groups, start=1):
        recs = tuple(by_id[x] for x in g.record_ids)
        near = tuple(successes[g.user_key]) if g.rule is Rule.BURST else ()
        out.append((OrderInput(i, g.rule, g.user_key, g.user_key, g.pair, recs, near),
                    recs[-1].ts_utc))  # fmt: skip
    return out


def order_1(records: Sequence[Record], start: int, end: int) -> list[Case]:
    alerts = _alerts(records, end)
    last = {a.id: t for a, t in alerts}
    inputs = {a.id: a for a, _ in alerts}
    placed = place_alerts([a for a, _ in alerts], POINTS, TZ)
    return [
        Case(frozenset(r.id for r in inputs[p.id].records), last[p.id])
        for p in placed
        if start <= last[p.id] < end
    ]


def newest_first(records: Sequence[Record], start: int, end: int) -> list[Case]:
    cases = [
        Case(frozenset(r.id for r in a.records), t)
        for a, t in _alerts(records, end)
        if start <= t < end
    ]
    return sorted(cases, key=lambda c: -c.last_ts)


def features(records: Sequence[Record]) -> dict[int, tuple[float, ...]]:
    """Per record, from the same person's earlier records only."""
    out: dict[int, tuple[float, ...]] = {}
    by_user: dict[str, list[Record]] = defaultdict(list)
    for r in sorted(records, key=lambda r: (r.ts_utc, r.id)):
        past = by_user[r.user]
        local = datetime.fromtimestamp(r.ts_utc / 1000, ZONE)
        hour = (local.hour + local.minute / 60) / 24
        known = {p.place_id for p in past if p.success}
        new_city = 1.0 if (r.place_id is None or r.place_id not in known) and past else 0.0
        speed = 0.0
        gap = 30 * 24 * 60.0
        if past:
            prev = past[-1]
            gap = max((r.ts_utc - prev.ts_utc) / 60_000, 0.0)
            if prev.place_id and r.place_id and prev.place_id != r.place_id:
                speed = km(POINTS[prev.place_id], POINTS[r.place_id]) / max(gap / 60, 1 / 60)
        fails = sum(1 for p in past[-20:] if not p.success and r.ts_utc - p.ts_utc <= 600_000)
        out[r.id] = (hour, 0.0 if r.success else 1.0, new_city, math.log1p(min(speed, 20_000)),
                     float(fails), math.log1p(gap))  # fmt: skip
        past.append(r)
    return out


def isolation_forest(records: Sequence[Record], start: int, end: int) -> list[Case]:
    f = features(records)
    train = [f[r.id] for r in records if r.ts_utc < start]
    week = [r for r in records if start <= r.ts_utc < end]
    if len(train) < 50 or not week:
        return []
    forest = IsolationForest(trees=60, sample=256, seed=start % 100_003).fit(train)
    scored = sorted(week, key=lambda r: (-forest.score(f[r.id]), r.ts_utc, r.id))
    return [Case(frozenset({r.id}), r.ts_utc) for r in scored]


SYSTEMS: dict[str, Ranker] = {
    "order-1 (three rules, fixed order)": order_1,
    "newest first (three rules)": newest_first,
    "Isolation Forest (past only)": isolation_forest,
}
