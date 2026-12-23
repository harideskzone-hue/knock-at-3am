"""Phase 8 Judge Challenge: every template, the main records untouched, hostile names, each run
under 2 s, and on 200 random scenarios the "Three rules alone" column equals the slow checker."""

from __future__ import annotations

import random
import time
from collections import Counter
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from engine.events import make_user_key
from engine.scenario import Scenario, rows
from server.app import create_app
from server.challenge import run_challenge
from server.db.connection import Role, connect
from tests.reference import slow_rules
from tests.rules_helpers import seed_places

REPO = Path(__file__).resolve().parents[2]
BASE = "http://127.0.0.1"
CSV = {"X-VIZHI-Request": "1", "Content-Type": "text/csv"}
JSON = {"X-VIZHI-Request": "1"}
TZ = "Asia/Kolkata"


@pytest.fixture(scope="module")
def sample() -> Iterator[tuple[TestClient, Path]]:
    import tempfile

    from server.main import prepare_database

    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "main.db"
        prepare_database(db)
        with TestClient(create_app(db), base_url=BASE) as c:
            body = (REPO / "samples" / "sample_logins.csv").read_bytes()
            r = c.post("/api/imports", params={"file_name": "s.csv"}, content=body, headers=CSV)
            assert r.status_code == 200, r.text
            yield c, db


def state(db: Path) -> tuple[object, ...]:
    conn = connect(db, Role.CORE, create=False)
    try:
        counts = tuple(
            conn.execute(f"SELECT count(*), coalesce(max(rowid), 0) FROM {t}").fetchone()[:]  # noqa: S608
            for t in ("event", "alert", "alert_event", "import_batch", "rejected_row", "audit_log")
        )
        head = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
        return (counts, tuple(head) if head else None)
    finally:
        conn.close()


def template(c: TestClient, key: str) -> dict[str, Any]:
    t = {t["key"]: t for t in c.get("/api/challenge/templates").json()}
    found: dict[str, Any] = t[key]
    return found


def run(c: TestClient, body: dict[str, Any]) -> dict[str, Any]:
    r = c.post("/api/challenge", json=body, headers=JSON)
    assert r.status_code == 200, r.text
    out: dict[str, Any] = r.json()
    return out


def test_the_templates_are_the_four_of_the_blueprint(sample: tuple[TestClient, Path]) -> None:
    c, _ = sample
    got = c.get("/api/challenge/templates").json()
    assert [t["title"] for t in got] == [
        "Takeover", "Slow thief", "Many accounts", "Honest business trip",
    ]  # fmt: skip
    assert [t["honest"] for t in got] == [False, False, False, True]


def test_takeover_is_caught_by_the_three_rules(sample: tuple[TestClient, Path]) -> None:
    c, _ = sample
    o = run(c, template(c, "takeover")["scenario"])
    assert o["rules"]["caught"] and o["vizhi"]["caught"]
    assert sorted((r["rule"], r["level"]) for r in o["rules"]["raised"]) == [
        ("BURST", "High"), ("TWO_CITY", "High"),
    ]  # fmt: skip
    assert o["changes"] == [] and o["change_runs"] == 0
    assert len(o["lines"]) == 14 + 1 + 6 + 1 and o["rejected"] == []
    assert o["took_ms"] < 2000


def test_the_slow_thief_is_quiet_for_the_rules_and_caught_by_vizhi(
    sample: tuple[TestClient, Path],
) -> None:
    c, _ = sample
    o = run(c, template(c, "slow-thief")["scenario"])
    assert not o["rules"]["caught"] and o["vizhi"]["caught"]
    assert [r["rule"] for r in o["vizhi"]["raised"]] == ["new-country-1"]
    assert o["vizhi"]["raised"][0]["text"].startswith(
        "vikram: first successful login from Romania (Bucharest). 15 earlier logins"
    )
    assert o["took_ms"] < 2000


def test_many_accounts_is_quiet_for_the_rules_and_a_suspected_link_for_vizhi(
    sample: tuple[TestClient, Path],
) -> None:
    c, _ = sample
    o = run(c, template(c, "many-accounts")["scenario"])
    assert not o["rules"]["caught"] and o["rules"]["raised"] == []
    assert o["vizhi"]["caught"]
    (link,) = o["vizhi"]["raised"]
    assert link["kind"] == "link" and link["rule"] == "suspected-link"
    assert link["text"].startswith("Suspected shared source: 4 accounts (")
    assert "failed logins from Lagos" in link["text"] and "not proof" in link["text"]
    assert link["records"] == 12  # three failed tries on each of four accounts
    assert o["changes"] == [] and o["change_runs"] == 0  # Vizhi caught it: no search
    assert o["took_ms"] < 2000


def test_the_change_search_counts_a_suspected_link(sample: tuple[TestClient, Path]) -> None:
    from server.challenge import Outcome, Raised, _by

    c, _ = sample
    s = {**template(c, "many-accounts")["scenario"], "accounts": 2}
    o = run(c, s)
    assert not o["vizhi"]["caught"]  # two accounts are not enough for a link
    assert o["vizhi"]["raised"] == [] and o["change_runs"] > 0
    changes = {x["setting"]: x for x in o["changes"]}
    assert changes["failed_tries"]["caught_by"] == ["burst of failed logins"]
    link = Raised("link", "suspected-link", None, "a, b, c", "Suspected ...", (), "", 0, 0, 9)
    found = Outcome([], [], [], [], links=[link])
    assert found.vizhi_caught and not found.rules_caught  # what the search asks of every run
    assert _by(found) == ["suspected shared source"]


def test_a_notice_says_when_a_required_alert_holds_its_login(
    sample: tuple[TestClient, Path],
) -> None:
    c, _ = sample
    o = run(c, template(c, "takeover")["scenario"])
    notices = [r for r in o["vizhi"]["raised"] if r["kind"] == "notice"]
    assert notices and all("Also in a required alert." in n["text"] for n in notices)
    assert all("No required rule caught this" not in n["text"] for n in notices)
    quiet = run(c, template(c, "slow-thief")["scenario"])
    (n,) = quiet["vizhi"]["raised"]
    assert "No required rule caught this." in n["text"]


def test_reasons_use_the_plain_words_of_the_alert_page(sample: tuple[TestClient, Path]) -> None:
    c, _ = sample
    o = run(c, template(c, "takeover")["scenario"])
    reasons = [x for r in o["vizhi"]["raised"] for x in r["reasons"]]
    assert reasons, "takeover has two alerts with reasons"
    assert not any("Also part of" in x or "TWO_CITY" in x or "BURST" in x or "NIGHT" in x
                   for x in reasons)  # fmt: skip
    assert "Also found by another rule: logins from two far-apart cities" in reasons
    assert "Also found by another rule: a burst of failed logins" in reasons


def test_the_honest_trip_is_flagged_and_the_api_says_it_is_a_template_of_an_honest_trip(
    sample: tuple[TestClient, Path],
) -> None:
    c, _ = sample
    t = template(c, "honest-trip")
    o = run(c, t["scenario"])
    assert t["honest"] is True
    assert not o["rules"]["caught"] and o["vizhi"]["caught"]
    assert [r["rule"] for r in o["vizhi"]["raised"]] == ["new-country-1"]


def test_none_found_is_said_when_no_single_change_is_caught(
    sample: tuple[TestClient, Path],
) -> None:
    c, _ = sample
    s = {"person": "quiet", "home_city": "Chennai", "other_city": "Madurai",
         "start": "2026-12-20 10:00", "gap_minutes": 300, "failed_tries": 0,
         "history_days": 0, "accounts": 1}  # fmt: skip
    o = run(c, s)
    assert not o["vizhi"]["caught"]
    # Madurai is 400 km from Chennai: a gap under 60 minutes is caught by two far-apart cities
    assert {x["setting"] for x in o["changes"]} >= {"gap_minutes", "start", "failed_tries"}
    s2 = {**s, "other_city": "Chennai"}  # the same city: only more failures or the night help
    o2 = run(c, s2)
    assert "gap_minutes" not in {x["setting"] for x in o2["changes"]}


def test_the_main_records_never_change(sample: tuple[TestClient, Path]) -> None:
    c, db = sample
    before = state(db)
    overview = c.get("/api/overview").json()
    for t in c.get("/api/challenge/templates").json():
        run(c, t["scenario"])
    assert state(db) == before
    after = c.get("/api/overview").json()
    assert after["records"] == overview["records"] == 5658
    assert after["alerts"]["total"] == 248
    assert not list(db.parent.glob(".challenge-*")), "the temporary copies were left behind"


def test_hostile_names_and_bad_input(sample: tuple[TestClient, Path]) -> None:
    c, db = sample
    name = '<img src=x onerror=alert(1)>,"=cmd"'
    s = {**template(c, "takeover")["scenario"], "person": name}
    o = run(c, s)
    assert {r["user_name"] for r in o["rules"]["raised"]} == {name}
    assert o["lines"][0]["user_name"] == name
    bad_inputs: list[dict[str, object]] = [
        {"failed_tries": 21}, {"gap_minutes": -1}, {"accounts": 6}, {"person": ""},
        {"start": "2026-13-40 10:00"}, {"start": "9999-01-01 10:00"},
    ]  # fmt: skip
    for bad in bad_inputs:
        r = c.post("/api/challenge", json={**s, **bad}, headers=JSON)
        assert r.status_code == 422, (bad, r.status_code)
    assert c.post("/api/challenge", json=s).status_code == 403  # guarded like every POST


# ---- 200 random scenarios against the slow checker --------------------------------------------
CITIES = ["Chennai", "Madurai", "Mumbai", "Bengaluru", "Istanbul", "Minsk", "Singapore",
          "Bucharest", "Lagos", "Atlantis"]  # fmt: skip


def random_scenario(rng: random.Random, n: int) -> Scenario:
    person = rng.choice(["priya", "suresh", "arun", f"r{n}", f"r{n}"])
    hour = rng.randint(5, 21) if rng.random() < 0.7 else rng.randint(0, 23)
    return Scenario(
        person, rng.choice(CITIES), rng.choice(CITIES),
        f"2026-12-{rng.randint(1, 22):02d} {hour:02d}:{rng.choice([0, 15, 59]):02d}",
        rng.choice([0, 1, 5, 30, 59, 60, 61, 120, 240, 600]),
        rng.choice([0, 0, 1, 2, 3, 4, 5, 6, 8]),
        accounts=rng.randint(1, 3), history_days=rng.choice([0, 3, 14]),
        ends_with_success=rng.random() < 0.8,
    )  # fmt: skip


def slow_expected(db: Path, s: Scenario) -> Counter[tuple[object, ...]]:
    places = seed_places()
    city_id = {v[0].lower(): k for k, v in places.items()}
    users = {make_user_key(r.user) for r in rows(s)}
    conn = connect(db, Role.CORE, create=False)
    try:
        stored = [
            slow_rules.Rec(r[0], r[1], r[2], r[3], bool(r[4]))
            for r in conn.execute("SELECT id, user_key, ts_utc, place_id, success FROM event")
            if r[1] in users
        ]
        have = {(r.user_key, r.ts_utc, r.place_id, r.success) for r in stored}
    finally:
        conn.close()
    new: list[slow_rules.Rec] = []
    for i, r in enumerate(rows(s), start=10_000_000):
        ts = int(datetime.strptime(r.time, "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo(TZ))
                 .timestamp() * 1000)  # fmt: skip
        rec = slow_rules.Rec(i, make_user_key(r.user), ts, city_id.get(r.city.lower()), r.success)
        key = (rec.user_key, rec.ts_utc, rec.place_id, rec.success)
        if key not in have:  # the import skips a row already stored
            have.add(key)
            new.append(rec)
    new_ids = {r.id for r in new}
    events = {r.id: r for r in [*stored, *new]}
    out: Counter[tuple[object, ...]] = Counter()
    for f in slow_rules.all_rules(events.values(), places, TZ):
        if new_ids.isdisjoint(f.record_ids):
            continue
        times = [events[i].ts_utc for i in f.record_ids]
        out[(f.rule, f.user_key, min(times), max(times), len(f.record_ids))] += 1
    return out


def test_200_random_scenarios_equal_the_slow_checker(
    sample: tuple[TestClient, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    _, db = sample
    rng = random.Random(20261223)  # noqa: S311 - test data
    caught = quiet = 0
    worst = 0.0
    for n in range(200):
        s = random_scenario(rng, n)
        want = slow_expected(db, s)
        start = time.perf_counter()
        o = run_challenge(db, s, TZ, look_for_changes=False)
        worst = max(worst, time.perf_counter() - start)
        got = Counter((r.rule, r.user_key, r.first_ts, r.last_ts, r.records) for r in o.rules)
        assert got == want, (n, s)
        caught += bool(got)
        quiet += not got
    with capsys.disabled():
        print(f"\nchallenge: 200 random scenarios, {caught} caught by the rules, {quiet} quiet, "
              f"slowest run {worst * 1000:.0f} ms")  # fmt: skip
    assert caught >= 40 and quiet >= 40
    assert worst < 2.0
