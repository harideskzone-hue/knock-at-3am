"""Phase 3 C target: GET /api/alerts under 300 ms on the 18,761-alert database (100,000 rows).
Starts a real server on 127.0.0.1, then times: the first request (cache empty), repeated
requests (nothing changed), and a request right after each live write (cache moves on).

    python tools/measure_api.py [--db PATH] [--out review/measure_api.txt]
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tools.measure_attack import machine  # noqa: E402
from tools.measure_import import make_csv  # noqa: E402


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _get(url: str) -> tuple[float, dict[str, object]]:
    t = time.monotonic()
    with urllib.request.urlopen(url, timeout=60) as r:  # noqa: S310
        body = json.loads(r.read())
    return (time.monotonic() - t) * 1000, body


def _post(url: str, item: dict[str, object]) -> None:
    req = urllib.request.Request(  # noqa: S310
        url,
        data=json.dumps(item).encode(),
        method="POST",
        headers={"Content-Type": "application/json", "X-VIZHI-Request": "1"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:  # noqa: S310
        r.read()


def stats(xs: list[float]) -> dict[str, float]:
    xs = sorted(xs)
    return {
        "median_ms": round(statistics.median(xs), 1),
        "p95_ms": round(xs[max(0, int(len(xs) * 0.95) - 1)], 1),
        "worst_ms": round(xs[-1], 1),
    }


def cold_build(db: Path) -> float:
    """The full ordered view built with an empty cache, as start-up does before serving."""
    from server.alerts_view import SnapshotCache, ordered_snapshot
    from server.db.connection import Role, connect
    from server.ingest import COMPANY_TZ

    conn = connect(db, Role.CORE)
    try:
        t = time.perf_counter()
        ordered_snapshot(conn, COMPANY_TZ, cache=SnapshotCache())
        return round((time.perf_counter() - t) * 1000, 1)
    finally:
        conn.close()


def measure(db: Path) -> dict[str, object]:
    port = _port()
    env = {**os.environ, "VIZHI_DB": str(db), "VIZHI_PORT": str(port)}
    server = subprocess.Popen(
        [sys.executable, "-m", "server.main"],
        cwd=REPO,
        env=env,  # noqa: S603
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(600):
            try:
                urllib.request.urlopen(base + "/api/health", timeout=1).read()  # noqa: S310
                break
            except OSError:
                time.sleep(0.1)
        cold, body = _get(base + "/api/alerts")
        warm = [_get(base + "/api/alerts")[0] for _ in range(20)]
        filtered = [
            _get(base + q)[0]
            for q in (
                "/api/alerts?level=High",
                "/api/alerts?rule=NIGHT&offset=5000",
                "/api/alerts?sort=newest",
                "/api/alerts?user=user7",
            )
            for _ in range(5)
        ]
        after_write = []
        for i in range(15):
            _post(
                base + "/api/events",
                {
                    "user": f"live{i}",
                    "time": "2026-04-01T21:00:00Z",
                    "city": "Chennai",
                    "success": True,
                },
            )
            after_write.append(_get(base + "/api/alerts")[0])
        over = [_get(base + "/api/overview")[0] for _ in range(20)]
    finally:
        server.terminate()
        server.wait(timeout=30)
    return {
        "machine": machine(),
        "alerts_in_view": body["all_total"],
        "cold_cache_build_ms_done_at_start_up": cold_build(db),
        "first_request_ms_after_start": round(cold, 1),
        "repeated_requests": stats(warm),
        "filtered_and_paged_requests": stats(filtered),
        "request_right_after_a_live_write": stats(after_write),
        "overview_30_days": stats(over),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", type=Path)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        db = args.db
        if db is None:
            from server.ingest import Ingestor
            from server.main import prepare_database

            db = Path(tmp) / "big.db"
            prepare_database(db)
            Ingestor(db).import_csv(make_csv(100_000), "big.csv")
        report = measure(db)
    text = json.dumps(report, indent=2)
    print(text)
    if args.out:
        args.out.write_text(text + "\n")


if __name__ == "__main__":
    main()
