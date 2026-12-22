"""B6: the alerts API, and test 10 end to end (a quoted-username attack plus a burst)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from server import alerts_store
from server.app import create_app
from tests.alert_helpers import counts, iso, seeded_db

BASE = "http://127.0.0.1"
CSV = {"X-VIZHI-Request": "1", "Content-Type": "text/csv"}
JSON = {"X-VIZHI-Request": "1", "Content-Type": "application/json"}
HEAD = "user,time,city,success\n"
T0 = 1_767_330_000_000  # 2026-01-02 10:30 IST


@pytest.fixture
def client(db_path: Path) -> Iterator[TestClient]:
    seeded_db(db_path)
    with TestClient(create_app(db_path), base_url=BASE) as c:
        yield c


def burst_rows(user: str = "ravi", start: int = T0) -> str:
    return "".join(f"{user},{iso(start + i * 60_000)},Chennai,false\n" for i in range(5))


def test_10_a_quoted_username_attack_plus_a_burst_still_raises_burst(
    client: TestClient, db_path: Path
) -> None:
    """The Phase 1 hole: a user name of one quote used to swallow the burst after it."""
    body = HEAD + '",2026-01-02 09:00,Chennai,true\n' + burst_rows() + '"\n'
    r = client.post("/api/imports", params={"file_name": "attack.csv"}, content=body, headers=CSV)
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["rows_ok"], out["rows_bad"], out["alerts_created"]) == (5, 2, 1)
    alerts = client.get("/api/alerts").json()
    (burst,) = [a for a in alerts["items"] if a["rule"] == "BURST"]
    assert burst["user_key"] == "ravi" and burst["record_count"] == 5
    assert burst["reason"] == "5 failed logins in 4 minutes from Chennai"


def test_list_is_filtered_and_paged(client: TestClient) -> None:
    client.post(
        "/api/imports",
        params={"file_name": "a.csv"},
        headers=CSV,
        content=HEAD + burst_rows("ravi", T0) + burst_rows("anu", T0 + 3_600_000),
    )
    items = client.get("/api/alerts").json()["items"]
    assert [a["user_key"] for a in items] == ["anu", "ravi"]
    assert client.get("/api/alerts", params={"user": "ravi"}).json()["total"] == 1
    assert client.get("/api/alerts", params={"rule": "NIGHT"}).json()["total"] == 0
    since = client.get("/api/alerts", params={"since": T0 + 3_600_000}).json()
    assert [a["user_key"] for a in since["items"]] == ["anu"]
    until = client.get("/api/alerts", params={"until": T0 + 60_000}).json()
    assert [a["user_key"] for a in until["items"]] == ["ravi"]
    page = client.get("/api/alerts", params={"limit": 1, "offset": 1}).json()
    assert page["total"] == 2 and [a["user_key"] for a in page["items"]] == ["ravi"]
    assert client.get("/api/alerts", params={"rule": "SCORE"}).status_code == 422
    listing = client.get("/api/alerts").json()
    # Phase 3 replaced "not ranked yet" with the fixed-rule order (Part B); still no severity.
    assert listing["order_version"] == "order-1"
    assert listing["order_note"] == "Ordered by fixed rules. No AI score yet."
    assert "severity" not in json.dumps(listing).lower()


def test_detail_has_the_original_records_notes_and_current_reason(client: TestClient) -> None:
    client.post(
        "/api/events",
        headers=JSON,
        content=json.dumps(
            [
                {"user": "ravi", "time": iso(T0 + i * 60_000), "city": "Chennai", "success": False}
                for i in range(5)
            ]
        ),
    )
    client.post(
        "/api/events",
        headers=JSON,
        content=json.dumps(
            {"user": "ravi", "time": iso(T0 - 60_000), "city": "Chennai", "success": False}
        ),
    )
    (item,) = client.get("/api/alerts").json()["items"]
    d = client.get(f"/api/alerts/{item['id']}").json()
    assert d["reason"] == "6 failed logins in 5 minutes from Chennai"
    (orig,) = d["alerts"]
    assert orig["reason"] == "5 failed logins in 4 minutes from Chennai"
    assert [r["role"] for r in orig["records"]] == ["trigger"] * 5 + ["extension"]
    assert orig["params"]["window_ms"] == 600_000 and orig["rule_version"] == "rules-1"
    assert [n["kind"] for n in d["notes"]] == ["late_record"]
    assert len(d["records"]) == 6 and d["records"][0]["user_name"] == "ravi"
    assert client.get("/api/alerts/999").status_code == 404


def test_distance_not_checked_is_shown(client: TestClient) -> None:
    client.post(
        "/api/events",
        headers=JSON,
        content=json.dumps({"user": "a", "time": iso(T0), "city": "Atlantis", "success": True}),
    )
    assert client.get("/api/alerts").json()["distance_not_checked"] == 1


def test_7_broken_rules_give_the_caller_an_error_and_store_nothing(
    client: TestClient, db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_a: object, **_k: object) -> None:
        raise RuntimeError("broken on purpose")

    monkeypatch.setattr(alerts_store, "evaluate", broken)
    r = client.post(
        "/api/events",
        headers=JSON,
        content=json.dumps({"user": "a", "time": iso(T0), "city": "Chennai", "success": False}),
    )
    assert r.status_code == 500 and "nothing was stored" in r.json()["detail"]
    r2 = client.post(
        "/api/imports", params={"file_name": "x.csv"}, headers=CSV, content=HEAD + burst_rows()
    )
    assert r2.status_code == 500
    assert counts(db_path)["event"] == 0
