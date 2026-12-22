"""Second, slow version of the rule-based order "order-1" (Phase 3, Part B). Written from the
definitions alone, BEFORE the engine version existed. It shares no code with `engine/` or
`server/`; it uses the slow checker's own distance and the place list it is given.

Facts for each alert of the current view (times in ms, bounds inclusive unless stated):

GUESSED   (BURST) a successful login by the same user from the same known city as a failure in
          the burst, from the 5th failure's time up to 60 minutes after the last failure.
TOO_FAST  (TWO_CITY) two successful logins of the alert, one in each city, at most 1 hour
          apart, needing MORE than 1,000 km/h. The gap used is at least 1 second.
TWO_RULES a record of this alert is also in an alert of another rule, or is the successful
          login that made a burst GUESSED.
REPEATS   how many alerts in the current view have the same user, rule and city pair.

Level     High = GUESSED or TOO_FAST. Medium = every other BURST or TWO_CITY, and NIGHT with
          TWO_RULES. Low = every other NIGHT.
Order     level; then REPEATS ascending (0 for NIGHT); then the last record's time, newest
          first; then rule, user_key, first time, id. REPEATS never changes the level.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from tests.reference.slow_rules import Rec, km_between

LEVELS = ("High", "Medium", "Low")


@dataclass(frozen=True)
class ViewAlert:
    id: int
    rule: str
    user_key: str
    pair: frozenset[int] | None
    record_ids: frozenset[int]


@dataclass(frozen=True)
class Placed:
    id: int
    level: str
    guessed_by: frozenset[int]  # the successful logins that make a BURST GUESSED
    too_fast_kmh: float | None  # the highest speed over 1,000 km/h, if any
    two_rules: bool
    repeats: int


def guessed_by(a: ViewAlert, events: Mapping[int, Rec]) -> frozenset[int]:
    if a.rule != "BURST":
        return frozenset()
    fails = sorted((events[i] for i in a.record_ids), key=lambda r: (r.ts_utc, r.id))
    fifth = fails[4].ts_utc
    last = fails[-1].ts_utc
    cities = {r.place_id for r in fails if r.place_id is not None}
    found = set()
    for e in events.values():
        if (
            e.user_key == a.user_key
            and e.success
            and e.place_id is not None
            and e.place_id in cities
            and fifth <= e.ts_utc <= last + 60 * 60 * 1000
        ):
            found.add(e.id)
    return frozenset(found)


def too_fast(
    a: ViewAlert, events: Mapping[int, Rec], places: Mapping[int, tuple[str, float, float]]
) -> float | None:
    if a.rule != "TWO_CITY" or a.pair is None:
        return None
    p, q = sorted(a.pair)
    distance = km_between(places[p][1:], places[q][1:])
    best = None
    for i in a.record_ids:
        for j in a.record_ids:
            x, y = events[i], events[j]
            if not (x.success and y.success and x.place_id == p and y.place_id == q):
                continue
            gap = abs(x.ts_utc - y.ts_utc)
            if gap > 60 * 60 * 1000:
                continue
            hours = max(gap, 1000) / (60 * 60 * 1000)
            speed = distance / hours
            if speed > 1000 and (best is None or speed > best):
                best = speed
    return best


def place_all(
    alerts: Sequence[ViewAlert],
    events: Mapping[int, Rec],
    places: Mapping[int, tuple[str, float, float]],
) -> list[Placed]:
    """Every alert with its facts and level, in the order "order-1" lists them."""
    guesses = {a.id: guessed_by(a, events) for a in alerts}
    all_guesses = set().union(*guesses.values()) if guesses else set()
    out = []
    for a in alerts:
        two_rules = False
        for b in alerts:
            if b.rule != a.rule and a.record_ids & b.record_ids:
                two_rules = True
        if a.record_ids & all_guesses:
            two_rules = True
        repeats = sum(
            1 for b in alerts if (b.user_key, b.rule, b.pair) == (a.user_key, a.rule, a.pair)
        )
        fast = too_fast(a, events, places)
        if guesses[a.id] or fast is not None:
            level = "High"
        elif a.rule in ("BURST", "TWO_CITY") or two_rules:
            level = "Medium"
        else:
            level = "Low"
        out.append(Placed(a.id, level, guesses[a.id], fast, two_rules, repeats))

    by_id = {a.id: a for a in alerts}

    def key(p: Placed) -> tuple[object, ...]:
        a = by_id[p.id]
        times = sorted(events[i].ts_utc for i in a.record_ids)
        return (
            LEVELS.index(p.level),
            0 if a.rule == "NIGHT" else p.repeats,
            -times[-1],
            a.rule,
            a.user_key,
            times[0],
            a.id,
        )

    return sorted(out, key=key)
