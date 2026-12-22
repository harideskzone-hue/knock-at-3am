"""The slow checker on hand-worked cases, so it is not trusted blindly either."""

from __future__ import annotations

from tests.reference.slow_rules import Rec, all_rules, km_between

T0 = 1_767_300_000_000  # 2026-01-01T20:40:00Z = 2026-01-02 02:10 IST
PLACES = {
    1: ("Chennai", 13.08, 80.27),
    2: ("Bengaluru", 12.97, 77.59),
    3: ("New Delhi", 28.61, 77.21),
    4: ("Noida", 28.54, 77.39),
}


def test_distances() -> None:
    assert km_between((13.08, 80.27), (12.97, 77.59)) > 200
    assert km_between((28.61, 77.21), (28.54, 77.39)) < 200


def test_five_failures_in_ten_minutes_is_one_burst() -> None:
    recs = [Rec(i, "a", T0 + i * 150_000, 1, False) for i in range(5)]  # 0..600,000 ms
    found = all_rules(recs, PLACES, "Asia/Kolkata")
    assert {f.rule for f in found} == {"BURST"}
    assert [len(f.record_ids) for f in found] == [5]


def test_night_and_two_city() -> None:
    recs = [Rec(1, "a", T0, 1, True), Rec(2, "a", T0 + 3_600_000, 2, False)]
    rules = sorted(f.rule for f in all_rules(recs, PLACES, "Asia/Kolkata"))
    assert rules == ["NIGHT", "TWO_CITY"]
