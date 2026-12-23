"""Phase 3 Part D details in a real browser: clicking an alert dot opens its alert, the night
band is shaded and labelled, filters say what they hide and clear in one click, the loading,
error and busy (503) states, and reduced motion."""

from __future__ import annotations

import json
import urllib.request

from playwright.sync_api import Page, Route, expect

from tests.e2e.conftest import LiveServer


def send(server: LiveServer, *items: tuple[str, str, str, bool]) -> None:
    body = json.dumps([{"user": u, "time": t, "city": c, "success": ok} for u, t, c, ok in items])
    req = urllib.request.Request(  # noqa: S310
        server.url + "/api/events", data=body.encode(), method="POST"
    )
    req.add_header("Content-Type", "application/json")
    req.add_header("X-VIZHI-Request", "1")
    with urllib.request.urlopen(req, timeout=30):  # noqa: S310
        pass


def few(server: LiveServer) -> None:
    send(
        server,
        *[("meena", f"2026-03-02 10:{2 * i:02d}", "Chennai", False) for i in range(5)],
        ("owl", "2026-03-03 02:30", "Chennai", True),
        ("ravi", "2026-03-04 12:00", "Chennai", True),
    )


def test_clicking_an_alert_dot_opens_its_alert(server: LiveServer, page: Page) -> None:
    few(server)
    page.goto(server.url + "/#/")
    expect(page.get_by_test_id("chart")).to_have_attribute("data-mode", "svg")
    dot = page.locator("path.alert-dot").first
    alert_id = dot.get_attribute("data-alert")
    assert alert_id is not None
    box = dot.bounding_box()
    assert box is not None
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    expect(page).to_have_url(f"{server.url}/#/alerts/{alert_id}")
    expect(page.get_by_test_id("detail")).to_be_visible()


def test_the_night_band_is_shaded_and_labelled_and_shapes_differ(
    server: LiveServer, page: Page
) -> None:
    few(server)
    page.goto(server.url + "/#/")
    chart = page.get_by_test_id("chart")
    expect(chart.locator("rect.night-band").first).to_be_attached()
    expect(chart.locator("text.night-label")).to_have_text("1 to 4 a.m.")
    expect(chart).to_contain_text("1 to 4 a.m. company time, when the night rule applies")
    # failures are crosses (stroked, unfilled); alert records are filled shapes
    fills = page.locator("svg.dots path").evaluate_all(
        "els => els.map(e => [e.getAttribute('fill'), e.dataset.alert ?? null])"
    )
    # new look: logins in no alert are hollow or light grey; alert records are coloured
    quiet = {f for f, a in fills if a is None}
    assert quiet and quiet <= {"none", "#8f99ae"}
    assert all(f not in quiet | {"none"} for f, a in fills if a is not None)
    assert any(a for _, a in fills)


def test_filters_say_what_they_hide_and_clear_in_one_click(server: LiveServer, page: Page) -> None:
    few(server)
    page.goto(server.url + "/#/alerts?level=Low")
    expect(page.get_by_test_id("filters-hiding")).to_contain_text(
        "Filters are on: 1 of 2 alerts are hidden."
    )
    expect(page.get_by_test_id("showing")).to_contain_text("Showing 1-1 of 1")
    page.get_by_role("button", name="Clear filters").click()
    expect(page.get_by_test_id("filters-hiding")).to_have_count(0)
    expect(page.get_by_test_id("showing")).to_contain_text("Showing 1-2 of 2")
    assert page.url.endswith("/#/alerts")


def test_loading_error_and_busy_states(server: LiveServer, page: Page) -> None:
    few(server)
    answer = {"status": 503}
    held: list[Route] = []

    def handle(route: Route) -> None:
        if answer["status"] == 0:
            held.append(route)  # never answered while we look at the loading state
        else:
            route.fulfill(status=answer["status"], json={"detail": "the test says no"})

    page.route("**/api/alerts?*", handle)
    page.goto(server.url + "/#/alerts")
    expect(page.get_by_test_id("problem")).to_contain_text(
        "Busy: The database is busy. Nothing was stored: send again in a moment."
    )
    answer["status"] = 500
    page.get_by_role("button", name="Try again").click()
    expect(page.get_by_test_id("problem")).to_contain_text("Problem:")
    expect(page.get_by_test_id("problem")).to_contain_text("the test says no")
    answer["status"] = 0
    page.goto(server.url + "/#/alerts?level=High")
    expect(page.get_by_role("status").filter(has_text="Loading alerts")).to_be_visible()
    for route in held:
        route.abort()
    page.unroute("**/api/alerts?*")


def test_reduced_motion_turns_the_new_mark_animation_off(server: LiveServer, page: Page) -> None:
    page.emulate_media(reduced_motion="reduce")
    page.goto(server.url + "/#/alerts?sort=newest")
    expect(page.get_by_test_id("connection")).to_have_attribute("data-state", "live")
    send(server, ("nila", "2026-03-02 02:30", "Chennai", True))
    mark = page.get_by_test_id("new-mark")
    expect(mark).to_be_visible()
    assert mark.evaluate("e => getComputedStyle(e).animationName") == "none"
    page.emulate_media(reduced_motion="no-preference")
    assert mark.evaluate("e => getComputedStyle(e).animationName") == "new-in"
