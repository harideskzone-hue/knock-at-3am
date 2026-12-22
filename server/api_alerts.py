"""B6: read the current view of alerts. Not ranked: no severity is invented."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from server.alerts_store import distance_not_checked
from server.alerts_view import AlertView, current_view
from server.api_ingest import EVENT_SQL, ErrorBody, EventOut, event_out
from server.db.connection import Role, connect

RANKING_NOTE = "Alerts are not ranked yet: they are listed newest first."


class AlertItem(BaseModel):
    id: int
    alert_ids: list[int]
    rule: Literal["NIGHT", "BURST", "TWO_CITY"]
    user_key: str
    user_name: str
    first_ts: int
    last_ts: int
    first_local: str
    last_local: str
    record_count: int
    reason: str


class AlertList(BaseModel):
    total: int
    items: list[AlertItem]
    ranked: bool
    ranking_note: str
    distance_not_checked: int
    company_time_zone: str


class AlertRecordRef(BaseModel):
    event_id: int
    seq: int
    role: Literal["trigger", "extension"]
    added_at: int


class StoredAlert(BaseModel):
    id: int
    alert_key: str
    reason: str
    trigger_event_id: int
    fired_ts: int
    created_at: int
    params: dict[str, int | float | str | bool]
    rule_version: str
    records: list[AlertRecordRef]


class AlertNoteOut(BaseModel):
    id: int
    alert_id: int
    kind: Literal["merged_with", "late_record"]
    detail: str
    created_at: int


class AlertDetail(AlertItem):
    records: list[EventOut]
    alerts: list[StoredAlert]
    notes: list[AlertNoteOut]


def _local(ts: int, tz: str) -> str:
    return datetime.fromtimestamp(ts // 1000, ZoneInfo(tz)).strftime("%Y-%m-%d %H:%M:%S")


def _item(v: AlertView, tz: str) -> AlertItem:
    return AlertItem(
        id=v.id,
        alert_ids=list(v.alert_ids),
        rule=v.rule,  # type: ignore[arg-type]
        user_key=v.user_key,
        user_name=v.user_name,
        first_ts=v.first_ts,
        last_ts=v.last_ts,
        first_local=_local(v.first_ts, tz),
        last_local=_local(v.last_ts, tz),
        record_count=len(v.record_ids),
        reason=v.reason,
    )


def build_alert_router(db_path: Path, tz: str) -> APIRouter:
    router = APIRouter(prefix="/api")

    def _open() -> sqlite3.Connection:
        return connect(db_path, Role.CORE)

    @router.get("/alerts", response_model=AlertList)
    def list_alerts(
        rule: Literal["NIGHT", "BURST", "TWO_CITY"] | None = None,
        user: str | None = Query(None, max_length=256),
        since: int | None = Query(
            None, ge=0, description="UTC ms; groups ending before are left out"
        ),
        until: int | None = Query(
            None, ge=0, description="UTC ms; groups starting after are left out"
        ),
        limit: int = Query(100, ge=1, le=500),
        offset: int = Query(0, ge=0),
    ) -> AlertList:
        conn = _open()
        try:
            views = current_view(conn, tz, rule=rule, user=user, since=since, until=until)
            unchecked = distance_not_checked(conn)
        finally:
            conn.close()
        return AlertList(
            total=len(views),
            items=[_item(v, tz) for v in views[offset : offset + limit]],
            ranked=False,
            ranking_note=RANKING_NOTE,
            distance_not_checked=unchecked,
            company_time_zone=tz,
        )

    @router.get(
        "/alerts/{alert_id}", response_model=AlertDetail, responses={404: {"model": ErrorBody}}
    )
    def get_alert(alert_id: int) -> AlertDetail:
        conn = _open()
        try:
            row = conn.execute(
                "SELECT rule, user_key FROM alert WHERE id = ?", (alert_id,)
            ).fetchone()
            if row is None:
                raise HTTPException(404, f"no alert #{alert_id}")
            views = current_view(conn, tz, rule=row["rule"], user=row["user_key"])
            view = next(v for v in views if alert_id in v.alert_ids)
            ids = json.dumps(list(view.alert_ids))
            stored = conn.execute(
                "SELECT * FROM alert WHERE id IN (SELECT value FROM json_each(?)) ORDER BY id",
                (ids,),
            ).fetchall()
            refs = conn.execute(
                "SELECT * FROM alert_event WHERE alert_id IN (SELECT value FROM json_each(?))"
                " ORDER BY alert_id, seq",
                (ids,),
            ).fetchall()
            notes = conn.execute(
                "SELECT * FROM alert_note WHERE alert_id IN (SELECT value FROM json_each(?))"
                " ORDER BY id",
                (ids,),
            ).fetchall()
            events = conn.execute(
                # EVENT_SQL is a module constant; the ids are a bound parameter
                f"{EVENT_SQL} WHERE e.id IN (SELECT value FROM json_each(?))",  # noqa: S608
                (json.dumps(list(view.record_ids)),),
            ).fetchall()
        finally:
            conn.close()
        order = {e: i for i, e in enumerate(view.record_ids)}
        return AlertDetail(
            **_item(view, tz).model_dump(),
            records=sorted((event_out(e) for e in events), key=lambda e: order[e.id]),
            alerts=[
                StoredAlert(
                    id=a["id"],
                    alert_key=a["alert_key"],
                    reason=a["reason"],
                    trigger_event_id=a["trigger_event_id"],
                    fired_ts=a["fired_ts"],
                    created_at=a["created_at"],
                    params=json.loads(a["params_json"]),
                    rule_version=a["rule_version"],
                    records=[
                        AlertRecordRef(
                            event_id=r["event_id"],
                            seq=r["seq"],
                            role=r["role"],
                            added_at=r["added_at"],
                        )
                        for r in refs
                        if r["alert_id"] == a["id"]
                    ],
                )
                for a in stored
            ],
            notes=[
                AlertNoteOut(
                    id=n["id"],
                    alert_id=n["alert_id"],
                    kind=n["kind"],
                    detail=n["detail"],
                    created_at=n["created_at"],
                )
                for n in notes
            ],
        )

    return router
