"""Fix 3: one pinned Node LTS, the same in .nvmrc, package.json engines and CI."""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


def pinned() -> str:
    return (REPO / ".nvmrc").read_text().strip().removeprefix("v")


def test_nvmrc_is_one_exact_version() -> None:
    assert re.fullmatch(r"\d+\.\d+\.\d+", pinned()), pinned()


def test_package_json_engines_match_the_pin() -> None:
    engines = json.loads((REPO / "web" / "package.json").read_text())["engines"]["node"]
    major = pinned().split(".")[0]
    assert engines == f">={pinned()} <{int(major) + 1}"


def test_ci_reads_its_node_version_from_nvmrc() -> None:
    ci = (REPO / ".github" / "workflows" / "ci.yml").read_text()
    assert "node-version-file: .nvmrc" in ci
    assert "lts/*" not in ci


def test_pin_is_an_even_numbered_release() -> None:
    assert int(pinned().split(".")[0]) % 2 == 0, "odd Node majors are never LTS"


def fake_node(tmp_path: Path, version: str) -> dict[str, str]:
    script = tmp_path / "node"
    script.write_text(f"#!/bin/sh\necho v{version}\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"}


@pytest.mark.parametrize("version", ["25.1.0", "24.24.0", "27.0.0"])
def test_make_refuses_a_different_node_major(tmp_path: Path, version: str) -> None:
    result = subprocess.run(
        ["make", "node-check"],  # noqa: S607
        cwd=REPO,
        env=fake_node(tmp_path, version),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert pinned() in result.stdout + result.stderr


def test_make_accepts_the_pinned_major(tmp_path: Path) -> None:
    result = subprocess.run(
        ["make", "node-check"],  # noqa: S607
        cwd=REPO,
        env=fake_node(tmp_path, pinned()),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
