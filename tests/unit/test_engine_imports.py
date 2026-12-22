"""Test 9: engine/ has no forbidden imports (no web, database, file or network)."""

from pathlib import Path

from tools.check_engine_imports import check_source, scan_engine

REPO = Path(__file__).resolve().parents[2]


def test_engine_package_is_clean() -> None:
    assert scan_engine(REPO / "engine") == []


def test_engine_directory_is_not_empty() -> None:
    assert len(list((REPO / "engine").glob("*.py"))) >= 5


def test_checker_catches_forbidden_imports() -> None:
    for src in (
        "import sqlite3",
        "import fastapi",
        "from fastapi import FastAPI",
        "import os",
        "from pathlib import Path",
        "import socket",
        "import urllib.request",
        "import requests",
        "import sklearn",
        "from scipy import stats",
        "import numpy",
        "import server.db",
        "from server import app",
        "import importlib",
        "x = __import__('os')",
        "open('f')",
        "from . import sibling_outside",
    ):
        assert check_source(src, "engine/x.py") != [], src


def test_checker_allows_pure_imports() -> None:
    ok = (
        "import math\nimport hashlib\nfrom dataclasses import dataclass\n"
        "from engine.ordering import OrderKey\n"
    )
    assert check_source(ok, "engine/x.py") == []
