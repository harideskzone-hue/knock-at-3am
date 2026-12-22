"""Phase 3 Part E2: for 200 generated companies, the alerts the API returns across ALL pages are
exactly the slow checker's alerts, in the slow version's "order-1" order, with the same level
and facts. Each company is stored through the real live path in shuffled batches."""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Iterator
from itertools import groupby
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from server.api_alerts import build_alert_router
from server.db.connection import Role, connect
from server.ingest import Ingestor
from tests.alert_helpers import iso, seeded_db
from tests.db_helpers import new_db
from tests.reference import slow_rules
from tests.reference.slow_order import ViewAlert, place_all
from tests.rules_helpers import seed_places

TZ = "Asia/Kolkata"
CITIES = ["Chennai", "Bengaluru", "Mumbai", "Madurai", "Amsterdam", "Hanoi", "Atlantis"]
EDGES = [0, 1, 1_000, 60_000, 149_999, 150_000, 599_999, 600_000, 600_001, 3_600_000, 3_600_001]
NIGHTISH = 1_767_293_000_000  # about 00:13 IST, 2 Jan 2026
PAGE = 7  # small pages, so most companies need several


def history(rng: random.Random, n: int) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    for u in range(rng.randint(1, 4)):
        fail_heavy = rng.random() < 0.5
        home = rng.choice(CITIES)
        t = NIGHTISH + rng.randrange(-4, 40) * 900_000
        for _ in range(rng.randint(3, 30)):
            t += rng.choice(EDGES) if rng.random() < 0.85 else rng.randrange(20_000_000)
            city = home if rng.random() < 0.7 else rng.choice(CITIES)
            ok = rng.random() < (0.15 if fail_heavy else 0.6)
            items.append({"user": f"c{n}u{u}", "time": iso(t), "city": city, "success": ok})
    rng.shuffle(items)
    return items


def all_pages(client: TestClient, **params: Any) -> Iterator[dict[str, Any]]:
    offset = 0
    total = None
    while True:
        body = client.get("/api/alerts", params={**params, "limit": PAGE, "offset": offset}).json()
        total = body["total"] if total is None else total
        assert body["total"] == total
        yield from body["items"]
        offset += PAGE
        if offset >= total:
            return


def expected(db: Path) -> list[tuple[object, ...]]:
    conn = connect(db, Role.CORE)
    try:
        recs = [
            slow_rules.Rec(r[0], r[1], r[2], r[3], bool(r[4]))
            for r in conn.execute("SELECT id, user_key, ts_utc, place_id, success FROM event")
        ]
    finally:
        conn.close()
    places = seed_places()
    events = {r.id: r for r in recs}
    found = sorted(
        slow_rules.all_rules(recs, places, TZ),
        key=lambda f: (f.rule, f.user_key, sorted(f.record_ids)),
    )
    alerts = {
        i: ViewAlert(i, f.rule, f.user_key, f.pair, f.record_ids)
        for i, f in enumerate(found, start=1)
    }
    out: list[tuple[object, ...]] = []
    for p in place_all(list(alerts.values()), events, places):
        a = alerts[p.id]
        times = [events[i].ts_utc for i in a.record_ids]
        out.append(
            (p.level, p.repeats if a.rule != "NIGHT" else 0, -max(times), a.rule, a.user_key,
             min(times), a.pair, len(a.record_ids), p.two_rules)
        )  # fmt: skip
    return out


def shape(item: dict[str, Any]) -> tuple[object, ...]:
    pair = frozenset(item["pair"]) if item["pair"] is not None else None
    repeats = item["repeats"] if item["rule"] != "NIGHT" else 0
    return (
        item["level"], repeats, -item["last_ts"], item["rule"], item["user_key"],
        item["first_ts"], pair, item["record_count"], item["two_rules"],
    )  # fmt: skip


def same_order(got: list[tuple[object, ...]], want: list[tuple[object, ...]]) -> bool:
    """Equal in order; alerts equal in every sort key up to first time may come in any order
    (the last key is the alert id, which the slow version numbers differently)."""
    if len(got) != len(want):
        return False

    def groups(rows: list[tuple[object, ...]]) -> list[Counter[tuple[object, ...]]]:
        return [Counter(g) for _, g in groupby(rows, key=lambda r: r[:6])]

    return groups(got) == groups(want)


def test_api_pages_equal_the_slow_checker_on_200_companies(tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    rng = random.Random(2026_12_23)  # noqa: S311 - test data
    levels: Counter[str] = Counter()
    pages = 0
    for n in range(200):
        db = seeded_db(new_db(tmp_path, f"c{n}.db"))
        ing = Ingestor(db, clock=lambda: 1_800_000_000_000)
        items = history(rng, n)
        i = 0
        while i < len(items):
            size = rng.choice([1, 1, 3, 10])
            ing.store_live(items[i : i + size])
            i += size
        app = FastAPI()
        app.include_router(build_alert_router(db, TZ))
        with TestClient(app) as client:
            got = [shape(x) for x in all_pages(client)]
            want = expected(db)
            assert same_order(got, want), f"company {n}:\nAPI  {got}\nslow {want}"
            # filters page the same way: each level's pages are that level's alerts, in order
            for level in ("High", "Medium", "Low"):
                part = [shape(x) for x in all_pages(client, level=level)]
                assert same_order(part, [w for w in want if w[0] == level]), (n, level)
            pages += -(-len(got) // PAGE)
        levels.update(w[0] for w in want)  # type: ignore[misc]
    with capsys.disabled():
        print(f"\nAPI vs slow checker, 200 companies: levels {dict(levels)}, pages read {pages}")
    assert len(levels) == 3 and min(levels.values()) >= 50, levels
