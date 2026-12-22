"""Phase 3 Part E4: request sent -> alert on screen, in a real browser, at a steady rate.

The real server runs on a fresh database. A browser shows the alert centre, newest first. A
MutationObserver in the page notes the first moment each user name appears on screen
(Date.now()). Records are sent open-loop at --rate per second for --seconds by 32 threads; each
is a successful login at 02:xx company time by a new user, so each raises its own NIGHT alert.
Latency = first seen on screen - just before the request was sent (same machine clock).

    python tools/measure_live_ui.py [--seconds 60] [--rate 50] [--out review/measure_live_ui.txt]
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from playwright.sync_api import sync_playwright  # noqa: E402

from tests.db_helpers import new_db  # noqa: E402
from tests.e2e.conftest import free_port, wait_until_up  # noqa: E402
from tools.measure_attack import machine  # noqa: E402

OBSERVER = """() => {
  window.__seen = {};
  const note = () => {
    for (const a of document.querySelectorAll('[data-testid="alert-user"]')) {
      const u = a.textContent;
      if (!(u in window.__seen)) window.__seen[u] = Date.now();
    }
  };
  new MutationObserver(note).observe(
    document.body, { childList: true, subtree: true, characterData: true });
  note();
}"""


def send(base: str, i: int) -> tuple[str, float, int]:
    user = f"live{i:05d}"
    minute, second = divmod(i, 60)
    body = json.dumps(
        [{"user": user, "time": f"2026-06-01 02:{minute % 60:02d}:{second:02d}", "city": "Chennai",
          "success": True}]
    ).encode()  # fmt: skip
    req = urllib.request.Request(base + "/api/events", data=body, method="POST")  # noqa: S310
    req.add_header("Content-Type", "application/json")
    req.add_header("X-VIZHI-Request", "1")
    sent = time.time() * 1000
    with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310
        status = r.status
    return user, sent, status


def measure(seconds: int, rate: int) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        db = new_db(Path(tmp))
        port = free_port()
        env = {**os.environ, "VIZHI_DB": str(db), "VIZHI_PORT": str(port)}
        proc = subprocess.Popen(  # noqa: S603
            [sys.executable, "-m", "server.main"], cwd=REPO, env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )  # fmt: skip
        base = f"http://127.0.0.1:{port}"
        try:
            wait_until_up(base, proc)
            with sync_playwright() as p:
                browser = p.chromium.launch()
                page = browser.new_page(viewport={"width": 1366, "height": 768})
                page.goto(base + "/#/alerts?sort=newest")
                page.get_by_test_id("no-alerts").wait_for()
                page.evaluate(OBSERVER)
                total = seconds * rate
                futures = []
                start = time.monotonic()
                with ThreadPoolExecutor(max_workers=32) as pool:
                    for i in range(total):
                        delay = start + i / rate - time.monotonic()
                        if delay > 0:
                            time.sleep(delay)
                        futures.append(pool.submit(send, base, i))
                sent = [f.result() for f in futures]
                page.wait_for_timeout(3000)  # let the last refetch land
                seen: dict[str, float] = page.evaluate("window.__seen")
                browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=15)
    bad = [s for s in sent if not 200 <= s[2] < 300]
    lat = sorted(seen[u] - t for u, t, _ in sent if u in seen)
    missing = [u for u, _, _ in sent if u not in seen]
    p95 = lat[int(0.95 * (len(lat) - 1))] if lat else float("nan")
    lines = [
        f"machine: {machine()}",
        f"live records sent: {len(sent)} at {rate}/s for {seconds} s, not 2xx: {len(bad)}",
        f"alerts seen on screen: {len(lat)}; never seen: {len(missing)}",
        f"request sent -> alert on screen (ms): median {statistics.median(lat):.0f}, "
        f"p95 {p95:.0f}, worst {lat[-1]:.0f}, best {lat[0]:.0f}",
        f"goal p95 500 ms: {'met' if p95 <= 500 else 'MISSED'}",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=int, default=60)
    ap.add_argument("--rate", type=int, default=50)
    ap.add_argument("--out", type=Path, default=REPO / "review" / "measure_live_ui.txt")
    args = ap.parse_args()
    report = measure(args.seconds, args.rate)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report)
    print(report, end="")


if __name__ == "__main__":
    main()
