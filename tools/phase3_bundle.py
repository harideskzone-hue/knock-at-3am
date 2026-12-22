"""Assemble review/phase3_bundle.md: the Phase 3.1 report (review/phase31_report.md), the
Phase 3 report it follows (review/phase3_report.md), the saved outputs, then every file added
or changed since the end of Phase 2, in full.

    python tools/phase3_bundle.py [--since 11b647a]
"""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
REVIEW = REPO / "review"
OUTPUTS = [
    ("Phase 3.1 clean clone: make setup and make check", "clean_clone_phase31.txt"),
    ("Phase 3.1 mutations (tools/mutate_phase3.py, 13)", "mutations_phase31.txt"),
    ("Phase 3.1 rule mutations (tools/mutate_rules.py)", "mutations.txt"),
    ("Phase 3.1 live: request sent -> alert on screen", "measure_live_ui.txt"),
    ("Phase 3.1 sample order: counts, first 15 alerts, facts", "sample_order_phase31.txt"),
    ("Phase 3.1 seen failing first: explain (unit)", "red_phase31_explain.txt"),
    ("Phase 3.1 seen failing first: fact and headline (API)", "red_phase31_fact_api.txt"),
    ("Phase 3.1 seen failing first: company days and window (API)", "red_phase31_window_api.txt"),
    ("Phase 3.1 seen failing first: detail words (API)", "red_phase31_detail_api.txt"),
    ("Phase 3.1 seen failing first: import list (API)", "red_phase31_imports_api.txt"),
    ("Phase 3.1 seen failing first: browser", "red_phase31_ui.txt"),
    ("Phase 3 clean clone: make setup and make check", "clean_clone_phase3.txt"),
    ("Attack measurements (A2)", "measure_attack.txt"),
    ("API measurements (C)", "measure_api.txt"),
    ("Import measurement (100,000 rows)", "measure_phase3.txt"),
    ("Rule mutations (A2, tools/mutate_rules.py)", "mutations_phase3.txt"),
    ("Phase 3 mutations (E10, tools/mutate_phase3.py)", "mutations_phase3_e10.txt"),
    ("Sample order: counts and the first 15 alerts", "sample_order_phase3.txt"),
    ("Seen failing first: A1", "red_phase3_a1.txt"),
    ("Seen failing first: A2, A3, A4", "red_phase3_a234.txt"),
    ("Seen failing first: order", "red_phase3_order.txt"),
    ("Seen failing first: API", "red_phase3_api.txt"),
]
LANG = {".py": "python", ".ts": "ts", ".tsx": "tsx", ".css": "css", ".json": "json",
        ".md": "markdown", ".yaml": "yaml", ".sb": "scheme", ".html": "html"}  # fmt: skip


def changed(since: str) -> list[str]:
    out = subprocess.run(  # noqa: S603
        ["git", "diff", "--name-status", since, "HEAD"],  # noqa: S607
        cwd=REPO, capture_output=True, text=True, check=True,
    ).stdout  # fmt: skip
    return [line for line in out.splitlines() if line]


def fence(text: str) -> str:
    ticks = "```"
    while ticks in text:
        ticks += "`"
    return ticks


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="11b647a")
    args = ap.parse_args()
    parts = [(REVIEW / "phase31_report.md").read_text().rstrip() + "\n"]
    parts.append("\n# The Phase 3 report this follows\n\n")
    parts.append((REVIEW / "phase3_report.md").read_text().rstrip() + "\n")
    parts.append("\n# Saved outputs\n")
    for title, name in OUTPUTS:
        path = REVIEW / name
        body = path.read_text() if path.is_file() else f"(missing: review/{name})\n"
        f = fence(body)
        parts.append(f"\n## {title}\n\n`review/{name}`\n\n{f}text\n{body.rstrip()}\n{f}\n")
    parts.append(f"\n# Every new or changed file since {args.since}, in full\n")
    for line in changed(args.since):
        status, name = line.split("\t", 1)
        if status.startswith("D"):
            parts.append(f"\n## {name} (deleted)\n")
            continue
        name = name.split("\t")[-1]
        text = (REPO / name).read_text()
        f = fence(text)
        lang = LANG.get(Path(name).suffix, "")
        kind = "new" if status.startswith("A") else "changed"
        parts.append(f"\n## {name} ({kind})\n\n{f}{lang}\n{text.rstrip()}\n{f}\n")
    out = REVIEW / "phase3_bundle.md"
    out.write_text("".join(parts))
    print(f"{out.relative_to(REPO)}: {out.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
