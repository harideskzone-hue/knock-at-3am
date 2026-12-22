"""new-country-1 through the API: the sample's five notices, computed when read, never stored and
never counted as a required alert (Step A)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from server.app import create_app
from server.db.connection import Role, connect
from tests.alert_helpers import iso, seeded_db

REPO = Path(__file__).resolve().parents[2]
BASE = "http://127.0.0.1"
CSV = {"X-VIZHI-Request": "1", "Content-Type": "text/csv"}
JSON = {"X-VIZHI-Request": "1", "Content-Type": "application/json"}

EXPECTED = [  # the supervisor's independent answers
    ("ashok", "Singapore", "Singapore", "2026-12-18 08:02:54", 91, False),
    ("ramesh", "Turkey", "Istanbul", "2026-12-18 11:36:16", 117, False),
    ("priya", "Belarus", "Minsk", "2026-12-11 06:52:18", 84, False),
    ("suresh", "Netherlands", "Amsterdam", "2026-12-15 16:44:06", 121, True),
    ("aishwarya", "Turkey", "Istanbul", "2026-12-10 01:20:45", 78, True),
]


@pytest.fixture(scope="module")
def sample() -> Iterator[tuple[TestClient, Path]]:
    import tempfile

    from server.main import prepare_database

    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "sample.db"
        prepare_database(db)
        with TestClient(create_app(db), base_url=BASE) as c:
            body = (REPO / "samples" / "sample_logins.csv").read_bytes()
            r = c.post("/api/imports", params={"file_name": "s.csv"}, content=body, headers=CSV)
            assert r.status_code == 200, r.text
            yield c, db


def key(n: dict[str, Any]) -> tuple[Any, ...]:
    return (n["user_name"], n["country"], n["city"], n["local"], n["earlier"], n["caught"])


def test_the_sample_gives_exactly_the_five(sample: tuple[TestClient, Path]) -> None:
    c, _ = sample
    b = c.get("/api/overview").json()["beyond"]
    got = [key(n) for n in b["items"]]
    uncaught = sorted(e for e in EXPECTED if not e[5])
    caught = sorted(e for e in EXPECTED if e[5])
    assert sorted(got[:3]) == uncaught and sorted(got[3:]) == caught
    assert [n["caught"] for n in b["items"]] == [False, False, False, True, True]
    assert (b["uncaught"], b["caught"]) == (3, 2)
    assert b["line"] == (
        "Beyond the three rules: 3 logins from a new country that no required rule caught"
    )
    priya = next(n for n in b["items"] if n["user_name"] == "priya")
    assert priya["text"] == (
        "priya: first successful login from Belarus (Minsk). 84 earlier logins, none from "
        "there. No required rule caught this. Ask priya if it was them."
    )
    assert priya["rule"] == "new-country-1" and priya["alert_id"] is None
    assert priya["record"]["raw_text"] == "priya,2026-12-11 06:52:18,Minsk,true"
    for n in b["items"]:
        if n["caught"]:
            assert n["alert_id"] is not None
            assert "Also in a required alert." in n["text"]
        for word in ("hack", "attack", "AI", "score", " her ", " him "):
            assert word not in n["text"]
    assert c.get("/api/notices").json() == b


def test_required_alerts_are_unchanged(sample: tuple[TestClient, Path]) -> None:
    c, db = sample
    o = c.get("/api/overview").json()
    assert o["alerts"]["total"] == 248
    assert o["alerts"]["by_level"] == {"High": 24, "Medium": 13, "Low": 211}
    assert c.get("/api/alerts", params={"limit": 1}).json()["total"] == 248
    conn = connect(db, Role.CORE, create=False)
    try:  # never stored
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master")]
        assert not any("notice" in t or "country" in t for t in tables)
        assert conn.execute("SELECT count(*) FROM alert").fetchone()[0] >= 248
        rules = {r[0] for r in conn.execute("SELECT DISTINCT rule FROM alert")}
        assert rules <= {"BURST", "TWO_CITY", "NIGHT"}
    finally:
        conn.close()


def test_notices_for_one_user_and_live_updates(db_path: Path) -> None:
    seeded_db(db_path)
    t0 = 1_796_800_000_000  # 2026-12-09
    day = 86_400_000
    with TestClient(create_app(db_path), base_url=BASE) as c:
        rows = [
            {"user": "nila", "time": iso(t0 + k * day), "city": "Chennai", "success": True}
            for k in range(10)
        ]
        assert c.post("/api/events", content=json.dumps(rows), headers=JSON).status_code == 201
        assert c.get("/api/notices", params={"user": "nila"}).json()["items"] == []
        last = {"user": "nila", "time": iso(t0 + 11 * day), "city": "Bucharest", "success": True}
        assert c.post("/api/events", content=json.dumps([last]), headers=JSON).status_code == 201
        b = c.get("/api/notices", params={"user": "nila"}).json()
        assert [(n["user_name"], n["country"], n["earlier"]) for n in b["items"]] == [
            ("nila", "Romania", 10)
        ]
        assert c.get("/api/notices", params={"user": "other"}).json()["items"] == []
        assert c.get("/api/overview").json()["alerts"]["total"] == 0


def test_hostile_names_come_back_as_plain_text(db_path: Path) -> None:
    seeded_db(db_path)
    t0 = 1_796_800_000_000
    name = '<img src=x onerror="alert(1)">'
    rows = [
        {"user": name, "time": iso(t0 + k * 86_400_000), "city": "Chennai", "success": True}
        for k in range(10)
    ] + [{"user": name, "time": iso(t0 + 11 * 86_400_000), "city": "Minsk", "success": True}]
    with TestClient(create_app(db_path), base_url=BASE) as c:
        assert c.post("/api/events", content=json.dumps(rows), headers=JSON).status_code == 201
        n = c.get("/api/notices").json()["items"][0]
        assert n["user_name"] == name and n["text"].startswith(name + ": first")


def test_records_can_be_filtered_by_user(db_path: Path) -> None:
    seeded_db(db_path)
    rows = [
        {"user": u, "time": iso(1_796_800_000_000 + k * 60_000), "city": "Chennai", "success": True}
        for k, u in enumerate(["Story-1", "story-1", "other"])
    ]
    with TestClient(create_app(db_path), base_url=BASE) as c:
        assert c.post("/api/events", content=json.dumps(rows), headers=JSON).status_code == 201
        assert c.get("/api/records", params={"user": "story-1"}).json()["total"] == 2
        assert c.get("/api/records", params={"user": "story-2"}).json()["total"] == 0
        assert c.get("/api/records").json()["total"] == 3


def test_the_overview_sends_one_page_and_the_rest_pages_through(db_path: Path) -> None:
    seeded_db(db_path)
    t0 = 1_796_800_000_000
    rows = []
    for u in range(25):
        rows += [
            {
                "user": f"p{u}",
                "time": iso(t0 + k * 86_400_000 + u * 60_000),
                "city": "Chennai",
                "success": True,
            }  # fmt: skip
            for k in range(10)
        ]
        rows.append({"user": f"p{u}", "time": iso(t0 + 12 * 86_400_000 + u * 60_000),
                     "city": "Minsk", "success": True})  # fmt: skip
    with TestClient(create_app(db_path), base_url=BASE) as c:
        assert c.post("/api/events", content=json.dumps(rows), headers=JSON).status_code == 201
        b = c.get("/api/overview").json()["beyond"]
        assert (b["total"], b["uncaught"], b["offset"], len(b["items"])) == (25, 25, 0, 20)
        assert b["line"].startswith("Beyond the three rules: 25 logins")
        rest = c.get("/api/notices", params={"offset": 20}).json()
        assert (rest["total"], rest["offset"], len(rest["items"])) == (25, 20, 5)
        seen = [n["user_name"] for n in b["items"] + rest["items"]]
        assert seen == [f"p{u}" for u in range(25)]
        assert c.get("/api/notices", params={"limit": 501}).status_code == 422
