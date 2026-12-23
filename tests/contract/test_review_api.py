"""Phase 7 through the API: reviews (it was them / not them / not sure) with undo and audit;
reviews never remove, hide, reorder or lower a required alert; K-9: a new country teaches only
after "it was them", and only the reviewed person; the blind-spot map matches the engine cell by
cell and takes under 1 s a person."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.blind_spots import hypothetical_day, hypotheticals, judge
from engine.rules import RuleRecord
from server.alerts_store import load_places
from server.app import create_app
from server.db.audit import read_all
from server.db.connection import Role, connect
from tests.alert_helpers import live, seeded_db

REPO = Path(__file__).resolve().parents[2]
BASE = "http://127.0.0.1"
CSV = {"X-VIZHI-Request": "1", "Content-Type": "text/csv"}
JSON = {"X-VIZHI-Request": "1", "Content-Type": "application/json"}
H, DAY = 3_600_000, 86_400_000
NOON = 1_767_335_400_000  # 2 Jan 2026, 12:00 company time


@pytest.fixture(scope="module")
def sample_db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    from server.main import prepare_database

    db = tmp_path_factory.mktemp("rv") / "s.db"
    prepare_database(db)
    with TestClient(create_app(db), base_url=BASE) as c:
        body = (REPO / "samples" / "sample_logins.csv").read_bytes()
        r = c.post("/api/imports", params={"file_name": "s.csv"}, content=body, headers=CSV)
        assert r.status_code == 200, r.text
    return db


@pytest.fixture
def sample(sample_db: Path, tmp_path: Path) -> Iterator[TestClient]:
    import shutil

    db = tmp_path / "copy.db"
    shutil.copy(sample_db, db)
    with TestClient(create_app(db), base_url=BASE, headers={"x-test-db": str(db)}) as c:
        yield c


def sample_path(c: TestClient) -> Path:
    return Path(c.headers["x-test-db"])


def every_alert(c: TestClient, **params: Any) -> list[tuple[int, str, int]]:
    items = c.get("/api/alerts", params={**params, "limit": 500}).json()["items"]
    return [(a["id"], a["level"], a["position"]) for a in items]


def test_review_undo_and_audit_never_change_an_alert(sample: TestClient) -> None:
    before = every_alert(sample)
    learned_before = sorted(a for a, _, _ in every_alert(sample, sort="learned"))
    cases = sample.get("/api/cases", params={"limit": 500}).json()["items"]
    ids = []
    for c, decision in zip(cases[:3], ("not_them", "it_was_them", "not_sure"), strict=True):
        body = json.dumps({"decision": decision, "reviewer": "Owner"})
        r = sample.post(f"/api/cases/{c['id']}/review", headers=JSON, content=body)
        assert r.status_code == 201, r.text
        assert r.json()["covers"] == sorted(a["id"] for a in c["alerts"])
        ids.append(r.json()["id"])
    assert every_alert(sample) == before  # nothing removed, hidden, reordered or lowered
    assert sorted(a for a, _, _ in every_alert(sample, sort="learned")) == learned_before
    d = sample.get(f"/api/cases/{cases[1]['id']}").json()
    assert d["decision"] == "it_was_them" and d["reviews"][0]["words"] == "It was them"
    u = sample.post(f"/api/reviews/{ids[1]}/undo", headers=JSON,
                    content=json.dumps({"reviewer": "Owner"}))  # fmt: skip
    assert u.status_code == 200 and u.json()["undone_by"] == "Owner"
    again = sample.post(f"/api/reviews/{ids[1]}/undo", headers=JSON,
                        content=json.dumps({"reviewer": "Owner"}))  # fmt: skip
    assert again.status_code == 409
    assert sample.get(f"/api/cases/{cases[1]['id']}").json()["decision"] is None
    assert every_alert(sample) == before
    conn = connect(sample_path(sample), Role.CORE, create=False)
    try:
        actions = [(r.action, r.actor) for r in read_all(conn)][-4:]
    finally:
        conn.close()
    assert actions == [("review", "Owner")] * 3 + [("review_undo", "Owner")]


def test_reviews_are_refused_without_the_header_or_a_reviewer(sample: TestClient) -> None:
    case = sample.get("/api/cases", params={"limit": 1}).json()["items"][0]["id"]
    body = json.dumps({"decision": "not_them", "reviewer": "Owner"})
    r = sample.post(f"/api/cases/{case}/review", content=body,
                    headers={"Content-Type": "application/json"})  # fmt: skip
    assert r.status_code == 403
    blank = json.dumps({"decision": "not_them", "reviewer": "   "})
    assert sample.post(f"/api/cases/{case}/review", content=blank, headers=JSON).status_code == 422
    bad = json.dumps({"decision": "maybe", "reviewer": "Owner"})
    assert sample.post(f"/api/cases/{case}/review", content=bad, headers=JSON).status_code == 422
    assert sample.post("/api/cases/999999/review", content=body, headers=JSON).status_code == 404
    assert sample.post("/api/reviews/999999/undo", content=json.dumps({"reviewer": "x"}),
                       headers=JSON).status_code == 404  # fmt: skip


def test_k9_it_was_them_releases_a_new_country_for_that_person_only(db_path: Path) -> None:
    seeded_db(db_path)
    with TestClient(create_app(db_path), base_url=BASE) as c:
        rows = []
        for d in range(14):
            for u in ("ravi", "uma"):
                rows.append(live(u, NOON - (20 - d) * DAY, "Chennai", True))
        # both log in from Istanbul at 02:30 two nights running (NIGHT alerts: required)
        night = NOON - 6 * DAY - 9 * H - 30 * 60_000
        for k in range(2):
            rows += [live("ravi", night + k * DAY, "Istanbul", True),
                     live("uma", night + k * DAY + 60_000, "Istanbul", True)]  # fmt: skip
        assert c.post("/api/events", content=json.dumps(rows), headers=JSON).status_code == 201
        cases = {(x["user_key"], x["first_local"][:10]): x
                 for x in c.get("/api/cases", params={"limit": 500}).json()["items"]}  # fmt: skip
        assert len(cases) == 4

        def held(user: str, k: int) -> bool:
            key = sorted(x for x in cases if x[0] == user)[k]
            alert = cases[key]["alerts"][0]["id"]
            led = c.get(f"/api/alerts/{alert}").json()["ledger"]
            return bool(led["held"])

        assert held("ravi", 1) and held("uma", 1)
        first = sorted(x for x in cases if x[0] == "ravi")[0]
        r = c.post(f"/api/cases/{cases[first]['id']}/review", headers=JSON,
                   content=json.dumps({"decision": "it_was_them", "reviewer": "ravi"}))  # fmt: skip
        assert r.status_code == 201
        assert not held("ravi", 1)  # ravi's second Istanbul night now learns from the first
        assert held("uma", 1)  # uma is not in the reviewed case: nothing changes for her
        c.post(f"/api/reviews/{r.json()['id']}/undo", headers=JSON,
               content=json.dumps({"reviewer": "ravi"}))  # fmt: skip
        assert held("ravi", 1)  # undo takes the trust back


def test_the_map_matches_the_engine_cell_by_cell_and_is_fast(
    sample: TestClient, sample_db: Path
) -> None:
    conn = connect(sample_db, Role.CORE, create=False)
    try:
        places = load_places(conn)
        country = {r[0]: r[1] for r in conn.execute("SELECT id, country FROM place")}
        people = [r[0] for r in conn.execute("SELECT DISTINCT user_key FROM event ORDER BY 1")]
        by_user: dict[str, list[RuleRecord]] = {}
        for r in conn.execute(
            "SELECT id, user_key, ts_utc, place_id, success, city_raw FROM event"
        ):
            by_user.setdefault(r[1], []).append(
                RuleRecord(r[0], r[1], r[2], r[3], bool(r[4]), r[5])
            )
    finally:
        conn.close()
    slowest = 0.0
    for i, user in enumerate(people):
        m = sample.get(f"/api/people/{user}").json()
        slowest = max(slowest, m["took_ms"])
        assert len(m["cells"]) == 48 * len(m["rows"])
        if i % 8:  # every shown cell of every eighth person checked against a whole-history run
            continue
        recs = by_user[user]
        day = hypothetical_day(recs, "Asia/Kolkata")
        usual = next(r["place_id"] for r in m["rows"] if r["kind"] == "own")
        for cell in m["cells"]:
            extra = hypotheticals(user, cell["place_id"], cell["hour"], cell["situation"],
                                  usual, day)  # fmt: skip
            state, rules = judge(recs, extra, places, country, "Asia/Kolkata")
            assert (cell["state"], cell["rules"]) == (state, list(rules)), (user, cell)
    assert slowest < 1000, slowest
    assert sample.get("/api/people/nobody").status_code == 404


def test_the_map_works_for_a_login_on_the_last_day_there_is(db_path: Path) -> None:
    seeded_db(db_path)
    with TestClient(create_app(db_path), base_url=BASE) as c:
        rows = [live("far", NOON - k * DAY, "Chennai", True) for k in range(3)]
        rows.append(live("far", 253_402_214_400_000 - 2 * H, "Chennai", True))  # 9999-12-31
        r = c.post("/api/events", content=json.dumps(rows), headers=JSON)
        assert r.status_code == 201, r.text
        m = c.get("/api/people/far")
        assert m.status_code == 200, m.text
        body = m.json()
        assert body["day_local"] == "9999-12-31"
        assert len(body["cells"]) == 48 * len(body["rows"]) > 0
