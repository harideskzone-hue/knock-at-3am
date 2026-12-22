"""Test 13: change each rule limit by one, and each "at most" to "less than" (and each "at
least" to "more than"), one at a time, in engine/rules.py. Every change must make a test fail.

    python tools/mutate_rules.py [--out review/mutations.txt]

The file is restored after every mutation, and checked unchanged at the end.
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
TESTS = ["tests/unit/test_rules_boundaries.py", "tests/property/test_rules_agreement.py"]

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
        "TWO_CITY window 'at most' -> 'less than'",
        "b.ts_utc - a.ts_utc > TWO_CITY_WINDOW_MS",
        "b.ts_utc - a.ts_utc >= TWO_CITY_WINDOW_MS",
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
        "dist[pair] >= TWO_CITY_MIN_KM",
        "dist[pair] > TWO_CITY_MIN_KM",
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
        "TWO_CITY compares only the next record, not every record in the hour",
        "for b in known[i + 1 :]:",
        "for b in known[i + 1 : i + 2]:",
    ),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    original = TARGET.read_text()
    digest = hashlib.sha256(original.encode()).hexdigest()
    lines, survived = [], 0
    try:
        for name, old, new in MUTATIONS:
            if original.count(old) != 1:
                raise SystemExit(f"mutation '{name}': text found {original.count(old)} times")
            TARGET.write_text(original.replace(old, new))
            # Same-size edits within one second would let Python reuse the previous mutant's
            # bytecode, so the cache is removed before every run and never written.
            shutil.rmtree(TARGET.parent / "__pycache__", ignore_errors=True)
            run = subprocess.run(  # noqa: S603
                [
                    sys.executable,
                    "-B",
                    "-m",
                    "pytest",
                    "-q",
                    "-x",
                    "-p",
                    "no:cacheprovider",
                    *TESTS,
                ],
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
                cwd=REPO,
                capture_output=True,
                text=True,
                check=False,
            )
            failed = run.returncode != 0
            first = next((ln for ln in run.stdout.splitlines() if ln.startswith("FAILED")), "")
            survived += not failed
            lines.append(f"{'caught  ' if failed else 'SURVIVED'} | {name} | {first[7:110]}")
    finally:
        TARGET.write_text(original)
        shutil.rmtree(TARGET.parent / "__pycache__", ignore_errors=True)
    assert hashlib.sha256(TARGET.read_text().encode()).hexdigest() == digest  # noqa: S101
    report = "\n".join(lines) + f"\n\n{len(MUTATIONS) - survived} of {len(MUTATIONS)} caught\n"
    print(report)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report)
    return 1 if survived else 0


if __name__ == "__main__":
    raise SystemExit(main())
