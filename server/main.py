"""Start the server: migrate the database, then listen on 127.0.0.1 only."""

from __future__ import annotations

from pathlib import Path

import uvicorn

from server.app import create_app
from server.config import HOST, database_path, port
from server.db.connection import Role, connect
from server.db.migrate import migrate


def uvicorn_config(db_path: Path) -> uvicorn.Config:
    return uvicorn.Config(create_app(db_path), host=HOST, port=port(), log_level="info")


def run() -> None:
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(path, Role.CORE)
    try:
        applied = migrate(conn)
    finally:
        conn.close()
    if applied:
        print(f"applied migrations: {applied}")
    uvicorn.Server(uvicorn_config(path)).run()


if __name__ == "__main__":
    run()
