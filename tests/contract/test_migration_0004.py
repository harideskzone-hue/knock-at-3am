"""Migration 0004: a Phase 1 database (version 3) with records upgrades, keeps every record,
and the start-up catch-up then checks those records once."""

from __future__ import annotations

import shutil
from pathlib import Path

from server.alerts_store import catch_up, uncovered_event_ids
from server.db.connection import Role, connect
from server.db.migrate import MIGRATIONS_DIR, current_version, migrate
from server.ingest import Ingestor
from server.places_seed import seed_places


def test_upgrade_from_version_3_keeps_records_and_catch_up_covers_them(tmp_path: Path) -> None:
    old = tmp_path / "phase1"
    old.mkdir()
    for p in sorted(MIGRATIONS_DIR.glob("000[123]_*.sql")):
        shutil.copy(p, old / p.name)
    db = tmp_path / "upgrade.db"
    conn = connect(db, Role.CORE)
    assert migrate(conn, old) == [1, 2, 3]
    seed_places(conn)
    conn.execute("BEGIN")
    conn.execute(
        "INSERT INTO import_batch(file_name, sha256, rows_ok, rows_bad, imported_at)"
        " VALUES ('p1.csv','p1',5,0,0)"
    )
    from engine.ordering import OrderKey

    for i in range(5):
        ts = 1_767_330_000_000 + i * 60_000
        conn.execute(
            "INSERT INTO event(batch_id, line_no, raw_text, order_key, user_key, user_name, ts_utc,"
            " received_at, city_raw, place_id, success) VALUES (1,?,'x',?,'ravi','ravi',?,0,"
            "'Chennai',NULL,0)",
            (i + 2, OrderKey(ts, "ravi", "Chennai", False, 0).encode(), ts),
        )
    conn.execute("COMMIT")
    assert migrate(conn) == [4, 5] and current_version(conn) == 5
    assert uncovered_event_ids(conn) == [1, 2, 3, 4, 5]
    out = catch_up(conn, tz="Asia/Kolkata", now=1)
    assert out.created == 1 and uncovered_event_ids(conn) == []
    assert catch_up(conn, tz="Asia/Kolkata", now=2).records_checked == 0
    conn.close()
    # and from now on new records are covered as they are stored
    Ingestor(db).store_live(
        [{"user": "a", "time": "2026-01-02T10:00:00Z", "city": "Chennai", "success": True}]
    )
    conn = connect(db, Role.CORE)
    try:
        assert uncovered_event_ids(conn) == []
    finally:
        conn.close()
