"""Evidence in bits and priority in points: two different types that never mix."""

from __future__ import annotations

import math
from dataclasses import dataclass


def _finite(name: str, value: object) -> float:
    if type(value) not in (int, float):
        raise TypeError(f"{name} must be a number")
    number = float(value)  # type: ignore[arg-type]
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite")
    return number


def _int(name: str, value: object) -> int:
    if type(value) is not int:
        raise TypeError(f"{name} must be int (hundredths of a point)")
    return value


@dataclass(frozen=True, slots=True)
class EvidenceBits:
    """True log-likelihood ratios for place and time. Never clipped."""

    place_bits: float
    time_bits: float

    def __post_init__(self) -> None:
        _finite("place_bits", self.place_bits)
        _finite("time_bits", self.time_bits)

    def __add__(self, other: EvidenceBits) -> EvidenceBits:
        if not isinstance(other, EvidenceBits):
            return NotImplemented
        return EvidenceBits(self.place_bits + other.place_bits, self.time_bits + other.time_bits)


@dataclass(frozen=True, slots=True)
class PointRow:
    """One line of the explanation: raw value, limit, history factor, weight, points."""

    kind: str
    raw_value: float
    limit_low: float | None
    limit_high: float | None
    history_factor: float
    weight: float
    points: int  # integer hundredths

    def __post_init__(self) -> None:
        if type(self.kind) is not str or not self.kind.strip():
            raise ValueError("kind must be a non-blank str")
        _finite("raw_value", self.raw_value)
        _int("points", self.points)
        if (self.limit_low is None) != (self.limit_high is None):
            raise ValueError("limit_low and limit_high go together")
        if (
            self.limit_low is not None
            and self.limit_high is not None
            and _finite("limit_low", self.limit_low) >= _finite("limit_high", self.limit_high)
        ):
            raise ValueError("limit_low must be below limit_high")
        if not 0.0 <= _finite("history_factor", self.history_factor) <= 1.0:
            raise ValueError("history_factor must be between 0 and 1")
        if _finite("weight", self.weight) < 0.0:
            raise ValueError("weight must not be negative")


@dataclass(frozen=True, slots=True)
class PriorityPoints:
    """Priority in integer hundredths. The rows must add up to `total` exactly."""

    rows: tuple[PointRow, ...]
    floor_adjustment: int
    policy_raise: int
    total: int

    def __post_init__(self) -> None:
        if type(self.rows) is not tuple or not all(isinstance(r, PointRow) for r in self.rows):
            raise TypeError("rows must be a tuple of PointRow")
        _int("floor_adjustment", self.floor_adjustment)
        _int("policy_raise", self.policy_raise)
        _int("total", self.total)
        if self.floor_adjustment < 0 or self.policy_raise < 0:
            raise ValueError("floor_adjustment and policy_raise must not be negative")
        expected = sum(r.points for r in self.rows) + self.floor_adjustment + self.policy_raise
        if expected != self.total:
            raise ValueError(f"rows do not sum to the total: sum is {expected}, total {self.total}")
        if self.total < 0:
            raise ValueError("total must not be negative")
