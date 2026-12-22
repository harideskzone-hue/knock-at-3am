"""Found in Phase 3: a request must never create a database by reading or writing it. If the
database file disappears while the server runs, every request answers with a plain error and
no empty database file appears (Phase 0: only start-up prepares a database)."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from server.app import create_app
from tests.alert_helpers import live, seeded_db

BASE = "http://127.0.0.1:8765"
JSON = {"Content-Type": "application/json", "X-VIZHI-Request": "1"}
CSV = {"Content-Type": "text/csv", "X-VIZHI-Request": "1"}


def gone(db: Path) -> None:
    for suffix in ("", "-wal", "-shm"):
        db.with_name(db.name + suffix).unlink(missing_ok=True)


def test_no_request_recreates_a_missing_database(db_path: Path) -> None:
    seeded_db(db_path)
    with TestClient(create_app(db_path), base_url=BASE, raise_server_exceptions=False) as c:
        assert c.get("/api/alerts").status_code == 200
        gone(db_path)
        answers = {
            "alerts": c.get("/api/alerts"),
            "alert": c.get("/api/alerts/1"),
            "overview": c.get("/api/overview"),
            "records": c.get("/api/records"),
            "imports": c.get("/api/imports"),
            "events": c.post(
                "/api/events",
                content=json.dumps([live("ravi", 1_767_330_000_000, "Chennai", True)]),
                headers=JSON,
            ),
            "import": c.post(
                "/api/imports",
                params={"file_name": "x.csv"},
                content=b"user,time,city,success\nravi,2026-01-02 10:00,Chennai,true\n",
                headers=CSV,
            ),
        }
        for name, r in answers.items():
            assert r.status_code == 500, (name, r.status_code, r.text)
            assert "database file is missing" in r.json()["detail"], (name, r.text)
        assert not db_path.exists(), "a request created an empty database"
