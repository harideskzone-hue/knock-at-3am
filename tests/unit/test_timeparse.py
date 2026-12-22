"""B2: time formats, company time zone, month-first refusal, clock changes."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from engine.timeparse import ParsedTime, TimeProblem, parse_time

IST = "Asia/Kolkata"


def ms(y: int, mo: int, d: int, h: int = 0, mi: int = 0, s: int = 0) -> int:
    return int(datetime(y, mo, d, h, mi, s, tzinfo=UTC).timestamp() * 1000)


def ok(text: str, tz: str = IST) -> ParsedTime:
    result = parse_time(text, tz)
    assert isinstance(result, ParsedTime), result
    return result


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-01-02 10:30", ms(2026, 1, 2, 5, 0)),  # no offset: company time (+05:30)
        ("2026-01-02 10:30:15", ms(2026, 1, 2, 5, 0, 15)),
        ("2026-01-02T10:30:15", ms(2026, 1, 2, 5, 0, 15)),
        ("2026-01-02T10:30:15Z", ms(2026, 1, 2, 10, 30, 15)),
        ("2026-01-02T10:30:15z", ms(2026, 1, 2, 10, 30, 15)),
        ("2026-01-02T10:30:15+05:30", ms(2026, 1, 2, 5, 0, 15)),
        ("2026-01-02T10:30:15+0530", ms(2026, 1, 2, 5, 0, 15)),
        ("2026-01-02T10:30:15-08:00", ms(2026, 1, 2, 18, 30, 15)),
        ("2026-01-02 10:30 +01", ms(2026, 1, 2, 9, 30)),
        ("02/01/2026 10:30", ms(2026, 1, 2, 5, 0)),  # day-first
        ("02/01/2026 10:30:15", ms(2026, 1, 2, 5, 0, 15)),
        ("2/1/2026 9:05", ms(2026, 1, 2, 3, 35)),
        ("31/12/2026 23:59", ms(2026, 12, 31, 18, 29)),
        ("02/01/2026 10:30Z", ms(2026, 1, 2, 10, 30)),
        ("  2026-01-02 10:30  ", ms(2026, 1, 2, 5, 0)),
    ],
)
def test_good_formats(text: str, expected: int) -> None:
    assert ok(text).ts_utc == expected


def test_fractional_seconds_keep_milliseconds() -> None:
    assert ok("2026-01-02T10:30:15.789Z").ts_utc == ms(2026, 1, 2, 10, 30, 15) + 789
    assert ok("2026-01-02T10:30:15.5Z").ts_utc == ms(2026, 1, 2, 10, 30, 15) + 500
    assert ok("2026-01-02T10:30:15.123456Z").ts_utc == ms(2026, 1, 2, 10, 30, 15) + 123


def test_slash_dates_are_always_day_first() -> None:
    assert ok("03/04/2026 10:00").ts_utc == ok("2026-04-03 10:00").ts_utc  # 3 April, never 4 March


@pytest.mark.parametrize(
    "text",
    [
        "2026-02-30 10:00",
        "2026-13-01 10:00",
        "2026-01-01 24:00",
        "2026-01-01 10:60",
        "2026-01-01 10:00:60",
        "2026-01-01",
        "02/01/2026",
        "13/13/2026 10:00",
        "yesterday",
        "",
        "10:30",
        "2026-01-01 10:30 +25:00",
        "1969-12-31 23:59:59Z",
        "01.02.2026 10:30",
    ],
)
def test_bad_times_are_rejected_with_a_reason(text: str) -> None:
    result = parse_time(text, IST)
    assert isinstance(result, TimeProblem)
    assert result.reason and not result.month_first


@pytest.mark.parametrize("text", ["12/25/2026 10:00", "01/31/2026 08:15:00", "2/28/2026 9:00"])
def test_month_first_only_values_are_flagged_for_file_refusal(text: str) -> None:
    result = parse_time(text, IST)
    assert isinstance(result, TimeProblem) and result.month_first


def test_unknown_time_zone_is_an_error() -> None:
    with pytest.raises(ValueError, match="time zone"):
        parse_time("2026-01-01 10:00", "Mars/Olympus")


def test_london_spring_gap_does_not_exist() -> None:
    result = parse_time("2026-03-29 01:30", "Europe/London")
    assert isinstance(result, TimeProblem) and "does not exist" in result.reason
    assert ok("2026-03-29 00:59", "Europe/London").ts_utc == ms(2026, 3, 29, 0, 59)
    assert ok("2026-03-29 02:00", "Europe/London").ts_utc == ms(2026, 3, 29, 1, 0)


def test_new_york_spring_gap_does_not_exist() -> None:
    assert isinstance(parse_time("2026-03-08 02:30", "America/New_York"), TimeProblem)


def test_autumn_repeat_uses_the_first_and_is_counted() -> None:
    london = ok("2026-10-25 01:30", "Europe/London")
    assert london.ts_utc == ms(2026, 10, 25, 0, 30)  # first pass (BST, +01:00)
    assert london.ambiguous is True
    ny = ok("2026-11-01 01:30", "America/New_York")
    assert ny.ts_utc == ms(2026, 11, 1, 5, 30)  # EDT first
    assert ny.ambiguous is True
    assert ok("2026-10-25 02:30", "Europe/London").ambiguous is False


def test_an_explicit_offset_is_never_ambiguous_or_missing() -> None:
    r = ok("2026-03-29T01:30:00+00:00", "Europe/London")  # would be a gap in local time
    assert r.ambiguous is False and r.ts_utc == ms(2026, 3, 29, 1, 30)
