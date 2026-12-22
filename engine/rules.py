"""The three required rules (Phase 2). Pure: records in, groups out.

Rules always look at ALL of a user's records, on both sides of any new record's time, so a
late record can complete or join an alert. Every bound is inclusive and in milliseconds.
"""

from __future__ import annotations

import math
from bisect import bisect_left
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from zoneinfo import ZoneInfo

from engine.alerts import Rule

RULE_VERSION = "rules-1"

BURST_WINDOW_MS = 600_000  # a window of 10 minutes...
BURST_MIN_FAILURES = 5  # ...holding at least 5 failed logins of one user
BURST_JOIN_MS = 600_000  # qualifying neighbours at most 10 minutes apart are one burst
TWO_CITY_MIN_KM = 200.0  # known places at least this far apart...
TWO_CITY_WINDOW_MS = 3_600_000  # ...at most one hour apart
TWO_CITY_JOIN_MS = 3_600_000  # qualifying neighbours at most an hour apart are one alert
EARTH_RADIUS_KM = 6371.0
NIGHT_FROM_MS = 3_600_000  # 01:00:00.000 company time
NIGHT_TO_MS = 14_400_000  # 04:00:00.000 company time
# Two records of one user more than this apart, with no record of that user between them, can
# never share a group: every window and join limit above is at most this long.
ISLAND_GAP_MS = max(BURST_WINDOW_MS, BURST_JOIN_MS, TWO_CITY_WINDOW_MS, TWO_CITY_JOIN_MS)


def params(rule: Rule) -> dict[str, int | float | str]:
    """The limits stored with every alert."""
    common: dict[str, int | float | str] = {"rule_version": RULE_VERSION}
    if rule is Rule.BURST:
        return {
            **common,
            "window_ms": BURST_WINDOW_MS,
            "min_failures": BURST_MIN_FAILURES,
            "join_ms": BURST_JOIN_MS,
        }
    if rule is Rule.TWO_CITY:
        return {
            **common,
            "min_km": TWO_CITY_MIN_KM,
            "window_ms": TWO_CITY_WINDOW_MS,
            "join_ms": TWO_CITY_JOIN_MS,
            "earth_radius_km": EARTH_RADIUS_KM,
        }
    return {**common, "from_ms_of_day": NIGHT_FROM_MS, "to_ms_of_day": NIGHT_TO_MS}


@dataclass(frozen=True, slots=True)
class RuleRecord:
    id: int
    user_key: str
    ts_utc: int
    place_id: int | None
    success: bool
    city_raw: str


@dataclass(frozen=True, slots=True)
class PlacePoint:
    id: int
    city: str
    lat: float
    lon: float


@dataclass(frozen=True, slots=True)
class Group:
    rule: Rule
    user_key: str
    pair: tuple[int, int] | None  # TWO_CITY: the two place ids, smaller first
    record_ids: tuple[int, ...]  # in time order (ts_utc, id)


@dataclass(frozen=True, slots=True)
class Evaluation:
    groups: tuple[Group, ...]
    unchecked: tuple[int, ...]  # records with an unknown city: distance not checked


def km(a: PlacePoint, b: PlacePoint) -> float:
    """Great-circle distance (haversine)."""
    p1, p2 = math.radians(a.lat), math.radians(b.lat)
    dp, dl = p2 - p1, math.radians(b.lon - a.lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(h))


@lru_cache(maxsize=16)
def _zone(name: str) -> ZoneInfo:
    return ZoneInfo(name)


def ms_of_day(ts_utc: int, tz: str) -> int:
    local = datetime.fromtimestamp(ts_utc // 1000, _zone(tz))
    return (local.hour * 3600 + local.minute * 60 + local.second) * 1000 + ts_utc % 1000


def _key(r: RuleRecord) -> tuple[int, int]:
    return (r.ts_utc, r.id)


def _join(ordered: Sequence[RuleRecord], gap_ms: int) -> list[tuple[int, ...]]:
    groups: list[list[RuleRecord]] = []
    for r in ordered:
        if groups and r.ts_utc - groups[-1][-1].ts_utc <= gap_ms:
            groups[-1].append(r)
        else:
            groups.append([r])
    return [tuple(r.id for r in g) for g in groups]


def _night(recs: Sequence[RuleRecord], tz: str) -> list[Group]:
    out = []
    for r in recs:
        if r.success:
            t = ms_of_day(r.ts_utc, tz)
            if NIGHT_FROM_MS <= t <= NIGHT_TO_MS:
                out.append(Group(Rule.NIGHT, r.user_key, None, (r.id,)))
    return out


def _burst(user: str, recs: Sequence[RuleRecord]) -> list[Group]:
    fails = [r for r in recs if not r.success]  # already in time order
    n = len(fails)
    cover = [0] * (n + 1)  # difference array: windows that qualify, by index range
    j = 0
    for i in range(n):
        j = max(j, i)
        while j + 1 < n and fails[j + 1].ts_utc - fails[i].ts_utc <= BURST_WINDOW_MS:
            j += 1
        if j - i + 1 >= BURST_MIN_FAILURES:
            cover[i] += 1
            cover[j + 1] -= 1
    qualifying, running = [], 0
    for i in range(n):
        running += cover[i]
        if running > 0:
            qualifying.append(fails[i])
    return [Group(Rule.BURST, user, None, ids) for ids in _join(qualifying, BURST_JOIN_MS)]


def _two_city(
    user: str, recs: Sequence[RuleRecord], places: Mapping[int, PlacePoint]
) -> list[Group]:
    """For each record and each other known place at least TWO_CITY_MIN_KM away, one binary
    search says whether that place has a record within TWO_CITY_WINDOW_MS (either side).
    O(n x places x log n); the qualifying records are the same as comparing every pair."""
    known = [r for r in recs if r.place_id is not None]  # time order
    times: dict[int, list[int]] = defaultdict(list)
    for r in known:
        assert r.place_id is not None  # noqa: S101 - filtered above
        times[r.place_id].append(r.ts_utc)
    far: dict[int, list[int]] = {
        p: [q for q in sorted(times) if q != p and km(places[p], places[q]) >= TWO_CITY_MIN_KM]
        for p in times
    }
    by_pair: dict[tuple[int, int], list[RuleRecord]] = defaultdict(list)
    for r in known:
        p = r.place_id
        assert p is not None  # noqa: S101 - filtered above
        for q in far[p]:
            ts = times[q]
            i = bisect_left(ts, r.ts_utc - TWO_CITY_WINDOW_MS)
            if i < len(ts) and ts[i] <= r.ts_utc + TWO_CITY_WINDOW_MS:
                by_pair[(p, q) if p < q else (q, p)].append(r)  # stays in time order
    out: list[Group] = []
    for pair in sorted(by_pair):
        out.extend(
            Group(Rule.TWO_CITY, user, pair, ids) for ids in _join(by_pair[pair], TWO_CITY_JOIN_MS)
        )
    return out


def islands(records: Iterable[RuleRecord]) -> list[list[RuleRecord]]:
    """Split one user's records, in time order, wherever two neighbours are more than
    ISLAND_GAP_MS apart. Evaluating each island alone gives the same groups as the whole."""
    out: list[list[RuleRecord]] = []
    for r in sorted(records, key=_key):
        if out and r.ts_utc - out[-1][-1].ts_utc <= ISLAND_GAP_MS:
            out[-1].append(r)
        else:
            out.append([r])
    return out


def evaluate(
    records: Iterable[RuleRecord], places: Mapping[int, PlacePoint], tz: str
) -> Evaluation:
    by_user: dict[str, list[RuleRecord]] = defaultdict(list)
    unchecked = []
    for r in records:
        by_user[r.user_key].append(r)
        if r.place_id is None:
            unchecked.append(r.id)
    groups: list[Group] = []
    for user in sorted(by_user):
        recs = sorted(by_user[user], key=_key)
        groups += _night(recs, tz)
        groups += _burst(user, recs)
        groups += _two_city(user, recs, places)
    return Evaluation(tuple(groups), tuple(sorted(unchecked)))


# ---- reasons, always built from the records currently in a group -----------------------------
def _minutes(span_ms: int) -> str:
    m = max(1, math.ceil(span_ms / 60_000))
    return f"{m} minute" if m == 1 else f"{m} minutes"


def _city(r: RuleRecord, places: Mapping[int, PlacePoint]) -> str:
    return places[r.place_id].city if r.place_id is not None else r.city_raw


def _names(items: Iterable[str]) -> str:
    seen = list(dict.fromkeys(items))
    return seen[0] if len(seen) == 1 else ", ".join(seen[:-1]) + " and " + seen[-1]


def describe(
    rule: Rule,
    records: Sequence[RuleRecord],
    places: Mapping[int, PlacePoint],
    tz: str,
    pair: tuple[int, int] | None = None,
) -> str:
    recs = sorted(records, key=_key)
    span = recs[-1].ts_utc - recs[0].ts_utc
    if rule is Rule.BURST:
        return (
            f"{len(recs)} failed logins in {_minutes(span)} from "
            f"{_names(_city(r, places) for r in recs)}"
        )
    if rule is Rule.NIGHT:
        r = recs[0]
        local = datetime.fromtimestamp(r.ts_utc // 1000, _zone(tz))
        return f"Successful login at {local:%H:%M:%S} company time ({tz}) from {_city(r, places)}"
    assert pair is not None  # noqa: S101 - TWO_CITY always has a pair
    parts = []
    for pid in pair:
        here = [r for r in recs if r.place_id == pid]
        ok = sum(r.success for r in here)
        bad = len(here) - ok
        status = ", ".join(
            s for s in (f"{ok} succeeded" if ok else "", f"{bad} failed" if bad else "") if s
        )
        parts.append(f"{places[pid].city} ({status})")
    distance = km(places[pair[0]], places[pair[1]])
    return (
        f"Logins from {parts[0]} and {parts[1]}, {distance:,.0f} km apart, "
        f"{len(recs)} records within {_minutes(span)}"
    )
