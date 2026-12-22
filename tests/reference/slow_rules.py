"""Second checker for the three rules (Phase 2, B1). Written from the definitions alone,
BEFORE the rule engine existed. Simple and slow on purpose. It shares no code with `engine/`
or `server/`; the only thing it shares is the place list (city, lat, lon) it is given.

Definitions (all times in milliseconds, all bounds inclusive):

NIGHT    every successful login whose company-local time of day is from 01:00:00.000 to
         04:00:00.000. One alert per login.
BURST    a failed login qualifies if it lies in any 10-minute window (600,000 ms) holding 5 or
         more failed logins by the same user, from any city. Sort a user's qualifying records;
         neighbours at most 10 minutes apart are one burst. Successes do not reset it.
TWO_CITY two records of the same user, at known different places at least 200 km apart (great
         circle, radius 6,371.0 km), at most 1 hour (3,600,000 ms) apart. Success or failure
         both count. Every record in the hour is compared. For each user and unordered pair of
         places, sort the qualifying records; neighbours at most 1 hour apart are one alert.
Unknown  a record with no known place cannot be distance-checked; it is counted.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class Rec:
    id: int
    user_key: str
    ts_utc: int
    place_id: int | None
    success: bool


@dataclass(frozen=True)
class Found:
    rule: str  # "NIGHT", "BURST" or "TWO_CITY"
    user_key: str
    pair: frozenset[int] | None  # the two place ids, TWO_CITY only
    record_ids: frozenset[int]


def km_between(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1 = math.radians(a[0]), math.radians(a[1])
    lat2, lon2 = math.radians(b[0]), math.radians(b[1])
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def local_ms_of_day(ts_utc: int, tz: str) -> int:
    whole = datetime.fromtimestamp(ts_utc // 1000, ZoneInfo(tz))
    return ((whole.hour * 60 + whole.minute) * 60 + whole.second) * 1000 + ts_utc % 1000


def chain(records: list[Rec], gap: int) -> list[frozenset[int]]:
    """Sort, then join neighbours at most `gap` ms apart."""
    ordered = sorted(records, key=lambda r: (r.ts_utc, r.id))
    groups: list[list[Rec]] = []
    for r in ordered:
        if groups and r.ts_utc - groups[-1][-1].ts_utc <= gap:
            groups[-1].append(r)
        else:
            groups.append([r])
    return [frozenset(r.id for r in g) for g in groups]


def night(records: Iterable[Rec], tz: str) -> list[Found]:
    out = []
    for r in records:
        if r.success and 3_600_000 <= local_ms_of_day(r.ts_utc, tz) <= 14_400_000:
            out.append(Found("NIGHT", r.user_key, None, frozenset([r.id])))
    return out


def burst(records: Iterable[Rec]) -> list[Found]:
    records = list(records)
    out = []
    users = sorted({r.user_key for r in records})
    for user in users:
        fails = [r for r in records if r.user_key == user and not r.success]
        qualifying = []
        for f in fails:
            ok = False
            for start in fails:  # any window can slide to begin at a failure inside it
                if start.ts_utc <= f.ts_utc <= start.ts_utc + 600_000:
                    inside = [
                        g for g in fails if start.ts_utc <= g.ts_utc <= start.ts_utc + 600_000
                    ]
                    if len(inside) >= 5:
                        ok = True
                        break
            if ok:
                qualifying.append(f)
        for ids in chain(qualifying, 600_000):
            out.append(Found("BURST", user, None, ids))
    return out


def two_city(records: Iterable[Rec], places: Mapping[int, tuple[str, float, float]]) -> list[Found]:
    records = list(records)
    out = []
    for user in sorted({r.user_key for r in records}):
        mine = [r for r in records if r.user_key == user and r.place_id is not None]
        by_pair: dict[frozenset[int], set[Rec]] = {}
        for a in mine:
            for b in mine:
                if a.id >= b.id or a.place_id == b.place_id:
                    continue
                pa, pb = places[a.place_id], places[b.place_id]  # type: ignore[index]
                if abs(a.ts_utc - b.ts_utc) > 3_600_000:
                    continue
                if km_between((pa[1], pa[2]), (pb[1], pb[2])) < 200.0:
                    continue
                pair = frozenset([a.place_id, b.place_id])  # type: ignore[list-item]
                by_pair.setdefault(pair, set()).update([a, b])
        for pair, recs in by_pair.items():
            for ids in chain(list(recs), 3_600_000):
                out.append(Found("TWO_CITY", user, pair, ids))
    return out


def unchecked(records: Iterable[Rec]) -> int:
    return sum(1 for r in records if r.place_id is None)


def all_rules(
    records: Iterable[Rec], places: Mapping[int, tuple[str, float, float]], tz: str
) -> set[Found]:
    records = list(records)
    return set(night(records, tz)) | set(burst(records)) | set(two_city(records, places))
