"""new-country-1: a fixed rule beyond the three required ones. Pure; computed when read, never
stored and never counted as a required alert.

A notice is a successful login from a known country where this user has no earlier successful
login, once the user has at least MIN_LOGINS earlier successful logins at known places on at
least MIN_DAYS different company days. Earlier means a smaller (ts_utc, id). One notice per user
and country: the first such login."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache
from typing import Final
from zoneinfo import ZoneInfo

from engine.rules import RuleRecord

RULE_ID: Final = "new-country-1"
MIN_LOGINS = 10
MIN_DAYS = 5


@dataclass(frozen=True, slots=True)
class NewCountry:
    user_key: str
    event_id: int
    ts_utc: int
    place_id: int
    country: str
    earlier: int  # earlier successful logins at known places
    days: int  # different company days among them


@lru_cache(maxsize=8)
def _zone(name: str) -> ZoneInfo:
    return ZoneInfo(name)


def _day(ts_utc: int, tz: str) -> date:
    return datetime.fromtimestamp(ts_utc // 1000, _zone(tz)).date()


def new_country_notices(
    records: Iterable[RuleRecord], country_of: Mapping[int, str], tz: str
) -> list[NewCountry]:
    """Notices in (ts_utc, id) order. Failed logins and unknown places are ignored."""
    seen: dict[str, set[str]] = {}
    count: dict[str, int] = {}
    days: dict[str, set[date]] = {}
    out: list[NewCountry] = []
    for r in sorted(records, key=lambda r: (r.ts_utc, r.id)):
        if not r.success or r.place_id is None or r.place_id not in country_of:
            continue
        country = country_of[r.place_id]
        countries = seen.setdefault(r.user_key, set())
        n = count.get(r.user_key, 0)
        d = days.setdefault(r.user_key, set())
        if country not in countries and n >= MIN_LOGINS and len(d) >= MIN_DAYS:
            out.append(NewCountry(r.user_key, r.id, r.ts_utc, r.place_id, country, n, len(d)))
        countries.add(country)
        count[r.user_key] = n + 1
        d.add(_day(r.ts_utc, tz))
    return out


def notice_text(*, user_name: str, country: str, city: str, earlier: int, caught: bool) -> str:
    """The plain sentence shown for a notice. Never says hacked, attack, AI or score."""
    caught_words = "Also in a required alert." if caught else "No required rule caught this."
    return (
        f"{user_name}: first successful login from {country} ({city}). "
        f"{earlier} earlier logins, none from there. {caught_words} "
        f"Ask {user_name} if it was them."
    )
