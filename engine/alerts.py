"""Required alerts. Immutable, with no score, tier or suppression field (Appendix A)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

EXTENSION_ROLES = ("trigger", "extension")
NOTE_KINDS = ("merged_with", "late_record")


class Rule(StrEnum):
    BURST = "BURST"
    TWO_CITY = "TWO_CITY"
    NIGHT = "NIGHT"


def _text(name: str, value: object) -> None:
    if type(value) is not str:
        raise TypeError(f"{name} must be str")
    if not value.strip():
        raise ValueError(f"{name} must not be blank")


def _int(name: str, value: object, minimum: int) -> None:
    if type(value) is not int:
        raise TypeError(f"{name} must be int")
    if value < minimum:
        raise ValueError(f"{name} must be at least {minimum}")


@dataclass(frozen=True, slots=True)
class RequiredAlert:
    alert_key: str
    rule: Rule
    user_key: str
    trigger_event_id: int
    fired_ts: int
    created_at: int
    reason: str
    params: Mapping[str, int | float | str | bool]
    rule_version: str

    def __post_init__(self) -> None:
        if not isinstance(self.rule, Rule):
            raise TypeError("rule must be a Rule")
        for name in ("alert_key", "user_key", "reason", "rule_version"):
            _text(name, getattr(self, name))
        _int("trigger_event_id", self.trigger_event_id, 1)
        _int("fired_ts", self.fired_ts, 0)
        _int("created_at", self.created_at, 0)
        # Copy, then expose a read-only view: the caller's dict can no longer reach inside.
        object.__setattr__(self, "params", MappingProxyType(dict(self.params)))


@dataclass(frozen=True, slots=True)
class AlertExtension:
    """A burst grows by adding one of these. The alert itself never changes."""

    alert_id: int
    seq: int
    event_id: int
    role: str
    added_at: int

    def __post_init__(self) -> None:
        _int("alert_id", self.alert_id, 1)
        _int("seq", self.seq, 0)
        _int("event_id", self.event_id, 1)
        _int("added_at", self.added_at, 0)
        if self.role not in EXTENSION_ROLES:
            raise ValueError(f"role must be one of {EXTENSION_ROLES}")


@dataclass(frozen=True, slots=True)
class AlertNote:
    """A correction or link, added beside the alert."""

    alert_id: int
    kind: str
    detail: str
    created_at: int

    def __post_init__(self) -> None:
        _int("alert_id", self.alert_id, 1)
        _int("created_at", self.created_at, 0)
        _text("detail", self.detail)
        if self.kind not in NOTE_KINDS:
            raise ValueError(f"kind must be one of {NOTE_KINDS}")
