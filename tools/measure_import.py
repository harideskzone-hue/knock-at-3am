"""Import 100,000 made-up rows over HTTP into a real server (rules included), while live
records are posted at the same time. Reports time, the server's peak memory and how long live
posts waited. With --live-seconds, then sends live records at --live-rate per second, each of
which raises a NIGHT alert, and reports request-to-committed-alert times.

    python tools/measure_import.py [--rows 100000] [--live-seconds 60 --live-rate 50]
                                   [--out review/measure.txt]
"""

from __future__ import annotations

import argparse
import json
import os
import random
import resource
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))


def make_csv(rows: int, seed: int = 7) -> bytes:
    """Deterministic made-up logins: 2,000 users over 30 days, many identical failures."""
    rng = random.Random(seed)  # noqa: S311 - test data, not security
    cities = [
        line.split(",")[0]
        for line in (REPO / "data_seed" / "places.csv").read_text().splitlines()[1:]
    ]
    start = datetime(2026, 3, 1)
    out = ["user,time,city,success"]
    for _ in range(rows):
        when = start + timedelta(seconds=rng.randrange(30 * 86400))
        user = f"user{rng.randrange(2000):04d}"
        out.append(
            f"{user},{when:%Y-%m-%d %H:%M:%S},{rng.choice(cities)},"
            f"{'true' if rng.random() < 0.93 else 'false'}"
        )
    return ("\n".join(out) + "\n").encode()


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _post(url: str, body: bytes, ctype: str) -> tuple[int, float, bytes]:
    req = urllib.request.Request(url, data=body, method="POST")  # noqa: S310
    req.add_header("Content-Type", ctype)
    req.add_header("X-VIZHI-Request", "1")
    began = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=120) as r:  # noqa: S310
            return r.status, time.monotonic() - began, r.read()
    except urllib.error.HTTPError as err:
        return err.code, time.monotonic() - began, err.read()


def measure(rows: int, live_seconds: int = 0, live_rate: int = 50) -> dict[str, object]:
    data = make_csv(rows)
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "vizhi.db"
        port = _free_port()
        env = {**os.environ, "VIZHI_DB": str(db), "VIZHI_PORT": str(port)}
        server = subprocess.Popen(  # noqa: S603
            [sys.executable, "-m", "server.main"],
            cwd=REPO,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        base = f"http://127.0.0.1:{port}"
        try:
            for _ in range(200):
                try:
                    urllib.request.urlopen(base + "/api/health", timeout=1).read()  # noqa: S310
                    break
                except OSError:
                    time.sleep(0.1)
            live: list[tuple[int, float]] = []
            done = threading.Event()

            def poster() -> None:
                n = 0
                while not done.is_set():
                    n += 1
                    body = json.dumps(
                        {
                            "user": f"live{n}",
                            "time": "2026-04-01T10:00:00Z",
                            "city": "Chennai",
                            "success": False,
                        }
                    ).encode()
                    code, took, _ = _post(base + "/api/events", body, "application/json")
                    live.append((code, took))
                    time.sleep(0.05)

            t = threading.Thread(target=poster)
            t.start()
            began = time.monotonic()
            code, _, raw = _post(base + "/api/imports?file_name=big.csv", data, "text/csv")
            elapsed = time.monotonic() - began
            done.set()
            t.join()
            result = json.loads(raw) if code == 200 else {"error": raw.decode()[:300]}
            load = _live_load(base, live_seconds, live_rate) if live_seconds else None
            with urllib.request.urlopen(base + "/api/data-quality", timeout=30) as r:  # noqa: S310
                quality = json.loads(r.read())
        finally:
            server.terminate()
            server.wait(timeout=30)
        peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        peak_mb = peak / (1024 * 1024) if sys.platform == "darwin" else peak / 1024
    waits = [w for _, w in live]
    return {
        "rows": rows,
        "csv_megabytes": round(len(data) / 1e6, 2),
        "http_status": code,
        "import_seconds": round(elapsed, 2),
        "import_result": result,
        "server_peak_memory_mb": round(peak_mb, 1),
        "live_requests": len(live),
        "live_all_stored": all(c == 201 for c, _ in live) and bool(live),
        "live_longest_wait_s": round(max(waits), 2) if waits else None,
        "live_median_wait_s": round(statistics.median(waits), 3) if waits else None,
        "events_in_database": quality["events"],
        "live_load": load,
        "machine": _machine(),
    }


def _machine() -> str:
    try:
        out = subprocess.run(  # noqa: S603
            ["sysctl", "-n", "hw.model", "machdep.cpu.brand_string", "hw.memsize"],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split("\n")
        return f"{out[0]}, {out[1]}, {int(out[2]) // 2**30} GB"
    except (OSError, subprocess.CalledProcessError, ValueError, IndexError):
        return f"{os.uname().sysname} {os.uname().machine}"


def _live_load(base: str, seconds: int, rate: int) -> dict[str, object]:
    """Open loop: request i is sent at start + i / rate, whatever earlier ones are doing.
    Each record is a successful login at 02:30 company time, so it raises a NIGHT alert; the
    response only arrives after the record and its alert have committed."""
    results: list[tuple[int, float, int]] = []
    lock = threading.Lock()

    def one(i: int) -> None:
        body = json.dumps(
            {
                "user": f"load{i % 500}",
                "time": f"2026-04-0{1 + i % 9}T21:00:00.{i % 1000:03d}Z",
                "city": "Chennai",
                "success": True,
            }
        ).encode()
        code, took, raw = _post(base + "/api/events", body, "application/json")
        alerts = len(json.loads(raw).get("alerts", [])) if code == 201 else 0
        with lock:
            results.append((code, took, alerts))

    total = seconds * rate
    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=32) as pool:
        for i in range(total):
            delay = start + i / rate - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            pool.submit(one, i)
    wall = time.monotonic() - start
    times = sorted(t for _, t, _ in results)
    return {
        "seconds": seconds,
        "rate_per_second": rate,
        "requests": len(results),
        "all_stored_201": all(c == 201 for c, _, _ in results),
        "all_raised_their_alert": all(a >= 1 for _, _, a in results),
        "median_ms": round(statistics.median(times) * 1000, 1),
        "p95_ms": round(statistics.quantiles(times, n=100)[94] * 1000, 1),
        "worst_ms": round(times[-1] * 1000, 1),
        "wall_seconds": round(wall, 1),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", type=int, default=100_000)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--live-seconds", type=int, default=0)
    ap.add_argument("--live-rate", type=int, default=50)
    args = ap.parse_args()
    report = measure(args.rows, args.live_seconds, args.live_rate)
    text = json.dumps(report, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n")
    print(text if args.json else text)


if __name__ == "__main__":
    main()
