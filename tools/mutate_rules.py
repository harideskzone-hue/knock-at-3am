"""Test 13 (Phase 2) and Phase 3 A2: change each rule limit by one, and each "at most" to
"less than" (and each "at least" to "more than"), one at a time, in engine/rules.py; and the
island reads and lateness check in server/alerts_store.py. Every change must make a test fail.

    python tools/mutate_rules.py [--out review/mutations.txt]

Each file is restored after every mutation, and checked unchanged at the end.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TARGET = REPO / "engine" / "rules.py"
TESTS = [
    "tests/unit/test_rules_boundaries.py",
    "tests/property/test_islands.py",
    "tests/contract/test_alerts_phase3.py",
    "tests/property/test_rules_agreement.py",
    "tests/contract/test_alerts_store.py",
    "tests/contract/test_islands_store.py",
]

MUTATIONS: list[tuple[str, str, str]] = [
    ("BURST window 600,000 -> 599,999", "BURST_WINDOW_MS = 600_000", "BURST_WINDOW_MS = 599_999"),
    ("BURST window 600,000 -> 600,001", "BURST_WINDOW_MS = 600_000", "BURST_WINDOW_MS = 600_001"),
    ("BURST minimum 5 -> 4", "BURST_MIN_FAILURES = 5", "BURST_MIN_FAILURES = 4"),
    ("BURST minimum 5 -> 6", "BURST_MIN_FAILURES = 5", "BURST_MIN_FAILURES = 6"),
    ("BURST join 600,000 -> 599,999", "BURST_JOIN_MS = 600_000", "BURST_JOIN_MS = 599_999"),
    ("BURST join 600,000 -> 600,001", "BURST_JOIN_MS = 600_000", "BURST_JOIN_MS = 600_001"),
    ("TWO_CITY distance 200 -> 199 km", "TWO_CITY_MIN_KM = 200.0", "TWO_CITY_MIN_KM = 199.0"),
    ("TWO_CITY distance 200 -> 201 km", "TWO_CITY_MIN_KM = 200.0", "TWO_CITY_MIN_KM = 201.0"),
    (
        "TWO_CITY window 3,600,000 -> 3,599,999",
        "TWO_CITY_WINDOW_MS = 3_600_000",
        "TWO_CITY_WINDOW_MS = 3_599_999",
    ),
    (
        "TWO_CITY window 3,600,000 -> 3,600,001",
        "TWO_CITY_WINDOW_MS = 3_600_000",
        "TWO_CITY_WINDOW_MS = 3_600_001",
    ),
    (
        "TWO_CITY join 3,600,000 -> 3,599,999",
        "TWO_CITY_JOIN_MS = 3_600_000",
        "TWO_CITY_JOIN_MS = 3_599_999",
    ),
    (
        "TWO_CITY join 3,600,000 -> 3,600,001",
        "TWO_CITY_JOIN_MS = 3_600_000",
        "TWO_CITY_JOIN_MS = 3_600_001",
    ),
    ("Earth radius 6371.0 -> 6370.0 km", "EARTH_RADIUS_KM = 6371.0", "EARTH_RADIUS_KM = 6370.0"),
    ("Earth radius 6371.0 -> 6372.0 km", "EARTH_RADIUS_KM = 6371.0", "EARTH_RADIUS_KM = 6372.0"),
    (
        "NIGHT start 01:00:00.000 -> 00:59:59.999",
        "NIGHT_FROM_MS = 3_600_000",
        "NIGHT_FROM_MS = 3_599_999",
    ),
    (
        "NIGHT start 01:00:00.000 -> 01:00:00.001",
        "NIGHT_FROM_MS = 3_600_000",
        "NIGHT_FROM_MS = 3_600_001",
    ),
    (
        "NIGHT end 04:00:00.000 -> 03:59:59.999",
        "NIGHT_TO_MS = 14_400_000",
        "NIGHT_TO_MS = 14_399_999",
    ),
    (
        "NIGHT end 04:00:00.000 -> 04:00:00.001",
        "NIGHT_TO_MS = 14_400_000",
        "NIGHT_TO_MS = 14_400_001",
    ),
    (
        "BURST window 'at most' -> 'less than'",
        "fails[j + 1].ts_utc - fails[i].ts_utc <= BURST_WINDOW_MS",
        "fails[j + 1].ts_utc - fails[i].ts_utc < BURST_WINDOW_MS",
    ),
    (
        "BURST and TWO_CITY join 'at most' -> 'less than' (shared join code)",
        "r.ts_utc - groups[-1][-1].ts_utc <= gap_ms",
        "r.ts_utc - groups[-1][-1].ts_utc < gap_ms",
    ),
    (
        "TWO_CITY window 'at most' -> 'less than' (later side)",
        "ts[i] <= r.ts_utc + TWO_CITY_WINDOW_MS",
        "ts[i] < r.ts_utc + TWO_CITY_WINDOW_MS",
    ),
    (
        "TWO_CITY window 'at most' -> 'less than' (earlier side)",
        "i = bisect_left(ts, r.ts_utc - TWO_CITY_WINDOW_MS)",
        "i = bisect_left(ts, r.ts_utc - TWO_CITY_WINDOW_MS + 1)",
    ),
    (
        "NIGHT start 'from' inclusive -> exclusive",
        "NIGHT_FROM_MS <= t <= NIGHT_TO_MS",
        "NIGHT_FROM_MS < t <= NIGHT_TO_MS",
    ),
    (
        "NIGHT end 'to' inclusive -> exclusive",
        "NIGHT_FROM_MS <= t <= NIGHT_TO_MS",
        "NIGHT_FROM_MS <= t < NIGHT_TO_MS",
    ),
    (
        "BURST 'at least 5' -> 'more than 5'",
        "j - i + 1 >= BURST_MIN_FAILURES",
        "j - i + 1 > BURST_MIN_FAILURES",
    ),
    (
        "TWO_CITY 'at least 200 km' -> 'more than 200 km'",
        "km(places[p], places[q]) >= TWO_CITY_MIN_KM",
        "km(places[p], places[q]) > TWO_CITY_MIN_KM",
    ),
    (
        "NIGHT counts failures too",
        "        if r.success:\n            t = ms_of_day",
        "        if True:\n            t = ms_of_day",
    ),
    (
        "BURST counts successes too",
        "fails = [r for r in recs if not r.success]",
        "fails = list(recs)",
    ),
    (
        "TWO_CITY looks only at the other place's next record, not every record in the hour",
        "            if i < len(ts) and ts[i] <= r.ts_utc + TWO_CITY_WINDOW_MS:",
        "            i = bisect_left(ts, r.ts_utc)\n"
        "            if i < len(ts) and ts[i] <= r.ts_utc + TWO_CITY_WINDOW_MS:",
    ),
    (
        "islands split at exactly an hour ('at most' -> 'less than')",
        "if out and r.ts_utc - out[-1][-1].ts_utc <= ISLAND_GAP_MS:",
        "if out and r.ts_utc - out[-1][-1].ts_utc < ISLAND_GAP_MS:",
    ),
    (
        "island gap 3,600,000 -> 600,000 (only the BURST limits)",
        "ISLAND_GAP_MS = max(BURST_WINDOW_MS, BURST_JOIN_MS, TWO_CITY_WINDOW_MS, TWO_CITY_JOIN_MS)",
        "ISLAND_GAP_MS = max(BURST_WINDOW_MS, BURST_JOIN_MS)",
    ),
]

STORE = REPO / "server" / "alerts_store.py"
# Phase 3 A2/A3: the island reads and the lateness check in storage.
STORE_MUTATIONS: list[tuple[str, str, str]] = [
    (
        "store: island reaches back 'at most' an hour -> 'less than'",
        "user_key = ? AND ts_utc >= ? AND ts_utc < ?",
        "user_key = ? AND ts_utc > ? AND ts_utc < ?",
    ),
    (
        "store: island reaches forward 'at most' an hour -> 'less than'",
        "user_key = ? AND ts_utc > ? AND ts_utc <= ?",
        "user_key = ? AND ts_utc > ? AND ts_utc < ?",
    ),
    (
        "store: island never reaches back (only the new record's later side)",
        "            (user, lo - ISLAND_GAP_MS, lo),",
        "            (user, lo, lo),",
    ),
    (
        "store: a second new record of the same island starts its own island",
        "        if not reach or t > reach[-1][1]:",
        "        if True:",
    ),
    (
        "store: clock-problem records count when deciding lateness (A3)",
        " AND ts_utc <= received_at + ?",
        " AND ts_utc <= received_at + ? + 1e18",
    ),
    (
        "store: stored alerts looked up by (rule, record) only, ignoring the city pair",
        "    return home.get((s.rule, pair, min(s.records)))",
        "    return next((v for k, v in home.items()"
        " if k[0] is s.rule and k[2] == min(s.records)), None)",
    ),
]


def _run_one(path: Path, original: str, name: str, old: str, new: str) -> tuple[bool, str]:
    if original.count(old) != 1:
        raise SystemExit(f"mutation '{name}': text found {original.count(old)} times")
    path.write_text(original.replace(old, new))
    # Same-size edits within one second would let Python reuse the previous mutant's
    # bytecode, so the cache is removed before every run and never written.
    shutil.rmtree(path.parent / "__pycache__", ignore_errors=True)
    run = subprocess.run(  # noqa: S603
        [sys.executable, "-B", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *TESTS],
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    first = next((ln for ln in run.stdout.splitlines() if ln.startswith("FAILED")), "")
    return run.returncode != 0, first[7:110]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    plan = [(TARGET, m) for m in MUTATIONS] + [(STORE, m) for m in STORE_MUTATIONS]
    originals = {p: p.read_text() for p in (TARGET, STORE)}
    digests = {p: hashlib.sha256(t.encode()).hexdigest() for p, t in originals.items()}
    lines, survived = [], 0
    try:
        for path, (name, old, new) in plan:
            try:
                failed, first = _run_one(path, originals[path], name, old, new)
            finally:
                path.write_text(originals[path])
            survived += not failed
            lines.append(f"{'caught  ' if failed else 'SURVIVED'} | {name} | {first}")
    finally:
        for path, text in originals.items():
            path.write_text(text)
            shutil.rmtree(path.parent / "__pycache__", ignore_errors=True)
    for path, digest in digests.items():
        assert hashlib.sha256(path.read_text().encode()).hexdigest() == digest  # noqa: S101
    report = "\n".join(lines) + f"\n\n{len(plan) - survived} of {len(plan)} caught\n"
    print(report)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report)
    return 1 if survived else 0


if __name__ == "__main__":
    raise SystemExit(main())
