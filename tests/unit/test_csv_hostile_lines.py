"""Part A1: a record is ONE physical line. A hostile line is rejected on its own and never
changes how any other line is read."""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from engine.csvparse import parse_csv

HEAD = "user,time,city,success\n"
FAIL = "ravi,2026-01-02 10:0{m}:00,Chennai,false\n"
OK = "ana,2026-01-02 11:00:00,Chennai,true\n"
HOSTILE = [
    '"',
    '"a',
    'a"b',
    '",,,"',
    '""""',
    '"x' * 3,
    ",,,",
    '"' * 7,
    "\ufeffx",
    'q,"',
    "x" * 300,
    '"user with ,comma,2026-01-02 10:00,Chennai,true',
]


def burst() -> list[str]:
    return [FAIL.format(m=m) for m in range(5)] + [OK]


def test_one_stray_quote_before_a_burst_loses_nothing() -> None:
    r = parse_csv((HEAD + '",2026-01-02 09:00,Chennai,true\n' + "".join(burst())).encode())
    assert len(r.rows) == 6 and len(r.rejected) == 1 and r.rejected[0].line_no == 2


def test_a_stray_quote_before_and_after_a_burst() -> None:
    bad = '",2026-01-02 09:00,Chennai,true\n'
    r = parse_csv((HEAD + bad + "".join(burst()) + bad).encode())
    assert len(r.rows) == 6
    assert [x.line_no for x in r.rejected] == [2, 9]


def test_one_stray_quote_before_5000_rows_loses_nothing() -> None:
    rows = "".join(
        f"u{i % 50},2026-01-02 10:{i % 60:02d}:{i % 60:02d},Chennai,false\n" for i in range(5000)
    )
    r = parse_csv((HEAD + '"\n' + rows).encode())
    assert len(r.rows) == 5000 and len(r.rejected) == 1
    assert r.rows[0].line_no == 3 and r.rows[-1].line_no == 5002


def test_a_long_line_is_rejected_alone() -> None:
    r = parse_csv((HEAD + "x" * 200 + "\n" + "".join(burst())).encode(), max_record_bytes=100)
    assert len(r.rows) == 6 and [x.line_no for x in r.rejected] == [2]


def test_line_breaks_inside_quotes_are_not_supported() -> None:
    r = parse_csv((HEAD + 'ana,2026-01-02 10:00,"Chen\nnai",true\n' + OK).encode())
    assert [x.line_no for x in r.rejected] == [2, 3]
    assert [x.line_no for x in r.rows] == [4]


@settings(max_examples=300, deadline=None)
@given(st.sampled_from(HOSTILE), st.integers(0, 6), st.sampled_from(["\n", "\r\n", "\r"]))
def test_inserting_any_hostile_line_never_changes_how_other_lines_are_read(
    hostile: str, at: int, eol: str
) -> None:
    lines = burst()
    base = parse_csv((HEAD + "".join(lines)).encode())
    mixed = lines[:at] + [hostile + eol] + lines[at:]
    got = parse_csv((HEAD + "".join(mixed)).encode(), max_record_bytes=100)
    assert got.file_error is None
    hostile_line_no = at + 2
    others = [r for r in got.rows if r.line_no != hostile_line_no]
    assert [(r.raw_text, r.user_key, r.ts_utc) for r in others] == [
        (r.raw_text, r.user_key, r.ts_utc) for r in base.rows
    ]
    shifted = [r.line_no + (1 if r.line_no >= hostile_line_no else 0) for r in base.rows]
    assert [r.line_no for r in others] == shifted
    assert len(got.rows) + len(got.rejected) == got.records == 7


@pytest.mark.parametrize(
    "name",
    [
        "priya\u200b",
        "pri\u2060ya",
        "\ufeffpriya",
        "pri\u202eya",
        "pri\u200eya",
        "pri\u2067ya",
        "pri\u061cya",
    ],
)
def test_look_alike_invisible_characters_are_rejected_in_user_and_city(name: str) -> None:
    hidden = next(c for c in name if not c.isascii())
    r = parse_csv(
        (
            HEAD
            + f"{name},2026-01-02 10:00,Chennai,true\n"
            + f"priya,2026-01-02 10:00,Chen{hidden}nai,true\n"
        ).encode()
    )
    assert r.rows == () and len(r.rejected) == 2
    assert all("invisible" in x.reason for x in r.rejected)


def test_zero_width_joiners_are_kept_in_the_name_but_not_in_the_key() -> None:
    name = "ka\u200d\u200cya"
    r = parse_csv((HEAD + f"{name},2026-01-02 10:00,Chennai,true\n").encode())
    row = r.rows[0]
    assert row.user_name == name and row.user_key == "kaya"
    again = parse_csv((HEAD + "KAYA,2026-01-02 10:01,Chennai,true\n").encode()).rows[0]
    assert again.user_key == row.user_key  # one person, one burst
    assert parse_csv((HEAD + "\u200d,2026-01-02 10:00,Chennai,true\n").encode()).rows == ()
