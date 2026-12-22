"""samples/messy_logins.csv: made-up rows covering every kind of rejection. Counts are stated
here, in tools/make_messy_sample.py and in the README, and must agree."""

from __future__ import annotations

import re
import runpy
from pathlib import Path

from server.db.connection import Role, connect
from server.ingest import Ingestor
from server.places_seed import seed_places

REPO = Path(__file__).resolve().parents[2]
EXPECTED = {"records": 42, "accepted": 25, "rejected": 17, "skipped": 0, "unknown_city": 2}
REASONS = [
    "expected 4 fields but found 3",
    "blank line",
    "quote appears inside",
    "user is empty",
    "control character",
    "invisible or direction-changing",
    "longer than 256",
    "not a real date",
    "not a recognised time",
    "success value",
    "city is empty",
    "offset outside",
    "before 1970",
    "expected 4 fields but found 5",
]


def test_the_file_matches_its_generator_and_the_readme_states_the_counts() -> None:
    gen = runpy.run_path(str(REPO / "tools" / "make_messy_sample.py"))
    assert gen["EXPECTED"] == EXPECTED
    text = "user,time,city,success\n" + "\n".join(gen["rows"]) + "\n"
    assert (REPO / "samples" / "messy_logins.csv").read_bytes() == text.encode()
    readme = (REPO / "README.md").read_text()
    section = readme[readme.index("messy_logins.csv") :]
    for number in EXPECTED.values():
        assert re.search(rf"\b{number}\b", section[:1500]), number


def test_expected_counts_and_every_reason(db_path: Path) -> None:
    conn = connect(db_path, Role.CORE)
    seed_places(conn)
    conn.close()
    out = Ingestor(db_path).import_csv(
        (REPO / "samples" / "messy_logins.csv").read_bytes(), "m.csv"
    )
    assert {
        "records": out.records,
        "accepted": out.rows_ok,
        "rejected": out.rows_bad,
        "skipped": out.rows_skipped,
        "unknown_city": out.unknown_city,
    } == EXPECTED
    conn = connect(db_path, Role.CORE)
    try:
        reasons = [r[0] for r in conn.execute("SELECT reason FROM rejected_row")]
        names = {r[0] for r in conn.execute("SELECT user_name FROM event")}
        identical = conn.execute(
            "SELECT count(*) FROM event WHERE user_key='ravi' AND city_raw='Madurai'"
        ).fetchone()[0]
    finally:
        conn.close()
    for needle in REASONS:
        assert any(needle in r for r in reasons), needle
    assert "<img src=x onerror=alert(1)>" in names  # hostile name stored as plain text
    assert '=HYPERLINK("http://evil.example","click")' in names
    assert identical == 5  # five identical failures, all kept
