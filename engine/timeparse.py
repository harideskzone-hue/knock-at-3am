"""Time parsing for imports: ISO 8601, 'YYYY-MM-DD HH:MM[:SS]' and day-first DD/MM/YYYY."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone, tzinfo
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_TAIL = r"(?::(\d{2})(?:[.,](\d{1,9}))?)?\s*(Z|[+-]\d{2}(?::?\d{2})?)?$"
_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[ T](\d{1,2}):(\d{2})" + _TAIL, re.IGNORECASE)
_DMY = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})[ T](\d{1,2}):(\d{2})" + _TAIL, re.IGNORECASE)
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_FORMATS = (
    "Use YYYY-MM-DD HH:MM[:SS], ISO 8601 with T, Z or an offset, or day-first DD/MM/YYYY HH:MM[:SS]"
)


@dataclass(frozen=True, slots=True)
class ParsedTime:
    ts_utc: int  # milliseconds since 1970-01-01 UTC
    ambiguous: bool  # a local time that occurs twice (clock change); the first was used


@dataclass(frozen=True, slots=True)
class TimeProblem:
    reason: str
    month_first: bool = False  # only valid read month-first: the whole file must be refused


@lru_cache(maxsize=32)
def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise ValueError(f"unknown time zone: {name!r}") from exc


def _offset(text: str) -> tzinfo | None:
    if text.upper() == "Z":
        return UTC
    sign = -1 if text[0] == "-" else 1
    digits = text[1:].replace(":", "")
    hours, minutes = int(digits[:2]), int(digits[2:4] or 0)
    if minutes > 59 or hours * 60 + minutes > 14 * 60:
        return None
    return timezone(sign * timedelta(hours=hours, minutes=minutes))


def parse_time(text: str, company_tz: str) -> ParsedTime | TimeProblem:
    zone = _zone(company_tz)
    t = text.strip()
    bad = TimeProblem(f"'{t}' is not a recognised time. {_FORMATS}.")
    m = _ISO.match(t)
    if m:
        year, month, day = int(m[1]), int(m[2]), int(m[3])
    else:
        m = _DMY.match(t)
        if not m:
            return bad
        day, month, year = int(m[1]), int(m[2]), int(m[3])
        if month > 12 and day <= 12:
            return TimeProblem(
                f"'{t}' can only be month-first (MM/DD/YYYY); VIZHI reads slash dates "
                "day-first (DD/MM/YYYY).",
                month_first=True,
            )
    hour, minute = int(m[4]), int(m[5])
    second = int(m[6] or 0)
    millis = int((m[7] or "0").ljust(3, "0")[:3])
    try:
        naive = datetime(year, month, day, hour, minute, second)
    except ValueError:
        return TimeProblem(f"'{t}' is not a real date and time.")
    if year < 1970:
        return TimeProblem(f"'{t}' is before 1970, which VIZHI cannot store.")
    try:
        return _to_utc(t, naive, m[8], millis, zone, company_tz)
    except (OverflowError, ValueError):
        # Only reachable at the very end of year 9999, where an offset or the company zone
        # moves the time past the largest date Python can hold.
        return TimeProblem(f"'{t}' is too far in the future to store.")


def _to_utc(
    t: str, naive: datetime, offset: str | None, millis: int, zone: ZoneInfo, company_tz: str
) -> ParsedTime | TimeProblem:
    ambiguous = False
    if offset:
        fixed = _offset(offset)
        if fixed is None:
            return TimeProblem(f"'{t}' has an offset outside -14:00 to +14:00.")
        aware = naive.replace(tzinfo=fixed)
    else:
        first = naive.replace(tzinfo=zone, fold=0)
        second_pass = naive.replace(tzinfo=zone, fold=1)
        if first.utcoffset() != second_pass.utcoffset():
            back = first.astimezone(UTC).astimezone(zone).replace(tzinfo=None)
            if back != naive:
                return TimeProblem(
                    f"'{t}' does not exist in {company_tz}: the clocks skipped it "
                    "at a clock change."
                )
            ambiguous = True  # happens twice; the first time is used
        aware = first
    seconds = (aware.astimezone(UTC) - _EPOCH) // timedelta(seconds=1)
    if seconds < 0:
        return TimeProblem(
            f"'{t}' is before 1970-01-01 00:00 UTC, which VIZHI cannot store"
            + ("." if offset else f" (it is read as {company_tz} time).")
        )
    return ParsedTime(seconds * 1000 + millis, ambiguous)
