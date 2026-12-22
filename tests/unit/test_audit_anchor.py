"""Fix 4: print the chain's length and head, and verify against a saved length and head."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from engine.audit import AuditRow, check_anchor, next_row
from server.db.audit import append
from server.db.connection import Role, connect

REPO = Path(__file__).resolve().parents[2]


def chain(n: int) -> list[AuditRow]:
    rows: list[AuditRow] = []
    prev: AuditRow | None = None
    for i in range(n):
        prev = next_row(prev, ts=i, actor="core", action=f"a{i}", target="t", detail="{}")
        rows.append(prev)
    return rows


def test_anchor_accepts_the_same_and_a_longer_chain() -> None:
    rows = chain(6)
    assert check_anchor(rows[:5], 5, rows[4].hash) is None
    assert check_anchor(rows, 5, rows[4].hash) is None  # grew since it was saved
    assert check_anchor([], 0, "0" * 64) is None


def test_anchor_detects_a_removed_last_row() -> None:
    rows = chain(5)
    found = check_anchor(rows[:-1], 5, rows[-1].hash)
    assert found is not None and "removed" in found.reason


def test_anchor_detects_rewritten_history_even_if_the_chain_is_valid() -> None:
    rows = chain(5)
    other = chain(5)
    other[2] = next_row(other[1], ts=99, actor="evil", action="x", target="t", detail="{}")
    assert check_anchor(other, 3, rows[2].hash) is not None


def test_anchor_arguments_are_validated() -> None:
    with pytest.raises(ValueError):
        check_anchor(chain(2), -1, "x")
    with pytest.raises(ValueError):
        check_anchor(chain(2), 0, "not-the-genesis-hash")


def run(*args: str, db: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "server.audit_cli", *args],
        cwd=REPO,
        env={**os.environ, "VIZHI_DB": str(db)},
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def filled(db_path: Path) -> Path:
    conn = connect(db_path, Role.CORE)
    for i in range(4):
        append(conn, ts=i, actor="core", action=f"a{i}", target="t", detail="{}")
    conn.close()
    return db_path


def saved(db: Path) -> tuple[str, str]:
    out = run("head", db=db)
    assert out.returncode == 0, out.stderr
    fields = dict(part.split("=") for part in out.stdout.split())
    return fields["length"], fields["head"]


def test_head_prints_length_and_hash(filled: Path) -> None:
    length, head = saved(filled)
    assert length == "4" and len(head) == 64


def test_head_of_an_empty_log_is_length_zero_and_genesis(db_path: Path) -> None:
    assert saved(db_path) == ("0", "0" * 64)


def test_verify_passes_for_an_untouched_and_a_grown_log(filled: Path) -> None:
    length, head = saved(filled)
    assert run("verify", "--length", length, "--head", head, db=filled).returncode == 0
    conn = connect(filled, Role.CORE)
    append(conn, ts=9, actor="core", action="more", target="t", detail="{}")
    conn.close()
    assert run("verify", "--length", length, "--head", head, db=filled).returncode == 0


def test_verify_detects_a_removed_last_row(filled: Path) -> None:
    length, head = saved(filled)
    conn = connect(filled, Role.CORE)
    conn.execute("DROP TRIGGER audit_log_no_delete")  # someone working outside the app
    conn.execute("DELETE FROM audit_log WHERE id=4")
    conn.close()
    result = run("verify", "--length", length, "--head", head, db=filled)
    assert result.returncode == 1
    assert "removed" in result.stdout + result.stderr
    # Without the saved values, the chain alone cannot see it (documented limit).
    assert run("verify", db=filled).returncode == 0


def test_verify_detects_a_changed_row(filled: Path) -> None:
    length, head = saved(filled)
    conn = connect(filled, Role.CORE)
    conn.execute("DROP TRIGGER audit_log_no_update")
    conn.execute("UPDATE audit_log SET detail='x' WHERE id=2")
    conn.close()
    assert run("verify", db=filled).returncode == 1
    assert run("verify", "--length", length, "--head", head, db=filled).returncode == 1


def test_missing_database_is_an_error_not_a_new_file(tmp_path: Path) -> None:
    missing = tmp_path / "nope.db"
    assert run("head", db=missing).returncode == 2
    assert not missing.exists()


def test_length_and_head_must_be_given_together(filled: Path) -> None:
    assert run("verify", "--length", "4", db=filled).returncode == 2
