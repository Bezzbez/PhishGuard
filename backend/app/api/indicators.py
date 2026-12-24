"""Indicators seen in analyses, and the domains that analysts trust."""

import uuid
from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.orm import Session

from app.api.analyses import AnalysisItem, Analyst, CaseLink, items_of
from app.api.cases import Body, Title, _NoNul
from app.api.deps import Db
from app.db.models import AllowlistEntry, Case, CaseStatus, Classification, IndicatorKind
from app.engine.defang import defang_host
from app.services import allowlist, indicators
from app.services.indicators import Details, IndicatorFilters, Seen, Sort

router = APIRouter(prefix="/api/v1")

Reason = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000), _NoNul
]


class IndicatorItem(BaseModel):
    id: uuid.UUID
    kind: IndicatorKind
    value: str = Field(description="Links and domains are defanged")
    classification: Classification
    reason: str
    classified_by: str | None
    classified_at: datetime | None
    emails: int = Field(description="Different emails examined here that contain it")
    first_seen: datetime | None = Field(description="Empty when those emails were deleted")
    last_seen: datetime | None


class IndicatorPage(BaseModel):
    items: list[IndicatorItem]
    total: int


class IndicatorOut(IndicatorItem):
    analyses: list[AnalysisItem] = Field(description="The newest emails that contain it")
    cases: list[CaseLink]


class SeenElsewhere(BaseModel):
    """What this email has in common with others examined here. Not an external list."""

    items: list[IndicatorOut] = Field(description="Counts and dates leave this email out")
    total: int
    left_out: int = Field(description="Also seen elsewhere, but trusted or very common")
    compared: int = Field(description="How many indicators of this email were compared")


class Classify(Body):
    classification: Classification
    reason: Reason


class NewTrust(Body):
    domain: Title
    reason: Reason
    expires_on: date


class CreatedTrust(BaseModel):
    id: uuid.UUID


class TrustedDomain(BaseModel):
    id: uuid.UUID
    domain: str
    reason: str
    created_by: str
    created_at: datetime
    expires_at: datetime
    expired: bool


class AllowlistPage(BaseModel):
    items: list[TrustedDomain]
    total: int


def _item(seen: Seen) -> IndicatorItem:
    i = seen.indicator
    return IndicatorItem(
        id=i.id,
        kind=IndicatorKind(i.kind),
        value=i.value,
        classification=Classification(i.classification),
        reason=i.reason,
        classified_by=seen.classified_by,
        classified_at=i.classified_at,
        emails=seen.emails,
        first_seen=seen.first_seen,
        last_seen=seen.last_seen,
    )


def _link(case: Case) -> CaseLink:
    return CaseLink(
        id=case.id, number=case.number, title=case.title, status=CaseStatus(case.status)
    )


def _out(db: Session, found: Details) -> IndicatorOut:
    return IndicatorOut(
        **_item(found.seen).model_dump(),
        analyses=items_of(db, found.analyses),
        cases=[_link(case) for case in found.cases],
    )


def _filters(
    q: Annotated[str, Query(max_length=500, description="Part of the value")] = "",
    kind: Annotated[list[IndicatorKind] | None, Query()] = None,
    classification: Annotated[list[Classification] | None, Query()] = None,
    repeated: Annotated[bool, Query(description="Seen in more than one email")] = False,
) -> IndicatorFilters:
    return IndicatorFilters(
        text=q.replace("\0", ""),
        kinds=kind or [],
        classifications=classification or [],
        repeated=repeated,
    )


Filters = Annotated[IndicatorFilters, Depends(_filters)]
Order = Annotated[Sort, Query(description="Highest or newest first")]
Offset = Annotated[int, Query(ge=0, le=1_000_000)]
Limit = Annotated[int, Query(ge=1, le=100)]


@router.get("/indicators")
def list_indicators(
    user: Analyst,
    db: Db,
    filters: Filters,
    sort: Order = "last_seen",
    offset: Offset = 0,
    limit: Limit = 25,
) -> IndicatorPage:
    found, total = indicators.search(db, user, filters, sort, offset, limit)
    return IndicatorPage(items=[_item(s) for s in found], total=total)


@router.get("/indicators/{indicator_id}", summary="One indicator with its emails and cases")
def get_indicator(indicator_id: uuid.UUID, user: Analyst, db: Db) -> IndicatorOut:
    return _out(db, indicators.details(db, user, indicator_id))


@router.patch("/indicators/{indicator_id}", status_code=204)
def classify_indicator(indicator_id: uuid.UUID, body: Classify, user: Analyst, db: Db) -> None:
    indicators.classify(db, user, indicator_id, body.classification, body.reason)


@router.get("/analyses/{analysis_id}/indicators", summary="What this email shares with others")
def seen_elsewhere(analysis_id: uuid.UUID, user: Analyst, db: Db) -> SeenElsewhere:
    found = indicators.shared_with_others(db, user, analysis_id)
    return SeenElsewhere(
        items=[_out(db, d) for d in found.items],
        total=found.total,
        left_out=found.left_out,
        compared=found.compared,
    )


@router.get("/exports/indicators", summary="The filtered indicators as CSV")
def export_indicators(
    user: Analyst, db: Db, filters: Filters, sort: Order = "last_seen"
) -> StreamingResponse:
    # Built before the response starts, because the database session ends with this function.
    lines = list(indicators.export_csv(db, user, filters, sort))
    return StreamingResponse(
        iter(lines),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="phishguard-indicators.csv"'},
    )


def _trusted(entry: AllowlistEntry, name: str, now: datetime) -> TrustedDomain:
    return TrustedDomain(
        id=entry.id,
        domain=defang_host(entry.domain),
        reason=entry.reason,
        created_by=name,
        created_at=entry.created_at,
        expires_at=entry.expires_at,
        expired=entry.expires_at <= now,
    )


@router.get("/allowlist", summary="Trusted domains, with the expired ones at the end")
def list_trusted(_: Analyst, db: Db, offset: Offset = 0, limit: Limit = 25) -> AllowlistPage:
    found, total = allowlist.page(db, offset, limit)
    now = datetime.now(UTC)
    return AllowlistPage(items=[_trusted(entry, name, now) for entry, name in found], total=total)


@router.post("/allowlist", status_code=201, summary="Trust a registered domain")
def trust(body: NewTrust, user: Analyst, db: Db) -> CreatedTrust:
    return CreatedTrust(id=allowlist.add(db, user, body.domain, body.reason, body.expires_on))


@router.delete("/allowlist/{entry_id}", status_code=204)
def stop_trusting(entry_id: uuid.UUID, user: Analyst, db: Db) -> None:
    allowlist.remove(db, user, entry_id)
