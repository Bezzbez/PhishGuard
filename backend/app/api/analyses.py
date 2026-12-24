"""Submitting emails, following their jobs, and reading saved analyses."""

import uuid
from collections.abc import Iterable
from datetime import date, datetime
from typing import Annotated, Literal, Self
from urllib.parse import unquote

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import Config, Db, analyst, signed_in
from app.api.errors import ApiError, ErrorBody
from app.db.models import Analysis, CaseStatus, Role, Verdict, VerdictKind
from app.engine.models import AnalysisResult, InputType, RiskClass
from app.services import analyses, batches, cases, jobs, shares, verdicts
from app.services.analyses import Filters
from app.services.auth import CurrentUser
from app.services.errors import InvalidError

router = APIRouter(prefix="/api/v1")
Reader = Annotated[CurrentUser, Depends(signed_in)]
Analyst = Annotated[CurrentUser, Depends(analyst)]


class Submission(BaseModel):
    """Either a job to follow, or an earlier analysis of the same file."""

    job_id: uuid.UUID | None
    analysis_id: uuid.UUID | None


class JobOut(BaseModel):
    id: uuid.UUID
    status: Literal["queued", "running", "done", "failed"]
    analysis_id: uuid.UUID | None
    error_code: str | None
    error_message: str | None


class AnalysisItem(BaseModel):
    id: uuid.UUID
    created_at: datetime
    name: str
    subject: str
    sender: str
    risk_class: RiskClass
    score: int
    submitted_by: str
    decision: VerdictKind | None = Field(
        description="The newest verdict of an analyst, null when nobody has decided"
    )


def items_of(db: Session, rows: Iterable[tuple[Analysis, str]]) -> list[AnalysisItem]:
    """Analyses that this user may see, each with the name of who submitted it."""
    rows = list(rows)
    decided = verdicts.newest(db, [analysis.id for analysis, _ in rows])
    return [
        AnalysisItem(
            id=analysis.id,
            created_at=analysis.created_at,
            name=analysis.name,
            subject=analysis.subject,
            sender=analysis.sender,
            risk_class=RiskClass(analysis.risk_class),
            score=analysis.score,
            submitted_by=submitter,
            decision=decided.get(analysis.id),
        )
        for analysis, submitter in rows
    ]


class PersonOut(BaseModel):
    id: uuid.UUID
    name: str


class VerdictOut(BaseModel):
    id: int
    created_at: datetime
    author: str
    kind: VerdictKind
    reason: str

    @classmethod
    def of(cls, verdict: Verdict, author: str) -> Self:
        return cls(
            id=verdict.id,
            created_at=verdict.created_at,
            author=author,
            kind=VerdictKind(verdict.kind),
            reason=verdict.reason,
        )


class CaseLink(BaseModel):
    id: uuid.UUID
    number: int
    title: str
    status: CaseStatus


class AnalysisPage(BaseModel):
    items: list[AnalysisItem]
    total: int


class SavedAnalysis(BaseModel):
    id: uuid.UUID
    created_at: datetime
    name: str
    submitted_by: str
    can_delete: bool
    result: AnalysisResult
    verdicts: list[VerdictOut]
    cases: list[CaseLink]
    shared_with: list[PersonOut] = Field(description="Empty for viewers, who cannot see others")


async def _read_limited(request: Request, limit: int) -> bytes:
    """Read the body in memory and stop as soon as it is too large."""
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > limit:
            size = f"{limit / 1024 / 1024:.0f} MB" if limit >= 1024 * 1024 else f"{limit} bytes"
            raise ApiError(413, "too_large", f"The email is larger than the {size} limit.")
    return bytes(data)


@router.post(
    "/analyses",
    status_code=202,
    summary="Submit one email or text",
    responses={code: {"model": ErrorBody} for code in (401, 403, 404, 413, 415, 422, 429)},
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            },
        }
    },
)
async def submit(
    request: Request,
    user: Analyst,
    db: Db,
    settings: Config,
    input_type: Annotated[InputType, Query()] = InputType.EMAIL,
    embedded_index: Annotated[
        int | None, Query(ge=0, le=10_000, description="Analyze this attached email instead")
    ] = None,
    batch_id: Annotated[
        uuid.UUID | None, Query(description="The batch that expects this email")
    ] = None,
    position: Annotated[
        int | None, Query(ge=0, le=10_000, description="Its place in the batch, from 0")
    ] = None,
    # A header, because addresses end up in logs and a file name can quote the subject.
    x_file_name: Annotated[
        str, Header(max_length=2000, description="Percent-encoded name to show in the history")
    ] = "",
) -> Submission:
    # Browsers cannot send this type across sites without a preflight, which is refused.
    if request.headers.get("content-type", "").partition(";")[0] != "application/octet-stream":
        raise ApiError(415, "wrong_content_type", "Send the raw bytes as application/octet-stream.")
    if batch_id is None or position is None:
        if batch_id is not None or position is not None:
            raise InvalidError("An email of a batch needs both the batch and its position.")
        data = await _read_limited(request, settings.max_upload_bytes)
        name = batches.clean_name(unquote(x_file_name))
        job_id, analysis_id = await run_in_threadpool(
            jobs.submit, db, settings, user, data, name, input_type, embedded_index
        )
    else:
        if input_type is not InputType.EMAIL or embedded_index is not None:
            raise InvalidError("A batch takes whole emails only.")
        try:
            data = await _read_limited(request, settings.max_upload_bytes)
        except ApiError as error:
            await run_in_threadpool(batches.refuse, db, user, batch_id, position, error.message)
            raise
        job_id, analysis_id = await run_in_threadpool(
            jobs.submit_to_batch, db, settings, user, data, batch_id, position
        )
    return Submission(job_id=job_id, analysis_id=analysis_id)


@router.get("/jobs/{job_id}")
def get_job(job_id: uuid.UUID, user: Reader, db: Db) -> JobOut:
    job = jobs.get(db, user, job_id)
    return JobOut.model_validate(job, from_attributes=True)


def _filters(
    q: Annotated[str, Query(max_length=200, description="Subject, sender, file or domain")] = "",
    risk: Annotated[list[RiskClass] | None, Query()] = None,
    first_day: Annotated[date | None, Query()] = None,
    last_day: Annotated[date | None, Query(le=date(9999, 1, 1))] = None,
    mine: Annotated[bool, Query()] = False,
    undecided: Annotated[bool, Query(description="Nobody has given a verdict")] = False,
) -> Filters:
    return Filters(
        text=q.replace("\0", ""),
        risk=risk or [],
        first_day=first_day,
        last_day=last_day,
        mine=mine,
        undecided=undecided,
    )


@router.get("/analyses")
def list_analyses(
    user: Reader,
    db: Db,
    filters: Annotated[Filters, Depends(_filters)],
    sort: Annotated[Literal["newest", "oldest", "score"], Query()] = "newest",
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> AnalysisPage:
    rows, total = analyses.search(db, user, filters, sort, offset, limit)
    return AnalysisPage(items=items_of(db, rows), total=total)


@router.get("/analyses/{analysis_id}")
def get_analysis(analysis_id: uuid.UUID, user: Reader, db: Db) -> SavedAnalysis:
    analysis, submitter = analyses.get(db, user, analysis_id)
    readers = [] if user.role is Role.VIEWER else shares.readers_of(db, analysis_id)
    return SavedAnalysis(
        id=analysis.id,
        created_at=analysis.created_at,
        name=analysis.name,
        submitted_by=submitter,
        can_delete=analyses.may_delete(user, analysis.submitter_id),
        result=analyses.full_result(db, analysis),
        verdicts=[VerdictOut.of(v, author) for v, author in verdicts.of(db, analysis_id)],
        cases=[
            CaseLink(id=c.id, number=c.number, title=c.title, status=CaseStatus(c.status))
            for c in cases.containing(db, user, analysis_id)
        ],
        shared_with=[PersonOut(id=u.id, name=u.name) for u in readers],
    )


@router.delete("/analyses/{analysis_id}", status_code=204)
def delete_analysis(analysis_id: uuid.UUID, user: Analyst, db: Db) -> None:
    analyses.delete_one(db, user, analysis_id)


@router.get("/exports/analyses", summary="The filtered history as CSV")
def export_analyses(
    user: Analyst, db: Db, filters: Annotated[Filters, Depends(_filters)]
) -> StreamingResponse:
    # Built before the response starts, because the database session ends with this function.
    lines = list(analyses.export_csv(db, user, filters))
    return StreamingResponse(
        iter(lines),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="phishguard-history.csv"'},
    )
