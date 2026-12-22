"""The four kinds of statement that stay separate on every screen (blueprint section 6)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from engine.review import Decision, Review


class StatementLabel(StrEnum):
    OBSERVED = "observed"
    CALCULATED = "calculated"
    SUSPECTED = "suspected"
    CONFIRMED = "confirmed"


class Claim(StrEnum):
    """What a confirmed statement says. Tied to the review's decision so wording cannot drift."""

    TAKEOVER = "takeover"  # only a `not_them` review supports this
    BENIGN = "benign"  # only an `it_was_them` review supports this


_CLAIM_FOR = {Decision.NOT_THEM: Claim.TAKEOVER, Decision.IT_WAS_THEM: Claim.BENIGN}


@dataclass(frozen=True, slots=True)
class Statement:
    label: StatementLabel
    text: str
    review: Review | None = None
    claim: Claim | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.label, StatementLabel):
            raise TypeError("label must be a StatementLabel")
        if type(self.text) is not str or not self.text.strip():
            raise ValueError("text must not be blank")
        if self.label is not StatementLabel.CONFIRMED:
            if self.review is not None or self.claim is not None:
                raise ValueError("only 'confirmed' statements carry a Review and a claim")
            return
        if self.review is None:
            raise ValueError("'confirmed' needs a human Review")
        if not isinstance(self.review, Review):
            raise TypeError("review must be a Review")
        if not self.review.is_stored:
            raise ValueError("'confirmed' needs a stored Review (one with an id)")
        if not self.review.confirms:
            raise ValueError("a 'not_sure' Review confirms nothing")
        if self.claim is None:
            raise ValueError("'confirmed' must say what it claims (takeover or benign)")
        if _CLAIM_FOR[self.review.decision] is not self.claim:
            raise ValueError(
                f"a '{self.review.decision}' Review cannot support a confirmed {self.claim}"
            )

    @property
    def decision(self) -> Decision | None:
        """The human decision this statement rests on."""
        return self.review.decision if self.review else None

    @classmethod
    def confirmed(cls, text: str, review: Review) -> Statement:
        claim = _CLAIM_FOR.get(review.decision) if isinstance(review, Review) else None
        return cls(label=StatementLabel.CONFIRMED, text=text, review=review, claim=claim)
