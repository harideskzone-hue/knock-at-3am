"""new-country-1: a successful login from a known country where this user has no earlier
successful login, once the user has at least 10 earlier successful logins at known places on at
least 5 company days. Earlier = smaller (ts_utc, id). One notice per user and country."""

from __future__ import annotations

import random

from engine.new_country import MIN_DAYS, MIN_LOGINS, NewCountry, new_country_notices
from engine.rules import RuleRecord

TZ = "Asia/Kolkata"
DAY = 86_400_000
T0 = 1_796_000_000_000  # 2026-11-30 (UTC); 10:00 IST = 04:30 UTC is added below
COUNTRY = {1: "India", 2: "India", 3: "Belarus", 4: "Turkey"}


def rec(i: int, ts: int, place: int | None, ok: bool = True, user: str = "u") -> RuleRecord:
    return RuleRecord(i, user, ts, place, ok, "x")


def history(n: int, days: int, user: str = "u", start_id: int = 1) -> list[RuleRecord]:
    """n successful Chennai logins spread over `days` company days."""
    return [rec(start_id + k, T0 + (k % days) * DAY + k * 60_000, 1, user=user) for k in range(n)]


def run(recs: list[RuleRecord]) -> list[NewCountry]:
    return new_country_notices(recs, COUNTRY, TZ)


def late(i: int, place: int = 3, ok: bool = True, user: str = "u") -> RuleRecord:
    return rec(i, T0 + 40 * DAY, place, ok, user)


def test_the_thresholds_are_the_specification() -> None:
    assert (MIN_LOGINS, MIN_DAYS) == (10, 5)


def test_ten_logins_on_five_days_gives_one_notice() -> None:
    out = run([*history(10, 5), late(100)])
    assert [(n.user_key, n.event_id, n.country, n.earlier) for n in out] == [
        ("u", 100, "Belarus", 10)
    ]


def test_nine_logins_give_nothing() -> None:
    assert run([*history(9, 5), late(100)]) == []


def test_four_days_give_nothing() -> None:
    assert run([*history(12, 4), late(100)]) == []


def test_failed_logins_are_not_history_and_not_notices() -> None:
    fails = [rec(50 + k, T0 + (k % 5) * DAY + 5_000, 1, ok=False) for k in range(10)]
    assert run([*history(9, 5), *fails, late(100)]) == []
    assert run([*history(10, 5), late(100, ok=False)]) == []
    # a failed login from Belarus earlier does not make Belarus known
    assert len(run([*history(10, 5), rec(60, T0 + 39 * DAY, 3, ok=False), late(100)])) == 1


def test_unknown_cities_are_not_history_and_not_notices() -> None:
    unknown = [rec(50 + k, T0 + (k % 5) * DAY + 5_000, None) for k in range(10)]
    assert run([*history(9, 5), *unknown, late(100)]) == []
    assert run([*history(10, 5), late(100, place=None)]) == []  # type: ignore[arg-type]


def test_a_country_seen_earlier_gives_nothing() -> None:
    assert run([rec(0, T0 - DAY, 3), *history(10, 5), late(100)]) == []


def test_one_notice_per_user_and_country() -> None:
    out = run([*history(10, 5), late(100), late(101), late(102, place=4), late(103, place=4)])
    assert [(n.event_id, n.country) for n in out] == [(100, "Belarus"), (102, "Turkey")]


def test_earlier_means_smaller_time_then_id() -> None:
    same = T0 + 40 * DAY
    out = run([*history(10, 5), rec(201, same, 3), rec(200, same, 3)])
    assert [n.event_id for n in out] == [200]


def test_users_are_separate() -> None:
    out = run([*history(10, 5, "a"), *history(3, 2, "b", 500), late(100, user="b")])
    assert out == []


def test_arrival_order_does_not_matter() -> None:
    recs = [*history(14, 6), late(100), late(101, place=4), *history(11, 5, "w", 300)]
    recs.append(late(102, user="w"))
    want = run(recs)
    rng = random.Random(3)  # noqa: S311 - test data
    for _ in range(50):
        shuffled = recs[:]
        rng.shuffle(shuffled)
        assert run(shuffled) == want
    assert len(want) == 3


def test_the_notice_text() -> None:
    from engine.new_country import notice_text

    assert notice_text(
        user_name="priya", country="Belarus", city="Minsk", earlier=84, caught=False
    ) == (  # fmt: skip
        "priya: first successful login from Belarus (Minsk). 84 earlier logins, none from "
        "there. No required rule caught this. Ask priya if it was them."
    )
    t = notice_text(user_name="s", country="Turkey", city="Istanbul", earlier=78, caught=True)
    assert "Also in a required alert." in t
    for word in ("hack", "attack", "AI", "score", " her", " him"):
        assert word not in t
