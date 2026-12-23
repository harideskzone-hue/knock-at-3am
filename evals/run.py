"""Evaluation lab, one command (Phase 4):

    uv run python -m evals.run            writes evals/results.json

A person reads the top 5 cases of each week (weeks 2 to 4). Measured per system and world:
the share of all planted attacks found (recall), the same for visible attacks only, and
precision (read cases that hold an attack record). 95% intervals come from resampling whole
companies (1,000 resamples, fixed seed). World C is not run (no separate author yet)."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from engine.ledger_weights import FROZEN
from engine.rules import km
from evals.learned import ranker
from evals.systems import POINTS, SYSTEMS, Ranker
from evals.worlds import START, WEEKS, ZONE, Attack, Company, Record, world_a, world_b

BUDGET = 5  # cases read a week
SEEDS = {"A": 20261101, "B": 20261202}  # fixed, separate
OUT = Path(__file__).with_name("results.json")
NIGHT = range(1, 4)  # 01:00 to 03:59 company time


def week_bounds(week: int) -> tuple[int, int]:
    day = 7 * 24 * 3_600_000
    start = int(START.timestamp() * 1000) + (week - 1) * day
    return start, start + day


def visible(c: Company, a: Attack) -> bool:
    """Defined before the run: some record differs from the person's past 30 days in city, hour
    band, speed or failures."""
    from datetime import datetime

    by_id = {r.id: r for r in c.records}
    for rid in a.record_ids:
        r = by_id[rid]
        past = [p for p in c.records if p.user == r.user and r.ts_utc - 30 * 86_400_000 <= p.ts_utc
                < r.ts_utc and p.id not in a.record_ids]  # fmt: skip
        ok = [p for p in past if p.success]
        if r.place_id not in {p.place_id for p in ok}:
            return True
        hour = datetime.fromtimestamp(r.ts_utc / 1000, ZONE).hour
        if hour in NIGHT and not any(
            datetime.fromtimestamp(p.ts_utc / 1000, ZONE).hour in NIGHT for p in ok
        ):
            return True
        if past and past[-1].place_id and r.place_id and past[-1].place_id != r.place_id:
            hours = max((r.ts_utc - past[-1].ts_utc) / 3_600_000, 1 / 3600)
            if km(POINTS[past[-1].place_id], POINTS[r.place_id]) / hours > 1000:
                return True
        if sum(1 for p in [*past, r] if not p.success and r.ts_utc - p.ts_utc <= 600_000) >= 3:
            return True
    return False


@dataclass
class Tally:
    read: int = 0
    read_hit: int = 0
    attacks: int = 0
    found: int = 0
    visible: int = 0
    visible_found: int = 0
    by_family: Counter[str] = field(default_factory=Counter)
    found_by_family: Counter[str] = field(default_factory=Counter)


def score(c: Company, rank: Ranker) -> Tally:
    t = Tally()
    attack_of = {rid: a.id for a in c.attacks for rid in a.record_ids}
    found: set[int] = set()
    records: Sequence[Record] = c.records  # the system gets records only, never c.attacks
    for week in range(2, WEEKS + 1):
        start, end = week_bounds(week)
        for case in rank(records, start, end)[:BUDGET]:
            t.read += 1
            hits = {attack_of[r] for r in case.record_ids if r in attack_of}
            t.read_hit += bool(hits)
            found |= hits
    for a in c.attacks:
        v = visible(c, a)
        t.attacks += 1
        t.visible += v
        t.by_family[a.family] += 1
        if a.id in found:
            t.found += 1
            t.visible_found += v
            t.found_by_family[a.family] += 1
    return t


def ratio(ts: Sequence[Tally], num: str, den: str) -> float | None:
    d = sum(getattr(t, den) for t in ts)
    return None if d == 0 else sum(getattr(t, num) for t in ts) / d


def interval(ts: Sequence[Tally], num: str, den: str, rng: random.Random) -> list[float] | None:
    vals = []
    for _ in range(1000):
        pick = [ts[rng.randrange(len(ts))] for _ in ts]
        v = ratio(pick, num, den)
        if v is not None:
            vals.append(v)
    if not vals:
        return None
    vals.sort()
    return [round(vals[int(0.025 * len(vals))], 4), round(vals[int(0.975 * len(vals)) - 1], 4)]


def measure(name: str, ts: list[Tally], rng: random.Random) -> dict[str, object]:
    def m(num: str, den: str) -> dict[str, object]:
        v = ratio(ts, num, den)
        return {"value": None if v is None else round(v, 4), "ci95": interval(ts, num, den, rng)}

    fam = Counter[str]()
    got = Counter[str]()
    for t in ts:
        fam.update(t.by_family)
        got.update(t.found_by_family)
    return {
        "system": name,
        "attacks_found_share": m("found", "attacks"),
        "recall_visible": m("visible_found", "visible"),
        "precision": m("read_hit", "read"),
        "counts": {
            k: sum(getattr(t, k) for t in ts)
            for k in ("read", "read_hit", "attacks", "found", "visible", "visible_found")
        },  # fmt: skip
        "found_by_family": {f: f"{got[f]} of {fam[f]}" for f in sorted(fam)},
    }


LEARNED = "learned order (ledger-1, frozen weights)"
ALL_SYSTEMS: dict[str, Ranker] = {**SYSTEMS, LEARNED: ranker(FROZEN)}
ORDER_1 = "order-1 (three rules, fixed order)"


def gate(fixed: list[Tally], learned: list[Tally], rng: random.Random) -> dict[str, object]:
    """Phase 5 gate: learned minus order-1, attacks found at 5 cases a week, paired by company,
    95% interval from 1,000 resamples of whole companies. Passes only if the low end is > 0."""
    pairs = list(zip(fixed, learned, strict=True))

    def diff(ps: list[tuple[Tally, Tally]]) -> float:
        planted = sum(a.attacks for a, _ in ps)
        return (sum(b.found for _, b in ps) - sum(a.found for a, _ in ps)) / max(planted, 1)

    vals = sorted(diff([pairs[rng.randrange(len(pairs))] for _ in pairs]) for _ in range(1000))
    lo, hi = vals[25], vals[974]
    return {"difference": round(diff(pairs), 4), "ci95": [round(lo, 4), round(hi, 4)],
            "passed": lo > 0}  # fmt: skip


def fingerprint() -> str:
    h = hashlib.sha256()
    root = Path(__file__).resolve().parents[1]
    for p in sorted([*root.glob("engine/*.py"), *root.glob("evals/*.py")]):
        h.update(p.name.encode() + p.read_bytes())
    return h.hexdigest()[:16]


def main(argv: list[str] | None = None) -> dict[str, object]:
    ap = argparse.ArgumentParser()
    ap.add_argument("--companies", type=int, default=200)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    started = time.perf_counter()
    worlds = {"A": world_a(SEEDS["A"], args.companies), "B": world_b(SEEDS["B"], args.companies)}
    result: dict[str, object] = {
        "what": "Phase 4 evaluation lab: made-up companies, top 5 cases read a week, weeks 2-4",
        "seeds": SEEDS,
        "companies_per_world": args.companies,
        "budget_cases_per_week": BUDGET,
        "code_fingerprint": fingerprint(),
        "learned_weights": {
            "place": FROZEN.place,
            "time": FROZEN.time,
            "speed": FROZEN.speed,
            "failures": FROZEN.failures,
            "fitted_on": "World A tuning seed 20261001 only (evals/fit.json)",
        },
        "phase5_gate": "learned order beats order-1 on World B with the 95% interval of the "
        "difference above zero",
        "world_C": "not run: no separately written generator exists yet (blueprint section 11)",
        "notes": [
            "World A is for tuning; World B is a second generator with different behaviour and "
            "attack families. Both were written by the same author: World B is not independent.",
            "Labels never reach a system: rankers get the records only.",
            "Isolation Forest is trained only on records before the week it ranks, with features "
            "from each person's earlier records only.",
            "An attack is visible if a record differs from the person's past 30 days in city, "
            "hour band, speed or failures; every attack is counted, visible or not.",
            "Intervals: 95%, 1,000 resamples of whole companies.",
        ],
        "worlds": {},
    }
    for w, companies in worlds.items():
        rng = random.Random(7)
        harmless = Counter[str]()
        for c in companies:
            harmless.update(c.harmless)
        result["worlds"][w] = {  # type: ignore[index]
            "records": sum(len(c.records) for c in companies),
            "attacks": sum(len(c.attacks) for c in companies),
            "harmless_planted": dict(sorted(harmless.items())),
        }
        tallies = {n: [score(c, r) for c in companies] for n, r in ALL_SYSTEMS.items()}
        world = result["worlds"][w]  # type: ignore[index]
        world["systems"] = [measure(n, t, rng) for n, t in tallies.items()]
        world["learned_minus_order_1"] = gate(tallies[ORDER_1], tallies[LEARNED], random.Random(11))
    result["seconds"] = round(time.perf_counter() - started, 1)
    args.out.write_text(json.dumps(result, indent=2) + "\n")
    return result


if __name__ == "__main__":
    r = main()
    for w, d in r["worlds"].items():  # type: ignore[attr-defined]
        for s in d["systems"]:
            print(w, s["system"], s["attacks_found_share"], s["precision"])
        print(w, "learned minus order-1:", d["learned_minus_order_1"])
