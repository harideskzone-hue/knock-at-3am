"""Phase 4 evaluation lab: labels never reach a system, the Isolation Forest sees only the past,
the worlds are fixed and different, and one command writes the results file."""

from __future__ import annotations

import json
import random
from dataclasses import fields, replace
from pathlib import Path

from evals import run
from evals.iforest import IsolationForest
from evals.systems import SYSTEMS, features, isolation_forest
from evals.worlds import Attack, Record, world_a, world_b


def test_records_carry_no_label() -> None:
    assert [f.name for f in fields(Record)] == ["id", "user", "ts_utc", "place_id", "success"]


def test_rankings_do_not_change_when_the_labels_do() -> None:
    c = world_a(run.SEEDS["A"], 2)[1]
    start, end = run.week_bounds(3)
    before = {n: r(c.records, start, end) for n, r in SYSTEMS.items()}
    rng = random.Random(1)
    c.attacks = [
        replace(a, family="x", record_ids=tuple(rng.sample([r.id for r in c.records], 3)))
        for a in c.attacks
    ] + [Attack(99, "y", ("p0",), (1, 2), 2)]
    assert {n: r(c.records, start, end) for n, r in SYSTEMS.items()} == before


def test_the_forest_sees_only_the_past() -> None:
    c = world_b(run.SEEDS["B"], 1)[0]
    start, end = run.week_bounds(2)
    upto = [r for r in c.records if r.ts_utc < end]
    assert isolation_forest(c.records, start, end) == isolation_forest(upto, start, end)
    f_all, f_upto = features(c.records), features(upto)
    assert all(f_all[r.id] == f_upto[r.id] for r in upto)


def test_worlds_are_fixed_and_different() -> None:
    a1, a2 = world_a(run.SEEDS["A"], 3), world_a(run.SEEDS["A"], 3)
    assert [c.records for c in a1] == [c.records for c in a2]
    b = world_b(run.SEEDS["B"], 3)
    assert run.SEEDS["A"] != run.SEEDS["B"]
    fam_a = {a.family for c in world_a(run.SEEDS["A"], 30) for a in c.attacks}
    fam_b = {a.family for c in world_b(run.SEEDS["B"], 30) for a in c.attacks}
    assert len(fam_b - fam_a) >= 3, (fam_a, fam_b)
    assert {"night shift"} <= {k for c in world_b(run.SEEDS["B"], 30) for k in c.harmless}
    kinds_a = {k for c in world_a(run.SEEDS["A"], 30) for k in c.harmless}
    assert kinds_a == {"trip abroad", "VPN", "night work", "forgotten password"}
    assert b[0].records != a1[0].records


def test_the_forest_ranks_an_outlier_first() -> None:
    rng = random.Random(3)
    pts = [(rng.gauss(0, 1), rng.gauss(0, 1)) for _ in range(500)]
    f = IsolationForest(trees=50, sample=128, seed=1).fit(pts)
    assert f.score((8.0, 8.0)) > max(f.score(p) for p in pts[:50])


def test_one_command_writes_the_results(tmp_path: Path) -> None:
    out = tmp_path / "results.json"
    run.main(["--companies", "3", "--out", str(out)])
    r = json.loads(out.read_text())
    assert r["world_C"].startswith("not run")
    assert set(r["worlds"]) == {"A", "B"}
    for w in r["worlds"].values():
        names = [s["system"] for s in w["systems"]]
        assert names == [*SYSTEMS, run.LEARNED]
        assert set(w["learned_minus_order_1"]) == {"difference", "ci95", "passed"}
        for s in w["systems"]:
            for k in ("attacks_found_share", "recall_visible", "precision"):
                assert set(s[k]) == {"value", "ci95"}
            assert s["counts"]["read"] <= 3 * 3 * run.BUDGET
