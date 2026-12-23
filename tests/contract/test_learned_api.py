"""Phase 5 through the API: order-1 stays the default; the learned order lists exactly the same
alerts; points are whole hundredths whose rows add up; "still learning" below 10 earlier logins;
any ledger error turns learning off with a message and the rules continue."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import server.learned as learned
from engine.ledger import LedgerError
from server.app import create_app

REPO = Path(__file__).resolve().parents[2]
BASE = "http://127.0.0.1"
CSV = {"X-VIZHI-Request": "1", "Content-Type": "text/csv"}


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


def every(c: TestClient, **params: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    while True:
        page = c.get("/api/alerts", params={**params, "limit": 500, "offset": len(out)}).json()
        out += page["items"]
        if len(out) >= page["total"]:
            return out


def test_order_1_is_the_default_and_unchanged(sample: TestClient) -> None:
    page = sample.get("/api/alerts").json()
    assert page["sort"] == "worst" and page["learning_off"] is None
    assert [a["position"] for a in page["items"]] == list(range(1, 51))
    assert all(a["points"] is None for a in page["items"])
    assert page["total"] == 248


def test_the_learned_order_lists_exactly_the_same_alerts(sample: TestClient) -> None:
    fixed = every(sample)
    learned_items = every(sample, sort="learned")
    assert sorted(a["id"] for a in fixed) == sorted(a["id"] for a in learned_items)
    assert len(learned_items) == 248
    pts = [a["points"] for a in learned_items]
    assert all(isinstance(p, int) and p >= 0 for p in pts)
    assert pts == sorted(pts, reverse=True)
    assert [a["id"] for a in learned_items] != [a["id"] for a in fixed]  # it is a different order
    for lv in ("High", "Medium", "Low"):
        f = every(sample, level=lv)
        g = every(sample, level=lv, sort="learned")
        assert sorted(a["id"] for a in f) == sorted(a["id"] for a in g)


def test_the_detail_rows_add_up_and_say_no_percentage(sample: TestClient) -> None:
    for a in every(sample, sort="learned")[:30]:
        d = sample.get(f"/api/alerts/{a['id']}").json()
        led = d["ledger"]
        assert led["total"] == sum(r["hundredths"] for r in led["rows"]) == a["points"]
        assert led["still_learning"] == a["still_learning"]
        assert led["still_learning"] == (led["earlier_logins"] < 10)
        assert led["strongest_event_id"] in {r["id"] for r in d["records"]}
        text = " ".join(r["words"] for r in led["rows"])
        assert "%" not in text and "chance" not in text


def test_still_learning_is_shown(db_path: Path) -> None:
    from tests.alert_helpers import live, seeded_db

    seeded_db(db_path)
    with TestClient(create_app(db_path), base_url=BASE) as c:
        import json

        night = 1_767_330_000_000 - 8 * 3_600_000  # 2 Jan 2026, 02:30 company time
        rows = [live("new", night, "Chennai", True)]
        hdr = {"X-VIZHI-Request": "1", "Content-Type": "application/json"}
        r = c.post("/api/events", content=json.dumps(rows), headers=hdr)
        assert r.status_code == 201, r.text
        items = c.get("/api/alerts", params={"sort": "learned"}).json()["items"]
        assert items and all(a["still_learning"] is True for a in items)


def test_a_ledger_error_turns_learning_off_and_the_rules_continue(
    sample: TestClient, monkeypatch: pytest.MonkeyPatch, db_path: Path
) -> None:
    from server.db.connection import Role, connect
    from tests.alert_helpers import seeded_db

    def broken(*_a: object, **_k: object) -> dict[int, object]:
        raise LedgerError("evidence for record 7 is not finite")

    monkeypatch.setattr(learned, "evidence", broken)
    conn = connect(seeded_db(db_path), Role.CORE, create=False)
    try:
        ev, off = learned.current_evidence(conn, "Asia/Kolkata", learned.LearnedCache())
    finally:
        conn.close()
    msg = "Learned order is off: evidence for record 7 is not finite. The fixed rules continue."
    assert (ev, off) == ({}, msg)

    import server.api_alerts as api

    monkeypatch.setattr(api, "current_evidence", lambda *_a: ({}, msg))
    page = sample.get("/api/alerts", params={"sort": "learned"}).json()
    assert page["learning_off"] == msg
    assert page["sort"] == "worst" and page["total"] == 248
    assert [a["position"] for a in page["items"]] == list(range(1, 51))
    assert all(a["points"] is None for a in page["items"])
    d = sample.get(f"/api/alerts/{page['items'][0]['id']}").json()
    assert d["ledger"] is None and d["learning_off"] == msg
