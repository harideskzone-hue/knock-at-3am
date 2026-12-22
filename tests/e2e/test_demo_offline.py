"""Phase 3 Part E9: `make demo` with the network blocked for the whole process tree (macOS
sandbox profile tools/no_network.sb). An empty demo database is loaded with the sample file
through the real import; a second start does not load it again."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import BrowserContext, Page, expect

from tests.e2e.conftest import REPO, LiveServer, _stop_group, free_port, wait_until_up
from tests.e2e.test_health_page import NetworkGuard, watch

PROFILE = REPO / "tools" / "no_network.sb"
SAMPLE = REPO / "samples" / "sample_logins.csv"


def offline(*cmd: str) -> list[str]:
    # macOS only (the target machine); elsewhere this fails loudly instead of skipping
    return ["sandbox-exec", "-f", str(PROFILE), *cmd]


def overview(url: str) -> dict[str, object]:
    with urllib.request.urlopen(url + "/api/overview", timeout=30) as r:  # noqa: S310
        return dict(json.loads(r.read()))


def demo(db: Path, port: int) -> subprocess.Popen[bytes]:
    env = {**os.environ, "VIZHI_DB": str(db), "VIZHI_PORT": str(port)}
    return subprocess.Popen(offline("make", "demo"), cwd=REPO, env=env, start_new_session=True)  # noqa: S603


def test_the_sandbox_really_blocks_the_network() -> None:
    probe = (
        "import socket\n"
        "s = socket.socket(); s.settimeout(5)\n"
        "try:\n    s.connect(('1.1.1.1', 443))\nexcept OSError:\n    raise SystemExit(7)\n"
    )
    assert subprocess.run(offline(sys.executable, "-c", probe), check=False).returncode == 7  # noqa: S603


def test_make_demo_offline_loads_the_sample_into_an_empty_demo_db_once(
    tmp_path: Path, page: Page, context: BrowserContext
) -> None:
    db = tmp_path / "demo.db"  # does not exist yet: a first run from a clean clone
    rows = len(SAMPLE.read_bytes().splitlines()) - 1
    port = free_port()
    proc = demo(db, port)
    live = LiveServer(proc, port, db)
    try:
        wait_until_up(live.url, proc)
        first = overview(live.url)
        assert first["records"] == rows
        assert first["sentence"] == (
            "24 alerts need reading first. "
            "Start with suresh: Chennai and Amsterdam within 46 minutes."
        )
        guard = NetworkGuard(port)
        context.route("**/*", guard)
        problems = watch(page)
        page.goto(live.url + "/#/")
        expect(page.get_by_test_id("made-up")).to_have_text("Made-up data")
        expect(page.get_by_test_id("worst-link").first).to_contain_text("suresh")
        assert guard.blocked == [] and problems == []
    finally:
        _stop_group(proc)
    proc = demo(db, port)  # second start: the demo DB is not empty, nothing is loaded again
    try:
        wait_until_up(live.url, proc)
        assert overview(live.url)["records"] == rows
    finally:
        _stop_group(proc)
