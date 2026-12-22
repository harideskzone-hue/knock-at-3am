"""CSV parsing for imports. Pure: bytes in, rows and rejections out.

Records follow RFC 4180 quoting (including line breaks inside quotes). `raw_text` is the exact
record without its final line ending and `line_no` is its first physical line. Nothing is
dropped silently: every record becomes a row or a rejection with a plain-English reason.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass

from engine.timeparse import ParsedTime, parse_time

MAX_BYTES = 50 * 1024 * 1024
MAX_ROWS = 1_000_000
MAX_RECORD_BYTES = 64 * 1024
MAX_COLUMNS = 64
MAX_TEXT = 256

_EOL = re.compile(r"\r\n|\n|\r")
_SEPARATORS = (",", ";", "\t")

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


def _refuse(message: str, delimiter: str = ",") -> ParseResult:
    return ParseResult(message, (), (), 0, 0, delimiter)


def _has_control(text: str) -> bool:
    return any(unicodedata.category(c) == "Cc" for c in text)


def _in_quotes_after(line: str, in_quotes: bool, d: str) -> bool:
    """Does a quoted field stay open at the end of this physical line?"""
    if '"' not in line:
        return in_quotes
    state = "Q" if in_quotes else "S"  # S field start, U unquoted, Q quoted, A after closing quote
    i, n = 0, len(line)
    while i < n:
        c = line[i]
        if state == "Q":
            if c == '"':
                if i + 1 < n and line[i + 1] == '"':
                    i += 1
                else:
                    state = "A"
        elif c == d:
            state = "S"
        elif state == "S" and c == '"':
            state = "Q"
        elif state in ("S", "A"):
            state = "U"
        i += 1
    return state == "Q"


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
    if not name:
        return "user is empty"
    if _has_control(name):
        return "user contains a control character"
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
        user_key=unicodedata.normalize("NFC", name.lower()),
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


def _records(text: str, d: str, max_record: int) -> Iterator[tuple[int, str, str | None]]:
    """Yield (line_no, raw_text, problem) for every record. `problem` is set for ones cut off."""
    n = len(text)
    rec_start, cursor, line_no, rec_line = 0, 0, 1, 1
    in_quotes = False
    for m in _EOL.finditer(text):
        in_quotes = _in_quotes_after(text[cursor : m.start()], in_quotes, d)
        if m.start() - rec_start > max_record:
            yield rec_line, text[rec_start : rec_start + max_record], "too long"
            in_quotes = False
            rec_start, cursor, line_no = m.end(), m.end(), line_no + 1
            rec_line = line_no
            continue
        line_no += 1
        cursor = m.end()
        if in_quotes:
            continue
        yield rec_line, text[rec_start : m.start()], None
        rec_start, rec_line = m.end(), line_no
    if rec_start < n:
        in_quotes = _in_quotes_after(text[cursor:n], in_quotes, d)
        tail_end = n
        if (
            in_quotes
        ):  # an unterminated record runs to the end; its final line ending is not part of it
            tail_end = (
                n - 2 if text.endswith("\r\n") else n - 1 if text.endswith(("\n", "\r")) else n
            )
        raw = text[rec_start:tail_end]
        if len(raw) > max_record:
            yield rec_line, raw[:max_record], "too long"
        else:
            yield rec_line, raw, "unterminated" if in_quotes else None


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
    records = _records(text, d, max_record_bytes)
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
        if problem == "unterminated":
            rejected.append(Rejection(line_no, raw, "a quote was opened but never closed"))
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
    return ParseResult(None, tuple(rows), tuple(rejected), count, ambiguous, d)
