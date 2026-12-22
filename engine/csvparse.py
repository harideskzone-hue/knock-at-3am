"""CSV parsing for imports. Pure: bytes in, rows and rejections out.

A record is always ONE physical line (line breaks inside quotes are not supported), so a bad
line is rejected alone and never swallows the lines after it. Quoting follows RFC 4180 within
the line. `raw_text` is the exact line without its line ending and `line_no` its line number.
Nothing is dropped silently: every record becomes a row or a rejection with a plain-English reason.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass

from engine.events import make_user_key
from engine.timeparse import ParsedTime, parse_time

MAX_BYTES = 50 * 1024 * 1024
MAX_ROWS = 1_000_000
MAX_RECORD_BYTES = 64 * 1024
MAX_COLUMNS = 64
MAX_TEXT = 256

_EOL = re.compile(r"\r\n|\n|\r")
_SEPARATORS = (",", ";", "\t")
_SLASH = re.compile(r"^\s*(\d{1,2})/(\d{1,2})/(\d{4})")
_MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]

_ALIASES: dict[str, tuple[str, ...]] = {
    "user": ("user", "username", "user_name", "userid", "user_id", "account", "login", "name"),
    "time": (
        "time",
        "timestamp",
        "datetime",
        "date_time",
        "date",
        "login_time",
        "event_time",
        "ts",
        "when",
    ),
    "city": ("city", "location", "place", "town"),
    "success": ("success", "status", "result", "outcome", "succeeded", "ok"),
    "event_id": ("event_id", "eventid"),
    "ip": ("ip", "ip_address", "ipaddress", "source_ip"),
    "device_id": ("device_id", "deviceid", "device"),
    "session_id": ("session_id", "sessionid", "session"),
}
_CANON = {alias: canon for canon, names in _ALIASES.items() for alias in names}
_REQUIRED = ("user", "time", "city", "success")
_TRUE = {"true", "t", "yes", "y", "1", "success", "successful", "succeeded", "ok", "pass", "passed"}
_FALSE = {"false", "f", "no", "n", "0", "fail", "failed", "failure", "denied", "error"}


@dataclass(frozen=True, slots=True)
class ParsedRow:
    line_no: int
    raw_text: str
    user_name: str
    user_key: str
    ts_utc: int
    city_raw: str
    success: bool
    event_id: str | None
    ip: str | None
    device_id: str | None
    session_id: str | None
    ambiguous_time: bool


@dataclass(frozen=True, slots=True)
class Rejection:
    line_no: int
    raw_text: str
    reason: str


@dataclass(frozen=True, slots=True)
class ParseResult:
    file_error: str | None
    rows: tuple[ParsedRow, ...]
    rejected: tuple[Rejection, ...]
    records: int  # data records after the header (rows + rejected)
    ambiguous_times: int
    delimiter: str
    warnings: tuple[str, ...] = ()


def _refuse(message: str, delimiter: str = ",") -> ParseResult:
    return ParseResult(message, (), (), 0, 0, delimiter)


# Invisible or direction-changing characters make two different names look the same.
_LOOK_ALIKE = frozenset(
    "\u200b\u2060\ufeff\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
)


def _look_alike(text: str) -> str | None:
    for c in text:
        if c in _LOOK_ALIKE:
            return f"U+{ord(c):04X}"
    return None


def _has_control(text: str) -> bool:
    return any(unicodedata.category(c) == "Cc" for c in text)


def _fields(record: str, d: str) -> list[str] | str:
    """Split one record into fields, or return the reason it is malformed."""
    if '"' not in record:
        return record.split(d)
    out: list[str] = []
    i, n = 0, len(record)
    while True:
        if i < n and record[i] == '"':
            i += 1
            buf: list[str] = []
            while True:
                if i >= n:
                    return "a quote was opened but never closed"
                if record[i] == '"':
                    if i + 1 < n and record[i + 1] == '"':
                        buf.append('"')
                        i += 2
                        continue
                    i += 1
                    break
                buf.append(record[i])
                i += 1
            out.append("".join(buf))
            if i < n and record[i] != d:
                return "text follows a closing quote"
        else:
            j = record.find(d, i)
            piece = record[i:] if j < 0 else record[i:j]
            if '"' in piece:
                return "a quote appears inside an unquoted value"
            out.append(piece)
            i = n if j < 0 else j
        if i >= n:
            return out
        i += 1  # skip the separator
        if i >= n:  # separator was last: one more, empty, field
            out.append("")
            return out


def _detect_separator(first_line: str) -> str:
    counts = {d: 0 for d in _SEPARATORS}
    quoted = False
    for c in first_line:
        if c == '"':
            quoted = not quoted
        elif not quoted and c in counts:
            counts[c] += 1
    best = max(_SEPARATORS, key=lambda d: counts[d])
    return best if counts[best] else ","


def _clean_optional(name: str, value: str | None) -> str | None | tuple[str]:
    if value is None:
        return None
    v = value.strip()
    if not v:
        return None
    if _has_control(v):
        return (f"{name} contains a control character",)
    if len(v) > MAX_TEXT:
        return (f"{name} is longer than {MAX_TEXT} characters",)
    return v


def parse_fields(
    *,
    user: str,
    time: str,
    city: str,
    success: str,
    event_id: str | None = None,
    ip: str | None = None,
    device_id: str | None = None,
    session_id: str | None = None,
    company_tz: str,
    line_no: int,
    raw_text: str,
) -> ParsedRow | str:
    """Validate one record's fields. Returns the row, or the reason it is rejected."""
    name = unicodedata.normalize("NFC", user).strip()
    user_key = make_user_key(name)
    if not user_key:
        return "user is empty"
    if _has_control(name):
        return "user contains a control character"
    hidden = _look_alike(name)
    if hidden:
        return f"user contains an invisible or direction-changing character ({hidden})"
    if len(name) > MAX_TEXT:
        return f"user is longer than {MAX_TEXT} characters"
    parsed = parse_time(time, company_tz)
    if not isinstance(parsed, ParsedTime):
        return parsed.reason
    place = city.strip()
    if not place:
        return "city is empty"
    if _has_control(place):
        return "city contains a control character"
    hidden = _look_alike(place)
    if hidden:
        return f"city contains an invisible or direction-changing character ({hidden})"
    if len(place) > MAX_TEXT:
        return f"city is longer than {MAX_TEXT} characters"
    flag = success.strip().lower()
    if flag in _TRUE:
        ok = True
    elif flag in _FALSE:
        ok = False
    else:
        return f"success value '{success.strip()}' is not recognised (use true/false, yes/no, 1/0)"
    extras: dict[str, str | None] = {}
    for key, value in (
        ("event_id", event_id),
        ("ip", ip),
        ("device_id", device_id),
        ("session_id", session_id),
    ):
        cleaned = _clean_optional(key, value)
        if isinstance(cleaned, tuple):
            return cleaned[0]
        extras[key] = cleaned
    return ParsedRow(
        line_no=line_no,
        raw_text=raw_text,
        user_name=name,
        user_key=user_key,
        ts_utc=parsed.ts_utc,
        city_raw=place,
        success=ok,
        event_id=extras["event_id"],
        ip=extras["ip"],
        device_id=extras["device_id"],
        session_id=extras["session_id"],
        ambiguous_time=parsed.ambiguous,
    )


def _decode(data: bytes) -> str | ParseResult:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return _refuse("The file is UTF-16. VIZHI reads UTF-8 only; re-save it as UTF-8.")
    if b"\x00" in data:
        return _refuse(
            "The file contains NUL bytes, so it looks like a binary file. Use UTF-8 text."
        )
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        return _refuse(
            f"The file is not valid UTF-8 (the byte at position {exc.start} is not). "
            "Re-save it as UTF-8 and try again."
        )


def _records(text: str, max_record: int) -> Iterator[tuple[int, str, str | None]]:
    """Yield (line_no, raw_text, problem). A record is always ONE physical line, so a bad line
    can never swallow the lines after it. A final line ending does not start another record."""
    pos, line_no, n = 0, 1, len(text)
    for m in _EOL.finditer(text):
        raw = text[pos : m.start()]
        yield (
            (line_no, raw[:max_record], "too long")
            if len(raw) > max_record
            else (line_no, raw, None)
        )
        pos, line_no = m.end(), line_no + 1
    if pos < n:
        raw = text[pos:]
        yield (
            (line_no, raw[:max_record], "too long")
            if len(raw) > max_record
            else (line_no, raw, None)
        )


def parse_csv(
    data: bytes,
    company_tz: str = "Asia/Kolkata",
    *,
    max_bytes: int = MAX_BYTES,
    max_rows: int = MAX_ROWS,
    max_record_bytes: int = MAX_RECORD_BYTES,
    max_columns: int = MAX_COLUMNS,
) -> ParseResult:
    parse_time("2026-01-01 00:00", company_tz)  # an unknown time zone is a ValueError, up front
    if len(data) > max_bytes:
        return _refuse("The file is larger than the 50 MB limit.")
    decoded = _decode(data)
    if isinstance(decoded, ParseResult):
        return decoded
    text = decoded
    if not text.strip():
        return _refuse("The file is empty.")

    first = _EOL.search(text)
    d = _detect_separator(text[: first.start()] if first else text)
    records = _records(text, max_record_bytes)
    try:
        header_line, header_raw, header_problem = next(records)
    except StopIteration:  # pragma: no cover - text is not blank
        return _refuse("The file is empty.", d)
    header = _fields(header_raw, d) if header_problem is None else header_problem
    if isinstance(header, str):
        return _refuse(f"The header line is not valid: {header}.", d)
    if len(header) > max_columns:
        return _refuse(f"The file has more than 64 columns ({len(header)}).", d)

    index: dict[str, int] = {}
    seen: dict[str, str] = {}
    for pos, raw_name in enumerate(header):
        key = re.sub(r"[\s\-]+", "_", raw_name.strip().lower())
        canon = _CANON.get(key)
        if canon is None:
            continue
        if canon in index:
            return _refuse(
                f"The columns '{seen[canon]}' and '{raw_name.strip()}' both mean '{canon}', "
                f"so the file has {canon} twice. Keep one of them.",
                d,
            )
        index[canon] = pos
        seen[canon] = raw_name.strip()
    missing = [c for c in _REQUIRED if c not in index]
    if missing:
        found = ", ".join(h.strip() for h in header)
        return _refuse(
            "Required columns are user, time, city and success (common alternative names are "
            f"accepted). Columns found: {found}. Required column(s) missing: {', '.join(missing)}.",
            d,
        )

    rows: list[ParsedRow] = []
    rejected: list[Rejection] = []
    count = 0
    ambiguous = 0
    month_first: tuple[int, str] | None = None
    slash_total = 0
    slash_clear = 0  # slash dates that can only be day-first
    slash_example: str | None = None
    width = len(header)

    def get(parts: list[str], name: str) -> str | None:
        return parts[index[name]] if name in index else None

    for line_no, raw, problem in records:
        count += 1
        if count > max_rows:
            return _refuse("The file has more than 1,000,000 rows.", d)
        if problem == "too long":
            rejected.append(Rejection(line_no, raw, "the record is longer than the 64 KB limit"))
            continue
        if not raw.strip():
            rejected.append(Rejection(line_no, raw, "blank line"))
            continue
        parts = _fields(raw, d)
        if isinstance(parts, str):
            rejected.append(Rejection(line_no, raw, parts))
            continue
        if len(parts) != width:
            rejected.append(
                Rejection(line_no, raw, f"expected {width} fields but found {len(parts)} fields")
            )
            continue
        sm = _SLASH.match(parts[index["time"]])
        if sm:
            slash_total += 1
            if int(sm[1]) > 12 or int(sm[2]) > 12:
                slash_clear += 1
            elif slash_example is None:
                slash_example = parts[index["time"]].strip()
        result = parse_fields(
            user=parts[index["user"]],
            time=parts[index["time"]],
            city=parts[index["city"]],
            success=parts[index["success"]],
            event_id=get(parts, "event_id"),
            ip=get(parts, "ip"),
            device_id=get(parts, "device_id"),
            session_id=get(parts, "session_id"),
            company_tz=company_tz,
            line_no=line_no,
            raw_text=raw,
        )
        if isinstance(result, str):
            if month_first is None and "can only be month-first" in result:
                month_first = (line_no, parts[index["time"]].strip())
            rejected.append(Rejection(line_no, raw, result))
        else:
            ambiguous += result.ambiguous_time
            rows.append(result)
    if month_first is not None:
        return _refuse(
            f"line {month_first[0]}: '{month_first[1]}' is only valid month-first (MM/DD/YYYY). "
            "VIZHI reads slash dates day-first (DD/MM/YYYY) and never mixes the two, so the whole "
            "file was refused and nothing was imported. Re-export with DD/MM/YYYY or ISO "
            "(YYYY-MM-DD) dates.",
            d,
        )
    if count == 0:
        return _refuse("The file has a header but no records.", d)
    warnings: list[str] = []
    if slash_total and slash_clear == 0 and slash_example is not None:
        sm = _SLASH.match(slash_example)
        assert sm is not None  # noqa: S101 - matched when it was recorded
        warnings.append(
            f"All {slash_total} slash date(s) in this file could be read either way "
            "(day/month or month/day). They were read day-first, for example "
            f"'{slash_example}' as {int(sm[1])} {_MONTHS[int(sm[2]) - 1]} {sm[3]}. "
            "If this file is month-first, these dates are wrong: do not rely on them."
        )
    return ParseResult(None, tuple(rows), tuple(rejected), count, ambiguous, d, tuple(warnings))
