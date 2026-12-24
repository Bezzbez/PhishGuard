"""Several emails submitted together.

Every analyst may read every batch, as they may read every analysis. Only the person who created
a batch can send emails to it.
"""

import uuid
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from sqlalchemy import and_, delete, exists, func, or_, select, update
from sqlalchemy.orm import Session, defer

from app.db.models import Analysis, Batch, BatchItem, Job, User
from app.services import analyses, audit
from app.services.auth import CurrentUser
from app.services.errors import InvalidError, NotFoundError, TooManyAttemptsError

MAX_EMAILS = 100
# Emails of one person that may be announced or waiting at the same time, over all their batches.
MAX_WAITING = 3 * MAX_EMAILS
# After this long without any news, emails that were announced count as not received.
PATIENCE = timedelta(minutes=2)
OPEN_JOB = Job.status.in_(("queued", "running"))


class State(StrEnum):
    EXPECTED = "expected"
    MISSING = "missing"
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    # There was a result, but it was deleted or expired.
    DELETED = "deleted"


@dataclass(frozen=True)
class Line:
    """One email of a batch, with its analysis and who submitted that."""

    item: BatchItem
    state: State
    analysis: Analysis | None
    submitter: str


@dataclass(frozen=True)
class Details:
    batch: Batch
    submitter: str
    lines: list[Line]


@dataclass(frozen=True)
class Summary:
    batch: Batch
    submitter: str
    total: int
    finished: int


def clean_name(name: str) -> str:
    """A file name is only shown, never used as a path."""
    return "".join(c for c in name if c.isprintable())[:200] or "Unnamed"


def lock_queue(db: Session, user: CurrentUser) -> None:
    """One submission per person at a time, so that nobody can slip past a limit."""
    db.execute(select(func.pg_advisory_xact_lock(user.id.int & (2**63 - 1))))


def create(db: Session, user: CurrentUser, names: Sequence[str]) -> uuid.UUID:
    """Announce the emails first, so it is known later which ones never arrived."""
    lock_queue(db, user)
    first = clean_name(names[0])[: analyses.FIRST_NAME_CHARS] if names else ""
    more = f" and {len(names) - 1} more" if len(names) > 1 else ""
    batch = add(db, user, first + more, names)
    db.commit()
    return batch.id


def add(db: Session, user: CurrentUser, name: str, names: Sequence[str]) -> Batch:
    """In the same transaction as the caller, who holds the lock on the queue."""
    if not names:
        raise InvalidError("Choose at least one email.")
    if len(names) > MAX_EMAILS:
        raise InvalidError(f"A batch can hold at most {MAX_EMAILS} emails.")
    now = datetime.now(UTC)
    waiting = db.scalar(
        select(func.count())
        .select_from(BatchItem)
        .join(Batch, Batch.id == BatchItem.batch_id)
        .where(
            Batch.submitter_id == user.id,
            BatchItem.finished_at.is_(None),
            or_(BatchItem.job_id.is_not(None), Batch.created_at > now - 5 * PATIENCE),
        )
    )
    if (waiting or 0) + len(names) > MAX_WAITING:
        raise TooManyAttemptsError(
            "Too many of your emails are waiting in other batches. Try again in a few minutes.", 60
        )
    batch = Batch(id=uuid.uuid4(), submitter_id=user.id, created_at=now, name=clean_name(name))
    db.add(batch)
    db.flush()
    db.add_all(
        BatchItem(batch_id=batch.id, position=i, name=clean_name(n)) for i, n in enumerate(names)
    )
    audit.record(
        db, "batch.created", actor=user.id, subject=("batch", batch.id), count=str(len(names))
    )
    return batch


def expect(db: Session, user: CurrentUser, batch_id: uuid.UUID, position: int) -> BatchItem:
    """The announced email, locked, so that a repeated upload cannot count twice."""
    item = db.scalar(
        select(BatchItem)
        .join(Batch, Batch.id == BatchItem.batch_id)
        .where(Batch.id == batch_id, Batch.submitter_id == user.id, BatchItem.position == position)
        .with_for_update(of=BatchItem)
    )
    if item is None:
        raise NotFoundError("This batch does not expect that email. It may have been deleted.")
    return item


def items_of(db: Session, batch: Batch) -> list[BatchItem]:
    query = select(BatchItem).where(BatchItem.batch_id == batch.id).order_by(BatchItem.position)
    return list(db.scalars(query))


def refuse(
    db: Session, user: CurrentUser, batch_id: uuid.UUID, position: int, message: str
) -> None:
    """The upload was refused for good, for example because the file is too large."""
    item = expect(db, user, batch_id, position)
    if item.job_id is None and item.finished_at is None:
        item.finished_at, item.error_message = datetime.now(UTC), message
    db.commit()


def job_ended(db: Session, job: Job) -> None:
    """Called when a job is done or failed, in the same transaction."""
    # Two equal files in a batch share one job.
    db.execute(
        update(BatchItem)
        .where(BatchItem.job_id == job.id)
        .values(
            analysis_id=job.analysis_id,
            finished_at=job.finished_at,
            error_message=job.error_message,
        )
    )


def _state(item: BatchItem, job_status: str | None, *, given_up: bool) -> State:
    if item.finished_at is not None:
        if item.analysis_id is not None:
            return State.DONE
        return State.FAILED if item.error_message else State.DELETED
    if job_status is not None:
        return State.RUNNING if job_status == "running" else State.QUEUED
    return State.MISSING if given_up else State.EXPECTED


def details(db: Session, user: CurrentUser, batch_id: uuid.UUID) -> Details:
    head = db.execute(
        select(Batch, User.name)
        .join(User, User.id == Batch.submitter_id)
        .where(Batch.id == batch_id)
    ).first()
    if head is None:
        raise NotFoundError("This batch does not exist. It may have been deleted.")
    batch, submitter = head
    # The page asks every second, so the largest column stays in the database.
    rows = db.execute(
        select(BatchItem, Job.status, Job.created_at, Analysis, User.name)
        .outerjoin(Job, Job.id == BatchItem.job_id)
        .outerjoin(Analysis, and_(Analysis.id == BatchItem.analysis_id, analyses.visible_to(user)))
        .outerjoin(User, User.id == Analysis.submitter_id)
        .where(BatchItem.batch_id == batch_id)
        .order_by(BatchItem.position)
        .options(defer(Analysis.result))
    ).all()
    news = [batch.created_at]
    for item, _, queued_at, _, _ in rows:
        news += [t for t in (item.finished_at, queued_at) if t is not None]
    given_up = max(news) < datetime.now(UTC) - PATIENCE
    return Details(
        batch,
        submitter,
        [
            Line(item, _state(item, status, given_up=given_up), analysis, name or "")
            for item, status, _, analysis, name in rows
        ],
    )


def recent(
    db: Session, user: CurrentUser, *, mine: bool, offset: int, limit: int
) -> tuple[list[Summary], int]:
    """Newest first."""
    query = select(Batch, User.name).join(User, User.id == Batch.submitter_id)
    if mine:
        query = query.where(Batch.submitter_id == user.id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    page = db.execute(
        query.order_by(Batch.created_at.desc(), Batch.id).offset(offset).limit(limit)
    ).all()
    counts = db.execute(
        select(BatchItem.batch_id, func.count(), func.count(BatchItem.finished_at))
        .where(BatchItem.batch_id.in_([batch.id for batch, _ in page]))
        .group_by(BatchItem.batch_id)
    )
    sizes = {batch_id: (items, finished) for batch_id, items, finished in counts}
    return [Summary(b, name, *sizes.get(b.id, (0, 0))) for b, name in page], total


def export_csv(db: Session, user: CurrentUser, batch_id: uuid.UUID) -> Iterator[str]:
    found = details(db, user, batch_id)
    audit.record(
        db,
        "batch.exported",
        actor=user.id,
        subject=("batch", batch_id),
        count=str(len(found.lines)),
    )
    db.commit()
    columns = ("position", "file", "state", "risk", "score", "subject", "sender", "problem",
               "sha256", "analysis_id", "rules_version")  # fmt: skip
    # The mark at the start tells Excel that the file is UTF-8.
    yield "\ufeff" + ",".join(columns) + "\r\n"
    for line in found.lines:
        a = line.analysis
        result = (a.risk_class, a.score, a.subject, a.sender) if a else ("",) * 4
        origin = (a.sha256, a.id, a.rules_version) if a else ("",) * 3
        problem = line.item.error_message or ""
        values = (line.item.position + 1, line.item.name, line.state, *result, problem, *origin)
        yield ",".join(analyses._cell(v) if v != "" else "" for v in values) + "\r\n"


def delete_empty(db: Session) -> None:
    """Called once an hour by the worker, after old analyses were deleted.

    Without any result, only file names are left. They go a day after the upload, like jobs.
    """
    still_useful = exists().where(
        BatchItem.batch_id == Batch.id,
        or_(
            BatchItem.analysis_id.is_not(None),
            exists().where(Job.id == BatchItem.job_id, OPEN_JOB),
        ),
    )
    yesterday = datetime.now(UTC) - timedelta(days=1)
    db.execute(delete(Batch).where(Batch.created_at < yesterday, ~still_useful))
    db.commit()
