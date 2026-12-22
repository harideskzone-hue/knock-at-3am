"""Case link strengths (blueprint section 10)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from engine.review import Review


class LinkStrength(StrEnum):
    SAME_PERSON = "same_person"
    SUSPECTED = "suspected"
    SUPPORTED = "supported"
    VERIFIED = "verified"


@dataclass(frozen=True, slots=True)
class CaseLink:
    strength: LinkStrength
    reason: str
    user_a: str
    user_b: str
    place_id: int | None = None
    review_id: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.strength, LinkStrength):
            raise TypeError("strength must be a LinkStrength")
        for name in ("reason", "user_a", "user_b"):
            value = getattr(self, name)
            if type(value) is not str or not value.strip():
                raise ValueError(f"{name} must not be blank")
        if self.strength is LinkStrength.VERIFIED:
            if type(self.review_id) is not int or self.review_id < 1:
                raise ValueError("'verified' needs the id of a stored human Review")
        elif self.review_id is not None:
            raise ValueError("only 'verified' links carry a review id")

    @classmethod
    def verified_by(
        cls, review: Review, *, reason: str, user_a: str, user_b: str, place_id: int | None = None
    ) -> CaseLink:
        if not isinstance(review, Review):
            raise TypeError("review must be a Review")
        if not review.is_stored or not review.confirms:
            raise ValueError("'verified' needs a stored Review that is not 'not_sure'")
        return cls(LinkStrength.VERIFIED, reason, user_a, user_b, place_id, review.id)
