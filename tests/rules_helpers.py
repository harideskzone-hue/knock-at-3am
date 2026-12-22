"""Run the same cases through the rule engine and the slow checker, in one common shape."""

from __future__ import annotations

import csv
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from tests.reference import slow_rules

REPO = Path(__file__).resolve().parents[1]
Places = dict[int, tuple[str, float, float]]
Found = frozenset[tuple[str, str, frozenset[int] | None, frozenset[int]]]


@dataclass(frozen=True)
class R:
    """A test record: id, user, UTC ms, place id (None = unknown city), success."""

    id: int
    user: str
    ts: int
    place: int | None
    ok: bool


def seed_places() -> Places:
    with (REPO / "data_seed" / "places.csv").open(newline="", encoding="utf-8") as fh:
        return {
            i: (row["city"], float(row["lat"]), float(row["lon"]))
            for i, row in enumerate(csv.DictReader(fh), start=1)
        }


def place_id(places: Places, city: str) -> int:
    return next(i for i, p in places.items() if p[0] == city)


def equator_place(km: float) -> tuple[str, float, float]:
    """A made-up place on the equator exactly `km` east of (0, 0)."""
    return (f"East{km}", 0.0, math.degrees(km / 6371.0))


def by_engine(records: Sequence[R], places: Places, tz: str) -> Found:
    from engine.rules import PlacePoint, RuleRecord, evaluate

    result = evaluate(
        [RuleRecord(r.id, r.user, r.ts, r.place, r.ok, f"city{r.place}") for r in records],
        {i: PlacePoint(i, c, lat, lon) for i, (c, lat, lon) in places.items()},
        tz,
    )
    return frozenset(
        (g.rule.value, g.user_key, frozenset(g.pair) if g.pair else None, frozenset(g.record_ids))
        for g in result.groups
    )


def by_slow(records: Sequence[R], places: Places, tz: str) -> Found:
    found = slow_rules.all_rules(
        [slow_rules.Rec(r.id, r.user, r.ts, r.place, r.ok) for r in records], places, tz
    )
    return frozenset((f.rule, f.user_key, f.pair, f.record_ids) for f in found)


CHECKERS: Mapping[str, Callable[[Sequence[R], Places, str], Found]] = {
    "engine": by_engine,
    "slow": by_slow,
}
