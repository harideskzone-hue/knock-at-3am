"""Rule-based order "order-1" (Phase 3, Part B). Temporary: Phase 5 replaces it.

Pure. Computed when alerts are read, never stored in the alert row, and it can never hide an
alert: every alert given comes back, with a level, its facts and plain reasons.

Facts (times in ms, bounds inclusive unless stated):
GUESSED   (BURST) a successful login by the same user from the same known city as a failure in
          the burst, from the 5th failure's time up to 60 minutes after the last failure.
TOO_FAST  (TWO_CITY) two successful logins of the alert, one in each city, at most 1 hour
          apart, needing MORE than 1,000 km/h. The gap used is at least 1 second.
TWO_RULES a record of this alert is also in an alert of another rule, or is the successful
          login that made a burst GUESSED.
REPEATS   how many alerts in the current view have the same user, rule and city pair.
Level     High = GUESSED or TOO_FAST. Medium = every other BURST or TWO_CITY, and NIGHT with
          TWO_RULES. Low = every other NIGHT. REPEATS never changes the level.
Order     level; REPEATS ascending (0 for NIGHT); last record's time, newest first; then rule,
          user_key, first time, id.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from engine.alerts import Rule
from engine.rules import PlacePoint, RuleRecord, km

ORDER_VERSION = "order-1"
ORDER_NOTE = "Ordered by fixed, visible rules."

GUESS_FROM_FAILURE = 5  # from the 5th failure's time...
GUESS_AFTER_MS = 3_600_000  # ...up to 60 minutes after the last failure
FAST_WITHIN_MS = 3_600_000  # two successful logins at most an hour apart...
FAST_KMH = 1_000.0  # ...needing more than this speed
MIN_GAP_MS = 1_000  # the gap used is at least one second

Level = Literal["High", "Medium", "Low"]
LEVELS: tuple[Level, ...] = ("High", "Medium", "Low")


@dataclass(frozen=True, slots=True)
class OrderInput:
    id: int
    rule: Rule
    user_key: str
    user_name: str
    pair: tuple[int, int] | None
    records: tuple[RuleRecord, ...]  # time order (ts_utc, id)
    # BURST only: the user's successful logins from the first failure to 60 minutes after the
    # last (a superset is fine; the window and city are checked here).
    nearby_successes: tuple[RuleRecord, ...] = ()


SortKey = tuple[int, int, int, str, str, int, int]


@dataclass(frozen=True, slots=True)
class Assessed:
    """One alert's facts, level and reasons, before it is given a position."""

    id: int
    level: Level
    guessed_by: tuple[int, ...]
    too_fast_kmh: float | None
    two_rules: bool
    repeats: int
    reasons: tuple[str, ...]
    key: SortKey  # sorting by this gives order-1


@dataclass(frozen=True, slots=True)
class Placed:
    id: int
    position: int  # 1 = read first
    level: Level
    guessed_by: tuple[int, ...]
    too_fast_kmh: float | None
    two_rules: bool
    repeats: int
    reasons: tuple[str, ...]


_Row = tuple[OrderInput, Level, list[RuleRecord], float | None, bool, int, tuple[str, ...]]


def _guessed(a: OrderInput) -> list[RuleRecord]:
    if a.rule is not Rule.BURST or len(a.records) < GUESS_FROM_FAILURE:
        return []
    start = a.records[GUESS_FROM_FAILURE - 1].ts_utc
    end = a.records[-1].ts_utc + GUESS_AFTER_MS
    cities = {r.place_id for r in a.records if r.place_id is not None}
    return [
        s
        for s in a.nearby_successes
        if s.success
        and s.user_key == a.user_key
        and s.place_id is not None
        and s.place_id in cities
        and start <= s.ts_utc <= end
    ]


def _too_fast(a: OrderInput, places: Mapping[int, PlacePoint]) -> float | None:
    if a.rule is not Rule.TWO_CITY or a.pair is None:
        return None
    p, q = a.pair
    distance = km(places[p], places[q])
    at_p = sorted(r.ts_utc for r in a.records if r.success and r.place_id == p)
    at_q = sorted(r.ts_utc for r in a.records if r.success and r.place_id == q)
    if not at_p or not at_q:
        return None
    # The fastest pair is the closest pair: one walk over the two sorted lists finds it.
    i = j = 0
    gap = abs(at_p[0] - at_q[0])
    while i < len(at_p) and j < len(at_q):
        gap = min(gap, abs(at_p[i] - at_q[j]))
        if at_p[i] < at_q[j]:
            i += 1
        else:
            j += 1
    if gap > FAST_WITHIN_MS:
        return None
    speed = distance / (max(gap, MIN_GAP_MS) / 3_600_000)
    return speed if speed > FAST_KMH else None


def _clock(ts: int, tz: str) -> str:
    return f"{datetime.fromtimestamp(ts // 1000, ZoneInfo(tz)):%d %b %H:%M}"


def assess(
    alerts: Sequence[OrderInput], places: Mapping[int, PlacePoint], tz: str
) -> list[Assessed]:
    """Facts, level, reasons and sort key for every alert given. Every fact depends only on
    alerts and records of the same user, so users may be assessed separately and merged."""
    guesses = {a.id: _guessed(a) for a in alerts}
    guess_ids = {s.id for g in guesses.values() for s in g}
    rules_of: dict[int, set[Rule]] = defaultdict(set)
    for a in alerts:
        for r in a.records:
            rules_of[r.id].add(a.rule)
    repeats = Counter((a.user_key, a.rule, a.pair) for a in alerts)

    rows: list[_Row] = []
    for a in alerts:
        others = sorted({x.value for r in a.records for x in rules_of[r.id]} - {a.rule.value})
        made_guess = [r for r in a.records if r.id in guess_ids]
        two_rules = bool(others or made_guess)
        guessed = guesses[a.id]
        fast = _too_fast(a, places)
        n = repeats[(a.user_key, a.rule, a.pair)]
        level: Level
        if guessed or fast is not None:
            level = "High"
        elif a.rule in (Rule.BURST, Rule.TWO_CITY) or two_rules:
            level = "Medium"
        else:
            level = "Low"
        reasons: list[str] = []
        if guessed:
            first = guessed[0]
            city = places[first.place_id].city if first.place_id is not None else first.city_raw
            reasons.append(
                "A login from the same city succeeded after the failures "
                f"({city}, {_clock(first.ts_utc, tz)} company time): the password may have "
                "been guessed"
            )
        if fast is not None:
            reasons.append(f"Would need {fast:,.0f} km/h to make both successful logins in person")
        if others:
            reasons.append("Also part of " + " and ".join(f"a {o} alert" for o in others))
        if made_guess:
            reasons.append("This successful login came after a burst of failed logins")
        if not reasons:
            reasons.append(_plain(a.rule))
        if n > 1:
            reasons.append(f"{n} alerts like this for {a.user_name}")
        rows.append((a, level, guessed, fast, two_rules, n, tuple(reasons)))

    return [
        Assessed(
            id=a.id,
            level=level,
            guessed_by=tuple(g.id for g in guessed),
            too_fast_kmh=fast,
            two_rules=two_rules,
            repeats=n,
            reasons=reasons,
            key=(
                LEVELS.index(level),
                0 if a.rule is Rule.NIGHT else n,
                -a.records[-1].ts_utc,
                a.rule.value,
                a.user_key,
                a.records[0].ts_utc,
                a.id,
            ),
        )
        for a, level, guessed, fast, two_rules, n, reasons in rows
    ]


def place_alerts(
    alerts: Sequence[OrderInput], places: Mapping[int, PlacePoint], tz: str
) -> list[Placed]:
    """Every alert, worst first, with level, facts and reasons. Nothing is ever left out."""
    return positions(assess(alerts, places, tz))


def positions(assessed: Sequence[Assessed]) -> list[Placed]:
    """Sort by order-1 and number from 1. Every alert given comes back."""
    return [
        Placed(
            id=a.id,
            position=i,
            level=a.level,
            guessed_by=a.guessed_by,
            too_fast_kmh=a.too_fast_kmh,
            two_rules=a.two_rules,
            repeats=a.repeats,
            reasons=a.reasons,
        )
        for i, a in enumerate(sorted(assessed, key=lambda x: x.key), start=1)
    ]


def _plain(rule: Rule) -> str:
    if rule is Rule.BURST:
        return "No successful login from the same city followed the failures"
    if rule is Rule.TWO_CITY:
        return "No two successful logins here would need more than 1,000 km/h"
    return "A successful night login, not part of any other alert"
