"""Start the server: migrate the database, then listen on 127.0.0.1 only."""

from __future__ import annotations

import sys
from pathlib import Path

import uvicorn

from server.app import create_app
from server.config import HOST, database_path, port
from server.db.connection import Role, connect
from server.db.migrate import MigrationError, migrate
from server.db.schema_check import verify_schema
from server.places_seed import PlaceSeedError, seed_places


def uvicorn_config(db_path: Path) -> uvicorn.Config:
    return uvicorn.Config(create_app(db_path), host=HOST, port=port(), log_level="info")


def run() -> None:
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(path, Role.CORE)
    try:
        applied = migrate(conn)
        problems = verify_schema(conn)
        if not problems:
            seed_places(conn)
    except (MigrationError, PlaceSeedError) as exc:
        print(f"refusing to start: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    finally:
        conn.close()
    if problems:
        print(
            "refusing to start: the database schema differs from the migrations:", file=sys.stderr
        )
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        raise SystemExit(1)
    if applied:
        print(f"applied migrations: {applied}")
    uvicorn.Server(uvicorn_config(path)).run()


if __name__ == "__main__":
    run()
