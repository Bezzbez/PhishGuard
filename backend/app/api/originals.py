"""Emails that are kept after their analysis. Nothing here ever returns their content."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from app.api.analyses import Analyst, Submission
from app.api.deps import Config, Db
from app.services import jobs, originals

router = APIRouter(prefix="/api/v1")


class Retention(BaseModel):
    original_days: int = Field(
        description="Uploaded emails are kept for at most this many days. 0 means not at all"
    )


class OriginalOut(BaseModel):
    kept_until: datetime | None = Field(description="Null when the original is not kept")
    can_delete: bool
    can_open_attached: bool = Field(description="An email attached to it can be examined")


class Examination(BaseModel):
    model_config = ConfigDict(extra="forbid")

    embedded_index: Annotated[
        int | None, Field(ge=0, le=10_000, description="Examine this attached email instead")
    ] = None


@router.get("/retention", summary="What happens to an uploaded email after its analysis?")
def retention(_: Analyst, db: Db) -> Retention:
    return Retention(original_days=originals.days_kept(db))


@router.get("/analyses/{analysis_id}/original", summary="Is the original kept, and until when?")
def get_original(analysis_id: uuid.UUID, user: Analyst, db: Db) -> OriginalOut:
    kept = originals.find(db, user, analysis_id)
    return OriginalOut(
        kept_until=kept.until,
        can_delete=kept.can_delete,
        can_open_attached=kept.can_open_attached,
    )


@router.post(
    "/analyses/{analysis_id}/examinations", status_code=202, summary="Examine a kept email again"
)
def examine_again(
    analysis_id: uuid.UUID, body: Examination, user: Analyst, db: Db, settings: Config
) -> Submission:
    email = originals.open_again(db, user, analysis_id, body.embedded_index)
    # Saves the audit event together with the job.
    job_id, new_id = jobs.submit(
        db,
        settings,
        user,
        email.data,
        email.name,
        email.input_type,
        email.embedded_index,
        again=True,
        keep_until=email.until,
    )
    return Submission(job_id=job_id, analysis_id=new_id)


@router.delete("/analyses/{analysis_id}/original", status_code=204)
def delete_original(analysis_id: uuid.UUID, user: Analyst, db: Db) -> None:
    originals.delete_one(db, user, analysis_id)
