"""The blind-spot map (Phase 7, blueprint section 7). Pure.

For one person: if someone had the password and logged in successfully at hour h from place c,
would the required rules catch it, would only the Vizhi new-country notice see it, or would it
be quiet? Every cell is made by running the real engine (rules.evaluate and
new_country.new_country_notices) on the person's records plus the hypothetical login(s).

Two situations: "none" (no other login near it) and "recent" (a successful login from the
person's usual city 30 minutes before). The day is the company day after their last record.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Final, Literal

from engine.new_country import new_country_notices
from engine.rules import ISLAND_GAP_MS, PlacePoint, RuleRecord, _zone, evaluate

State = Literal["caught", "noticed", "quiet"]
Situation = Literal["none", "recent"]
SITUATIONS: Final[tuple[Situation, ...]] = ("none", "recent")
HYPO: Final = -1  # the hypothetical login's record id
RECENT: Final = -2  # the earlier login in the "recent" situation
RECENT_BEFORE_MS: Final = 30 * 60_000


@dataclass(frozen=True, slots=True)
class Row:
    place_id: int
    kind: Literal["own", "colleagues", "new country"]


@dataclass(frozen=True, slots=True)
class Cell:
    place_id: int
    hour: int
    situation: Situation
    state: State
    rules: tuple[str, ...]  # required rules that caught it


def choose_rows(
    user: str,
    records: Sequence[RuleRecord],
    company_counts: Mapping[int, int],
    country_of: Mapping[int, str],
) -> list[Row]:
    """Up to 2 of the person's own cities, 2 cities colleagues use most, 1 new-country city."""
    own = Counter(
        r.place_id
        for r in records
        if r.user_key == user and r.success and r.place_id is not None and r.place_id in country_of
    )
    rows = [Row(p, "own") for p, _ in sorted(own.items(), key=lambda x: (-x[1], x[0]))[:2]]
    mine = {p for p in own if p is not None}
    countries = {country_of[p] for p in mine}
    used = sorted(company_counts.items(), key=lambda x: (-x[1], x[0]))
    rows += [Row(p, "colleagues") for p, _ in used if p not in mine][:2]
    taken = {r.place_id for r in rows}
    far = [p for p, _ in used if p not in taken and country_of.get(p) not in countries]
    far += sorted(p for p in country_of if p not in taken and country_of[p] not in countries)
    if far:
        rows.append(Row(far[0], "new country"))
    return rows


def hypothetical_day(records: Sequence[RuleRecord], tz: str) -> datetime:
    last = max(r.ts_utc for r in records)
    day = datetime.fromtimestamp(last / 1000, _zone(tz)).date()
    if day < date.max:  # on 9999-12-31 there is no later day: use that one
        day += timedelta(days=1)
    return datetime.combine(day, time(0, 30), _zone(tz))


def hypotheticals(
    user: str, place: int, hour: int, situation: Situation, usual: int | None, day: datetime
) -> list[RuleRecord]:
    ts = int((day + timedelta(hours=hour)).timestamp() * 1000)
    out = [RuleRecord(HYPO, user, ts, place, True, "(hypothetical)")]
    if situation == "recent" and usual is not None:
        out.append(RuleRecord(RECENT, user, ts - RECENT_BEFORE_MS, usual, True, "(hypothetical)"))
    return out


def judge(
    history: Sequence[RuleRecord],
    extra: Sequence[RuleRecord],
    places: Mapping[int, PlacePoint],
    country_of: Mapping[int, str],
    tz: str,
    notices_history: Sequence[RuleRecord] | None = None,
) -> tuple[State, tuple[str, ...]]:
    """Run the real engine on history + extra and say what happened to the HYPO login."""
    caught = sorted({g.rule for g in evaluate([*history, *extra], places, tz).groups
                     if HYPO in g.record_ids})  # fmt: skip
    if caught:
        return "caught", tuple(caught)
    nh = history if notices_history is None else notices_history
    if any(n.event_id == HYPO for n in new_country_notices([*nh, *extra], country_of, tz)):
        return "noticed", ()
    return "quiet", ()


def blind_spot_map(
    user: str,
    records: Sequence[RuleRecord],
    places: Mapping[int, PlacePoint],
    country_of: Mapping[int, str],
    rows: Sequence[Row],
    tz: str,
) -> list[Cell]:
    """records: this person's records. The rules see only the records near the hypothetical
    (evaluating an island alone gives the same groups as the whole: rules.islands); the
    new-country notice sees the whole history."""
    mine = sorted((r for r in records if r.user_key == user), key=lambda r: (r.ts_utc, r.id))
    if not mine:
        return []
    day = hypothetical_day(mine, tz)
    usual = next((r.place_id for r in rows if r.kind == "own"), None)
    start = int(day.timestamp() * 1000) - RECENT_BEFORE_MS - ISLAND_GAP_MS
    near = [r for r in mine if r.ts_utc >= start]
    # the trailing island: chain backwards from the first near record
    i = len(mine) - len(near)
    while i > 0 and near and near[0].ts_utc - mine[i - 1].ts_utc <= ISLAND_GAP_MS:
        i -= 1
        near.insert(0, mine[i])
    out = []
    for row in rows:
        for situation in SITUATIONS:
            for hour in range(24):
                extra = hypotheticals(user, row.place_id, hour, situation, usual, day)
                state, rules = judge(near, extra, places, country_of, tz, notices_history=mine)
                out.append(Cell(row.place_id, hour, situation, state, rules))
    return out
