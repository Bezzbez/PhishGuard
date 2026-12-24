"""The queue: a PostgreSQL table that worker processes claim rows from."""

import contextlib
import hashlib
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, delete, exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Analysis, BatchItem, Job
from app.engine.analyze import ENGINE_VERSION
from app.engine.config import load_config
from app.engine.models import AnalysisResult, InputType
from app.services import (
    analyses,
    audit,
    batches,
    csv_emails,
    indicators,
    lookups,
    options,
    originals,
)
from app.services.auth import CurrentUser
from app.services.errors import NotFoundError, TooManyAttemptsError
from app.services.lookups import Lookups
from app.settings import Settings

MAX_ATTEMPTS = 3
# Emails of one person's batches that may wait at once, as a multiple of the largest upload.
BATCH_ROOM = 4
_open = batches.OPEN_JOB
_in_batch = exists().where(BatchItem.job_id == Job.id)


def fingerprint(settings: Settings, *, dkim: bool, known: str) -> str:
    """Identifies everything besides the email that can change a result."""
    parts = (
        ENGINE_VERSION,
        load_config().version,
        settings.limits().model_dump_json(),
        ",".join(sorted(settings.trusted_ids())),
        f"dkim={dkim}",
        known,
    )
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


def submit(
    db: Session,
    settings: Settings,
    user: CurrentUser,
    data: bytes,
    name: str,
    input_type: InputType,
    embedded_index: int | None,
    *,
    again: bool = False,
    keep_until: datetime | None = None,
) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    """Returns a new job, or the analysis of the same file if this user may see one.

    With `again`, the email is always analyzed. `keep_until` limits how long it may be kept.
    """
    batches.lock_queue(db, user)
    mark = None if again else _reusable(db, settings)
    if earlier := _earlier(db, user, data, input_type, embedded_index, mark):
        db.commit()
        return None, earlier
    # Emails of a batch have a limit of their own, so a batch does not block single emails.
    waiting = db.scalar(select(func.count()).where(Job.submitter_id == user.id, _open, ~_in_batch))
    if (waiting or 0) >= settings.max_open_jobs_per_user:
        raise TooManyAttemptsError("Too many of your emails are waiting. Try again shortly.", 10)
    job = _new_job(db, user, data, name, input_type, embedded_index)
    job.keep_until = keep_until
    db.commit()
    return job.id, None


def submit_to_batch(
    db: Session,
    settings: Settings,
    user: CurrentUser,
    data: bytes,
    batch_id: uuid.UUID,
    position: int,
) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    """Like `submit`, for an email that the batch expects. Sending it twice changes nothing."""
    batches.lock_queue(db, user)
    item = batches.expect(db, user, batch_id, position)
    if item.job_id is None and item.finished_at is None:
        _place(db, settings, user, item, data, InputType.EMAIL, _reusable(db, settings))
    db.commit()
    return item.job_id, item.analysis_id


def submit_csv(
    db: Session, settings: Settings, user: CurrentUser, name: str, data: bytes
) -> uuid.UUID:
    """Every email of a CSV file, or none of them. Returns the new batch."""
    emails = csv_emails.read(data, batches.MAX_EMAILS)
    batches.lock_queue(db, user)
    batch = batches.add(db, user, name, [e.name for e in emails])
    mark = _reusable(db, settings)
    for item, email in zip(batches.items_of(db, batch), emails, strict=True):
        _place(db, settings, user, item, email.data, email.input_type, mark)
    db.commit()
    return batch.id


def _reusable(db: Session, settings: Settings) -> str | None:
    """The fingerprint of results that can be shown again instead of repeating the analysis."""
    # Keys in DNS change, so with the lookup on the same file can give another result.
    if options.get(db).dkim_lookup:
        return None
    return fingerprint(settings, dkim=False, known=lookups.version(db))


def _earlier(
    db: Session,
    user: CurrentUser,
    data: bytes,
    input_type: InputType,
    embedded_index: int | None,
    mark: str | None,
) -> uuid.UUID | None:
    if mark is None:
        return None
    return db.scalar(
        select(Analysis.id)
        .where(
            analyses.visible_to(user),
            Analysis.sha256 == hashlib.sha256(data).hexdigest(),
            Analysis.input_type == input_type,
            Analysis.embedded_index.is_not_distinct_from(embedded_index),
            Analysis.fingerprint == mark,
        )
        .order_by(Analysis.created_at.desc())
        .limit(1)
    )


def _place(
    db: Session,
    settings: Settings,
    user: CurrentUser,
    item: BatchItem,
    data: bytes,
    input_type: InputType,
    mark: str | None,
) -> None:
    """Connect one email of a batch to an equal one that waits, an earlier result, or a new job."""
    # Before looking for a result: if the twin ends right now, its result is found below. It is
    # locked, so it cannot end before this item is connected to it. PostgreSQL compares the
    # lengths first, so this does not read every waiting email.
    twin = db.scalar(
        select(Job.id)
        .join(BatchItem, BatchItem.job_id == Job.id)
        .where(
            BatchItem.batch_id == item.batch_id,
            _open,
            Job.input_type == input_type.value,
            Job.email == data,
        )
        .limit(1)
        .with_for_update(of=Job)
    )
    if twin is None:
        if earlier := _earlier(db, user, data, input_type, None, mark):
            # Unless somebody deletes that result right now. Then the email is examined again.
            with contextlib.suppress(IntegrityError):
                with db.begin_nested():
                    item.analysis_id, item.finished_at = earlier, datetime.now(UTC)
                return
        _check_batch_room(db, settings, user, len(data))
        twin = _new_job(db, user, data, item.name, input_type, None).id
    item.job_id = twin
    db.flush()


def _check_batch_room(db: Session, settings: Settings, user: CurrentUser, size: int) -> None:
    """Waiting emails are held in the database, so their number and total size are limited."""
    count, held = db.execute(
        select(func.count(), func.coalesce(func.sum(func.octet_length(Job.email)), 0)).where(
            Job.submitter_id == user.id, _open, _in_batch
        )
    ).one()
    room = BATCH_ROOM * settings.max_upload_bytes
    if count >= batches.MAX_WAITING or (count and held + size > room):
        raise TooManyAttemptsError(
            "Your earlier emails are still being examined. Try again shortly.", 5
        )


def _new_job(
    db: Session,
    user: CurrentUser,
    data: bytes,
    name: str,
    input_type: InputType,
    embedded_index: int | None,
) -> Job:
    job = Job(
        submitter_id=user.id,
        status="queued",
        created_at=datetime.now(UTC),
        name=name,
        input_type=input_type.value,
        embedded_index=embedded_index,
        email=data,
    )
    db.add(job)
    db.flush()
    return job


def get(db: Session, user: CurrentUser, job_id: uuid.UUID) -> Job:
    job = db.scalar(select(Job).where(Job.id == job_id, Job.submitter_id == user.id))
    if job is None:
        raise NotFoundError("This job does not exist.")
    return job


def claim(db: Session, settings: Settings) -> Job | None:
    """Take the next waiting job. Also takes over jobs whose worker disappeared.

    People take turns: the one who was served longest ago comes first, so a batch of a hundred
    emails delays a colleague by one email. For one person, single emails go before batches.
    """
    now = datetime.now(UTC)
    lost = now - timedelta(seconds=settings.analysis_timeout_seconds + 30)
    served = (
        select(Job.submitter_id, func.max(Job.started_at).label("last"))
        .group_by(Job.submitter_id)
        .subquery()
    )
    while True:
        job = db.scalar(
            select(Job)
            .join(served, served.c.submitter_id == Job.submitter_id)
            .where(
                or_(
                    Job.status == "queued",
                    and_(Job.status == "running", Job.started_at < lost),
                )
            )
            .order_by(served.c.last.asc().nulls_first(), _in_batch, Job.created_at)
            .limit(1)
            .with_for_update(of=Job, skip_locked=True)
        )
        if job is None:
            db.rollback()
            return None
        if job.attempts >= MAX_ATTEMPTS:
            message = "The analysis kept failing. Treat the email as unchecked."
            _close(job, "analysis_failed", message)
            batches.job_ended(db, job)
            db.commit()
            continue
        job.status, job.started_at, job.attempts = "running", now, job.attempts + 1
        db.commit()
        return job


def _close(job: Job, code: str | None = None, message: str | None = None) -> None:
    job.status = "failed" if code else "done"
    job.finished_at = datetime.now(UTC)
    job.email = None
    job.error_code, job.error_message = code, message


def _still_ours(db: Session, job: Job) -> Job | None:
    """The row, locked, unless another worker took the job over in the meantime."""
    return db.scalar(
        select(Job)
        .where(Job.id == job.id, Job.status == "running", Job.attempts == job.attempts)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def finish(
    db: Session, settings: Settings, job: Job, result: AnalysisResult, found: Lookups
) -> None:
    """Save the result and delete the email in one transaction."""
    mine = _still_ours(db, job)
    if mine is None:
        db.rollback()
        return
    mark = fingerprint(settings, dkim=bool(found.dns_servers), known=found.version)
    saved = analyses.save(db, mine, result, mark)
    indicators.record(db, saved, result)
    originals.keep(db, saved, mine.email or b"", mine.keep_until)
    mine.analysis_id = saved.id
    _close(mine)
    batches.job_ended(db, mine)
    audit.record(db, "analysis.created", actor=mine.submitter_id, subject=("analysis", saved.id))
    db.commit()


def fail(db: Session, job: Job, code: str, message: str) -> None:
    mine = _still_ours(db, job)
    if mine is not None:
        _close(mine, code, message)
        batches.job_ended(db, mine)
    db.commit()


def forget_old(db: Session) -> None:
    db.execute(delete(Job).where(Job.finished_at < datetime.now(UTC) - timedelta(days=1)))
    db.commit()
