"""The presentation look at 1366x768: the first Overview screen holds the headline, the three
level cards, the chart and all five worst alerts; after "Run it" both verdicts come into view
without scrolling by hand."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from playwright.sync_api import Locator, Page, expect

from tests.db_helpers import new_db
from tests.e2e.conftest import LiveServer
from tests.e2e.test_phase3_ui import SIZES, load_sample, start

WINDOW = SIZES[0]  # 1366 x 768


@pytest.fixture(scope="module")
def sample(tmp_path_factory: pytest.TempPathFactory) -> Iterator[LiveServer]:
    live = start(new_db(tmp_path_factory.mktemp("present")))
    try:
        load_sample(live)
        yield live
    finally:
        live.stop()


def on_first_screen(loc: Locator) -> None:
    box = loc.bounding_box()
    assert box is not None
    assert box["y"] >= 0 and box["y"] + box["height"] <= WINDOW["height"], box
    assert box["x"] >= 0 and box["x"] + box["width"] <= WINDOW["width"], box


def test_the_first_overview_screen_holds_everything(sample: LiveServer, page: Page) -> None:
    page.set_viewport_size(WINDOW)  # type: ignore[arg-type]
    page.goto(sample.url + "/#/")
    expect(page.get_by_test_id("sentence")).to_be_visible()
    assert page.evaluate("window.scrollY") == 0
    on_first_screen(page.get_by_test_id("sentence"))
    for lv in ("High", "Medium", "Low"):
        on_first_screen(page.get_by_test_id(f"count-{lv}"))
    on_first_screen(page.get_by_test_id("chart"))
    links = page.get_by_test_id("worst-link")
    expect(links).to_have_count(5)
    for i in range(5):
        on_first_screen(links.nth(i))


@pytest.mark.parametrize("key", ["takeover", "many-accounts"])
def test_both_verdicts_come_into_view_after_run_it(
    sample: LiveServer, page: Page, key: str
) -> None:
    page.set_viewport_size(WINDOW)  # type: ignore[arg-type]
    page.goto(sample.url + "/#/challenge")
    page.get_by_test_id(f"template-{key}").click()
    page.get_by_role("radio", name="Caught", exact=True).check()
    run = page.get_by_role("button", name="Run it")
    on_first_screen(run)
    # with the attack's fields open the result starts below the first screen, so this also
    # proves the page brings it into view by itself
    page.get_by_text("Change this attack or build your own").click()
    run.click()
    for col in ("col-rules", "col-vizhi"):
        verdict = page.get_by_test_id(col).get_by_test_id("verdict")
        expect(verdict).to_be_in_viewport(ratio=1.0, timeout=5000)
