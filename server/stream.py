"""Phase 3 Part C: tell open pages that the database changed (server-sent events).

The message is a hint; the database is the truth. It is sent only after this notifier has READ
a new state from the database through its own connection, so it can never be sent before the
commit that caused it: an uncommitted write is invisible to another connection.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import threading
from collections.abc import AsyncIterator, Callable
from pathlib import Path

from server.alerts_view import state_key
from server.db.connection import Role, connect

POLL_S = 1.0  # also look this often, for writes made outside this server process
HEARTBEAT_S = 1.0  # a comment line this often, so closed clients are noticed


class ChangeNotifier:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._last: str | None = None
        self._lock = threading.Lock()
        self._listeners: list[Callable[[str], None]] = []
        self._queues: set[asyncio.Queue[str]] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._wake: asyncio.Event | None = None
        self._task: asyncio.Task[None] | None = None

    # -- state ------------------------------------------------------------------------------
    def current_state(self) -> str:
        if not self.db_path.is_file():  # never create a database by looking at it
            raise FileNotFoundError(f"database file is missing: {self.db_path.name}")
        conn = connect(self.db_path, Role.CORE, create=False)
        try:
            return "-".join(str(n) for n in state_key(conn))
        finally:
            conn.close()

    def check_now(self) -> str | None:
        """Read the committed state; if it moved on, tell every listener. Thread-safe."""
        state = self.current_state()
        with self._lock:
            if state == self._last:
                return None
            first = self._last is None
            self._last = state
        message = json.dumps({"state": state})
        if not first:
            for listener in list(self._listeners):
                listener(message)
        return None if first else message

    def add_listener(self, listener: Callable[[str], None]) -> None:
        self._listeners.append(listener)

    # -- async side -------------------------------------------------------------------------
    @property
    def subscribers(self) -> int:
        return len(self._queues)

    def wake(self) -> None:
        """Called after a commit, from any thread: look at the database now."""
        if self._loop is not None and self._wake is not None:
            self._loop.call_soon_threadsafe(self._wake.set)

    def _deliver(self, message: str) -> None:
        if self._loop is None:
            return
        for q in list(self._queues):
            self._loop.call_soon_threadsafe(q.put_nowait, message)

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._wake = asyncio.Event()
        self.add_listener(self._deliver)
        with contextlib.suppress(Exception):  # missing or unmigrated: /api/health says so
            await asyncio.to_thread(self.check_now)
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    async def _run(self) -> None:
        assert self._wake is not None  # noqa: S101 - set in start()
        while True:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), timeout=POLL_S)
            self._wake.clear()
            with contextlib.suppress(Exception):  # a busy or missing database: try again later
                await asyncio.to_thread(self.check_now)

    async def events(self, is_disconnected: Callable[[], object]) -> AsyncIterator[str]:
        q: asyncio.Queue[str] = asyncio.Queue()
        self._queues.add(q)
        try:
            state = await asyncio.to_thread(self.current_state)
            yield "retry: 1000\n"
            yield f"event: hello\ndata: {json.dumps({'state': state})}\n\n"
            while True:
                try:
                    message = await asyncio.wait_for(q.get(), timeout=HEARTBEAT_S)
                except TimeoutError:
                    if await is_disconnected():  # type: ignore[misc]
                        return
                    yield ": still here\n\n"
                    continue
                yield f"event: changed\ndata: {message}\n\n"
        finally:
            self._queues.discard(q)
