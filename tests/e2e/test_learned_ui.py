"""Phase 5 in a real browser: order-1 stays the default; a clear switch offers "Fixed rules |
Learned order"; both list the same alerts; the detail rows add up; no percentage; axe."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.db_helpers import new_db
from tests.e2e.conftest import LiveServer
from tests.e2e.test_phase3_ui import SIZES, axe, get, load_sample, start


@pytest.fixture(scope="module")
def sample(tmp_path_factory: pytest.TempPathFactory) -> Iterator[LiveServer]:
    live = start(new_db(tmp_path_factory.mktemp("learned")))
    try:
        load_sample(live)
        yield live
    finally:
        live.stop()


def test_the_switch_and_the_same_alerts(sample: LiveServer, page: Page) -> None:
    page.goto(sample.url + "/#/alerts")
    switch = page.get_by_test_id("order-switch")
    fixed = switch.get_by_role("button", name="Fixed rules")
    learned = switch.get_by_role("button", name="Learned order")
    expect(fixed).to_have_attribute("aria-pressed", "true")  # order-1 is the default
    expect(page.get_by_test_id("showing")).to_contain_text("worst first")
    first_fixed = page.get_by_test_id("alert-row").first.get_attribute("data-id")
    learned.click()
    expect(learned).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_test_id("showing")).to_contain_text("learned order (ledger-1)")
    expect(page.get_by_test_id("showing")).to_contain_text("Showing 1-50 of 248")
    pts = page.get_by_test_id("points")
    expect(pts.first).to_be_visible()
    values = [float(t.split()[0]) for t in pts.all_inner_texts()]
    assert values == sorted(values, reverse=True)
    api = get(sample, "/api/alerts?sort=learned&limit=50")["items"]
    shown = [r.get_attribute("data-id") for r in page.get_by_test_id("alert-row").all()]
    assert shown == [str(a["id"]) for a in api]
    assert first_fixed is not None
    assert "%" not in page.get_by_test_id("alert-table").inner_text()
    expect(page.get_by_text("not a chance of an attack")).to_be_visible()
    top = float(pts.first.inner_text().split()[0])
    page.get_by_test_id("alert-user").first.click()
    total = page.get_by_test_id("ledger-total")
    expect(total).to_be_visible()
    cells = page.get_by_test_id("ledger-rows").locator("td.n").all_inner_texts()
    rows = [round(float(x) * 100) for x in cells[:-1]]
    assert sum(rows) == round(float(cells[-1]) * 100)
    assert float(total.inner_text()) == top
    page.goto(sample.url + "/#/alerts")
    again = page.get_by_test_id("order-switch").get_by_role("button", name="Fixed rules")
    expect(again).to_have_attribute("aria-pressed", "true")


def test_axe_on_the_learned_order_at_both_sizes(sample: LiveServer, browser: Browser) -> None:
    for size in SIZES:
        ctx = browser.new_context(viewport=size, bypass_csp=True)  # type: ignore[arg-type]
        page = ctx.new_page()
        try:
            page.goto(sample.url + "/#/alerts?order=learned")
            expect(page.get_by_test_id("points").first).to_be_visible()
            assert axe(page) == [], size
            if size == SIZES[1]:
                assert page.evaluate("document.documentElement.scrollWidth") <= 390
            page.get_by_test_id("alert-user").first.click()
            expect(page.get_by_test_id("ledger-total")).to_be_visible()
            assert axe(page) == [], size
        finally:
            ctx.close()
