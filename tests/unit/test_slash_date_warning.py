"""Part A4: slash dates that could be read either way import day-first, with a clear warning."""

from __future__ import annotations

from engine.csvparse import parse_csv

HEAD = "user,time,city,success\n"


def test_all_ambiguous_slash_dates_warn_with_an_example() -> None:
    r = parse_csv(
        (HEAD + "a,02/01/2026 10:00,Chennai,true\nb,03/04/2026 10:00,Chennai,true\n").encode()
    )
    assert len(r.rows) == 2 and len(r.warnings) == 1
    w = r.warnings[0]
    assert "02/01/2026 10:00" in w and "2 January 2026" in w and "day-first" in w


def test_one_clearly_day_first_date_removes_the_doubt() -> None:
    r = parse_csv(
        (HEAD + "a,02/01/2026 10:00,Chennai,true\nb,25/04/2026 10:00,Chennai,true\n").encode()
    )
    assert r.warnings == ()


def test_no_slash_dates_no_warning() -> None:
    assert parse_csv((HEAD + "a,2026-01-02 10:00,Chennai,true\n").encode()).warnings == ()


def test_the_example_is_a_real_line_even_if_that_row_is_rejected() -> None:
    r = parse_csv((HEAD + "a,02/01/2026 10:00,Chennai,maybe\n").encode())
    assert len(r.warnings) == 1 and "02/01/2026 10:00" in r.warnings[0]
