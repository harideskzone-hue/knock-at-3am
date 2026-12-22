"""Phase 3 A1: no text in any field may make the CSV parser or the live path raise anything
except their documented errors. Every accepted row must also be storable (OrderKey, LoginEvent
checks), so a row can never pass the parser and then break the import."""

from __future__ import annotations

import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

from hypothesis import HealthCheck, example, given, settings
from hypothesis import strategies as st

from engine.csvparse import ParsedRow, parse_csv, parse_fields
from engine.ordering import OrderKey
from server.db.connection import Role, connect
from server.db.migrate import migrate
from server.ingest import EventConflict, Ingestor, LiveRejected
from tests.alert_helpers import seeded_db

TZS = ["Asia/Kolkata", "UTC", "Europe/Bucharest", "Pacific/Kiritimati", "America/Adak"]
YEARS = st.sampled_from(["0001", "1969", "1970", "1971", "2026", "9998", "9999"])
# Boundary-heavy two-digit parts: a uniform 00-99 almost never hits 01-01 00:00.
TWO = st.one_of(
    st.sampled_from(
        [
            "00",
            "01",
            "02",
            "04",
            "05",
            "12",
            "13",
            "23",
            "24",
            "28",
            "29",
            "30",
            "31",
            "59",
            "60",
            "99",
        ]
    ),
    st.integers(0, 99).map(lambda n: f"{n:02d}"),
)
OFFSET = st.sampled_from(
    ["", "Z", "+14:00", "-14:00", "+05:30", "-00:01", "+1400", "+99:99", "-12"]
)
DATEY = st.builds(
    lambda y, mo, d, h, mi, s, frac, off, sep: f"{y}-{mo}-{d}{sep}{h}:{mi}:{s}{frac}{off}",
    YEARS,
    TWO,
    TWO,
    TWO,
    TWO,
    TWO,
    st.sampled_from(["", ".999", ".0000001", ",5"]),
    OFFSET,
    st.sampled_from([" ", "T", "t"]),
)


# Real datetimes over the whole range Python allows, plus the edges, where an offset or
# the company zone can push a time past what can be stored. Formatted by hand: strftime drops
# the leading zeros of years below 1000 on some platforms.
def _fmt(d: datetime, off: str, style: int) -> str:
    if style == 2:
        return f"{d.day:02d}/{d.month:02d}/{d.year:04d} {d.hour:02d}:{d.minute:02d}{off}"
    sep = "T" if style else " "
    frac = f".{d.microsecond // 1000:03d}" if style else ""
    return (
        f"{d.year:04d}-{d.month:02d}-{d.day:02d}{sep}{d.hour:02d}:{d.minute:02d}:{d.second:02d}"
        f"{frac}{off}"
    )


REAL = st.builds(
    _fmt,
    st.one_of(
        st.datetimes(min_value=datetime(1, 1, 1), max_value=datetime(9999, 12, 31, 23, 59, 59)),
        # within two days of the first storable instant and of the last representable one
        st.datetimes(datetime(1969, 12, 30), datetime(1970, 1, 2)),
        st.datetimes(datetime(9999, 12, 29), datetime(9999, 12, 31, 23, 59, 59)),
    ),
    OFFSET,
    st.integers(0, 2),
)
SLASHY = st.builds(lambda d, m, y, h: f"{d}/{m}/{y} {h}:00", TWO, TWO, YEARS, TWO)
ANY_TEXT = st.text(max_size=40)
FIELD = st.one_of(
    ANY_TEXT, DATEY, REAL, SLASHY, st.sampled_from(["true", "false", "Chennai", "1", ""])
)
# Each field mostly gets text that passes its own check, so the later checks are reached too.
USER = st.one_of(st.sampled_from(["ravi", "Priya", "\u0bb5\u0bbf\u0bb4\u0bbf"]), FIELD)
TIME = st.one_of(REAL, DATEY, SLASHY, FIELD)
CITY = st.one_of(st.sampled_from(["Chennai", "Bucharest", "Atlantis"]), FIELD)
FLAG = st.one_of(st.sampled_from(["true", "false", "yes", "0"]), FIELD)


def _storable(row: ParsedRow) -> None:
    assert row.ts_utc >= 0
    OrderKey(row.ts_utc, row.user_key, row.city_raw, row.success, 0).encode()


@settings(max_examples=5000, deadline=None)
@given(
    user=USER,
    time=TIME,
    city=CITY,
    success=FLAG,
    extra=st.lists(st.one_of(st.none(), FIELD), min_size=4, max_size=4),
    tz=st.sampled_from(TZS),
)
def test_parse_fields_never_raises(
    user: str, time: str, city: str, success: str, extra: list[str | None], tz: str
) -> None:
    got = parse_fields(
        user=user,
        time=time,
        city=city,
        success=success,
        event_id=extra[0],
        ip=extra[1],
        device_id=extra[2],
        session_id=extra[3],
        company_tz=tz,
        line_no=1,
        raw_text="x",
    )
    if isinstance(got, ParsedRow):
        _storable(got)
    else:
        assert isinstance(got, str) and got


CELL = st.one_of(
    USER, TIME, CITY, FLAG, st.text(alphabet='",;\t\r\n\\ab\u0bb5\u0bbf\u0bb4\u0bbf', max_size=12)
)


@settings(max_examples=2000, deadline=None)
@given(
    rows=st.lists(st.lists(CELL, min_size=1, max_size=6), max_size=8),
    sep=st.sampled_from([",", ";", "\t"]),
    tz=st.sampled_from(TZS),
)
def test_parse_csv_never_raises(rows: list[list[str]], sep: str, tz: str) -> None:
    text = sep.join(["user", "timestamp", "city", "success"]) + "\n"
    text += "".join(sep.join(r) + "\n" for r in rows)
    result = parse_csv(text.encode("utf-8", "surrogatepass"), tz)
    for row in result.rows:
        _storable(row)


@settings(max_examples=400, deadline=None)
@given(data=st.binary(max_size=300))
def test_parse_csv_never_raises_on_bytes(data: bytes) -> None:
    result = parse_csv(b"user,timestamp,city,success\n" + data, "Asia/Kolkata")
    for row in result.rows:
        _storable(row)


JSONISH: st.SearchStrategy[Any] = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(),
    st.floats(allow_nan=True),
    FIELD,
    st.lists(st.integers(), max_size=2),
    st.dictionaries(st.text(max_size=3), st.integers(), max_size=2),
)
ITEM = st.one_of(
    st.fixed_dictionaries(
        {
            "user": st.one_of(USER, JSONISH),
            "time": st.one_of(TIME, JSONISH),
            "city": st.one_of(CITY, JSONISH),
            "success": st.one_of(st.booleans(), FLAG, JSONISH),
        },
        optional={
            "event_id": JSONISH,
            "ip": JSONISH,
            "device_id": JSONISH,
            "session_id": JSONISH,
            "other": JSONISH,
        },
    ),
    JSONISH,
)

_DB_DIR = tempfile.TemporaryDirectory()
_DB = Path(_DB_DIR.name) / "nocrash.db"


def _ingestor() -> Ingestor:
    if not _DB.exists():
        conn = connect(_DB, Role.CORE)
        try:
            migrate(conn)
        finally:
            conn.close()
        seeded_db(_DB)
    return Ingestor(_DB, clock=lambda: 1_767_225_600_000)


@settings(max_examples=1000, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(items=st.lists(ITEM, max_size=3))
@example([{"user": "ravi", "time": "1970-01-01 00:00:00", "city": "Chennai", "success": True}])
@example(
    [{"user": "ravi", "time": "9999-12-31T23:59:59-14:00", "city": "Chennai", "success": True}]
)
def test_the_live_path_raises_only_documented_errors(items: list[Any]) -> None:
    try:
        out = _ingestor().store_live(items)
    except (LiveRejected, EventConflict) as exc:
        assert str(exc)
        return
    assert len(out.event_ids) == len(items)
