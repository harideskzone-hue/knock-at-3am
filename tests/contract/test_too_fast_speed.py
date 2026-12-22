"""Final safety fix 2: TOO_FAST looks only at the smallest gap between a success in one city and
a success in the other, found by walking the two sorted lists once. Same answers as comparing
every pair; and one account with 40,000 successful logins alternating Chennai and Mumbai every
5 minutes gives its ordered view in under 2 s on the M1."""

from __future__ import annotations

import random
import time
from pathlib import Path

from engine.alert_order import OrderInput, _too_fast
from engine.alerts import Rule
from engine.rules import PlacePoint, RuleRecord, km
from server.alerts_view import ordered_snapshot
from server.db.connection import Role, connect
from server.ingest import Ingestor
from tests.alert_helpers import iso, seeded_db

PLACES = {1: PlacePoint(1, "Chennai", 13.08, 80.27), 2: PlacePoint(2, "Mumbai", 19.08, 72.88)}


def every_pair(a: OrderInput) -> float | None:
    """The old way, kept here as the reference: every success in one city against every one in
    the other."""
    assert a.pair is not None
    p, q = a.pair
    d = km(PLACES[p], PLACES[q])
    best = None
    for x in (r.ts_utc for r in a.records if r.success and r.place_id == p):
        for y in (r.ts_utc for r in a.records if r.success and r.place_id == q):
            gap = abs(x - y)
            if gap > 3_600_000:
                continue
            speed = d / (max(gap, 1_000) / 3_600_000)
            if speed > 1_000.0 and (best is None or speed > best):
                best = speed
    return best


def test_the_smallest_gap_gives_the_same_answer_as_every_pair() -> None:
    rng = random.Random(7)  # noqa: S311 - test data
    for case in range(3_000):
        n = rng.randint(0, 12)
        span = rng.choice([2_000, 60_000, 3_600_000, 4 * 3_600_000])
        recs = sorted(
            (
                RuleRecord(
                    i, "u", rng.randint(0, span), rng.choice([1, 2, None]), rng.random() < 0.7, "x"
                )  # fmt: skip
                for i in range(n)
            ),
            key=lambda r: (r.ts_utc, r.id),
        )
        a = OrderInput(case, Rule.TWO_CITY, "u", "u", (1, 2), tuple(recs))
        assert _too_fast(a, PLACES) == every_pair(a), case


def test_40000_alternating_logins_order_in_under_2_seconds(db_path: Path) -> None:
    seeded_db(db_path)
    t0 = 1_767_330_000_000
    rows = "".join(
        f"ravi,{iso(t0 + i * 300_000)},{'Chennai' if i % 2 == 0 else 'Mumbai'},true\n"
        for i in range(40_000)
    )
    Ingestor(db_path).import_csv(("user,time,city,success\n" + rows).encode(), "alt.csv")
    conn = connect(db_path, Role.CORE, create=False)
    try:
        start = time.perf_counter()
        entries = ordered_snapshot(conn, "Asia/Kolkata", cache=None)
        took = time.perf_counter() - start
    finally:
        conn.close()
    two_city = [e for e in entries if e.view.rule == "TWO_CITY"]
    assert len(two_city) == 1 and two_city[0].placed.level == "High"
    assert two_city[0].placed.too_fast_kmh is not None
    assert took < 2.0, f"ordered view took {took:.2f} s"
