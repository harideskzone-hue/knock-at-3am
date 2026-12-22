"""Phase 3 Part E10 and Phase 3.1: break the order, the API, the stream, the cache, the words
and the page on purpose, one change at a time. Every change must make a test fail.

    python tools/mutate_phase3.py [--out review/mutations_phase3_e10.txt]

Each file is restored after every mutation and checked unchanged at the end. A mutation of the
page rebuilds web/dist before its tests and once more after everything is restored.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
NODE_BIN = os.environ.get("VIZHI_NODE_BIN")  # optional: a folder with the pinned node and pnpm

API = [
    "tests/contract/test_alerts_api_phase3.py",
    "tests/unit/test_alert_order.py",
    "tests/contract/test_api_200_companies.py",
]
STREAM = ["tests/contract/test_stream.py"]
BROWSER = ["tests/e2e/test_phase3_ui.py", "tests/e2e/test_phase31_ui.py"]
P31_BROWSER = "tests/e2e/test_phase31_ui.py"
NC_UNIT = "tests/unit/test_new_country.py"
NC_API = "tests/contract/test_new_country_api.py"
NC_BROWSER = "tests/e2e/test_new_country_ui.py"
TIME_LIMIT_S = 900


@dataclass(frozen=True)
class Mutation:
    name: str
    file: str
    old: str
    new: str
    tests: tuple[str, ...]
    focus: tuple[str, ...]  # the test written for exactly this fault, run on its own as well
    page: bool = False  # web/src: rebuild the page first


MUTATIONS = [
    Mutation(
        "order reversed",
        "engine/alert_order.py",
        "sorted(assessed, key=lambda x: x.key)",
        "sorted(assessed, key=lambda x: x.key, reverse=True)",
        (*API, *BROWSER),
        ("tests/unit/test_alert_order.py::test_order_level_then_repeats_then_newest",),
    ),
    Mutation(
        "REPEATS changes the level (3 or more alerts like this make it High)",
        "engine/alert_order.py",
        "        if guessed or fast is not None:\n",
        "        if guessed or fast is not None or n >= 3:\n",
        (*API, *BROWSER),
        (
            "tests/unit/test_alert_order.py::test_repeats_count_same_user_rule_and_pair_and_never_change_the_level",
        ),
    ),
    Mutation(
        "last page dropped by the API",
        "server/api_alerts.py",
        "items=[_item(e, tz) for e in chosen[offset : offset + limit]],",
        "items=[_item(e, tz) for e in chosen[offset : offset + limit]]"
        " if offset + limit < len(chosen) or offset == 0 else [],",
        (*API, *BROWSER),
        ("tests/contract/test_api_200_companies.py",),
    ),
    Mutation(
        "last page dropped by the page (Next stops one page early)",
        "web/src/AlertCentre.tsx",
        "onClick={() => goPage(page + 1)} disabled={page >= pages}",
        "onClick={() => goPage(page + 1)} disabled={page >= pages - 1}",
        tuple(BROWSER),
        (
            "tests/e2e/test_phase3_ui.py::test_ten_companies_paged_through_the_alert_centre_equal_the_api_and_slow_checker",
        ),
        page=True,
    ),
    Mutation(
        "one rule left out (NIGHT)",
        "server/alerts_view.py",
        "    assessed = [a for items in per_user.values() for _, a, _f in items]",
        "    assessed = [a for items in per_user.values() for v, a, _f in items"
        ' if v.rule != "NIGHT"]',
        (*API, *BROWSER),
        ("tests/contract/test_api_200_companies.py",),
    ),
    Mutation(
        "stream sent before the commit (writer wakes the stream first)",
        "server/ingest.py",
        '        conn.execute("COMMIT")\n        if self.after_commit is not None:\n'
        "            self.after_commit()\n",
        "        if self.after_commit is not None:\n            self.after_commit()\n"
        '        conn.execute("COMMIT")\n',
        tuple(STREAM),
        ("tests/contract/test_stream.py::test_nothing_is_sent_before_the_commit",),
    ),
    Mutation(
        "stream sent without reading the committed state",
        "server/stream.py",
        "            if state == self._last:\n                return None\n",
        "            if False:\n                return None\n",
        tuple(STREAM),
        ("tests/contract/test_stream.py::test_nothing_is_sent_before_the_commit",),
    ),
    Mutation(
        "stale cache (key ignores alert_event)",
        "server/alerts_view.py",
        '_STATE_TABLES = ("event", "alert", "alert_event", "alert_note", "place")',
        '_STATE_TABLES = ("event", "alert", "alert_note", "place")',
        (*API, *BROWSER),
        ("tests/contract/test_alerts_api_phase3.py::test_the_cache_is_never_stale",),
    ),
    Mutation(
        "stale cache (key ignores alert_note, so merges are missed)",
        "server/alerts_view.py",
        '_STATE_TABLES = ("event", "alert", "alert_event", "alert_note", "place")',
        '_STATE_TABLES = ("event", "alert", "alert_event", "place")',
        (*API, *BROWSER),
        ("tests/contract/test_alerts_api_phase3.py::test_the_cache_is_never_stale",),
    ),
    # ---- Phase 3.1 ----
    Mutation(
        "missing success text (the GUESSED fact leaves out the successful login)",
        "engine/explain.py",
        '                f", then a successful login from {where} '
        '{gap_words(first.ts_utc - last_failure)}"',
        '                ""',
        ("tests/unit/test_explain.py", *API, P31_BROWSER),
        (
            "tests/unit/test_explain.py::test_guessed_says_the_success_and_its_seconds_after_the_last_failure",
        ),
    ),
    Mutation(
        "UTC date on the Dates tile",
        "web/src/Overview.tsx",
        "? dayRange(o.first_day, o.last_day)",
        "? dayRange(new Date(o.first_ts ?? 0).toISOString().slice(0, 10),"
        " new Date(o.last_ts ?? 0).toISOString().slice(0, 10))",
        (P31_BROWSER,),
        ("tests/e2e/test_phase31_ui.py::test_a_record_whose_utc_day_is_not_its_company_day",),
        page=True,
    ),
    Mutation(
        "canvas hit position off by 20 px",
        "web/src/DotChart.tsx",
        "y: ((e.clientY - r.top) / r.height) * H,",
        "y: ((e.clientY - r.top) / r.height) * H + 20,",
        (P31_BROWSER,),
        ("tests/e2e/test_phase31_ui.py::test_canvas_clicks_open_the_first_five_alerts",),
        page=True,
    ),
    Mutation(
        "live batches listed as files",
        "server/api_ingest.py",
        "\" FROM import_batch b WHERE b.sha256 NOT LIKE 'live:%'\"",
        '" FROM import_batch b WHERE 1"',
        ("tests/contract/test_ingest_api.py", P31_BROWSER),
        (
            "tests/contract/test_ingest_api.py::test_the_import_list_holds_files_only_and_counts_live_logins_apart",
        ),
    ),
    # ---- Step A: new-country-1 ----
    Mutation(
        "new-country 10 -> 9 earlier logins",
        "engine/new_country.py",
        "MIN_LOGINS = 10",
        "MIN_LOGINS = 9",
        (NC_UNIT, NC_API),
        (f"{NC_UNIT}::test_nine_logins_give_nothing",),
    ),
    Mutation(
        "new-country 5 -> 4 company days",
        "engine/new_country.py",
        "MIN_DAYS = 5",
        "MIN_DAYS = 4",
        (NC_UNIT, NC_API),
        (f"{NC_UNIT}::test_four_days_give_nothing",),
    ),
    Mutation(
        "new-country failures counted as history",
        "engine/new_country.py",
        "        if not r.success or r.place_id is None or r.place_id not in country_of:\n"
        "            continue\n",
        "        if r.place_id is None or r.place_id not in country_of:\n"
        "            continue\n"
        "        if not r.success:\n"
        "            count[r.user_key] = count.get(r.user_key, 0) + 1\n"
        "            continue\n",
        (NC_UNIT, NC_API),
        (f"{NC_UNIT}::test_failed_logins_are_not_history_and_not_notices",),
    ),
    Mutation(
        "new-country notices added to the required alert total",
        "server/api_alerts.py",
        "alerts=AlertCounts(\n                total=len(entries),",
        "alerts=AlertCounts(\n                total=len(entries) + len(beyond.items),",
        (NC_API, "tests/property/test_new_country_independent.py", NC_BROWSER),
        (f"{NC_API}::test_required_alerts_are_unchanged",),
    ),
]


def _env() -> dict[str, str]:
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    if NODE_BIN:
        env["PATH"] = NODE_BIN + os.pathsep + env["PATH"]
    return env


def build_page() -> None:
    subprocess.run(  # noqa: S603
        ["pnpm", "--dir", "web", "run", "build"],  # noqa: S607
        cwd=REPO,
        env=_env(),
        check=True,
        capture_output=True,
    )


def run_tests(tests: tuple[str, ...]) -> tuple[bool, str]:
    try:
        run = subprocess.run(  # noqa: S603
            [sys.executable, "-B", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *tests],
            env=_env(),
            cwd=REPO,
            capture_output=True,
            text=True,
            check=False,
            timeout=TIME_LIMIT_S,
        )
    except subprocess.TimeoutExpired:
        return False, f"TIMEOUT after {TIME_LIMIT_S} s (a hang is not a catch)"
    first = next((ln for ln in run.stdout.splitlines() if ln.startswith("FAILED")), "")
    return run.returncode != 0, first[7:140]


def run_one(m: Mutation, original: str) -> tuple[bool, str, bool, str]:
    path = REPO / m.file
    if original.count(m.old) != 1:
        raise SystemExit(f"mutation '{m.name}': text found {original.count(m.old)} times")
    path.write_text(original.replace(m.old, m.new))
    shutil.rmtree(path.parent / "__pycache__", ignore_errors=True)
    if m.page:
        build_page()
    caught, first = run_tests(m.tests)
    focused, focus_first = run_tests(m.focus)
    return caught, first, focused, focus_first


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    ap.add_argument("--only", help="run only the mutations whose name contains this text")
    args = ap.parse_args()
    chosen = [m for m in MUTATIONS if args.only is None or args.only in m.name]
    files = sorted({m.file for m in MUTATIONS})
    originals = {f: (REPO / f).read_text() for f in files}
    digests = {f: hashlib.sha256(t.encode()).hexdigest() for f, t in originals.items()}
    lines, survived = [], 0
    try:
        for m in chosen:
            try:
                failed, first, focused, focus_first = run_one(m, originals[m.file])
            finally:
                (REPO / m.file).write_text(originals[m.file])
            survived += not (failed and focused)
            lines.append(f"{'caught  ' if failed else 'SURVIVED'} | {m.name} | {first}")
            lines.append(
                f"{'caught  ' if focused else 'SURVIVED'} |   its own test alone | {focus_first}"
            )
            print(lines[-1], flush=True)
    finally:
        for f, text in originals.items():
            (REPO / f).write_text(text)
            shutil.rmtree((REPO / f).parent / "__pycache__", ignore_errors=True)
        if any(m.page for m in chosen):
            build_page()
    for f, digest in digests.items():
        assert hashlib.sha256((REPO / f).read_text().encode()).hexdigest() == digest  # noqa: S101
    report = "\n".join(lines) + f"\n\n{len(chosen) - survived} of {len(chosen)} caught\n"
    print(report)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report)
    return 1 if survived else 0


if __name__ == "__main__":
    raise SystemExit(main())
