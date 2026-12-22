"""Test 11: the page shows healthy with external network blocked, and an error state when the
server is stopped. Also: loopback-only listening and a strict CSP seen by a real browser."""

from __future__ import annotations

import json
import subprocess
import urllib.request

from playwright.sync_api import BrowserContext, Page, Route, expect

from tests.e2e.conftest import LiveServer


class NetworkGuard:
    """Allow only this server; abort and record everything else."""

    def __init__(self, port: int) -> None:
        self.port = port
        self.blocked: list[str] = []

    def __call__(self, route: Route) -> None:
        url = route.request.url
        if url.startswith((f"http://127.0.0.1:{self.port}/", f"http://localhost:{self.port}/")):
            route.continue_()
        else:
            self.blocked.append(url)
            route.abort()


def watch(page: Page) -> list[str]:
    problems: list[str] = []
    page.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))
    page.on(
        "console",
        lambda m: (
            problems.append(f"console {m.type}: {m.text}")
            if m.type in ("error", "warning")
            else None
        ),
    )
    return problems


def test_page_is_healthy_with_the_external_network_blocked(
    server: LiveServer, page: Page, context: BrowserContext
) -> None:
    guard = NetworkGuard(server.port)
    context.route("**/*", guard)
    problems = watch(page)

    response = page.goto(server.url + "/")
    assert response is not None
    csp = response.headers["content-security-policy"]
    assert "default-src 'none'" in csp and "unsafe-inline" not in csp

    status = page.get_by_test_id("status")
    expect(status).to_have_attribute("data-state", "ok")
    expect(status).to_contain_text("Server healthy")

    # The numbers on the page are the server's own, fetched now, not typed into the page.
    with urllib.request.urlopen(server.url + "/api/health") as res:  # noqa: S310
        truth = json.load(res)
    expect(page.get_by_test_id("version")).to_have_text(truth["version"])
    expect(page.get_by_test_id("schema-version")).to_have_text(str(truth["schema_version"]))
    expect(page.get_by_test_id("database")).to_have_text("ok")

    assert guard.blocked == [], f"the page tried to reach outside: {guard.blocked}"
    assert problems == [], f"console problems (a CSP violation would show here): {problems}"


def test_page_shows_an_error_when_the_server_is_stopped(
    server: LiveServer, page: Page, context: BrowserContext
) -> None:
    guard = NetworkGuard(server.port)
    context.route("**/*", guard)
    page.goto(server.url + "/")
    expect(page.get_by_test_id("status")).to_have_attribute("data-state", "ok")

    server.stop()
    page.get_by_role("button", name="Check again").click()

    status = page.get_by_test_id("status")
    expect(status).to_have_attribute("data-state", "down")
    # Scoped to the status strip: since Phase 3 the Overview may show its own error as well.
    health = page.get_by_role("region", name="Server status")
    expect(health.get_by_role("alert")).to_contain_text("Cannot reach the VIZHI server")
    expect(page.get_by_text("Server healthy")).to_have_count(0)
    assert guard.blocked == []


def test_page_shows_an_error_when_the_database_is_gone(
    server: LiveServer, page: Page, context: BrowserContext
) -> None:
    context.route("**/*", NetworkGuard(server.port))
    page.goto(server.url + "/")
    expect(page.get_by_test_id("status")).to_have_attribute("data-state", "ok")

    for suffix in ("", "-wal", "-shm"):
        server.db_path.with_name(server.db_path.name + suffix).unlink(missing_ok=True)
    page.get_by_role("button", name="Check again").click()

    expect(page.get_by_test_id("status")).to_have_attribute("data-state", "unhealthy")
    expect(page.get_by_test_id("detail")).to_contain_text("missing")
    expect(page.get_by_text("Server healthy")).to_have_count(0)


def test_server_listens_on_loopback_only(server: LiveServer) -> None:
    out = subprocess.run(
        ["lsof", "-nP", "-a", "-iTCP", "-sTCP:LISTEN", "-p", str(server.process.pid)],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    listening = [line for line in out.splitlines() if "LISTEN" in line]
    assert listening, out
    for line in listening:
        assert f"127.0.0.1:{server.port}" in line, line
        assert "*:" not in line and "0.0.0.0" not in line, line  # noqa: S104
