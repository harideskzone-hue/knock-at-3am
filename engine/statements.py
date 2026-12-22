"""The four kinds of statement that stay separate on every screen (blueprint section 6)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from engine.review import Review


class StatementLabel(StrEnum):
    OBSERVED = "observed"
    CALCULATED = "calculated"
    SUSPECTED = "suspected"
    CONFIRMED = "confirmed"


@dataclass(frozen=True, slots=True)
class Statement:
    label: StatementLabel
    text: str
    review: Review | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.label, StatementLabel):
            raise TypeError("label must be a StatementLabel")
        if type(self.text) is not str or not self.text.strip():
            raise ValueError("text must not be blank")
        if self.label is StatementLabel.CONFIRMED:
            if self.review is None:
                raise ValueError("'confirmed' needs a human Review")
            if not isinstance(self.review, Review):
                raise TypeError("review must be a Review")
            if not self.review.is_stored:
                raise ValueError("'confirmed' needs a stored Review (one with an id)")
            if not self.review.confirms:
                raise ValueError("a 'not_sure' Review confirms nothing")
        elif self.review is not None:
            raise ValueError("only 'confirmed' statements carry a Review")

    @classmethod
    def confirmed(cls, text: str, review: Review) -> Statement:
        return cls(label=StatementLabel.CONFIRMED, text=text, review=review)
