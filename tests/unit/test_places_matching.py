"""B1: place matching ignores case, accents, punctuation and spacing; never guesses."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from engine.places import PlaceMatcher, PlaceRow, normalise

REPO = Path(__file__).resolve().parents[2]


def seed_matcher() -> tuple[PlaceMatcher, dict[str, int]]:
    places = []
    with (REPO / "data_seed" / "places.csv").open(newline="", encoding="utf-8") as fh:
        for i, row in enumerate(csv.DictReader(fh), start=1):
            places.append(PlaceRow(i, row["city"], row["country"]))
    by_city = {p.city: p.id for p in places}
    with (REPO / "data_seed" / "place_aliases.csv").open(newline="", encoding="utf-8") as fh:
        aliases = [(row["alias"], by_city[row["city"]]) for row in csv.DictReader(fh)]
    return PlaceMatcher(places, aliases), by_city


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Chennai", "chennai"),
        ("  CHENNAI  ", "chennai"),
        ("Chénnai", "chennai"),
        ("São Paulo", "sao paulo"),
        ("St. Louis", "st louis"),
        ("new-york", "new york"),
        ("New   York", "new york"),
        ("Kolkata!!", "kolkata"),
    ],
)
def test_normalise(raw: str, expected: str) -> None:
    assert normalise(raw) == expected


def test_every_seed_city_matches_itself_in_any_dress() -> None:
    matcher, by_city = seed_matcher()
    assert len(by_city) == 136
    for city, pid in by_city.items():
        assert matcher.match(city) == pid
        assert matcher.match(f"  {city.upper()} ") == pid
        assert matcher.match(city.replace(" ", "  ")) == pid


def test_aliases_resolve_to_their_city() -> None:
    matcher, by_city = seed_matcher()
    assert matcher.match("Bangalore") == by_city["Bengaluru"]
    assert matcher.match("MADRAS") == by_city["Chennai"]
    assert matcher.match("Bombay") == by_city["Mumbai"]


def test_city_comma_country_is_accepted_only_when_the_country_is_right() -> None:
    matcher, by_city = seed_matcher()
    assert matcher.match("Chennai, India") == by_city["Chennai"]
    assert matcher.match("chennai ,  INDIA") == by_city["Chennai"]
    assert matcher.match("Bangalore, India") == by_city["Bengaluru"]
    assert matcher.match("Chennai, Germany") is None  # never guessed


@pytest.mark.parametrize(
    "raw", ["Atlantis", "", "   ", "Chenna", "Chennai Bengaluru", "India", ","]
)
def test_unknown_cities_are_not_guessed(raw: str) -> None:
    matcher, _ = seed_matcher()
    assert matcher.match(raw) is None


def test_ambiguous_names_are_not_guessed() -> None:
    matcher = PlaceMatcher(
        [PlaceRow(1, "Springfield", "United States"), PlaceRow(2, "Springfield", "Australia")], []
    )
    assert matcher.match("Springfield") is None
    assert matcher.match("Springfield, Australia") == 2
