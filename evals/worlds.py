"""Made-up companies for the evaluation lab (Phase 4, blueprint section 11). Two worlds:

- World A: the first generator, used for tuning. Office hours in the person's city; honest
  trips abroad, VPN use, night work and forgotten passwords; five attack families.
- World B: a second generator with different behaviour: shift workers, more travel and VPN
  noise, and attack families that World A does not have.

Each company has four weeks starting Monday 2 Nov 2026 (company time Asia/Kolkata). Week 1 is a
warm-up with no attacks; attacks are planted in weeks 2 to 4. Labels are kept apart from the
records: a `Record` has no label field, and only `evals.score` reads `Company.attacks`.
"""

from __future__ import annotations

import csv
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parents[1]
TZ = "Asia/Kolkata"
ZONE = ZoneInfo(TZ)
START = datetime(2026, 11, 2, tzinfo=ZONE)  # a Monday
WEEKS = 4
MIN = 60_000


@dataclass(frozen=True, slots=True)
class Record:
    id: int
    user: str
    ts_utc: int
    place_id: int | None
    success: bool


@dataclass(frozen=True, slots=True)
class Attack:
    id: int
    family: str
    users: tuple[str, ...]
    record_ids: tuple[int, ...]
    week: int  # 2 to 4


@dataclass
class Company:
    name: str
    records: list[Record] = field(default_factory=list)
    attacks: list[Attack] = field(default_factory=list)  # labels: never given to a system
    harmless: dict[str, int] = field(default_factory=dict)  # how many of each kind were planted


def places() -> dict[int, tuple[str, str, float, float]]:
    with (REPO / "data_seed" / "places.csv").open(newline="", encoding="utf-8") as fh:
        return {
            i: (r["city"], r["country"], float(r["lat"]), float(r["lon"]))
            for i, r in enumerate(csv.DictReader(fh), start=1)
        }


PLACES = places()
ID = {v[0]: k for k, v in PLACES.items()}
INDIA = [k for k, v in PLACES.items() if v[1] == "India"]
ABROAD = [k for k, v in PLACES.items() if v[1] != "India"]
NEAR = [ID[c] for c in ("Colombo", "Dhaka", "Kathmandu", "Dubai", "Muscat") if c in ID]
VPN = [ID[c] for c in ("Frankfurt", "Amsterdam", "Singapore", "London") if c in ID]


class _Builder:
    def __init__(self, name: str, rng: random.Random) -> None:
        self.c = Company(name)
        self.rng = rng
        self.next_id = 1

    def add(self, user: str, when: datetime, place: int | None, ok: bool) -> int:
        rid = self.next_id
        self.next_id += 1
        self.c.records.append(Record(rid, user, int(when.timestamp() * 1000), place, ok))
        return rid

    def harmless(self, kind: str) -> None:
        self.c.harmless[kind] = self.c.harmless.get(kind, 0) + 1

    def attack(self, family: str, users: tuple[str, ...], ids: list[int], week: int) -> None:
        self.c.attacks.append(Attack(len(self.c.attacks) + 1, family, users, tuple(ids), week))


def _day(week: int, weekday: int) -> datetime:
    return START + timedelta(days=7 * (week - 1) + weekday)


def _at(day: datetime, hour: float) -> datetime:
    return day + timedelta(minutes=int(hour * 60))


def _office(b: _Builder, user: str, home: int, hours: tuple[float, float], days: int = 5) -> None:
    rng = b.rng
    for week in range(1, WEEKS + 1):
        for wd in range(days):
            day = _day(week, wd)
            for _ in range(rng.randint(1, 3)):
                when = _at(day, rng.uniform(*hours))
                if rng.random() < 0.08:  # a typo, then the right password
                    b.add(user, when, home, False)
                    when += timedelta(seconds=rng.randint(10, 50))
                b.add(user, when, home, True)


# ---- World A ------------------------------------------------------------------------------
def world_a(seed: int, n_companies: int) -> list[Company]:
    rng = random.Random(seed)
    return [_company_a(f"A{seed}-{i}", random.Random(rng.random())) for i in range(n_companies)]


def _company_a(name: str, rng: random.Random) -> Company:
    b = _Builder(name, rng)
    people = [f"p{i}" for i in range(rng.randint(10, 16))]
    home = {p: rng.choice(INDIA) for p in people}
    for p in people:
        _office(b, p, home[p], (9.0, 19.0))
        r = rng.random()
        if r < 0.12:  # honest trip abroad: a long gap, then a few days there
            week, wd = rng.randint(1, 4), rng.randint(0, 2)
            city = rng.choice(ABROAD)
            for k in range(rng.randint(2, 4)):
                b.add(p, _at(_day(week, wd + k), rng.uniform(15, 20) if k == 0 else 11), city,
                      True)  # fmt: skip
            b.harmless("trip abroad")
        elif r < 0.20:  # VPN: a far city minutes after a home login
            for _ in range(rng.randint(1, 3)):
                day = _day(rng.randint(1, 4), rng.randint(0, 4))
                when = _at(day, rng.uniform(10, 17))
                b.add(p, when, home[p], True)
                b.add(p, when + timedelta(minutes=rng.randint(5, 30)), rng.choice(VPN), True)
                b.harmless("VPN")
        elif r < 0.28:  # night work
            for _ in range(rng.randint(2, 5)):
                b.add(p, _at(_day(rng.randint(1, 4), rng.randint(0, 4)), rng.uniform(1, 3.9)),
                      home[p], True)  # fmt: skip
                b.harmless("night work")
        elif r < 0.38:  # forgotten password
            when = _at(_day(rng.randint(1, 4), rng.randint(0, 4)), rng.uniform(9, 18))
            for k in range(rng.randint(5, 8)):
                b.add(p, when + timedelta(seconds=35 * k), home[p], False)
            b.add(p, when + timedelta(minutes=5), home[p], True)
            b.harmless("forgotten password")
    families = ["takeover", "slow thief", "night thief own city", "spray", "copycat"]
    victims = rng.sample(people, k=min(len(people), 6))
    for i in range(3):
        _attack_a(b, rng.choice(families), victims[i], victims, home, rng.randint(2, 4))
    return b.c


def _attack_a(b: _Builder, family: str, p: str, victims: list[str], home: dict[str, int],
              week: int) -> None:  # fmt: skip
    rng = b.rng
    day = _day(week, rng.randint(0, 4))
    base = _at(day, rng.uniform(10, 16))
    city = rng.choice(ABROAD)
    ids: list[int] = []
    users: tuple[str, ...] = (p,)
    if family == "takeover":
        b.add(p, base, home[p], True)
        t = base + timedelta(minutes=rng.randint(5, 40))
        for k in range(rng.randint(6, 10)):
            ids.append(b.add(p, t + timedelta(minutes=k), city, False))
        ids.append(b.add(p, t + timedelta(minutes=11), city, True))
    elif family == "slow thief":
        b.add(p, base, home[p], True)
        ids.append(b.add(p, base + timedelta(hours=rng.uniform(2, 5)), city, True))
    elif family == "night thief own city":
        ids.append(b.add(p, _at(day, rng.uniform(1.5, 3.5)), home[p], True))
    elif family == "spray":
        users = tuple(victims[:5])
        for u in users:
            for k in range(3):
                ids.append(b.add(u, base + timedelta(minutes=rng.randint(0, 50), seconds=k),
                                 city, False))  # fmt: skip
    else:  # copycat: the person's city and hours
        ids.append(b.add(p, _at(day, rng.uniform(10, 17)), home[p], True))
    b.attack(family, users, ids, week)


# ---- World B ------------------------------------------------------------------------------
def world_b(seed: int, n_companies: int) -> list[Company]:
    rng = random.Random(seed)
    return [_company_b(f"B{seed}-{i}", random.Random(rng.random())) for i in range(n_companies)]


def _company_b(name: str, rng: random.Random) -> Company:
    b = _Builder(name, rng)
    people = [f"w{i}" for i in range(rng.randint(8, 20))]
    home = {p: rng.choice(INDIA) for p in people}
    for p in people:
        if rng.random() < 0.3:  # night shift, six days a week
            _office(b, p, home[p], (22.0, 29.5), days=6)
            b.harmless("night shift")
        else:
            _office(b, p, home[p], (8.0, 21.0))
        if rng.random() < 0.3:
            week = rng.randint(1, 4)
            city = rng.choice(ABROAD + NEAR)
            for k in range(rng.randint(1, 5)):
                b.add(p, _at(_day(week, k), rng.uniform(9, 21)), city, True)
            b.harmless("trip abroad")
        if rng.random() < 0.2:
            for _ in range(rng.randint(2, 6)):
                when = _at(_day(rng.randint(1, 4), rng.randint(0, 4)), rng.uniform(8, 20))
                b.add(p, when, rng.choice(VPN + NEAR), True)
                b.add(p, when + timedelta(minutes=rng.randint(1, 50)), home[p], True)
                b.harmless("VPN")
        if rng.random() < 0.15:
            when = _at(_day(rng.randint(1, 4), rng.randint(0, 4)), rng.uniform(8, 20))
            for k in range(rng.randint(3, 9)):
                b.add(p, when + timedelta(seconds=50 * k), home[p], False)
            b.add(p, when + timedelta(minutes=9), home[p], True)
            b.harmless("forgotten password")
    families = ["slow guessing", "near-country thief", "late hijack", "stuffing at dawn",
                "night thief own city", "copycat"]  # fmt: skip
    for p in rng.sample(people, k=min(len(people), rng.randint(2, 4))):
        _attack_b(b, rng.choice(families), p, people, home, rng.randint(2, 4))
    return b.c


def _attack_b(b: _Builder, family: str, p: str, people: list[str], home: dict[str, int],
              week: int) -> None:  # fmt: skip
    rng = b.rng
    day = _day(week, rng.randint(0, 5))
    base = _at(day, rng.uniform(9, 18))
    ids: list[int] = []
    users: tuple[str, ...] = (p,)
    if family == "slow guessing":  # four failures, spread out, then a success
        city = rng.choice(ABROAD)
        for k in range(4):
            ids.append(b.add(p, base + timedelta(minutes=4 * k), city, False))
        ids.append(b.add(p, base + timedelta(minutes=17), city, True))
    elif family == "near-country thief":
        b.add(p, base, home[p], True)
        ids.append(b.add(p, base + timedelta(minutes=rng.randint(70, 240)), rng.choice(NEAR),
                         True))  # fmt: skip
    elif family == "late hijack":
        b.add(p, base, home[p], True)
        ids.append(b.add(p, base + timedelta(minutes=rng.randint(61, 90)), rng.choice(ABROAD),
                         True))  # fmt: skip
    elif family == "stuffing at dawn":
        city = rng.choice(ABROAD)
        users = tuple(rng.sample(people, k=min(len(people), 4)))
        t = _at(day, 5.0)
        for u in users:
            for k in range(rng.randint(2, 4)):
                ids.append(b.add(u, t + timedelta(minutes=rng.randint(0, 30), seconds=k), city,
                                 False))  # fmt: skip
    elif family == "night thief own city":
        ids.append(b.add(p, _at(day, rng.uniform(1.2, 3.8)), home[p], True))
    else:
        ids.append(b.add(p, _at(day, rng.uniform(9, 18)), home[p], True))
    b.attack(family, users, ids, week)
