"""Test 10: generated TypeScript types are current; a stale file fails the check."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

from tools.gen_api_types import API_DIR, check

REPO = Path(__file__).resolve().parents[2]


def copy_api(tmp_path: Path) -> Path:
    dest = tmp_path / "api"
    shutil.copytree(API_DIR, dest)
    return dest


def run_cli(directory: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(REPO / "tools" / "gen_api_types.py"),
            "--check",
            "--dir",
            str(directory),
        ],
        capture_output=True,
        text=True,
        cwd=REPO,
        check=False,
    )


def test_committed_generated_files_are_current() -> None:
    assert check() == []
    assert run_cli(API_DIR).returncode == 0


def test_a_stale_types_file_fails(tmp_path: Path) -> None:
    api = copy_api(tmp_path)
    (api / "schema.d.ts").write_text((api / "schema.d.ts").read_text() + "\n// edited by hand\n")
    assert check(api) == ["schema.d.ts: stale"]
    result = run_cli(api)
    assert result.returncode == 1
    assert "schema.d.ts: stale" in result.stdout


def test_a_stale_openapi_file_fails(tmp_path: Path) -> None:
    api = copy_api(tmp_path)
    text = (api / "openapi.json").read_text().replace('"HealthResponse"', '"HealthResponse2"', 1)
    (api / "openapi.json").write_text(text)
    assert check(api) == ["openapi.json: stale"]
    assert run_cli(api).returncode == 1


def test_a_missing_types_file_fails(tmp_path: Path) -> None:
    api = copy_api(tmp_path)
    (api / "schema.d.ts").unlink()
    assert check(api) == ["schema.d.ts: missing"]
    assert run_cli(api).returncode == 1


def test_generated_types_describe_the_health_endpoint() -> None:
    text = (API_DIR / "schema.d.ts").read_text()
    assert "HealthResponse" in text and "schema_version" in text and "/api/health" in text


def test_frontend_does_not_handwrite_the_api_shape() -> None:
    shape = re.compile(r"\b(schema_version|version|database)\s*\??:\s*(string|number|null|\{)")
    offenders = [
        str(p.relative_to(REPO))
        for p in (REPO / "web" / "src").rglob("*.ts*")
        if "api" not in p.relative_to(REPO / "web" / "src").parts and shape.search(p.read_text())
    ]
    assert offenders == []
