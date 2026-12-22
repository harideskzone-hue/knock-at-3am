"""Phase 3 A2: two records of one user more than 3,600,000 ms apart, with no record of that user
between them, can never share a group. So the rules may run on each "island" alone. Checked on
2,000 random histories whose gaps sit on and just past every limit."""

from __future__ import annotations

import random

from engine.rules import ISLAND_GAP_MS, PlacePoint, RuleRecord, evaluate, islands
from tests.rules_helpers import place_id, seed_places

TZ = "Asia/Kolkata"
PLACES = seed_places()
POINTS = {i: PlacePoint(i, c, lat, lon) for i, (c, lat, lon) in PLACES.items()}
CITIES = [place_id(PLACES, c) for c in ("Chennai", "Bengaluru", "New Delhi", "Noida", "Mumbai")]
GAPS = [0, 1, 59_999, 599_999, 600_000, 600_001, 3_599_999, 3_600_000, 3_600_001, 7_200_000]
T0 = 1_767_200_000_000


def history(rng: random.Random, user: str, first_id: int) -> list[RuleRecord]:
    out, t = [], T0 + rng.randrange(86_400_000)
    for i in range(rng.randint(1, 25)):
        t += rng.choice(GAPS)
        place = rng.choice([*CITIES, None])
        out.append(RuleRecord(first_id + i, user, t, place, rng.random() < 0.35, "c"))
    return out


def groups(recs: list[RuleRecord]) -> set[tuple[str, str, tuple[int, int] | None, tuple[int, ...]]]:
    return {
        (g.rule.value, g.user_key, g.pair, g.record_ids) for g in evaluate(recs, POINTS, TZ).groups
    }


def test_the_island_gap_is_the_longest_limit() -> None:
    assert ISLAND_GAP_MS == 3_600_000


def test_islands_split_only_where_the_gap_is_more_than_an_hour() -> None:
    recs = [
        RuleRecord(i, "u", t, None, False, "c")
        for i, t in enumerate([0, 3_600_000, 7_200_001, 7_200_002])
    ]
    assert [[r.id for r in isl] for isl in islands(recs)] == [[0, 1], [2, 3]]


def test_2000_histories_island_by_island_equals_the_whole_history() -> None:
    rng = random.Random(20261223)  # noqa: S311 - test data
    split_on = {3_600_000: 0, 3_600_001: 0}
    next_id = 1
    for n in range(2000):
        recs = history(rng, f"user{n}", next_id)
        next_id += len(recs)
        rng.shuffle(recs)  # islands() must not rely on the order it is given
        whole = groups(recs)
        parts = islands(recs)
        assert sorted(r.id for isl in parts for r in isl) == sorted(r.id for r in recs)
        pieces: set[tuple[str, str, tuple[int, int] | None, tuple[int, ...]]] = set()
        for isl in parts:
            pieces |= groups(isl)
        assert pieces == whole, f"history {n}"
        ordered = sorted(recs, key=lambda r: (r.ts_utc, r.id))
        for a, b in zip(ordered, ordered[1:], strict=False):
            gap = b.ts_utc - a.ts_utc
            if gap in split_on:
                split_on[gap] += 1
    # the generator really produced gaps on and just past the island limit
    assert split_on[3_600_000] > 500 and split_on[3_600_001] > 500, split_on
