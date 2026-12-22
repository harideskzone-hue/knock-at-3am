"""Place matching (blueprint section 8, "Unknown city"). Never guesses."""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

_NON_WORD = re.compile(r"[\W_]+")


def normalise(text: str) -> str:
    """Ignore case, accents, punctuation and extra spaces."""
    decomposed = unicodedata.normalize("NFKD", text)
    bare = "".join(c for c in decomposed if not unicodedata.combining(c))
    return _NON_WORD.sub(" ", bare.casefold()).strip()


@dataclass(frozen=True, slots=True)
class PlaceRow:
    id: int
    city: str
    country: str


class PlaceMatcher:
    def __init__(self, places: Iterable[PlaceRow], aliases: Iterable[tuple[str, int]]) -> None:
        self._places = {p.id: p for p in places}
        self._by_name: dict[str, set[int]] = defaultdict(set)
        for p in self._places.values():
            self._by_name[normalise(p.city)].add(p.id)
        for alias, place_id in aliases:
            if place_id in self._places:
                self._by_name[normalise(alias)].add(place_id)

    def match(self, raw: str) -> int | None:
        """The place id, or None when the text is unknown or ambiguous. Never a guess."""
        whole = normalise(raw)
        if not whole:
            return None
        ids = self._by_name.get(whole, set())
        if len(ids) == 1:
            return next(iter(ids))
        if "," in raw:  # "Chennai, India": only when the country agrees
            left, _, right = raw.partition(",")
            country = normalise(right)
            found = {
                i
                for i in self._by_name.get(normalise(left), set())
                if normalise(self._places[i].country) == country
            }
            if len(found) == 1:
                return next(iter(found))
        return None
