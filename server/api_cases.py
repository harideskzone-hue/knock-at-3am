"""Cases API (Phase 6). A case groups one person's related required alerts (within 6 hours)
with a timeline and the original lines; every required alert is in exactly one case and stays
in the Alert centre. Suspected links between people are listed with their reason. Computed
when read, from the same ordered view as the Alert centre; nothing is stored. No graph."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from engine.cases import LINK_MIN_ACCOUNTS, AlertSpan, Link, group_cases, suspected_links
from engine.rules import RuleRecord
from server.alerts_view import Entry, SnapshotCache, ordered_snapshot
from server.api_alerts import RECORD_SQL, RecordOut, _local, _record
from server.api_ingest import ErrorBody
from server.db.connection import Role, connect

LEVEL_ORDER = ("High", "Medium", "Low")


class CaseAlert(BaseModel):
    id: int
    rule: str
    level: str
    position: int
    fact: str
    first_local: str
    last_local: str


class LinkOut(BaseModel):
    id: int
    city: str
    users: list[str]
    failed_logins: int
    first_local: str
    last_local: str
    reason: str


class CaseItem(BaseModel):
    id: int
    user_key: str
    user_name: str
    alert_count: int
    worst_level: str
    worst_position: int  # the best order-1 place among its alerts
    first_local: str
    last_local: str
    headline: str  # the fact of its worst-placed alert
    alerts: list[CaseAlert]
    link_ids: list[int]


class CaseList(BaseModel):
    total: int
    alerts_total: int  # every required alert, each in exactly one case
    offset: int
    items: list[CaseItem]
    links: list[LinkOut]


class TimelineRow(RecordOut):
    alert_ids: list[int]  # the case's alerts that hold this record


class CaseDetail(CaseItem):
    timeline: list[TimelineRow]
    links: list[LinkOut]
    company_time_zone: str


def build_cases_router(db_path: Path, tz: str, cache: SnapshotCache) -> APIRouter:
    router = APIRouter(prefix="/api")

    def _read() -> tuple[list[Entry], list[Link], dict[int, str], dict[str, str]]:
        conn = connect(db_path, Role.CORE, create=False)
        try:
            conn.execute("BEGIN")
            entries = ordered_snapshot(conn, tz, cache=cache)
            recs = [
                RuleRecord(r[0], r[1], r[2], r[3], bool(r[4]), r[5])
                for r in conn.execute(
                    "SELECT id, user_key, ts_utc, place_id, success, city_raw FROM event"
                    " WHERE success = 0 OR place_id IS NOT NULL"
                )
            ]
            cities = {r[0]: r[1] for r in conn.execute("SELECT id, city FROM place")}
            conn.execute("ROLLBACK")
        finally:
            conn.close()
        names = {e.view.user_key: e.view.user_name for e in entries}
        return entries, suspected_links(recs), cities, names

    def _links(links: list[Link], cities: dict[int, str]) -> list[LinkOut]:
        out = []
        for i, k in enumerate(links, start=1):
            city = cities.get(k.place_id, "?")
            first, last = _local(k.first_ts, tz), _local(k.last_ts, tz)
            out.append(
                LinkOut(
                    id=i, city=city, users=list(k.users), failed_logins=len(k.record_ids),
                    first_local=first, last_local=last,
                    reason=(
                        f"Suspected shared source: {len(k.users)} accounts "
                        f"({', '.join(k.users)}) had failed logins from {city}, a city new to "
                        f"each of them, within 6 hours ({first} to {last} company time). "
                        f"At least {LINK_MIN_ACCOUNTS} accounts are needed. This is not proof: "
                        "each person keeps their own alerts and levels."
                    ),
                )
            )  # fmt: skip
        return out

    def _cases(entries: list[Entry], links: list[LinkOut]) -> list[CaseItem]:
        by_id = {e.view.id: e for e in entries}
        spans = [AlertSpan(e.view.id, e.view.user_key, e.view.first_ts, e.view.last_ts)
                 for e in entries]  # fmt: skip
        items = []
        for c in group_cases(spans):
            es = sorted((by_id[i] for i in c.alert_ids), key=lambda e: e.placed.position)
            worst = es[0]
            items.append(
                CaseItem(
                    id=c.id, user_key=c.user_key, user_name=worst.view.user_name,
                    alert_count=len(es), worst_level=worst.placed.level,
                    worst_position=worst.placed.position,
                    first_local=_local(c.first_ts, tz), last_local=_local(c.last_ts, tz),
                    headline=worst.fact,
                    alerts=[
                        CaseAlert(id=e.view.id, rule=e.view.rule, level=e.placed.level,
                                  position=e.placed.position, fact=e.fact,
                                  first_local=_local(e.view.first_ts, tz),
                                  last_local=_local(e.view.last_ts, tz))
                        for e in sorted(es, key=lambda e: (e.view.first_ts, e.view.id))
                    ],
                    link_ids=[k.id for k in links if c.user_key in k.users],
                )
            )  # fmt: skip
        return sorted(items, key=lambda c: (c.worst_position, c.id))

    @router.get("/cases", response_model=CaseList)
    def list_cases(limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0)) -> CaseList:
        entries, links, cities, _ = _read()
        lo = _links(links, cities)
        cases = _cases(entries, lo)
        return CaseList(total=len(cases), alerts_total=len(entries), offset=offset,
                        items=cases[offset : offset + limit], links=lo)  # fmt: skip

    @router.get(
        "/cases/{case_id}", response_model=CaseDetail, responses={404: {"model": ErrorBody}}
    )
    def get_case(case_id: int) -> CaseDetail:
        entries, links, cities, _ = _read()
        lo = _links(links, cities)
        case = next((c for c in _cases(entries, lo) if c.id == case_id), None)
        if case is None:
            raise HTTPException(404, f"no case #{case_id}")
        by_id = {e.view.id: e for e in entries}
        holds: dict[int, list[int]] = {}
        for a in case.alerts:
            for rid in by_id[a.id].view.record_ids:
                holds.setdefault(rid, []).append(a.id)
        conn = connect(db_path, Role.CORE, create=False)
        try:
            rows = conn.execute(
                f"{RECORD_SQL} WHERE e.id IN (SELECT value FROM json_each(?))"  # noqa: S608
                " ORDER BY e.ts_utc, e.id",
                (json.dumps(sorted(holds)),),
            ).fetchall()
        finally:
            conn.close()
        timeline = [
            TimelineRow(**_record(r, tz).model_dump(), alert_ids=holds[r["id"]]) for r in rows
        ]
        return CaseDetail(**case.model_dump(), timeline=timeline,
                          links=[k for k in lo if k.id in case.link_ids],
                          company_time_zone=tz)  # fmt: skip

    return router
