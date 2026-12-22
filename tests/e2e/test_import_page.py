"""B5 plus tests 8, 9 and 11 in a real browser against the real server."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import BrowserContext, Dialog, Page, Route, expect

from server.db.connection import Role, connect
from tests.e2e.conftest import REPO, LiveServer, wait_until_up
from tests.e2e.test_health_page import watch

HEAD = "user,time,city,success\n"
HOSTILE = [
    "<img src=x onerror=alert(1)>",
    '=HYPERLINK("http://evil.example","click")',
    "<script>window.__pwned=1</script>",
    "@SUM(1+1)",
    "+cmd|' /C calc'!A0",
]


def hostile_csv() -> str:
    lines = []
    for i, name in enumerate(HOSTILE):
        quoted = '"' + name.replace('"', '""') + '"'
        lines.append(f"{quoted},2026-01-02 10:0{i},Chennai,true")
    lines.append('"<b>bad</b>",not-a-time,Chennai,true')  # a rejected row with markup in it
    return HEAD + "\n".join(lines) + "\n"


def count(db: Path, sql: str = "SELECT count(*) FROM event") -> int:
    conn = connect(db, Role.CORE)
    try:
        return int(conn.execute(sql).fetchone()[0])
    finally:
        conn.close()


def api(
    server: LiveServer, path: str, body: bytes | None = None, ctype: str = "text/csv"
) -> object:
    req = urllib.request.Request(server.url + path, data=body, method="POST" if body else "GET")  # noqa: S310
    if body is not None:
        req.add_header("Content-Type", ctype)
        req.add_header("X-VIZHI-Request", "1")
    with urllib.request.urlopen(req, timeout=20) as r:  # noqa: S310
        return json.loads(r.read())


def test_import_flow_shows_counts_rejections_and_skips(
    server: LiveServer, page: Page, tmp_path: Path
) -> None:
    problems = watch(page)
    page.goto(server.url + "/#/import")
    expect(page.get_by_test_id("no-imports")).to_be_visible()
    f = tmp_path / "logins.csv"
    f.write_text(
        HEAD + "ana,2026-01-02 10:00,Chennai,true\nana,2026-01-02 10:00,Chennai,true\n"
        "bo,2026-01-02 10:01,Atlantis,true\nbad,nope,Chennai,true\n"
    )
    page.get_by_test_id("file").set_input_files(str(f))
    page.get_by_role("button", name="Preview").click()
    expect(page.get_by_test_id("import-result")).to_have_attribute("data-preview", "true")
    expect(page.get_by_test_id("count-accepted")).to_have_text("3")
    assert count(server.db_path) == 0  # a preview stores nothing
    page.get_by_role("button", name="Import", exact=True).click()
    expect(page.get_by_test_id("import-result")).to_have_attribute("data-preview", "false")
    expect(page.get_by_test_id("count-accepted")).to_have_text("3")
    expect(page.get_by_test_id("count-rejected")).to_have_text("1")
    expect(page.get_by_test_id("count-skipped")).to_have_text("0")
    expect(page.get_by_test_id("count-unknown")).to_have_text("1")
    expect(page.get_by_test_id("rejected")).to_contain_text("bad,nope,Chennai,true")
    expect(page.get_by_test_id("past-imports")).to_contain_text("logins.csv")
    assert count(server.db_path) == 3
    # the same file again is refused, and the page says so plainly
    page.get_by_role("button", name="Import", exact=True).click()
    expect(page.get_by_test_id("import-error-text")).to_contain_text("already imported")
    # an overlapping file shows the skipped count and the warning
    g = tmp_path / "overlap.csv"
    g.write_text(HEAD + "ana,2026-01-02 10:00,Chennai,true\nnew,2026-01-02 11:00,Chennai,true\n")
    page.get_by_test_id("file").set_input_files(str(g))
    page.get_by_role("button", name="Import", exact=True).click()
    expect(page.get_by_test_id("count-skipped")).to_have_text("1")
    expect(page.get_by_test_id("skipped-warning")).to_be_visible()
    # the only console noise is the 409 the page was shown refusing the same file
    assert [p for p in problems if "409" not in p] == []


def test_8_hostile_text_is_shown_as_text_and_runs_nothing(
    server: LiveServer, page: Page, tmp_path: Path
) -> None:
    dialogs: list[str] = []

    def on_dialog(d: Dialog) -> None:
        dialogs.append(d.message)
        d.dismiss()

    page.on("dialog", on_dialog)
    problems = watch(page)
    page.goto(server.url + "/#/import")
    f = tmp_path / "hostile.csv"
    f.write_text(hostile_csv())
    page.get_by_test_id("file").set_input_files(str(f))
    page.get_by_role("button", name="Import", exact=True).click()
    expect(page.get_by_test_id("count-accepted")).to_have_text(str(len(HOSTILE)))
    shown = page.get_by_test_id("accepted-user").all_inner_texts()
    assert shown == HOSTILE  # exactly the text that was in the file
    expect(page.get_by_test_id("rejected")).to_contain_text('"<b>bad</b>",not-a-time,Chennai,true')
    page.wait_for_timeout(500)
    assert page.evaluate("window.__pwned") is None
    assert dialogs == []
    for tag in ("img", "script[src]", "b", "a"):
        assert page.locator(f"main {tag}").count() == 0, tag  # no element was created from text
    assert page.locator("main script").count() == 0
    assert [p for p in problems if "alert" in p] == []


def test_9_cross_origin_pages_cannot_write(
    server: LiveServer, page: Page, context: BrowserContext
) -> None:
    """A page on another site (served from a fake origin) tries every kind of write."""
    target = server.url
    evil_html = f"""<!doctype html><html><body><script>
    window.results = [];
    const rec = (name, p) => p
        .then(r => window.results.push([name, r.type, r.status]))
        .catch(e => window.results.push([name, 'error', String(e)]));
    const live = JSON.stringify({{user:'mallory', time:'2026-01-02T10:00:00Z',
        city:'Chennai', success:false}});
    rec('no-cors text/plain', fetch('{target}/api/events', {{method:'POST',
        mode:'no-cors', headers:{{'Content-Type':'text/plain'}}, body: live}}));
    rec('cors json', fetch('{target}/api/events', {{method:'POST',
        headers:{{'Content-Type':'application/json','X-VIZHI-Request':'1'}}, body: live}}));
    const csv = 'user,time,city,success\\nm,2026-01-02 10:00,Chennai,true\\n';
    rec('no-cors csv', fetch('{target}/api/imports?file_name=x.csv', {{method:'POST',
        mode:'no-cors', headers:{{'Content-Type':'text/csv'}}, body: csv}}));
    </script></body></html>"""

    def fake_site(route: Route) -> None:
        if route.request.url.startswith("https://evil.example/"):
            route.fulfill(status=200, content_type="text/html", body=evil_html)
        else:
            route.continue_()

    context.route("**/*", fake_site)
    page.goto("https://evil.example/page")
    page.wait_for_function("window.results.length === 3", timeout=15000)
    assert count(server.db_path) == 0
    assert count(server.db_path, "SELECT count(*) FROM import_batch") == 0
    results = {r[0]: r for r in page.evaluate("window.results")}
    assert results["cors json"][1] == "error"  # the browser itself blocked the CORS request
    # a plain HTML form post (no JavaScript needed) is refused too
    name = '{"user":"m","time":"2026-01-02T10:00:00Z","city":"Chennai","success":false,"x":"'
    page.set_content(
        f"""<form id=f method=post enctype=text/plain action="{target}/api/events">
        <input name='{name}' value='"}}'></form>"""
    )
    with page.expect_navigation():
        page.evaluate("document.getElementById('f').submit()")
    assert count(server.db_path) == 0


def start_again(server: LiveServer) -> subprocess.Popen[bytes]:
    env = {**os.environ, "VIZHI_DB": str(server.db_path), "VIZHI_PORT": str(server.port)}
    proc = subprocess.Popen([sys.executable, "-m", "server.main"], cwd=REPO, env=env)  # noqa: S603
    wait_until_up(server.url, proc)
    return proc


def test_11_restarting_the_server_keeps_all_data(server: LiveServer) -> None:
    body = (
        HEAD + "ana,2026-01-02 10:00,Chennai,true\nbo,2026-01-02 10:01,Atlantis,false\n"
        "bad,nope,Chennai,true\n"
    ).encode()
    first = api(server, "/api/imports?file_name=keep.csv", body)
    live = api(
        server,
        "/api/events",
        json.dumps(
            {"user": "Ravi", "time": "2026-01-02T10:00:00Z", "city": "Chennai", "success": False}
        ).encode(),
        "application/json",
    )
    before = (api(server, "/api/imports"), api(server, "/api/data-quality"))
    server.stop()
    proc = start_again(server)
    try:
        after = (api(server, "/api/imports"), api(server, "/api/data-quality"))
        assert after == before
        assert after[1]["events"] == 3 and after[1]["rows_bad"] == 1  # type: ignore[index]
        ev = api(server, f"/api/events/{live['events'][0]['id']}")  # type: ignore[index]
        assert ev["user_name"] == "Ravi"  # type: ignore[index]
        try:
            api(server, "/api/imports?file_name=keep.csv", body)
        except urllib.error.HTTPError as err:
            assert err.code == 409  # the earlier import is still remembered
        else:
            raise AssertionError("the same file was accepted twice after a restart")
        assert first["rows_ok"] == 2  # type: ignore[index]
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def test_the_page_asks_before_skipping_a_failed_login(
    server: LiveServer, page: Page, tmp_path: Path
) -> None:
    page.goto(server.url + "/#/import")
    first = tmp_path / "first.csv"
    first.write_text(HEAD + "ravi,2026-01-02 10:00,Chennai,false\n")
    page.get_by_test_id("file").set_input_files(str(first))
    page.get_by_role("button", name="Import", exact=True).click()
    expect(page.get_by_test_id("count-accepted")).to_have_text("1")
    second = tmp_path / "second.csv"
    second.write_text(
        HEAD + "ravi,2026-01-02 10:00,Chennai,false\nana,02/01/2026 10:05,Chennai,true\n"
    )
    page.get_by_test_id("file").set_input_files(str(second))
    page.get_by_role("button", name="Import", exact=True).click()
    ask = page.get_by_test_id("overlap-choice")
    expect(ask).to_contain_text("failed logins")
    expect(page.get_by_test_id("choice-failed")).to_have_text("1")
    assert count(server.db_path) == 1  # nothing stored while the page asks
    page.get_by_role("button", name="Keep them all").click()
    expect(page.get_by_test_id("count-accepted")).to_have_text("2")
    expect(page.get_by_test_id("count-skipped")).to_have_text("0")
    expect(page.get_by_test_id("import-warning")).to_contain_text("2 January 2026")
    assert count(server.db_path) == 3


def test_the_alert_centre_lists_alerts_as_plain_text_worst_first_or_newest_first(
    server: LiveServer, page: Page, tmp_path: Path
) -> None:
    """Phase 2's alerts table, moved to the Phase 3 alert centre. The default order is now worst
    first (Phase 3 Part B); newest first is still offered and still checked here."""
    problems = watch(page)
    page.goto(server.url + "/#/import")
    f = tmp_path / "burst.csv"
    hostile = "<img src=x onerror=alert(1)>"
    f.write_text(
        HEAD
        + '",2026-01-02 09:00,Chennai,true\n'  # the quoted-username attack line
        + "".join(f'"{hostile}",2026-01-02 10:0{i},Chennai,false\n' for i in range(5))
        + "anu,2026-01-02 02:30,Chennai,true\n"
    )
    page.get_by_test_id("file").set_input_files(str(f))
    page.get_by_role("button", name="Import", exact=True).click()
    expect(page.get_by_test_id("count-accepted")).to_have_text("6")
    for query, first, second in (("", "BURST", "NIGHT"), ("?sort=newest", "BURST", "NIGHT")):
        page.goto(server.url + "/#/alerts" + query)
        expect(page.get_by_test_id("showing")).to_contain_text("Showing 1-2 of 2")
        expect(page.get_by_test_id("showing")).to_contain_text("Ordered by fixed, visible rules.")
        rows = page.get_by_test_id("alert-row")
        expect(rows.nth(0)).to_have_attribute("data-rule", first)
        expect(rows.nth(1)).to_have_attribute("data-rule", second)
        assert page.get_by_test_id("alert-user").all_inner_texts() == [hostile, "anu"]
        expect(page.get_by_test_id("alert-reason").nth(0)).to_have_text(
            "5 failed logins in 4 minutes from Chennai"
        )
        assert page.locator("main img").count() == 0
        assert "severity" not in page.content().lower()
    assert problems == []
