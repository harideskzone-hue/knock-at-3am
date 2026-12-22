"""Phase 3 and 3.1 report: PNG screenshots of every screen at 1366x768 and 390 px wide, and the
detail page of the aishwarya burst, from a fresh database loaded with
samples/sample_logins.csv through the real import path.

    python tools/screens.py [--out review/phase3_screens]
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from playwright.sync_api import Page, ViewportSize, sync_playwright  # noqa: E402

from tests.e2e.conftest import free_port, wait_until_up  # noqa: E402

SIZES: dict[str, ViewportSize] = {
    "1366": {"width": 1366, "height": 768},
    "390": {"width": 390, "height": 844},
}


def shoot(page: Page, out: Path, name: str, size: str) -> None:
    page.wait_for_timeout(400)
    page.screenshot(path=str(out / f"{name}_{size}.png"), full_page=size == "390")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=REPO / "review" / "phase3_screens")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "screens.db"
        port = free_port()
        env = {**os.environ, "VIZHI_DB": str(db), "VIZHI_PORT": str(port)}
        proc = subprocess.Popen(  # noqa: S603
            [sys.executable, "tools/demo.py"],
            cwd=REPO,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        base = f"http://127.0.0.1:{port}"
        try:
            wait_until_up(base, proc)
            with sync_playwright() as p:
                browser = p.chromium.launch()
                for size, vp in SIZES.items():
                    page = browser.new_page(viewport=vp)
                    page.goto(base + "/#/")
                    page.get_by_test_id("sentence").wait_for()
                    shoot(page, args.out, "1_overview", size)
                    page.goto(base + "/#/alerts")
                    page.get_by_test_id("alert-row").first.wait_for()
                    shoot(page, args.out, "2_alert_centre", size)
                    page.goto(base + "/#/alerts?level=High")
                    first = page.get_by_test_id("alert-row").first.get_attribute("data-id")
                    page.goto(base + f"/#/alerts/{first}")
                    page.get_by_test_id("detail").wait_for()
                    shoot(page, args.out, "3_high_alert_detail", size)
                    page.goto(base + "/#/alerts?user=aishwarya&rule=BURST")
                    burst = page.get_by_test_id("alert-row").first
                    burst.wait_for()
                    if "Istanbul" not in burst.inner_text():
                        raise SystemExit(f"not the aishwarya burst: {burst.inner_text()}")
                    page.goto(base + f"/#/alerts/{burst.get_attribute('data-id')}")
                    page.get_by_test_id("detail").wait_for()
                    shoot(page, args.out, "6_aishwarya_burst_detail", size)
                    page.goto(base + "/#/import")
                    page.get_by_test_id("import").wait_for()
                    shoot(page, args.out, "4_import", size)
                    page.close()
                # Last, at both sizes: sending logins changes the alerts the screens above show.
                for size, vp in SIZES.items():
                    page = browser.new_page(viewport=vp)
                    page.goto(base + "/#/add")
                    page.get_by_role("textbox", name="User").fill(f"screen.{size}")
                    page.get_by_label("Time (YYYY-MM-DD HH:MM)").fill("2026-12-20 11:00")
                    page.get_by_role("button", name="Send 5 failed logins, then a success").click()
                    page.get_by_test_id("added-alert").first.wait_for()
                    shoot(page, args.out, "5_add_login_after_new_alert", size)
                    page.close()
                browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=15)
    for f in sorted(args.out.glob("*.png")):
        print(f.name, f.stat().st_size)


if __name__ == "__main__":
    main()
