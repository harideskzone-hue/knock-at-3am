"""Phase 2 B4/B5 storage: same transaction, extensions, merges, late notes, audit, catch-up,
current view. Tests 5, 6, 7 and 10 (storage level)."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from server import alerts_store
from server.alerts_store import catch_up
from server.alerts_view import current_view
from server.db import audit
from server.db.connection import Role, connect
from server.ingest import Ingestor, RulesFailed
from tests.alert_helpers import counts, iso, live, q, seeded_db, state

T0 = 1_767_330_000_000  # 2026-01-02 10:30 IST, daytime
MIN = 60_000
HEAD = "user,time,city,success\n"


@pytest.fixture
def db(db_path: Path) -> Path:
    return seeded_db(db_path)


@pytest.fixture
def ing(db: Path) -> Ingestor:
    return Ingestor(db, clock=lambda: 1_800_000_000_000)


def view(db: Path) -> list[tuple[str, str, tuple[str, ...], str]]:
    """The current view, independent of record ids: rule, user, records' order keys, reason."""
    conn = connect(db, Role.CORE)
    try:
        out = []
        for a in current_view(conn, "Asia/Kolkata"):
            keys = tuple(
                sorted(
                    r[0]
                    for r in conn.execute(
                        "SELECT order_key FROM event WHERE id IN (SELECT value FROM json_each(?))",
                        (json.dumps(list(a.record_ids)),),
                    )
                )
            )
            out.append((a.rule, a.user_key, keys, a.reason))
        return sorted(out)
    finally:
        conn.close()


def burst(
    user: str = "ravi", start: int = T0, n: int = 5, step: int = MIN
) -> list[dict[str, object]]:
    return [live(user, start + i * step, "Chennai", False) for i in range(n)]


# ---- same transaction --------------------------------------------------------------------------
def test_a_record_and_the_alert_it_causes_commit_together(ing: Ingestor, db: Path) -> None:
    out = ing.store_live(burst())
    assert counts(db)["alert"] == 1 and out.alerts == [q(db, "SELECT id FROM alert")[0][0]]
    (a,) = q(db, "SELECT * FROM alert")
    assert a["rule"] == "BURST" and a["user_key"] == "ravi"
    assert a["reason"] == "5 failed logins in 4 minutes from Chennai"
    params = json.loads(a["params_json"])
    assert params["window_ms"] == 600_000 and params["min_failures"] == 5
    assert a["rule_version"] == params["rule_version"] == "rules-1"
    assert [r["role"] for r in q(db, "SELECT role FROM alert_event ORDER BY seq")] == [
        "trigger"
    ] * 5
    actions = [r[0] for r in q(db, "SELECT action FROM audit_log ORDER BY id")]
    assert actions == ["alert_created", "live_event"]
    conn = connect(db, Role.CORE)
    try:
        assert audit.verify(conn) is None
    finally:
        conn.close()


def test_rules_that_fail_store_nothing_and_tell_the_caller(
    ing: Ingestor, db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test 7: the rule engine broken on purpose."""
    before = state(db)

    def broken(*_a: object, **_k: object) -> None:
        raise RuntimeError("rule engine broken on purpose")

    monkeypatch.setattr(alerts_store, "evaluate", broken)
    with pytest.raises(RulesFailed, match="nothing was stored"):
        ing.store_live(burst())
    with pytest.raises(RulesFailed):
        ing.import_csv((HEAD + "a,2026-01-02 10:00,Chennai,true\n").encode(), "x.csv")
    assert state(db) == before


# ---- growing, merging, late records (test 6) --------------------------------------------------
def test_growing_a_burst_adds_alert_event_rows_and_never_changes_the_alert(
    ing: Ingestor, db: Path
) -> None:
    ing.store_live(burst())
    alert_before = q(db, "SELECT * FROM alert")
    ing.store_live([live("ravi", T0 + 6 * MIN, "Chennai", False)])
    assert [tuple(r) for r in q(db, "SELECT * FROM alert")] == [tuple(r) for r in alert_before]
    roles = [r[0] for r in q(db, "SELECT role FROM alert_event ORDER BY seq")]
    assert roles == ["trigger"] * 5 + ["extension"]
    assert counts(db)["alert_note"] == 0  # on time, not late
    assert "alert_extended" in [r[0] for r in q(db, "SELECT action FROM audit_log")]


def test_a_late_record_completes_a_burst(ing: Ingestor, db: Path) -> None:
    ing.store_live([live("ravi", T0 + i * MIN, "Chennai", False) for i in (1, 2, 3, 4)])
    assert counts(db)["alert"] == 0
    ing.store_live([live("ravi", T0, "Chennai", False)])  # earlier than what is stored: late
    (a,) = q(db, "SELECT * FROM alert")
    assert a["rule"] == "BURST"
    (note,) = q(db, "SELECT * FROM alert_note")
    assert note["kind"] == "late_record" and note["alert_id"] == a["id"]


def test_a_late_record_joins_two_bursts(ing: Ingestor, db: Path) -> None:
    ing.store_live(burst(start=T0))  # 10:30 to 10:34
    ing.store_live(burst(start=T0 + 16 * MIN))  # 10:46 to 10:50
    assert counts(db)["alert"] == 2
    ing.store_live([live("ravi", T0 + 10 * MIN, "Chennai", False)])  # 10:40, late
    assert counts(db)["alert"] == 2  # both stay
    notes = q(db, "SELECT alert_id, kind, detail FROM alert_note ORDER BY id")
    merged = [n for n in notes if n["kind"] == "merged_with"]
    assert sorted(n["alert_id"] for n in merged) == [1, 2]
    assert all(json.loads(n["detail"])["alerts"] == [1, 2] for n in merged)
    assert any(n["kind"] == "late_record" for n in notes)
    conn = connect(db, Role.CORE)
    try:
        (joined,) = current_view(conn, "Asia/Kolkata")
    finally:
        conn.close()
    assert joined.alert_ids == (1, 2) and len(joined.record_ids) == 11
    assert joined.reason == "11 failed logins in 20 minutes from Chennai"
    assert joined.original_reasons == (
        "5 failed logins in 4 minutes from Chennai",
        "5 failed logins in 4 minutes from Chennai",
    )
    # storing more of the same does not add the merge note again
    ing.store_live([live("ravi", T0 + 11 * MIN, "Chennai", False)])
    assert len(q(db, "SELECT * FROM alert_note WHERE kind='merged_with'")) == 2


def test_a_late_record_makes_a_city_pair(ing: Ingestor, db: Path) -> None:
    ing.store_live([live("priya", T0, "Chennai", True)])
    ing.store_live([live("priya", T0 + 5 * 3_600_000, "Chennai", True)])
    assert counts(db)["alert"] == 0
    ing.store_live([live("priya", T0 + 40 * MIN, "Bengaluru", True)])  # late: a later one exists
    (a,) = q(db, "SELECT * FROM alert")
    assert a["rule"] == "TWO_CITY"
    assert "Chennai (1 succeeded)" in a["reason"] and "Bengaluru (1 succeeded)" in a["reason"]
    assert [n["kind"] for n in q(db, "SELECT kind FROM alert_note")] == ["late_record"]


def test_two_city_reason_says_which_succeeded(ing: Ingestor, db: Path) -> None:
    ing.store_live(
        [live("priya", T0, "Chennai", True), live("priya", T0 + MIN, "Bengaluru", False)]
    )
    (a,) = q(db, "SELECT reason FROM alert")
    assert "Chennai (1 succeeded)" in a[0] and "Bengaluru (1 failed)" in a[0]


def test_unknown_city_is_counted_as_distance_not_checked(ing: Ingestor, db: Path) -> None:
    ing.store_live([live("priya", T0, "Chennai", True), live("priya", T0 + MIN, "Atlantis", True)])
    assert counts(db)["alert"] == 0
    conn = connect(db, Role.CORE)
    try:
        assert alerts_store.distance_not_checked(conn) == 1
    finally:
        conn.close()


# ---- catch-up of records stored before this phase ----------------------------------------------
def store_without_rules(db: Path, rows: list[tuple[str, int, str, bool]]) -> None:
    """Records as a Phase 1 database holds them: no alerts and no rule coverage."""
    from engine.ordering import OrderKey

    conn = connect(db, Role.CORE)
    try:
        conn.execute("BEGIN")
        conn.execute(
            "INSERT INTO import_batch(file_name, sha256, rows_ok, rows_bad, imported_at)"
            " VALUES ('old.csv', 'old', ?, 0, 0)",
            (len(rows),),
        )
        for i, (user, ts, city, ok) in enumerate(rows):
            pid = conn.execute("SELECT id FROM place WHERE city=?", (city,)).fetchone()
            conn.execute(
                "INSERT INTO event(batch_id, line_no, raw_text, order_key, user_key, user_name,"
                " ts_utc, received_at, city_raw, place_id, success) VALUES (1,?,?,?,?,?,?,0,?,?,?)",
                (
                    i + 2,
                    "x",
                    OrderKey(ts, user, city, ok, i).encode(),
                    user,
                    user,
                    ts,
                    city,
                    pid[0] if pid else None,
                    int(ok),
                ),
            )
        conn.execute("COMMIT")
    finally:
        conn.close()


def test_catch_up_checks_old_records_once(db: Path) -> None:
    store_without_rules(db, [("ravi", T0 + i * MIN, "Chennai", False) for i in range(5)])
    conn = connect(db, Role.CORE)
    try:
        first = catch_up(conn, tz="Asia/Kolkata", now=1)
        assert first.records_checked == 5 and first.created == 1
        after_once = state(db)
        second = catch_up(conn, tz="Asia/Kolkata", now=2)
        assert (second.records_checked, second.created) == (0, 0)
    finally:
        conn.close()
    assert state(db) == after_once  # running it twice adds nothing
    cover = q(db, "SELECT rule_version, from_event_id, to_event_id FROM rule_coverage")
    assert [tuple(r) for r in cover] == [("rules-1", 1, 5)]


def test_new_records_are_covered_as_they_are_stored(ing: Ingestor, db: Path) -> None:
    ing.store_live(burst())
    ing.import_csv((HEAD + "a,2026-01-02 10:00,Chennai,true\n").encode(), "x.csv")
    conn = connect(db, Role.CORE)
    try:
        assert catch_up(conn, tz="Asia/Kolkata", now=3).records_checked == 0
    finally:
        conn.close()


# ---- test 5: order does not matter --------------------------------------------------------------
CITIES = ["Chennai", "Bengaluru", "New Delhi", "Noida", "Mumbai", "Atlantis"]


def random_records(seed: int) -> list[tuple[str, int, str, bool]]:
    rng = random.Random(seed)  # noqa: S311 - test data
    out = []
    for u in ("ravi", "priya", "kumar"):
        t = T0 - 9 * 3_600_000 + rng.randrange(3_600_000)  # around 01:30 IST, so NIGHT happens
        for _ in range(40):
            t += rng.choice([0, 1, 30_000, 60_000, 150_000, 600_000, 600_001, 1_800_000, 3_600_000])
            out.append((u, t, rng.choice(CITIES), rng.random() < 0.4))
    return out


def as_csv(recs: list[tuple[str, int, str, bool]]) -> bytes:
    return (
        HEAD + "".join(f"{u},{iso(t)},{c},{'true' if ok else 'false'}\n" for u, t, c, ok in recs)
    ).encode()


def test_5_at_once_one_by_one_and_shuffled_give_the_same_current_view(tmp_path: Path) -> None:
    from tests.db_helpers import new_db

    recs = random_records(5)
    views = []
    for how in ("at_once", "one_by_one", "shuffled", "two_halves"):
        d = seeded_db(new_db(tmp_path, f"{how}.db"))
        ing = Ingestor(d, clock=lambda: 1_800_000_000_000)
        if how == "at_once":
            ing.import_csv(as_csv(recs), "all.csv", overlap="keep_all")
        elif how == "two_halves":
            half = len(recs) // 2
            ing.import_csv(as_csv(recs[half:]), "b.csv", overlap="keep_all")
            ing.import_csv(as_csv(recs[:half]), "a.csv", overlap="keep_all")
        else:
            order = list(recs)
            if how == "shuffled":
                random.Random(99).shuffle(order)  # noqa: S311 - test data
            for u, t, c, ok in order:
                ing.store_live([live(u, t, c, ok)])
        views.append(view(d))
    rules = {v[0] for v in views[0]}
    assert rules == {"BURST", "TWO_CITY", "NIGHT"}, rules  # not an empty comparison
    assert views[1] == views[0] and views[2] == views[0] and views[3] == views[0]
