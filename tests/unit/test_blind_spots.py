"""Phase 7 blind-spot map: every cell equals a direct run of the real engine on the whole
history; night hours are caught; a new country is noticed after enough history; a far city
30 minutes after a usual login is caught (two cities)."""

from __future__ import annotations

import random

from engine.blind_spots import (
    HYPO,
    SITUATIONS,
    Row,
    blind_spot_map,
    choose_rows,
    hypothetical_day,
    hypotheticals,
    judge,
)
from engine.ledger import evidence
from engine.rules import PlacePoint, RuleRecord

PLACES = {
    1: PlacePoint(1, "Chennai", 13.08, 80.27),
    2: PlacePoint(2, "Mumbai", 19.08, 72.88),
    3: PlacePoint(3, "Minsk", 53.9, 27.57),
    4: PlacePoint(4, "Bengaluru", 12.97, 77.59),
}
COUNTRY = {1: "India", 2: "India", 3: "Belarus", 4: "India"}
TZ = "Asia/Kolkata"
H, DAY = 3_600_000, 86_400_000
T0 = 1_796_000_000_000 - (1_796_000_000_000 % DAY)  # a UTC midnight: 05:30 company time


def history(user: str = "u", days: int = 14) -> list[RuleRecord]:
    slots = [(d, k) for d in range(days) for k in range(2)]
    return [
        RuleRecord(i, user, T0 + d * DAY + 4 * H + k * H, 1, True, "x")
        for i, (d, k) in enumerate(slots, start=1)
    ]


def direct(recs: list[RuleRecord], rows: list[Row]) -> dict[tuple[int, int, str], str]:
    day = hypothetical_day(recs, TZ)
    usual = next(r.place_id for r in rows if r.kind == "own")
    out: dict[tuple[int, int, str], str] = {}
    for row in rows:
        for sit in SITUATIONS:
            for h in range(24):
                extra = hypotheticals("u", row.place_id, h, sit, usual, day)
                out[(row.place_id, h, sit)] = judge(recs, extra, PLACES, COUNTRY, TZ)[0]
    return out


def test_every_cell_matches_the_engine_on_the_whole_history() -> None:
    rng = random.Random(3)  # noqa: S311 - test data
    for trial in range(6):
        recs = history()
        recs += [RuleRecord(100 + k, "u", T0 + 14 * DAY + rng.randint(-20, 0) * H
                            + rng.randint(0, 59) * 60_000, rng.choice([1, 2, 3, 4]),
                            rng.random() < 0.6, "x") for k in range(trial * 4)]  # fmt: skip
        rows = choose_rows("u", recs, {1: 50, 2: 30, 4: 10, 3: 1}, COUNTRY)
        cells = blind_spot_map("u", recs, PLACES, COUNTRY, rows, TZ)
        assert len(cells) == len(rows) * 48
        want = direct(recs, rows)
        assert {(c.place_id, c.hour, c.situation): c.state for c in cells} == want


def test_the_rows_and_the_states() -> None:
    recs = history()
    rows = choose_rows("u", recs, {1: 50, 2: 30, 4: 10, 3: 1}, COUNTRY)
    kinds = [(r.place_id, r.kind) for r in rows]
    assert kinds == [(1, "own"), (2, "colleagues"), (4, "colleagues"), (3, "new country")]
    cells = {(c.place_id, c.hour, c.situation): c for c in
             blind_spot_map("u", recs, PLACES, COUNTRY, rows, TZ)}  # fmt: skip
    # the hour axis starts at 00:30 company time: hour 2 is 02:30, inside the night rule
    assert cells[(1, 2, "none")].state == "caught" and cells[(1, 2, "none")].rules == ("NIGHT",)
    assert cells[(1, 10, "none")].state == "quiet"  # own city, own hours: a blind spot
    assert cells[(3, 10, "none")].state == "noticed"  # new country, rules quiet
    assert cells[(2, 10, "recent")].state == "caught"  # Mumbai 30 min after Chennai
    assert "TWO_CITY" in cells[(2, 10, "recent")].rules
    assert cells[(4, 10, "recent")].state == "caught"  # 290 km in 30 minutes


def test_a_new_person_has_no_notice_yet() -> None:
    recs = history(days=2)
    rows = choose_rows("u", recs, {1: 5, 3: 1}, COUNTRY)
    cells = blind_spot_map("u", recs, PLACES, COUNTRY, rows, TZ)
    nc = {c.state for c in cells if c.place_id == 3 and c.hour == 10 and c.situation == "none"}
    assert nc == {"quiet"}
    assert blind_spot_map("u", [], PLACES, COUNTRY, rows, TZ) == []


def test_k9_a_new_country_teaches_only_after_it_was_them_and_only_that_person() -> None:
    base = history("u") + [RuleRecord(500 + i, "v", r.ts_utc + 60_000, 1, True, "x")
                           for i, r in enumerate(history("u"))]  # fmt: skip
    m1 = [RuleRecord(900, "u", T0 + 15 * DAY, 3, True, "x"),
          RuleRecord(901, "v", T0 + 15 * DAY + 60_000, 3, True, "x")]  # fmt: skip
    m2 = [RuleRecord(910, "u", T0 + 16 * DAY, 3, True, "x"),
          RuleRecord(911, "v", T0 + 16 * DAY + 60_000, 3, True, "x")]  # fmt: skip
    recs = base + m1 + m2
    before = evidence(recs, PLACES, COUNTRY, TZ)
    assert before[900].held and before[910].held and before[911].held
    after = evidence(recs, PLACES, COUNTRY, TZ, released=frozenset({900}))
    assert not after[900].held and not after[910].held  # u taught: Minsk is now u's
    assert after[910].place_bits < before[910].place_bits
    assert after[901].held and after[911].held  # v is untouched
    assert after[901] == before[901]  # the release itself taught v and the company nothing
    assert HYPO not in after


def test_under_one_second_for_a_person_with_5000_records() -> None:
    import time

    recs = [RuleRecord(i, "u", T0 + i * 3 * H, 1 if i % 5 else 2, i % 7 != 0, "x")
            for i in range(5000)]  # fmt: skip
    rows = choose_rows("u", recs, {1: 10, 2: 5, 4: 2, 3: 1}, COUNTRY)
    started = time.perf_counter()
    cells = blind_spot_map("u", recs, PLACES, COUNTRY, rows, TZ)
    assert time.perf_counter() - started < 1.0
    assert len(cells) == 48 * len(rows)
