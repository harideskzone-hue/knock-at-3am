"""Fit the learned order's weights on World A tuning seeds only (never World B, never the
reported World A seed), by grid search for the most attacks found at 5 cases a week. The
place weight is fixed at 1 (the scale); the others are non-negative.

    uv run python -m evals.fit       writes evals/fit.json; copy the winner into
                                     engine/ledger_weights.py by hand, then freeze."""

from __future__ import annotations

import itertools
import json
from pathlib import Path

from engine.ledger import Weights, alert_points, evidence
from evals.learned import COUNTRY
from evals.run import BUDGET, week_bounds
from evals.systems import POINTS, _alerts, _rr
from evals.worlds import TZ, WEEKS, world_a

TUNING_SEED = 20261001  # World A tuning seed: not the reported 20261101, never World B
GRID = [0.0, 0.25, 0.5, 1.0, 2.0, 4.0]


def main() -> None:
    companies = world_a(TUNING_SEED, 60)
    prepared = []  # per company and week: alerts as (record ids, last ts), evidence
    for c in companies:
        attack_of = {rid: a.id for a in c.attacks for rid in a.record_ids}
        weeks = []
        for week in range(2, WEEKS + 1):
            start, end = week_bounds(week)
            ev = evidence([_rr(r) for r in c.records if r.ts_utc < end], POINTS, COUNTRY, TZ)
            alerts = [([r.id for r in a.records], t, a.id) for a, t in _alerts(c.records, end)
                      if start <= t < end]  # fmt: skip
            weeks.append((alerts, ev))
        prepared.append((attack_of, len(c.attacks), weeks))
    results: list[tuple[int, int, list[float]]] = []
    for t, s, f in itertools.product(GRID, GRID, GRID):
        w = Weights(1.0, t, s, f)
        found = planted = 0
        for attack_of, n, weeks in prepared:
            hit: set[int] = set()
            for alerts, ev in weeks:
                order = sorted(alerts, key=lambda a: (-alert_points(a[0], ev, w)[0], -a[1], a[2]))
                for ids, _t, _i in order[:BUDGET]:
                    hit |= {attack_of[r] for r in ids if r in attack_of}
            found += len(hit)
            planted += n
        results.append((found, planted, [1.0, t, s, f]))
    results.sort(key=lambda r: (-r[0], sum(r[2])))
    rows = [{"weights": w, "found": fd, "planted": pl} for fd, pl, w in results]
    out = {"tuning_seed": TUNING_SEED, "companies": 60, "grid": GRID, "best": rows[0],
           "top10": rows[:10]}  # fmt: skip
    Path(__file__).with_name("fit.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out["best"]))


if __name__ == "__main__":
    main()
