"""`make dev`: the API server and the Vite dev server, stopped together and cleanly.

Each child runs in its own process group, so stopping one stops everything it started (pnpm
starts Vite as a child). Ctrl-C or SIGTERM ends both. If either dies, the other is stopped too.
The dev server is for working on the page only; demos use `make demo`.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import sys
import time
from types import FrameType

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_stop = False


def _request_stop(signum: int, _frame: FrameType | None) -> None:
    global _stop
    _stop = True


def _kill_group(proc: subprocess.Popen[bytes], sig: int) -> None:
    with contextlib.suppress(ProcessLookupError):
        os.killpg(proc.pid, sig)


def main() -> int:
    signal.signal(signal.SIGINT, _request_stop)
    signal.signal(signal.SIGTERM, _request_stop)
    api = subprocess.Popen(  # noqa: S603
        [sys.executable, "-m", "server.main"], cwd=REPO_ROOT, start_new_session=True
    )
    web = subprocess.Popen(  # noqa: S603
        ["pnpm", "--dir", "web", "exec", "vite"],  # noqa: S607
        cwd=REPO_ROOT,
        start_new_session=True,
    )
    children = (api, web)
    while not _stop and all(c.poll() is None for c in children):
        time.sleep(0.2)
    for child in children:
        _kill_group(child, signal.SIGTERM)
    deadline = time.monotonic() + 10
    for child in children:
        try:
            child.wait(timeout=max(0.1, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            _kill_group(child, signal.SIGKILL)
            child.wait()
    return 0 if _stop else 1


if __name__ == "__main__":
    sys.exit(main())
