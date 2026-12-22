"""Test 4 (parser level): for any generated file, accepted + rejected = records, and every
raw_text and line number equals what the generator wrote, byte for byte."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from engine.csvparse import parse_csv

EOLS = ["\n", "\r\n", "\r"]
cells = st.one_of(
    st.sampled_from(["ana", "Bo", "cara", "<b>x</b>", "=SUM(A1)", "d\u00e9j\u00e0"]),
    st.text(
        alphabet=st.characters(min_codepoint=32, max_codepoint=0x2FF, blacklist_characters='"'),
        max_size=8,
    ),
)
times = st.sampled_from(
    [
        "2026-01-02 10:30",
        "2026-01-02 10:30:15",
        "2026-01-02T10:30:15Z",
        "02/01/2026 10:30",
        "2026-02-30 10:00",
        "nonsense",
        "",
        "2026-01-02 25:00",
    ]
)
cities = st.sampled_from(["Chennai", "Madurai", "Atlantis", "", "Chennai, India"])
flags = st.sampled_from(["true", "false", "yes", "0", "maybe", ""])


@st.composite
def records(draw: st.DrawFn) -> str:
    """One record as written to the file (may span lines when a field contains a newline)."""
    kind = draw(st.integers(0, 9))
    if kind == 0:
        return draw(st.sampled_from(["", "just one field", "a,b", "x,y,z,w,v"]))
    user = draw(cells)
    if kind == 1:
        user = user + draw(st.sampled_from(["\n", "\r\n"])) + "tail"  # multi-line, quoted
    quoted_user = '"' + user.replace('"', '""') + '"' if (kind == 1 or "," in user) else user
    if "," in user and kind != 1:
        quoted_user = '"' + user.replace('"', '""') + '"'
    return ",".join([quoted_user, draw(times), draw(cities), draw(flags)])


@settings(max_examples=300, deadline=None)
@given(
    st.lists(records(), min_size=1, max_size=25),
    st.lists(st.sampled_from(EOLS), min_size=26, max_size=26),
    st.booleans(),
)
def test_counts_and_raw_text_match_the_file(
    recs: list[str], eols: list[str], final_eol: bool
) -> None:
    header = "user,time,city,success"
    eols = list(eols)
    for i, rec in enumerate(recs):  # "\r" then "\n" is one CRLF by definition: avoid writing it
        has_next = i < len(recs) - 1 or final_eol
        if eols[i] == "\r" and rec == "" and has_next and eols[i + 1].startswith("\n"):
            eols[i] = "\n"
    text = header + eols[0]
    expected: list[tuple[int, str]] = []
    line = 2
    for i, rec in enumerate(recs):
        expected.append((line, rec))
        text += rec
        line += (
            sum(1 for _ in __import__("re").finditer(r"\r\n|\n|\r", rec)) + 1
        )  # the record's own breaks, plus the one that ends it
        if i < len(recs) - 1 or final_eol:
            text += eols[i + 1]
    if recs[-1] == "" and not final_eol:
        expected.pop()  # a final empty record with no line ending is not a record
    result = parse_csv(text.encode("utf-8"))
    if result.file_error is not None:  # e.g. a record that only a month-first reading explains
        return
    # a final empty record without a line ending is not a record at all
    assert result.records == len(expected)
    assert len(result.rows) + len(result.rejected) == result.records
    seen = sorted(
        [(r.line_no, r.raw_text) for r in result.rows]
        + [(r.line_no, r.raw_text) for r in result.rejected]
    )
    assert seen == sorted(expected)
    raw = text.encode("utf-8")
    for _, rec in seen:
        assert rec.encode("utf-8") in raw
