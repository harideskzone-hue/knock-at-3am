"""Review: the only source of 'confirmed' (Appendix A).

Only the review endpoint, called from the review screen, may call `Review.from_human_action`.
Python cannot make that airtight inside one process, so a test also checks that the learned
part and the lab never mention it, and the database refuses a verified link without a real
review row.
"""

from __future__ import annotations

from dataclasses import InitVar, dataclass, field
from enum import StrEnum

_GATE = object()


class Decision(StrEnum):
    IT_WAS_THEM = "it_was_them"
    NOT_THEM = "not_them"  # the screen calls this "confirmed takeover"
    NOT_SURE = "not_sure"


@dataclass(frozen=True, slots=True)
class Review:
    case_key: str
    decision: Decision
    note: str
    reviewer: str
    ts: int
    id: int | None = None
    gate: InitVar[object] = field(default=None, kw_only=True)

    def __post_init__(self, gate: object) -> None:
        if gate is not _GATE:
            raise PermissionError("a Review can only come from a human action")
        if not isinstance(self.decision, Decision):
            raise TypeError("decision must be a Decision")
        if type(self.case_key) is not str or not self.case_key.strip():
            raise ValueError("case_key must not be blank")
        if type(self.reviewer) is not str or not self.reviewer.strip():
            raise ValueError("reviewer must not be blank")
        if type(self.note) is not str:
            raise TypeError("note must be str")
        if type(self.ts) is not int or self.ts < 0:
            raise ValueError("ts must be a non-negative int")
        if self.id is not None and (type(self.id) is not int or self.id < 1):
            raise ValueError("id must be a positive int")

    @classmethod
    def from_human_action(
        cls,
        *,
        case_key: str,
        decision: Decision,
        note: str,
        reviewer: str,
        ts: int,
        review_id: int | None = None,
    ) -> Review:
        return cls(
            case_key=case_key,
            decision=decision,
            note=note,
            reviewer=reviewer,
            ts=ts,
            id=review_id,
            gate=_GATE,
        )

    @property
    def is_stored(self) -> bool:
        return self.id is not None

    @property
    def confirms(self) -> bool:
        """`not_sure` changes nothing, so it confirms nothing."""
        return self.decision is not Decision.NOT_SURE
