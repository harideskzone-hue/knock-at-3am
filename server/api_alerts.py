"""Phase 3 Part C: read alerts in the fixed-rule order "order-1", the overview, the records.

The order is computed when alerts are read and never stored. The cache (SnapshotCache) is used
only when the database holds exactly the rows it was built from, so it can never be stale.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from engine.alert_order import ORDER_NOTE, ORDER_VERSION
from engine.alerts import Rule
from engine.events import make_user_key
from engine.explain import plain_limits, plural, why_lines
from engine.ledger import LEDGER_VERSION, Evidence, LedgerError, alert_points, points
from engine.ledger_weights import FROZEN
from engine.new_country import RULE_ID as NEW_COUNTRY
from engine.new_country import notice_text
from server.alerts_store import FUTURE_MS, distance_not_checked, load_places
from server.alerts_view import Entry, SnapshotCache, ordered_snapshot, state_key
from server.api_ingest import ErrorBody, EventOut, event_out
from server.db.connection import Role, connect
from server.ingest import SKIPPED
from server.learned import OFF, LearnedCache, current_evidence
from server.notices import NoticeCache, current_notices
from server.reviews import released_records

RuleName = Literal["NIGHT", "BURST", "TWO_CITY"]
LevelName = Literal["High", "Medium", "Low"]
RULES: tuple[RuleName, ...] = ("BURST", "TWO_CITY", "NIGHT")
LEVEL_NAMES: tuple[LevelName, ...] = ("High", "Medium", "Low")
# The largest times taken in a query (UTC ms): the last stored millisecond (D54), and for the
# overview's `end` two days less, because its window runs to the end of a company day.
MAX_TS = 253_402_300_799_999  # 9999-12-31T23:59:59.999Z
MAX_END = 253_402_128_000_000  # 9999-12-30T00:00Z
MAX_DOTS = 6000  # above this many logins in the window, dots are combined (and the page says so)


class AlertItem(BaseModel):
    id: int
    alert_ids: list[int]
    rule: RuleName
    user_key: str
    user_name: str
    pair: list[int] | None
    first_ts: int
    last_ts: int
    first_local: str
    last_local: str
    record_count: int
    reason: str  # built again from the records the alert holds now
    fact: str  # the reason plus the facts that placed it (Phase 3.1); never stored
    position: int
    level: LevelName
    reasons: list[str]
    repeats: int
    two_rules: bool
    too_fast_kmh: float | None
    points: int | None = None  # learned order only: whole hundredths of a point, never a %
    still_learning: bool | None = None  # learned order only: fewer than 10 earlier logins


class Counts(BaseModel):
    by_rule: dict[str, int]
    by_level: dict[str, int]


class AlertList(BaseModel):
    total: int  # alerts matching the filters
    all_total: int  # alerts in the current view, before any filter
    offset: int
    limit: int
    sort: Literal["worst", "newest", "learned"]
    learning_off: str | None = None  # why the learned order was not used, if it was asked for
    items: list[AlertItem]
    counts: Counts  # for the current filters
    order_version: str
    order_note: str
    distance_not_checked: int
    company_time_zone: str
    newest_id: int  # the highest alert id in the current view (0 when empty): "New" marks


class AlertRecordRef(BaseModel):
    event_id: int
    seq: int
    role: Literal["trigger", "extension"]
    added_at: int


class StoredAlert(BaseModel):
    id: int
    alert_key: str
    reason: str
    trigger_event_id: int
    fired_ts: int
    created_at: int
    created_local: str  # company time
    params: dict[str, int | float | str | bool]
    rule_version: str
    records: list[AlertRecordRef]


class AlertNoteOut(BaseModel):
    id: int
    alert_id: int
    kind: Literal["merged_with", "late_record"]
    detail: str
    created_at: int


class RecordOut(EventOut):
    file_name: str
    local: str


class Statement(BaseModel):
    kind: Literal["observed", "calculated"]
    text: str


class LedgerRow(BaseModel):
    kind: str  # place, time, speed, failures, floor
    words: str
    hundredths: int


class LedgerOut(BaseModel):
    """The learned order's points for this alert: its strongest login's rows, which add up
    exactly to the total. A ranking scale, never a percentage or a chance of an attack."""

    version: str
    weights: dict[str, float]
    strongest_event_id: int
    strongest_local: str
    still_learning: bool
    earlier_logins: int
    held: bool
    rows: list[LedgerRow]
    total: int


class AlertDetail(AlertItem):
    ledger: LedgerOut | None = None
    learning_off: str | None = None
    records: list[RecordOut]
    guessed_by: list[RecordOut]
    alerts: list[StoredAlert]
    notes: list[AlertNoteOut]
    original_reasons: list[str]
    statements: list[Statement]  # observed facts, each said once
    why: list[str]  # calculated: why the level and place, without repeating the fact
    limits_text: list[str]  # the rule's limits in plain words (once per distinct set)
    order_version: str
    order_note: str
    company_time_zone: str


class Dot(BaseModel):
    id: int  # the record's id (the first record's when dots are combined): spreads it sideways
    ts: int
    day: str  # company-local date
    minute: int  # company-local minute of the day
    kind: Literal["success", "failure", "alert_success", "alert_failure"]
    count: int  # 1 unless dots are combined
    alert_id: int | None  # the highest-placed alert holding this record
    level: LevelName | None


class AlertMark(BaseModel):
    """An alert a dot belongs to, for the chart's tooltip and for clicks on overlapping dots."""

    id: int
    position: int
    level: LevelName
    rule: RuleName
    user_name: str


class Dots(BaseModel):
    days: list[str]  # the company calendar days shown, oldest first
    window_from: int  # UTC ms: company midnight starting the first day
    window_to: int  # UTC ms: the last millisecond of the last day
    before: int  # records earlier than the window
    after: int  # records later than the window
    earlier_end: int | None  # pass as `end` for the 30 days before (None: nothing earlier)
    later_end: int | None  # pass as `end` for the 30 days after (None: nothing later)
    combined: bool
    combined_note: str | None
    items: list[Dot]
    alerts: list[AlertMark]


class WorstItem(BaseModel):
    id: int
    position: int
    level: LevelName
    rule: RuleName
    user_key: str
    user_name: str
    last_local: str
    reason: str
    fact: str


class AlertCounts(BaseModel):
    total: int
    by_level: dict[str, int]
    by_rule: dict[str, int]


class NoticeOut(BaseModel):
    """A new-country-1 notice: a fixed rule beyond the three required ones. Not an alert."""

    rule: Literal["new-country-1"]
    user_key: str
    user_name: str
    event_id: int
    local: str  # company time
    city: str
    country: str
    earlier: int  # earlier successful logins at known places
    caught: bool  # the login is also in a required alert
    alert_id: int | None  # that alert, when caught
    text: str
    record: RecordOut


class Beyond(BaseModel):
    uncaught: int
    caught: int
    total: int
    offset: int
    line: str  # empty when there is no notice
    items: list[NoticeOut]  # one page: the uncaught first, then the caught; each in time order


class Overview(BaseModel):
    sentence: str
    records: int
    rejected_rows: int
    skipped_rows: int
    distance_not_checked: int
    clock_problems: int
    first_ts: int | None
    last_ts: int | None
    first_day: str | None  # company date of the first record
    last_day: str | None  # company date of the last record
    alerts: AlertCounts
    newest_id: int
    worst: list[WorstItem]
    dots: Dots
    order_note: str
    company_time_zone: str
    beyond: Beyond


class RecordPage(BaseModel):
    total: int
    items: list[RecordOut]


def _local(ts: int, tz: str) -> str:
    return datetime.fromtimestamp(ts // 1000, ZoneInfo(tz)).strftime("%Y-%m-%d %H:%M:%S")


def _day(ts: int, tz: str) -> date:
    return datetime.fromtimestamp(ts // 1000, ZoneInfo(tz)).date()


def _later_end(last_day: date, days: int, tz: str) -> int | None:
    """`end` for the next window, or None when it would pass the last time a query takes."""
    try:
        later = _midnight(last_day + timedelta(days=days + 1), tz) - 1
    except (OverflowError, ValueError):
        return None
    return later if later <= MAX_END else None


def _midnight(d: date, tz: str) -> int:
    """UTC ms of the first moment of company day d."""
    return int(datetime(d.year, d.month, d.day, tzinfo=ZoneInfo(tz)).timestamp() * 1000)


def _item(e: Entry, tz: str) -> AlertItem:
    v, p = e.view, e.placed
    return AlertItem(
        id=v.id,
        alert_ids=list(v.alert_ids),
        rule=v.rule,  # type: ignore[arg-type]
        user_key=v.user_key,
        user_name=v.user_name,
        pair=list(v.pair) if v.pair else None,
        first_ts=v.first_ts,
        last_ts=v.last_ts,
        first_local=_local(v.first_ts, tz),
        last_local=_local(v.last_ts, tz),
        record_count=len(v.record_ids),
        reason=v.reason,
        fact=e.fact,
        position=p.position,
        level=p.level,
        reasons=list(p.reasons),
        repeats=p.repeats,
        two_rules=p.two_rules,
        too_fast_kmh=None if p.too_fast_kmh is None else round(p.too_fast_kmh, 1),
    )


def _counts(entries: list[Entry]) -> Counts:
    rules = Counter(e.view.rule for e in entries)
    levels = Counter(e.placed.level for e in entries)
    return Counts(
        by_rule={r: rules.get(r, 0) for r in RULES},
        by_level={lv: levels.get(lv, 0) for lv in LEVEL_NAMES},
    )


def _record(row: sqlite3.Row, tz: str) -> RecordOut:
    return RecordOut(
        **event_out(row).model_dump(), file_name=row["file_name"], local=_local(row["ts_utc"], tz)
    )


RECORD_SQL = (
    "SELECT e.*, p.city AS place_city, b.file_name AS file_name FROM event e"
    " LEFT JOIN place p ON p.id = e.place_id JOIN import_batch b ON b.id = e.batch_id"
)


def _summary(e: Entry, places: dict[int, str]) -> str:
    """One plain clause for the overview sentence, from the alert's records."""
    v = e.view
    minutes = max(1, -(-(v.last_ts - v.first_ts) // 60_000))
    if v.rule == "TWO_CITY" and v.pair:
        a, b = (places.get(p, "?") for p in v.pair)
        return f"{a} and {b} within {minutes} minute{'s' if minutes != 1 else ''}"
    return v.reason[0].lower() + v.reason[1:]


def overview_sentence(entries: list[Entry], places: dict[int, str]) -> str:
    """The headline: how many High alerts from how many people, and where to start."""
    if not entries:
        return "No alerts yet."
    high = [e for e in entries if e.placed.level == "High"]
    first = entries[0]  # worst first: a High alert whenever there is one
    start = f"Start with {first.view.user_name}: {_summary(first, places)}."
    if high:
        people = len({e.view.user_key for e in high})
        return f"{plural(len(high), 'High alert')} from {plural(people, 'person')}. {start}"
    return f"No High alerts; {plural(len(entries), 'alert')} in all. {start}"


def _ledger(
    e: Entry, ev: dict[int, Evidence], off: str | None, tz: str, ts_of: dict[int, int]
) -> tuple[LedgerOut | None, str | None]:
    if off is not None:
        return None, off
    try:
        total, strongest = alert_points(e.view.record_ids, ev, FROZEN)
        x = ev[strongest]
        pts = points(x, FROZEN)
    except (LedgerError, KeyError, ArithmeticError) as exc:
        return None, OFF.format(why=str(exc) or type(exc).__name__)
    return (
        LedgerOut(
            version=LEDGER_VERSION,
            weights={
                "place": FROZEN.place,
                "time": FROZEN.time,
                "speed": FROZEN.speed,
                "failures": FROZEN.failures,
            },  # fmt: skip
            strongest_event_id=strongest,
            strongest_local=_local(ts_of[strongest], tz),
            still_learning=x.learning,
            earlier_logins=x.earlier_logins,
            held=x.held,
            rows=[LedgerRow(kind=r.kind, words=r.words, hundredths=r.hundredths) for r in pts.rows],
            total=total,
        ),
        None,
    )


def _learned(e: Entry, ev: dict[int, Evidence]) -> tuple[int, bool]:
    pts, strongest = alert_points(e.view.record_ids, ev, FROZEN)
    return pts, ev[strongest].learning


def beyond_line(uncaught: int, caught: int) -> str:
    if uncaught == 0 and caught == 0:
        return ""
    if uncaught == 0:
        return (
            f"Beyond the three rules: {plural(caught, 'login')} from a new country,"
            " all also in a required alert"
        )
    logins = "1 login" if uncaught == 1 else f"{uncaught} logins"
    return f"Beyond the three rules: {logins} from a new country that no required rule caught"


BEYOND_SHOWN = 20  # notices sent with the overview; the rest page through /api/notices


def _caught(conn: sqlite3.Connection, events: list[int]) -> dict[int, int]:
    """Event id -> the lowest stored required alert holding it (any stored id opens its group)."""
    return {
        r[0]: r[1]
        for r in conn.execute(
            "SELECT event_id, min(alert_id) FROM alert_event"
            " WHERE event_id IN (SELECT value FROM json_each(?)) GROUP BY event_id",
            (json.dumps(events),),
        )
    }


def build_beyond(
    conn: sqlite3.Connection,
    tz: str,
    cache: NoticeCache,
    user: str | None = None,
    limit: int = BEYOND_SHOWN,
    offset: int = 0,
) -> Beyond:
    """Counts of every notice, and one page of them: the uncaught first, then the caught."""
    key = state_key(conn)
    with cache.lock:
        hit = cache.ranked if cache.ranked_key == key else None
    if hit is None:
        found = current_notices(conn, tz, cache)
        caught = _caught(conn, [n.event_id for n in found])
        hit = [(n, caught.get(n.event_id)) for n in found]
        hit.sort(key=lambda x: x[1] is not None)  # stable: time order kept within each part
        with cache.lock:
            cache.ranked, cache.ranked_key = hit, key
    ranked = hit if user is None else [x for x in hit if x[0].user_key == make_user_key(user)]
    caught_n = sum(a is not None for _, a in ranked)
    page = ranked[offset : offset + limit]
    rows = {
        r["id"]: r
        for r in conn.execute(
            f"{RECORD_SQL} WHERE e.id IN (SELECT value FROM json_each(?))",  # noqa: S608
            (json.dumps([n.event_id for n, _ in page]),),
        )
    }
    items = []
    for n, alert in page:
        row = rows[n.event_id]
        city = row["place_city"] or row["city_raw"]
        items.append(
            NoticeOut(
                rule=NEW_COUNTRY,
                user_key=n.user_key,
                user_name=row["user_name"],
                event_id=n.event_id,
                local=_local(n.ts_utc, tz),
                city=city,
                country=n.country,
                earlier=n.earlier,
                caught=alert is not None,
                alert_id=alert,
                text=notice_text(
                    user_name=row["user_name"],
                    country=n.country,
                    city=city,
                    earlier=n.earlier,
                    caught=alert is not None,
                ),
                record=_record(row, tz),
            )
        )
    return Beyond(
        uncaught=len(ranked) - caught_n,
        caught=caught_n,
        total=len(ranked),
        offset=offset,
        line=beyond_line(len(ranked) - caught_n, caught_n),
        items=items,
    )


def build_alert_router(db_path: Path, tz: str, cache: SnapshotCache | None = None) -> APIRouter:
    router = APIRouter(prefix="/api")
    snapshot_cache = cache if cache is not None else SnapshotCache()
    notice_cache = NoticeCache()
    learned_cache = LearnedCache()

    def _open() -> sqlite3.Connection:
        return connect(db_path, Role.CORE, create=False)

    def _read(conn: sqlite3.Connection) -> list[Entry]:
        return ordered_snapshot(conn, tz, cache=snapshot_cache)

    @router.get("/alerts", response_model=AlertList)
    def list_alerts(
        rule: RuleName | None = None,
        level: LevelName | None = None,
        user: str | None = Query(None, max_length=256),
        since: int | None = Query(
            None, ge=0, le=MAX_TS, description="UTC ms; groups ending earlier are out"
        ),
        until: int | None = Query(
            None, ge=0, le=MAX_TS, description="UTC ms; groups starting later are out"
        ),
        sort: Literal["worst", "newest", "learned"] = Query(
            "worst", description="worst = order-1 (the default); learned = the learned order"
        ),
        limit: int = Query(50, ge=1, le=500),
        offset: int = Query(0, ge=0),
    ) -> AlertList:
        conn = _open()
        off: str | None = None
        ev: dict[int, Evidence] = {}
        try:
            conn.execute("BEGIN")
            entries = _read(conn)
            unchecked = distance_not_checked(conn)
            if sort == "learned":
                ev, off = current_evidence(conn, tz, learned_cache, released_records(conn, entries))
            conn.execute("ROLLBACK")
        finally:
            conn.close()
        chosen = [
            e
            for e in entries
            if (rule is None or e.view.rule == rule)
            and (level is None or e.placed.level == level)
            and (user is None or e.view.user_key == user)
            and (since is None or e.view.last_ts >= since)
            and (until is None or e.view.first_ts <= until)
        ]
        scored: dict[int, tuple[int, bool]] = {}
        if sort == "learned" and off is None:
            try:
                scored = {e.view.id: _learned(e, ev) for e in chosen}
            except (LedgerError, KeyError, ArithmeticError) as exc:
                off = OFF.format(why=str(exc) or type(exc).__name__)
        if sort == "newest":
            chosen = sorted(chosen, key=lambda e: (e.view.last_ts, e.view.id), reverse=True)
        elif scored:
            chosen = sorted(chosen, key=lambda e: (-scored[e.view.id][0], -e.view.last_ts,
                                                   e.view.id))  # fmt: skip
        page = chosen[offset : offset + limit]
        items = [_item(e, tz) for e in page]
        for it in items:
            if it.id in scored:
                it.points, it.still_learning = scored[it.id]
        return AlertList(
            total=len(chosen),
            all_total=len(entries),
            offset=offset,
            limit=limit,
            sort="worst" if off is not None else sort,
            learning_off=off,
            items=items,
            counts=_counts(chosen),
            order_version=ORDER_VERSION,
            order_note=ORDER_NOTE,
            distance_not_checked=unchecked,
            company_time_zone=tz,
            newest_id=max((e.view.id for e in entries), default=0),
        )

    @router.get(
        "/alerts/{alert_id}", response_model=AlertDetail, responses={404: {"model": ErrorBody}}
    )
    def get_alert(alert_id: int) -> AlertDetail:
        conn = _open()
        try:
            conn.execute("BEGIN")
            everything = _read(conn)
            entry = next((e for e in everything if alert_id in e.view.alert_ids), None)
            if entry is None:
                raise HTTPException(404, f"no alert #{alert_id}")
            ids = json.dumps(list(entry.view.alert_ids))
            stored = conn.execute(
                "SELECT * FROM alert WHERE id IN (SELECT value FROM json_each(?)) ORDER BY id",
                (ids,),
            ).fetchall()
            refs = conn.execute(
                "SELECT * FROM alert_event WHERE alert_id IN (SELECT value FROM json_each(?))"
                " ORDER BY alert_id, seq",
                (ids,),
            ).fetchall()
            notes = conn.execute(
                "SELECT * FROM alert_note WHERE alert_id IN (SELECT value FROM json_each(?))"
                " ORDER BY id",
                (ids,),
            ).fetchall()
            wanted = json.dumps(list(entry.view.record_ids) + list(entry.guessed_by))
            rows = {
                r["id"]: r
                for r in conn.execute(
                    # RECORD_SQL is a module constant; the ids are a bound parameter
                    f"{RECORD_SQL} WHERE e.id IN (SELECT value FROM json_each(?))",  # noqa: S608
                    (wanted,),
                )
            }
            ev, off = current_evidence(conn, tz, learned_cache, released_records(conn, everything))
            conn.execute("ROLLBACK")
        finally:
            conn.close()
        v = entry.view
        records = [_record(rows[i], tz) for i in v.record_ids]
        guessed = [_record(rows[i], tz) for i in entry.guessed_by]
        statements = _statements(records, guessed, tz)
        p = entry.placed
        why = why_lines(
            reasons=p.reasons,
            guessed=bool(entry.guessed_by),
            too_fast=p.too_fast_kmh is not None,
            repeats=p.repeats,
            user_name=v.user_name,
        )
        limits = list(
            dict.fromkeys(
                plain_limits(Rule(a["rule"]), json.loads(a["params_json"])) for a in stored
            )
        )
        ledger, off = _ledger(entry, ev, off, tz, {r.id: r.ts_utc for r in records})
        return AlertDetail(
            **_item(entry, tz).model_dump(),
            ledger=ledger,
            learning_off=off,
            records=records,
            guessed_by=guessed,
            alerts=[
                StoredAlert(
                    id=a["id"],
                    alert_key=a["alert_key"],
                    reason=a["reason"],
                    trigger_event_id=a["trigger_event_id"],
                    fired_ts=a["fired_ts"],
                    created_at=a["created_at"],
                    created_local=_local(a["created_at"], tz),
                    params=json.loads(a["params_json"]),
                    rule_version=a["rule_version"],
                    records=[
                        AlertRecordRef(
                            event_id=r["event_id"],
                            seq=r["seq"],
                            role=r["role"],
                            added_at=r["added_at"],
                        )
                        for r in refs
                        if r["alert_id"] == a["id"]
                    ],
                )
                for a in stored
            ],
            notes=[
                AlertNoteOut(
                    id=n["id"],
                    alert_id=n["alert_id"],
                    kind=n["kind"],
                    detail=n["detail"],
                    created_at=n["created_at"],
                )
                for n in notes
            ],
            original_reasons=list(v.original_reasons),
            statements=statements,
            why=why,
            limits_text=limits,
            order_version=ORDER_VERSION,
            order_note=ORDER_NOTE,
            company_time_zone=tz,
        )

    @router.get("/overview", response_model=Overview)
    def overview(
        days: int = Query(30, ge=1, le=3660, description="company calendar days shown"),
        end: int | None = Query(
            None,
            ge=0,
            le=MAX_END,
            description="UTC ms; the window ends with the company day holding it",
        ),
    ) -> Overview:
        conn = _open()
        try:
            conn.execute("BEGIN")
            entries = _read(conn)
            n_records, first, last = conn.execute(
                "SELECT count(*), min(ts_utc), max(ts_utc) FROM event"
            ).fetchone()
            # A mistyped year must not move the window: it ends at the latest record with no
            # clock problem (FUTURE_MS), or at the latest record when every record has one.
            sound = conn.execute(
                "SELECT ts_utc FROM event WHERE ts_utc <= received_at + ?"
                " ORDER BY ts_utc DESC LIMIT 1",
                (FUTURE_MS,),
            ).fetchone()
            if sound is not None:
                last = sound[0]
            rejected = conn.execute(
                "SELECT count(*) FROM rejected_row WHERE reason != ?", (SKIPPED,)
            ).fetchone()[0]
            skipped = conn.execute(
                "SELECT count(*) FROM rejected_row WHERE reason = ?", (SKIPPED,)
            ).fetchone()[0]
            unchecked = distance_not_checked(conn)
            clock = conn.execute(
                "SELECT count(*) FROM event WHERE ts_utc > received_at + ?", (FUTURE_MS,)
            ).fetchone()[0]
            place_names = {i: pp.city for i, pp in load_places(conn).items()}
            beyond = build_beyond(conn, tz, notice_cache)
            last_day = _day(end if end is not None else (last or 0), tz)
            first_day = last_day - timedelta(days=days - 1)
            frm = _midnight(first_day, tz)
            to = _midnight(last_day + timedelta(days=1), tz) - 1
            logins = conn.execute(
                "SELECT id, ts_utc, success FROM event WHERE ts_utc >= ? AND ts_utc <= ?"
                " ORDER BY ts_utc, id",
                (frm, to),
            ).fetchall()
            before = conn.execute("SELECT count(*) FROM event WHERE ts_utc < ?", (frm,)).fetchone()[
                0
            ]
            after = conn.execute("SELECT count(*) FROM event WHERE ts_utc > ?", (to,)).fetchone()[0]
            conn.execute("ROLLBACK")
        finally:
            conn.close()
        best: dict[int, Entry] = {}
        for e in entries:  # worst first: the first alert seen for a record is its highest
            for rid in e.view.record_ids:
                best.setdefault(rid, e)
        zone = ZoneInfo(tz)
        raw: list[_RawDot] = []
        # Local day and minute per 15-minute UTC block: every zone offset in use since 1970 is
        # a multiple of 15 minutes, so a block never crosses a local day or quarter-hour.
        day_of: dict[int, tuple[str, int]] = {}
        for rid, ts, ok in logins:
            block = ts // 900_000
            if block not in day_of:
                d = datetime.fromtimestamp(block * 900, zone)
                day_of[block] = (d.strftime("%Y-%m-%d"), d.hour * 60 + d.minute)
            day, base = day_of[block]
            hit = best.get(rid)
            kind = ("alert_" if hit else "") + ("success" if ok else "failure")
            raw.append(
                (
                    rid,
                    ts,
                    day,
                    base + (ts // 60_000) % 15,
                    kind,
                    1,
                    hit.view.id if hit else None,
                    hit.placed.level if hit else None,
                )
            )
        combined = len(raw) > MAX_DOTS
        note = None
        if combined:
            raw, note = _combine(raw)
        dots = [
            Dot(id=i, ts=t, day=dy, minute=m, kind=k, count=c, alert_id=a, level=lv)  # type: ignore[arg-type]
            for i, t, dy, m, k, c, a, lv in raw
        ]
        by_id = {e.view.id: e for e in entries}
        marks = [
            AlertMark(
                id=a,
                position=by_id[a].placed.position,
                level=by_id[a].placed.level,
                rule=by_id[a].view.rule,  # type: ignore[arg-type]
                user_name=by_id[a].view.user_name,
            )
            for a in sorted({d.alert_id for d in dots if d.alert_id is not None})
        ]
        levels = Counter(e.placed.level for e in entries)
        rules = Counter(e.view.rule for e in entries)
        return Overview(
            sentence=overview_sentence(entries, place_names),
            records=n_records,
            rejected_rows=rejected,
            skipped_rows=skipped,
            distance_not_checked=unchecked,
            clock_problems=clock,
            first_ts=first,
            last_ts=last,
            first_day=None if first is None else _day(first, tz).isoformat(),
            last_day=None if last is None else _day(last, tz).isoformat(),
            alerts=AlertCounts(
                total=len(entries),
                by_level={lv: levels.get(lv, 0) for lv in LEVEL_NAMES},
                by_rule={r: rules.get(r, 0) for r in RULES},
            ),
            newest_id=max((e.view.id for e in entries), default=0),
            worst=[
                WorstItem(
                    id=e.view.id,
                    position=e.placed.position,
                    level=e.placed.level,
                    rule=e.view.rule,  # type: ignore[arg-type]
                    user_key=e.view.user_key,
                    user_name=e.view.user_name,
                    last_local=_local(e.view.last_ts, tz),
                    reason=e.view.reason,
                    fact=e.fact,
                )
                for e in entries[:5]
            ],
            dots=Dots(
                days=[(first_day + timedelta(days=i)).isoformat() for i in range(days)],
                window_from=frm,
                window_to=to,
                before=before,
                after=after,
                earlier_end=frm - 1 if before else None,
                later_end=_later_end(last_day, days, tz) if after else None,
                combined=combined,
                combined_note=note,
                items=dots,
                alerts=marks,
            ),
            order_note=ORDER_NOTE,
            company_time_zone=tz,
            beyond=beyond,
        )

    @router.get("/notices", response_model=Beyond)
    def notices(
        user: str | None = Query(None, max_length=256),
        limit: int = Query(BEYOND_SHOWN, ge=1, le=500),
        offset: int = Query(0, ge=0),
    ) -> Beyond:
        """new-country-1 notices (a fixed rule beyond the three; never a required alert)."""
        conn = _open()
        try:
            conn.execute("BEGIN")
            return build_beyond(conn, tz, notice_cache, user, limit, offset)
        finally:
            conn.close()

    @router.get("/records", response_model=RecordPage)
    def records(
        since: int | None = Query(None, ge=0, le=MAX_TS),
        until: int | None = Query(None, ge=0, le=MAX_TS),
        limit: int = Query(100, ge=1, le=500),
        offset: int = Query(0, ge=0),
        user: str | None = Query(None, max_length=256, description="user key (lower case)"),
    ) -> RecordPage:
        where = "WHERE e.ts_utc >= ? AND e.ts_utc <= ?"
        args: list[object] = [since or 0, until or 2**62]
        if user is not None:
            where += " AND e.user_key = ?"
            args.append(make_user_key(user))
        conn = _open()
        try:
            total = conn.execute(
                f"SELECT count(*) FROM event e {where}",  # noqa: S608 - fixed text, bound values
                args,
            ).fetchone()[0]
            rows = conn.execute(
                # fixed text only; every value is bound
                f"{RECORD_SQL} {where} ORDER BY e.ts_utc, e.id LIMIT ? OFFSET ?",  # noqa: S608
                (*args, limit, offset),
            ).fetchall()
        finally:
            conn.close()
        return RecordPage(total=total, items=[_record(r, tz) for r in rows])

    return router


_RawDot = tuple[int, int, str, int, str, int, int | None, str | None]
_RANK = {"High": 0, "Medium": 1, "Low": 2}


def _combine(dots: list[_RawDot]) -> tuple[list[_RawDot], str]:
    """Many logins: one dot per (day, 15 minutes, kind), with a count. The alert link is the
    best-placed level among the combined records."""
    bins: dict[tuple[str, int, str], list[object]] = {}
    for rid, ts, day, minute, kind, _n, alert_id, level in dots:
        k = (day, minute // 15 * 15, kind)
        b = bins.get(k)
        if b is None:
            bins[k] = [rid, ts, day, k[1], kind, 1, alert_id, level]
            continue
        b[5] = int(b[5]) + 1  # type: ignore[call-overload]
        if level is not None and (b[7] is None or _RANK[level] < _RANK[str(b[7])]):
            b[6], b[7] = alert_id, level
    out: list[_RawDot] = [tuple(b) for b in bins.values()]  # type: ignore[misc]
    return out, (
        f"{len(dots):,} logins are drawn as {len(out):,} dots: logins of the same kind in the "
        "same 15 minutes of a day are combined into one dot."
    )


def _statements(records: list[RecordOut], guessed: list[RecordOut], tz: str) -> list[Statement]:
    """What was read from the records, said once. What VIZHI worked out is the fact, the why
    lines and the limits; the counts and distances are in the fact and the records table."""
    if len(records) == 1:
        span = f"One record, at {records[0].local} company time ({tz})."
    else:
        span = (
            f"First record {records[0].local}, last record {records[-1].local}, "
            f"company time ({tz})."
        )
    out = [Statement(kind="observed", text=span)]
    out += [
        Statement(
            kind="observed",
            text=f"Successful login from {r.city or r.city_raw} at {r.local} company time.",
        )
        for r in guessed
    ]
    return out
