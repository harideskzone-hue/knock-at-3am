"""Start the real server (built page included) on a free port for browser tests."""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from server.config import WEB_DIST
from tests.db_helpers import new_db

REPO = Path(__file__).resolve().parents[2]


@dataclass
class LiveServer:
    process: subprocess.Popen[bytes]
    port: int
    db_path: Path

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def stop(self) -> None:
        if self.process.poll() is None:
            self.process.terminate()
            self.process.wait(timeout=10)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def wait_until_up(url: str, process: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"server exited early with code {process.returncode}")
        try:
            with urllib.request.urlopen(url + "/api/health", timeout=1):  # noqa: S310
                return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("server did not start in 20 seconds")


@pytest.fixture
def server(tmp_path: Path) -> Iterator[LiveServer]:
    assert (WEB_DIST / "index.html").is_file(), "web/dist is missing: run `make build` first"
    db = new_db(tmp_path)
    port = free_port()
    env = {**os.environ, "VIZHI_DB": str(db), "VIZHI_PORT": str(port)}
    process = subprocess.Popen([sys.executable, "-m", "server.main"], cwd=REPO, env=env)  # noqa: S603
    live = LiveServer(process, port, db)
    try:
        wait_until_up(live.url, process)
        yield live
    finally:
        live.stop()


def _stop_group(process: subprocess.Popen[bytes]) -> None:
    """Stop a command that was started in its own session, with everything it started."""
    if process.poll() is None:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()


def port_is_open(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def start_make(target: str, env_extra: dict[str, str]) -> subprocess.Popen[bytes]:
    env = {**os.environ, **env_extra}
    return subprocess.Popen(  # noqa: S603
        ["make", target],  # noqa: S607
        cwd=REPO,
        env=env,
        start_new_session=True,
    )


@pytest.fixture
def demo_server(tmp_path: Path) -> Iterator[LiveServer]:
    """`make demo`, exactly as a presenter would run it."""
    db = new_db(tmp_path)
    port = free_port()
    process = start_make("demo", {"VIZHI_DB": str(db), "VIZHI_PORT": str(port)})
    live = LiveServer(process, port, db)
    try:
        wait_until_up(live.url, process)
        yield live
    finally:
        _stop_group(process)
