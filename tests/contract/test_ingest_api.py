"""B4: the ingestion API, its write guard (test 9 at HTTP level), limits and status codes."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from server.app import create_app
from server.db.connection import Role, connect
from server.places_seed import seed_places

REPO = Path(__file__).resolve().parents[2]
BASE = "http://127.0.0.1"
GUARD = {"X-VIZHI-Request": "1"}
CSV = {**GUARD, "Content-Type": "text/csv"}
JSON = {**GUARD, "Content-Type": "application/json"}
HEAD = "user,time,city,success\n"
ROW = "ana,2026-01-02 10:00,Chennai,true\n"
LIVE = {"user": "Ravi", "time": "2026-01-02T10:00:00Z", "city": "Chennai", "success": False}


@pytest.fixture
def seeded(db_path: Path) -> Path:
    conn = connect(db_path, Role.CORE)
    try:
        seed_places(conn)
    finally:
        conn.close()
    return db_path


@pytest.fixture
def client(seeded: Path) -> Iterator[TestClient]:
    app = create_app(seeded, max_import_bytes=2000, max_event_bytes=2000)
    with TestClient(app, base_url=BASE) as c:
        yield c


def stored(db: Path) -> int:
    conn = connect(db, Role.CORE)
    try:
        return int(conn.execute("SELECT count(*) FROM event").fetchone()[0])
    finally:
        conn.close()


def post_csv(c: TestClient, body: str | bytes = HEAD + ROW, **kw: str) -> Response:
    return c.post("/api/imports", params={"file_name": "t.csv", **kw}, content=body, headers=CSV)


# ---- imports -----------------------------------------------------------------------------------
def test_import_returns_the_counts(client: TestClient, seeded: Path) -> None:
    r = post_csv(client, HEAD + ROW + "x,bad,Chennai,true\nq,2026-01-02 10:01,Atlantis,true\n")
    assert r.status_code == 200
    body = r.json()
    assert (body["rows_ok"], body["rows_bad"], body["rows_skipped"], body["unknown_city"]) == (
        2,
        1,
        0,
        1,
    )
    assert body["records"] == 3 and body["id"] >= 1 and body["dry_run"] is False
    assert "accepted" in body["summary"]
    assert stored(seeded) == 2


def test_same_file_again_is_409_naming_the_first(client: TestClient) -> None:
    first = post_csv(client).json()
    r = post_csv(client)
    assert r.status_code == 409
    assert f"#{first['id']}" in r.json()["detail"]


def test_refused_file_is_422_with_the_reason(client: TestClient, seeded: Path) -> None:
    r = post_csv(client, "a,b\n1,2\n")
    assert r.status_code == 422 and "missing" in r.json()["detail"]
    assert stored(seeded) == 0


def test_preview_does_not_store(client: TestClient, seeded: Path) -> None:
    r = post_csv(client, dry_run="true")
    assert r.status_code == 200 and r.json()["dry_run"] is True and r.json()["id"] is None
    assert stored(seeded) == 0


def test_keep_all_option_is_passed_through(client: TestClient) -> None:
    post_csv(client, HEAD + ROW + ROW)
    out = post_csv(client, HEAD + ROW + ROW + ROW, overlap="keep_all").json()
    assert out["rows_ok"] == 3 and out["rows_skipped"] == 0


def test_wrong_content_type_is_415(client: TestClient) -> None:
    r = client.post(
        "/api/imports",
        params={"file_name": "t.csv"},
        content=HEAD + ROW,
        headers={**GUARD, "Content-Type": "application/json"},
    )
    assert r.status_code == 415


def test_oversized_import_is_413_even_without_a_content_length(
    client: TestClient, seeded: Path
) -> None:
    def chunks() -> Iterator[bytes]:
        yield (HEAD).encode()
        for _ in range(100):
            yield (ROW * 5).encode()  # streamed, no Content-Length: the limit still applies

    r = client.post("/api/imports", params={"file_name": "big.csv"}, content=chunks(), headers=CSV)
    assert r.status_code == 413 and stored(seeded) == 0
    r2 = post_csv(client, HEAD + ROW * 100)  # declared length over the limit
    assert r2.status_code == 413


def test_file_name_is_required_and_sane(client: TestClient) -> None:
    assert client.post("/api/imports", content=HEAD + ROW, headers=CSV).status_code == 422
    r = client.post(
        "/api/imports", params={"file_name": "x" * 300}, content=HEAD + ROW, headers=CSV
    )
    assert r.status_code == 422


# ---- test 9: the write guard --------------------------------------------------------------------
WRITES = [
    ("/api/imports?file_name=t.csv", "text/csv", HEAD + ROW),
    ("/api/events", "application/json", json.dumps(LIVE)),
]


@pytest.mark.parametrize(("url", "ctype", "body"), WRITES)
@pytest.mark.parametrize(
    ("extra", "why"),
    [
        ({"Origin": "https://evil.example"}, "cross-origin"),
        ({"Origin": "http://127.0.0.1:9999"}, "other port is another origin"),
        ({"Origin": "http://localhost"}, "different host name"),
        ({"Origin": "null"}, "opaque origin"),
        ({"Sec-Fetch-Site": "cross-site"}, "browser says cross-site"),
        ({"Sec-Fetch-Site": "same-site"}, "browser says same-site only"),
    ],
)
def test_cross_origin_writes_fail_and_store_nothing(
    client: TestClient,
    seeded: Path,
    url: str,
    ctype: str,
    body: str,
    extra: dict[str, str],
    why: str,
) -> None:
    r = client.post(url, content=body, headers={**GUARD, "Content-Type": ctype, **extra})
    assert r.status_code == 403, why
    assert stored(seeded) == 0


@pytest.mark.parametrize(("url", "ctype", "body"), WRITES)
def test_a_write_without_the_custom_header_fails(
    client: TestClient, seeded: Path, url: str, ctype: str, body: str
) -> None:
    r = client.post(url, content=body, headers={"Content-Type": ctype})
    assert r.status_code == 403 and "X-VIZHI-Request" in r.json()["detail"]
    assert stored(seeded) == 0


@pytest.mark.parametrize(("url", "ctype", "body"), WRITES)
def test_simple_form_posts_that_a_page_could_send_cross_origin_fail(
    client: TestClient, seeded: Path, url: str, ctype: str, body: str
) -> None:
    """text/plain with no custom header is what a hostile page's form post looks like."""
    r = client.post(
        url, content=body, headers={"Content-Type": "text/plain", "Origin": "https://evil.example"}
    )
    assert r.status_code == 403 and stored(seeded) == 0


@pytest.mark.parametrize(("url", "ctype", "body"), WRITES)
def test_same_origin_and_absent_origin_writes_work(
    client: TestClient, url: str, ctype: str, body: str
) -> None:
    ok = client.post(
        url,
        content=body,
        headers={
            **GUARD,
            "Content-Type": ctype,
            "Origin": "http://127.0.0.1",
            "Sec-Fetch-Site": "same-origin",
        },
    )
    assert ok.status_code in (200, 201)


def test_no_cors_headers_are_ever_sent(client: TestClient) -> None:
    r = client.options(
        "/api/events",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "x-vizhi-request",
        },
    )
    assert "access-control-allow-origin" not in {k.lower() for k in r.headers}
    assert r.status_code in (400, 403, 405)


def test_reads_do_not_need_the_guard(client: TestClient) -> None:
    for url in ("/api/imports", "/api/data-quality"):
        assert client.get(url).status_code == 200


# ---- live events -------------------------------------------------------------------------------
def test_post_one_event_then_read_it_back(client: TestClient) -> None:
    r = client.post("/api/events", content=json.dumps(LIVE), headers=JSON)
    assert r.status_code == 201
    eid = r.json()["events"][0]["id"]
    got = client.get(f"/api/events/{eid}").json()
    assert got["user_name"] == "Ravi" and got["success"] is False and got["city"] == "Chennai"
    assert got["place_id"] is not None and got["ts_utc"] == 1767348000000
    assert json.loads(got["raw_text"])["user"] == "Ravi"


def test_post_many_and_the_wrapped_form(client: TestClient, seeded: Path) -> None:
    r = client.post("/api/events", content=json.dumps([LIVE, LIVE]), headers=JSON)
    assert r.status_code == 201 and len(r.json()["events"]) == 2
    r = client.post("/api/events", content=json.dumps({"events": [LIVE]}), headers=JSON)
    assert r.status_code == 201 and stored(seeded) == 3


def test_event_id_replay_is_200_and_conflict_is_409(client: TestClient) -> None:
    item = {**LIVE, "event_id": "e-1"}
    first = client.post("/api/events", content=json.dumps(item), headers=JSON)
    again = client.post("/api/events", content=json.dumps(item), headers=JSON)
    assert (
        again.status_code == 200
        and again.json()["events"][0]["id"] == first.json()["events"][0]["id"]
    )
    assert again.json()["events"][0]["duplicate"] is True
    clash = client.post(
        "/api/events", content=json.dumps({**item, "city": "Madurai"}), headers=JSON
    )
    assert clash.status_code == 409


@pytest.mark.parametrize(
    "body",
    [
        "not json",
        "[]",
        "{}",
        json.dumps({**LIVE, "success": "maybe"}),
        json.dumps([LIVE, 5]),
        json.dumps({"events": "x"}),
        "null",
    ],
)
def test_bad_live_bodies_are_422_and_store_nothing(
    client: TestClient, seeded: Path, body: str
) -> None:
    r = client.post("/api/events", content=body, headers=JSON)
    assert r.status_code == 422 and stored(seeded) == 0


def test_too_many_events_in_one_request_is_413(client: TestClient) -> None:
    r = client.post("/api/events", content=json.dumps([LIVE] * 5000), headers=JSON)
    assert r.status_code == 413


def test_a_busy_database_is_503_not_stored_send_again(seeded: Path) -> None:
    holder = connect(seeded, Role.CORE)
    holder.execute("BEGIN IMMEDIATE")
    try:
        app = create_app(seeded, write_timeout_s=0.3)
        with TestClient(app, base_url=BASE) as c:
            r = c.post("/api/events", content=json.dumps(LIVE), headers=JSON)
            r2 = c.post(
                "/api/imports", params={"file_name": "t.csv"}, content=HEAD + ROW, headers=CSV
            )
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    assert r.status_code == 503 and r.json()["detail"] == "not stored, send again"
    assert r2.status_code == 503 and stored(seeded) == 0


# ---- reads -------------------------------------------------------------------------------------
def test_list_imports_rejected_events_and_data_quality(client: TestClient) -> None:
    body = HEAD + ROW + ROW + "x,bad,Chennai,true\nq,2026-01-02 10:01,Atlantis,true\n"
    post_csv(client, HEAD + ROW)  # makes the next file's first copy a skip
    imp = post_csv(client, body).json()
    listing = client.get("/api/imports").json()
    assert [i["id"] for i in listing["items"]][:1] == [imp["id"]]
    assert listing["items"][0]["rows_skipped"] == 1 and listing["items"][0]["unknown_city"] == 1
    rej = client.get(f"/api/imports/{imp['id']}/rejected").json()
    assert rej["total"] == 2 and {r["kind"] for r in rej["items"]} == {"bad", "skipped"}
    only = client.get(f"/api/imports/{imp['id']}/rejected", params={"kind": "skipped"}).json()
    assert [r["reason"] for r in only["items"]] == ["already imported"]
    page = client.get(f"/api/imports/{imp['id']}/rejected", params={"limit": 1, "offset": 1}).json()
    assert len(page["items"]) == 1 and page["total"] == 2
    evs = client.get(f"/api/imports/{imp['id']}/events").json()
    assert evs["total"] == 2 and evs["items"][0]["user_name"] == "ana"
    dq = client.get("/api/data-quality").json()
    assert dq["events"] == 3 and dq["rows_skipped"] == 1 and dq["rows_bad"] == 1
    assert dq["unknown_city_events"] == 1 and dq["unknown_cities"][0]["city_raw"] == "Atlantis"


def test_missing_things_are_404_and_limits_are_bounded(client: TestClient) -> None:
    assert client.get("/api/events/999").status_code == 404
    assert client.get("/api/imports/999/rejected").status_code == 404
    assert client.get("/api/imports", params={"limit": 100000}).status_code == 422
    assert client.get("/api/imports", params={"offset": -1}).status_code == 422


def test_a_skip_that_would_drop_a_failed_login_is_409_with_the_counts(
    client: TestClient, seeded: Path
) -> None:
    fail = "ravi,2026-01-02 10:00,Chennai,false\n"
    post_csv(client, HEAD + fail)
    r = post_csv(client, HEAD + fail + ROW)
    assert r.status_code == 409
    body = r.json()
    assert body["needs_choice"] is True
    assert (body["rows_skipped"], body["rows_skipped_failed"], body["records"]) == (1, 1, 2)
    assert stored(seeded) == 1
    ok = post_csv(client, HEAD + fail + ROW, overlap="skip")
    assert ok.status_code == 200 and ok.json()["rows_skipped_failed"] == 1
    assert post_csv(client, HEAD + ROW, overlap="whatever").status_code == 422


def test_the_import_result_carries_warnings(client: TestClient) -> None:
    body = post_csv(client, HEAD + "a,02/01/2026 10:00,Chennai,true\n").json()
    assert len(body["warnings"]) == 1 and "day-first" in body["warnings"][0]


@pytest.mark.parametrize(
    "when", ["1970-01-01 00:00:00", "9999-12-31T23:59:59-14:00", "0001-01-01T00:00:00Z"]
)
def test_a1_an_impossible_live_time_gets_the_normal_rejection(
    client: TestClient, seeded: Path, when: str
) -> None:
    body = {"user": "ravi", "time": when, "city": "Chennai", "success": True}
    r = client.post("/api/events", content=json.dumps(body), headers=JSON)
    assert r.status_code == 422, r.text
    assert r.json()["detail"].startswith("item 1: ")
    assert stored(seeded) == 0


def test_a1_an_impossible_time_in_a_file_rejects_one_row(client: TestClient) -> None:
    r = post_csv(
        client,
        HEAD
        + "ravi,1970-01-01 00:00:00,Chennai,true\n"
        + "ravi,9999-12-31T23:59:59-14:00,Chennai,true\n"
        + ROW,
    )
    assert r.status_code == 200, r.text
    assert (r.json()["rows_ok"], r.json()["rows_bad"]) == (1, 2)


def test_the_import_list_holds_files_only_and_counts_live_logins_apart(client: TestClient) -> None:
    def live(user: str, minute: int) -> dict[str, object]:
        return {
            "user": user,
            "time": f"2026-01-02 11:{minute:02d}",
            "city": "Chennai",
            "success": True,
        }

    first = post_csv(client, HEAD + ROW).json()
    for i in range(3):  # three live requests, four records
        items = [live("ana", 2 * i)] + ([live("bo", 2 * i + 1)] if i == 0 else [])
        r = client.post("/api/events", content=json.dumps(items), headers=JSON)
        assert r.status_code == 201, r.text
    second = post_csv(
        client, HEAD + "lee,2026-01-03 10:00,Chennai,true\n", file_name="b.csv"
    ).json()
    listing = client.get("/api/imports").json()
    assert [i["id"] for i in listing["items"]] == [second["id"], first["id"]]
    assert {i["kind"] for i in listing["items"]} == {"file"}
    assert listing["total"] == 2
    assert listing["live"] == {"requests": 3, "records": 4}
    page = client.get("/api/imports", params={"limit": 1, "offset": 1}).json()
    assert [i["id"] for i in page["items"]] == [first["id"]] and page["total"] == 2
