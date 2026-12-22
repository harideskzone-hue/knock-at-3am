"""Storing imports and live records (blueprint section 8, B3).

One transaction per import or live request: it commits whole or leaves nothing. Writes wait for
the write lock; if they cannot get it they raise BusyError and store nothing. A record is never
reported stored unless its transaction committed.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Literal

from engine.csvparse import ParsedRow, parse_csv, parse_fields
from engine.ordering import OrderKey
from server.alerts_store import FUTURE_MS, RulesOutcome, apply_rules
from server.db import audit
from server.db.connection import Role, VizhiConnection, connect
from server.places_seed import load_matcher

COMPANY_TZ = "Asia/Kolkata"
WRITE_TIMEOUT_S = 30.0
SKIPPED = "already imported"
BUSY_MESSAGE = "not stored, send again"
LIVE_KEYS = ("user", "time", "city", "success", "event_id", "ip", "device_id", "session_id")
_OCC = 10  # width of the occurrence suffix of an encoded OrderKey


class IngestError(Exception):
    pass


class FileRefused(IngestError):
    """The whole file is refused (encoding, columns, limits, month-first dates). Nothing stored."""


class DuplicateFile(IngestError):
    def __init__(self, earlier_batch_id: int, earlier_name: str, imported_at: int) -> None:
        self.earlier_batch_id = earlier_batch_id
        super().__init__(
            f"This exact file was already imported as '{earlier_name}' "
            f"(import #{earlier_batch_id}). Nothing was stored."
        )


class RulesFailed(IngestError):
    """The rules could not run. The records were NOT stored: a stored record without its alerts
    must be impossible."""


class BusyError(IngestError):
    def __init__(self) -> None:
        super().__init__(BUSY_MESSAGE)


Overlap = Literal["ask", "skip", "keep_all"]
OVERLAP_CHOICES: tuple[str, ...] = ("ask", "skip", "keep_all")


class OverlapChoiceNeeded(IngestError):
    """The overlap rule would skip at least one FAILED login. Nothing is stored until the caller
    chooses "skip" or "keep_all" (Part A2): a wrongly skipped failure could hide an alert."""

    def __init__(self, records: int, rows_skipped: int, rows_skipped_failed: int) -> None:
        self.records = records
        self.rows_skipped = rows_skipped
        self.rows_skipped_failed = rows_skipped_failed
        super().__init__(
            f"{rows_skipped} row(s) look identical to records already stored, and "
            f"{rows_skipped_failed} of them are failed logins. Nothing was stored. Choose: skip "
            "them (they are copies from an overlapping export) or keep them all (they are "
            "separate events, for example failed logins in the same minute)."
        )


class LiveRejected(IngestError):
    """A live request had an invalid record. Nothing from the request was stored."""


class EventConflict(IngestError):
    """An event_id was reused for a different record."""


@dataclass(frozen=True, slots=True)
class ImportOutcome:
    batch_id: int | None  # None for a dry run
    file_name: str
    sha256: str
    records: int
    rows_ok: int
    rows_bad: int
    rows_skipped: int
    unknown_city: int
    ambiguous_times: int
    clock_problems: int
    dry_run: bool
    rows_skipped_failed: int = 0
    needs_choice: bool = False
    warnings: tuple[str, ...] = ()
    alerts_created: int = 0
    alerts_extended: int = 0

    def summary(self) -> str:
        head = "Preview (nothing stored): " if self.dry_run else ""
        text = (
            f"{head}{self.rows_ok} accepted, {self.rows_bad} rejected, "
            f"{self.rows_skipped} skipped as already imported, "
            f"{self.unknown_city} with an unknown city, out of {self.records} records."
        )
        if self.rows_skipped_failed:
            text += f" {self.rows_skipped_failed} of the skipped rows are failed logins."
        if self.needs_choice:
            text += " Choose skip or keep-all before importing."
        if self.rows_skipped:
            text += (
                " Skipped rows look identical to records already stored; use keep-all if they "
                "are separate events (for example, failed logins in the same minute)."
            )
        return text


@dataclass(frozen=True, slots=True)
class LiveOutcome:
    batch_id: int | None
    event_ids: list[int]
    duplicates: list[bool]
    clock_problems: int
    unknown_city: int = 0
    alerts: list[int] = field(default_factory=list)  # alerts created or extended
    records_evaluated: int = 0  # records the rules looked at (the new records' islands)


@dataclass
class _Content:
    base: int
    prior: int  # copies already stored WITHOUT an event_id (the overlap rule's m)
    seen: int = 0
    stored: int = 0


_Key = tuple[int, str, str, bool]


def _prefix(key: _Key) -> str:
    return OrderKey(key[0], key[1], key[2], key[3], 0).encode()[:-_OCC]


def _count(conn: sqlite3.Connection, key: _Key, only_without_event_id: bool) -> int:
    p = _prefix(key)
    sql = "SELECT count(*) FROM event WHERE order_key >= ? AND order_key < ?"
    if only_without_event_id:
        sql += " AND event_id IS NULL"
    return int(conn.execute(sql, (p, p + "\x7f")).fetchone()[0])


def _same_record(a: sqlite3.Row, row: ParsedRow) -> bool:
    return (a["ts_utc"], a["user_key"], a["city_raw"], bool(a["success"])) == (
        row.ts_utc,
        row.user_key,
        row.city_raw,
        row.success,
    )


class Ingestor:
    def __init__(
        self,
        db_path: Path,
        *,
        company_tz: str = COMPANY_TZ,
        write_timeout: float = WRITE_TIMEOUT_S,
        clock: Callable[[], int] | None = None,
        before_commit: Callable[[], None] | None = None,
        after_events: Callable[[], None] | None = None,
    ) -> None:
        self.db_path = Path(db_path)
        self.company_tz = company_tz
        self.write_timeout = write_timeout
        self._clock = clock or (lambda: int(time.time() * 1000))
        self._before_commit = before_commit
        self._after_events = after_events
        # Called after every COMMIT that stored something (the live stream's wake-up).
        self.after_commit: Callable[[], object] | None = None

    # -- plumbing ---------------------------------------------------------------------------
    def _open(self) -> VizhiConnection:
        return connect(self.db_path, Role.CORE, busy_timeout=self.write_timeout, create=False)

    @staticmethod
    def _begin(conn: sqlite3.Connection) -> None:
        try:
            conn.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            if "locked" in str(exc) or "busy" in str(exc):
                raise BusyError() from exc
            raise

    @staticmethod
    def _rollback(conn: sqlite3.Connection) -> None:
        if conn.in_transaction:
            conn.execute("ROLLBACK")

    def _rules(self, conn: sqlite3.Connection, event_ids: list[int], now: int) -> RulesOutcome:
        """Run the rules inside this transaction. Any failure stores nothing."""
        if self._after_events is not None:
            self._after_events()  # records written, alerts not yet: the test kill point
        try:
            return apply_rules(conn, event_ids, tz=self.company_tz, now=now)
        except Exception as exc:
            raise RulesFailed(
                f"the alert rules could not run ({type(exc).__name__}: {exc}); "
                "nothing was stored, send again"
            ) from exc

    def _commit(self, conn: sqlite3.Connection) -> None:
        if self._before_commit is not None:
            self._before_commit()
        conn.execute("COMMIT")
        if self.after_commit is not None:
            self.after_commit()

    # -- CSV import -------------------------------------------------------------------------
    def import_csv(
        self, data: bytes, file_name: str, *, overlap: Overlap = "ask", dry_run: bool = False
    ) -> ImportOutcome:
        if overlap not in OVERLAP_CHOICES:
            raise ValueError(f"overlap must be one of {OVERLAP_CHOICES}, not {overlap!r}")
        keep_all = overlap == "keep_all"
        parsed = parse_csv(data, self.company_tz)
        if parsed.file_error is not None:
            raise FileRefused(parsed.file_error)
        sha = hashlib.sha256(data).hexdigest()
        now = self._clock()
        conn = self._open()
        try:
            matcher = load_matcher(conn)
            self._begin(conn)
            try:
                earlier = conn.execute(
                    "SELECT id, file_name, imported_at FROM import_batch WHERE sha256 = ?", (sha,)
                ).fetchone()
                if earlier is not None:
                    raise DuplicateFile(earlier["id"], earlier["file_name"], earlier["imported_at"])

                states: dict[_Key, _Content] = {}
                known_ids: dict[str, sqlite3.Row | ParsedRow] = {}
                to_store: list[tuple[ParsedRow, int]] = []  # row, occurrence
                skipped: list[tuple[int, str, str]] = []
                skipped_failed = 0
                bad: list[tuple[int, str, str]] = [
                    (r.line_no, r.raw_text, r.reason) for r in parsed.rejected
                ]
                for row in parsed.rows:
                    key: _Key = (row.ts_utc, row.user_key, row.city_raw, row.success)
                    if row.event_id is not None:
                        prior = known_ids.get(row.event_id)
                        if prior is None:
                            prior = conn.execute(
                                "SELECT ts_utc, user_key, city_raw, success FROM event"
                                " WHERE event_id = ?",
                                (row.event_id,),
                            ).fetchone()
                        if prior is not None:
                            same = (
                                _same_record(prior, row)
                                if isinstance(prior, sqlite3.Row)
                                else (prior.ts_utc, prior.user_key, prior.city_raw, prior.success)
                                == key
                            )
                            if same:
                                skipped.append((row.line_no, row.raw_text, SKIPPED))
                            else:
                                bad.append(
                                    (
                                        row.line_no,
                                        row.raw_text,
                                        f"event_id '{row.event_id}' was already used for a "
                                        "different record",
                                    )
                                )
                            continue
                        known_ids[row.event_id] = row
                    st = states.get(key)
                    if st is None:
                        st = states[key] = _Content(
                            base=_count(conn, key, False), prior=_count(conn, key, True)
                        )
                    if row.event_id is None:
                        st.seen += 1
                        if not keep_all and st.seen <= st.prior:
                            skipped.append((row.line_no, row.raw_text, SKIPPED))
                            skipped_failed += not row.success
                            continue
                    to_store.append((row, st.base + st.stored))
                    st.stored += 1

                unknown = 0
                future = 0
                events: list[tuple[Any, ...]] = []
                for row, occ in to_store:
                    place_id = matcher.match(row.city_raw)
                    unknown += place_id is None
                    future += row.ts_utc > now + FUTURE_MS
                    events.append((row, occ, place_id))
                outcome = ImportOutcome(
                    batch_id=None,
                    file_name=file_name,
                    sha256=sha,
                    records=parsed.records,
                    rows_ok=len(to_store),
                    rows_bad=len(bad),
                    rows_skipped=len(skipped),
                    unknown_city=unknown,
                    ambiguous_times=parsed.ambiguous_times,
                    clock_problems=future,
                    dry_run=dry_run,
                    rows_skipped_failed=skipped_failed,
                    needs_choice=overlap == "ask" and skipped_failed > 0,
                    warnings=parsed.warnings,
                )
                if dry_run:
                    self._rollback(conn)
                    return outcome
                if outcome.needs_choice:
                    raise OverlapChoiceNeeded(parsed.records, len(skipped), skipped_failed)
                cur = conn.execute(
                    "INSERT INTO import_batch(file_name, sha256, rows_ok, rows_bad, rows_skipped,"
                    " imported_at) VALUES (?,?,?,?,?,?)",
                    (file_name, sha, outcome.rows_ok, outcome.rows_bad, outcome.rows_skipped, now),
                )
                batch_id = int(cur.lastrowid or 0)
                conn.executemany(
                    "INSERT INTO event(batch_id, line_no, raw_text, order_key, user_key, user_name,"
                    " ts_utc, received_at, city_raw, place_id, success, event_id, ip, device_id,"
                    " session_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        (
                            batch_id,
                            r.line_no,
                            r.raw_text,
                            OrderKey(r.ts_utc, r.user_key, r.city_raw, r.success, occ).encode(),
                            r.user_key,
                            r.user_name,
                            r.ts_utc,
                            now,
                            r.city_raw,
                            pid,
                            int(r.success),
                            r.event_id,
                            r.ip,
                            r.device_id,
                            r.session_id,
                        )
                        for r, occ, pid in events
                    ),
                )
                conn.executemany(
                    "INSERT INTO rejected_row(batch_id, line_no, raw_text, reason)"
                    " VALUES (?,?,?,?)",
                    ((batch_id, ln, raw, why) for ln, raw, why in sorted(bad + skipped)),
                )
                new_ids = [
                    r[0]
                    for r in conn.execute(
                        "SELECT id FROM event WHERE batch_id = ? ORDER BY id", (batch_id,)
                    )
                ]
                found = self._rules(conn, new_ids, now)
                audit.append(
                    conn,
                    ts=now,
                    actor="api",
                    action="import",
                    target=f"import_batch:{batch_id}",
                    detail=json.dumps(
                        {
                            "file_name": file_name,
                            "sha256": sha,
                            "records": outcome.records,
                            "rows_ok": outcome.rows_ok,
                            "rows_bad": outcome.rows_bad,
                            "rows_skipped": outcome.rows_skipped,
                            "unknown_city": unknown,
                            "ambiguous_times": parsed.ambiguous_times,
                            "clock_problems": future,
                            "overlap": overlap,
                            "rows_skipped_failed": skipped_failed,
                            "warnings": list(parsed.warnings),
                        },
                        sort_keys=True,
                    ),
                )
                self._commit(conn)
                return replace(
                    _with_batch(outcome, batch_id),
                    alerts_created=found.created,
                    alerts_extended=found.extended,
                )
            except BaseException:
                self._rollback(conn)
                raise
        finally:
            conn.close()

    # -- live records -----------------------------------------------------------------------
    def store_live(self, items: list[dict[str, Any]]) -> LiveOutcome:
        if not items:
            raise LiveRejected("no records were sent")
        now = self._clock()
        parsed: list[ParsedRow] = []
        for i, item in enumerate(items, start=1):
            result = self._parse_live(item, i)
            if isinstance(result, str):
                raise LiveRejected(f"item {i}: {result}")
            parsed.append(result)
        conn = self._open()
        try:
            matcher = load_matcher(conn)
            self._begin(conn)
            try:
                ids: list[int | None] = []
                dup: list[bool] = []
                fresh: list[tuple[int, ParsedRow]] = []
                batch_seen: dict[str, ParsedRow] = {}
                for i, row in enumerate(parsed):
                    key: _Key = (row.ts_utc, row.user_key, row.city_raw, row.success)
                    if row.event_id is not None:
                        stored = conn.execute(
                            "SELECT id, ts_utc, user_key, city_raw, success FROM event"
                            " WHERE event_id = ?",
                            (row.event_id,),
                        ).fetchone()
                        if stored is not None:
                            if not _same_record(stored, row):
                                raise EventConflict(
                                    f"item {i + 1}: event_id '{row.event_id}' was already used "
                                    "for a different record. Nothing was stored."
                                )
                            ids.append(int(stored["id"]))
                            dup.append(True)
                            continue
                        earlier = batch_seen.get(row.event_id)
                        if earlier is not None:
                            if (
                                earlier.ts_utc,
                                earlier.user_key,
                                earlier.city_raw,
                                earlier.success,
                            ) != key:
                                raise EventConflict(
                                    f"item {i + 1}: event_id '{row.event_id}' appears twice in "
                                    "this request with different content. Nothing was stored."
                                )
                            ids.append(None)  # resolved to the first one below
                            dup.append(True)
                            continue
                        batch_seen[row.event_id] = row
                    ids.append(None)
                    dup.append(False)
                    fresh.append((i, row))
                if not fresh:
                    self._rollback(conn)
                    return LiveOutcome(None, [int(x) for x in ids if x is not None], dup, 0)
                batch_id = int(
                    conn.execute(
                        "INSERT INTO import_batch(file_name, sha256, rows_ok, rows_bad,"
                        " rows_skipped, imported_at) VALUES (?,?,?,?,0,?)",
                        ("live", f"live:{uuid.uuid4()}", len(fresh), 0, now),
                    ).lastrowid
                    or 0
                )
                used: dict[_Key, int] = {}
                future = 0
                unknown = 0
                by_event_id: dict[str, int] = {}
                for i, row in fresh:
                    key = (row.ts_utc, row.user_key, row.city_raw, row.success)
                    if key not in used:
                        used[key] = _count(conn, key, False)
                    occ = used[key]
                    used[key] += 1
                    pid = matcher.match(row.city_raw)
                    unknown += pid is None
                    future += row.ts_utc > now + FUTURE_MS
                    cur = conn.execute(
                        "INSERT INTO event(batch_id, line_no, raw_text, order_key, user_key,"
                        " user_name, ts_utc, received_at, city_raw, place_id, success, event_id,"
                        " ip, device_id, session_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            batch_id,
                            i + 1,
                            row.raw_text,
                            OrderKey(
                                row.ts_utc, row.user_key, row.city_raw, row.success, occ
                            ).encode(),
                            row.user_key,
                            row.user_name,
                            row.ts_utc,
                            now,
                            row.city_raw,
                            pid,
                            int(row.success),
                            row.event_id,
                            row.ip,
                            row.device_id,
                            row.session_id,
                        ),
                    )
                    ids[i] = int(cur.lastrowid or 0)
                    if row.event_id is not None:
                        by_event_id[row.event_id] = ids[i] or 0
                for i, row in enumerate(parsed):
                    if ids[i] is None and row.event_id is not None:
                        ids[i] = by_event_id[row.event_id]
                found = self._rules(conn, [int(ids[i] or 0) for i, _ in fresh], now)
                audit.append(
                    conn,
                    ts=now,
                    actor="api",
                    action="live_event",
                    target=f"import_batch:{batch_id}",
                    detail=json.dumps(
                        {"records": len(fresh), "clock_problems": future}, sort_keys=True
                    ),
                )
                self._commit(conn)
                return LiveOutcome(
                    batch_id,
                    [int(x or 0) for x in ids],
                    dup,
                    future,
                    unknown,
                    found.alert_ids,
                    found.records_evaluated,
                )
            except BaseException:
                self._rollback(conn)
                raise
        finally:
            conn.close()

    def _parse_live(self, item: object, number: int) -> ParsedRow | str:
        if not isinstance(item, dict):
            return "each record must be an object"
        extra = sorted(set(item) - set(LIVE_KEYS))
        if extra:
            return f"unknown field(s): {', '.join(extra)}"
        missing = [k for k in ("user", "time", "city", "success") if k not in item]
        if missing:
            return f"missing field(s): {', '.join(missing)}"
        values: dict[str, str | None] = {}
        for k in LIVE_KEYS:
            v = item.get(k)
            if v is None:
                values[k] = None
            elif k == "success" and isinstance(v, bool):
                values[k] = "true" if v else "false"
            elif isinstance(v, str):
                values[k] = v
            else:
                return f"{k} must be text" + (" or true/false" if k == "success" else "")
        raw = json.dumps(item, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return parse_fields(
            user=values["user"] or "",
            time=values["time"] or "",
            city=values["city"] or "",
            success=values["success"] or "",
            event_id=values["event_id"],
            ip=values["ip"],
            device_id=values["device_id"],
            session_id=values["session_id"],
            company_tz=self.company_tz,
            line_no=number,
            raw_text=raw,
        )


def _with_batch(outcome: ImportOutcome, batch_id: int) -> ImportOutcome:
    return ImportOutcome(
        batch_id=batch_id,
        file_name=outcome.file_name,
        sha256=outcome.sha256,
        records=outcome.records,
        rows_ok=outcome.rows_ok,
        rows_bad=outcome.rows_bad,
        rows_skipped=outcome.rows_skipped,
        unknown_city=outcome.unknown_city,
        ambiguous_times=outcome.ambiguous_times,
        clock_problems=outcome.clock_problems,
        dry_run=outcome.dry_run,
        rows_skipped_failed=outcome.rows_skipped_failed,
        needs_choice=outcome.needs_choice,
        warnings=outcome.warnings,
    )


__all__ = [
    "BusyError",
    "DuplicateFile",
    "EventConflict",
    "FileRefused",
    "ImportOutcome",
    "Ingestor",
    "LiveOutcome",
    "LiveRejected",
    "OverlapChoiceNeeded",
    "RulesFailed",
]
