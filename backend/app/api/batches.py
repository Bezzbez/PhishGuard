"""Submitting several emails at once, and following them together."""

import uuid
from datetime import datetime
from typing import Annotated
from urllib.parse import unquote

from fastapi import APIRouter, Header, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, StringConstraints

from app.api.analyses import AnalysisItem, Analyst, _read_limited, items_of
from app.api.cases import Body
from app.api.deps import Config, Db
from app.api.errors import ApiError, ErrorBody
from app.services import batches, jobs
from app.services.batches import State

router = APIRouter(prefix="/api/v1")


class NewBatch(Body):
    names: list[Annotated[str, StringConstraints(max_length=2000)]] = Field(
        description=f"The file name of each email, in order. At most {batches.MAX_EMAILS}"
    )


class CreatedBatch(BaseModel):
    id: uuid.UUID


class BatchSummary(BaseModel):
    id: uuid.UUID
    created_at: datetime
    name: str
    submitted_by: str
    total: int
    finished: int = Field(description="Emails that are done, with or without a result")


class BatchPage(BaseModel):
    items: list[BatchSummary]
    total: int


class BatchLine(BaseModel):
    position: int
    name: str
    state: State
    error: str | None
    analysis: AnalysisItem | None


class BatchOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    name: str
    submitted_by: str
    items: list[BatchLine]


@router.post(
    "/analyses/batch",
    status_code=201,
    summary="Announce several emails",
    description="Then send each one to POST /analyses with the ID of the batch and its position.",
)
def create_batch(body: NewBatch, user: Analyst, db: Db) -> CreatedBatch:
    return CreatedBatch(id=batches.create(db, user, body.names))


@router.post(
    "/analyses/batch/csv",
    status_code=201,
    summary="Submit a CSV file of emails",
    description=(
        "UTF-8, with a header row. Either a `source` column with the raw source of each email, or "
        "`body` with `subject` and `sender`, which is analyzed as plain text. A `name` column is "
        "optional. A damaged file is refused as a whole."
    ),
    responses={code: {"model": ErrorBody} for code in (401, 403, 413, 415, 422, 429)},
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            },
        }
    },
)
async def submit_csv(
    request: Request,
    user: Analyst,
    db: Db,
    settings: Config,
    x_file_name: Annotated[
        str, Header(max_length=2000, description="Percent-encoded name to show for the batch")
    ] = "",
) -> CreatedBatch:
    if request.headers.get("content-type", "").partition(";")[0] != "application/octet-stream":
        raise ApiError(415, "wrong_content_type", "Send the raw bytes as application/octet-stream.")
    try:
        data = await _read_limited(request, settings.max_upload_bytes)
    except ApiError as error:
        message = "The CSV file is too large. Split it into smaller files."
        raise ApiError(error.status, error.code, message) from None
    batch_id = await run_in_threadpool(
        jobs.submit_csv, db, settings, user, unquote(x_file_name), data
    )
    return CreatedBatch(id=batch_id)


@router.get("/batches", summary="Batches, newest first")
def list_batches(
    user: Analyst,
    db: Db,
    mine: Annotated[bool, Query()] = False,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> BatchPage:
    found, total = batches.recent(db, user, mine=mine, offset=offset, limit=limit)
    return BatchPage(
        items=[
            BatchSummary(
                id=s.batch.id,
                created_at=s.batch.created_at,
                name=s.batch.name,
                submitted_by=s.submitter,
                total=s.total,
                finished=s.finished,
            )
            for s in found
        ],
        total=total,
    )


@router.get("/batches/{batch_id}")
def get_batch(batch_id: uuid.UUID, user: Analyst, db: Db) -> BatchOut:
    found = batches.details(db, user, batch_id)
    examined = items_of(
        db, [(line.analysis, line.submitter) for line in found.lines if line.analysis]
    )
    items = {item.id: item for item in examined}
    return BatchOut(
        id=found.batch.id,
        created_at=found.batch.created_at,
        name=found.batch.name,
        submitted_by=found.submitter,
        items=[
            BatchLine(
                position=line.item.position,
                name=line.item.name,
                state=line.state,
                error=line.item.error_message,
                analysis=items[line.analysis.id] if line.analysis else None,
            )
            for line in found.lines
        ],
    )


@router.get("/exports/batches/{batch_id}", summary="The summary of a batch as CSV")
def export_batch(batch_id: uuid.UUID, user: Analyst, db: Db) -> StreamingResponse:
    # Built before the response starts, because the database session ends with this function.
    lines = list(batches.export_csv(db, user, batch_id))
    return StreamingResponse(
        iter(lines),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="phishguard-batch.csv"'},
    )
