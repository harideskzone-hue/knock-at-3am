"""Run the same order cases through the engine and the slow version, in one common shape."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

from tests.reference import slow_order
from tests.reference.slow_order import ViewAlert
from tests.reference.slow_rules import Rec

Places = Mapping[int, tuple[str, float, float]]
Shape = tuple[int, str, frozenset[int], bool, bool, int]  # id, level, guessed_by, fast, 2 rules, n


def by_slow(alerts: Sequence[ViewAlert], events: Mapping[int, Rec], places: Places) -> list[Shape]:
    return [
        (p.id, p.level, p.guessed_by, p.too_fast_kmh is not None, p.two_rules, p.repeats)
        for p in slow_order.place_all(alerts, events, places)
    ]


def engine_inputs(alerts: Sequence[ViewAlert], events: Mapping[int, Rec], places: Places):  # type: ignore[no-untyped-def]
    from engine.alert_order import OrderInput
    from engine.alerts import Rule
    from engine.rules import PlacePoint, RuleRecord

    def rr(e: Rec) -> RuleRecord:
        return RuleRecord(e.id, e.user_key, e.ts_utc, e.place_id, e.success, f"city{e.place_id}")

    successes = {
        u: sorted(
            (rr(e) for e in events.values() if e.user_key == u and e.success),
            key=lambda r: (r.ts_utc, r.id),
        )
        for u in {a.user_key for a in alerts}
    }
    inputs = [
        OrderInput(
            id=a.id,
            rule=Rule(a.rule),
            user_key=a.user_key,
            user_name=a.user_key,
            pair=tuple(sorted(a.pair)) if a.pair else None,  # type: ignore[arg-type]
            records=tuple(
                sorted((rr(events[i]) for i in a.record_ids), key=lambda r: (r.ts_utc, r.id))
            ),
            nearby_successes=tuple(successes[a.user_key]) if a.rule == "BURST" else (),
        )
        for a in alerts
    ]
    points = {i: PlacePoint(i, c, lat, lon) for i, (c, lat, lon) in places.items()}
    return inputs, points


def by_engine(
    alerts: Sequence[ViewAlert], events: Mapping[int, Rec], places: Places
) -> list[Shape]:
    from engine.alert_order import place_alerts

    inputs, points = engine_inputs(alerts, events, places)
    return [
        (p.id, p.level, frozenset(p.guessed_by), p.too_fast_kmh is not None, p.two_rules, p.repeats)
        for p in place_alerts(inputs, points, "Asia/Kolkata")
    ]


CHECKERS: Mapping[str, Callable[[Sequence[ViewAlert], Mapping[int, Rec], Places], list[Shape]]] = {
    "engine": by_engine,
    "slow": by_slow,
}
