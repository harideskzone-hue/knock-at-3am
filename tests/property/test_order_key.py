"""Test 7: any shuffle of the same records sorts to the same order, identical records included."""

import random

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from engine.ordering import OrderKey, assign_order_keys

Record = tuple[int, str, str, bool]

text = st.text(alphabet=st.characters(min_codepoint=0x20, blacklist_categories=["Cs"]), max_size=6)
records = st.tuples(st.integers(0, 4), text, text, st.booleans())
# Few distinct values so identical records are common.
small = st.tuples(
    st.integers(0, 2), st.sampled_from(["a", "b"]), st.sampled_from(["x", "y"]), st.booleans()
)


def ordered(recs: list[Record]) -> list[tuple[OrderKey, Record]]:
    keys = assign_order_keys(recs)
    return sorted(zip(keys, recs, strict=True), key=lambda p: p[0])


@settings(max_examples=300, deadline=None)
@given(st.lists(small, max_size=40), st.randoms(use_true_random=False))
def test_any_shuffle_sorts_to_the_same_sequence(recs: list[Record], rnd: random.Random) -> None:
    shuffled = list(recs)
    rnd.shuffle(shuffled)
    a = ordered(recs)
    b = ordered(shuffled)
    # Same keys in the same positions, and identical records are interchangeable.
    assert [k for k, _ in a] == [k for k, _ in b]
    assert [r for _, r in a] == [r for _, r in b]


@settings(max_examples=200, deadline=None)
@given(st.lists(records, max_size=30))
def test_keys_are_unique_even_for_identical_records(recs: list[Record]) -> None:
    keys = assign_order_keys(recs)
    assert len(set(keys)) == len(keys)


@settings(max_examples=200, deadline=None)
@given(st.lists(small, min_size=1, max_size=30))
def test_occurrence_counts_identical_records_from_zero(recs: list[Record]) -> None:
    keys = assign_order_keys(recs)
    for rec in set(recs):
        occ = sorted(k.occurrence for k, r in zip(keys, recs, strict=True) if r == rec)
        assert occ == list(range(recs.count(rec)))


@settings(max_examples=300, deadline=None)
@given(st.lists(records, min_size=2, max_size=30))
def test_text_form_orders_like_the_keys_and_round_trips(recs: list[Record]) -> None:
    keys = assign_order_keys(recs)
    assert sorted(keys) == sorted(keys, key=lambda k: k.encode())
    for k in keys:
        assert OrderKey.decode(k.encode()) == k


@settings(max_examples=200, deadline=None)
@given(records, records, records)
def test_total_order_laws(a: Record, b: Record, c: Record) -> None:
    x, y, z = (OrderKey(*r, occurrence=0) for r in (a, b, c))
    assert (x <= y) or (y <= x)  # total
    if x <= y and y <= x:
        assert x == y  # antisymmetric
    if x <= y and y <= z:
        assert x <= z  # transitive


def test_comparison_order_is_time_user_city_success_occurrence() -> None:
    base = dict(ts_utc=10, user_key="b", city_raw="m", success=True, occurrence=1)
    assert OrderKey(**{**base, "ts_utc": 9}) < OrderKey(**base)  # type: ignore[arg-type]
    assert OrderKey(**{**base, "user_key": "a"}) < OrderKey(**base)  # type: ignore[arg-type]
    assert OrderKey(**{**base, "city_raw": "l"}) < OrderKey(**base)  # type: ignore[arg-type]
    assert OrderKey(**{**base, "success": False}) < OrderKey(**base)  # type: ignore[arg-type]
    assert OrderKey(**{**base, "occurrence": 0}) < OrderKey(**base)  # type: ignore[arg-type]
    # time dominates everything after it
    assert OrderKey(ts_utc=9, user_key="z", city_raw="z", success=True, occurrence=9) < OrderKey(
        **base  # type: ignore[arg-type]
    )


def test_invalid_keys_are_rejected() -> None:
    with pytest.raises(ValueError):
        OrderKey(ts_utc=-1, user_key="u", city_raw="c", success=True, occurrence=0)
    with pytest.raises(ValueError):
        OrderKey(ts_utc=1, user_key="u\x1fv", city_raw="c", success=True, occurrence=0)
    with pytest.raises(ValueError):
        OrderKey(ts_utc=1, user_key="u", city_raw="c", success=True, occurrence=-1)
    with pytest.raises(TypeError):
        OrderKey(ts_utc=1, user_key="u", city_raw="c", success=1, occurrence=0)  # type: ignore[arg-type]
