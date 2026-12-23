"""Judge Challenge (Phase 8): run a made-up scenario through the real import and the real rules,
on a temporary copy of the database. The main database is only read (SQLite's backup API, one
consistent snapshot); every write goes to the copy, which is deleted afterwards (D87).

"Three rules alone" is the required alerts that hold a scenario record. "Vizhi" is those plus
the new-country-1 notices on a scenario record and the suspected shared sources (engine/cases.py)
that hold a scenario record; a link is only "suspected", never proof. Nothing is hard-coded:
each answer is read back from the copy after the import."""

from __future__ import annotations

import csv
import io
import json
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from engine.alerts import Rule
from engine.cases import link_reason, suspected_links
from engine.events import make_user_key
from engine.explain import plain_reason
from engine.new_country import new_country_notices, notice_text
from engine.rules import RuleRecord
from engine.scenario import Change, Scenario, account_names, rows, single_changes
from server.alerts_view import assess_users
from server.db.connection import Role, connect
from server.ingest import Ingestor

MAX_CHANGE_RUNS = 40  # runs spent looking for the smallest change that would be caught


@dataclass(frozen=True, slots=True)
class Raised:
    kind: str  # "alert", "notice" or "link"
    rule: str  # BURST, TWO_CITY, NIGHT, new-country-1 or suspected-link
    level: str | None  # High, Medium or Low; None for a notice
    user_name: str
    text: str  # the ranking fact, or the notice text
    reasons: tuple[str, ...]
    user_key: str
    first_ts: int
    last_ts: int
    records: int


@dataclass(frozen=True, slots=True)
class Line:
    line_no: int
    raw_text: str
    local: str
    user_name: str
    city: str
    success: bool


@dataclass
class Outcome:
    lines: list[Line]
    rejected: list[str]  # "line N: reason"
    rules: list[Raised]  # three rules alone
    notices: list[Raised]  # new-country-1
    links: list[Raised] = field(default_factory=list)  # suspected shared sources
    took_ms: float = 0.0
    changes: list[tuple[str, str, list[str]]] = field(default_factory=list)  # setting, words, by
    change_runs: int = 0
    change_search_ms: float = 0.0

    @property
    def rules_caught(self) -> bool:
        return bool(self.rules)

    @property
    def vizhi_caught(self) -> bool:
        return bool(self.rules or self.notices or self.links)


def scenario_csv(s: Scenario) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["user", "time", "city", "success"])
    for r in rows(s):
        w.writerow([r.user, r.time, r.city, "true" if r.success else "false"])
    return buf.getvalue().encode()


def _snapshot(main_db: Path, into: Path) -> None:
    src = connect(main_db, Role.CORE, create=False)
    dst = connect(into, Role.CORE)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def _run_on(copy: Path, s: Scenario, tz: str) -> Outcome:
    Ingestor(copy, company_tz=tz).import_csv(scenario_csv(s), "challenge.csv", overlap="skip")
    conn = connect(copy, Role.CORE, create=False)
    try:
        (batch,) = conn.execute("SELECT max(id) FROM import_batch").fetchone()
        ev = conn.execute(
            "SELECT e.*, p.city AS place_city FROM event e LEFT JOIN place p ON p.id = e.place_id"
            " WHERE e.batch_id = ? ORDER BY e.line_no",
            (batch,),
        ).fetchall()
        rejected = [
            f"line {r['line_no']}: {r['reason']}"
            for r in conn.execute(
                "SELECT line_no, reason FROM rejected_row WHERE batch_id = ? ORDER BY line_no",
                (batch,),
            )
        ]
        new_ids = {r["id"] for r in ev}
        users = {make_user_key(n) for n in account_names(s)}
        rules: list[Raised] = []
        in_alert: set[int] = set()  # records held by a required alert in this run
        for assessments in assess_users(conn, tz, users).values():
            for view, placed, fact in assessments:
                in_alert.update(view.record_ids)
                if new_ids.isdisjoint(view.record_ids):
                    continue
                reasons = tuple(plain_reason(x) for x in placed.reasons)
                rules.append(
                    Raised("alert", view.rule, placed.level, view.user_name, fact, reasons,
                           view.user_key, view.first_ts, view.last_ts, len(view.record_ids))
                )  # fmt: skip
        rules.sort(key=lambda r: (("High", "Medium", "Low").index(r.level or "Low"), r.rule))
        countries = {r[0]: r[1] for r in conn.execute("SELECT id, country FROM place")}
        recs = [
            RuleRecord(r[0], r[1], r[2], r[3], bool(r[4]), r[5])
            for r in conn.execute(
                "SELECT id, user_key, ts_utc, place_id, success, city_raw FROM event"
                " WHERE user_key IN (SELECT value FROM json_each(?))",
                (json.dumps(sorted(users)),),
            )
        ]
        by_id = {r["id"]: r for r in ev}
        notices = []
        for n in new_country_notices(recs, countries, tz):
            if n.event_id not in new_ids:
                continue
            row = by_id[n.event_id]
            city = row["place_city"] or row["city_raw"]
            text = notice_text(user_name=row["user_name"], country=n.country, city=city,
                               earlier=n.earlier,
                               caught=n.event_id in in_alert)  # fmt: skip
            notices.append(
                Raised("notice", "new-country-1", None, row["user_name"], text, (), n.user_key,
                       n.ts_utc, n.ts_utc, 1)
            )  # fmt: skip
        everyone = [
            RuleRecord(r[0], r[1], r[2], r[3], bool(r[4]), r[5])
            for r in conn.execute(
                "SELECT id, user_key, ts_utc, place_id, success, city_raw FROM event"
                " WHERE success = 0 OR place_id IS NOT NULL"
            )
        ]
        cities = {r[0]: r[1] for r in conn.execute("SELECT id, city FROM place")}
        links = []
        for k in suspected_links(everyone):
            mine = new_ids.intersection(k.record_ids)
            if not mine:
                continue
            city = cities.get(k.place_id, "?")
            text = link_reason(k.users, city, _local(k.first_ts, tz), _local(k.last_ts, tz))
            links.append(
                Raised("link", "suspected-link", None, ", ".join(k.users), text, (), "",
                       k.first_ts, k.last_ts, len(k.record_ids))
            )  # fmt: skip
        lines = [
            Line(
                r["line_no"],
                r["raw_text"],
                _local(r["ts_utc"], tz),
                r["user_name"],
                r["place_city"] or r["city_raw"],
                bool(r["success"]),
            )  # fmt: skip
            for r in ev
        ]
    finally:
        conn.close()
    return Outcome(lines, rejected, rules, notices, links=links)


def _local(ts: int, tz: str) -> str:
    return datetime.fromtimestamp(ts // 1000, ZoneInfo(tz)).strftime("%Y-%m-%d %H:%M:%S")


def _fresh(base: Path, folder: Path, n: int) -> Path:
    copy = folder / f"run{n}.db"
    shutil.copyfile(base, copy)
    return copy


def run_challenge(main_db: Path, s: Scenario, tz: str, *, look_for_changes: bool = True) -> Outcome:
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(dir=main_db.parent, prefix=".challenge-") as tmp:
        folder = Path(tmp)
        base = folder / "base.db"
        _snapshot(main_db, base)
        out = _run_on(_fresh(base, folder, 0), s, tz)
        out.took_ms = (time.perf_counter() - started) * 1000
        if look_for_changes and not out.vizhi_caught:
            search = time.perf_counter()
            runs = 0
            for setting, tries in single_changes(s).items():
                for change in tries:
                    if runs >= MAX_CHANGE_RUNS:
                        break
                    runs += 1
                    got = _run_on(_fresh(base, folder, runs), change.scenario, tz)
                    if got.vizhi_caught:
                        out.changes.append((setting, change.words, _by(got)))
                        break
            out.change_runs = runs
            out.change_search_ms = (time.perf_counter() - search) * 1000
    return out


def _by(o: Outcome) -> list[str]:
    words = {Rule.BURST.value: "burst of failed logins", Rule.TWO_CITY.value: "two far-apart "
             "cities", Rule.NIGHT.value: "night login", "new-country-1": "new country",
             "suspected-link": "suspected shared source"}  # fmt: skip
    return sorted({words.get(r.rule, r.rule) for r in [*o.rules, *o.notices, *o.links]})


__all__ = ["Change", "Outcome", "run_challenge", "scenario_csv"]
