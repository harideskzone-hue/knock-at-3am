"""Phase 5 evidence ledger: probabilities never zero and summing to 1, finite bits in hard
cases, only earlier records used, new countries held, rows that add up exactly."""

from __future__ import annotations

import math
import random

import pytest

from engine.ledger import (
    LEARNING_LOGINS,
    OTHER,
    Evidence,
    LedgerError,
    Profile,
    Weights,
    alert_points,
    evidence,
    points,
)
from engine.ledger_weights import FROZEN
from engine.rules import PlacePoint, RuleRecord

PLACES = {1: PlacePoint(1, "Chennai", 13.08, 80.27), 2: PlacePoint(2, "Mumbai", 19.08, 72.88),
          3: PlacePoint(3, "Minsk", 53.9, 27.57)}  # fmt: skip
COUNTRY = {1: "India", 2: "India", 3: "Belarus"}
TZ = "Asia/Kolkata"
H, DAY = 3_600_000, 86_400_000
T0 = 1_796_000_000_000


def rec(i: int, t: int, place: int | None, ok: bool = True, user: str = "u") -> RuleRecord:
    return RuleRecord(i, user, t, place, ok, "x")


def test_probabilities_are_never_zero_and_sum_to_one() -> None:
    p = Profile(PLACES, COUNTRY, T0)
    for state in range(3):
        t = T0 + state * 400 * DAY
        cities = [p.p_place("u", c, t) for c in p.cities]
        hours = [p.p_hour("u", h, t) for h in range(24)]
        stranger = [p.q_place(c, t) for c in p.cities]
        for dist in (cities, hours, stranger):
            assert min(dist) > 0 and math.isclose(sum(dist), 1.0, rel_tol=1e-9)
        for k in range(50):
            p.learn("u", 1 if k % 3 else OTHER, (9 + k) % 24, t + k * H)


@pytest.mark.parametrize(
    "recs",
    [
        [],
        [rec(1, T0, 1)],
        [rec(1, T0, None), rec(2, T0 + H, None, ok=False)],
        [rec(1, T0, 1), rec(2, T0 + 20 * 365 * DAY, 3)],  # very old history
    ],
)
def test_bits_are_finite_in_hard_cases(recs: list[RuleRecord]) -> None:
    for e in evidence(recs, PLACES, COUNTRY, TZ).values():
        assert math.isfinite(e.place_bits) and math.isfinite(e.time_bits)


def test_100000_logins() -> None:
    rng = random.Random(5)  # noqa: S311 - test data
    recs = [rec(i, T0 + i * 60_000, rng.choice([1, 1, 1, 2, None]), rng.random() < 0.9,
                f"u{i % 50}") for i in range(100_000)]  # fmt: skip
    ev = evidence(recs, PLACES, COUNTRY, TZ)
    assert len(ev) == 100_000
    assert all(math.isfinite(e.place_bits) and math.isfinite(e.time_bits) for e in ev.values())


def test_a_login_uses_only_earlier_records() -> None:
    rng = random.Random(9)  # noqa: S311 - test data
    recs = [rec(i, T0 + rng.randint(0, 60) * DAY + rng.randint(0, 23) * H, rng.choice([1, 2, 3]),
                rng.random() < 0.8, rng.choice("ab")) for i in range(400)]  # fmt: skip
    full = evidence(recs, PLACES, COUNTRY, TZ)
    cut = sorted(recs, key=lambda r: (r.ts_utc, r.id))[:200]
    part = evidence(cut, PLACES, COUNTRY, TZ)
    assert all(part[r.id] == full[r.id] for r in cut)
    shuffled = recs[:]
    rng.shuffle(shuffled)
    assert evidence(shuffled, PLACES, COUNTRY, TZ) == full


def test_usual_places_relax_and_strange_ones_do_not() -> None:
    recs = [rec(i, T0 + i * DAY + 10 * H, 1) for i in range(30)]
    recs += [rec(100, T0 + 31 * DAY + 10 * H, 1), rec(101, T0 + 32 * DAY + 3 * H, 3)]
    ev = evidence(recs, PLACES, COUNTRY, TZ)
    assert ev[100].place_bits < 0 and ev[100].time_bits < 0
    assert ev[101].place_bits > 3 and ev[101].time_bits > 1
    assert ev[101].held and not ev[100].held


def test_a_held_new_country_teaches_nothing() -> None:
    base = [rec(i, T0 + i * DAY + 10 * H, 1) for i in range(20)]
    minsk = [rec(100 + k, T0 + (21 + k) * DAY + 10 * H, 3) for k in range(10)]
    ev = evidence([*base, *minsk], PLACES, COUNTRY, TZ)
    assert all(ev[r.id].held for r in minsk)
    first, tenth = ev[minsk[0].id].place_bits, ev[minsk[-1].id].place_bits
    assert tenth >= first - 0.5  # still strange after ten logins: nothing was learned


def test_still_learning_below_ten_earlier_logins() -> None:
    ev = evidence([rec(i, T0 + i * DAY, 1) for i in range(12)], PLACES, COUNTRY, TZ)
    assert [ev[i].learning for i in range(12)] == [True] * LEARNING_LOGINS + [False, False]
    assert ev[0].history_factor == 0 and ev[11].history_factor == 1


def test_rows_add_up_exactly_and_the_floor_is_shown() -> None:
    rng = random.Random(2)  # noqa: S311 - test data
    for _ in range(2000):
        e = Evidence(1, rng.uniform(-9, 12), rng.uniform(-9, 12), rng.random() < 0.3,
                     rng.randint(0, 15), rng.randint(0, 30), False)  # fmt: skip
        pts = points(e, FROZEN)
        assert pts.total == sum(r.hundredths for r in pts.rows) >= 0
        assert all(isinstance(r.hundredths, int) for r in pts.rows)
        floor = [r for r in pts.rows if r.kind == "floor"]
        assert (pts.total == 0) or not floor
        for r in pts.rows:
            assert "%" not in r.words and "chance" not in r.words


def test_an_alert_takes_its_strongest_login() -> None:
    ev = {1: Evidence(1, 1, 0, False, 0, 20, False), 2: Evidence(2, 5, 0, False, 0, 20, False)}
    assert alert_points([1, 2], ev, Weights(1, 0, 0, 0)) == (500, 2)


def test_weights_must_be_finite_and_not_negative() -> None:
    for bad in (-1.0, float("nan"), float("inf")):
        with pytest.raises(LedgerError):
            Weights(bad, 1, 1, 1)
    assert Weights(1.0, 2.0, 0.0, 2.0) == FROZEN
