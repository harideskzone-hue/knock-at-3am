"""Phase 3 Part E9: `make demo` with the network blocked for the whole process tree (macOS
sandbox profile tools/no_network.sb; on Linux a network namespace with only loopback). An empty
demo database is loaded with the sample file through the real import; a second start does not
load it again."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import BrowserContext, Page, expect

from tests.e2e import ns_bridge
from tests.e2e.conftest import REPO, LiveServer, _stop_group, free_port, wait_until_up
from tests.e2e.test_health_page import NetworkGuard, watch

PROFILE = REPO / "tools" / "no_network.sb"
SAMPLE = REPO / "samples" / "sample_logins.csv"
BRIDGE = Path(__file__).with_name("ns_bridge.py")


def offline(*cmd: str) -> list[str]:
    """The command with every outbound connection refused except loopback. macOS (the target
    machine): the sandbox profile. Linux (CI): a new network namespace holding only loopback.
    Anywhere else this fails loudly instead of skipping."""
    if sys.platform == "darwin":
        return ["sandbox-exec", "-f", str(PROFILE), *cmd]
    if sys.platform.startswith("linux"):
        up_lo = 'ip link set lo up && exec "$@"'
        return ["unshare", "--user", "--map-root-user", "--net", "sh", "-c", up_lo, "sh", *cmd]
    raise RuntimeError(f"no way to block the network on {sys.platform}")


def overview(url: str) -> dict[str, object]:
    with urllib.request.urlopen(url + "/api/overview", timeout=30) as r:  # noqa: S310
        return dict(json.loads(r.read()))


def demo(db: Path, port: int) -> subprocess.Popen[bytes]:
    env = {**os.environ, "VIZHI_DB": str(db), "VIZHI_PORT": str(port)}
    cmd: tuple[str, ...] = ("make", "demo")
    if sys.platform.startswith("linux"):
        # the namespace has its own loopback: reach the server through tests/e2e/ns_bridge.py
        bridge = f'"{sys.executable}" "{BRIDGE}" "{bridge_socket(db)}" {port} & exec "$@"'
        cmd = ("sh", "-c", bridge, "sh", *cmd)
    return subprocess.Popen(offline(*cmd), cwd=REPO, env=env, start_new_session=True)  # noqa: S603


def bridge_socket(db: Path) -> Path:
    return db.parent / "bridge.sock"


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
    outside = ns_bridge.outside(port, str(bridge_socket(db))) if sys.platform != "darwin" else None
    proc = demo(db, port)
    live = LiveServer(proc, port, db)
    try:
        wait_until_up(live.url, proc)
        first = overview(live.url)
        assert first["records"] == rows
        assert first["sentence"] == (
            "24 High alerts from 6 people. "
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
        if outside is not None:
            outside.close()
