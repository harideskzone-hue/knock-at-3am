"""Phase 3 Part B: the rule-based order "order-1", every boundary, for the engine AND the slow
version. Plus the engine's reasons, which the slow version does not produce."""

from __future__ import annotations

import math

import pytest

from tests.order_helpers import CHECKERS, engine_inputs
from tests.reference.slow_order import ViewAlert
from tests.reference.slow_rules import Rec, km_between
from tests.rules_helpers import equator_place

MIN = 60_000
HOUR = 3_600_000
PLACES = {
    1: ("Chennai", 13.0827, 80.2707),
    2: ("Amsterdam", 52.3676, 4.9041),
    3: ("Bengaluru", 12.9716, 77.5946),
    8: ("Origin", 0.0, 0.0),
    9: equator_place(500.0),
}
BOTH = pytest.mark.parametrize("check", sorted(CHECKERS))


def fails(user: str, first: int, t: int, n: int = 5, place: int = 1) -> dict[int, Rec]:
    return {first + i: Rec(first + i, user, t + i * MIN, place, False) for i in range(n)}


def burst(alert_id: int = 1, user: str = "ravi", first: int = 1, n: int = 5) -> ViewAlert:
    return ViewAlert(alert_id, "BURST", user, None, frozenset(range(first, first + n)))


def level_of(check: str, alerts: list[ViewAlert], ev: dict[int, Rec], alert_id: int = 1) -> str:
    return next(s[1] for s in CHECKERS[check](alerts, ev, PLACES) if s[0] == alert_id)


# ---- GUESSED ---------------------------------------------------------------------------------
@BOTH
@pytest.mark.parametrize(
    ("at", "place", "level"),
    [
        (4 * MIN - 1, 1, "Medium"),  # 1 ms before the 5th failure
        (4 * MIN, 1, "High"),  # at the 5th failure
        (4 * MIN + HOUR, 1, "High"),  # 60 minutes after the last failure
        (4 * MIN + HOUR + 1, 1, "Medium"),  # 1 ms more
        (10 * MIN, 3, "Medium"),  # another city
        (10 * MIN, None, "Medium"),  # an unknown city is never "the same known city"
    ],
)
def test_guessed_window_and_city(check: str, at: int, place: int | None, level: str) -> None:
    ev = fails("ravi", 1, 0)
    ev[50] = Rec(50, "ravi", at, place, True)
    assert level_of(check, [burst()], ev) == level


@BOTH
def test_the_5th_failure_counts_from_the_5th_not_the_first_of_a_long_burst(check: str) -> None:
    ev = fails("ravi", 1, 0, n=8)
    ev[50] = Rec(50, "ravi", 3 * MIN, 1, True)  # inside the burst, before its 5th failure
    assert level_of(check, [burst(n=8)], ev) == "Medium"
    ev[50] = Rec(50, "ravi", 5 * MIN, 1, True)  # after the 5th, before the 8th
    assert level_of(check, [burst(n=8)], ev) == "High"


@BOTH
def test_another_users_success_never_counts(check: str) -> None:
    ev = fails("ravi", 1, 0)
    ev[50] = Rec(50, "anu", 6 * MIN, 1, True)
    assert level_of(check, [burst()], ev) == "Medium"


@BOTH
def test_a_city_of_any_failure_in_the_burst_counts(check: str) -> None:
    ev = fails("ravi", 1, 0)
    ev[1] = Rec(1, "ravi", 0, 3, False)  # the first failure was from Bengaluru
    ev[50] = Rec(50, "ravi", 6 * MIN, 3, True)
    assert level_of(check, [burst()], ev) == "High"


# ---- TOO_FAST --------------------------------------------------------------------------------
def pair_alert(a: Rec, b: Rec) -> tuple[list[ViewAlert], dict[int, Rec]]:
    assert a.place_id is not None and b.place_id is not None
    pair = frozenset({a.place_id, b.place_id})
    return [ViewAlert(1, "TWO_CITY", "u", pair, frozenset({a.id, b.id}))], {a.id: a, b.id: b}


EDGE_KM = km_between(PLACES[8][1:], PLACES[9][1:])
AT_1000 = math.ceil(EDGE_KM * 3600) - 1  # the longest gap (ms) still over 1,000 km/h


@BOTH
@pytest.mark.parametrize(
    ("gap", "ok_a", "ok_b", "level"),
    [
        (AT_1000, True, True, "High"),  # just over 1,000 km/h
        (AT_1000 + 1, True, True, "Medium"),  # 1,000 km/h or less
        (1_800_000, True, True, "Medium"),  # 500 km in 30 minutes: exactly 1,000 km/h
        (AT_1000, True, False, "Medium"),  # one failed: not two successful logins
        (0, True, True, "High"),  # same millisecond: the gap used is 1 second
    ],
)
def test_too_fast_speed_bound(check: str, gap: int, ok_a: bool, ok_b: bool, level: str) -> None:
    assert EDGE_KM / (AT_1000 / HOUR) > 1000 >= EDGE_KM / ((AT_1000 + 1) / HOUR)
    assert EDGE_KM == 500.0
    alerts, ev = pair_alert(Rec(1, "u", 0, 8, ok_a), Rec(2, "u", gap, 9, ok_b))
    assert level_of(check, alerts, ev) == level


@BOTH
@pytest.mark.parametrize(("gap", "level"), [(HOUR, "High"), (HOUR + 1, "Medium")])
def test_too_fast_at_most_an_hour(check: str, gap: int, level: str) -> None:
    # Chennai-Amsterdam is ~7,800 km: too fast at any gap up to an hour.
    a, b = Rec(1, "u", 0, 1, True), Rec(2, "u", gap, 2, True)
    mid = Rec(3, "u", gap // 2, 2, False)  # keeps the group joined when the gap is over an hour
    alerts = [ViewAlert(1, "TWO_CITY", "u", frozenset({1, 2}), frozenset({1, 2, 3}))]
    assert level_of(check, alerts, {1: a, 2: b, 3: mid}) == level


# ---- TWO_RULES, REPEATS, NIGHT -----------------------------------------------------------------
@BOTH
def test_night_is_medium_only_with_two_rules(check: str) -> None:
    ev = fails("ravi", 1, 0)
    ev[50] = Rec(50, "ravi", 6 * MIN, 1, True)  # makes the burst GUESSED
    ev[60] = Rec(60, "anu", 0, 1, True)
    ev[70] = Rec(70, "mani", 0, 1, True)
    ev[71] = Rec(71, "mani", MIN, 2, False)
    alerts = [
        burst(),
        ViewAlert(2, "NIGHT", "ravi", None, frozenset({50})),
        ViewAlert(3, "NIGHT", "anu", None, frozenset({60})),
        ViewAlert(4, "NIGHT", "mani", None, frozenset({70})),
        ViewAlert(5, "TWO_CITY", "mani", frozenset({1, 2}), frozenset({70, 71})),
    ]
    got = {s[0]: s for s in CHECKERS[check](alerts, ev, PLACES)}
    assert got[1][1] == "High"
    assert (got[2][1], got[2][4]) == ("Medium", True)  # the login that made a burst GUESSED
    assert (got[3][1], got[3][4]) == ("Low", False)
    assert (got[4][1], got[4][4]) == ("Medium", True)  # shares a record with a TWO_CITY alert
    assert got[5][4] is True


@BOTH
def test_repeats_count_same_user_rule_and_pair_and_never_change_the_level(check: str) -> None:
    ev: dict[int, Rec] = {}
    alerts = []
    for k in range(7):
        ev.update(fails("vignesh", 100 * k + 1, k * 3 * HOUR))
        alerts.append(burst(k + 1, "vignesh", 100 * k + 1))
    ev[999] = Rec(999, "vignesh", 4 * MIN + 3 * HOUR * 6, 1, True)  # the newest burst: GUESSED
    got = CHECKERS[check](alerts, ev, PLACES)
    assert got[0][:2] == (7, "High")
    assert all(s[1] == "Medium" for s in got[1:])
    assert {s[5] for s in got} == {7}


@BOTH
def test_order_level_then_repeats_then_newest(check: str) -> None:
    ev: dict[int, Rec] = {}
    alerts = []
    for k in range(3):  # three Medium bursts for ravi, newest last
        ev.update(fails("ravi", 100 * k + 1, k * 3 * HOUR))
        alerts.append(burst(k + 1, "ravi", 100 * k + 1))
    ev.update(fails("anu", 901, 0))  # one Medium burst for anu, the oldest of all
    alerts.append(burst(9, "anu", 901))
    ev[1001] = Rec(1001, "zed", 0, 1, True)
    alerts.append(ViewAlert(10, "NIGHT", "zed", None, frozenset({1001})))
    order = [s[0] for s in CHECKERS[check](alerts, ev, PLACES)]
    assert order == [9, 3, 2, 1, 10]


# ---- engine only: reasons, version, nothing hidden ---------------------------------------------
def test_reasons_are_plain_and_say_may_have_been_guessed() -> None:
    from engine.alert_order import ORDER_NOTE, ORDER_VERSION, place_alerts

    ev = fails("vignesh", 1, 0)
    ev[50] = Rec(50, "vignesh", 6 * MIN, 1, True)
    alerts = [burst(1, "vignesh")]
    for k in range(1, 7):
        ev.update(fails("vignesh", 100 * k + 1, k * 3 * HOUR))
        alerts.append(burst(k + 1, "vignesh", 100 * k + 1))
    a, b = Rec(201_1, "vignesh", 0, 1, True), Rec(201_2, "vignesh", 46 * MIN, 2, True)
    ev.update({a.id: a, b.id: b})
    alerts.append(ViewAlert(20, "TWO_CITY", "vignesh", frozenset({1, 2}), frozenset({a.id, b.id})))
    inputs, points = engine_inputs(alerts, ev, PLACES)
    got = {p.id: p for p in place_alerts(inputs, points, "Asia/Kolkata")}
    assert ORDER_VERSION == "order-1"
    assert ORDER_NOTE == "Ordered by fixed rules. No AI score yet."
    text = " | ".join(got[1].reasons)
    assert "A login from the same city succeeded after the failures" in text
    assert "may have been guessed" in text
    assert "7 alerts like this for vignesh" in text
    assert "7th" not in text
    fast = " | ".join(got[20].reasons)
    assert "Would need 10,263 km/h" in fast  # ~7,868 km in 46 minutes
    for p in got.values():
        joined = " ".join(p.reasons).lower()
        assert "hacked" not in joined and "%" not in joined and "risk score" not in joined
        assert p.reasons


def test_every_alert_comes_back_and_none_is_hidden() -> None:
    from engine.alert_order import place_alerts

    ev = fails("ravi", 1, 0)
    ev[60] = Rec(60, "anu", 0, 1, True)
    alerts = [burst(), ViewAlert(2, "NIGHT", "anu", None, frozenset({60}))]
    inputs, points = engine_inputs(alerts, ev, PLACES)
    got = place_alerts(inputs, points, "Asia/Kolkata")
    assert sorted(p.id for p in got) == [1, 2]
    assert [p.position for p in got] == [1, 2]
