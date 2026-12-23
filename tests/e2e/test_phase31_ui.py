"""Phase 3.1 in a real browser against the real server: the ranking fact on every list, the
headline, company time everywhere, the chart (spread dots, exact dates, canvas clicks at both
sizes and device scales, tooltips, the combined note), the layout by element position, the
detail page's plain words, the import list and the add-a-login buttons."""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterator
from typing import Any

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.contract.test_alerts_api_phase3 import FIRST_FIVE_FACTS
from tests.db_helpers import new_db
from tests.e2e.conftest import LiveServer
from tests.e2e.test_phase3_ui import SIZES, get, load_sample, post, send, start

HEADLINE = (
    "24 High alerts from 6 people. Start with suresh: Chennai and Amsterdam within 46 minutes."
)
UTC_TEXT = re.compile(r"UTC|\d{4}-\d{2}-\d{2}T\d{2}:\d{2}|\d{2}:\d{2}(:\d{2})?(\.\d+)?Z\b")


@pytest.fixture(scope="module")
def sample(tmp_path_factory: pytest.TempPathFactory) -> Iterator[LiveServer]:
    live = start(new_db(tmp_path_factory.mktemp("sample")))
    try:
        load_sample(live)
        yield live
    finally:
        live.stop()


def first_five(server: LiveServer) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = get(server, "/api/alerts?limit=5")["items"]
    return items


def text_without_original_lines(page: Page) -> str:
    """What the screen says, leaving out quoted original lines (code) and closed sections."""
    text: str = page.evaluate(
        """() => {
            const m = document.querySelector('main').cloneNode(true);
            m.querySelectorAll('code').forEach(e => e.remove());
            m.querySelectorAll('details:not([open]) > :not(summary)').forEach(e => e.remove());
            return m.innerText;
        }"""
    )
    return text


# ---- 1 and 2: the ranking fact and the headline ---------------------------------------------
def test_the_ranking_fact_shows_on_the_overview_the_centre_and_the_detail(
    sample: LiveServer, page: Page
) -> None:
    page.goto(sample.url + "/#/")
    expect(page.get_by_test_id("sentence")).to_have_text(HEADLINE)
    links = page.get_by_test_id("worst-link")
    expect(links).to_have_count(5)
    for i, fact in enumerate(FIRST_FIVE_FACTS):
        # new look: the short list leaves out "(N succeeded)" counts, for High alerts only
        short = re.sub(r" \(\d+ (?:succeeded|failed)(?:, \d+ failed)?\)", "", fact)
        expect(links.nth(i).get_by_test_id("fact")).to_have_text(short)
    page.goto(sample.url + "/#/alerts")
    reasons = page.get_by_test_id("alert-reason")
    for i, fact in enumerate(FIRST_FIVE_FACTS):
        expect(reasons.nth(i)).to_have_text(fact)
    aishwarya = first_five(sample)[1]["id"]
    page.goto(sample.url + f"/#/alerts/{aishwarya}")
    expect(page.get_by_test_id("current-reason")).to_contain_text(FIRST_FIVE_FACTS[1])


# ---- 3: company time everywhere -----------------------------------------------------------
def test_dates_tile_and_chart_title_use_company_days(sample: LiveServer, page: Page) -> None:
    before = get(sample, "/api/overview")["dots"]["before"]
    page.goto(sample.url + "/#/")
    expect(page.get_by_test_id("dates")).to_have_text("23 Nov to 23 Dec 2026")
    expect(page.locator("#chart-heading")).to_have_text(
        "Every login 24 Nov to 23 Dec 2026"  # new look: shortened caption
    )
    expect(page.get_by_test_id("outside")).to_have_text(
        f"{before:,} earlier logins are outside these 30 days."
    )


def test_a_record_whose_utc_day_is_not_its_company_day(server: LiveServer, page: Page) -> None:
    send(server, ("ravi", "2026-01-02T20:00:00Z", "Chennai", True))  # 3 Jan 01:30 company time
    page.goto(server.url + "/#/")
    expect(page.get_by_test_id("dates")).to_have_text("3 Jan 2026")
    expect(page.locator("#chart-heading")).to_have_text(
        "Every login 5 Dec 2025 to 3 Jan 2026"  # new look: shortened caption
    )
    page.goto(server.url + "/#/alerts")
    expect(page.get_by_test_id("alert-row")).to_contain_text("2026-01-03 01:30:00")
    alert = get(server, "/api/alerts")["items"][0]["id"]
    detail = get(server, f"/api/alerts/{alert}")
    page.goto(server.url + f"/#/alerts/{alert}")
    expect(page.get_by_test_id("original-reasons")).to_contain_text(
        f"raised {detail['alerts'][0]['created_local']} company time"
    )
    expect(page.get_by_test_id("records")).to_contain_text("2026-01-03 01:30:00")
    assert not UTC_TEXT.search(text_without_original_lines(page))


def test_no_screen_shows_utc_unless_quoting_an_original_line(
    sample: LiveServer, page: Page
) -> None:
    ids = [a["id"] for a in first_five(sample)]
    screens = {
        "/#/": "sentence",
        "/#/alerts": "alert-row",
        "/#/import": "past-imports",
        "/#/add": "newest-panel",
        **{f"/#/alerts/{i}": "detail" for i in ids},
    }
    for path, ready in screens.items():
        page.goto(sample.url + path)
        expect(page.get_by_test_id(ready).first).to_be_visible()
        found = UTC_TEXT.findall(text_without_original_lines(page))
        assert found == [], (path, found)


# ---- 4: the chart -------------------------------------------------------------------------
def test_dots_spread_inside_their_day_alert_dots_last_and_larger(
    server: LiveServer, page: Page
) -> None:
    send(
        server,
        *[(f"u{i}", "2026-03-02 10:00", "Chennai", True) for i in range(6)],  # one minute
        *[("meena", f"2026-03-02 11:{2 * i:02d}", "Chennai", False) for i in range(5)],
    )
    page.goto(server.url + "/#/")
    expect(page.get_by_test_id("chart")).to_have_attribute("data-mode", "svg")
    dots = page.locator("svg.dots path[data-id]").evaluate_all(
        """els => els.map(e => ({id: +e.dataset.id, x: +e.dataset.x, y: +e.dataset.y,
            r: +e.dataset.r, alert: e.dataset.alert ?? null, colour: e.getAttribute('stroke')}))"""
    )
    same_minute = [d for d in dots if d["alert"] is None]
    assert len(same_minute) == 6
    assert len({d["y"] for d in same_minute}) == 1  # the time of day is never moved
    assert len({round(d["x"], 1) for d in same_minute}) == 6  # spread sideways
    col = max(d["x"] for d in dots) - min(d["x"] for d in dots)
    assert col < 60  # all inside one day's column
    alert_idx = [i for i, d in enumerate(dots) if d["alert"] is not None]
    plain_idx = [i for i, d in enumerate(dots) if d["alert"] is None]
    assert min(alert_idx) > max(plain_idx)  # alert dots are drawn last
    assert min(d["r"] for d in dots if d["alert"]) > max(d["r"] for d in same_minute)

    def lum(hex_colour: str) -> float:
        r, g, b = (int(hex_colour[i : i + 2], 16) for i in (1, 3, 5))
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    assert min(lum(d["colour"]) for d in same_minute) > 120  # normal logins are light
    page.reload()
    expect(page.locator("svg.dots path[data-id]")).to_have_count(len(dots))
    again = page.locator("svg.dots path[data-id]").evaluate_all(
        "els => els.map(e => [+e.dataset.id, +e.dataset.x])"
    )
    assert again == [[d["id"], d["x"]] for d in dots]  # a fixed function of the record id


def test_the_night_band_is_labelled_in_words(server: LiveServer, page: Page) -> None:
    send(server, ("owl", "2026-03-03 02:30", "Chennai", True))
    page.goto(server.url + "/#/")
    chart = page.get_by_test_id("chart")
    expect(chart.locator("text.night-label")).to_have_text("1 to 4 a.m.")
    expect(chart).to_contain_text(
        "The shaded band is 1 to 4 a.m. company time, when the night rule applies"
    )


HitList = list[tuple[int, float, float]]


def hits(page: Page) -> tuple[HitList, float]:
    canvas = page.locator("canvas.dots")
    raw = canvas.get_attribute("data-hits")
    radius = canvas.get_attribute("data-hit-radius")
    assert raw is not None and radius is not None
    return [(int(a), float(x), float(y)) for a, x, y in json.loads(raw)], float(radius)


def expected_at(x: float, y: float, found: HitList, r: float, pos: dict[int, int]) -> int | None:
    near = [a for a, hx, hy in found if math.hypot(hx - x, hy - y) <= r]
    return min(near, key=lambda a: pos[a]) if near else None


def drawn(page: Page, x: float, y: float) -> bool:
    alpha: int = page.locator("canvas.dots").evaluate(
        """(c, [x, y]) => {
            const s = c.width / c.getBoundingClientRect().width;
            return c.getContext('2d').getImageData(Math.round(x * s), Math.round(y * s), 1, 1)
                .data[3];
        }""",
        [x, y],
    )
    return alpha > 0


def click_at(page: Page, x: float, y: float) -> None:
    box = page.locator("canvas.dots").bounding_box()
    assert box is not None
    page.mouse.click(box["x"] + x, box["y"] + y)


def open_overview(page: Page, url: str) -> None:
    page.goto(url + "/#/")
    expect(page.get_by_test_id("chart")).to_have_attribute("data-mode", "canvas")
    expect(page.locator("canvas.dots")).to_have_attribute("data-hits", re.compile(r"\[\["))


@pytest.mark.parametrize("scale", [1, 2])
@pytest.mark.parametrize("size", SIZES, ids=["1366", "390"])
def test_canvas_clicks_open_the_first_five_alerts(
    sample: LiveServer, browser: Browser, size: dict[str, int], scale: int
) -> None:
    ctx = browser.new_context(viewport=size, device_scale_factor=scale)  # type: ignore[arg-type]
    page = ctx.new_page()
    marks = {m["id"]: m["position"] for m in get(sample, "/api/overview")["dots"]["alerts"]}
    try:
        open_overview(page, sample.url)
        for a in first_five(sample):
            found, r = hits(page)
            mine = [(x, y) for i, x, y in found if i == a["id"]]
            assert mine, f"no dot for alert {a['id']}"
            x, y = next(
                ((x, y) for x, y in mine if expected_at(x, y, found, r, marks) == a["id"]),
                mine[0],
            )
            want = expected_at(x, y, found, r, marks)
            assert want is not None and marks[want] <= marks[a["id"]]
            assert drawn(page, x, y), f"nothing drawn at the dot of alert {a['id']}"
            page.locator("canvas.dots").scroll_into_view_if_needed()
            found, r = hits(page)  # the same after scrolling: positions are canvas-relative
            click_at(page, x, y)
            expect(page).to_have_url(f"{sample.url}/#/alerts/{want}")
            expect(page.get_by_test_id("detail")).to_be_visible()
            open_overview(page, sample.url)
        other = SIZES[1] if size == SIZES[0] else SIZES[0]
        page.set_viewport_size(other)  # type: ignore[arg-type]
        page.wait_for_function(
            "w => Math.abs(document.querySelector('canvas.dots').getBoundingClientRect().width"
            " - JSON.parse(document.querySelector('canvas.dots').dataset.width)) < 2",
            arg=None,
        )
        found, r = hits(page)
        first = first_five(sample)[0]["id"]
        x, y = next((x, y) for i, x, y in found if i == first)
        want = expected_at(x, y, found, r, marks)
        page.locator("canvas.dots").scroll_into_view_if_needed()
        click_at(page, x, y)
        expect(page).to_have_url(f"{sample.url}/#/alerts/{want}")
    finally:
        ctx.close()


def test_clicking_a_normal_login_opens_nothing_and_overlaps_open_the_worst(
    sample: LiveServer, page: Page
) -> None:
    page.set_viewport_size(SIZES[0])  # type: ignore[arg-type]
    marks = {m["id"]: m["position"] for m in get(sample, "/api/overview")["dots"]["alerts"]}
    open_overview(page, sample.url)
    found, r = hits(page)
    plain = page.locator("canvas.dots").evaluate(
        """(c, [found, r]) => {
            const s = c.width / c.getBoundingClientRect().width;
            const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
            for (let py = 0; py < c.height; py += 1) for (let px = 0; px < c.width; px += 1) {
                if (d[(py * c.width + px) * 4 + 3] === 0) continue;
                const x = px / s, y = py / s;
                if (found.every(([, hx, hy]) => Math.hypot(hx - x, hy - y) > r + 4)) return [x, y];
            }
            return null;
        }""",
        [found, r],
    )
    assert plain is not None, "no normal login drawn away from the alert dots"
    page.locator("canvas.dots").scroll_into_view_if_needed()
    page.mouse.move(0, 0)
    box = page.locator("canvas.dots").bounding_box()
    assert box is not None
    page.mouse.move(box["x"] + plain[0], box["y"] + plain[1])
    assert page.locator("canvas.dots").evaluate("c => getComputedStyle(c).cursor") == "default"
    expect(page.get_by_test_id("dot-tip")).to_have_count(0)
    click_at(page, plain[0], plain[1])
    page.wait_for_timeout(400)
    assert page.url == f"{sample.url}/#/"
    # two different alerts' dots closer than the hit radius: the worst placed one opens
    pair = next(
        (
            (a, b)
            for a in found
            for b in found
            if a[0] != b[0]
            and marks[a[0]] < marks[b[0]]
            and math.hypot(a[1] - b[1], a[2] - b[2]) < r
        ),
        None,
    )
    assert pair is not None, "the sample has no overlapping dots of two alerts"
    x, y = (pair[0][1] + pair[1][1]) / 2, (pair[0][2] + pair[1][2]) / 2
    want = expected_at(x, y, found, r, marks)
    assert want is not None and marks[want] <= marks[pair[0][0]]
    page.mouse.move(box["x"] + x, box["y"] + y)
    assert page.locator("canvas.dots").evaluate("c => getComputedStyle(c).cursor") == "pointer"
    tip = page.get_by_test_id("dot-tip")
    expect(tip).to_be_visible()
    name = next(m for m in get(sample, "/api/overview")["dots"]["alerts"] if m["id"] == want)
    expect(tip).to_contain_text(name["user_name"])
    expect(tip).to_contain_text(name["level"])
    click_at(page, x, y)
    expect(page).to_have_url(f"{sample.url}/#/alerts/{want}")


def test_the_dots_combined_note(server: LiveServer, page: Page) -> None:
    rows = "".join(
        f"user{i % 300},2026-01-{2 + i % 20:02d} {10 + (i // 20) // 60:02d}:{(i // 20) % 60:02d},"
        "Chennai,true\n"
        for i in range(6_100)
    )
    post(
        server,
        "/api/imports?file_name=many.csv",
        ("user,time,city,success\n" + rows).encode(),
        "text/csv",
    )
    note = get(server, "/api/overview")["dots"]["combined_note"]
    assert note.startswith("6,100 logins are drawn as ")
    page.goto(server.url + "/#/")
    expect(page.get_by_test_id("combined-note")).to_have_text(note)


# ---- 5: layout by element position ---------------------------------------------------------
def test_wide_layout_fits_without_scrolling(sample: LiveServer, page: Page) -> None:
    page.set_viewport_size(SIZES[0])  # type: ignore[arg-type]
    page.goto(sample.url + "/#/")
    expect(page.get_by_test_id("worst-link")).to_have_count(5)
    expect(page.locator("canvas.dots")).to_be_visible()
    assert page.evaluate("window.scrollY") == 0
    must = {
        "headline": page.get_by_test_id("sentence"),
        "numbers": page.get_by_test_id("level-counts"),
        "small line": page.get_by_test_id("small-facts"),
        "chart": page.locator("canvas.dots"),
        **{f"worst {i + 1}": page.get_by_test_id("worst-link").nth(i) for i in range(5)},
    }
    for name, loc in must.items():
        box = loc.bounding_box()
        assert box is not None, name
        assert box["y"] >= 0 and box["y"] + box["height"] <= 768, (name, box)
    counts = page.get_by_test_id("level-counts").inner_text()
    assert counts.index("High") < counts.index("Medium") < counts.index("Low")
    small = page.get_by_test_id("small-facts")
    nums = page.get_by_test_id("level-counts").bounding_box()
    line = small.bounding_box()
    assert nums is not None and line is not None
    assert line["height"] < 30, line  # one small line
    for word in ("records", "rejected", "unknown cit", "23 Nov to 23 Dec 2026"):
        expect(small).to_contain_text(word)


def test_narrow_layout_puts_read_these_first_after_the_headline(
    sample: LiveServer, page: Page
) -> None:
    page.set_viewport_size(SIZES[1])  # type: ignore[arg-type]
    page.goto(sample.url + "/#/")
    expect(page.get_by_test_id("worst-link")).to_have_count(5)
    boxes = {
        k: page.get_by_test_id(k).bounding_box()
        for k in ("sentence", "worst", "level-counts", "chart")
    }
    assert all(boxes.values()), boxes
    b = {k: v for k, v in boxes.items() if v is not None}
    assert b["sentence"]["y"] + b["sentence"]["height"] <= b["worst"]["y"]
    assert b["worst"]["y"] + b["worst"]["height"] <= b["level-counts"]["y"]
    assert b["level-counts"]["y"] < b["chart"]["y"]


# ---- 6: the detail page ----------------------------------------------------------------------
@pytest.mark.parametrize("size", SIZES, ids=["1366", "390"])
def test_detail_says_each_fact_once_in_plain_words(
    sample: LiveServer, page: Page, size: dict[str, int]
) -> None:
    page.set_viewport_size(size)  # type: ignore[arg-type]
    aishwarya = first_five(sample)[1]["id"]
    page.goto(sample.url + f"/#/alerts/{aishwarya}")
    expect(page.get_by_test_id("detail")).to_be_visible()
    expect(page.get_by_test_id("limits")).to_have_text("At least 5 failed logins within 10 minutes")
    tech = page.get_by_test_id("technical")
    assert tech.evaluate("e => e.open") is False
    expect(tech).to_contain_text("window_ms")
    expect(tech).to_contain_text("rules-1")
    expect(tech).to_contain_text("order-1")
    shown = text_without_original_lines(page)
    for word in ("window_ms", "min_failures", "rules-1", "(s)", "record(s)", "login(s)"):
        assert word not in shown, word
    assert shown.count("30 seconds later") == 1
    assert shown.count("12 failed logins in 7 minutes") == 1
    expect(page.locator(".kind-observed").first).to_be_visible()
    expect(page.locator(".kind-calculated").first).to_be_visible()
    expect(page.get_by_test_id("raw-line")).to_have_count(14)  # 12 failures, 2 successes
    # the first stored reason equals the current one: said once, kept word for word below
    expect(page.get_by_test_id("original-reasons")).to_contain_text("with the same reason as now")
    expect(tech).to_contain_text("12 failed logins in 7 minutes from Istanbul")
    expect(page.get_by_test_id("why")).to_contain_text("The password may have been guessed")


# ---- 7: the import list ----------------------------------------------------------------------
def test_earlier_imports_lists_files_and_live_logins_as_one_line(
    server: LiveServer, page: Page
) -> None:
    post(
        server,
        "/api/imports?file_name=first.csv",
        b"user,time,city,success\nana,2026-01-02 10:00,Chennai,true\n",
        "text/csv",
    )
    send(
        server,
        ("bo", "2026-01-02 11:00", "Chennai", True),
        ("cy", "2026-01-02 11:01", "Chennai", True),
    )
    send(server, ("di", "2026-01-02 11:02", "Chennai", True))
    page.goto(server.url + "/#/import")
    items = page.get_by_test_id("past-imports").locator("li")
    expect(items).to_have_count(1)
    expect(items).to_contain_text("first.csv")
    expect(page.get_by_test_id("live-line")).to_have_text(
        "Live logins: 3 records sent in 2 requests (not files, so not listed above)."
    )
    expect(page.get_by_role("heading", name=re.compile("Import"))).to_have_count(1)


# ---- 8: add a login ---------------------------------------------------------------------------
def test_add_a_login_says_what_the_buttons_do_and_a_guess_raises_high(
    server: LiveServer, page: Page
) -> None:
    page.goto(server.url + "/#/add")
    expect(page.get_by_test_id("burst-help")).to_have_text(
        "“Send 5 failed logins” sends five failed logins, one minute apart, starting at the "
        "time above. “Send 5 failed logins, then a success” also sends a successful login "
        "one minute after the fifth failure."
    )
    expect(page.get_by_role("group", name="Result, for “Send login” only")).to_be_visible()
    expect(page.get_by_test_id("connection")).to_have_attribute("data-state", "live")
    page.evaluate("window.__same_page = 1")
    page.get_by_role("textbox", name="User").fill("guess.me")
    page.get_by_role("textbox", name="Time").fill("2026-03-02 10:00")
    page.get_by_role("button", name="Send 5 failed logins, then a success").click()
    expect(page.get_by_test_id("add-result")).to_contain_text("Stored 6 records")
    row = page.get_by_test_id("newest-row").filter(has_text="Burst of failed logins")
    expect(row.get_by_test_id("level")).to_have_text("▲ High", timeout=3000)
    expect(row).to_contain_text("then a successful login from Chennai 60 seconds later")
    assert page.evaluate("window.__same_page") == 1
    stored = get(server, "/api/records")["items"]
    assert [(r["success"], r["local"][11:16]) for r in stored] == [
        (False, "10:00"),
        (False, "10:01"),
        (False, "10:02"),
        (False, "10:03"),
        (False, "10:04"),
        (True, "10:05"),
    ]


def test_no_page_scrolls_sideways_on_the_new_screens(sample: LiveServer, page: Page) -> None:
    aishwarya = first_five(sample)[1]["id"]
    for size in SIZES:
        page.set_viewport_size(size)  # type: ignore[arg-type]
        for path in ("/#/", f"/#/alerts/{aishwarya}", "/#/import", "/#/add"):
            page.goto(sample.url + path)
            page.wait_for_load_state("networkidle")
            width = page.evaluate("document.documentElement.scrollWidth")
            assert width <= size["width"], (path, size, width)
