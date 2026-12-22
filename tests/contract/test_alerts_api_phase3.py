"""Phase 3 Part C: GET /api/alerts worst first with the rule-based order, filters, counts and
paging; a cache that can never be stale; GET /api/overview; the detail's evidence.
Part E1: the supervisor's expected numbers for samples/sample_logins.csv."""

from __future__ import annotations

import json
import random
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from server.app import create_app
from server.db.connection import Role, connect
from tests.alert_helpers import iso, live, seeded_db

REPO = Path(__file__).resolve().parents[2]
BASE = "http://127.0.0.1"
CSV = {"X-VIZHI-Request": "1", "Content-Type": "text/csv"}
JSON = {"X-VIZHI-Request": "1", "Content-Type": "application/json"}
T0 = 1_767_330_000_000  # 2026-01-02 10:30 IST
MIN = 60_000


@pytest.fixture
def client(db_path: Path) -> Iterator[TestClient]:
    seeded_db(db_path)
    with TestClient(create_app(db_path), base_url=BASE) as c:
        yield c


@pytest.fixture(scope="module")
def sample() -> Iterator[TestClient]:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "sample.db"
        from server.main import prepare_database

        prepare_database(db)
        with TestClient(create_app(db), base_url=BASE) as c:
            r = c.post(
                "/api/imports",
                params={"file_name": "sample_logins.csv"},
                content=(REPO / "samples" / "sample_logins.csv").read_bytes(),
                headers=CSV,
            )
            assert r.status_code == 200, r.text
            yield c


def all_items(c: TestClient, **params: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    while True:
        page = c.get("/api/alerts", params={**params, "limit": 37, "offset": len(out)}).json()
        assert page["items"] or page["total"] == 0, f"empty page at {len(out)} of {page['total']}"
        out += page["items"]
        if len(out) >= page["total"]:
            return out


def post(c: TestClient, *items: dict[str, object]) -> None:
    r = c.post("/api/events", content=json.dumps(list(items)), headers=JSON)
    assert r.status_code == 201, r.text


# ---- E1: the sample file -----------------------------------------------------------------------
def test_sample_levels_match_the_supervisors_count(sample: TestClient) -> None:
    body = sample.get("/api/alerts", params={"limit": 1}).json()
    assert body["total"] == 248
    assert body["counts"]["by_level"] == {"High": 24, "Medium": 13, "Low": 211}
    items = all_items(sample)
    high = [a for a in items if a["level"] == "High"]
    medium = [a for a in items if a["level"] == "Medium"]
    assert sorted(a["rule"] for a in high) == ["BURST"] * 4 + ["TWO_CITY"] * 20
    assert sorted(a["rule"] for a in medium) == ["NIGHT"] * 2 + ["TWO_CITY"] * 11
    assert {a["user_key"] for a in medium if a["rule"] == "NIGHT"} == {"aishwarya"}


def test_sample_first_five_in_order(sample: TestClient) -> None:
    first = sample.get("/api/alerts", params={"limit": 5}).json()["items"]
    assert [(a["user_key"], a["rule"]) for a in first] == [
        ("suresh", "TWO_CITY"),
        ("aishwarya", "BURST"),
        ("suresh", "BURST"),
        ("deepak", "BURST"),
        ("sneha", "BURST"),
    ]
    assert [a["position"] for a in first] == [1, 2, 3, 4, 5]


def test_api_order_equals_the_slow_order_on_the_sample(sample: TestClient, tmp_path: Path) -> None:
    from tests.reference.slow_order import ViewAlert, place_all
    from tests.reference.slow_rules import Rec
    from tests.rules_helpers import seed_places

    items = all_items(sample)
    details = [sample.get(f"/api/alerts/{a['id']}").json() for a in items]
    events: dict[int, Rec] = {}
    page, offset = None, 0
    while page is None or offset < page["total"]:
        page = sample.get("/api/records", params={"limit": 500, "offset": offset}).json()
        for e in page["items"]:
            events[e["id"]] = Rec(e["id"], e["user_key"], e["ts_utc"], e["place_id"], e["success"])
        offset += 500
    alerts = [
        ViewAlert(
            d["id"],
            d["rule"],
            d["user_key"],
            frozenset(d["pair"]) if d["pair"] else None,
            frozenset(r["id"] for r in d["records"]),
        )
        for d in details
    ]
    slow = place_all(alerts, events, seed_places())
    assert [p.id for p in slow] == [a["id"] for a in items]
    assert [p.level for p in slow] == [a["level"] for a in items]


# ---- C: the list ---------------------------------------------------------------------------------
def test_worst_first_by_default_and_newest_on_request(client: TestClient) -> None:
    post(client, *[live("ravi", T0 + i * MIN, "Chennai", False) for i in range(5)])  # Medium
    post(client, live("anu", T0 - 9 * 3_600_000 + 2 * 3_600_000, "Chennai", True))  # 03:30 Low
    post(
        client,
        live("mani", T0 - 5 * 3_600_000, "Chennai", True),
        live("mani", T0 - 5 * 3_600_000 + 40 * MIN, "Amsterdam", True),
    )  # High TOO_FAST
    worst = client.get("/api/alerts").json()
    assert [(a["user_key"], a["level"]) for a in worst["items"]] == [
        ("mani", "High"),
        ("ravi", "Medium"),
        ("anu", "Low"),
    ]
    assert worst["sort"] == "worst"
    newest = client.get("/api/alerts", params={"sort": "newest"}).json()
    assert [a["user_key"] for a in newest["items"]] == ["ravi", "mani", "anu"]
    assert client.get("/api/alerts", params={"sort": "score"}).status_code == 422
    text = json.dumps(worst).lower()
    for word in ("severity", "risk score", "hacked", "%"):
        assert word not in text


def test_filters_counts_and_paging(client: TestClient) -> None:
    for k in range(3):
        post(
            client,
            *[live("ravi", T0 + k * 3 * 3_600_000 + i * MIN, "Chennai", False) for i in range(5)],
        )
    post(client, live("anu", T0 - 7 * 3_600_000, "Chennai", True))  # 03:30 IST: NIGHT, Low
    body = client.get("/api/alerts", params={"level": "Medium"}).json()
    assert body["total"] == 3
    assert body["counts"] == {
        "by_rule": {"BURST": 3, "TWO_CITY": 0, "NIGHT": 0},
        "by_level": {"High": 0, "Medium": 3, "Low": 0},
    }
    assert body["all_total"] == 4
    assert client.get("/api/alerts", params={"level": "Severe"}).status_code == 422
    page = client.get("/api/alerts", params={"limit": 2, "offset": 2}).json()
    assert (page["total"], page["offset"], page["limit"], len(page["items"])) == (4, 2, 2, 2)
    assert [a["position"] for a in page["items"]] == [3, 4]
    assert client.get("/api/alerts", params={"rule": "NIGHT"}).json()["items"][0]["position"] == 4
    reasons = client.get("/api/alerts").json()["items"][0]["reasons"]
    assert "3 alerts like this for ravi" in reasons


def test_the_cache_is_never_stale(client: TestClient, db_path: Path) -> None:
    rng = random.Random(7)  # noqa: S311 - test data
    from server.alerts_view import ordered_snapshot

    for step in range(40):
        user = rng.choice(["ravi", "anu", "mani"])
        t = T0 + rng.randrange(0, 6 * 3_600_000)
        city = rng.choice(["Chennai", "Mumbai", "Amsterdam"])
        post(client, live(user, t, city, rng.random() < 0.3))
        got = all_items(client)
        conn = connect(db_path, Role.CORE)
        try:
            fresh = ordered_snapshot(conn, "Asia/Kolkata", cache=None)
        finally:
            conn.close()
        assert [(a["id"], a["level"], a["record_count"], a["reason"]) for a in got] == [
            (e.view.id, e.placed.level, len(e.view.record_ids), e.view.reason) for e in fresh
        ], f"step {step}"


def test_a_row_added_without_any_audit_still_shows(client: TestClient, db_path: Path) -> None:
    post(client, *[live("ravi", T0 + i * MIN, "Chennai", False) for i in range(5)])
    assert client.get("/api/alerts").json()["items"][0]["record_count"] == 5
    conn = connect(db_path, Role.CORE)
    try:  # a sixth failure stored and attached by hand: no audit row, no API call
        conn.execute(
            "INSERT INTO event(batch_id, line_no, raw_text, order_key, user_key, user_name,"
            " ts_utc, received_at, city_raw, place_id, success) SELECT batch_id, 99, 'x',"
            " order_key || 'z', user_key, user_name, ts_utc + 1, received_at, city_raw,"
            " place_id, 0 FROM event WHERE id = 5"
        )
        conn.execute(
            "INSERT INTO alert_event(alert_id, seq, event_id, role, added_at)"
            " VALUES (1, 5, 6, 'extension', 0)"
        )
        conn.commit()
    finally:
        conn.close()
    assert client.get("/api/alerts").json()["items"][0]["record_count"] == 6


# ---- overview ------------------------------------------------------------------------------------
def test_overview_counts_and_dots(client: TestClient) -> None:
    body = (
        "user,time,city,success\n"
        + "".join(f"ravi,{iso(T0 + i * MIN)},Chennai,false\n" for i in range(5))
        + "anu,2026-01-02 02:30,Atlantis,true\nbad line\n"
    )
    r = client.post("/api/imports", params={"file_name": "o.csv"}, content=body, headers=CSV)
    assert r.status_code == 200
    o = client.get("/api/overview").json()
    assert (o["records"], o["rejected_rows"], o["distance_not_checked"]) == (6, 1, 1)
    assert o["alerts"]["total"] == 2
    assert o["alerts"]["by_level"] == {"High": 0, "Medium": 1, "Low": 1}
    assert o["alerts"]["by_rule"] == {"BURST": 1, "TWO_CITY": 0, "NIGHT": 1}
    assert o["first_ts"] < o["last_ts"]
    dots = o["dots"]
    assert dots["combined"] is False and len(dots["items"]) == 6
    kinds = sorted(d["kind"] for d in dots["items"])
    assert kinds == ["alert_failure"] * 5 + ["alert_success"]
    assert all(d["alert_id"] for d in dots["items"])
    assert o["sentence"].startswith("No alert needs reading first") or "Start with" in o["sentence"]
    assert o["worst"][0]["user_key"] == "ravi"


def test_overview_sentence_names_the_worst(sample: TestClient) -> None:
    o = sample.get("/api/overview").json()
    assert o["sentence"] == (
        "24 High alerts from 6 people. Start with suresh: Chennai and Amsterdam within 46 minutes."
    )
    assert [w["position"] for w in o["worst"]] == [1, 2, 3, 4, 5]


def test_headline_singular_forms(client: TestClient) -> None:
    post(
        client,
        live("mani", T0 - 5 * 3_600_000, "Chennai", True),
        live("mani", T0 - 5 * 3_600_000 + 40 * MIN, "Amsterdam", True),
    )  # one High (TOO_FAST)
    assert client.get("/api/overview").json()["sentence"] == (
        "1 High alert from 1 person. Start with mani: Chennai and Amsterdam within 40 minutes."
    )
    post(
        client,
        live("mani", T0 + 5 * 3_600_000, "Chennai", True),
        live("mani", T0 + 5 * 3_600_000 + 30 * MIN, "Amsterdam", True),
    )
    assert (
        client.get("/api/overview")
        .json()["sentence"]
        .startswith("2 High alerts from 1 person. Start with mani:")
    )


def test_headline_is_calm_without_high_alerts(client: TestClient) -> None:
    assert client.get("/api/overview").json()["sentence"] == "No alerts yet."
    post(client, *[live("ravi", T0 + i * MIN, "Chennai", False) for i in range(5)])  # Medium
    assert client.get("/api/overview").json()["sentence"] == (
        "No High alerts; 1 alert in all. "
        "Start with ravi: 5 failed logins in 4 minutes from Chennai."
    )
    post(client, live("anu", T0 - 9 * 3_600_000 + 2 * 3_600_000, "Chennai", True))  # Low
    assert (
        client.get("/api/overview")
        .json()["sentence"]
        .startswith("No High alerts; 2 alerts in all. Start with ravi:")
    )


FIRST_FIVE_FACTS = [
    "Logins from Chennai (1 succeeded) and Amsterdam (2 succeeded), 7,869 km apart, 3 records "
    "within 46 minutes, would need 11,610 km/h",
    "12 failed logins in 7 minutes from Istanbul, then a successful login from Istanbul "
    "30 seconds later",
    "7 failed logins in 3 minutes from Chennai, then a successful login from Chennai "
    "30 seconds later",
    "7 failed logins in 6 minutes from Madurai, then a successful login from Madurai "
    "56 seconds later",
    "7 failed logins in 7 minutes from Coimbatore, then a successful login from Coimbatore "
    "70 seconds later",
]


def test_the_ranking_fact_is_in_the_list_the_overview_and_the_detail(sample: TestClient) -> None:
    first = sample.get("/api/alerts", params={"limit": 6}).json()["items"]
    assert [a["fact"] for a in first[:5]] == FIRST_FIVE_FACTS
    assert first[5]["fact"].endswith(", would need 37,382 km/h. 7 alerts like this for vignesh")
    worst = sample.get("/api/overview").json()["worst"]
    assert [w["fact"] for w in worst] == FIRST_FIVE_FACTS
    detail = sample.get(f"/api/alerts/{first[1]['id']}").json()
    assert detail["fact"] == FIRST_FIVE_FACTS[1]


def test_the_ranking_fact_is_never_stored(sample: TestClient) -> None:
    first = sample.get("/api/alerts", params={"limit": 5}).json()["items"]
    for a in first:
        d = sample.get(f"/api/alerts/{a['id']}").json()
        assert [s["reason"] for s in d["alerts"]] == d["original_reasons"]
        for stored in d["original_reasons"]:
            assert "then a successful login" not in stored and "would need" not in stored


# ---- detail evidence -----------------------------------------------------------------------------
def test_detail_has_the_evidence(client: TestClient) -> None:
    body = (
        "user,time,city,success\n"
        + "".join(f'"ravi",{iso(T0 + i * MIN)},"Chennai",false\n' for i in range(5))
        + f"ravi,{iso(T0 + 6 * MIN)},Chennai,true\n"
    )
    client.post("/api/imports", params={"file_name": "e.csv"}, content=body, headers=CSV)
    d = client.get("/api/alerts/1").json()
    assert d["level"] == "High" and d["position"] == 1
    assert d["reasons"][0].startswith("A login from the same city succeeded after the failures")
    assert [r["line_no"] for r in d["records"]] == [2, 3, 4, 5, 6]
    assert d["records"][0]["raw_text"] == f'"ravi",{iso(T0)},"Chennai",false'
    assert d["records"][0]["file_name"] == "e.csv"
    assert d["guessed_by"][0]["raw_text"] == f"ravi,{iso(T0 + 6 * MIN)},Chennai,true"
    kinds = {s["kind"] for s in d["statements"]}
    assert kinds == {"observed", "calculated"}
    assert d["alerts"][0]["params"]["window_ms"] == 600_000
    assert d["original_reasons"] == ["5 failed logins in 4 minutes from Chennai"]
    assert d["order_version"] == "order-1"


def test_dots_use_company_day_and_minute_across_midnight(client: TestClient) -> None:
    # 23:59 and 00:01 IST on either side of midnight, and 05:29 IST (23:59 UTC)
    post(
        client,
        live("ravi", 1_767_376_740_000, "Chennai", True),  # 2026-01-02 23:29 IST
        live("ravi", 1_767_378_540_000, "Chennai", True),  # 2026-01-02 23:59 IST
        live("ravi", 1_767_378_660_000, "Chennai", True),
    )  # 2026-01-03 00:01 IST
    dots = client.get("/api/overview").json()["dots"]["items"]
    assert [(d["day"], d["minute"]) for d in dots] == [
        ("2026-01-02", 23 * 60 + 29),
        ("2026-01-02", 23 * 60 + 59),
        ("2026-01-03", 1),
    ]
