"""Phase 3 A1: no date may crash an import. An impossible time rejects its own row only."""

from __future__ import annotations

import pytest

from engine.csvparse import parse_csv, parse_fields
from engine.timeparse import ParsedTime, TimeProblem, parse_time

TZ = "Asia/Kolkata"
HEAD = "user,timestamp,city,success\n"

EXTREMES = [
    ("1970-01-01 00:00:00", "before 1970-01-01 00:00 UTC"),  # 18:30 UTC on 31 Dec 1969
    ("1970-01-01T05:29:59.999+05:30", "before 1970-01-01 00:00 UTC"),
    ("9999-12-31T23:59:59-14:00", "too far in the future"),
    ("9999-12-31T23:59:59-00:01", "too far in the future"),
    ("0001-01-01T00:00:00Z", "before 1970"),
]


@pytest.mark.parametrize(("text", "why"), EXTREMES)
def test_extreme_times_are_a_problem_not_a_crash(text: str, why: str) -> None:
    got = parse_time(text, TZ)
    assert isinstance(got, TimeProblem)
    assert why in got.reason


@pytest.mark.parametrize(
    ("text", "ms"),
    [
        ("1970-01-01T00:00:00Z", 0),
        ("1970-01-01 05:30:00", 0),  # the first storable instant, written in company time
        ("9999-12-31T23:59:59.999Z", 253_402_300_799_999),
        ("9999-12-31 23:59:59", 253_402_300_799_000 - 19_800_000),
    ],
)
def test_the_edges_that_can_be_stored(text: str, ms: int) -> None:
    got = parse_time(text, TZ)
    assert isinstance(got, ParsedTime)
    assert got.ts_utc == ms


@pytest.mark.parametrize(("text", "why"), EXTREMES)
def test_one_bad_date_rejects_only_its_row(text: str, why: str) -> None:
    data = (HEAD + f"ravi,{text},Chennai,true\n" + "anu,2026-01-02 10:00,Chennai,true\n").encode()
    result = parse_csv(data, TZ)
    assert result.file_error is None
    assert [r.user_name for r in result.rows] == ["anu"]
    assert len(result.rejected) == 1
    assert why in result.rejected[0].reason


@pytest.mark.parametrize(("text", "why"), EXTREMES)
def test_parse_fields_returns_the_reason(text: str, why: str) -> None:
    got = parse_fields(
        user="ravi",
        time=text,
        city="Chennai",
        success="true",
        company_tz=TZ,
        line_no=1,
        raw_text="x",
    )
    assert isinstance(got, str)
    assert why in got
