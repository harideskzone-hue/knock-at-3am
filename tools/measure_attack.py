"""Phase 3 A2 targets: how long the NEXT live login takes after an attack-shaped history.
Each history is loaded through the real import; then single live logins are sent through
Ingestor.store_live (parse, insert, rules, audit, commit) and timed, 7 times each.

    python tools/measure_attack.py [--out review/measure_attack.txt]
"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from server.db.connection import Role, connect  # noqa: E402
from server.db.migrate import migrate  # noqa: E402
from server.ingest import Ingestor  # noqa: E402
from server.places_seed import seed_places  # noqa: E402

HOUR = 3_600_000
DAY = 86_400_000
T0 = 1_767_225_600_000  # 2026-01-01 00:00 UTC (05:30 IST)
NOW = T0 + 400 * DAY * 12  # far after every record: nothing is a clock problem


def iso(ms: int) -> str:
    d = datetime.fromtimestamp(ms / 1000, UTC)
    return d.strftime("%Y-%m-%dT%H:%M:%S.") + f"{ms % 1000:03d}Z"


def csv(rows: list[tuple[str, int, str, bool]]) -> bytes:
    return (
        "user,time,city,success\n"
        + "".join(f"{u},{iso(t)},{c},{'true' if ok else 'false'}\n" for u, t, c, ok in rows)
    ).encode()


def run(
    name: str,
    rows: list[tuple[str, int, str, bool]],
    nxt: Callable[[int], tuple[str, int, str, bool]],
) -> dict[str, object]:
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "attack.db"
        conn = connect(db, Role.CORE)
        try:
            migrate(conn)
            seed_places(conn)
        finally:
            conn.close()
        ing = Ingestor(db, clock=lambda: NOW)
        began = time.monotonic()
        out = ing.import_csv(csv(rows), f"{name}.csv")
        load_s = time.monotonic() - began
        times, evaluated = [], []
        for i in range(7):
            u, t, c, ok = nxt(i)
            began = time.monotonic()
            res = ing.store_live([{"user": u, "time": iso(t), "city": c, "success": ok}])
            times.append((time.monotonic() - began) * 1000)
            evaluated.append(res.records_evaluated)
        alerts = (
            connect(db, Role.CORE)
            .execute("SELECT rule, count(*) FROM alert GROUP BY rule ORDER BY rule")
            .fetchall()
        )
    return {
        "scenario": name,
        "history_records": len(rows),
        "import_seconds": round(load_s, 2),
        "alerts_after": {r[0]: r[1] for r in alerts},
        "alerts_created_by_import": out.alerts_created,
        "next_login_ms_each": [round(x, 1) for x in times],
        "next_login_ms_median": round(statistics.median(times), 1),
        "next_login_ms_worst": round(max(times), 1),
        "records_evaluated_by_next_login": evaluated,
    }


def scenarios() -> list[dict[str, object]]:
    out = []
    # 1. 20,000 failures within one hour, plus a successful login elsewhere in that hour.
    rows = [("target", T0 + i * 180, "Chennai", False) for i in range(20_000)]
    rows.append(("target", T0 + 30 * 60_000, "Mumbai", True))
    out.append(
        run(
            "20000_failures_in_one_hour_plus_login_elsewhere",
            rows,
            lambda i: ("target", T0 + 3_599_000 + i, "Chennai", False),
        )
    )
    # 2a. 50,000 past logins over about four months, office hours (09:00 to 18:00 IST).
    rows, day, k = [], 0, 0
    while k < 50_000:
        start = T0 + day * DAY + 3 * HOUR + 30 * 60_000  # 09:00 IST
        for j in range(417):
            if k == 50_000:
                break
            rows.append(("worker", start + j * 77_000, "Chennai" if j % 3 else "Bengaluru", True))
            k += 1
        day += 1
    last = rows[-1][1]
    out.append(
        run(
            "50000_logins_over_months_office_hours",
            rows,
            lambda i: ("worker", last + 60_000 * (i + 1), "Chennai", True),
        )
    )
    # 2b. 50,000 past logins spread evenly over four months: never an hour's gap, one island.
    step = (120 * DAY) // 50_000
    rows = [("steady", T0 + i * step, "Chennai", True) for i in range(50_000)]
    last = rows[-1][1]
    out.append(
        run(
            "50000_logins_over_months_no_gap",
            rows,
            lambda i: ("steady", last + 60_000 * (i + 1), "Chennai", True),
        )
    )
    # 3. 4,000 night alerts: one successful login at 02:00 IST on each of 4,000 nights.
    rows = [("owl", T0 + d * DAY + 20 * HOUR + 30 * 60_000, "Chennai", True) for d in range(4000)]
    out.append(
        run(
            "4000_night_alerts",
            rows,
            lambda i: ("owl", T0 + (4000 + i) * DAY + 20 * HOUR + 30 * 60_000, "Chennai", True),
        )
    )
    return out


def machine() -> str:
    try:
        o = subprocess.run(
            [
                "sysctl",
                "-n",
                "hw.model",
                "machdep.cpu.brand_string",  # noqa: S607
                "hw.memsize",
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split("\n")
        return f"{o[0]}, {o[1]}, {int(o[2]) // 2**30} GB"
    except (OSError, subprocess.CalledProcessError, ValueError, IndexError):
        return "unknown"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    report = {"machine": machine(), "results": scenarios()}
    text = json.dumps(report, indent=2)
    print(text)
    if args.out:
        args.out.write_text(text + "\n")


if __name__ == "__main__":
    main()
