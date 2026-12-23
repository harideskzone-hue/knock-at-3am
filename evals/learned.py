"""Phase 5 in the lab: the learned order ranks the same required alerts as order-1, by the
points of each alert's strongest login (engine/ledger.py), then newest first. Weights are
fitted on World A tuning seeds only (evals/fit.py), frozen in engine/ledger_weights.py, then
World B is scored once."""

from __future__ import annotations

from collections.abc import Sequence

from engine.ledger import Weights, alert_points, evidence
from evals.systems import POINTS, Case, _alerts, _rr
from evals.worlds import PLACES, TZ, Record

COUNTRY = {i: country for i, (_c, country, _a, _b) in PLACES.items()}


def ranked(records: Sequence[Record], start: int, end: int, w: Weights) -> list[Case]:
    upto = [r for r in records if r.ts_utc < end]
    ev = evidence([_rr(r) for r in upto], POINTS, COUNTRY, TZ)
    scored = []
    for a, last in _alerts(records, end):
        if not start <= last < end:
            continue
        ids = [r.id for r in a.records]
        pts, _ = alert_points(ids, ev, w)
        scored.append((-pts, -last, a.id, Case(frozenset(ids), last)))
    return [c for *_k, c in sorted(scored, key=lambda x: x[:3])]


def ranker(w: Weights):  # type: ignore[no-untyped-def]
    def rank(records: Sequence[Record], start: int, end: int) -> list[Case]:
        return ranked(records, start, end, w)

    return rank
