"""The FastAPI app: health, ingestion, alerts, overview and the live change stream."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from engine.csvparse import MAX_BYTES
from server.alerts_view import SnapshotCache, ordered_snapshot
from server.api_alerts import build_alert_router
from server.api_cases import build_cases_router
from server.api_challenge import build_challenge_router
from server.api_ingest import build_router
from server.api_people import build_people_router
from server.config import ALLOWED_HOSTS, CONTENT_SECURITY_POLICY, VERSION, WEB_DIST
from server.db.connection import DatabaseMissing, Role, connect
from server.db.migrate import current_version, expected_schema_version
from server.db.schema_check import verify_schema
from server.ingest import COMPANY_TZ, WRITE_TIMEOUT_S, Ingestor
from server.stream import ChangeNotifier

MAX_EVENT_BYTES = 5 * 1024 * 1024


class DatabaseStatus(BaseModel):
    status: Literal["ok", "error"]
    detail: str | None


class HealthResponse(BaseModel):
    version: str
    schema_version: int | None
    database: DatabaseStatus


def check_database(path: Path) -> HealthResponse:
    """Look at the real database. Never creates it, never hides a problem."""
    if not path.is_file():
        return _error(None, f"database file is missing: {path.name}")
    try:
        conn = connect(path, Role.CORE, create=False)
    except Exception as exc:
        return _error(None, f"cannot open database: {exc}")
    try:
        conn.execute("SELECT 1").fetchone()
        have = current_version(conn)
        drift = verify_schema(conn) if have == expected_schema_version() else []
    except Exception as exc:
        return _error(None, f"database query failed: {exc}")
    finally:
        conn.close()
    want = expected_schema_version()
    if have > want:
        return _error(have, f"database schema version {have} is newer than this code ({want})")
    if have != want:
        return _error(have, f"schema version is {have}, expected {want}: run the migrations")
    if drift:
        return _error(have, "schema differs from the migrations: " + "; ".join(drift))
    return HealthResponse(
        version=VERSION, schema_version=have, database=DatabaseStatus(status="ok", detail=None)
    )


def _error(schema_version: int | None, detail: str) -> HealthResponse:
    return HealthResponse(
        version=VERSION,
        schema_version=schema_version,
        database=DatabaseStatus(status="error", detail=detail),
    )


def create_app(
    db_path: Path,
    web_dist: Path | None = WEB_DIST,
    *,
    write_timeout_s: float = WRITE_TIMEOUT_S,
    max_import_bytes: int = MAX_BYTES,
    max_event_bytes: int = MAX_EVENT_BYTES,
    ingestor: Ingestor | None = None,
) -> FastAPI:
    notifier = ChangeNotifier(db_path)
    cache = SnapshotCache()

    def _warm() -> None:
        """Build the ordered view once at start-up, so the first reader does not wait."""
        if not db_path.is_file():
            return
        try:
            conn = connect(db_path, Role.CORE, create=False)
        except Exception:  # noqa: BLE001 - a missing database is reported by /api/health
            return
        try:
            ordered_snapshot(conn, COMPANY_TZ, cache=cache)
        except Exception:  # noqa: S110 - a broken database is reported by /api/health
            pass
        finally:
            conn.close()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await asyncio.to_thread(_warm)
        await notifier.start()
        try:
            yield
        finally:
            await notifier.stop()

    # Interactive docs load scripts from a CDN, so they are off. The schema stays available.
    app = FastAPI(
        title="VIZHI",
        version=VERSION,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.state.notifier = notifier
    app.state.cache = cache
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(ALLOWED_HOSTS))

    @app.exception_handler(DatabaseMissing)
    async def database_missing(_request: Request, exc: DatabaseMissing) -> JSONResponse:
        # Never recreated by a request: only start-up prepares a database.
        return JSONResponse({"detail": f"{exc}; nothing was read or stored"}, status_code=500)

    @app.middleware("http")
    async def security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get(
        "/api/health",
        response_model=HealthResponse,
        responses={503: {"model": HealthResponse, "description": "Database not usable"}},
    )
    def health() -> JSONResponse:
        result = check_database(db_path)
        code = 200 if result.database.status == "ok" else 503
        return JSONResponse(result.model_dump(), status_code=code)

    writer = ingestor or Ingestor(db_path, write_timeout=write_timeout_s)
    writer.after_commit = notifier.wake
    app.include_router(build_router(db_path, writer, max_import_bytes, max_event_bytes))
    view_cache = cache if cache is not None else SnapshotCache()
    app.include_router(build_alert_router(db_path, COMPANY_TZ, view_cache))
    app.include_router(build_cases_router(db_path, COMPANY_TZ, view_cache))
    app.include_router(build_people_router(db_path, COMPANY_TZ))
    app.include_router(build_challenge_router(db_path, COMPANY_TZ))

    @app.get(
        "/api/stream",
        response_class=StreamingResponse,
        responses={200: {"content": {"text/event-stream": {}}}},
    )
    async def stream(request: Request) -> StreamingResponse:
        """Server-sent events: `hello` on connect, then `changed` after each commit. A hint
        only: after any reconnect the page fetches again from the database."""
        return StreamingResponse(
            notifier.events(request.is_disconnected),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    if web_dist is not None and web_dist.is_dir():
        app.mount("/", StaticFiles(directory=web_dist, html=True), name="web")
    return app
