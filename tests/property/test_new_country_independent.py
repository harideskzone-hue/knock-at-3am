"""Step A: new-country-1 never changes the required alerts. On 200 made-up companies, run through
the real import and API, the required alerts, their levels, facts and order are identical with
and without the feature; and the notices really occur (the comparison is not empty)."""

from __future__ import annotations

import random
import tempfile
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import server.api_alerts as api
from server.app import create_app
from server.ingest import Ingestor
from server.main import prepare_database
from tests.alert_helpers import iso

HOME = ["Chennai", "Bengaluru", "Madurai", "Mumbai", "Pune", "Hyderabad"]
AWAY = ["Minsk", "Istanbul", "Singapore", "Bucharest", "Amsterdam", "Dubai", "Colombo"]
T0 = 1_796_000_000_000  # 2026-11-30
DAY, MIN = 86_400_000, 60_000


def company(rng: random.Random) -> bytes:
    rows = []
    for u in range(rng.randint(2, 6)):
        user = f"u{u}"
        home = rng.choice(HOME)
        for _ in range(rng.randint(5, 40)):
            ts = T0 + rng.randint(0, 14) * DAY + rng.randint(0, 23 * 60) * MIN
            ok = rng.random() < 0.85
            rows.append((user, ts, home if rng.random() < 0.9 else rng.choice(HOME), ok))
        for _ in range(rng.randint(0, 3)):  # away: some alone, some next to a burst
            ts = T0 + rng.randint(0, 16) * DAY + rng.randint(0, 23 * 60) * MIN
            city = rng.choice(AWAY)
            if rng.random() < 0.3:
                rows += [(user, ts - (6 - k) * MIN, city, False) for k in range(6)]
            rows.append((user, ts, city, True))
        if rng.random() < 0.2:
            rows.append((user, T0 + 3 * DAY, "Atlantis", True))  # unknown city
    rng.shuffle(rows)
    lines = [f"{u},{iso(t)},{c},{'true' if ok else 'false'}" for u, t, c, ok in rows]
    return ("user,time,city,success\n" + "\n".join(lines) + "\n").encode()


def view(c: TestClient) -> tuple[Any, ...]:
    o = c.get("/api/overview").json()
    alerts = c.get("/api/alerts", params={"limit": 500}).json()
    newest = c.get("/api/alerts", params={"limit": 500, "sort": "newest"}).json()
    o.pop("beyond")
    return (o, alerts, newest)


def test_required_alerts_are_identical_with_and_without_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    rng = random.Random(20261223)  # noqa: S311 - test data
    notices = uncaught = alerts = 0
    real = api.build_beyond
    with tempfile.TemporaryDirectory() as tmp:
        for n in range(200):
            db = Path(tmp) / f"c{n}.db"
            prepare_database(db)
            Ingestor(db).import_csv(company(rng), f"c{n}.csv")
            with TestClient(create_app(db), base_url="http://127.0.0.1") as c:
                monkeypatch.setattr(api, "build_beyond", real)
                on = view(c)
                b = c.get("/api/notices").json()
                monkeypatch.setattr(
                    api,
                    "build_beyond",
                    lambda *a, **k: api.Beyond(
                        uncaught=0, caught=0, total=0, offset=0, line="", items=[]
                    ),
                )
                off = view(c)
            assert on == off, f"company {n}"
            notices += len(b["items"])
            uncaught += b["uncaught"]
            alerts += on[1]["total"]
    with capsys.disabled():
        print(f"\nnew-country-1 on 200 companies: {notices} notices, {uncaught} uncaught, "
              f"{alerts} required alerts unchanged")  # fmt: skip
    assert notices >= 100 and uncaught >= 30 and notices - uncaught >= 10 and alerts >= 500
