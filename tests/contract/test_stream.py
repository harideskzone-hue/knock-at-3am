"""Phase 3 Part C: GET /api/stream. After each commit the page is told that something changed.
The stream is a hint read from the committed database, never sent before the commit; closed
clients are let go; the server stops cleanly with streams open."""

from __future__ import annotations

import http.client
import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
import uvicorn
from server.stream import ChangeNotifier

from server.app import create_app
from server.ingest import Ingestor
from tests.alert_helpers import live, seeded_db
from tests.e2e.conftest import free_port, wait_until_up

T0 = 1_767_330_000_000
REPO = Path(__file__).resolve().parents[2]


def test_nothing_is_sent_before_the_commit(db_path: Path) -> None:
    seeded_db(db_path)
    notifier = ChangeNotifier(db_path)
    sent: list[str] = []
    notifier.add_listener(sent.append)
    assert notifier.check_now() is None or sent  # the first look only records the state
    sent.clear()
    seen_inside: list[str | None] = []
    ing = Ingestor(db_path, before_commit=lambda: seen_inside.append(notifier.check_now()))
    ing.after_commit = notifier.check_now
    ing.store_live([live("ravi", T0 + i * 60_000, "Chennai", False) for i in range(5)])
    assert seen_inside == [None]  # records and alert written, not committed: nothing sent
    assert len(sent) == 1  # sent by the after-commit hook
    state = json.loads(sent[0])["state"]
    assert state == notifier.current_state()
    assert notifier.check_now() is None  # nothing new: nothing sent again


@pytest.fixture
def running(db_path: Path) -> Iterator[tuple[str, ChangeNotifier, uvicorn.Server]]:
    seeded_db(db_path)
    app = create_app(db_path, web_dist=None)
    port = free_port()
    server = uvicorn.Server(
        uvicorn.Config(
            app, host="127.0.0.1", port=port, log_level="warning", timeout_graceful_shutdown=2
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    yield f"127.0.0.1:{port}", app.state.notifier, server
    server.should_exit = True
    thread.join(timeout=10)


def _events(resp: http.client.HTTPResponse, n: int) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    event = ""
    while len(out) < n:
        line = resp.readline().decode().rstrip("\n")
        if line.startswith("event: "):
            event = line[7:]
        elif line.startswith("data: "):
            out.append((event, line[6:]))
    return out


def test_a_commit_reaches_an_open_stream_and_a_closed_client_is_let_go(
    running: tuple[str, ChangeNotifier, uvicorn.Server],
) -> None:
    host, notifier, _ = running
    conn = http.client.HTTPConnection(host, timeout=10)
    conn.request("GET", "/api/stream")
    resp = conn.getresponse()
    assert resp.status == 200
    assert resp.getheader("Content-Type", "").startswith("text/event-stream")
    (hello,) = _events(resp, 1)
    assert hello[0] == "hello"
    poster = http.client.HTTPConnection(host, timeout=10)
    body = json.dumps(live("ravi", T0, "Chennai", True))
    began = time.monotonic()
    poster.request(
        "POST",
        "/api/events",
        body=body,
        headers={"Content-Type": "application/json", "X-VIZHI-Request": "1"},
    )
    assert poster.getresponse().status == 201
    (changed,) = _events(resp, 1)
    assert changed[0] == "changed"
    assert json.loads(changed[1])["state"] == notifier.current_state()
    assert time.monotonic() - began < 2
    assert notifier.subscribers == 1
    conn.close()
    deadline = time.monotonic() + 5
    while notifier.subscribers and time.monotonic() < deadline:
        time.sleep(0.1)
    assert notifier.subscribers == 0


def test_the_server_stops_cleanly_with_a_stream_open(tmp_path: Path) -> None:
    from tests.db_helpers import new_db

    db = new_db(tmp_path)
    seeded_db(db)
    port = free_port()
    env = {**os.environ, "VIZHI_DB": str(db), "VIZHI_PORT": str(port)}
    proc = subprocess.Popen(  # noqa: S603
        [sys.executable, "-m", "server.main"], cwd=REPO, env=env, stderr=subprocess.PIPE
    )
    try:
        wait_until_up(f"http://127.0.0.1:{port}", proc)
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request("GET", "/api/stream")
        resp = conn.getresponse()
        assert _events(resp, 1)[0][0] == "hello"
        began = time.monotonic()
        proc.send_signal(signal.SIGTERM)
        # uvicorn finishes its shutdown, then re-raises the signal it caught: -15 is normal.
        assert proc.wait(timeout=15) in (0, -signal.SIGTERM)
        assert time.monotonic() - began < 8
        log = proc.stderr.read().decode() if proc.stderr else ""
        assert "Application shutdown complete." in log
        assert "Finished server process" in log
        assert "Traceback" not in log
    finally:
        if proc.poll() is None:
            proc.kill()
