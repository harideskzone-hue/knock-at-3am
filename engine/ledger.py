"""Evidence ledger (Phase 5, blueprint section 10). Pure: records in, evidence per login out.

Each login is judged only on records before it, in (ts_utc, id) order. A person's profile is
the faded count (half-life 45 days) of their clean successful logins by city, country and hour,
backed by the company's counts so nothing is ever zero. A stranger is 30% "near the company"
and 70% "any city on the map". Evidence is in bits: log2(stranger / person); positive bits are
reasons to look, negative bits reasons to relax.

Points are a ranking scale, not a likelihood: limited bits times a fitted non-negative weight
times a history factor, in whole hundredths, so the rows shown always add up exactly.

Poisoning guard (phase 5 part): a successful login from a country this person has never had a
successful login from is held and teaches nothing; only the owner can release it (Phase 7).
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from zoneinfo import ZoneInfo

from engine.rules import PlacePoint, RuleRecord, km

LEDGER_VERSION = "ledger-1"
HALF_LIFE_MS = 45 * 86_400_000
K = 4.0
NEAR_SHARE = 0.3  # stranger: share that appears near the company
OTHER = -1  # the one entry for unknown places (its own country too)
LIMIT_LOW, LIMIT_HIGH = -6.0, 8.0
LEARNING_LOGINS = 10  # fewer earlier successful logins than this: "still learning"
FAST_KMH = 1000.0
FAIL_WINDOW_MS = 10 * 60_000


class LedgerError(ArithmeticError):
    """A number that is not finite: the learned part stops; the rules continue."""


@dataclass(frozen=True, slots=True)
class Weights:
    place: float
    time: float
    speed: float
    failures: float

    def __post_init__(self) -> None:
        for v in (self.place, self.time, self.speed, self.failures):
            if not (math.isfinite(v) and v >= 0):
                raise LedgerError(f"weights must be finite and not negative: {self}")


@dataclass(frozen=True, slots=True)
class Evidence:
    event_id: int
    place_bits: float
    time_bits: float
    too_fast: bool
    failures_before: int  # failed logins by this person in the 10 minutes before
    earlier_logins: int  # earlier successful logins (not faded)
    held: bool  # a successful login from a new country: teaches nothing

    @property
    def learning(self) -> bool:
        return self.earlier_logins < LEARNING_LOGINS

    @property
    def history_factor(self) -> float:
        return min(1.0, self.earlier_logins / LEARNING_LOGINS)


@dataclass(frozen=True, slots=True)
class Row:
    kind: str  # place, time, speed, failures, floor
    words: str
    hundredths: int


@dataclass(frozen=True, slots=True)
class Points:
    rows: tuple[Row, ...]

    @property
    def total(self) -> int:
        return sum(r.hundredths for r in self.rows)


def _limit(bits: float) -> float:
    return max(LIMIT_LOW, min(LIMIT_HIGH, bits))


def points(e: Evidence, w: Weights) -> Points:
    """The rows for one login; they add up exactly (whole hundredths), floor at zero shown."""
    hf = e.history_factor
    place = round(100 * w.place * _limit(e.place_bits) * hf)
    time = round(100 * w.time * _limit(e.time_bits) * hf)
    fast = "faster than 1,000 km/h from the login before" if e.too_fast else "speed usual"
    if e.too_fast and w.speed == 0:
        fast += " (weight 0: the fitted weights give speed no points)"
    rows = [
        Row("place", f"place {e.place_bits:+.2f} bits", place),
        Row("time", f"hour {e.time_bits:+.2f} bits", time),
        Row("speed", fast, round(100 * w.speed) if e.too_fast else 0),
        Row("failures", f"{e.failures_before} failed logins in the 10 minutes before",
            round(100 * w.failures * min(e.failures_before, 10) / 10)),
    ]  # fmt: skip
    total = sum(r.hundredths for r in rows)
    if total < 0:
        rows.append(Row("floor", "raised to zero: points never go below zero", -total))
    return Points(tuple(rows))


@lru_cache(maxsize=8)
def _zone(tz: str) -> ZoneInfo:
    return ZoneInfo(tz)


class _Counts:
    """Faded counts: each add is scaled by 2^(t/half-life) from a fixed start, read back at t."""

    def __init__(self, t0: int) -> None:
        self.t0 = t0
        self.v: dict[object, float] = defaultdict(float)

    def _scale(self, t: int) -> float:
        return float(2.0 ** ((t - self.t0) / HALF_LIFE_MS))

    def add(self, key: object, t: int) -> None:
        self.v[key] += self._scale(t)

    def get(self, key: object, t: int) -> float:
        return self.v.get(key, 0.0) / self._scale(t)


class Profile:
    """Faded counts for every person and the company, and the probabilities of section 10.
    Every probability is above zero, and each set (cities, hours) sums to 1."""

    def __init__(self, places: Mapping[int, PlacePoint], country_of: Mapping[int, str],
                 t0: int) -> None:  # fmt: skip
        self.cities = [*places, OTHER]
        self.country = {c: country_of.get(c, "(other)") for c in places} | {OTHER: "(other)"}
        self.countries = sorted(set(self.country.values()))
        self.cities_in: dict[str, int] = defaultdict(int)
        for c in self.cities:
            self.cities_in[self.country[c]] += 1
        self.company, self.person = _Counts(t0), _Counts(t0)

    def place_of(self, place_id: int | None) -> int:
        return place_id if place_id is not None and place_id in self.country else OTHER

    def _m(self, c: int, t: int) -> tuple[float, float]:
        g = self.country[c]
        big_m = self.company.get("all", t)
        m_g = (self.company.get(("g", g), t) + 10 / len(self.countries)) / (big_m + 10)
        m_cg = (self.company.get(("c", c), t) + 3 / self.cities_in[g]) / (
            self.company.get(("g", g), t) + 3
        )
        return m_g, m_cg

    def p_place(self, u: str, c: int, t: int) -> float:
        g = self.country[c]
        m_g, m_cg = self._m(c, t)
        n_u = self.person.get((u, "all"), t)
        n_ug = self.person.get((u, "g", g), t)
        p_g = (n_ug + K * m_g) / (n_u + K)
        return p_g * (self.person.get((u, "c", c), t) + K * m_cg) / (n_ug + K)

    def q_place(self, c: int, t: int) -> float:
        m_g, m_cg = self._m(c, t)
        return NEAR_SHARE * m_g * m_cg + (1 - NEAR_SHARE) / len(self.cities)

    def p_hour(self, u: str, h: int, t: int) -> float:
        m_h = (self.company.get(("h", h), t) + 1) / (self.company.get("all", t) + 24)
        smooth = sum(share * self.person.get((u, "h", (h + d) % 24), t)
                     for d, share in ((0, 0.5), (-1, 0.25), (1, 0.25)))  # fmt: skip
        return (smooth + K * m_h) / (self.person.get((u, "all"), t) + K)

    def learn(self, u: str, c: int, h: int, t: int, company: bool = True) -> None:
        g = self.country[c]
        for k in ((u, "all"), (u, "g", g), (u, "c", c), (u, "h", h)):
            self.person.add(k, t)
        if company:
            for k2 in ("all", ("g", g), ("c", c), ("h", h)):
                self.company.add(k2, t)


def evidence(
    records: Iterable[RuleRecord],
    places: Mapping[int, PlacePoint],
    country_of: Mapping[int, str],
    tz: str,
    released: frozenset[int] = frozenset(),
) -> dict[int, Evidence]:
    """released: ids of logins the owner said "it was them" about (in a reviewed case). A
    successful login from a new country teaches nothing unless its id is released (K-9); the
    ids are records of one person, so trust never reaches anyone else."""
    recs = sorted(records, key=lambda r: (r.ts_utc, r.id))
    if not recs:
        return {}
    prof = Profile(places, country_of, recs[0].ts_utc)
    seen_countries: dict[str, set[str]] = defaultdict(set)
    earlier: dict[str, int] = defaultdict(int)
    last: dict[str, RuleRecord] = {}
    fails: dict[str, list[int]] = defaultdict(list)
    out: dict[int, Evidence] = {}
    for r in recs:
        u, t = r.user_key, r.ts_utc
        c = prof.place_of(r.place_id)
        g = prof.country[c]
        h = datetime.fromtimestamp(t // 1000, _zone(tz)).hour
        place_bits = math.log2(prof.q_place(c, t) / prof.p_place(u, c, t))
        time_bits = math.log2((1 / 24) / prof.p_hour(u, h, t))
        if not (math.isfinite(place_bits) and math.isfinite(time_bits)):
            raise LedgerError(f"evidence for record {r.id} is not finite")
        prev = last.get(u)
        fast = False
        if (
            prev is not None
            and prev.place_id in places
            and r.place_id in places
            and prev.place_id != r.place_id
        ):
            hours = max((t - prev.ts_utc) / 3_600_000, 1 / 3600)
            fast = km(places[prev.place_id], places[r.place_id]) / hours > FAST_KMH  # type: ignore[index]
        recent = [x for x in fails[u] if t - x <= FAIL_WINDOW_MS]
        held = bool(
            r.success and earlier[u] > 0 and g not in seen_countries[u] and r.id not in released
        )
        out[r.id] = Evidence(r.id, place_bits, time_bits, fast, len(recent), earlier[u], held)
        # learn after judging: only clean successful logins teach
        if r.success and not held:
            # a login released by its owner teaches that person only, never the company (K-9)
            freed = r.id in released and earlier[u] > 0 and g not in seen_countries[u]
            prof.learn(u, c, h, t, company=not freed)
            seen_countries[u].add(g)
        if r.success:
            earlier[u] += 1
        else:
            fails[u] = [*recent, t]
        last[u] = r
    return out


def alert_points(
    record_ids: Iterable[int], ev: Mapping[int, Evidence], w: Weights
) -> tuple[int, int]:
    """An alert's score: its strongest login's points; and that login's id."""
    best, best_id = -1, -1
    for rid in record_ids:
        p = points(ev[rid], w).total
        if p > best:
            best, best_id = p, rid
    return best, best_id
