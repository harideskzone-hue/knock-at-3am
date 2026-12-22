"""LoginEvent and RejectedRow (Appendix A). Validation only."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

from engine.ordering import OrderKey

_JOINERS = "\u200c\u200d"  # kept in the shown name (Indian scripts use them), not in the key


def make_user_key(name: str) -> str:
    """The one way a user name becomes a key: trimmed, lower case, NFC, no joiners."""
    key = unicodedata.normalize("NFC", name.strip().lower())
    for joiner in _JOINERS:
        key = key.replace(joiner, "")
    return key


def _blank(value: object) -> bool:
    return type(value) is not str or not value.strip()


def _pos(name: str, value: object, minimum: int = 1) -> None:
    if type(value) is not int:
        raise TypeError(f"{name} must be int")
    if value < minimum:
        raise ValueError(f"{name} must be at least {minimum}")


@dataclass(frozen=True, slots=True)
class LoginEvent:
    # The four fields a source must supply.
    user_name: str
    ts_utc: int
    city_raw: str
    success: bool
    # Provenance, filled when the record is stored.
    user_key: str
    raw_text: str
    batch_id: int
    line_no: int
    received_at: int
    order_key: OrderKey
    # Optional.
    place_id: int | None = None
    event_id: str | None = None
    ip: str | None = None
    device_id: str | None = None
    session_id: str | None = None

    def __post_init__(self) -> None:
        if _blank(self.user_name):
            raise ValueError("user_name must not be blank")
        if _blank(self.city_raw):
            raise ValueError("city_raw must not be blank")
        if type(self.success) is not bool:
            raise TypeError("success must be bool")
        _pos("ts_utc", self.ts_utc, 0)
        _pos("received_at", self.received_at, 0)
        _pos("batch_id", self.batch_id)
        _pos("line_no", self.line_no)
        if self.user_key != make_user_key(self.user_name):
            raise ValueError("user_key must be user_name trimmed and lower case (NFC)")
        if type(self.raw_text) is not str or not self.raw_text:
            raise ValueError("raw_text must be the original line")
        if not isinstance(self.order_key, OrderKey):
            raise TypeError("order_key must be an OrderKey")
        k = self.order_key
        if (k.ts_utc, k.user_key, k.city_raw, k.success) != (
            self.ts_utc,
            self.user_key,
            self.city_raw,
            self.success,
        ):
            raise ValueError("order_key does not match the record")
        if self.place_id is not None:
            _pos("place_id", self.place_id)
        for name in ("event_id", "ip", "device_id", "session_id"):
            value = getattr(self, name)
            if value is not None and _blank(value):
                raise ValueError(f"{name} must be absent or non-blank")


@dataclass(frozen=True, slots=True)
class RejectedRow:
    batch_id: int
    line_no: int
    raw_text: str
    reason: str

    def __post_init__(self) -> None:
        _pos("batch_id", self.batch_id)
        _pos("line_no", self.line_no)
        if type(self.raw_text) is not str:
            raise TypeError("raw_text must be str")
        if _blank(self.reason):
            raise ValueError("reason must say why the row was set aside")
