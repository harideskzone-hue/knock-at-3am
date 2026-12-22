"""Step A in a real browser: the Overview line and panel for new-country-1, the layout at both
sizes, the story played twice without a reload, hostile names as text, and axe."""

from __future__ import annotations

import json
from collections.abc import Iterator

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.db_helpers import new_db
from tests.e2e.conftest import LiveServer
from tests.e2e.test_phase3_ui import AXE, SIZES, axe, get, load_sample, post, start

LINE = "Beyond the three rules: 3 logins from a new country that no required rule caught"
PRIYA = (
    "priya: first successful login from Belarus (Minsk). 84 earlier logins, none from there. "
    "No required rule caught this. Ask priya if it was them."
)
VERDICT = "The three required rules raised nothing. The extra check noticed a new country."


@pytest.fixture(scope="module")
def sample(tmp_path_factory: pytest.TempPathFactory) -> Iterator[LiveServer]:
    live = start(new_db(tmp_path_factory.mktemp("nc")))
    try:
        load_sample(live)
        yield live
    finally:
        live.stop()


def test_the_line_links_to_the_panel_in_the_right_order(sample: LiveServer, page: Page) -> None:
    page.set_viewport_size(SIZES[0])  # type: ignore[arg-type]
    page.goto(sample.url + "/#/")
    line = page.get_by_test_id("beyond-line")
    expect(line).to_have_text(LINE)
    panel = page.get_by_test_id("beyond-panel")
    expect(page.get_by_test_id("notices-uncaught").get_by_test_id("notice")).to_have_count(3)
    expect(page.get_by_test_id("notices-caught").get_by_test_id("notice")).to_have_count(2)
    notices = panel.get_by_test_id("notice")
    assert [notices.nth(i).get_attribute("data-caught") for i in range(5)] == ["no"] * 3 + [
        "yes"
    ] * 2
    expect(panel).to_contain_text(PRIYA)
    expect(panel).to_contain_text("2026-12-11 06:52:18 company time")
    expect(panel).to_contain_text("priya,2026-12-11 06:52:18,Minsk,true")
    expect(page.get_by_test_id("notices-caught")).to_contain_text("also in a required alert")
    text = panel.inner_text()
    for word in ("hacked", "attack", " AI", "score", " her ", " him "):
        assert word not in text, word
    assert page.evaluate("window.scrollY") == 0
    line.get_by_role("button").click()
    page.wait_for_function("window.scrollY > 0")
    assert page.evaluate("document.activeElement.id") == "beyond-panel"
    box = panel.bounding_box()
    assert box is not None and box["y"] < 768
    # the required alert totals never include notices
    expect(page.get_by_role("link", name="All 248 alerts")).to_be_visible()
    caught = page.get_by_test_id("notices-caught").get_by_role("link").first
    caught.click()
    expect(page.get_by_test_id("detail")).to_be_visible()


def test_wide_layout_still_fits_with_the_line(sample: LiveServer, page: Page) -> None:
    page.set_viewport_size(SIZES[0])  # type: ignore[arg-type]
    page.goto(sample.url + "/#/")
    expect(page.get_by_test_id("worst-link")).to_have_count(5)
    expect(page.get_by_test_id("beyond-line")).to_be_visible()
    must = {
        "headline": page.get_by_test_id("sentence"),
        "beyond line": page.get_by_test_id("beyond-line"),
        "numbers": page.get_by_test_id("level-counts"),
        "small line": page.get_by_test_id("small-facts"),
        "chart": page.locator("canvas.dots"),
        **{f"worst {i + 1}": page.get_by_test_id("worst-link").nth(i) for i in range(5)},
    }
    for name, loc in must.items():
        box = loc.bounding_box()
        assert box is not None, name
        assert box["y"] >= 0 and box["y"] + box["height"] <= 768, (name, box)


def test_narrow_layout_puts_the_line_after_the_headline(sample: LiveServer, page: Page) -> None:
    page.set_viewport_size(SIZES[1])  # type: ignore[arg-type]
    page.goto(sample.url + "/#/")
    expect(page.get_by_test_id("worst-link")).to_have_count(5)
    b = {
        k: page.get_by_test_id(k).bounding_box()
        for k in ("sentence", "beyond-line", "worst", "chart", "beyond-panel")
    }
    assert all(b.values()), b
    s, line, worst = b["sentence"], b["beyond-line"], b["worst"]
    assert s and line and worst and b["chart"] and b["beyond-panel"]
    assert s["y"] + s["height"] <= line["y"] and line["y"] + line["height"] <= worst["y"]
    assert b["chart"]["y"] < b["beyond-panel"]["y"]
    assert page.evaluate("document.documentElement.scrollWidth") <= 390


def test_the_story_played_twice(server: LiveServer, browser: Browser) -> None:
    load_sample(server)
    ctx = browser.new_context(viewport=SIZES[0])  # type: ignore[arg-type]
    add, overview = ctx.new_page(), ctx.new_page()
    try:
        overview.goto(server.url + "/#/")
        expect(overview.get_by_test_id("beyond-line")).to_have_text(LINE)
        overview.evaluate("window.__same = 1")
        add.goto(server.url + "/#/add")
        expect(add.get_by_test_id("connection")).to_have_attribute("data-state", "live")
        help_text = add.get_by_test_id("story-help")
        expect(help_text).to_contain_text("7 to 21 Dec 2026")
        expect(help_text).to_contain_text("Bucharest")
        button = add.get_by_role("button", name="Play the story")
        assert button.get_attribute("aria-describedby") == "story-help"
        for n, line in ((1, "4 logins"), (2, "5 logins")):
            button.click()
            verdict = add.get_by_test_id("story-verdict")
            expect(verdict).to_have_text(VERDICT, timeout=15_000)
            notice = add.get_by_test_id("story-notice")
            expect(notice).to_have_count(1)
            expect(notice).to_contain_text(
                f"story-{n}: first successful login from Romania (Bucharest). 16 earlier logins,"
                f" none from there. No required rule caught this. Ask story-{n} if it was them."
            )
            expect(add.get_by_test_id("story-result")).to_contain_text(
                f"story-{n}: stored 17 records."
            )
            assert get(server, f"/api/alerts?user=story-{n}")["total"] == 0
            expect(overview.get_by_test_id("beyond-line")).to_have_text(
                LINE.replace("3 logins", line), timeout=5000
            )
        expect(overview.get_by_role("link", name="All 248 alerts")).to_be_visible()
        assert overview.evaluate("window.__same") == 1  # no reload
    finally:
        ctx.close()


def test_hostile_names_are_shown_as_text(server: LiveServer, page: Page) -> None:
    name = '<img src=x onerror="window.__hit=1">'
    rows = [
        {"user": name, "time": f"2026-12-{d:02d} 10:00", "city": "Chennai", "success": True}
        for d in range(1, 12)
    ] + [{"user": name, "time": "2026-12-15 10:00", "city": "Minsk", "success": True}]
    post(server, "/api/events", json.dumps(rows).encode(), "application/json")
    page.goto(server.url + "/#/")
    panel = page.get_by_test_id("beyond-panel")
    expect(panel).to_contain_text(name + ": first successful login from Belarus (Minsk).")
    assert page.evaluate("window.__hit") is None
    assert page.locator("#beyond-panel img").count() == 0


def test_axe_on_the_overview_panel_and_after_the_story(
    sample: LiveServer, browser: Browser
) -> None:
    assert AXE.is_file()
    for size in SIZES:
        ctx = browser.new_context(viewport=size, bypass_csp=True)  # type: ignore[arg-type]
        page = ctx.new_page()
        try:
            page.goto(sample.url + "/#/")
            expect(page.get_by_test_id("beyond-panel")).to_be_visible()
            assert axe(page) == [], size
            page.goto(sample.url + "/#/add")
            page.get_by_role("button", name="Play the story").click()
            expect(page.get_by_test_id("story-verdict")).to_be_visible(timeout=15_000)
            assert axe(page) == [], size
        finally:
            ctx.close()


def test_the_panel_pages_through_many_notices(server: LiveServer, page: Page) -> None:
    rows = []
    for u in range(25):
        rows += [
            {
                "user": f"p{u}",
                "time": f"2026-12-{d:02d} 10:{u:02d}",
                "city": "Chennai",
                "success": True,
            }  # fmt: skip
            for d in range(1, 12)
        ]
        rows.append({"user": f"p{u}", "time": f"2026-12-15 10:{u:02d}", "city": "Minsk",
                     "success": True})  # fmt: skip
    post(server, "/api/events", json.dumps(rows).encode(), "application/json")
    page.goto(server.url + "/#/")
    expect(page.get_by_test_id("notice")).to_have_count(20)
    expect(page.get_by_test_id("beyond-shown")).to_have_text("Showing 20 of 25.")
    page.get_by_role("button", name="Show more").click()
    expect(page.get_by_test_id("notice")).to_have_count(25)
    expect(page.get_by_test_id("beyond-shown")).to_have_text("Showing 25 of 25.")
    expect(page.get_by_role("button", name="Show more")).to_have_count(0)
