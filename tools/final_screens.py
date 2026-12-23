"""Overnight Step G: every screen at 1366x768 and 390 px wide, from a fresh database loaded with
samples/sample_logins.csv through the real import path. For each: a PNG, axe (WCAG 2.1 A and
AA), and the page's width against the window (sideways scrolling). Writes a report.

    python tools/final_screens.py [--out review/overnight_screens]
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from playwright.sync_api import Page, sync_playwright  # noqa: E402

from tests.e2e.conftest import free_port, wait_until_up  # noqa: E402
from tests.e2e.test_phase3_ui import SIZES, axe  # noqa: E402


def api(base: str, path: str) -> dict:  # type: ignore[type-arg]
    with urllib.request.urlopen(base + path, timeout=30) as r:  # noqa: S310 - 127.0.0.1 only
        out: dict = json.loads(r.read())  # type: ignore[type-arg]
        return out


def screens(base: str) -> list[tuple[str, str, str]]:
    """(file name, hash path, test id that shows the screen is ready)."""
    high = api(base, "/api/alerts?level=High&limit=1")["items"][0]["id"]
    burst = api(base, "/api/alerts?user=aishwarya&rule=BURST&limit=1")["items"][0]["id"]
    case = api(base, "/api/cases?limit=1")["items"][0]
    return [
        ("01_overview", "/#/", "sentence"),
        ("02_alert_centre", "/#/alerts", "alert-row"),
        ("03_alert_centre_learned", "/#/alerts?order=learned", "points"),
        ("04_high_alert_detail", f"/#/alerts/{high}", "ledger-total"),
        ("05_aishwarya_burst_detail", f"/#/alerts/{burst}", "detail"),
        ("06_cases", "/#/cases", "case-table"),
        ("07_case_page", f"/#/cases/{case['id']}", "timeline"),
        ("08_blind_spot_map", f"/#/people/{case['user_key']}", "map-none"),
        ("09_import", "/#/import", "import"),
        ("10_add_login", "/#/add", "story-help"),
        ("11_judge_challenge", "/#/challenge", "templates"),
    ]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=REPO / "review" / "overnight_screens")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    bad = 0
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "screens.db"
        port = free_port()
        env = {**os.environ, "VIZHI_DB": str(db), "VIZHI_PORT": str(port)}
        proc = subprocess.Popen(  # noqa: S603
            [sys.executable, "tools/demo.py"], cwd=REPO, env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )  # fmt: skip
        base = f"http://127.0.0.1:{port}"
        try:
            wait_until_up(base, proc)
            todo = screens(base)
            with sync_playwright() as p:
                browser = p.chromium.launch()
                for vp in SIZES:
                    ctx = browser.new_context(viewport=vp, bypass_csp=True)  # type: ignore[arg-type]
                    page: Page = ctx.new_page()
                    for name, path, ready in todo:
                        page.goto(base + path)
                        page.get_by_test_id(ready).first.wait_for()
                        page.wait_for_timeout(400)
                        size = str(vp["width"])
                        page.screenshot(path=str(args.out / f"{name}_{size}.png"),
                                        full_page=True)  # fmt: skip
                        found = axe(page)
                        width = page.evaluate("document.documentElement.scrollWidth")
                        ok = not found and width <= vp["width"]
                        bad += not ok
                        lines.append(f"{name} {size}: axe {len(found)} problems"
                                     f"{' ' + '; '.join(found) if found else ''};"
                                     f" page width {width} for a {vp['width']} window"
                                     f" {'OK' if ok else 'PROBLEM'}")  # fmt: skip
                    ctx.close()
                browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=15)
    lines.append(f"screens {len(lines)}, problems {bad}")
    (args.out / "report.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    raise SystemExit(1 if bad else 0)


if __name__ == "__main__":
    main()
