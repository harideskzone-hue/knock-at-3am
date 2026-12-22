"""Phase 3 report: the sample's order. Imports samples/sample_logins.csv through the real import
into a fresh database, then reads GET /api/alerts (worst first) and prints the counts per level
and rule and the first 15 alerts with their facts (Phase 3.1) and reasons.

    python tools/sample_order.py [--out review/sample_order_phase3.txt]
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server.api_alerts import build_alert_router  # noqa: E402
from server.ingest import COMPANY_TZ, Ingestor  # noqa: E402
from server.places_seed import seed_places  # noqa: E402
from tests.db_helpers import new_db  # noqa: E402

SAMPLE = REPO / "samples" / "sample_logins.csv"


def report() -> str:
    with tempfile.TemporaryDirectory() as tmp:
        db = new_db(Path(tmp))
        from server.db.connection import Role, connect

        conn = connect(db, Role.CORE)
        try:
            seed_places(conn)
        finally:
            conn.close()
        Ingestor(db).import_csv(SAMPLE.read_bytes(), SAMPLE.name)
        app = FastAPI()
        app.include_router(build_alert_router(db, COMPANY_TZ))
        with TestClient(app) as client:
            items = []
            offset = 0
            while True:
                body = client.get("/api/alerts", params={"limit": 500, "offset": offset}).json()
                items += body["items"]
                offset += 500
                if offset >= body["total"]:
                    break
    by = Counter((i["level"], i["rule"]) for i in items)
    lines = [f"{body['order_version']}: {body['order_note']}", f"alerts: {len(items)}", ""]
    for level in ("High", "Medium", "Low"):
        n = sum(v for (lv, _), v in by.items() if lv == level)
        rules = ", ".join(f"{r} {v}" for (lv, r), v in sorted(by.items()) if lv == level)
        lines.append(f"{level:<6} {n:>4}  ({rules})")
    lines += ["", "First 15, worst first:"]
    for i in items[:15]:
        lines.append(
            f"{i['position']:>3}. {i['level']:<6} {i['user_name']:<10} {i['rule']:<8} "
            f"{i['last_local']}  repeats {i['repeats']}  | {i['reason']}"
        )
        lines.append(f"       fact: {i['fact']}")
        for r in i["reasons"]:
            lines.append(f"       - {r}")
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=REPO / "review" / "sample_order_phase3.txt")
    args = ap.parse_args()
    text = report()
    args.out.write_text(text)
    print(text, end="")


if __name__ == "__main__":
    main()
