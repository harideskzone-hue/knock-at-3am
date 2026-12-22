"""Fix 2: `make demo` serves the BUILT page under the strict CSP, with the external network
blocked; `make dev` starts both servers and stops them cleanly."""

from __future__ import annotations

import time
from pathlib import Path

from playwright.sync_api import BrowserContext, Page, expect

from tests.db_helpers import new_db
from tests.e2e.conftest import (
    LiveServer,
    _stop_group,
    free_port,
    port_is_open,
    start_make,
    wait_until_up,
)
from tests.e2e.test_health_page import NetworkGuard, watch


def test_demo_serves_the_built_page_under_the_strict_policy_with_network_blocked(
    demo_server: LiveServer, page: Page, context: BrowserContext
) -> None:
    guard = NetworkGuard(demo_server.port)
    context.route("**/*", guard)
    problems = watch(page)

    response = page.goto(demo_server.url + "/")
    assert response is not None
    csp = response.headers["content-security-policy"]
    assert "default-src 'none'" in csp and "script-src 'self'" in csp
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp

    expect(page.get_by_test_id("status")).to_have_attribute("data-state", "ok")
    expect(page.get_by_text("Server healthy")).to_be_visible()
    # It is the built bundle, not a dev-server page: hashed asset files, no Vite client.
    html = page.content()
    assert "/assets/index-" in html
    assert "@vite/client" not in html and "@react-refresh" not in html
    assert guard.blocked == [], guard.blocked
    assert problems == [], problems


def test_demo_refuses_a_foreign_host_name(demo_server: LiveServer) -> None:
    import urllib.error
    import urllib.request

    req = urllib.request.Request(  # noqa: S310
        demo_server.url + "/api/health", headers={"Host": "evil.example"}
    )
    try:
        urllib.request.urlopen(req)  # noqa: S310
    except urllib.error.HTTPError as err:
        assert err.code == 400
    else:
        raise AssertionError("a foreign Host header was accepted")


def test_make_dev_starts_both_servers_page_is_healthy_and_stops_cleanly(
    tmp_path: Path, page: Page
) -> None:
    db = new_db(tmp_path)
    api_port, web_port = free_port(), free_port()
    process = start_make(
        "dev", {"VIZHI_DB": str(db), "VIZHI_PORT": str(api_port), "VIZHI_WEB_PORT": str(web_port)}
    )
    try:
        wait_until_up(f"http://127.0.0.1:{api_port}", process)
        deadline = time.monotonic() + 30
        while not port_is_open(web_port) and time.monotonic() < deadline:
            time.sleep(0.2)
        assert port_is_open(web_port), "the dev server did not start"

        page.goto(f"http://127.0.0.1:{web_port}/")
        expect(page.get_by_test_id("status")).to_have_attribute("data-state", "ok")
        expect(page.get_by_text("Server healthy")).to_be_visible()
    finally:
        _stop_group(process)

    assert process.poll() is not None
    deadline = time.monotonic() + 10
    while (port_is_open(api_port) or port_is_open(web_port)) and time.monotonic() < deadline:
        time.sleep(0.2)
    assert not port_is_open(api_port), "the API server was left running"
    assert not port_is_open(web_port), "the dev server was left running"
