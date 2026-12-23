"""Cases (Phase 6, blueprint sections 10 and 15). Pure.

- Same person: one person's alerts whose times are within 6 hours of each other (chained) form
  one case. Every required alert is in exactly one case; cases never hide or remove an alert.
- Suspected shared source: at least 3 accounts with FAILED logins from the same city, a city new
  to each of them (no earlier login of theirs from it), within 6 hours. Only "suspected": each
  person keeps their own alerts and levels. Successful logins never make a link (a team trip).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from engine.rules import RuleRecord

CASE_GAP_MS = 6 * 3_600_000
LINK_WINDOW_MS = 6 * 3_600_000
LINK_MIN_ACCOUNTS = 3


@dataclass(frozen=True, slots=True)
class AlertSpan:
    id: int
    user_key: str
    first_ts: int
    last_ts: int


@dataclass(frozen=True, slots=True)
class Case:
    id: int  # the lowest alert id in it
    user_key: str
    alert_ids: tuple[int, ...]  # by first time, then id
    first_ts: int
    last_ts: int


@dataclass(frozen=True, slots=True)
class Link:
    place_id: int
    users: tuple[str, ...]  # sorted
    record_ids: tuple[int, ...]  # the failed logins, in time order
    first_ts: int
    last_ts: int


def group_cases(alerts: Iterable[AlertSpan]) -> list[Case]:
    by_user: dict[str, list[AlertSpan]] = defaultdict(list)
    for a in alerts:
        by_user[a.user_key].append(a)
    out: list[Case] = []
    for user in sorted(by_user):
        chain: list[AlertSpan] = []
        end = 0
        for a in sorted(by_user[user], key=lambda a: (a.first_ts, a.id)):
            if chain and a.first_ts - end > CASE_GAP_MS:
                out.append(_case(user, chain))
                chain = []
            end = a.last_ts if not chain else max(end, a.last_ts)
            chain.append(a)
        if chain:
            out.append(_case(user, chain))
    return out


def _case(user: str, chain: Sequence[AlertSpan]) -> Case:
    return Case(min(a.id for a in chain), user, tuple(a.id for a in chain),
                min(a.first_ts for a in chain), max(a.last_ts for a in chain))  # fmt: skip


def suspected_links(records: Iterable[RuleRecord]) -> list[Link]:
    recs = sorted(records, key=lambda r: (r.ts_utc, r.id))
    seen: dict[str, set[int]] = defaultdict(set)
    new_fail: dict[int, list[RuleRecord]] = defaultdict(list)
    for r in recs:
        if r.place_id is None:
            continue
        if not r.success and r.place_id not in seen[r.user_key]:
            new_fail[r.place_id].append(r)
        # a failure from a city does not make it familiar to the same account for the window:
        # only a successful login does
        if r.success:
            seen[r.user_key].add(r.place_id)
    out: list[Link] = []
    for place, fails in sorted(new_fail.items()):
        i = 0
        while i < len(fails):
            j = i
            while j + 1 < len(fails) and fails[j + 1].ts_utc - fails[i].ts_utc <= LINK_WINDOW_MS:
                j += 1
            window = fails[i : j + 1]
            users = sorted({r.user_key for r in window})
            if len(users) >= LINK_MIN_ACCOUNTS:
                out.append(Link(place, tuple(users), tuple(r.id for r in window),
                                window[0].ts_utc, window[-1].ts_utc))  # fmt: skip
                i = j + 1
            else:
                i += 1
    return sorted(out, key=lambda k: (k.first_ts, k.place_id))


def link_reason(users: Sequence[str], city: str, first_local: str, last_local: str) -> str:
    """The plain words for a suspected link: always "suspected", never proof."""
    return (
        f"Suspected shared source: {len(users)} accounts ({', '.join(users)}) had failed logins "
        f"from {city}, a city new to each of them, within 6 hours ({first_local} to "
        f"{last_local} company time). At least {LINK_MIN_ACCOUNTS} accounts are needed. This is "
        "not proof: each person keeps their own alerts and levels."
    )
