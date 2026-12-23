"""Tests for vizhi_live_v2.py (a to j). They start the real program, its two real Vizhi servers
and real https on the fixed ports, so they run one at a time and need those ports free. Every
data folder is temporary: data/live_mode and data/live_mode_v2 are never touched.

    uv run pytest tests/test_live_v2.py -q -s        (-s prints the load-test numbers)

Set VIZHI_V2_SHOTS to a folder to keep screenshots."""

from __future__ import annotations

import http.client
import json
import os
import re
import resource
import secrets
import signal
import socket
import sqlite3
import ssl
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import Browser, Page, expect, sync_playwright

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
import vizhi_live_v2 as v2  # noqa: E402

PORTS = (8765, 8766, 8780, 8443)
MONITOR = "http://127.0.0.1:8780"
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE  # the program's own home-made certificate
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                     urllib.request.HTTPSHandler(context=CTX))
CHENNAI = {"lat": 13.0827, "lon": 80.2707, "acc": 30}
SHOTS = Path(os.environ["VIZHI_V2_SHOTS"]) if os.environ.get("VIZHI_V2_SHOTS") else None
SITUATIONS = ["Normal login", "Password guessing", "Two far cities", "Night login",
              "Patient thief", "One source, many people"]


def ports_free() -> None:
    taken = [p for p in PORTS if v2.busy(p)]
    assert not taken, f"ports in use: {taken}: stop the other Vizhi first"


class Program:
    """vizhi_live.py or vizhi_live_v2.py as a real process, stopped with Ctrl+C (SIGINT)."""

    def __init__(self, args: list[str], cwd: Path = REPO) -> None:
        ports_free()
        self.p = subprocess.Popen([sys.executable, *args], cwd=cwd, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True)
        self.lines: list[str] = []
        ready = threading.Event()

        def read() -> None:
            assert self.p.stdout is not None
            for line in self.p.stdout:
                self.lines.append(line)
                if "Ctrl+C stops everything" in line:
                    ready.set()

        self.reader = threading.Thread(target=read, daemon=True)
        self.reader.start()
        if not ready.wait(120):
            self.stop()
            raise AssertionError("did not start:\n" + "".join(self.lines))
        found = re.search(r"https://\S+", "".join(self.lines))
        assert found
        self.url = found.group(0)

    def stop(self) -> str:
        if self.p.poll() is None:
            self.p.send_signal(signal.SIGINT)
            self.p.wait(60)
        self.reader.join(10)
        return "".join(self.lines)


def cli(data: Path, *args: str) -> str:
    out = subprocess.run([sys.executable, "vizhi_live_v2.py", "--data", str(data), *args], cwd=REPO,
                         capture_output=True, text=True, check=True)
    return out.stdout


def add_user(data: Path, name: str) -> str:
    found = re.search(r"Practice password: (\S+)", cli(data, "--add-user", name))
    assert found
    return found.group(1)


def post(url: str, what: str, body: dict, token: str | None = None) -> tuple[int, dict, dict]:
    host = urlsplit(url).netloc
    req = urllib.request.Request(f"{url}/api/{what}", json.dumps(body).encode(), method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Origin", f"https://{host}")
    if token:
        req.add_header("Cookie", f"{v2.COOKIE}={token}")
    try:
        with OPENER.open(req, timeout=120) as r:
            return r.status, json.load(r), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e), dict(e.headers)


def name_device(url: str, name: str) -> str:
    status, body, headers = post(url, "device", {"name": name})
    assert status == 200 and body == {"named": True}, body
    cookie = headers["Set-Cookie"]
    for part in ("Secure", "HttpOnly", "SameSite=Strict"):
        assert part in cookie
    found = re.match(rf"{v2.COOKIE}=([^;]+)", cookie)
    assert found
    return found.group(1)


def key() -> str:
    return secrets.token_hex(12)


def live(url: str, token: str, user: str, password: str, k: str | None = None) -> dict:
    status, body, _ = post(url, "live", {"key": k or key(), "user": user, "password": password,
                                        "loc": CHENNAI}, token)
    assert status == 200, body
    return body


def state() -> dict:
    with urllib.request.urlopen(MONITOR + "/state", timeout=30) as r:  # noqa: S310
        return json.load(r)


def rows_of(user: str, mode: str = "live") -> list[dict]:
    return [r for r in state()["rows"] if r["user"] == user and r["mode"] == mode]


def vizhi(mode: str, path: str) -> dict:
    return v2.get(mode, path)


def shot(page: Page, name: str, full: bool = False) -> None:
    if SHOTS:
        SHOTS.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(SHOTS / f"{name}.png"), full_page=full)


@pytest.fixture(scope="module")
def browser() -> Iterator[Browser]:
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict]:
    """One running v2 on a temporary data folder, with friend1 and friend2."""
    data = tmp_path_factory.mktemp("v2") / "live_mode_v2"
    passwords = {"friend1": add_user(data, "friend1"), "friend2": add_user(data, "friend2")}
    prog = Program(["vizhi_live_v2.py", "--data", str(data)])
    world = {"data": data, "passwords": passwords, "prog": prog, "url": prog.url,
             "typed": [*passwords.values()]}
    try:
        yield world
    finally:
        if world.get("prog"):
            world["prog"].stop()


# a ------------------------------------------------------------------------------------------
def test_a_correct_then_five_wrong_then_correct(world: dict, browser: Browser) -> None:
    url, pw = world["url"], world["passwords"]["friend1"]
    mon = browser.new_page(viewport={"width": 1366, "height": 768})
    mon.goto(MONITOR)
    expect(mon.locator("#conn")).to_have_text("● Watching")
    expect(mon.locator("#sound")).to_have_attribute("aria-pressed", "false")  # sound off by default
    ctx = browser.new_context(ignore_https_errors=True, viewport={"width": 1000, "height": 800},
                              geolocation={"latitude": 13.0827, "longitude": 80.2707, "accuracy": 30})
    ctx.grant_permissions(["geolocation"], origin=url.rsplit("/", 1)[0])
    page = ctx.new_page()
    page.goto(url)
    expect(page.get_by_role("heading", name="Name this device")).to_be_visible()
    shot(page, "client_name_this_device")
    page.fill("#dn", "Friend 1 laptop")
    page.click("text=Save name")
    expect(page.locator("#dev")).to_have_text("This device: Friend 1 laptop")
    expect(mon.locator("#active")).to_have_text("Active devices: 1", timeout=10000)
    expect(mon.locator("#devs")).to_contain_text("Friend 1 laptop")

    last_at = [0.0]

    def sign(password: str) -> dict:
        # like a person: the record time is the server's clock to the second, so logins sent in
        # the same second could not be told apart in order (true of vizhi_live.py as well)
        time.sleep(max(0.0, last_at[0] + 1.1 - time.monotonic()))
        last_at[0] = time.monotonic()
        n = len(rows_of("friend1"))
        page.fill("#u", "friend1")
        page.fill("#p", password)
        page.click("#b")
        expect(page.locator("#b")).to_be_enabled(timeout=30000)
        for _ in range(100):
            rows = rows_of("friend1")
            if len(rows) > n:
                return rows[-1]
            time.sleep(0.1)
        raise AssertionError("login not recorded")

    first = sign(pw)
    expect(page.locator("#out")).to_have_text(re.compile(r"Signed in at"))
    shot(page, "client_live_login")
    wrong = [f"wrong-guess-{i}-{secrets.token_hex(3)}" for i in range(5)]
    world["typed"] += wrong
    verdicts = [first["verdict"]] + [sign(w)["verdict"] for w in wrong]
    expect(page.locator("#out")).to_have_text("Wrong password")
    expect(mon.locator("#banner")).to_be_hidden()
    last = sign(pw)
    verdicts.append(last["verdict"])
    assert verdicts == ["Normal", "Normal", "Normal", "Normal", "Normal", "Suspicious", "High Risk"]
    assert last["evidence"][0]["rule"] == "Many failed logins" and last["score"] == 90
    assert first["device"].startswith("Friend 1 laptop · ")
    assert first["device_name"] == "Friend 1 laptop" and first["city"] == "Chennai"
    banner = mon.locator("#banner")
    expect(banner).to_be_visible(timeout=10000)
    expect(banner).to_contain_text("High Risk: friend1 · LIVE")
    expect(banner).to_contain_text("risk 90 of 100")
    expect(banner).to_contain_text("Many failed logins")
    shot(mon, "monitor_with_banner")
    # opening the page again: the records are already saved, so no banner
    again = browser.new_page(viewport={"width": 1366, "height": 768})
    again.goto(MONITOR)
    expect(again.locator("#count")).to_contain_text("7 logins")
    expect(again.locator("#banner")).to_be_hidden()
    # the opened record: full evidence on the same page
    again.locator("tr.rec").first.click()
    detail = again.locator("tr.detail")
    for words in ("Rule", "Many failed logins", "Learned second opinion", "IP address", "Device",
                  "Friend 1 laptop", "Place", "Chennai", "Time", "Original record"):
        expect(detail).to_contain_text(words)
    # the original record is exactly what Vizhi stored for this event (its raw_text)
    stored = vizhi("live", f"/api/events/{last['id']}")["raw_text"]
    assert '"user":"friend1"' in stored and '"success":true' in stored
    expect(detail.locator("code")).to_have_text(stored)
    again.wait_for_timeout(1000)  # the smooth scroll to the opened record
    shot(again, "monitor_opened_record")
    banner.get_by_role("button", name="Dismiss").click()
    expect(banner).to_be_hidden()
    for p in (mon, again, page):
        p.close()
    ctx.close()


def test_a_second_opinion_is_vizhis_learned_order_in_plain_words(world: dict) -> None:
    rows = rows_of("friend1")
    assert rows[0]["second"]["text"] == "Not available: no alert to compare."
    high = rows[-1]
    learned = vizhi("live", "/api/alerts?sort=learned&limit=500&user=friend1")
    item = next(i for i in learned["items"] if i["rule"] == "BURST")
    if learned["learning_off"]:
        assert high["second"] == {"kind": "off", "text": learned["learning_off"]}
    elif item["still_learning"]:  # friend1 has fewer than 10 earlier logins here
        assert high["second"]["text"].startswith("Still learning this person")
    else:
        assert high["second"]["points"] == item["points"]
    for r in rows:  # it never changes the result
        assert "%" not in r["second"]["text"]


# b ------------------------------------------------------------------------------------------
def situations(browser: Browser, url: str, name_first: bool, picture: str | None = None) -> list[list[str]]:
    ctx = browser.new_context(ignore_https_errors=True, viewport={"width": 1000, "height": 1100})
    page = ctx.new_page()
    page.goto(url + "/test")
    if name_first:
        page.fill("#dn", "Test bench")
        page.click("text=Save name")
    page.wait_for_selector("#pre button")
    if picture:
        shot(page, picture, full=True)
    results = []
    for name in SITUATIONS:
        n = len(state()["rows"])  # version 1's state has no total
        page.locator("#pre button", has_text=name).click()
        expect(page.locator("#out")).to_have_class(re.compile("good|bad"), timeout=60000)
        expect(page.locator("#out")).to_have_class("good")
        page.evaluate("document.getElementById('out').className=''")
        results.append([r["verdict"] for r in state()["rows"][n:]])
    ctx.close()
    return results


def test_b_the_six_situations_match_version_1(world: dict, browser: Browser, tmp_path: Path) -> None:
    v2_results = situations(browser, world["url"], name_first=True, picture="client_test_login")
    # version 1, unchanged, from a temporary folder of its own so data/live_mode is not touched;
    # v2 is stopped meanwhile because both use the same ports
    world["output_1"] = world["prog"].stop()
    one = tmp_path / "v1"
    one.mkdir()
    (one / "vizhi_live.py").write_bytes((REPO / "vizhi_live.py").read_bytes())
    for part in ("server", "engine", "web", "data_seed", "tools", "samples", "pyproject.toml"):
        (one / part).symlink_to(REPO / part)
    v1 = Program(["vizhi_live.py"], cwd=one)
    try:
        v1_results = situations(browser, v1.url, name_first=False)
    finally:
        v1.stop()
    world["prog"] = Program(["vizhi_live_v2.py", "--data", str(world["data"])])
    world["url"] = world["prog"].url
    assert v2_results == v1_results
    assert v2_results == [["Normal"], ["Normal"] * 4 + ["Suspicious", "High Risk"],
                          ["Normal", "High Risk"], ["Suspicious"], ["Suspicious"],
                          ["Normal", "Normal", "Suspicious", "Suspicious"]]


# c ------------------------------------------------------------------------------------------
def test_c_the_same_key_three_times_at_once_is_stored_once(world: dict) -> None:
    url = world["url"]
    token = name_device(url, "Retry tester")
    k, answers = key(), []
    threads = [threading.Thread(target=lambda: answers.append(
        live(url, token, "friend2", world["passwords"]["friend2"], k))) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(answers) == 3 and all(a["success"] for a in answers)
    assert len({a["time"] for a in answers}) == 1
    assert [r["key"] for r in state()["rows"]].count(f"live-{k}") == 1
    db = sqlite3.connect(f"file:{world['data'] / 'live.db'}?mode=ro", uri=True)
    try:
        assert db.execute("SELECT COUNT(*) FROM event WHERE event_id = ?", (f"live-{k}",)).fetchone()[0] == 1
    finally:
        db.close()


# d ------------------------------------------------------------------------------------------
def test_d_a_test_login_for_friend1_changes_nothing_live(world: dict) -> None:
    url = world["url"]
    token = name_device(url, "Test only")
    before = (vizhi("live", "/api/alerts?limit=500"), vizhi("live", "/api/overview"))
    status, body, _ = post(url, "test", {"key": key(), "user": "friend1", "city": "Lagos",
                                         "time": "2026-12-23T02:30:00", "success": True}, token)
    assert status == 200 and body["success"] is True
    after = (vizhi("live", "/api/alerts?limit=500"), vizhi("live", "/api/overview"))
    assert after[0]["total"] == before[0]["total"] and after[1]["records"] == before[1]["records"]
    assert rows_of("friend1", "test")[-1]["city"] == "Lagos"


# e ------------------------------------------------------------------------------------------
def test_e_unknown_user_and_wrong_password_answer_the_same(world: dict) -> None:
    url = world["url"]
    token = name_device(url, "Same answer")
    timings: dict[str, list[float]] = {"unknown": [], "wrong": []}
    answers: dict[str, set[str]] = {"unknown": set(), "wrong": set()}
    for i in range(4):
        for kind, user in (("unknown", f"nobody{i}"), ("wrong", "friend2")):
            typed = f"not-it-{secrets.token_hex(4)}"
            world["typed"].append(typed)
            t = time.perf_counter()
            status, body, _ = post(url, "live", {"key": key(), "user": user, "password": typed,
                                                 "loc": CHENNAI}, token)
            timings[kind].append(time.perf_counter() - t)
            assert status == 200
            answers[kind].add(json.dumps({**body, "time": "T"}, sort_keys=True))
    assert answers["unknown"] == answers["wrong"] == {json.dumps({"success": False, "time": "T"})}
    assert rows_of("nobody0")[0]["success"] is False  # the unknown name is recorded as a failure
    a, b = statistics.median(timings["unknown"]), statistics.median(timings["wrong"])
    assert abs(a - b) < 0.25 * max(a, b) + 0.05, timings  # the same scrypt work for both


# h ------------------------------------------------------------------------------------------
def test_h_a_hostile_name_is_shown_as_text(world: dict, browser: Browser) -> None:
    url, hostile = world["url"], "<img src=x onerror=alert(1)>"
    token = name_device(url, "<b>dev</b>")
    live(url, token, hostile, "whatever-typed-1")
    world["typed"].append("whatever-typed-1")
    page = browser.new_page(viewport={"width": 1366, "height": 768})
    dialogs: list[str] = []
    page.on("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))
    page.goto(MONITOR)
    expect(page.locator("#rows")).to_contain_text(hostile)
    expect(page.locator("#rows")).to_contain_text("<b>dev</b>")
    assert page.locator("#rows img, #rows b").count() == 0 and dialogs == []
    page.close()
    ctx = browser.new_context(ignore_https_errors=True)
    ctx.add_cookies([{"name": v2.COOKIE, "value": token, "url": url}])
    client = ctx.new_page()
    client.goto(url)
    expect(client.locator("#dev")).to_have_text("This device: <b>dev</b>")
    ctx.close()


# g ------------------------------------------------------------------------------------------
def test_g_the_network_address_cannot_open_the_monitor_or_vizhi(world: dict) -> None:
    lan = urlsplit(world["url"]).hostname
    assert lan and not lan.startswith("127.")
    for port in (8780, 8765, 8766):
        with socket.socket() as s:
            s.settimeout(3)
            assert s.connect_ex((lan, port)) != 0, f"{lan}:{port} answered"
    code = urlsplit(world["url"]).path
    for path in ("/state", "/", f"{code}/state", f"{code}/api/state", f"{code}/records", "/live"):
        try:
            with OPENER.open(f"https://{lan}:8443{path}", timeout=10) as r:
                raise AssertionError(f"{path} gave {r.status}")
        except urllib.error.HTTPError as e:
            assert e.code == 404, path
    req = urllib.request.Request(MONITOR + "/state", headers={"Host": f"{lan}:8780"})
    with pytest.raises(urllib.error.HTTPError) as e:
        OPENER.open(req, timeout=10)
    assert e.value.code == 403  # a page from elsewhere that points at this laptop gets nothing


# i ------------------------------------------------------------------------------------------
def test_i_restart_keeps_records_accounts_and_device_names(world: dict) -> None:
    before = state()
    token = name_device(world["url"], "Kept laptop")
    names = cli(world["data"], "--list-users")
    world["output_2"] = world["prog"].stop()
    world["prog"] = Program(["vizhi_live_v2.py", "--data", str(world["data"])])
    world["url"] = world["prog"].url
    after = state()
    assert [r["key"] for r in after["rows"]] == [r["key"] for r in before["rows"]]
    assert cli(world["data"], "--list-users") == names
    assert live(world["url"], token, "friend1", world["passwords"]["friend1"])["success"] is True
    assert state()["rows"][-1]["device_name"] == "Kept laptop"


def test_i_fresh_keeps_accounts_and_device_names_but_not_records(world: dict) -> None:
    token = name_device(world["url"], "Fresh laptop")
    world["output_3"] = world["prog"].stop()
    world["prog"] = Program(["vizhi_live_v2.py", "--data", str(world["data"]), "--fresh"])
    world["url"] = world["prog"].url
    assert state()["total"] == 0
    assert live(world["url"], token, "friend2", world["passwords"]["friend2"])["success"] is True
    assert state()["rows"][-1]["device_name"] == "Fresh laptop"


# f (last of the running program: it reads everything the others left) ------------------------
def test_f_no_typed_password_is_kept_or_shown_anywhere(world: dict) -> None:
    output = world["prog"].stop() + "".join(world.get(k, "") for k in ("output_1", "output_2", "output_3"))
    world["prog"] = Program(["vizhi_live_v2.py", "--data", str(world["data"])])  # for the fixture
    roots = [world["data"], *world["data"].parent.glob("live_mode_v2-old-*")]
    files = [p for root in roots for p in root.rglob("*") if p.is_file()]
    assert any(p.name == "live.db" for p in files) and any(p.name.endswith("_server.log") for p in files)
    typed = world["typed"]
    assert len(typed) >= 15
    for p in files:
        content = p.read_bytes()
        for t in typed:
            assert t.encode() not in content, f"a typed password is in {p.name}"
    for t in typed:
        assert t not in output
    accounts = json.loads((world["data"] / "accounts.json").read_text())
    assert oct((world["data"] / "accounts.json").stat().st_mode & 0o777) == "0o600"
    for entry in accounts["users"].values():
        assert set(entry) == {"name", "salt", "hash", "scrypt", "made"}
        assert entry["scrypt"] == {"n": 16384, "r": 8, "p": 1}


# j: load ------------------------------------------------------------------------------------
FAKE: dict[int, str] = {}  # the test's local port -> the address that simulated device has


class SimulatedAddresses(v2.Login):
    """macOS gives a program only 127.0.0.1, so each simulated device's address is looked up from
    the port it connected from. Everything else is the real login server, https included."""

    def peer(self) -> str:
        return FAKE.get(self.client_address[1], self.client_address[0])


def send_once(body: bytes, token: str, address: str, timeout: float) -> dict:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    FAKE[s.getsockname()[1]] = address  # registered before connecting: the server sees it first
    s.settimeout(timeout)
    try:
        s.connect(("127.0.0.1", 8443))
        tls = CTX.wrap_socket(s, server_hostname="127.0.0.1")
        tls.sendall(
            f"POST /{v2.Login.code}/api/live HTTP/1.1\r\nHost: 127.0.0.1:8443\r\n"
            f"Origin: https://127.0.0.1:8443\r\nContent-Type: application/json\r\n"
            f"Cookie: {v2.COOKIE}={token}\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n"
            .encode() + body)
        r = http.client.HTTPResponse(tls)
        r.begin()
        if r.status >= 500:
            raise OSError(f"status {r.status}")
        out = json.loads(r.read())
        if r.status != 200 or "error" in out:
            raise AssertionError(f"{r.status} {out}")
        return out
    finally:
        s.close()


def device_login(body: bytes, token: str, address: str, start: float) -> tuple[float, int]:
    """Like the page: up to 5 tries, growing slightly random waits, always the same key."""
    import random

    for n in range(5):
        try:
            send_once(body, token, address, timeout=180)
            return time.perf_counter() - start, n + 1
        except (OSError, http.client.HTTPException):
            if n < 4:
                time.sleep(0.5 * 2**n * (0.75 + random.random() * 0.5))  # noqa: S311
    return -1.0, 5


def test_j_load(tmp_path: Path, world: dict) -> None:
    world["output_4"] = world["prog"].stop()
    world["prog"] = None
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    resource.setrlimit(resource.RLIMIT_NOFILE, (256, hard))  # as a fresh macOS Terminal starts
    data = tmp_path / "load"
    v2.make_data(data)
    hub_accounts = v2.Accounts(data / "accounts.json")
    users = [f"load{i:02d}" for i in range(20)]
    passwords = {u: hub_accounts.add(u) for u in users}
    ports_free()
    mode = v2.LiveMode(data, "127.0.0.1", SimulatedAddresses)
    report = []
    try:
        mode.start()
        assert resource.getrlimit(resource.RLIMIT_NOFILE)[0] >= 4096  # v2 raised its own limit
        hub = v2.Base.hub
        tokens = [hub.devices.name(None, f"Device {i}", "Load test") for i in range(1000)]

        def run(n: int, spread: float, label: str, base_ip: int) -> None:
            keys = [key() for _ in range(n)]
            bodies = [json.dumps({"key": keys[i], "user": users[i % 20], "password": passwords[users[i % 20]],
                                  "loc": CHENNAI}).encode() for i in range(n)]
            results: list[tuple[float, int]] = [(-1.0, 0)] * n
            go = threading.Event()

            def one(i: int) -> None:
                go.wait()
                if spread:
                    time.sleep(spread * i / n)
                start = time.perf_counter()
                address = f"10.{(base_ip + i) // 65536 % 256}.{(base_ip + i) // 256 % 256}.{(base_ip + i) % 256}"
                results[i] = device_login(bodies[i], tokens[i % 1000], address, start)

            threads = [threading.Thread(target=one, args=(i,)) for i in range(n)]
            for t in threads:
                t.start()
            t0 = time.perf_counter()
            go.set()
            for t in threads:
                t.join()
            total = time.perf_counter() - t0
            waits = [w for w, _ in results if w >= 0]
            stored = [r["key"] for r in hub.rows]
            got = len({f"live-{k}" for k in keys} & set(stored))
            dupes = len(stored) - len(set(stored))
            tries = sum(t for _, t in results)
            report.append(f"{label:24} sent {n:5}  stored {got:5}  duplicates {dupes}  failed {n - len(waits)}  "
                          f"tries {tries:5}  median wait {statistics.median(waits):6.2f} s  "
                          f"longest {max(waits):6.2f} s  all done in {total:6.2f} s")
            assert len(waits) == n, f"{label}: {n - len(waits)} gave up after 5 tries"
            assert got == n and dupes == 0, f"{label}: sent {n}, stored {got}, duplicates {dupes}"

        ip = 1
        for n in (1, 10, 100, 1000):
            run(n, 0, f"{n} at once", ip)
            ip += n
        run(1000, 60, "1000 over 60 seconds", ip)
        db = sqlite3.connect(f"file:{data / 'live.db'}?mode=ro", uri=True)
        try:
            events = db.execute("SELECT COUNT(*), COUNT(DISTINCT event_id) FROM event").fetchone()
        finally:
            db.close()
        report.append(f"Vizhi live database: {events[0]} records, {events[1]} distinct keys")
        assert events[0] == events[1] == 2111
    finally:
        mode.stop()
        resource.setrlimit(resource.RLIMIT_NOFILE, (soft, hard))
        print("\nLOAD TEST\n" + "\n".join(report))
        if SHOTS:
            (SHOTS / "load_test.txt").write_text("\n".join(report) + "\n")
