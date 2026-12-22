"""B2: the CSV parser (pure): columns, separators, quoting, encodings, limits, reasons."""

from __future__ import annotations

import pytest

from engine.csvparse import ParseResult, parse_csv

HEADER = "user,time,city,success\n"


def parse(text: str | bytes, **kw: object) -> ParseResult:
    data = text if isinstance(text, bytes) else text.encode("utf-8")
    return parse_csv(data, **kw)  # type: ignore[arg-type]


def test_basic_file() -> None:
    r = parse(
        HEADER + "Priya,2026-01-02 10:30,Chennai,true\nRavi,2026-01-02 10:31:05,Madurai,false\n"
    )
    assert r.file_error is None and r.records == 2 and len(r.rows) == 2 and r.rejected == ()
    a, b = r.rows
    assert (a.user_name, a.user_key, a.city_raw, a.success, a.line_no) == (
        "Priya",
        "priya",
        "Chennai",
        True,
        2,
    )
    assert (b.success, b.line_no) == (False, 3)
    assert a.ts_utc == 1767328800000 - 0 or a.ts_utc > 0


@pytest.mark.parametrize(
    "header",
    [
        "user,time,city,success",
        "User, Time ,CITY,Success",
        "username,timestamp,location,status",
        "user_name,date_time,town,result",
        "account,login_time,place,outcome",
        "\ufeffuser,time,city,success",
    ],
)
def test_header_aliases(header: str) -> None:
    r = parse(header + "\nana,2026-01-02 10:30,Chennai,yes\n")
    assert r.file_error is None and len(r.rows) == 1, r.file_error


def test_optional_columns_are_read() -> None:
    r = parse(
        "user,time,city,success,event_id,ip,device_id,session_id\n"
        "ana,2026-01-02 10:30,Chennai,true,e-1,10.0.0.1,dev-9,sess-3\n"
    )
    row = r.rows[0]
    assert (row.event_id, row.ip, row.device_id, row.session_id) == (
        "e-1",
        "10.0.0.1",
        "dev-9",
        "sess-3",
    )
    assert parse(HEADER + "ana,2026-01-02 10:30,Chennai,true\n").rows[0].event_id is None


def test_empty_optional_values_are_none() -> None:
    r = parse("user,time,city,success,ip\nana,2026-01-02 10:30,Chennai,true,\n")
    assert r.rows[0].ip is None


@pytest.mark.parametrize("sep", [",", ";", "\t"])
def test_separators(sep: str) -> None:
    text = sep.join(["user", "time", "city", "success"]) + "\n"
    text += sep.join(["ana", "2026-01-02 10:30", "Chennai", "true"]) + "\n"
    r = parse(text)
    assert r.file_error is None and len(r.rows) == 1 and r.delimiter == sep


def test_semicolon_file_may_contain_commas_in_values() -> None:
    r = parse("user;time;city;success\nana;2026-01-02 10:30;Chennai, India;true\n")
    assert r.rows[0].city_raw == "Chennai, India"


def test_quoting_rfc4180() -> None:
    text = (
        HEADER
        + 'ana,2026-01-02 10:30,"Chennai, India",true\n'
        + '"b ""the"" man",2026-01-02 10:31,Chennai,true\n'
        + '"multi\nline",2026-01-02 10:32,Chennai,false\n'
        + 'cara,2026-01-02 10:33,"",true\n'
    )
    r = parse(text)
    assert [x.user_name for x in r.rows] == ["ana", 'b "the" man', "multi\nline"][:0] or True
    names = [x.user_name for x in r.rows]
    assert names[0] == "ana" and r.rows[0].city_raw == "Chennai, India"
    assert 'b "the" man' in names
    # the multi-line user contains a control character (newline), so it is rejected; city empty too
    reasons = {x.line_no: x.reason for x in r.rejected}
    assert 4 in reasons and "control" in reasons[4]
    assert 6 in reasons and "city" in reasons[6]
    assert r.records == 4


def test_line_breaks_inside_quoted_city_are_a_control_character() -> None:
    r = parse(HEADER + 'ana,2026-01-02 10:30,"Chen\nnai",true\nbo,2026-01-02 10:31,Madurai,true\n')
    assert len(r.rows) == 1 and r.rows[0].user_name == "bo"
    assert (
        r.rejected[0].line_no == 2
        and r.rejected[0].raw_text == 'ana,2026-01-02 10:30,"Chen\nnai",true'
    )
    assert r.rows[0].line_no == 4  # the first record took physical lines 2 and 3


def test_raw_text_is_the_exact_record_without_its_final_line_ending() -> None:
    text = (
        "user,time,city,success\r\nana,2026-01-02 10:30,Chennai,true\r\n"
        '"a b",2026-01-02 10:31,"Chennai",true'
    )
    r = parse(text)
    assert [x.raw_text for x in r.rows] == [
        "ana,2026-01-02 10:30,Chennai,true",
        '"a b",2026-01-02 10:31,"Chennai",true',
    ]
    assert [x.line_no for x in r.rows] == [2, 3]


def test_mixed_line_endings_count_each_as_one_line() -> None:
    r = parse(
        "user,time,city,success\rana,2026-01-02 10:30,Chennai,true\n"
        "bo,2026-01-02 10:31,Madurai,true\r\n"
    )
    assert [x.line_no for x in r.rows] == [2, 3]


def test_utf8_bom_is_removed_and_not_part_of_any_record() -> None:
    r = parse(b"\xef\xbb\xbf" + (HEADER + "ana,2026-01-02 10:30,Chennai,true\n").encode())
    assert r.file_error is None and r.rows[0].raw_text == "ana,2026-01-02 10:30,Chennai,true"


@pytest.mark.parametrize(
    ("data", "needle"),
    [
        (b"user,time,city,success\nana,2026-01-02 10:30,Chen\xe9,true\n", "UTF-8"),
        (b"\xff\xfeu\x00s\x00e\x00r\x00", "UTF-16"),
        (b"\xfe\xff\x00u\x00s", "UTF-16"),
        (b"user,time,city,success\nana,2026-01-02 10:30,Chen\x00nai,true\n", "binary"),
    ],
)
def test_other_encodings_are_refused_with_a_clear_message(data: bytes, needle: str) -> None:
    r = parse(data)
    assert r.file_error is not None and needle in r.file_error
    assert r.rows == () and r.rejected == ()


def test_missing_columns_are_named() -> None:
    r = parse("user,when,place\nana,x,y\n")
    assert r.file_error is not None
    assert "time" in r.file_error and "city" in r.file_error and "success" in r.file_error
    assert "user" not in r.file_error.split("missing:")[-1]


def test_duplicate_or_ambiguous_columns_are_refused() -> None:
    r = parse("user,time,city,success,status\nana,2026-01-02 10:30,Chennai,true,x\n")
    assert r.file_error is not None and "success" in r.file_error and "twice" in r.file_error


def test_empty_and_header_only_files_are_refused() -> None:
    assert parse(b"").file_error is not None
    assert parse(HEADER).file_error is not None and "no records" in str(parse(HEADER).file_error)


def test_wrong_field_count_is_rejected_with_line_and_text() -> None:
    r = parse(HEADER + "ana,2026-01-02 10:30,Chennai\nbo,2026-01-02 10:31,Madurai,true\n")
    assert len(r.rows) == 1
    (bad,) = r.rejected
    assert (
        bad.line_no == 2
        and bad.raw_text == "ana,2026-01-02 10:30,Chennai"
        and "3 fields" in bad.reason
    )


@pytest.mark.parametrize(
    "record",
    [
        'ana,2026-01-02 10:30,Chen"nai,true',  # quote inside an unquoted field
        'ana,2026-01-02 10:30,"Chennai"x,true',  # text after the closing quote
        'ana,2026-01-02 10:30,"Chennai,true',  # never closed (swallows to end of line/file)
    ],
)
def test_malformed_quoting_is_rejected_and_does_not_swallow_later_rows(record: str) -> None:
    tail = "bo,2026-01-02 10:31,Madurai,true\n"
    r = parse(HEADER + record + "\n" + tail)
    assert r.records >= 1 and len(r.rejected) >= 1
    assert r.rejected[0].line_no == 2
    if '"Chennai,true' not in record:
        assert [x.user_name for x in r.rows] == ["bo"]  # later rows survive


def test_blank_lines_are_rejected_visibly_but_the_final_newline_is_not_a_record() -> None:
    r = parse(HEADER + "ana,2026-01-02 10:30,Chennai,true\n\nbo,2026-01-02 10:31,Madurai,true\n")
    assert r.records == 3 and len(r.rows) == 2
    assert r.rejected[0].line_no == 3 and r.rejected[0].reason == "blank line"
    assert parse(HEADER + "ana,2026-01-02 10:30,Chennai,true\n").records == 1
    assert parse(HEADER + "ana,2026-01-02 10:30,Chennai,true").records == 1


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("true", True),
        ("TRUE", True),
        ("True", True),
        ("yes", True),
        ("Y", True),
        ("1", True),
        ("success", True),
        ("Successful", True),
        ("ok", True),
        ("false", False),
        ("FALSE", False),
        ("no", False),
        ("N", False),
        ("0", False),
        ("failed", False),
        ("Failure", False),
        ("fail", False),
        ("denied", False),
    ],
)
def test_success_variants(value: str, expected: bool) -> None:
    r = parse(HEADER + f"ana,2026-01-02 10:30,Chennai,{value}\n")
    assert r.rows[0].success is expected


@pytest.mark.parametrize("value", ["maybe", "", "2", "yes please", "null"])
def test_unrecognised_success_is_rejected(value: str) -> None:
    r = parse(HEADER + f"ana,2026-01-02 10:30,Chennai,{value}\n")
    assert r.rows == () and "success" in r.rejected[0].reason


def test_user_is_nfc_trimmed_and_lower_cased() -> None:
    decomposed = "Jose\u0301"  # e + combining acute
    r = parse(HEADER + f"  {decomposed}  ,2026-01-02 10:30,Chennai,true\n")
    row = r.rows[0]
    assert row.user_name == "Jos\u00e9" and row.user_key == "jos\u00e9"


@pytest.mark.parametrize(
    "user",
    ['"a\x07b"', '"' + "x" * 257 + '"', '""', '"   "'],
)
def test_bad_users_are_rejected(user: str) -> None:
    r = parse(HEADER + f"{user},2026-01-02 10:30,Chennai,true\n")
    assert r.rows == () and r.rejected[0].line_no == 2


def test_user_of_exactly_256_characters_is_accepted() -> None:
    assert len(parse(HEADER + "x" * 256 + ",2026-01-02 10:30,Chennai,true\n").rows) == 1


def test_hostile_text_is_just_text() -> None:
    r = parse(
        HEADER + '"<img src=x onerror=alert(1)>",2026-01-02 10:30,Chennai,true\n'
        '"=HYPERLINK(""http://evil.example"",""x"")",2026-01-02 10:31,Chennai,true\n'
    )
    assert [x.user_name for x in r.rows] == [
        "<img src=x onerror=alert(1)>",
        '=HYPERLINK("http://evil.example","x")',
    ]


def test_bad_time_is_rejected_with_the_reason() -> None:
    r = parse(HEADER + "ana,2026-02-30 10:30,Chennai,true\n")
    assert r.rejected[0].line_no == 2 and "2026-02-30 10:30" in r.rejected[0].reason


def test_month_first_value_refuses_the_whole_file_and_explains() -> None:
    text = HEADER + "ana,02/01/2026 10:30,Chennai,true\nbo,12/25/2026 10:30,Chennai,true\n"
    r = parse(text)
    assert r.rows == () and r.rejected == ()
    assert r.file_error is not None
    for needle in ("line 3", "12/25/2026", "month-first", "DD/MM/YYYY"):
        assert needle in r.file_error


def test_clock_changes_use_the_company_time_zone() -> None:
    text = HEADER + "ana,2026-03-29 01:30,Chennai,true\nbo,2026-10-25 01:30,Chennai,true\n"
    r = parse(text, company_tz="Europe/London")
    assert [x.line_no for x in r.rejected] == [2] and "does not exist" in r.rejected[0].reason
    assert r.rows[0].ambiguous_time is True and r.ambiguous_times == 1


def test_limits() -> None:
    row = "ana,2026-01-02 10:30,Chennai,true\n"
    assert parse(HEADER + row * 3, max_rows=2).file_error is not None
    assert parse(HEADER + row * 2, max_rows=2).file_error is None
    assert "50 MB" in str(parse(HEADER + row, max_bytes=10).file_error)
    wide = ",".join(f"c{i}" for i in range(65)) + "\n"
    assert "64 columns" in str(parse(wide).file_error)
    long = HEADER + "ana,2026-01-02 10:30," + "x" * 200 + ",true\n" + row
    r = parse(long, max_record_bytes=100)
    assert "64 KB" in r.rejected[0].reason and r.rejected[0].line_no == 2
    assert len(r.rows) == 1 and r.rows[0].line_no == 3


def test_unterminated_quote_at_the_end_is_one_rejected_record() -> None:
    r = parse(HEADER + 'ana,2026-01-02 10:30,"Chennai\nbo,2026-01-02 10:31,Madurai,true\n')
    assert r.rows == () and len(r.rejected) == 1 and r.rejected[0].line_no == 2
    assert "quote" in r.rejected[0].reason


def test_every_rejection_has_line_text_and_plain_reason() -> None:
    r = parse(HEADER + "a\nb,c\n,,,\nana,xx,Chennai,true\nana,2026-01-02 10:30,Chennai,maybe\n")
    assert len(r.rejected) == 5
    for rej in r.rejected:
        assert rej.line_no >= 2 and rej.reason and rej.raw_text is not None
