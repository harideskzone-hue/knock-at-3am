"""OrderKey: the one total order for all records (blueprint section 8, Appendix A)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

SEP = "\x1f"
_TS_WIDTH = 19
_OCC_WIDTH = 10


def _check_text(name: str, value: object) -> None:
    if type(value) is not str:
        raise TypeError(f"{name} must be str")
    if any(ord(ch) < 0x20 for ch in value):
        raise ValueError(f"{name} may not contain control characters below U+0020")


@dataclass(frozen=True, slots=True, order=True)
class OrderKey:
    """Compared in field order: ts_utc, user_key, city_raw, success, then occurrence.

    `occurrence` numbers identical records 0, 1, 2, so identical records are interchangeable.
    """

    ts_utc: int
    user_key: str
    city_raw: str
    success: bool
    occurrence: int

    def __post_init__(self) -> None:
        if type(self.ts_utc) is not int:
            raise TypeError("ts_utc must be int (UTC milliseconds)")
        if type(self.occurrence) is not int:
            raise TypeError("occurrence must be int")
        if type(self.success) is not bool:
            raise TypeError("success must be bool")
        if self.ts_utc < 0 or len(str(self.ts_utc)) > _TS_WIDTH:
            raise ValueError("ts_utc must be between 0 and 9223372036854775807")
        if self.occurrence < 0 or len(str(self.occurrence)) > _OCC_WIDTH:
            raise ValueError("occurrence out of range")
        _check_text("user_key", self.user_key)
        _check_text("city_raw", self.city_raw)

    def encode(self) -> str:
        """Text form whose plain string order equals this class's order (stored in SQLite)."""
        return SEP.join(
            (
                f"{self.ts_utc:0{_TS_WIDTH}d}",
                self.user_key,
                self.city_raw,
                "1" if self.success else "0",
                f"{self.occurrence:0{_OCC_WIDTH}d}",
            )
        )

    @classmethod
    def decode(cls, text: str) -> OrderKey:
        parts = text.split(SEP)
        if len(parts) != 5 or parts[3] not in ("0", "1"):
            raise ValueError("not an encoded OrderKey")
        return cls(int(parts[0]), parts[1], parts[2], parts[3] == "1", int(parts[4]))


def assign_order_keys(records: Sequence[tuple[int, str, str, bool]]) -> list[OrderKey]:
    """Give each (ts_utc, user_key, city_raw, success) its key; repeats get occurrence 0, 1, 2."""
    seen: dict[tuple[int, str, str, bool], int] = {}
    keys: list[OrderKey] = []
    for rec in records:
        n = seen.get(rec, 0)
        seen[rec] = n + 1
        keys.append(OrderKey(rec[0], rec[1], rec[2], rec[3], n))
    return keys
