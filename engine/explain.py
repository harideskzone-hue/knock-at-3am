"""Plain words for a reader (Phase 3.1). Pure, and built when alerts are read: nothing here is
stored, and the stored alert and its first reason never change.

ranking_fact  the alert's current reason plus the facts that placed it: the successful login
              after a burst (GUESSED), the speed two logins would need (TOO_FAST), and how many
              alerts like it the user has (REPEATS above 1).
plain_limits  the rule's limits in words, from the parameters stored with the alert.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from engine.alerts import Rule
from engine.rules import PlacePoint, RuleRecord

_IRREGULAR = {"person": "people"}


def plural(n: int, word: str) -> str:
    """'1 login', '2 logins', '6 people'; thousands with commas."""
    return f"{n:,} {word if n == 1 else _IRREGULAR.get(word, word + 's')}"


def gap_words(ms: int) -> str:
    """How long after the last failure, in whole seconds (under 2 minutes) or minutes."""
    s = max(0, ms) // 1000
    if s == 0:
        return "in the same second"
    if s < 120:
        return f"{plural(s, 'second')} later"
    m, rest = divmod(s, 60)
    return f"{plural(m, 'minute')}{' ' + plural(rest, 'second') if rest else ''} later"


def _city(r: RuleRecord, places: Mapping[int, PlacePoint]) -> str:
    return places[r.place_id].city if r.place_id is not None else r.city_raw


def ranking_fact(
    *,
    rule: Rule,
    reason: str,
    records: Sequence[RuleRecord],
    guessed: Sequence[RuleRecord],
    too_fast_kmh: float | None,
    repeats: int,
    user_name: str,
    places: Mapping[int, PlacePoint],
) -> str:
    text = reason
    if rule is Rule.BURST and guessed and records:
        first = min(guessed, key=lambda r: (r.ts_utc, r.id))
        last_failure = max(r.ts_utc for r in records)
        where = _city(first, places)
        if first.ts_utc < last_failure:
            text += f", with a successful login from {where} between the failures"
        else:
            text += (
                f", then a successful login from {where} {gap_words(first.ts_utc - last_failure)}"
            )
    if too_fast_kmh is not None:
        text += f", would need {too_fast_kmh:,.0f} km/h"
    if repeats > 1:
        text += f". {repeats} alerts like this for {user_name}"
    return text


def _minutes(ms: int) -> str:
    return plural(round(ms / 60_000), "minute")


def _clock(ms_of_day: int) -> str:
    return f"{ms_of_day // 3_600_000:02d}:{ms_of_day // 60_000 % 60:02d}"


def plain_limits(rule: Rule, p: Mapping[str, int | float | str | bool]) -> str:
    if rule is Rule.TWO_CITY:
        return (
            f"At least {float(p['min_km']):,.0f} km apart, within {_minutes(int(p['window_ms']))}"
        )
    if rule is Rule.BURST:
        return (
            f"At least {plural(int(p['min_failures']), 'failed login')} within "
            f"{_minutes(int(p['window_ms']))}"
        )
    return (
        f"A successful login from {_clock(int(p['from_ms_of_day']))} to "
        f"{_clock(int(p['to_ms_of_day']))} company time"
    )


GUESS_REASON_START = "A login from the same city succeeded after the failures"
ALSO_START = "Also part of "  # order-1: "Also part of a BURST alert and a NIGHT alert"
RULE_PLAIN = {
    "BURST": "a burst of failed logins",
    "TWO_CITY": "logins from two far-apart cities",
    "NIGHT": "a successful night login",
}


def _also_plain(reason: str) -> str:
    """order-1's "Also part of a BURST alert ..." in plain words, without rule codes."""
    codes = [c.removeprefix("a ").removesuffix(" alert") for c in
             reason.removeprefix(ALSO_START).split(" and ")]  # fmt: skip
    words = " and ".join(RULE_PLAIN.get(c, c) for c in codes)
    return f"Also found by {'another rule' if len(codes) == 1 else 'other rules'}: {words}"


def plain_reason(reason: str) -> str:
    """One order-1 reason as the alert page says it."""
    return _also_plain(reason) if reason.startswith(ALSO_START) else reason


FAST_REASON_START = "Would need "


def why_lines(
    *,
    reasons: Sequence[str],
    guessed: bool,
    too_fast: bool,
    repeats: int,
    user_name: str,
) -> list[str]:
    """Why the alert has its level and place, without repeating the ranking fact: the facts
    the fact already gives (the success, the speed, the repeat count) become what they mean."""
    out: list[str] = []
    if guessed:
        out.append("The password may have been guessed")
    if too_fast:
        out.append("No one could make both successful logins in person")
    repeat_reason = f"{repeats} alerts like this for {user_name}"
    out += [
        _also_plain(r) if r.startswith(ALSO_START) else r
        for r in reasons
        if not r.startswith((GUESS_REASON_START, FAST_REASON_START)) and r != repeat_reason
    ]
    if repeats > 1:
        out.append("Alerts with fewer repeats come first within the same level")
    return out
