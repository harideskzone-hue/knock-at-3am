"""Test 8 (kill between records and alerts), test 9 (the learner cannot touch alerts), and the
start-up catch-up."""

from __future__ import annotations

import os
import signal
import sqlite3
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from server.alerts_view import current_view
from server.db.connection import Role, connect
from server.ingest import Ingestor
from tests.alert_helpers import counts, live, q, seeded_db, state

REPO = Path(__file__).resolve().parents[2]
T0 = 1_767_330_000_000

SCRIPT = textwrap.dedent(
    """
    import sys, time
    from pathlib import Path
    from server.ingest import Ingestor

    db, point, what = Path(sys.argv[1]), sys.argv[2], sys.argv[3]

    def stall():
        print("READY", flush=True)
        time.sleep(60)

    hooks = {"after_events": stall} if point == "after_events" else {"before_commit": stall}
    ing = Ingestor(db, **hooks)
    rows = [{"user": "ravi", "time": f"2026-01-02T05:0{i}:00Z", "city": "Chennai",
             "success": False} for i in range(5)]
    if what == "live":
        ing.store_live(rows)
    else:
        body = "user,time,city,success\\n" + "".join(
            f"ravi,2026-01-02T05:0{i}:00Z,Chennai,false\\n" for i in range(5))
        ing.import_csv(body.encode(), "kill.csv")
    """
)


@pytest.mark.parametrize("point", ["after_events", "before_commit"])
@pytest.mark.parametrize("what", ["live", "import"])
def test_8_kill_between_records_and_alerts_leaves_neither(
    db_path: Path, point: str, what: str
) -> None:
    db = seeded_db(db_path)
    Ingestor(db).store_live([live("z", T0, "Chennai", True)])  # something committed already
    before = state(db)
    proc = subprocess.Popen(  # noqa: S603
        [sys.executable, "-c", SCRIPT, str(db), point, what],
        cwd=REPO,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert proc.stdout is not None and proc.stdout.readline().strip() == "READY"
        os.kill(proc.pid, signal.SIGKILL)
        proc.wait(timeout=10)
    finally:
        if proc.poll() is None:
            proc.kill()
    assert state(db) == before
    assert counts(db)["alert"] == 0
    # done again, the records and their alert arrive together
    Ingestor(db).store_live([live("ravi", T0 + i * 60_000, "Chennai", False) for i in range(5)])
    assert counts(db)["alert"] == 1


# ---- test 9 ------------------------------------------------------------------------------------
LEARNER_ATTEMPTS = [
    "INSERT INTO alert(alert_key, rule, user_key, trigger_event_id, fired_ts, created_at, reason,"
    " params_json, rule_version) VALUES ('x','BURST','ravi',1,0,0,'fake','{}','rules-1')",
    "UPDATE alert SET reason = 'nothing to see'",
    "UPDATE alert SET rule_version = 'hidden'",
    "DELETE FROM alert",
    "INSERT OR REPLACE INTO alert SELECT * FROM alert",
    "INSERT INTO alert_event(alert_id, seq, event_id, role, added_at)"
    " VALUES (1, 99, 1, 'extension', 0)",
    "DELETE FROM alert_event",
    "INSERT INTO alert_note(alert_id, kind, detail, created_at)"
    " VALUES (1, 'merged_with', 'joined', 0)",
    "UPDATE alert_note SET detail = 'x'",
    "INSERT INTO rule_coverage(rule_version, from_event_id, to_event_id, covered_at)"
    " VALUES ('rules-1', 1, 999999, 0)",  # would stop the catch-up checking records: blocking
    "DELETE FROM rule_coverage",
    "UPDATE event SET success = 1",
    "DELETE FROM event",
    "INSERT INTO event SELECT * FROM event",
    "CREATE TRIGGER block BEFORE INSERT ON alert BEGIN SELECT RAISE(IGNORE); END",
    "CREATE TEMP TRIGGER block BEFORE INSERT ON main.alert BEGIN SELECT RAISE(IGNORE); END",
    "CREATE TEMP VIEW alert AS SELECT * FROM main.alert WHERE 0",
    "DROP TRIGGER alert_no_update",
    "DROP INDEX alert_user_rule",
    "ALTER TABLE alert RENAME TO alert_old",
    "CREATE TABLE main.shadow(x)",
    "ATTACH DATABASE ':memory:' AS other",
]


@pytest.mark.parametrize("sql", LEARNER_ATTEMPTS)
def test_9_the_learner_cannot_create_change_hide_or_block_any_alert(
    db_path: Path, sql: str
) -> None:
    db = seeded_db(db_path)
    ing = Ingestor(db)
    ing.store_live([live("ravi", T0 + i * 60_000, "Chennai", False) for i in range(5)])
    core = connect(db, Role.CORE)
    view_before = current_view(core, "Asia/Kolkata")
    core.close()
    before = state(db)
    learner = connect(db, Role.LEARNER)
    try:
        with pytest.raises(sqlite3.DatabaseError):
            learner.execute(sql)
    finally:
        learner.close()
    assert state(db) == before
    core = connect(db, Role.CORE)
    try:
        assert current_view(core, "Asia/Kolkata") == view_before
    finally:
        core.close()
    # and the next record still raises its alert normally
    ing.store_live([live("ravi", T0 + 5 * 60_000, "Chennai", False)])
    assert q(db, "SELECT count(*) FROM alert_event")[0][0] == 6


# ---- start-up catch-up ------------------------------------------------------------------------
def test_start_up_checks_records_the_rules_have_not_covered(db_path: Path) -> None:
    from server.main import prepare_database
    from tests.contract.test_alerts_store import store_without_rules

    seeded_db(db_path)
    store_without_rules(db_path, [("ravi", T0 + i * 60_000, "Chennai", False) for i in range(5)])
    assert counts(db_path)["alert"] == 0
    report = prepare_database(db_path)
    assert report.caught_up == 5 and counts(db_path)["alert"] == 1
    after = state(db_path)
    assert prepare_database(db_path).caught_up == 0
    assert state(db_path) == after  # running it twice adds nothing
