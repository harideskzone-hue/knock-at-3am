"""Judge Challenge API (Phase 8). POST runs a scenario on a temporary copy of the database (see
server/challenge.py); the main records never change. Guarded like every other POST."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, field_validator

from engine.scenario import MAX_ACCOUNTS, MAX_GAP, MAX_HISTORY, MAX_TRIES, TEMPLATES, Scenario
from server.api_ingest import require_same_origin_write
from server.challenge import run_challenge

TIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")


class ScenarioIn(BaseModel):
    person: str = Field(min_length=1, max_length=64)
    home_city: str = Field(min_length=1, max_length=80)
    other_city: str = Field(min_length=1, max_length=80)
    start: str = Field(description="YYYY-MM-DD HH:MM, company time")
    gap_minutes: int = Field(ge=0, le=MAX_GAP)
    failed_tries: int = Field(ge=0, le=MAX_TRIES)
    accounts: int = Field(1, ge=1, le=MAX_ACCOUNTS)
    history_days: int = Field(14, ge=0, le=MAX_HISTORY)
    ends_with_success: bool = True

    @field_validator("start")
    @classmethod
    def _start(cls, v: str) -> str:
        from datetime import datetime

        if not TIME_RE.match(v):
            raise ValueError("start must look like 2026-12-20 10:00")
        try:
            year = datetime.strptime(v, "%Y-%m-%d %H:%M").year
        except ValueError as exc:
            raise ValueError("start is not a real date and time") from exc
        if not 2000 <= year <= 2100:
            raise ValueError("start must be between the years 2000 and 2100")
        return v


class TemplateOut(BaseModel):
    key: str
    title: str
    about: str
    honest: bool
    scenario: ScenarioIn


class RaisedOut(BaseModel):
    kind: Literal["alert", "notice", "link"]
    rule: str
    level: str | None
    user_name: str
    text: str
    reasons: list[str]
    user_key: str
    first_ts: int
    last_ts: int
    records: int


class LineOut(BaseModel):
    line_no: int
    raw_text: str
    local: str
    user_name: str
    city: str
    success: bool


class ChangeOut(BaseModel):
    setting: str
    words: str
    caught_by: list[str]


class Column(BaseModel):
    caught: bool
    raised: list[RaisedOut]


class ChallengeResult(BaseModel):
    scenario: ScenarioIn
    lines: list[LineOut]
    rejected: list[str]
    rules: Column  # three rules alone
    vizhi: Column  # the three rules, new-country-1 and suspected shared sources
    changes: list[ChangeOut]  # only when Vizhi stayed quiet: one per setting, smallest found
    change_runs: int
    took_ms: float
    change_search_ms: float


def build_challenge_router(db_path: Path, tz: str) -> APIRouter:
    router = APIRouter(prefix="/api/challenge")

    @router.get("/templates", response_model=list[TemplateOut])
    def templates() -> list[TemplateOut]:
        return [
            TemplateOut(
                key=t.key,
                title=t.title,
                about=t.about,
                honest=t.honest,
                scenario=ScenarioIn.model_validate(t.scenario, from_attributes=True),
            )
            for t in TEMPLATES
        ]

    @router.post(
        "", response_model=ChallengeResult, dependencies=[Depends(require_same_origin_write)]
    )
    async def run(body: ScenarioIn) -> ChallengeResult:
        s = Scenario(**body.model_dump())
        o = await run_in_threadpool(run_challenge, db_path, s, tz)

        def out(r: object) -> RaisedOut:
            return RaisedOut.model_validate(r, from_attributes=True)

        return ChallengeResult(
            scenario=body,
            lines=[LineOut.model_validate(x, from_attributes=True) for x in o.lines],
            rejected=o.rejected,
            rules=Column(caught=o.rules_caught, raised=[out(r) for r in o.rules]),
            vizhi=Column(
                caught=o.vizhi_caught, raised=[out(r) for r in [*o.rules, *o.notices, *o.links]]
            ),
            changes=[ChangeOut(setting=a, words=b, caught_by=c) for a, b, c in o.changes],
            change_runs=o.change_runs,
            took_ms=round(o.took_ms, 1),
            change_search_ms=round(o.change_search_ms, 1),
        )

    return router
