"""Start the server: migrate, check the schema, load places, catch up the rules, then listen
on 127.0.0.1 only."""

from __future__ import annotations

import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import uvicorn

from server.alerts_store import catch_up
from server.app import create_app
from server.config import HOST, database_path, port
from server.db.connection import Role, connect
from server.db.migrate import MigrationError, migrate
from server.db.schema_check import verify_schema
from server.ingest import COMPANY_TZ
from server.places_seed import PlaceSeedError, seed_places


class StartupRefused(RuntimeError):
    pass


@dataclass
class Prepared:
    applied: list[int] = field(default_factory=list)
    caught_up: int = 0
    alerts_created: int = 0


def prepare_database(path: Path) -> Prepared:
    """Everything start-up does to the database. Refuses (StartupRefused) rather than guess."""
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(path, Role.CORE)
    try:
        try:
            applied = migrate(conn)
            problems = verify_schema(conn)
            if problems:
                raise StartupRefused(
                    "the database schema differs from the migrations:\n"
                    + "\n".join(f"  - {p}" for p in problems)
                )
            seed_places(conn)
        except (MigrationError, PlaceSeedError) as exc:
            raise StartupRefused(str(exc)) from exc
        # Records stored before these rules existed (or before this rule version) are checked
        # now, in one transaction. Running it twice adds nothing.
        found = catch_up(conn, tz=COMPANY_TZ, now=int(time.time() * 1000))
        return Prepared(applied, found.records_checked, found.created)
    finally:
        conn.close()


def uvicorn_config(db_path: Path) -> uvicorn.Config:
    # Open change streams never end by themselves: on stop, wait at most 2 seconds for them.
    return uvicorn.Config(
        create_app(db_path),
        host=HOST,
        port=port(),
        log_level="info",
        timeout_graceful_shutdown=2,
    )


def run() -> None:
    path = database_path()
    try:
        prepared = prepare_database(path)
    except StartupRefused as exc:
        print(f"refusing to start: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    if prepared.applied:
        print(f"applied migrations: {prepared.applied}")
    if prepared.caught_up:
        print(
            f"rules checked {prepared.caught_up} earlier records, "
            f"{prepared.alerts_created} new alerts"
        )
    uvicorn.Server(uvicorn_config(path)).run()


if __name__ == "__main__":
    run()
