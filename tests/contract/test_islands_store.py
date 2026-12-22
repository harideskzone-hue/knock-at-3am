"""Phase 3 A2 at storage level: 2,000 random histories stored in shuffled batches through the
real live path. Live writes evaluate only the new records' island; the result must equal the
slow checker run over every whole history."""

from __future__ import annotations

import random
from pathlib import Path

from server.alerts_view import current_view
from server.db.connection import Role, connect
from server.ingest import Ingestor
from tests.alert_helpers import iso, seeded_db
from tests.reference import slow_rules
from tests.rules_helpers import place_id, seed_places

TZ = "Asia/Kolkata"
CITIES = ["Chennai", "Bengaluru", "New Delhi", "Noida", "Mumbai", "Atlantis"]
GAPS = [0, 1, 599_999, 600_000, 600_001, 3_599_999, 3_600_000, 3_600_001, 7_200_000]
T0 = 1_767_200_000_000


def test_2000_histories_stored_island_by_island_equal_the_slow_checker(db_path: Path) -> None:
    db = seeded_db(db_path)
    rng = random.Random(3_600_001)  # noqa: S311 - test data
    items: list[dict[str, object]] = []
    for n in range(2000):
        t = T0 + rng.randrange(86_400_000)
        for _ in range(rng.randint(1, 12)):
            t += rng.choice(GAPS)
            items.append(
                {
                    "user": f"u{n}",
                    "time": iso(t),
                    "city": rng.choice(CITIES),
                    "success": rng.random() < 0.35,
                }
            )
    rng.shuffle(items)  # late records, islands that join, bursts completed later
    ing = Ingestor(db, clock=lambda: 1_800_000_000_000)
    i = 0
    while i < len(items):
        size = rng.choice([1, 1, 2, 5, 40])
        ing.store_live(items[i : i + size])
        i += size

    places = seed_places()
    conn = connect(db, Role.CORE)
    try:
        recs = [
            slow_rules.Rec(r[0], r[1], r[2], r[3], bool(r[4]))
            for r in conn.execute("SELECT id, user_key, ts_utc, place_id, success FROM event")
        ]
        stored = {
            (v.rule, v.user_key, frozenset(v.pair) if v.pair else None, frozenset(v.record_ids))
            for v in current_view(conn, TZ)
        }
    finally:
        conn.close()
    assert place_id(places, "Chennai")  # the slow checker uses the same seeded place ids
    expected = {
        (f.rule, f.user_key, f.pair, f.record_ids) for f in slow_rules.all_rules(recs, places, TZ)
    }
    assert len(expected) > 1000
    assert stored == expected
