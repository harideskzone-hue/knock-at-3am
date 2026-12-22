"""Test 4: 200 generated companies, crowded with near-boundary cases. The rule engine and the
slow checker must agree on every flagged record and every group. Totals are printed (and
required to be non-trivial) so an empty test cannot pass."""

from __future__ import annotations

import random
from collections import Counter

from tests.rules_helpers import R, by_engine, by_slow, equator_place, seed_places

SEED_PLACES = seed_places()
EDGES = [0, 1, 599_999, 600_000, 600_001, 3_599_999, 3_600_000, 3_600_001, 60_000, 120_000]
ZONES = ["Asia/Kolkata", "Europe/London", "America/New_York", "UTC"]
NIGHTISH = 1_767_293_000_000  # around 00:13 IST on 2 Jan 2026, so NIGHT edges are crowded


def company(
    rng: random.Random, number: int
) -> tuple[list[R], dict[int, tuple[str, float, float]], str]:
    pick = rng.sample(sorted(SEED_PLACES), 6)
    places = {i: SEED_PLACES[i] for i in pick}
    places[9001] = ("Origin", 0.0, 0.0)
    places[9002] = equator_place(199.5 + rng.random())  # straddles 200 km
    places[9003] = equator_place(200.0 + rng.random() * 1e-6)
    ids = list(places) + [None]
    recs: list[R] = []
    next_id = 1
    for u in range(rng.randint(1, 4)):
        fail_heavy = rng.random() < 0.5
        ok_rate = 0.12 if fail_heavy else 0.6
        t = NIGHTISH + rng.randrange(-3, 30) * 900_000 + rng.choice([-1, 0, 1])
        for _ in range(rng.randint(3, 40)):
            small = [0, 1, 60_000, 120_000, 149_999, 150_000, 150_001]
            if fail_heavy and rng.random() < 0.7:
                step = rng.choice(small)
            elif rng.random() < 0.8:
                step = rng.choice(EDGES)
            else:
                step = rng.randrange(10_000_000)
            t += step if rng.random() < 0.9 else -rng.choice(EDGES)  # some out of order
            t = max(t, 0)
            recs.append(R(next_id, f"c{number}u{u}", t, rng.choice(ids), rng.random() < ok_rate))
            next_id += 1
    return recs, places, rng.choice(ZONES)


def test_engine_and_slow_checker_agree_on_200_companies(capsys) -> None:  # type: ignore[no-untyped-def]
    rng = random.Random(20261223)  # noqa: S311 - test data
    totals: Counter[str] = Counter()
    flagged: Counter[str] = Counter()
    for n in range(200):
        recs, places, tz = company(rng, n)
        fast, slow = by_engine(recs, places, tz), by_slow(recs, places, tz)
        assert fast == slow, (
            f"company {n} ({tz}): engine-only {fast - slow}, slow-only {slow - fast}"
        )
        for rule, _user, _pair, ids in fast:
            totals[rule] += 1
            flagged[rule] += len(ids)
    with capsys.disabled():
        print(f"\nagreement over 200 companies: alerts {dict(totals)}, records {dict(flagged)}")
    for rule in ("NIGHT", "BURST", "TWO_CITY"):
        assert totals[rule] >= 50, (rule, totals)
