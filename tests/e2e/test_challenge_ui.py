"""Phase 8 Judge Challenge in a real browser: every template by keyboard, guess before running,
the two columns, the honest-trip note, the smallest change, original lines, 390 px, hostile
names, axe, and the main records unchanged."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.db_helpers import new_db
from tests.e2e.conftest import LiveServer
from tests.e2e.test_phase3_ui import AXE, SIZES, axe, get, load_sample, start

EXPECT = {  # template: (three rules alone, Vizhi)
    "takeover": ("Caught", "Caught"),
    "slow-thief": ("Quiet", "Caught"),
    "many-accounts": ("Quiet", "Quiet"),
    "honest-trip": ("Quiet", "Caught"),
}


@pytest.fixture(scope="module")
def sample(tmp_path_factory: pytest.TempPathFactory) -> Iterator[LiveServer]:
    live = start(new_db(tmp_path_factory.mktemp("challenge")))
    try:
        load_sample(live)
        yield live
    finally:
        live.stop()


def open_challenge(page: Page, url: str) -> None:
    page.goto(url + "/#/challenge")
    expect(page.get_by_role("heading", name="Judge challenge", level=1)).to_be_visible()
    expect(page.get_by_test_id("template-takeover")).to_be_visible()


def keyboard_run(page: Page, key: str, guess: str) -> None:
    page.get_by_test_id(f"template-{key}").focus()
    page.keyboard.press("Enter")
    run = page.get_by_role("button", name="Run it")
    expect(run).to_be_disabled()  # a guess comes first
    page.get_by_role("radio", name=guess, exact=True).focus()
    page.keyboard.press("Space")
    expect(run).to_be_enabled()
    run.focus()
    page.keyboard.press("Enter")
    expect(page.get_by_test_id("guess-check")).to_be_visible(timeout=10_000)


@pytest.mark.parametrize("key", list(EXPECT))
def test_every_template_by_keyboard(sample: LiveServer, page: Page, key: str) -> None:
    page.set_viewport_size(SIZES[0])  # type: ignore[arg-type]
    open_challenge(page, sample.url)
    keyboard_run(page, key, "Quiet")
    rules, vizhi = EXPECT[key]
    expect(page.get_by_test_id("col-rules").get_by_test_id("verdict")).to_have_text(rules)
    expect(page.get_by_test_id("col-vizhi").get_by_test_id("verdict")).to_have_text(vizhi)
    right = "right" if vizhi == "Quiet" else "not right"
    expect(page.get_by_test_id("guess-check")).to_contain_text(f"Your guess was {right}.")
    if key == "honest-trip":
        expect(page.get_by_test_id("honest-note")).to_contain_text("a false alarm")
    else:
        expect(page.get_by_test_id("honest-note")).to_have_count(0)
    if key == "many-accounts":
        expect(page.get_by_test_id("change").first).to_be_visible()
        expect(page.get_by_test_id("changes")).to_contain_text(
            "With 5 failed tries instead of 3: caught by burst of failed logins."
        )
    else:
        expect(page.get_by_test_id("changes")).to_have_count(0)
    if key == "takeover":
        col = page.get_by_test_id("col-rules")
        expect(col.get_by_test_id("raised")).to_have_count(2)
        expect(col).to_contain_text("Burst of failed logins")
        expect(col).to_contain_text("Two far-apart cities")
    lines = page.get_by_test_id("lines")
    lines.locator("summary").click()
    expect(lines.locator("tbody tr").first).to_be_visible()
    expect(lines).to_contain_text(",Chennai,true")
    assert get(sample, "/api/overview")["records"] == 5658  # the main records never change
    assert get(sample, "/api/alerts?limit=1")["total"] == 248


def test_390_px_has_no_sideways_scroll(sample: LiveServer, page: Page) -> None:
    page.set_viewport_size(SIZES[1])  # type: ignore[arg-type]
    open_challenge(page, sample.url)
    keyboard_run(page, "takeover", "Caught")
    a = page.get_by_test_id("col-rules").bounding_box()
    b = page.get_by_test_id("col-vizhi").bounding_box()
    assert a and b and a["y"] + a["height"] <= b["y"]  # stacked
    assert page.evaluate("document.documentElement.scrollWidth") <= 390


def test_hostile_names_are_text(sample: LiveServer, page: Page) -> None:
    open_challenge(page, sample.url)
    page.get_by_test_id("template-takeover").click()
    name = '<img src=x onerror="window.__hit=1">'
    page.get_by_label("Person").fill(name)
    page.get_by_role("radio", name="Caught", exact=True).check()
    page.get_by_role("button", name="Run it").click()
    col = page.get_by_test_id("col-rules")
    expect(col.get_by_test_id("raised").first).to_contain_text(name)
    assert page.evaluate("window.__hit") is None
    assert page.locator("[data-testid=challenge-result] img").count() == 0


def test_a_bad_setting_is_explained(sample: LiveServer, page: Page) -> None:
    open_challenge(page, sample.url)
    page.get_by_label("Day and time of the home login (YYYY-MM-DD HH:MM)").fill("2026-02-31 10:00")
    page.get_by_role("radio", name="Caught", exact=True).check()
    page.get_by_role("button", name="Run it").click()
    expect(page.get_by_test_id("challenge-result")).to_contain_text("not a real date")


def test_axe_on_the_challenge_at_both_sizes(sample: LiveServer, browser: Browser) -> None:
    assert AXE.is_file()
    for size in SIZES:
        ctx = browser.new_context(viewport=size, bypass_csp=True)  # type: ignore[arg-type]
        page = ctx.new_page()
        try:
            open_challenge(page, sample.url)
            assert axe(page) == [], size
            keyboard_run(page, "many-accounts", "Quiet")
            page.get_by_test_id("lines").locator("summary").click()
            assert axe(page) == [], size
        finally:
            ctx.close()
