"""Phase 6 in a real browser: the Cases screen groups each person's alerts, worst first; a case
page shows its alerts, timeline and original lines; the Alert centre is unchanged; axe."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.db_helpers import new_db
from tests.e2e.conftest import LiveServer
from tests.e2e.test_phase3_ui import SIZES, axe, get, load_sample, start


@pytest.fixture(scope="module")
def sample(tmp_path_factory: pytest.TempPathFactory) -> Iterator[LiveServer]:
    live = start(new_db(tmp_path_factory.mktemp("cases")))
    try:
        load_sample(live)
        yield live
    finally:
        live.stop()


def test_cases_list_and_a_case_page(sample: LiveServer, page: Page) -> None:
    page.goto(sample.url + "/")
    page.get_by_role("navigation", name="Screens").get_by_role("link", name="Cases").click()
    api = get(sample, "/api/cases?limit=500")
    expect(page.get_by_test_id("cases-count")).to_have_text(
        f"{api['total']} cases holding 248 alerts."
    )
    rows = page.get_by_test_id("case-row")
    expect(rows).to_have_count(api["total"])
    assert rows.first.get_attribute("data-id") == str(api["items"][0]["id"])
    expect(rows.first).to_contain_text("suresh")
    page.get_by_test_id("case-user").first.click()
    expect(page.get_by_role("heading", level=1)).to_contain_text("Case: suresh")
    d = get(sample, f"/api/cases/{api['items'][0]['id']}")
    expect(page.get_by_test_id("case-alert")).to_have_count(d["alert_count"])
    expect(page.get_by_test_id("timeline-row")).to_have_count(len(d["timeline"]))
    expect(page.get_by_test_id("timeline")).to_contain_text(d["timeline"][0]["raw_text"])
    page.get_by_test_id("case-alert").first.get_by_role("link").click()
    expect(page).to_have_url(f"{sample.url}/#/alerts/{d['alerts'][0]['id']}")
    page.goto(sample.url + "/#/alerts")
    expect(page.get_by_test_id("showing")).to_contain_text("of 248")  # still all there


def test_axe_on_cases_at_both_sizes(sample: LiveServer, browser: Browser) -> None:
    first = get(sample, "/api/cases?limit=1")["items"][0]["id"]
    for size in SIZES:
        ctx = browser.new_context(viewport=size, bypass_csp=True)  # type: ignore[arg-type]
        page = ctx.new_page()
        try:
            for path, ready in (("/#/cases", "case-table"), (f"/#/cases/{first}", "timeline")):
                page.goto(sample.url + path)
                expect(page.get_by_test_id(ready)).to_be_visible()
                assert axe(page) == [], (size, path)
        finally:
            ctx.close()
