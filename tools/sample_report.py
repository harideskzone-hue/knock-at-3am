"""Bundle item 6: import samples/sample_logins.csv into a fresh database and report the alerts:
per rule, alerts and records; every BURST alert (user, start, count); TWO_CITY alerts counted by
city pair. The slow checker is run on the same records and must agree.

    python tools/sample_report.py [--out review/sample_alerts.txt]
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from server.alerts_view import current_view  # noqa: E402
from server.db.connection import Role, connect  # noqa: E402
from server.db.migrate import migrate  # noqa: E402
from server.ingest import COMPANY_TZ, Ingestor  # noqa: E402
from server.places_seed import seed_places  # noqa: E402
from tests.reference import slow_rules  # noqa: E402


def local(ts: int) -> str:
    return datetime.fromtimestamp(ts // 1000, ZoneInfo(COMPANY_TZ)).strftime("%Y-%m-%d %H:%M:%S")


def report() -> str:
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "sample.db"
        conn = connect(db, Role.CORE)
        migrate(conn)
        seed_places(conn)
        conn.close()
        out = Ingestor(db).import_csv(
            (REPO / "samples" / "sample_logins.csv").read_bytes(), "sample_logins.csv"
        )
        conn = connect(db, Role.CORE)
        try:
            views = current_view(conn, COMPANY_TZ)
            stored = conn.execute("SELECT rule, count(*) FROM alert GROUP BY rule").fetchall()
            places = {
                r[0]: (r[1], r[2], r[3])
                for r in conn.execute("SELECT id, city, lat, lon FROM place")
            }
            recs = [
                slow_rules.Rec(r[0], r[1], r[2], r[3], bool(r[4]))
                for r in conn.execute("SELECT id, user_key, ts_utc, place_id, success FROM event")
            ]
            unknown = conn.execute("SELECT count(*) FROM event WHERE place_id IS NULL").fetchone()[
                0
            ]
        finally:
            conn.close()
    slow = slow_rules.all_rules(recs, places, COMPANY_TZ)
    fast = {
        (v.rule, v.user_key, frozenset(v.pair) if v.pair else None, frozenset(v.record_ids))
        for v in views
    }
    slow_set = {(f.rule, f.user_key, f.pair, f.record_ids) for f in slow}
    lines = [
        f"samples/sample_logins.csv, fresh database, company time zone {COMPANY_TZ}",
        f"records imported: {out.rows_ok} (rejected {out.rows_bad}, unknown city {unknown})",
        f"slow checker agrees with the engine on every group: {fast == slow_set}",
        "",
        "rule      alerts  records-in-alerts   (stored alert rows)",
    ]
    stored_n = dict(stored)
    for rule in ("BURST", "TWO_CITY", "NIGHT"):
        mine = [v for v in views if v.rule == rule]
        lines.append(
            f"{rule:<9} {len(mine):>6}  {sum(len(v.record_ids) for v in mine):>17}"
            f"   ({stored_n.get(rule, 0)})"
        )
    lines.append(f"{'total':<9} {len(views):>6}")
    distinct = len({i for v in views for i in v.record_ids})
    lines.append(f"distinct records in any alert: {distinct}")
    lines += ["", "BURST alerts (user, start in company time, failed logins):"]
    for v in sorted(
        (v for v in views if v.rule == "BURST"), key=lambda v: (v.first_ts, v.user_key)
    ):
        lines.append(f"  {v.user_key:<12} {local(v.first_ts)}  {len(v.record_ids)}")
    pairs: Counter[str] = Counter()
    for v in views:
        if v.rule == "TWO_CITY" and v.pair:
            pairs[" - ".join(sorted(places[p][0] for p in v.pair))] += 1
    lines += ["", "TWO_CITY alerts by city pair:"]
    lines += [f"  {n:>4}  {pair}" for pair, n in sorted(pairs.items(), key=lambda x: (-x[1], x[0]))]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    text = report()
    print(text)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text)


if __name__ == "__main__":
    main()
