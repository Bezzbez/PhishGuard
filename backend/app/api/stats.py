"""The numbers on the dashboard, and the state of the system."""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.api.analyses import Analyst
from app.api.cases import CaseItem, _item
from app.api.deps import Db, administrator
from app.db.models import CaseStatus
from app.engine.config import load_config
from app.engine.models import Category, RiskClass, ScoreThresholds
from app.services import stats, status
from app.services.auth import CurrentUser
from app.services.stats import Period

router = APIRouter(prefix="/api/v1")


class ChartColumn(BaseModel):
    first_day: date
    last_day: date
    counts: dict[RiskClass, int]


class ChartEmail(BaseModel):
    id: uuid.UUID
    day: date
    risk_class: RiskClass
    score: int
    decided: bool = Field(description="A person gave a verdict")


class RuleEmails(BaseModel):
    rule_id: str
    title: str
    category: Category | None
    emails: int


class DomainEmails(BaseModel):
    domain: str = Field(description="Defanged")
    emails: int


class Agreement(BaseModel):
    """The newest verdict of an analyst on each email, compared with its class."""

    judged: int
    agreed: int
    unsure: int
    missed: int
    false_alarms: int


class CasesNow(BaseModel):
    counts: dict[CaseStatus, int]
    recent: list[CaseItem]


class StatsOut(BaseModel):
    first_day: date
    last_day: date
    unit: Literal["day", "week", "month"]
    counts: dict[RiskClass, int]
    columns: list[ChartColumn]
    emails: list[ChartEmail] | None = Field(
        description="Oldest first. Null when there are too many to draw one by one"
    )
    thresholds: ScoreThresholds = Field(description="The score that each class needs at least")
    rules: list[RuleEmails]
    authentication: list[RuleEmails]
    attachments: list[RuleEmails]
    domains: list[DomainEmails] = Field(
        description="Links that triggered a rule, in emails rated High or Critical"
    )
    agreement: Agreement
    open_cases: CasesNow = Field(description="As they are now, whatever the period")


class StatusOut(BaseModel):
    """The API and the database work if this is answered at all."""

    worker_running: bool
    worker_seen_at: datetime | None
    waiting: int
    oldest_waiting_since: datetime | None
    engine_version: str
    rules_version: str
    model_version: str | None = Field(description="Null: no machine learning is used")


def _period(
    first_day: Annotated[date | None, Query(description="UTC. Default: 30 days in all")] = None,
    last_day: Annotated[
        date | None, Query(le=date(9999, 1, 1), description="UTC. Default: today")
    ] = None,
) -> Period:
    return stats.period(first_day, last_day)


Chosen = Annotated[Period, Depends(_period)]


@router.get("/stats", summary="Counts for the dashboard")
def get_stats(user: Analyst, db: Db, period: Chosen) -> StatsOut:
    found = stats.collect(db, period)
    now = stats.open_cases(db, user)
    lines = stats.lines(db, found)
    return StatsOut(
        first_day=period.first_day,
        last_day=period.last_day,
        unit=found.unit,
        counts=found.counts,
        columns=[ChartColumn.model_validate(c, from_attributes=True) for c in found.columns],
        emails=lines and [ChartEmail.model_validate(e, from_attributes=True) for e in lines],
        thresholds=ScoreThresholds(**load_config().thresholds.model_dump()),
        rules=[RuleEmails.model_validate(r, from_attributes=True) for r in found.rules],
        authentication=[
            RuleEmails.model_validate(r, from_attributes=True) for r in found.authentication
        ],
        attachments=[RuleEmails.model_validate(r, from_attributes=True) for r in found.attachments],
        domains=[DomainEmails.model_validate(d, from_attributes=True) for d in found.domains],
        agreement=Agreement.model_validate(found.agreement, from_attributes=True),
        open_cases=CasesNow(counts=now.counts, recent=[_item(c) for c in now.recent]),
    )


@router.get("/exports/stats", summary="The numbers of the dashboard as CSV")
def export_stats(user: Analyst, db: Db, period: Chosen) -> StreamingResponse:
    # Built before the response starts, because the database session ends with this function.
    lines = list(stats.export_csv(db, user, period))
    return StreamingResponse(
        iter(lines),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="phishguard-dashboard.csv"'},
    )


@router.get("/status", summary="Is every part working?")
def get_status(_: Annotated[CurrentUser, Depends(administrator)], db: Db) -> StatusOut:
    return StatusOut(model_version=None, **vars(status.read(db)))
