"""Phase 3 Part B: on the 200 generated companies, the engine's order "order-1" and the slow
version agree on every alert's level and facts AND on the whole order. Totals are printed and
required to be non-trivial."""

from __future__ import annotations

import random
from collections import Counter

from tests.order_helpers import by_engine, by_slow
from tests.property.test_rules_agreement import company
from tests.reference import slow_rules
from tests.reference.slow_order import ViewAlert
from tests.reference.slow_rules import Rec


def test_engine_and_slow_order_agree_on_200_companies(capsys) -> None:  # type: ignore[no-untyped-def]
    rng = random.Random(20261223)  # noqa: S311 - test data (same companies as test 4)
    levels: Counter[str] = Counter()
    facts: Counter[str] = Counter()
    for n in range(200):
        recs, places, tz = company(rng, n)
        events = {r.id: Rec(r.id, r.user, r.ts, r.place, r.ok) for r in recs}
        found = slow_rules.all_rules(list(events.values()), places, tz)
        ordered = sorted(found, key=lambda f: (f.rule, f.user_key, sorted(f.record_ids)))
        alerts = [
            ViewAlert(i, f.rule, f.user_key, f.pair, f.record_ids)
            for i, f in enumerate(ordered, start=1)
        ]
        fast, slow = by_engine(alerts, events, places), by_slow(alerts, events, places)
        assert fast == slow, f"company {n}"
        for _id, level, guessed, too_fast, two_rules, repeats in fast:
            levels[level] += 1
            facts["GUESSED"] += bool(guessed)
            facts["TOO_FAST"] += too_fast
            facts["TWO_RULES"] += two_rules
            facts["REPEATS>1"] += repeats > 1
    with capsys.disabled():
        print(f"\norder agreement: levels {dict(levels)}, facts {dict(facts)}")
    assert min(levels.values()) >= 50 and len(levels) == 3
    assert min(facts.values()) >= 20, facts
