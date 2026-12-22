"""Start the real server (built page included) on a free port for browser tests."""

from __future__ import annotations

import os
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
