"""Vizhi as a person uses it, against Isolation Forest, on seeds never used for tuning.

    uv run python -m evals.full_product       writes evals/results_full_product.json

evals/run.py ranks required alerts only. The product also has two fixed extra checks. Reading
order, fixed before the first run: suspected shared sources, then new-country logins that no
required rule caught, then the required alerts in order-1. Five cases a week, weeks 2 to 4.

Strict score: a case finds an attack only if at least half its records belong to that attack, so
a large group cannot win by its size. World A and B share one author: this is not independent."""

from __future__ import annotations

import json
import random
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from engine.cases import suspected_links
from engine.new_country import new_country_notices
from evals.learned import COUNTRY
from evals.run import BUDGET, week_bounds
from evals.systems import Case, Ranker, _alerts, _rr, isolation_forest, order_1
from evals.worlds import TZ, WEEKS, Company, Record, world_a, world_b

SEEDS = {"A": 20269100, "B": 20269200}
COMPANIES = 200
OUT = Path(__file__).with_name("results_full_product.json")
Row = tuple[int, int, int, int]  # found, attacks, read, read that found one


def vizhi(records: Sequence[Record], start: int, end: int) -> list[Case]:
    seen = [_rr(r) for r in records if r.ts_utc < end]
    links = [Case(frozenset(k.record_ids), k.last_ts)
             for k in suspected_links(seen) if start <= k.last_ts < end]  # fmt: skip
    in_alert = {r.id for a, _ in _alerts(records, end) for r in a.records}
    notices = [Case(frozenset({n.event_id}), n.ts_utc)
               for n in new_country_notices(seen, COUNTRY, TZ)
               if start <= n.ts_utc < end and n.event_id not in in_alert]  # fmt: skip
    links.sort(key=lambda c: -c.last_ts)
    notices.sort(key=lambda c: -c.last_ts)
    return [*links, *notices, *order_1(records, start, end)]


def strict(c: Company, rank: Ranker) -> Row:
    attack_of = {rid: a.id for a in c.attacks for rid in a.record_ids}
    found: set[int] = set()
    read = hit = 0
    for week in range(2, WEEKS + 1):
        start, end = week_bounds(week)
        for case in rank(c.records, start, end)[:BUDGET]:
            read += 1
            n = Counter(attack_of[r] for r in case.record_ids if r in attack_of)
            got = {a for a, k in n.items() if 2 * k >= len(case.record_ids)}
            hit += bool(got)
            found |= got
    return len(found), len(c.attacks), read, hit


def main() -> dict[str, object]:
    systems: dict[str, Ranker] = {
        "required alerts only, order-1": order_1,
        "Isolation Forest": isolation_forest,
        "Vizhi with its extra checks": vizhi,
    }
    out: dict[str, object] = {"seeds": SEEDS, "companies": COMPANIES, "score": "strict"}
    for w, make in (("A", world_a), ("B", world_b)):
        companies = make(SEEDS[w], COMPANIES)
        rows = {n: [strict(c, f) for c in companies] for n, f in systems.items()}
        world: dict[str, object] = {
            n: {
                "attacks_found": round(sum(r[0] for r in rs) / sum(r[1] for r in rs), 3),
                "precision": round(sum(r[3] for r in rs) / max(1, sum(r[2] for r in rs)), 3),
            }
            for n, rs in rows.items()
        }
        rng = random.Random(11)
        a, b = rows["Vizhi with its extra checks"], rows["Isolation Forest"]
        diffs = []
        for _ in range(1000):
            pick = [rng.randrange(len(a)) for _ in a]
            diffs.append(sum(a[i][0] - b[i][0] for i in pick) / sum(a[i][1] for i in pick))
        diffs.sort()
        world["Vizhi minus Isolation Forest, 95%"] = [round(diffs[25], 3), round(diffs[974], 3)]
        out[w] = world
        print(w, json.dumps(world, indent=1))
    OUT.write_text(json.dumps(out, indent=2) + "\n")
    return out


if __name__ == "__main__":
    main()
