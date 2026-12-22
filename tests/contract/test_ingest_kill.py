"""Test 7: kill the process during an import. The database is unchanged."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from server.db.connection import Role, connect
from server.ingest import Ingestor
from server.places_seed import seed_places
from tests.db_helpers import snapshot

REPO = Path(__file__).resolve().parents[2]
TABLES = ["event", "import_batch", "rejected_row", "audit_log"]

SCRIPT = textwrap.dedent(
    """
    import sys, time
    from pathlib import Path
    from server.ingest import Ingestor

    db, what = Path(sys.argv[1]), sys.argv[2]

    def stall():
        print("READY", flush=True)  # every row is written inside the open transaction
        time.sleep(60)

    ing = Ingestor(db, before_commit=stall)
    if what == "import":
        ing.import_csv(Path(sys.argv[3]).read_bytes(), "kill.csv")
    else:
        ing.store_live([{"user": "a", "time": "2026-01-02T10:00:00Z",
                         "city": "Chennai", "success": False}])
    """
)


def state(db: Path) -> dict[str, list[tuple[object, ...]]]:
    conn = connect(db, Role.CORE)
    try:
        return {t: snapshot(conn, t) for t in TABLES}
    finally:
        conn.close()


@pytest.mark.parametrize("what", ["import", "live"])
def test_killing_the_process_mid_write_leaves_nothing_behind(
    db_path: Path, tmp_path: Path, what: str
) -> None:
    conn = connect(db_path, Role.CORE)
    seed_places(conn)
    conn.close()
    good = tmp_path / "good.csv"
    good.write_text(
        "user,time,city,success\n"
        + "".join(f"u{i},2026-01-02 10:{i % 60:02d}:00,Chennai,true\n" for i in range(500))
        + "bad,nope,Chennai,true\n"
    )
    # a committed import first, so "unchanged" means something
    Ingestor(db_path).import_csv(b"user,time,city,success\nz,2026-01-01 09:00,Chennai,true\n", "a")
    before = state(db_path)
    assert len(before["event"]) == 1 and len(before["audit_log"]) == 1

    proc = subprocess.Popen(  # noqa: S603
        [sys.executable, "-c", SCRIPT, str(db_path), what, str(good)],
        cwd=REPO,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert proc.stdout is not None
        assert proc.stdout.readline().strip() == "READY"
        os.kill(proc.pid, signal.SIGKILL)
        proc.wait(timeout=10)
    finally:
        if proc.poll() is None:
            proc.kill()
    assert proc.returncode == -signal.SIGKILL

    assert state(db_path) == before  # unchanged, byte for byte in every written table
    conn = connect(db_path, Role.CORE)
    try:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        conn.close()
    # and the same work can simply be done again: no half-written fingerprint is left behind
    if what == "import":
        out = Ingestor(db_path).import_csv(good.read_bytes(), "kill.csv")
        assert (out.rows_ok, out.rows_bad) == (500, 1)
