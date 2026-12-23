"""Phase 6 cases: one person's alerts within 6 hours form one case; every alert is in exactly
one case; a suspected link needs at least 3 accounts with failed logins from a city new to each,
within 6 hours; successes never link."""

from __future__ import annotations

import random

from engine.cases import AlertSpan, group_cases, suspected_links
from engine.rules import RuleRecord

H = 3_600_000
T0 = 1_796_000_000_000


def span(i: int, user: str, start_h: float, end_h: float) -> AlertSpan:
    return AlertSpan(i, user, T0 + int(start_h * H), T0 + int(end_h * H))


def test_alerts_within_6_hours_are_one_case() -> None:
    cases = group_cases([span(1, "a", 0, 1), span(2, "a", 7, 8), span(3, "a", 15, 16),
                         span(4, "b", 7, 8)])  # fmt: skip
    assert [(c.user_key, c.alert_ids) for c in cases] == [("a", (1, 2)), ("a", (3,)),
                                                          ("b", (4,))]  # fmt: skip


def test_the_6_hour_boundary() -> None:
    exact = group_cases([AlertSpan(1, "a", T0, T0), AlertSpan(2, "a", T0 + 6 * H, T0 + 6 * H)])
    over = group_cases([AlertSpan(1, "a", T0, T0), AlertSpan(2, "a", T0 + 6 * H + 1, T0 + 7 * H)])
    assert len(exact) == 1 and len(over) == 2


def test_every_alert_is_in_exactly_one_case() -> None:
    rng = random.Random(4)  # noqa: S311 - test data
    alerts = []
    for i in range(1, 500):
        s = rng.uniform(0, 400)
        alerts.append(span(i, rng.choice("abcdef"), s, s + rng.uniform(0, 3)))
    cases = group_cases(alerts)
    ids = [i for c in cases for i in c.alert_ids]
    assert sorted(ids) == list(range(1, 500))
    shuffled = alerts[:]
    rng.shuffle(shuffled)
    assert group_cases(shuffled) == cases


def rec(i: int, user: str, h: float, place: int, ok: bool = False) -> RuleRecord:
    return RuleRecord(i, user, T0 + int(h * H), place, ok, "x")


def test_three_accounts_failing_from_a_new_city_within_6_hours_are_linked() -> None:
    links = suspected_links([rec(1, "a", 0, 9), rec(2, "b", 2, 9), rec(3, "c", 5.9, 9)])
    assert [(k.place_id, k.users, k.record_ids) for k in links] == [(9, ("a", "b", "c"),
                                                                     (1, 2, 3))]  # fmt: skip


def test_no_link_with_two_accounts_or_beyond_6_hours() -> None:
    assert suspected_links([rec(1, "a", 0, 9), rec(2, "b", 1, 9), rec(3, "b", 2, 9)]) == []
    assert suspected_links([rec(1, "a", 0, 9), rec(2, "b", 1, 9), rec(3, "c", 6.1, 9)]) == []


def test_successes_never_link_and_a_familiar_city_does_not_count() -> None:
    trip = [rec(1, "a", 0, 9, True), rec(2, "b", 1, 9, True), rec(3, "c", 2, 9, True)]
    assert suspected_links(trip) == []
    familiar = [rec(0, "c", -48, 9, True), rec(1, "a", 0, 9), rec(2, "b", 1, 9),
                rec(3, "c", 2, 9)]  # fmt: skip
    assert suspected_links(familiar) == []
