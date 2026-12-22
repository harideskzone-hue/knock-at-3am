"""The ingestion API (B4). Writes need a custom header and a same-origin (or absent) Origin."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from server.alerts_store import FUTURE_MS
from server.db.connection import Role, connect
from server.ingest import (
    SKIPPED,
    BusyError,
    DuplicateFile,
    EventConflict,
    FileRefused,
    IngestError,
    Ingestor,
    LiveRejected,
    Overlap,
    OverlapChoiceNeeded,
    RulesFailed,
)

GUARD_HEADER = "X-VIZHI-Request"
MAX_EVENTS_PER_REQUEST = 10_000


class ImportResult(BaseModel):
    id: int | None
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
    summary: str
    rows_skipped_failed: int
    needs_choice: bool
    warnings: list[str]
    alerts_created: int
    alerts_extended: int


class ImportSummary(BaseModel):
    id: int
    file_name: str
    kind: Literal["file", "live"]
    sha256: str
    rows_ok: int
    rows_bad: int
    rows_skipped: int
    unknown_city: int
    imported_at: int


class LiveSummary(BaseModel):
    requests: int  # live requests that stored at least one record
    records: int  # records they stored


class ImportList(BaseModel):
    total: int  # imported files only
    items: list[ImportSummary]  # imported files only, newest first
    live: LiveSummary  # logins sent through POST /api/events, counted apart


class RejectedItem(BaseModel):
    id: int
    line_no: int
    raw_text: str
    reason: str
    kind: Literal["bad", "skipped"]


class RejectedPage(BaseModel):
    total: int
    items: list[RejectedItem]


class EventOut(BaseModel):
    id: int
    batch_id: int
    line_no: int
    raw_text: str
    user_name: str
    user_key: str
    ts_utc: int
    received_at: int
    city_raw: str
    city: str | None
    place_id: int | None
    success: bool
    event_id: str | None
    ip: str | None
    device_id: str | None
    session_id: str | None
    clock_problem: bool


class EventPage(BaseModel):
    total: int
    items: list[EventOut]


class LiveEventRef(BaseModel):
    id: int
    duplicate: bool


class LiveResult(BaseModel):
    batch_id: int | None
    events: list[LiveEventRef]
    clock_problems: int
    alerts: list[int]  # alerts created or extended by these records, already committed


class CityCount(BaseModel):
    city_raw: str
    count: int


class DataQuality(BaseModel):
    events: int
    imports: int
    live_requests: int
    rows_bad: int
    rows_skipped: int
    unknown_city_events: int
    unknown_cities: list[CityCount]
    clock_problems: int


class ErrorBody(BaseModel):
    detail: str
    needs_choice: bool = False
    records: int | None = None
    rows_skipped: int | None = None
    rows_skipped_failed: int | None = None


def require_same_origin_write(request: Request) -> None:
    """Every write needs the custom header (a web page on another site cannot add it without
    a CORS permission this server never grants) AND an Origin that is absent or this server."""
    if request.headers.get(GUARD_HEADER) != "1":
        raise HTTPException(403, f"writes need the {GUARD_HEADER}: 1 header")
    origin = request.headers.get("origin")
    if origin is not None:
        host = request.headers.get("host", "")
        if origin != f"{request.url.scheme}://{host}":
            raise HTTPException(403, "cross-origin writes are refused")
    site = request.headers.get("sec-fetch-site")
    if site is not None and site not in ("same-origin", "none"):
        raise HTTPException(403, "cross-origin writes are refused")


async def read_limited(request: Request, limit: int) -> bytes:
    """Read the body as a stream and stop as soon as it passes the limit."""
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > limit:
        raise HTTPException(413, f"the body is larger than the {limit} byte limit")
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > limit:
            raise HTTPException(413, f"the body is larger than the {limit} byte limit")
    return bytes(buf)


def _need_type(request: Request, want: str) -> None:
    got = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if got != want:
        raise HTTPException(415, f"send Content-Type: {want}")


def _fail(exc: IngestError) -> HTTPException:
    if isinstance(exc, RulesFailed):
        return HTTPException(500, str(exc))
    if isinstance(exc, BusyError):
        return HTTPException(503, str(exc))
    if isinstance(exc, DuplicateFile | EventConflict):
        return HTTPException(409, str(exc))
    if isinstance(exc, FileRefused | LiveRejected):
        return HTTPException(422, str(exc))
    return HTTPException(500, "unexpected ingestion error")  # pragma: no cover


def _open(db_path: Path) -> sqlite3.Connection:
    return connect(db_path, Role.CORE, create=False)


def event_out(r: sqlite3.Row) -> EventOut:
    return EventOut(
        id=r["id"],
        batch_id=r["batch_id"],
        line_no=r["line_no"],
        raw_text=r["raw_text"],
        user_name=r["user_name"],
        user_key=r["user_key"],
        ts_utc=r["ts_utc"],
        received_at=r["received_at"],
        city_raw=r["city_raw"],
        city=r["place_city"],
        place_id=r["place_id"],
        success=bool(r["success"]),
        event_id=r["event_id"],
        ip=r["ip"],
        device_id=r["device_id"],
        session_id=r["session_id"],
        clock_problem=r["ts_utc"] > r["received_at"] + FUTURE_MS,
    )


EVENT_SQL = "SELECT e.*, p.city AS place_city FROM event e LEFT JOIN place p ON p.id = e.place_id"


def build_router(
    db_path: Path, ingestor: Ingestor, max_import_bytes: int, max_event_bytes: int
) -> APIRouter:
    router = APIRouter(prefix="/api")
    write_errors: dict[int | str, dict[str, Any]] = {
        403: {"model": ErrorBody},
        500: {"model": ErrorBody},
        409: {"model": ErrorBody},
        413: {"model": ErrorBody},
        415: {"model": ErrorBody},
        422: {"model": ErrorBody},
        503: {"model": ErrorBody},
    }

    @router.post(
        "/imports",
        response_model=ImportResult,
        dependencies=[Depends(require_same_origin_write)],
        responses=write_errors,
    )
    async def post_import(
        request: Request,
        file_name: str = Query(min_length=1, max_length=255),
        overlap: Overlap = "ask",
        dry_run: bool = False,
    ) -> ImportResult | JSONResponse:
        _need_type(request, "text/csv")
        data = await read_limited(request, max_import_bytes)
        try:
            out = await run_in_threadpool(
                ingestor.import_csv, data, file_name, overlap=overlap, dry_run=dry_run
            )
        except OverlapChoiceNeeded as exc:
            body = ErrorBody(
                detail=str(exc),
                needs_choice=True,
                records=exc.records,
                rows_skipped=exc.rows_skipped,
                rows_skipped_failed=exc.rows_skipped_failed,
            )
            return JSONResponse(body.model_dump(), status_code=409)
        except IngestError as exc:
            raise _fail(exc) from exc
        return ImportResult(
            id=out.batch_id,
            file_name=out.file_name,
            sha256=out.sha256,
            records=out.records,
            rows_ok=out.rows_ok,
            rows_bad=out.rows_bad,
            rows_skipped=out.rows_skipped,
            unknown_city=out.unknown_city,
            ambiguous_times=out.ambiguous_times,
            clock_problems=out.clock_problems,
            dry_run=out.dry_run,
            summary=out.summary(),
            rows_skipped_failed=out.rows_skipped_failed,
            needs_choice=out.needs_choice,
            warnings=list(out.warnings),
            alerts_created=out.alerts_created,
            alerts_extended=out.alerts_extended,
        )

    @router.post(
        "/events",
        response_model=LiveResult,
        status_code=201,
        dependencies=[Depends(require_same_origin_write)],
        responses=write_errors,
    )
    async def post_events(request: Request) -> JSONResponse:
        _need_type(request, "application/json")
        data = await read_limited(request, max_event_bytes)
        try:
            doc = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise HTTPException(422, "the body is not valid UTF-8 JSON") from exc
        if isinstance(doc, dict) and set(doc) == {"events"}:
            doc = doc["events"]
        if isinstance(doc, dict):
            doc = [doc]
        if not isinstance(doc, list) or not doc:
            raise HTTPException(422, 'send one record, a list of records, or {"events": [...]}')
        if len(doc) > MAX_EVENTS_PER_REQUEST:
            raise HTTPException(413, f"at most {MAX_EVENTS_PER_REQUEST} records per request")
        try:
            out = await run_in_threadpool(ingestor.store_live, doc)
        except IngestError as exc:
            raise _fail(exc) from exc
        body = LiveResult(
            batch_id=out.batch_id,
            events=[
                LiveEventRef(id=i, duplicate=d)
                for i, d in zip(out.event_ids, out.duplicates, strict=True)
            ],
            clock_problems=out.clock_problems,
            alerts=out.alerts,
        )
        code = 201 if out.batch_id is not None else 200
        return JSONResponse(body.model_dump(), status_code=code)

    @router.get("/imports", response_model=ImportList)
    def list_imports(
        limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)
    ) -> ImportList:
        conn = _open(db_path)
        try:
            total = conn.execute(
                "SELECT count(*) FROM import_batch WHERE sha256 NOT LIKE 'live:%'"
            ).fetchone()[0]
            rows = conn.execute(
                "SELECT b.*, (SELECT count(*) FROM event e WHERE e.batch_id = b.id"
                " AND e.place_id IS NULL) AS unknown_city"
                " FROM import_batch b WHERE b.sha256 NOT LIKE 'live:%'"
                " ORDER BY b.id DESC LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
            live_requests, live_records = conn.execute(
                "SELECT count(*), coalesce(sum(rows_ok), 0) FROM import_batch"
                " WHERE sha256 LIKE 'live:%'"
            ).fetchone()
        finally:
            conn.close()
        return ImportList(
            total=total,
            items=[
                ImportSummary(
                    id=r["id"],
                    file_name=r["file_name"],
                    kind="live" if r["sha256"].startswith("live:") else "file",
                    sha256=r["sha256"],
                    rows_ok=r["rows_ok"],
                    rows_bad=r["rows_bad"],
                    rows_skipped=r["rows_skipped"],
                    unknown_city=r["unknown_city"],
                    imported_at=r["imported_at"],
                )
                for r in rows
            ],
            live=LiveSummary(requests=live_requests, records=live_records),
        )

    def _require_batch(conn: sqlite3.Connection, batch_id: int) -> None:
        if conn.execute("SELECT 1 FROM import_batch WHERE id = ?", (batch_id,)).fetchone() is None:
            raise HTTPException(404, f"no import #{batch_id}")

    @router.get("/imports/{batch_id}/rejected", response_model=RejectedPage)
    def rejected(
        batch_id: int,
        kind: Literal["all", "bad", "skipped"] = "all",
        limit: int = Query(100, ge=1, le=500),
        offset: int = Query(0, ge=0),
    ) -> RejectedPage:
        where = "batch_id = ?"
        if kind == "skipped":
            where += f" AND reason LIKE '{SKIPPED}%'"
        elif kind == "bad":
            where += f" AND reason NOT LIKE '{SKIPPED}%'"
        conn = _open(db_path)
        try:
            _require_batch(conn, batch_id)
            total = conn.execute(
                f"SELECT count(*) FROM rejected_row WHERE {where}", (batch_id,)
            ).fetchone()[0]
            rows = conn.execute(
                f"SELECT * FROM rejected_row WHERE {where} ORDER BY line_no, id LIMIT ? OFFSET ?",
                (batch_id, limit, offset),
            ).fetchall()
        finally:
            conn.close()
        return RejectedPage(
            total=total,
            items=[
                RejectedItem(
                    id=r["id"],
                    line_no=r["line_no"],
                    raw_text=r["raw_text"],
                    reason=r["reason"],
                    kind="skipped" if r["reason"].startswith(SKIPPED) else "bad",
                )
                for r in rows
            ],
        )

    @router.get("/imports/{batch_id}/events", response_model=EventPage)
    def import_events(
        batch_id: int, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)
    ) -> EventPage:
        conn = _open(db_path)
        try:
            _require_batch(conn, batch_id)
            total = conn.execute(
                "SELECT count(*) FROM event WHERE batch_id = ?", (batch_id,)
            ).fetchone()[0]
            rows = conn.execute(
                f"{EVENT_SQL} WHERE e.batch_id = ? ORDER BY e.line_no, e.id LIMIT ? OFFSET ?",
                (batch_id, limit, offset),
            ).fetchall()
        finally:
            conn.close()
        return EventPage(total=total, items=[event_out(r) for r in rows])

    @router.get(
        "/events/{event_id}", response_model=EventOut, responses={404: {"model": ErrorBody}}
    )
    def get_event(event_id: int) -> EventOut:
        conn = _open(db_path)
        try:
            row = conn.execute(f"{EVENT_SQL} WHERE e.id = ?", (event_id,)).fetchone()
        finally:
            conn.close()
        if row is None:
            raise HTTPException(404, f"no event #{event_id}")
        return event_out(row)

    @router.get("/data-quality", response_model=DataQuality)
    def data_quality() -> DataQuality:
        conn = _open(db_path)
        try:

            def one(sql: str) -> int:
                return int(conn.execute(sql).fetchone()[0])

            cities = conn.execute(
                "SELECT city_raw, count(*) AS n FROM event WHERE place_id IS NULL"
                " GROUP BY city_raw ORDER BY n DESC, city_raw LIMIT 20"
            ).fetchall()
            return DataQuality(
                events=one("SELECT count(*) FROM event"),
                imports=one("SELECT count(*) FROM import_batch WHERE sha256 NOT LIKE 'live:%'"),
                live_requests=one("SELECT count(*) FROM import_batch WHERE sha256 LIKE 'live:%'"),
                rows_bad=one(
                    f"SELECT count(*) FROM rejected_row WHERE reason NOT LIKE '{SKIPPED}%'"
                ),
                rows_skipped=one(
                    f"SELECT count(*) FROM rejected_row WHERE reason LIKE '{SKIPPED}%'"
                ),
                unknown_city_events=one("SELECT count(*) FROM event WHERE place_id IS NULL"),
                unknown_cities=[CityCount(city_raw=r["city_raw"], count=r["n"]) for r in cities],
                clock_problems=one(
                    f"SELECT count(*) FROM event WHERE ts_utc > received_at + {FUTURE_MS}"
                ),
            )
        finally:
            conn.close()

    return router
