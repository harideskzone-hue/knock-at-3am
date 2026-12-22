"""Phase 1 test 10 / Phase 2 test 12: 100,000 rows import, rules included, in under 30 s;
live records posted meanwhile are all stored."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def test_100000_rows_import_in_under_30_seconds_and_live_records_still_land() -> None:
    out = REPO / "review" / "measure_import.txt"
    done = subprocess.run(  # noqa: S603
        [sys.executable, "tools/measure_import.py", "--rows", "100000", "--out", str(out)],
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=240,
        check=True,
    )
    report = json.loads(done.stdout)
    assert report["http_status"] == 200
    assert report["import_result"]["rows_ok"] == 100_000
    assert report["import_result"]["alerts_created"] > 0  # the rules really ran
    assert report["import_seconds"] < 30, report
    assert report["live_requests"] >= 1 and report["live_all_stored"], report
    assert report["live_longest_wait_s"] < 30, report  # waited for the import, never failed
    assert report["events_in_database"] == 100_000 + report["live_requests"]
