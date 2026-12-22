"""Phase 3 Part D/E9: `make demo-reset` only ever touches the demo database (data/demo.db next
to the tools folder) and refuses any other path. Run on a copy of the tool in a scratch tree,
so the developer's own demo database is never touched by the test."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def tree(tmp: Path) -> tuple[Path, Path, Path]:
    (tmp / "tools").mkdir()
    shutil.copy(REPO / "tools" / "demo.py", tmp / "tools" / "demo.py")
    (tmp / "data").mkdir()
    demo = tmp / "data" / "demo.db"
    other = tmp / "data" / "vizhi.db"
    for p in (demo, other, tmp / "data" / "demo.db-wal"):
        p.write_bytes(b"x")
    return tmp / "tools" / "demo.py", demo, other


def reset(tool: Path, env_db: str | None = None) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k != "VIZHI_DB"}
    if env_db is not None:
        env["VIZHI_DB"] = env_db
    return subprocess.run(  # noqa: S603
        [sys.executable, str(tool), "reset"], env=env, capture_output=True, text=True, check=False
    )


def test_reset_removes_only_the_demo_database(tmp_path: Path) -> None:
    tool, demo, other = tree(tmp_path)
    out = reset(tool)
    assert out.returncode == 0, out.stderr
    assert not demo.exists() and not (tmp_path / "data" / "demo.db-wal").exists()
    assert other.read_bytes() == b"x"
    assert "removed" in out.stdout


def test_reset_refuses_any_other_database(tmp_path: Path) -> None:
    tool, demo, other = tree(tmp_path)
    for target in (str(other), str(tmp_path / "elsewhere.db"), "data/../data/vizhi.db"):
        out = reset(tool, target)
        assert out.returncode != 0
        assert "refus" in out.stderr.lower()
    assert demo.read_bytes() == b"x" and other.read_bytes() == b"x"


def test_reset_refuses_a_demo_path_that_is_a_link(tmp_path: Path) -> None:
    tool, demo, other = tree(tmp_path)
    demo.unlink()
    demo.symlink_to(other)
    out = reset(tool)
    assert out.returncode != 0 and "refus" in out.stderr.lower()
    assert other.read_bytes() == b"x" and demo.is_symlink()


def test_reset_with_nothing_to_remove_says_so(tmp_path: Path) -> None:
    tool, demo, _ = tree(tmp_path)
    demo.unlink()
    (tmp_path / "data" / "demo.db-wal").unlink()
    out = reset(tool)
    assert out.returncode == 0 and "nothing to remove" in out.stdout
