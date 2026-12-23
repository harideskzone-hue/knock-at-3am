"""Phase 6 through the API: every required alert in exactly one case and still in the Alert
centre; a case's timeline holds its alerts' original lines; suspected links need 3 accounts and
say why; nothing changes the required alerts."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from server.app import create_app
from tests.alert_helpers import live, seeded_db

REPO = Path(__file__).resolve().parents[2]
BASE = "http://127.0.0.1"
CSV = {"X-VIZHI-Request": "1", "Content-Type": "text/csv"}
JSON = {"X-VIZHI-Request": "1", "Content-Type": "application/json"}
T0 = 1_767_330_000_000  # 2 Jan 2026 10:30 company time
H, MIN = 3_600_000, 60_000


@pytest.fixture(scope="module")
def sample() -> Iterator[TestClient]:
    import tempfile

    from server.main import prepare_database

    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "s.db"
        prepare_database(db)
        with TestClient(create_app(db), base_url=BASE) as c:
            body = (REPO / "samples" / "sample_logins.csv").read_bytes()
            r = c.post("/api/imports", params={"file_name": "s.csv"}, content=body, headers=CSV)
            assert r.status_code == 200, r.text
            yield c


def all_cases(c: TestClient) -> dict[str, Any]:
    out: dict[str, Any] = c.get("/api/cases", params={"limit": 500}).json()
    return out


def test_every_required_alert_is_in_exactly_one_case(sample: TestClient) -> None:
    cases = all_cases(sample)
    ids = [a["id"] for c in cases["items"] for a in c["alerts"]]
    listed = sample.get("/api/alerts", params={"limit": 500}).json()
    assert len(ids) == len(set(ids)) == cases["alerts_total"] == listed["total"] == 248
    assert set(ids) == {a["id"] for a in listed["items"]}
    assert cases["total"] < 248  # alerts really are grouped
    positions = [c["worst_position"] for c in cases["items"]]
    assert positions == sorted(positions) and positions[0] == 1
    for c in cases["items"]:
        assert {a["level"] for a in c["alerts"]} >= {c["worst_level"]}
        assert len({a["id"] for a in c["alerts"]}) == c["alert_count"]


def test_a_case_page_has_the_timeline_and_original_lines(sample: TestClient) -> None:
    top = all_cases(sample)["items"][0]
    d = sample.get(f"/api/cases/{top['id']}").json()
    assert d["user_name"] == "suresh" and d["worst_position"] == 1
    times = [r["ts_utc"] for r in d["timeline"]]
    assert times == sorted(times)
    held = {i for r in d["timeline"] for i in r["alert_ids"]}
    assert held == {a["id"] for a in d["alerts"]}
    for a in d["alerts"]:
        detail = sample.get(f"/api/alerts/{a['id']}").json()
        assert {r["id"] for r in detail["records"]} <= {r["id"] for r in d["timeline"]}
    assert all(r["raw_text"] and r["line_no"] >= 1 for r in d["timeline"])
    assert sample.get("/api/cases/999999").status_code == 404


def test_alerts_of_one_person_within_6_hours_are_one_case(client: TestClient) -> None:
    night = T0 - 8 * H  # 02:30
    rows = [live("vel", night, "Chennai", True), live("vel", night + 5 * H, "Chennai", True)]
    rows += [live("vel", night + 4 * H + 50 * MIN, "Chennai", True)]
    rows += [live("vel", night + 24 * H, "Chennai", True)]  # the next night: its own case
    assert client.post("/api/events", content=json.dumps(rows), headers=JSON).status_code == 201
    cases = all_cases(client)["items"]
    assert sorted(c["alert_count"] for c in cases) == [1, 1]  # NIGHT alerts: 02:30 and next


def test_a_suspected_link_needs_three_accounts_and_says_why(client: TestClient) -> None:
    rows = [live(u, T0 + k * 20 * MIN, "Lagos", False) for k, u in enumerate(["ana", "bo"])]
    assert client.post("/api/events", content=json.dumps(rows), headers=JSON).status_code == 201
    assert all_cases(client)["links"] == []
    third = [live("cy", T0 + 5 * H, "Lagos", False)]
    assert client.post("/api/events", content=json.dumps(third), headers=JSON).status_code == 201
    links = all_cases(client)["links"]
    assert [(k["city"], k["users"]) for k in links] == [("Lagos", ["ana", "bo", "cy"])]
    assert links[0]["reason"].startswith(
        "Suspected shared source: 3 accounts (ana, bo, cy) had failed logins from Lagos, a city "
        "new to each of them, within 6 hours"
    )
    assert "not proof" in links[0]["reason"]
    assert client.get("/api/alerts").json()["total"] == 0  # links never raise a required alert


def test_successful_logins_never_link(client: TestClient) -> None:
    rows = [live(u, T0 + k * MIN, "Lagos", True) for k, u in enumerate(["ana", "bo", "cy", "di"])]
    assert client.post("/api/events", content=json.dumps(rows), headers=JSON).status_code == 201
    assert all_cases(client)["links"] == []


@pytest.fixture
def client(db_path: Path) -> Iterator[TestClient]:
    seeded_db(db_path)
    with TestClient(create_app(db_path), base_url=BASE) as c:
        yield c


def test_a_link_marks_only_cases_near_it_in_time(sample: TestClient) -> None:
    body = all_cases(sample)
    (link,) = body["links"]
    marked = [c for c in body["items"] if c["link_ids"]]
    assert marked
    for c in body["items"]:
        near = c["user_key"] in link["users"] and any(
            sample.get(f"/api/alerts/{a['id']}").json()["first_ts"] - 6 * H <= link["last_ts"]
            and link["first_ts"] <= sample.get(f"/api/alerts/{a['id']}").json()["last_ts"] + 6 * H
            for a in c["alerts"]
        )
        assert bool(c["link_ids"]) == near, c["id"]
    assert len(marked) < sum(1 for c in body["items"] if c["user_key"] in link["users"])
