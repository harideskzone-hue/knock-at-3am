"""Phase 3.1: the ranking fact shown with the reason, the plain rule limits, plural words.
Built when alerts are read; the stored alert and its first reason never change."""

from __future__ import annotations

import pytest

from engine.alerts import Rule
from engine.explain import gap_words, plain_limits, plural, ranking_fact
from engine.rules import PlacePoint, RuleRecord, params

MIN = 60_000
SEC = 1_000
PLACES = {
    1: PlacePoint(1, "Istanbul", 41.0, 29.0),
    2: PlacePoint(2, "Chennai", 13.0827, 80.2707),
}


def fail(i: int, ts: int, place: int | None = 1) -> RuleRecord:
    return RuleRecord(i, "aishwarya", ts, place, False, "x")


def ok(i: int, ts: int, place: int | None = 1) -> RuleRecord:
    return RuleRecord(i, "aishwarya", ts, place, True, "x")


BURST_REASON = "12 failed logins in 7 minutes from Istanbul"
FAILS = tuple(fail(i, i * 35 * SEC) for i in range(12))  # last failure at 385 s
LAST = FAILS[-1].ts_utc


def fact(**kw: object) -> str:
    args: dict[str, object] = {
        "rule": Rule.BURST,
        "reason": BURST_REASON,
        "records": FAILS,
        "guessed": (),
        "too_fast_kmh": None,
        "repeats": 1,
        "user_name": "aishwarya",
        "places": PLACES,
    }
    args.update(kw)
    return ranking_fact(**args)  # type: ignore[arg-type]


def test_guessed_says_the_success_and_its_seconds_after_the_last_failure() -> None:
    assert fact(guessed=(ok(50, LAST + 30 * SEC),)) == (
        "12 failed logins in 7 minutes from Istanbul, then a successful login from Istanbul "
        "30 seconds later"
    )


def test_guessed_uses_the_first_success_and_its_own_city() -> None:
    later = ok(51, LAST + 90 * SEC, place=1)
    first = ok(50, LAST + 70 * SEC, place=1)
    assert fact(guessed=(first, later)).endswith("from Istanbul 70 seconds later")


def test_a_success_between_the_failures_is_said_to_be_between_them() -> None:
    between = ok(50, FAILS[6].ts_utc + 5 * SEC)
    assert fact(guessed=(between,)) == (
        "12 failed logins in 7 minutes from Istanbul, with a successful login from Istanbul "
        "between the failures"
    )


def test_a_success_in_the_same_second_as_the_last_failure() -> None:
    assert fact(guessed=(ok(50, LAST),)).endswith(
        "then a successful login from Istanbul in the same second"
    )


@pytest.mark.parametrize(
    ("ms", "words"),
    [
        (0, "in the same second"),
        (999, "in the same second"),
        (1_000, "1 second later"),
        (56_000, "56 seconds later"),
        (119_999, "119 seconds later"),
        (120_000, "2 minutes later"),
        (121_000, "2 minutes 1 second later"),
        (3_600_000, "60 minutes later"),
    ],
)
def test_gap_words(ms: int, words: str) -> None:
    assert gap_words(ms) == words


def test_no_guess_means_the_reason_alone() -> None:
    assert fact() == BURST_REASON


def test_too_fast_adds_the_speed() -> None:
    reason = (
        "Logins from Chennai (1 succeeded) and Amsterdam (2 succeeded), 7,869 km apart, "
        "3 records within 46 minutes"
    )
    assert fact(rule=Rule.TWO_CITY, reason=reason, records=(), too_fast_kmh=11_610.4) == (
        f"{reason}, would need 11,610 km/h"
    )


def test_repeats_above_one_add_the_count_and_one_adds_nothing() -> None:
    reason = "Logins from Madurai (1 succeeded) and Mumbai (1 succeeded)"
    assert fact(
        rule=Rule.TWO_CITY,
        reason=reason,
        records=(),
        too_fast_kmh=37_382.0,
        repeats=7,
        user_name="vignesh",
    ) == (f"{reason}, would need 37,382 km/h. 7 alerts like this for vignesh")
    assert fact(rule=Rule.NIGHT, reason="Successful login at 02:00:00", repeats=1) == (
        "Successful login at 02:00:00"
    )
    assert fact(rule=Rule.NIGHT, reason="Successful login at 02:00:00", repeats=2) == (
        "Successful login at 02:00:00. 2 alerts like this for aishwarya"
    )


def test_plain_limits_say_the_rules_in_words() -> None:
    assert plain_limits(Rule.TWO_CITY, params(Rule.TWO_CITY)) == (
        "At least 200 km apart, within 60 minutes"
    )
    assert plain_limits(Rule.BURST, params(Rule.BURST)) == (
        "At least 5 failed logins within 10 minutes"
    )
    assert plain_limits(Rule.NIGHT, params(Rule.NIGHT)) == (
        "A successful login from 01:00 to 04:00 company time"
    )


@pytest.mark.parametrize(
    ("n", "word", "text"),
    [
        (0, "login", "0 logins"),
        (1, "login", "1 login"),
        (2, "login", "2 logins"),
        (1, "person", "1 person"),
        (6, "person", "6 people"),
        (1_234, "record", "1,234 records"),
    ],
)
def test_plural(n: int, word: str, text: str) -> None:
    assert plural(n, word) == text


GUESS_REASON = (
    "A login from the same city succeeded after the failures (Istanbul, 10 Dec 01:20 company "
    "time): the password may have been guessed"
)


def test_why_lines_replace_what_the_fact_already_says() -> None:
    from engine.explain import why_lines

    assert why_lines(
        reasons=(GUESS_REASON, "Also part of a NIGHT alert"),
        guessed=True,
        too_fast=False,
        repeats=1,
        user_name="aishwarya",
    ) == [
        "The password may have been guessed",
        "Also found by another rule: a successful night login",
    ]
    assert why_lines(
        reasons=(
            "Would need 37,382 km/h to make both successful logins in person",
            "7 alerts like this for vignesh",
        ),
        guessed=False,
        too_fast=True,
        repeats=7,
        user_name="vignesh",
    ) == [
        "No one could make both successful logins in person",
        "Alerts with fewer repeats come first within the same level",
    ]
    plain = "No successful login from the same city followed the failures"
    assert why_lines(reasons=(plain,), guessed=False, too_fast=False, repeats=1, user_name="x") == [
        plain
    ]


@pytest.mark.parametrize(
    ("reason", "plain"),
    [
        ("Also part of a BURST alert", "Also found by another rule: a burst of failed logins"),
        (
            "Also part of a TWO_CITY alert",
            "Also found by another rule: logins from two far-apart cities",
        ),
        ("Also part of a NIGHT alert", "Also found by another rule: a successful night login"),
        (
            "Also part of a BURST alert and a NIGHT alert",
            "Also found by other rules: a burst of failed logins and a successful night login",
        ),
    ],
)
def test_also_part_of_another_rule_in_plain_words(reason: str, plain: str) -> None:
    from engine.explain import why_lines

    assert why_lines(
        reasons=(reason,), guessed=False, too_fast=False, repeats=1, user_name="x"
    ) == [plain]
