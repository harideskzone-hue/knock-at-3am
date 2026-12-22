"""Final safety fix 3: an out-of-range time is a 422 in every endpoint that takes one, never a
500. The largest time accepted is the last millisecond of year 9999 (UTC), the limit of a
stored date (D54)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from server.app import create_app
from tests.alert_helpers import seeded_db

MAX_TS = 253_402_300_799_999  # 9999-12-31T23:59:59.999Z
MAX_END = 253_402_128_000_000  # 9999-12-30T00:00Z: the overview adds a company day after `end`
TIMES = [("/api/overview", "end", MAX_END), ("/api/records", "since", MAX_TS),
         ("/api/records", "until", MAX_TS), ("/api/alerts", "since", MAX_TS),
         ("/api/alerts", "until", MAX_TS)]  # fmt: skip
HUGE = ["9007199254740991", "99999999999999999999", "-1"]


@pytest.fixture
def client(db_path: Path) -> Iterator[TestClient]:
    seeded_db(db_path)
    with TestClient(create_app(db_path), base_url="http://127.0.0.1") as c:
        yield c


@pytest.mark.parametrize(("path", "name", "top"), TIMES)
@pytest.mark.parametrize("value", HUGE)
def test_out_of_range_times_are_422(
    client: TestClient, path: str, name: str, top: int, value: str
) -> None:
    for v in (value, str(top + 1)):
        r = client.get(path, params={name: v})
        assert r.status_code == 422, (path, name, v, r.status_code, r.text[:200])


@pytest.mark.parametrize(("path", "name", "top"), TIMES)
def test_the_largest_and_smallest_times_are_answered(
    client: TestClient, path: str, name: str, top: int
) -> None:
    for value in (0, top):
        r = client.get(path, params={name: value})
        assert r.status_code == 200, (path, name, value, r.status_code, r.text[:200])
