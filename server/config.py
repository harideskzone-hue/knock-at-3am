"""Fixed settings. The host is not configurable: this app listens on this computer only."""

from __future__ import annotations

import os
from pathlib import Path

VERSION = "0.1.0"
HOST = "127.0.0.1"
DEFAULT_PORT = 8765
ALLOWED_HOSTS = ("127.0.0.1", "localhost")
REPO_ROOT = Path(__file__).resolve().parents[1]
WEB_DIST = REPO_ROOT / "web" / "dist"

CONTENT_SECURITY_POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
    "font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'"
)


def database_path() -> Path:
    return Path(os.environ.get("VIZHI_DB", REPO_ROOT / "data" / "vizhi.db"))


def port() -> int:
    return int(os.environ.get("VIZHI_PORT", DEFAULT_PORT))
