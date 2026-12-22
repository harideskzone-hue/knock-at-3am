"""Phase 3 Part E in a real browser against the real server: the brief's lines, live updates,
reconnecting after a restart, original lines, hostile names, accessibility (axe) at both sizes,
the keyboard path, and ten companies paged through the alert centre."""

from __future__ import annotations

import json
import os
import random
import subprocess
import sys
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
from playwright.sync_api import Browser, Dialog, FilePayload, Page, expect

from server.ingest import Ingestor
from tests.alert_helpers import seeded_db
from tests.contract.test_api_200_companies import expected, history, same_order, shape
from tests.db_helpers import new_db
from tests.e2e.conftest import REPO, LiveServer, free_port, wait_until_up
from tests.e2e.test_health_page import watch

AXE = REPO / "web" / "node_modules" / "axe-core" / "axe.min.js"
SAMPLE = REPO / "samples" / "sample_logins.csv"
SIZES = [{"width": 1366, "height": 768}, {"width": 390, "height": 844}]
HOSTILE = [
    "<img src=x onerror=alert(1)>",
    "<script>window.__pwned=1</script>",
    '"><svg onload=window.__pwned=1>',
    "javascript:window.__pwned=1",
    '=HYPERLINK("http://evil.example","x")',
]


# ---- helpers ------------------------------------------------------------------------------


def post(server: LiveServer, path: str, body: bytes, ctype: str) -> Any:
    req = urllib.request.Request(server.url + path, data=body, method="POST")  # noqa: S310
    req.add_header("Content-Type", ctype)
    req.add_header("X-VIZHI-Request", "1")
    with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310
        return json.loads(r.read())


def send(server: LiveServer, *items: tuple[str, str, str, bool]) -> Any:
    body = [{"user": u, "time": t, "city": c, "success": ok} for u, t, c, ok in items]
    return post(server, "/api/events", json.dumps(body).encode(), "application/json")


def get(server: LiveServer, path: str) -> Any:
    with urllib.request.urlopen(server.url + path, timeout=30) as r:  # noqa: S310
        return json.loads(r.read())


def load_sample(server: LiveServer) -> None:
    post(server, "/api/imports?file_name=sample_logins.csv", SAMPLE.read_bytes(), "text/csv")


def rows(page: Page) -> list[dict[str, str | None]]:
    out = []
    for r in page.get_by_test_id("alert-row").all():
        out.append(
            {
                "id": r.get_attribute("data-id"),
                "rule": r.get_attribute("data-rule"),
                "level": r.get_attribute("data-level"),
                "text": r.inner_text(),
            }
        )
    return out


def start(db: Path, port: int | None = None) -> LiveServer:
    port = port or free_port()
    env = {**os.environ, "VIZHI_DB": str(db), "VIZHI_PORT": str(port)}
    proc = subprocess.Popen([sys.executable, "-m", "server.main"], cwd=REPO, env=env)  # noqa: S603
    live = LiveServer(proc, port, db)
    wait_until_up(live.url, proc)
    return live


# ---- E3: one test per line of the brief ---------------------------------------------------


def test_brief_5_failed_logins_in_10_minutes(server: LiveServer, page: Page) -> None:
    send(server, *[("meena", f"2026-03-02 10:{2 * i:02d}", "Chennai", False) for i in range(5)])
    send(server, ("ravi", "2026-03-02 10:00", "Chennai", False))
    page.goto(server.url + "/#/alerts")
    expect(page.get_by_test_id("showing")).to_contain_text("Showing 1-1 of 1")
    row = page.get_by_test_id("alert-row")
    expect(row).to_have_attribute("data-rule", "BURST")
    expect(row).to_contain_text("meena")
    expect(row).to_contain_text("5 failed logins in 8 minutes from Chennai")
    expect(row).to_contain_text("Burst of failed logins")


def test_brief_two_far_cities_within_an_hour(server: LiveServer, page: Page) -> None:
    send(
        server,
        ("kumar", "2026-03-02 10:00", "Chennai", True),
        ("kumar", "2026-03-02 10:40", "Amsterdam", True),
        ("lata", "2026-03-02 10:00", "Chennai", True),
        ("lata", "2026-03-02 11:30", "Amsterdam", True),  # 90 minutes: not an alert
    )
    page.goto(server.url + "/#/alerts")
    expect(page.get_by_test_id("showing")).to_contain_text("Showing 1-1 of 1")
    row = page.get_by_test_id("alert-row")
    expect(row).to_have_attribute("data-rule", "TWO_CITY")
    expect(row).to_have_attribute("data-level", "High")
    expect(row).to_contain_text("kumar")
    expect(row).to_contain_text("Chennai")
    expect(row).to_contain_text("Amsterdam")


def test_brief_successful_login_between_1_and_4_am(server: LiveServer, page: Page) -> None:
    send(
        server,
        ("owl", "2026-03-02 02:30", "Chennai", True),
        ("owl2", "2026-03-02 02:31", "Chennai", False),  # a failure: not a night alert
        ("lark", "2026-03-02 04:30", "Chennai", True),  # after 4 a.m.
        ("lark2", "2026-03-02 00:30", "Chennai", True),  # before 1 a.m.
    )
    page.goto(server.url + "/#/alerts")
    expect(page.get_by_test_id("showing")).to_contain_text("Showing 1-1 of 1")
    row = page.get_by_test_id("alert-row")
    expect(row).to_have_attribute("data-rule", "NIGHT")
    expect(row).to_contain_text("owl")
    expect(row).to_contain_text("Successful login at 02:30:00 company time")


def test_brief_one_dashboard_worst_first_with_user_time_and_reason(
    server: LiveServer, page: Page
) -> None:
    load_sample(server)
    api = get(server, "/api/alerts?limit=50")
    page.goto(server.url + "/#/alerts")
    expect(page.get_by_test_id("showing")).to_contain_text(f"Showing 1-50 of {api['total']}")
    shown = rows(page)
    assert [r["id"] for r in shown] == [str(i["id"]) for i in api["items"]]
    order = {"High": 0, "Medium": 1, "Low": 2}
    levels = [order[str(r["level"])] for r in shown]
    assert levels == sorted(levels) and levels[0] == 0
    for r, item in zip(shown, api["items"], strict=True):
        text = str(r["text"])
        assert item["level"] in text  # the level is written as a word
        assert item["user_name"] in text and item["last_local"] in text and item["reason"] in text
    first = page.get_by_test_id("alert-row").first
    expect(first).to_contain_text("suresh")
    expect(first).to_contain_text("Two far-apart cities")


# ---- E4 and E5: live, and after a restart -------------------------------------------------


def test_a_posted_login_shows_its_alert_without_a_reload(server: LiveServer, page: Page) -> None:
    problems = watch(page)
    page.goto(server.url + "/#/alerts?sort=newest")
    expect(page.get_by_test_id("connection")).to_have_attribute("data-state", "live")
    expect(page.get_by_test_id("no-alerts")).to_be_visible()
    page.evaluate("window.__same_page = 1")
    send(server, ("nila", "2026-03-02 02:30", "Chennai", True))
    row = page.get_by_test_id("alert-row")
    expect(row).to_contain_text("nila", timeout=3000)
    expect(row.get_by_test_id("new-mark")).to_have_text("New")
    assert page.evaluate("window.__same_page") == 1  # no reload happened
    assert problems == []


def test_the_page_reconnects_after_a_restart_and_shows_a_new_alert(
    tmp_path: Path, page: Page
) -> None:
    db = new_db(tmp_path)
    live = start(db)
    try:
        page.goto(live.url + "/#/alerts?sort=newest")
        expect(page.get_by_test_id("connection")).to_have_attribute("data-state", "live")
        page.evaluate("window.__same_page = 1")
        live.stop()
        expect(page.get_by_test_id("connection")).to_have_attribute("data-state", "lost")
        expect(page.get_by_test_id("connection")).to_have_text("Connection lost, reconnecting…")
        live = start(db, live.port)
        expect(page.get_by_test_id("connection")).to_have_attribute(
            "data-state", "live", timeout=10_000
        )
        send(live, ("after.restart", "2026-03-02 02:30", "Chennai", True))
        expect(page.get_by_test_id("alert-row")).to_contain_text("after.restart", timeout=3000)
        assert page.evaluate("window.__same_page") == 1
    finally:
        live.stop()


# ---- E6: the original line, byte for byte -------------------------------------------------


def test_the_original_line_on_screen_equals_the_file_bytes(
    server: LiveServer, page: Page, tmp_path: Path
) -> None:
    line = '"குமார் ""கு"", ராஜ்",2026-01-02 02:30,  சென்னை ,true'
    other = 'anu,2026-01-02 02:40,"Chennai",true'
    data = ("user,time,city,success\r\n" + line + "\r\n" + other + "\n").encode("utf-8")
    f = tmp_path / "தமிழ் night.csv"
    f.write_bytes(data)
    page.goto(server.url + "/#/import")
    page.get_by_test_id("file").set_input_files(str(f))
    page.get_by_role("button", name="Import", exact=True).click()
    expect(page.get_by_test_id("count-accepted")).to_have_text("2")
    page.goto(server.url + "/#/alerts")
    for user, raw, n in (('குமார் "கு", ராஜ்', line, 2), ("anu", other, 3)):
        page.get_by_test_id("alert-user").filter(has_text=user).click()
        shown = page.get_by_test_id("raw-line")
        expect(shown).to_have_count(1)
        text = shown.text_content()
        assert text is not None
        assert text.encode("utf-8") == data.splitlines()[n - 1]
        assert text == raw
        expect(page.get_by_test_id("records")).to_contain_text(f"தமிழ் night.csv, line {n}")
        page.get_by_test_id("back").click()


# ---- E7: hostile names run nothing on any screen ------------------------------------------


def test_hostile_names_run_nothing_on_any_screen(server: LiveServer, page: Page) -> None:
    dialogs: list[str] = []

    def on_dialog(d: Dialog) -> None:
        dialogs.append(d.message)
        d.dismiss()

    page.on("dialog", on_dialog)

    def clean() -> None:
        assert page.evaluate("window.__pwned") is None
        assert page.locator("main img, main script, main svg[onload]").count() == 0
        assert dialogs == []

    lines = ["user,time,city,success"]
    for k, name in enumerate(HOSTILE):
        q = '"' + name.replace('"', '""') + '"'
        lines += [f"{q},2026-01-0{k + 2} 10:0{i},Chennai,false" for i in range(6)]
        lines += [
            f"{q},2026-01-0{k + 2} 10:30,Chennai,true",
            f"{q},2026-01-0{k + 2} 02:30,{q},true",
        ]
    page.goto(server.url + "/#/import")
    payload: FilePayload = {
        "name": "<b>x</b>.csv",
        "mimeType": "text/csv",
        "buffer": "\n".join(lines).encode(),
    }
    page.get_by_test_id("file").set_input_files(files=[payload])
    page.get_by_role("button", name="Import", exact=True).click()
    expect(page.get_by_test_id("import-result")).to_be_visible()
    clean()
    page.goto(server.url + "/#/")
    expect(page.get_by_test_id("worst")).to_be_visible()
    clean()
    page.goto(server.url + "/#/alerts")
    expect(page.get_by_test_id("alert-row").first).to_be_visible()
    users = page.get_by_test_id("alert-user").all_inner_texts()
    assert set(HOSTILE) <= set(users)
    clean()
    for alert_id in [r["id"] for r in rows(page)]:
        page.goto(server.url + f"/#/alerts/{alert_id}")
        expect(page.get_by_test_id("detail")).to_be_visible()
        clean()
    page.goto(server.url + "/#/alerts?user=" + quote(HOSTILE[0].lower()))
    expect(page.get_by_test_id("filters-hiding")).to_be_visible()
    clean()
    page.goto(server.url + "/#/add")
    page.get_by_role("textbox", name="User").fill(HOSTILE[1])
    page.get_by_label("City").fill(HOSTILE[0])
    page.get_by_role("button", name="Send login").click()
    expect(page.get_by_test_id("add-result")).to_contain_text("Stored 1 record")
    expect(page.get_by_test_id("newest-panel")).to_be_visible()
    clean()


# ---- E8: axe on every screen at both sizes, and the keyboard path -------------------------


@pytest.fixture
def axe_browser(browser: Browser) -> Iterator[Browser]:
    assert AXE.is_file(), "axe-core is missing: run `make setup`"
    yield browser


def axe(page: Page) -> list[str]:
    page.add_script_tag(path=str(AXE))
    found = page.evaluate(
        """async () => {
            const r = await axe.run(document, {
                runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] },
            });
            return r.violations.map(v => `${v.id}: ${v.help} (${v.nodes.length}) `
                + v.nodes.slice(0, 3).map(n => n.target.join(" ")).join(" | "));
        }"""
    )
    return list(found)


def test_axe_finds_nothing_on_every_screen_at_both_sizes(
    server: LiveServer, axe_browser: Browser
) -> None:
    load_sample(server)
    high = get(server, "/api/alerts?level=High&limit=1")["items"][0]["id"]
    problems: dict[str, list[str]] = {}
    for size in SIZES:
        # Only this test's context skips the page's CSP, so axe (a local file) can be injected.
        ctx = axe_browser.new_context(viewport=size, bypass_csp=True)  # type: ignore[arg-type]
        page = ctx.new_page()
        # axe must find a known fault first, or a clean result below would mean nothing
        page.set_content('<html lang="en"><title>t</title><main><img src="data:,"></main></html>')
        assert any(v.startswith("image-alt") for v in axe(page)), "axe did not run"
        screens = {
            "overview": ("/#/", "sentence"),
            "alert centre": ("/#/alerts", "alert-row"),
            "high alert detail": (f"/#/alerts/{high}", "detail"),
            "import": ("/#/import", "import"),
            "add a login": ("/#/add", "newest-panel"),
        }
        for name, (path, ready) in screens.items():
            page.goto(server.url + path)
            expect(page.get_by_test_id(ready).first).to_be_visible()
            if name == "add a login":
                page.get_by_role("textbox", name="User").fill(f"axe.{size['width']}")
                page.get_by_role("button", name="Send 5 failed logins", exact=True).click()
                expect(page.get_by_test_id("new-mark").first).to_be_visible()
            if name == "overview":
                page.get_by_text("Show these logins as a table").click()
            width = page.evaluate("document.documentElement.scrollWidth")
            if width > size["width"]:
                problems.setdefault(f"{name} {size['width']}", []).append(
                    f"scrolls sideways: {width}px"
                )
            found = axe(page)
            if found:
                problems.setdefault(f"{name} {size['width']}", []).extend(found)
        ctx.close()
    assert problems == {}, json.dumps(problems, indent=1, ensure_ascii=False)


def test_keyboard_only_overview_to_worst_alert_to_original_line_and_back(
    server: LiveServer, page: Page
) -> None:
    load_sample(server)
    page.goto(server.url + "/#/")
    expect(page.get_by_test_id("sentence")).to_be_visible()

    def tab_to(testid: str, back: bool = False, limit: int = 80) -> None:
        for _ in range(limit):
            page.keyboard.press("Shift+Tab" if back else "Tab")
            if page.evaluate("document.activeElement?.dataset?.testid") == testid:
                return
        raise AssertionError(f"Tab never reached {testid}")

    tab_to("worst-link")
    assert "suresh" in page.evaluate("document.activeElement.textContent")
    page.keyboard.press("Enter")
    expect(page.get_by_test_id("detail")).to_be_visible()
    expect(page.get_by_test_id("current-reason")).to_contain_text("7,869 km apart")
    tab_to("raw-line")
    line = page.evaluate("document.activeElement.textContent")
    assert line.startswith("suresh,") and "Chennai" in line
    tab_to("back", back=True)
    page.keyboard.press("Enter")
    expect(page.get_by_test_id("sentence")).to_be_visible()
    assert page.url.endswith("/#/")


# ---- E2: ten companies paged through the browser ------------------------------------------


def test_ten_companies_paged_through_the_alert_centre_equal_the_api_and_slow_checker(
    tmp_path: Path, browser: Browser
) -> None:
    rng = random.Random(10)  # noqa: S311 - test data
    page = browser.new_page()
    total_pages = 0
    for n in range(10):
        db = seeded_db(new_db(tmp_path, f"company{n}.db"))
        items: list[dict[str, object]] = []
        for part in range(10):  # ten generated histories make one larger company
            items += history(rng, 100 * n + part)
        Ingestor(db, clock=lambda: 1_800_000_000_000).store_live(items)
        live = start(db)
        try:
            api: list[dict[str, Any]] = []
            offset = 0
            while True:
                body = get(live, f"/api/alerts?limit=50&offset={offset}")
                api += body["items"]
                offset += 50
                if offset >= body["total"]:
                    break
            assert same_order([shape(x) for x in api], expected(db)), f"company {n}"
            page.goto(live.url + "/#/alerts")
            shown: list[str] = []
            pages = max(1, -(-len(api) // 50))
            for p in range(1, pages + 1):
                expect(page.get_by_test_id("page-of")).to_have_text(f"Page {p} of {pages}")
                first = (p - 1) * 50 + 1
                last = min(p * 50, len(api))
                expect(page.get_by_test_id("showing")).to_contain_text(
                    f"Showing {first}-{last} of {len(api)}"
                )
                shown += [str(r["id"]) for r in rows(page)]
                if p < pages:
                    page.get_by_role("button", name="Next").click()
            expect(page.get_by_role("button", name="Next")).to_be_disabled()
            assert shown == [str(x["id"]) for x in api], f"company {n}"
            total_pages += pages
        finally:
            live.stop()
    assert total_pages >= 20, total_pages
    page.close()
