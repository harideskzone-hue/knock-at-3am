"""Phase 3 A2 b/c, A3, A4: bounded reads, clock problems and lateness, forged alerts."""

from __future__ import annotations

from pathlib import Path

import pytest

from server.alerts_store import RulesInconsistent
from server.db.connection import Role, connect
from server.ingest import Ingestor, RulesFailed
from tests.alert_helpers import live, q, seeded_db, state

T0 = 1_767_330_000_000  # 2026-01-02 10:30 IST
MIN = 60_000
HOUR = 3_600_000
NOW = 1_800_000_000_000  # 2027-01-15


@pytest.fixture
def db(db_path: Path) -> Path:
    return seeded_db(db_path)


@pytest.fixture
def ing(db: Path) -> Ingestor:
    return Ingestor(db, clock=lambda: NOW)


# ---- A2 b: a live write reads only the new record's island ------------------------------------
def test_a_live_write_evaluates_only_its_island(ing: Ingestor) -> None:
    ing.store_live([live("ravi", T0 + i * MIN, "Chennai", True) for i in range(300)])
    later = T0 + 300 * MIN + HOUR + 1  # more than an hour after the last: a new island
    ing.store_live([live("ravi", later + i * MIN, "Chennai", True) for i in range(20)])
    out = ing.store_live([live("ravi", later + 20 * MIN, "Chennai", False)])
    assert out.records_evaluated == 21  # the 20 of its island and itself, not all 321


def test_a_record_that_joins_two_islands_evaluates_both(ing: Ingestor) -> None:
    ing.store_live([live("ravi", T0 + i * MIN, "Chennai", True) for i in range(10)])
    second = T0 + 9 * MIN + 2 * HOUR
    ing.store_live([live("ravi", second + i * MIN, "Chennai", True) for i in range(10)])
    out = ing.store_live([live("ravi", T0 + 9 * MIN + HOUR, "Chennai", True)])
    assert out.records_evaluated == 21


def test_an_island_edge_of_exactly_an_hour_still_joins(ing: Ingestor) -> None:
    ing.store_live([live("ravi", T0, "Chennai", True)])
    out = ing.store_live([live("ravi", T0 + HOUR, "Mumbai", True)])
    assert out.records_evaluated == 2
    assert [r[0] for r in q(ing.db_path, "SELECT rule FROM alert")] == ["TWO_CITY"]


def test_a_record_in_two_city_pairs_extends_both_alerts(ing: Ingestor, db: Path) -> None:
    ing.store_live([live("ravi", T0, "Chennai", True), live("ravi", T0 + MIN, "Mumbai", True)])
    ing.store_live([live("ravi", T0 + 2 * MIN, "New Delhi", True)])
    ing.store_live([live("ravi", T0 + 3 * MIN, "Chennai", False)])
    pairs = q(
        db,
        "SELECT a.id, count(*) FROM alert a JOIN alert_event ae ON ae.alert_id = a.id"
        " WHERE a.rule = 'TWO_CITY' GROUP BY a.id ORDER BY a.id",
    )
    # Chennai-Mumbai, Chennai-New Delhi, Mumbai-New Delhi; the last Chennai record joins two
    assert [tuple(r) for r in pairs] == [(1, 3), (2, 3), (3, 2)]


# ---- A3: a clock-problem record never makes another record late -------------------------------
def test_a_future_login_does_not_make_normal_logins_late(ing: Ingestor, db: Path) -> None:
    ing.store_live([live("ravi", 4_070_908_800_000, "Chennai", True)])  # 2099-01-01
    ing.store_live([live("ravi", T0 + i * MIN, "Chennai", False) for i in range(5)])
    assert q(db, "SELECT count(*) FROM alert WHERE rule = 'BURST'")[0][0] == 1
    assert q(db, "SELECT count(*) FROM alert_note WHERE kind = 'late_record'")[0][0] == 0


def test_a_normal_earlier_record_is_still_late(ing: Ingestor, db: Path) -> None:
    ing.store_live([live("ravi", 4_070_908_800_000, "Chennai", True)])
    ing.store_live([live("ravi", T0 + 10 * MIN, "Chennai", True)])
    ing.store_live([live("ravi", T0 + i * MIN, "Chennai", False) for i in range(5)])
    assert q(db, "SELECT count(*) FROM alert_note WHERE kind = 'late_record'")[0][0] == 1


# ---- A4: a forged stored alert is caught, nothing is stored ------------------------------------
def test_a_forged_alert_stops_the_write_and_changes_nothing(ing: Ingestor, db: Path) -> None:
    ing.store_live([live("ravi", T0 + i * MIN, "Chennai", True) for i in range(3)])
    conn = connect(db, Role.CORE)
    try:
        # A BURST alert over successful logins: no rule could ever have found it.
        conn.execute(
            "INSERT INTO alert(alert_key, rule, user_key, trigger_event_id, fired_ts, created_at,"
            " reason, params_json, rule_version) VALUES ('forged','BURST','ravi',2,?,?,"
            "'forged','{}','rules-1')",
            (T0 + MIN, NOW),
        )
        conn.execute(
            "INSERT INTO alert_event(alert_id, seq, event_id, role, added_at)"
            " VALUES (1, 0, 1, 'trigger', ?), (1, 1, 2, 'trigger', ?)",
            (NOW, NOW),
        )
        conn.commit()
    finally:
        conn.close()
    before = state(db)
    with pytest.raises(RulesFailed) as err:
        ing.store_live([live("ravi", T0 + 3 * MIN, "Chennai", False)])
    assert "RulesInconsistent" in str(err.value)
    assert "stored alert #1" in str(err.value)
    assert "nothing was stored" in str(err.value)
    assert isinstance(err.value.__cause__, RulesInconsistent)
    assert state(db) == before


def test_new_records_of_one_island_evaluate_it_once(ing: Ingestor) -> None:
    out = ing.store_live([live("ravi", T0 + i * MIN, "Chennai", False) for i in range(10)])
    assert out.records_evaluated == 10
    assert out.alerts == [1]
