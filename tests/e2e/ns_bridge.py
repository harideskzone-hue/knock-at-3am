"""Linux only, for tests/e2e/test_demo_offline.py: a network namespace has its own loopback, so a
server started inside it cannot be reached from the test. This bridges one TCP port across the
namespace through a Unix socket file, which both sides can open.

Inside the namespace: `python ns_bridge.py SOCKET PORT` listens on SOCKET and connects each
client to 127.0.0.1:PORT there. Outside: `outside(PORT, SOCKET)` listens on 127.0.0.1:PORT and
connects each client to SOCKET. Nothing here can reach any other address."""

from __future__ import annotations

import contextlib
import os
import socket
import sys
import threading
from collections.abc import Callable


def _pipe(src: socket.socket, dst: socket.socket) -> None:
    try:
        while data := src.recv(65536):
            dst.sendall(data)
    except OSError:
        pass
    finally:
        for s in (src, dst):
            with contextlib.suppress(OSError):
                s.shutdown(socket.SHUT_RDWR)


def _serve(listener: socket.socket, connect: Callable[[], socket.socket]) -> None:
    while True:
        try:
            client, _ = listener.accept()
        except OSError:
            return  # listener closed
        try:
            upstream = connect()
        except OSError:
            client.close()  # the server is not up yet: the caller sees a reset and retries
            continue
        for a, b in ((client, upstream), (upstream, client)):
            threading.Thread(target=_pipe, args=(a, b), daemon=True).start()


def outside(port: int, path: str) -> socket.socket:
    """Start the outside half; close the returned listener to stop it."""
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", port))
    listener.listen(64)

    def connect() -> socket.socket:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.connect(path)
        return s

    threading.Thread(target=_serve, args=(listener, connect), daemon=True).start()
    return listener


def inside(path: str, port: int) -> None:
    if os.path.exists(path):
        os.unlink(path)  # left by an earlier start
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(path)
    listener.listen(64)

    def connect() -> socket.socket:
        s = socket.create_connection(("127.0.0.1", port), timeout=10)
        s.settimeout(None)  # the live alert stream may stay quiet for a long time
        return s

    _serve(listener, connect)


if __name__ == "__main__":
    inside(sys.argv[1], int(sys.argv[2]))
