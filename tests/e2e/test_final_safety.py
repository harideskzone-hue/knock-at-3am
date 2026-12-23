"""Final safety fixes in a real browser: a mistyped year does not empty the chart; Add a login asks
before sending a date outside the data; and the exact stage demo, from a fresh demo database,
with the Overview open in a second window the whole time."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.e2e.conftest import REPO, LiveServer, free_port, wait_until_up
from tests.e2e.test_phase3_ui import get, load_sample, send

OUTSIDE = "This date is outside your data. Send anyway?"


def test_a_login_dated_2062_keeps_the_chart_and_says_so(server: LiveServer, page: Page) -> None:
    load_sample(server)
    send(server, ("typo", "2062-06-08 02:30", "Chennai", True))
    o = get(server, "/api/overview")
    n = o["clock_problems"]
    page.goto(server.url + "/#/")
    expect(page.locator("#chart-heading")).to_have_text(
        "Every login 24 Nov to 23 Dec 2026"  # new look: shortened caption
    )
    expect(page.get_by_test_id("chart")).to_have_attribute("data-mode", "canvas")
    expect(page.get_by_test_id("dates")).to_have_text("23 Nov to 23 Dec 2026")
    expect(page.get_by_test_id("future-dates")).to_have_text(
        "1 login has a future date. Check its year."
        if n == 1
        else f"{n} logins have a future date. Check their years."
    )
    page.goto(server.url + "/#/alerts?user=typo")
    expect(page.get_by_test_id("alert-row")).to_have_count(1)  # stored, counted and listed


def records(server: LiveServer) -> int:
    total: int = get(server, "/api/records?limit=1")["total"]
    return total


def test_add_a_login_asks_before_sending_a_date_outside_the_data(
    server: LiveServer, page: Page
) -> None:
    load_sample(server)
    start = records(server)
    page.goto(server.url + "/#/add")
    expect(page.get_by_test_id("connection")).to_have_attribute("data-state", "live")
    page.get_by_role("textbox", name="User").fill("typo")
    when = page.get_by_role("textbox", name="Time")
    for bad, button in (
        ("2062-01-01 10:00", "Send login"),
        ("2020-01-01 10:00", "Send login"),
        ("2062-01-01 10:00", "Send 5 failed logins"),
    ):
        when.fill(bad)
        page.get_by_role("button", name=button, exact=True).click()
        expect(page.get_by_test_id("outside-question")).to_contain_text(OUTSIDE)
        page.get_by_role("button", name="Cancel").click()
        expect(page.get_by_test_id("outside-question")).to_have_count(0)
        assert records(server) == start, bad  # nothing was sent
    when.fill("2062-01-01 10:00")
    page.get_by_role("button", name="Send login", exact=True).click()
    page.get_by_role("button", name="Send anyway").click()
    expect(page.get_by_test_id("add-result")).to_contain_text("Stored 1 record")
    assert records(server) == start + 1
    when.fill("2026-12-20 10:00")  # inside the data: no question
    page.get_by_role("button", name="Send login", exact=True).click()
    expect(page.get_by_test_id("add-result")).to_contain_text("Stored 1 record")
    expect(page.get_by_test_id("outside-question")).to_have_count(0)
    assert records(server) == start + 2


# ---- the exact stage demo -------------------------------------------------------------------
@pytest.fixture
def demo(tmp_path: Path) -> Iterator[LiveServer]:
    """tools/demo.py on a database that does not exist yet: it loads the sample, as on stage."""
    db = tmp_path / "demo.db"
    port = free_port()
    env = {**os.environ, "VIZHI_DB": str(db), "VIZHI_PORT": str(port)}
    proc = subprocess.Popen([sys.executable, "tools/demo.py"], cwd=REPO, env=env)  # noqa: S603
    live = LiveServer(proc, port, db)
    try:
        wait_until_up(live.url, proc)
        yield live
    finally:
        live.stop()


def test_the_stage_demo(demo: LiveServer, browser: Browser) -> None:
    ctx = browser.new_context(viewport={"width": 1366, "height": 768})
    stage = ctx.new_page()  # window 1: Overview, never reloaded
    add = ctx.new_page()  # window 2: Add a login, then the Alert centre
    try:
        stage.goto(demo.url + "/#/")
        expect(stage.get_by_test_id("connection")).to_have_attribute("data-state", "live")
        expect(stage.get_by_role("link", name="All 248 alerts")).to_be_visible()
        stage.evaluate("window.__same_page = 1")
        add.goto(demo.url + "/#/add")
        expect(add.get_by_test_id("connection")).to_have_attribute("data-state", "live")

        def form(city: str, time: str, ok: bool | None = None) -> None:
            add.get_by_role("textbox", name="User").fill("meera")
            add.get_by_label("City").fill(city)
            add.get_by_role("textbox", name="Time").fill(time)
            if ok is not None:
                add.get_by_label("Succeeded" if ok else "Failed").check()

        def meera() -> list[tuple[str, str]]:
            items = get(demo, "/api/alerts?user=meera&limit=50")["items"]
            return sorted((a["rule"], a["level"]) for a in items)

        # a) a normal login: nothing new
        form("Chennai", "2026-12-21 09:45", ok=True)
        add.get_by_role("button", name="Send login", exact=True).click()
        expect(add.get_by_test_id("add-result")).to_contain_text("No alert was raised")
        expect(stage.get_by_role("link", name="All 248 alerts")).to_be_visible()
        assert get(demo, "/api/alerts?limit=1")["total"] == 248

        # b) five failures from Istanbul: two new Medium alerts
        form("Istanbul", "2026-12-21 10:00")
        add.get_by_role("button", name="Send 5 failed logins", exact=True).click()
        expect(stage.get_by_role("link", name="All 250 alerts")).to_be_visible(timeout=5000)
        assert meera() == [("BURST", "Medium"), ("TWO_CITY", "Medium")]

        # c) the success: both become High, places 1 and 2, and the headline says so
        form("Istanbul", "2026-12-21 10:05", ok=True)
        add.get_by_role("button", name="Send login", exact=True).click()
        expect(stage.get_by_test_id("sentence")).to_contain_text(
            "26 High alerts from 7 people. Start with meera", timeout=5000
        )
        assert meera() == [("BURST", "High"), ("TWO_CITY", "High")]
        top = get(demo, "/api/alerts?limit=2")["items"]
        assert [(a["user_key"], a["position"]) for a in top] == [("meera", 1), ("meera", 2)]
        worst = stage.get_by_test_id("worst-link")
        expect(worst.nth(0)).to_contain_text("meera")
        expect(worst.nth(1)).to_contain_text("meera")
        expect(stage.get_by_role("link", name="All 250 alerts")).to_be_visible()

        # d) a night login: one new Low
        form("Istanbul", "2026-12-22 02:30", ok=True)
        add.get_by_role("button", name="Send login", exact=True).click()
        expect(stage.get_by_role("link", name="All 251 alerts")).to_be_visible(timeout=5000)
        assert meera() == [("BURST", "High"), ("NIGHT", "Low"), ("TWO_CITY", "High")]

        # e) the Alert centre filtered by meera shows exactly 3
        add.goto(demo.url + "/#/alerts?user=meera")
        expect(add.get_by_test_id("showing")).to_contain_text("Showing 1-3 of 3")
        expect(add.get_by_test_id("alert-row")).to_have_count(3)
        assert stage.evaluate("window.__same_page") == 1  # the Overview never reloaded
    finally:
        ctx.close()
