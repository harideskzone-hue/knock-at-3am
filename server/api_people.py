"""Person page API (Phase 7): the blind-spot map. Every cell is made by running the real engine
(engine/blind_spots.py) on this person's records plus hypothetical logins. The map would also
help an attacker: the blueprint limits it to the security reviewer and the made-up-data lab;
this build has only made-up data and says so on the page (D99)."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from engine.blind_spots import SITUATIONS, blind_spot_map, choose_rows, hypothetical_day
from engine.rules import RuleRecord
from server.alerts_store import load_places
from server.api_ingest import ErrorBody
from server.db.connection import Role, connect

ADVICE = (
    "Quiet cells are where someone with this password could log in without a required alert. "
    "The rules cannot close a quiet cell in the person's own city and hours: a second factor "
    "(a one-time code) can."
)


class MapRow(BaseModel):
    place_id: int
    city: str
    country: str
    kind: Literal["own", "colleagues", "new country"]


class MapCell(BaseModel):
    place_id: int
    hour: int  # the hypothetical login is at hour:30 company time
    situation: Literal["none", "recent"]
    state: Literal["caught", "noticed", "quiet"]
    rules: list[str]


class PersonOut(BaseModel):
    user_key: str
    user_name: str
    records: int
    day_local: str  # the company day the hypothetical logins are on
    rows: list[MapRow]
    cells: list[MapCell]
    quiet: dict[str, int]  # quiet cells by situation
    advice: str
    took_ms: float


def build_people_router(db_path: Path, tz: str) -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.get(
        "/people/{user_key}", response_model=PersonOut, responses={404: {"model": ErrorBody}}
    )
    def person(user_key: str) -> PersonOut:
        started = time.perf_counter()
        conn = connect(db_path, Role.CORE, create=False)
        try:
            conn.execute("BEGIN")
            rows = conn.execute(
                "SELECT id, user_key, ts_utc, place_id, success, city_raw, user_name FROM event"
                " WHERE user_key = ? ORDER BY ts_utc, id",
                (user_key,),
            ).fetchall()
            if not rows:
                raise HTTPException(404, f"no records for {user_key!r}")
            places = load_places(conn)
            info = {r[0]: (r[1], r[2]) for r in conn.execute("SELECT id, city, country FROM place")}
            counts = {
                int(r[0]): int(r[1])
                for r in conn.execute(
                    "SELECT place_id, count(*) FROM event WHERE success = 1"
                    " AND place_id IS NOT NULL GROUP BY place_id"
                )
            }
            conn.execute("ROLLBACK")
        finally:
            conn.close()
        recs = [RuleRecord(r[0], r[1], r[2], r[3], bool(r[4]), r[5]) for r in rows]
        country_of = {p: c for p, (_, c) in info.items()}
        chosen = choose_rows(user_key, recs, counts, country_of)
        cells = blind_spot_map(user_key, recs, places, country_of, chosen, tz)
        return PersonOut(
            user_key=user_key,
            user_name=str(rows[-1][6]),
            records=len(recs),
            day_local=hypothetical_day(recs, tz).date().isoformat(),
            rows=[
                MapRow(
                    place_id=r.place_id,
                    city=info[r.place_id][0],
                    country=info[r.place_id][1],
                    kind=r.kind,
                )
                for r in chosen
            ],  # fmt: skip
            cells=[
                MapCell(
                    place_id=c.place_id,
                    hour=c.hour,
                    situation=c.situation,
                    state=c.state,
                    rules=list(c.rules),
                )
                for c in cells
            ],  # fmt: skip
            quiet={
                s: sum(1 for c in cells if c.situation == s and c.state == "quiet")
                for s in SITUATIONS
            },  # fmt: skip
            advice=ADVICE,
            took_ms=round((time.perf_counter() - started) * 1000, 1),
        )

    return router
