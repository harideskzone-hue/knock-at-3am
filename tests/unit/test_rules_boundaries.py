"""Test 2 (every boundary) and test 3 (offsets, midnight, clock changes) for BOTH the rule
engine and the slow checker. Test 11, the story the rules miss."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from engine.timeparse import ParsedTime, parse_time
from tests.rules_helpers import CHECKERS, R, equator_place, place_id, seed_places

PLACES = seed_places()
CHENNAI = place_id(PLACES, "Chennai")
BENGALURU = place_id(PLACES, "Bengaluru")
DELHI = place_id(PLACES, "New Delhi")
NOIDA = place_id(PLACES, "Noida")
BUCHAREST = place_id(PLACES, "Bucharest")
IST = "Asia/Kolkata"
T0 = 1_767_330_000_000  # 2026-01-02 10:30:00 IST (05:00Z): daytime, not night


def utc(text: str) -> int:
    return int(datetime.fromisoformat(text).replace(tzinfo=UTC).timestamp() * 1000)


def ist(text: str) -> int:
    got = parse_time(text, IST)
    assert isinstance(got, ParsedTime)
    return got.ts_utc


@pytest.fixture(params=list(CHECKERS))
def check(request: pytest.FixtureRequest):  # type: ignore[no-untyped-def]
    fn = CHECKERS[request.param]
    return lambda recs, places=PLACES, tz=IST: fn(recs, places, tz)


def rules(found) -> list[str]:  # type: ignore[no-untyped-def]
    return sorted(f[0] for f in found)


def fails(*offsets: int, user: str = "u", place: int | None = None, start: int = 1) -> list[R]:
    return [R(start + i, user, T0 + o, place or CHENNAI, False) for i, o in enumerate(offsets)]


# ---- BURST ------------------------------------------------------------------------------------
@pytest.mark.parametrize(("span", "expected"), [(599_999, 1), (600_000, 1), (600_001, 0)])
def test_burst_window_bound(check, span: int, expected: int) -> None:  # type: ignore[no-untyped-def]
    assert rules(check(fails(0, 1, 2, 3, span))).count("BURST") == expected


def test_four_failures_are_not_a_burst_five_are(check) -> None:  # type: ignore[no-untyped-def]
    assert rules(check(fails(0, 1, 2, 3))) == []
    assert rules(check(fails(0, 1, 2, 3, 4))) == ["BURST"]


def test_five_failures_in_the_same_millisecond_are_a_burst(check) -> None:  # type: ignore[no-untyped-def]
    found = check(fails(0, 0, 0, 0, 0))
    assert rules(found) == ["BURST"] and len(next(iter(found))[3]) == 5


def test_successes_in_between_do_not_reset_a_burst(check) -> None:  # type: ignore[no-untyped-def]
    recs = fails(0, 1, 2, 3, 4) + [R(99, "u", T0 + 2, CHENNAI, True)]
    assert rules(check(recs)) == ["BURST"]


def test_failures_from_any_city_count(check) -> None:  # type: ignore[no-untyped-def]
    recs = [R(i, "u", T0 + i, [CHENNAI, None, DELHI][i % 3], False) for i in range(5)]
    assert "BURST" in rules(check(recs))


def test_other_users_failures_do_not_count(check) -> None:  # type: ignore[no-untyped-def]
    recs = fails(0, 1, user="a") + fails(2, 3, 4, user="b", start=10)
    assert rules(check(recs)) == []


@pytest.mark.parametrize(("gap", "bursts"), [(600_000, 1), (600_001, 2)])
def test_bursts_join_when_neighbours_are_at_most_ten_minutes_apart(  # type: ignore[no-untyped-def]
    check, gap: int, bursts: int
) -> None:
    first = [0, 1, 2, 3, 4]
    second = [4 + gap + i for i in range(5)]
    found = check(fails(*first, *second))
    assert rules(found).count("BURST") == bursts
    assert sum(len(f[3]) for f in found) == 10


# ---- TWO_CITY ---------------------------------------------------------------------------------
@pytest.mark.parametrize(("apart", "expected"), [(3_599_999, 1), (3_600_000, 1), (3_600_001, 0)])
def test_two_city_time_bound(check, apart: int, expected: int) -> None:  # type: ignore[no-untyped-def]
    recs = [R(1, "u", T0, CHENNAI, True), R(2, "u", T0 + apart, BENGALURU, True)]
    assert rules(check(recs)).count("TWO_CITY") == expected


def test_new_delhi_and_noida_no_chennai_and_bengaluru_yes(check) -> None:  # type: ignore[no-untyped-def]
    close = [R(1, "u", T0, DELHI, True), R(2, "u", T0 + 60_000, NOIDA, True)]
    far = [R(1, "u", T0, CHENNAI, True), R(2, "u", T0 + 60_000, BENGALURU, True)]
    assert rules(check(close)) == []
    assert rules(check(far)) == ["TWO_CITY"]


@pytest.mark.parametrize(("km", "expected"), [(199.5, 0), (199.98, 0), (200.02, 1), (200.5, 1)])
def test_two_city_distance_bound(check, km: float, expected: int) -> None:  # type: ignore[no-untyped-def]
    places = {1: ("Origin", 0.0, 0.0), 2: equator_place(km)}
    recs = [R(1, "u", T0, 1, True), R(2, "u", T0 + 1, 2, False)]
    assert rules(check(recs, places)).count("TWO_CITY") == expected


def test_failure_and_success_both_count_and_every_record_in_the_hour_is_compared(  # type: ignore[no-untyped-def]
    check,
) -> None:
    # Chennai, then Chennai again, then Bengaluru: the FIRST Chennai is 50 minutes before
    # Bengaluru, so it qualifies too (not only the previous record).
    recs = [
        R(1, "u", T0, CHENNAI, False),
        R(2, "u", T0 + 40 * 60_000, CHENNAI, True),
        R(3, "u", T0 + 50 * 60_000, BENGALURU, False),
    ]
    (found,) = check(recs)
    assert found[0] == "TWO_CITY" and found[3] == frozenset({1, 2, 3})


@pytest.mark.parametrize(("gap", "alerts"), [(3_600_000, 1), (3_600_001, 2)])
def test_city_pairs_join_when_neighbours_are_at_most_an_hour_apart(  # type: ignore[no-untyped-def]
    check, gap: int, alerts: int
) -> None:
    recs = [
        R(1, "u", T0, CHENNAI, True),
        R(2, "u", T0 + 1, BENGALURU, True),
        R(3, "u", T0 + 1 + gap, BENGALURU, True),
        R(4, "u", T0 + 2 + gap, CHENNAI, True),
    ]
    assert rules(check(recs)).count("TWO_CITY") == alerts


def test_each_unordered_pair_of_places_is_its_own_alert(check) -> None:  # type: ignore[no-untyped-def]
    recs = [
        R(1, "u", T0, CHENNAI, True),
        R(2, "u", T0 + 1, BENGALURU, True),
        R(3, "u", T0 + 2, DELHI, True),
    ]
    found = check(recs)
    assert sorted(len(f[3]) for f in found if f[0] == "TWO_CITY") == [2, 2, 2]


def test_unknown_cities_are_never_distance_checked(check) -> None:  # type: ignore[no-untyped-def]
    recs = [R(1, "u", T0, CHENNAI, True), R(2, "u", T0 + 1, None, True)]
    assert rules(check(recs)) == []


# ---- NIGHT (company time) ---------------------------------------------------------------------
@pytest.mark.parametrize(
    ("local", "expected"),
    [
        ("2026-01-02 00:59:59.999", 0),
        ("2026-01-02 01:00:00.000", 1),
        ("2026-01-02 02:30:00.000", 1),
        ("2026-01-02 04:00:00.000", 1),
        ("2026-01-02 04:00:00.001", 0),
    ],
)
def test_night_bounds(check, local: str, expected: int) -> None:  # type: ignore[no-untyped-def]
    ts = ist_ms(local)
    assert rules(check([R(1, "u", ts, CHENNAI, True)])).count("NIGHT") == expected


def ist_ms(local: str) -> int:
    whole, _, frac = local.partition(".")
    return ist(whole) + int(frac or 0)


def test_a_failed_login_at_3_am_is_never_night(check) -> None:  # type: ignore[no-untyped-def]
    assert rules(check([R(1, "u", ist("2026-01-02 03:00"), CHENNAI, False)])) == []


def test_one_night_alert_per_login(check) -> None:  # type: ignore[no-untyped-def]
    recs = [R(i, "u", ist("2026-01-02 02:00") + i, CHENNAI, True) for i in range(3)]
    assert rules(check(recs)) == ["NIGHT"] * 3


# ---- test 3: offsets, midnight, clock changes ------------------------------------------------
def test_times_given_with_offsets(check) -> None:  # type: ignore[no-untyped-def]
    for text, expected in [
        ("2026-01-01T19:30:00Z", 1),  # 01:00 IST
        ("2026-01-01T19:29:59Z", 0),
        ("2026-01-02T01:00:00+05:30", 1),
        ("2026-01-01T14:30:00-05:00", 1),  # 19:30Z = 01:00 IST
        ("2026-01-02T04:00:01+05:30", 0),
    ]:
        got = parse_time(text, IST)
        assert isinstance(got, ParsedTime)
        assert rules(check([R(1, "u", got.ts_utc, CHENNAI, True)])).count("NIGHT") == expected, text


def test_a_burst_across_midnight_is_one_burst(check) -> None:  # type: ignore[no-untyped-def]
    base = ist("2026-01-02 23:57")
    recs = [R(i, "u", base + i * 120_000, CHENNAI, False) for i in range(6)]  # 23:57..00:07
    found = check(recs)
    assert rules(found) == ["BURST"] and len(next(iter(found))[3]) == 6


def test_a_city_pair_across_midnight(check) -> None:  # type: ignore[no-untyped-def]
    recs = [
        R(1, "u", ist("2026-01-02 23:40"), CHENNAI, True),
        R(2, "u", ist("2026-01-03 00:30"), BENGALURU, False),
    ]
    assert rules(check(recs)) == ["TWO_CITY"]


@pytest.mark.parametrize(
    ("utc_text", "expected"),
    [
        ("2026-03-29T00:59:59.999", 0),  # 00:59:59.999 GMT
        ("2026-03-29T01:00:00.000", 1),  # 02:00 BST (01:00 to 02:00 local never happened)
        ("2026-03-29T03:00:00.000", 1),  # 04:00:00.000 BST
        ("2026-03-29T03:00:00.001", 0),  # 04:00:00.001 BST
        ("2026-10-25T00:30:00.000", 1),  # 01:30 BST, first time
        ("2026-10-25T01:30:00.000", 1),  # 01:30 GMT, second time
        ("2026-10-25T03:00:00.000", 1),  # 03:00 GMT
        ("2026-10-25T03:00:00.001", 1),  # 03:00:00.001 GMT
        ("2026-10-25T04:00:00.001", 0),  # 04:00:00.001 GMT
    ],
)
def test_night_in_a_time_zone_with_clock_changes(check, utc_text: str, expected: int) -> None:  # type: ignore[no-untyped-def]
    found = check([R(1, "u", utc(utc_text), CHENNAI, True)], tz="Europe/London")
    assert rules(found).count("NIGHT") == expected


# ---- test 11 ----------------------------------------------------------------------------------
def test_the_story_the_rules_miss(check) -> None:  # type: ignore[no-untyped-def]
    """Priya logs in from Chennai at 15:00, then from Bucharest at 18:00, both successful.
    None of the three rules fires: three hours is more than one, both are daytime, no failures.
    This is the gap later phases exist for; the rules must not pretend to catch it."""
    recs = [
        R(1, "priya", ist("2026-01-02 15:00"), CHENNAI, True),
        R(2, "priya", ist("2026-01-02 18:00"), BUCHAREST, True),
    ]
    assert check(recs) == frozenset()


def _exactly_200_km(distance) -> float:  # type: ignore[no-untyped-def]
    """A longitude on the equator at which `distance` from (0, 0) is exactly 200.0 km."""
    import math

    lon = math.degrees(200.0 / 6371.0)
    for _ in range(10_000):
        d = distance(lon)
        if d == 200.0:
            return lon
        lon = math.nextafter(lon, math.inf if d < 200.0 else -math.inf)
    raise AssertionError("no longitude gives exactly 200.0 km")


def test_exactly_200_km_counts_engine() -> None:
    from engine.rules import PlacePoint, km
    from tests.rules_helpers import by_engine

    origin = PlacePoint(1, "Origin", 0.0, 0.0)
    lon = _exactly_200_km(lambda x: km(origin, PlacePoint(2, "East", 0.0, x)))
    places = {1: ("Origin", 0.0, 0.0), 2: ("East", 0.0, lon)}
    recs = [R(1, "u", T0, 1, True), R(2, "u", T0 + 1, 2, True)]
    assert rules(by_engine(recs, places, IST)) == ["TWO_CITY"]


def test_exactly_200_km_counts_slow_checker() -> None:
    from tests.reference.slow_rules import km_between
    from tests.rules_helpers import by_slow

    lon = _exactly_200_km(lambda x: km_between((0.0, 0.0), (0.0, x)))
    places = {1: ("Origin", 0.0, 0.0), 2: ("East", 0.0, lon)}
    recs = [R(1, "u", T0, 1, True), R(2, "u", T0 + 1, 2, True)]
    assert rules(by_slow(recs, places, IST)) == ["TWO_CITY"]
