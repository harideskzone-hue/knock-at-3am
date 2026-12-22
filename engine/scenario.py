"""Judge Challenge scenarios (Phase 8): turn a few settings into made-up login rows, and list the
single changes worth trying when a scenario stays quiet. Pure: no clock, no I/O.

Rows for each account, all in company time:
- `history_days` earlier days with one successful login from the home city at 10:00;
- on the day: a successful login from the home city at `start`;
- `gap_minutes` later, `failed_tries` failed logins from the other city one minute apart;
- one minute after the last failure (or at the gap, with none), a successful login from the
  other city, unless `ends_with_success` is off.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta

MAX_TRIES = 20
MAX_GAP = 24 * 60
MAX_ACCOUNTS = 5
MAX_HISTORY = 30
TIME_FORMAT = "%Y-%m-%d %H:%M"


@dataclass(frozen=True, slots=True)
class Scenario:
    person: str
    home_city: str
    other_city: str
    start: str  # "YYYY-MM-DD HH:MM", company time, the home login on the day
    gap_minutes: int
    failed_tries: int
    accounts: int = 1
    history_days: int = 14
    ends_with_success: bool = True


@dataclass(frozen=True, slots=True)
class Row:
    user: str
    time: str  # "YYYY-MM-DD HH:MM", company time
    city: str
    success: bool


def account_names(s: Scenario) -> list[str]:
    return [s.person] + [f"{s.person}-{k}" for k in range(2, s.accounts + 1)]


def rows(s: Scenario) -> list[Row]:
    day = datetime.strptime(s.start, TIME_FORMAT)
    out: list[Row] = []
    for user in account_names(s):
        for d in range(s.history_days, 0, -1):
            earlier = (day - timedelta(days=d)).replace(hour=10, minute=0)
            out.append(Row(user, earlier.strftime(TIME_FORMAT), s.home_city, True))
        out.append(Row(user, s.start, s.home_city, True))
        away = day + timedelta(minutes=s.gap_minutes)
        for k in range(s.failed_tries):
            out.append(Row(user, (away + timedelta(minutes=k)).strftime(TIME_FORMAT),
                           s.other_city, False))  # fmt: skip
        if s.ends_with_success:
            last = away + timedelta(minutes=s.failed_tries)
            out.append(Row(user, last.strftime(TIME_FORMAT), s.other_city, True))
    return out


@dataclass(frozen=True, slots=True)
class Change:
    setting: str  # failed_tries, gap_minutes, start or ends_with_success
    words: str  # what changes, in plain words
    scenario: Scenario


def _tries(s: Scenario) -> list[Change]:
    return [
        Change(
            "failed_tries",
            f"{n} failed tries instead of {s.failed_tries}",
            replace(s, failed_tries=n),
        )  # fmt: skip
        for n in range(s.failed_tries + 1, MAX_TRIES + 1)
    ]


def _gaps(s: Scenario) -> list[Change]:
    steps = [g for g in (60, 45, 30, 20, 15, 10, 5, 1, 0) if g < s.gap_minutes]
    return [
        Change(
            "gap_minutes",
            f"a gap of {g} minutes instead of {s.gap_minutes}",
            replace(s, gap_minutes=g),
        )  # fmt: skip
        for g in steps
    ]


def _night(s: Scenario) -> list[Change]:
    """Move the day's logins so the other-city success lands at 02:00, 01:00 or 03:00."""
    day = datetime.strptime(s.start, TIME_FORMAT)
    offset = s.gap_minutes + s.failed_tries
    out = []
    for hour in (2, 1, 3):
        land = day.replace(hour=hour, minute=0)
        if land - timedelta(minutes=offset) < day.replace(hour=0, minute=0):
            land += timedelta(days=1)
        start = land - timedelta(minutes=offset)
        if start.strftime(TIME_FORMAT) == s.start:
            continue
        words = f"the day's first login at {start:%H:%M} instead of {day:%H:%M}"
        out.append(Change("start", words, replace(s, start=start.strftime(TIME_FORMAT))))
    return out


def single_changes(s: Scenario) -> dict[str, list[Change]]:
    """For each setting, the changes to try in order of size (smallest first)."""
    out = {"failed_tries": _tries(s), "gap_minutes": _gaps(s), "start": _night(s)}
    if not s.ends_with_success:
        out["ends_with_success"] = [
            Change(
                "ends_with_success",
                "a successful login after the failures",
                replace(s, ends_with_success=True),
            )  # fmt: skip
        ]
    return out


@dataclass(frozen=True, slots=True)
class Template:
    key: str
    title: str
    about: str
    honest: bool
    scenario: Scenario


TEMPLATES = [
    Template(
        "takeover", "Takeover",
        "Six failed tries from Istanbul 20 minutes after a login in Chennai, then a success.",
        False,
        Scenario("nila", "Chennai", "Istanbul", "2026-12-20 10:00", 20, 6),
    ),
    Template(
        "slow-thief", "Slow thief",
        "Two failed tries from Bucharest three hours after a Chennai login, in daytime, then a "
        "success.",
        False,
        Scenario("vikram", "Chennai", "Bucharest", "2026-12-20 15:00", 180, 2),
    ),
    Template(
        "many-accounts", "Many accounts",
        "Three failed tries on each of four accounts from Lagos, four hours after their Chennai "
        "logins, and no success.",
        False,
        Scenario("staff", "Chennai", "Lagos", "2026-12-20 09:00", 240, 3, accounts=4,
                 ends_with_success=False),
    ),
    Template(
        "honest-trip", "Honest business trip",
        "A Chennai login at 08:00, then a successful login from Singapore six hours later, after "
        "the flight.",
        True,
        Scenario("selvi", "Chennai", "Singapore", "2026-12-20 08:00", 360, 0),
    ),
]  # fmt: skip
