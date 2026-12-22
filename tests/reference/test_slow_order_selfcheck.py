"""Hand-worked cases for the slow order, so the second version is itself checked."""

from __future__ import annotations

from tests.reference.slow_order import ViewAlert, place_all
from tests.reference.slow_rules import Rec

PLACES = {
    1: ("Chennai", 13.0827, 80.2707),
    2: ("Amsterdam", 52.3676, 4.9041),
    3: ("Bengaluru", 12.9716, 77.5946),
}
MIN = 60_000


def fails(user: str, start_id: int, t: int, n: int = 5, place: int = 1) -> dict[int, Rec]:
    return {start_id + i: Rec(start_id + i, user, t + i * MIN, place, False) for i in range(n)}


def test_a_success_from_the_same_city_after_the_fifth_failure_is_guessed() -> None:
    ev = fails("ravi", 1, 0)
    ev[10] = Rec(10, "ravi", 4 * MIN + 60 * MIN, 1, True)  # 60 min after the last: still counts
    burst = ViewAlert(1, "BURST", "ravi", None, frozenset(range(1, 6)))
    (p,) = place_all([burst], ev, PLACES)
    assert (p.level, p.guessed_by) == ("High", frozenset({10}))


def test_too_late_too_early_or_another_city_is_not_guessed() -> None:
    ev = fails("ravi", 1, 0)
    ev[10] = Rec(10, "ravi", 4 * MIN + 60 * MIN + 1, 1, True)  # one ms too late
    ev[11] = Rec(11, "ravi", 4 * MIN - 1, 1, True)  # before the 5th failure
    ev[12] = Rec(12, "ravi", 5 * MIN, 3, True)  # another city
    ev[13] = Rec(13, "anu", 5 * MIN, 1, True)  # another user
    (p,) = place_all([ViewAlert(1, "BURST", "ravi", None, frozenset(range(1, 6)))], ev, PLACES)
    assert (p.level, p.guessed_by) == ("Medium", frozenset())


def test_too_fast_needs_two_successes_and_over_1000_kmh() -> None:
    ev = {1: Rec(1, "u", 0, 1, True), 2: Rec(2, "u", 46 * MIN, 2, True)}
    (p,) = place_all(
        [ViewAlert(1, "TWO_CITY", "u", frozenset({1, 2}), frozenset({1, 2}))], ev, PLACES
    )
    assert p.level == "High" and p.too_fast_kmh is not None and p.too_fast_kmh > 9000
    ev[2] = Rec(2, "u", 46 * MIN, 2, False)  # the far login failed
    (p,) = place_all(
        [ViewAlert(1, "TWO_CITY", "u", frozenset({1, 2}), frozenset({1, 2}))], ev, PLACES
    )
    assert (p.level, p.too_fast_kmh) == ("Medium", None)


def test_same_millisecond_uses_one_second() -> None:
    ev = {1: Rec(1, "u", 0, 1, True), 2: Rec(2, "u", 0, 3, True)}  # Chennai-Bengaluru, ~290 km
    (p,) = place_all(
        [ViewAlert(1, "TWO_CITY", "u", frozenset({1, 3}), frozenset({1, 2}))], ev, PLACES
    )
    assert p.too_fast_kmh is not None
    assert 280 * 3600 < p.too_fast_kmh < 300 * 3600  # ~290 km in one second, not a division by 0
    assert p.level == "High"


def test_night_is_low_unless_it_shares_a_record_or_made_a_burst_guessed() -> None:
    ev = fails("ravi", 1, 0)
    ev[10] = Rec(10, "ravi", 6 * MIN, 1, True)
    burst = ViewAlert(1, "BURST", "ravi", None, frozenset(range(1, 6)))
    night = ViewAlert(2, "NIGHT", "ravi", None, frozenset({10}))
    lone = ViewAlert(3, "NIGHT", "anu", None, frozenset({20}))
    ev[20] = Rec(20, "anu", 0, 1, True)
    got = {p.id: p for p in place_all([burst, night, lone], ev, PLACES)}
    assert (got[2].level, got[2].two_rules) == ("Medium", True)
    assert (got[3].level, got[3].two_rules) == ("Low", False)


def test_repeats_order_but_never_change_the_level() -> None:
    ev = {}
    alerts = []
    for k in range(3):  # three BURSTs for ravi, one for anu, all Medium
        ev.update(fails("ravi", 100 * k + 1, k * 100 * MIN))
        alerts.append(
            ViewAlert(k + 1, "BURST", "ravi", None, frozenset(range(100 * k + 1, 100 * k + 6)))
        )
    ev.update(fails("anu", 901, 0))
    alerts.append(ViewAlert(9, "BURST", "anu", None, frozenset(range(901, 906))))
    got = place_all(alerts, ev, PLACES)
    assert [p.level for p in got] == ["Medium"] * 4
    assert [p.id for p in got] == [9, 3, 2, 1]  # anu (1 like it) first, then newest first
    assert [p.repeats for p in got] == [1, 3, 3, 3]
