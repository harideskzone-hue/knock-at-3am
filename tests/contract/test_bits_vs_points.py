"""Test 5: bits plus points raises an error (types and runtime); point rows must sum."""

import math
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from engine.evidence import EvidenceBits, PointRow, PriorityPoints


def row(points: int, kind: str = "place") -> PointRow:
    return PointRow(
        kind=kind,
        raw_value=3.5,
        limit_low=-6.0,
        limit_high=8.0,
        history_factor=1.0,
        weight=1.0,
        points=points,
    )


def test_bits_are_never_clipped() -> None:
    assert EvidenceBits(place_bits=25.0, time_bits=-40.0).place_bits == 25.0


def test_bits_must_be_finite() -> None:
    for bad in (math.nan, math.inf, -math.inf):
        with pytest.raises(ValueError):
            EvidenceBits(place_bits=bad, time_bits=0.0)


def test_bits_plus_points_raises_at_runtime() -> None:
    bits = EvidenceBits(1.0, 2.0)
    pts = PriorityPoints(rows=(row(100),), floor_adjustment=0, policy_raise=0, total=100)
    with pytest.raises(TypeError):
        bits + pts  # type: ignore[operator]
    with pytest.raises(TypeError):
        pts + bits  # type: ignore[operator]
    with pytest.raises(TypeError):
        bits + 1.0  # type: ignore[operator]
    with pytest.raises(TypeError):
        pts + 100  # type: ignore[operator]


def test_bits_and_points_do_not_compare_or_convert() -> None:
    bits = EvidenceBits(1.0, 2.0)
    pts = PriorityPoints(rows=(row(100),), floor_adjustment=0, policy_raise=0, total=100)
    assert bits.__eq__(pts) is NotImplemented
    assert bits != pts  # type: ignore[comparison-overlap]
    with pytest.raises(TypeError):
        _ = bits < pts  # type: ignore[operator]
    with pytest.raises(TypeError):
        float(bits)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        int(pts)  # type: ignore[call-overload]


def test_bits_plus_points_is_a_type_error_for_mypy(tmp_path: Path) -> None:
    snippet = tmp_path / "mix.py"
    snippet.write_text(
        textwrap.dedent(
            """
            from engine.evidence import EvidenceBits, PriorityPoints

            def mix(b: EvidenceBits, p: PriorityPoints) -> object:
                return b + p
            """
        )
    )
    repo = Path(__file__).resolve().parents[2]
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "mypy", "--strict", "--no-incremental", str(snippet)],
        cwd=repo,
        env={"MYPYPATH": str(repo), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0, result.stdout
    assert "mix.py" in result.stdout and "error" in result.stdout, result.stdout


def test_rows_that_sum_are_accepted() -> None:
    pts = PriorityPoints(
        rows=(row(250), row(-80, "time")), floor_adjustment=0, policy_raise=0, total=170
    )
    assert pts.total == 170


def test_floor_adjustment_and_policy_raise_are_part_of_the_sum() -> None:
    pts = PriorityPoints(rows=(row(-50),), floor_adjustment=50, policy_raise=700, total=700)
    assert pts.total == 700


def test_rows_that_do_not_sum_are_rejected() -> None:
    with pytest.raises(ValueError, match="sum"):
        PriorityPoints(rows=(row(250), row(-80)), floor_adjustment=0, policy_raise=0, total=171)
    with pytest.raises(ValueError, match="sum"):
        PriorityPoints(rows=(row(100),), floor_adjustment=0, policy_raise=5, total=100)


def test_points_are_integers_not_floats() -> None:
    with pytest.raises(TypeError):
        row(1.5)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        PriorityPoints(rows=(row(100),), floor_adjustment=0, policy_raise=0, total=100.0)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        PriorityPoints(rows=(row(1),), floor_adjustment=0, policy_raise=0, total=True)


def test_adjustments_cannot_be_negative_and_total_cannot_be_negative() -> None:
    with pytest.raises(ValueError):
        PriorityPoints(rows=(row(100),), floor_adjustment=-1, policy_raise=0, total=99)
    with pytest.raises(ValueError):
        PriorityPoints(rows=(row(100),), floor_adjustment=0, policy_raise=-1, total=99)
    with pytest.raises(ValueError):
        PriorityPoints(rows=(row(-100),), floor_adjustment=0, policy_raise=0, total=-100)
