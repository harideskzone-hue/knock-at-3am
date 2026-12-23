"""Phase 7 in a real browser: review buttons with undo on a case page; the Alert centre does not
change; the blind-spot map shows exactly the engine's cells; axe at both sizes."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.db_helpers import new_db
from tests.e2e.conftest import LiveServer
from tests.e2e.test_phase3_ui import SIZES, axe, get, load_sample, start


@pytest.fixture(scope="module")
def sample(tmp_path_factory: pytest.TempPathFactory) -> Iterator[LiveServer]:
    live = start(new_db(tmp_path_factory.mktemp("review")))
    try:
        load_sample(live)
        yield live
    finally:
        live.stop()


def ids_levels(sample: LiveServer) -> list[tuple[int, str, int]]:
    items = get(sample, "/api/alerts?limit=500")["items"]
    return [(a["id"], a["level"], a["position"]) for a in items]


def test_review_and_undo_on_a_case(sample: LiveServer, page: Page) -> None:
    before = ids_levels(sample)
    first = get(sample, "/api/cases?limit=1")["items"][0]["id"]
    page.goto(f"{sample.url}/#/cases/{first}")
    review = page.get_by_test_id("review")
    expect(page.get_by_test_id("review-state")).to_contain_text("Not reviewed yet.")
    not_them = review.get_by_role("button", name="Not them")
    expect(not_them).to_be_disabled()
    review.get_by_label("Your name").fill("Owner")
    not_them.click()
    expect(page.get_by_test_id("review-msg")).to_have_text("Saved: Not them, by Owner.")
    expect(page.get_by_test_id("review-state")).to_contain_text("Current review: Not them.")
    row = page.get_by_test_id("review-row")
    expect(row).to_have_count(1)
    row.get_by_role("button", name="Undo").click()
    expect(page.get_by_test_id("review-state")).to_contain_text("Not reviewed yet.")
    expect(row).to_contain_text("undone by Owner")
    assert ids_levels(sample) == before


def test_the_map_shows_the_engine_cells(sample: LiveServer, page: Page) -> None:
    first = get(sample, "/api/cases?limit=1")["items"][0]
    page.goto(f"{sample.url}/#/cases/{first['id']}")
    page.get_by_test_id("person-link").click()
    expect(page.get_by_role("heading", level=1)).to_have_text(
        f"Blind-spot map: {first['user_name']}"
    )
    api = get(sample, f"/api/people/{first['user_key']}")
    cells = page.get_by_test_id("map-cell")
    expect(cells).to_have_count(len(api["cells"]))
    shown = [
        (int(c.get_attribute("data-place") or 0), int(c.get_attribute("data-hour") or 0),
         c.get_attribute("data-state"))
        for c in page.get_by_test_id("map-none").get_by_test_id("map-cell").all()
    ]  # fmt: skip
    want = [(c["place_id"], c["hour"], c["state"]) for c in api["cells"]
            if c["situation"] == "none"]  # fmt: skip
    assert sorted(shown) == sorted(want)
    expect(page.get_by_test_id("quiet-count")).to_contain_text(
        f"Quiet cells: {api['quiet']['none']}"
    )
    expect(page.get_by_text("Made-up data only.")).to_be_visible()


def test_axe_on_review_and_map_at_both_sizes(sample: LiveServer, browser: Browser) -> None:
    first = get(sample, "/api/cases?limit=1")["items"][0]
    for size in SIZES:
        ctx = browser.new_context(viewport=size, bypass_csp=True)  # type: ignore[arg-type]
        page = ctx.new_page()
        try:
            for path, ready in ((f"/#/cases/{first['id']}", "review"),
                                (f"/#/people/{first['user_key']}", "map-none")):  # fmt: skip
                page.goto(sample.url + path)
                expect(page.get_by_test_id(ready)).to_be_visible()
                assert axe(page) == [], (size, path)
                width = page.evaluate("document.documentElement.scrollWidth")
                assert width <= size["width"], (size, path, width)
        finally:
            ctx.close()
