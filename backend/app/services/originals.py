"""Uploaded emails that are kept for a limited time, if an administrator chose so."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.db.models import Analysis, Option, Original
from app.engine.models import InputType
from app.services import analyses, audit
from app.services.auth import CurrentUser
from app.services.errors import ForbiddenError, NotFoundError

_GONE = "The original email is not kept. To examine it again, upload it again."


@dataclass(frozen=True)
class Kept:
    """What is known about an original without reading it."""

    until: datetime | None
    can_delete: bool
    can_open_attached: bool


@dataclass(frozen=True)
class Email:
    """A kept email, ready to be submitted again."""

    data: bytes
    name: str
    input_type: InputType
    embedded_index: int | None
    until: datetime


def keep(db: Session, analysis: Analysis, email: bytes, limit: datetime | None = None) -> None:
    """Called when an analysis is saved, in the same transaction.

    `limit` is the date of the original that was examined again. It may be gone by now.
    """
    # The lock makes a change of the setting wait until this email is saved, so that the change
    # finds it. A change that came first is seen here.
    days = db.scalar(select(Option.original_days).where(Option.id == 1).with_for_update(read=True))
    if not days:
        return
    until = analysis.created_at + timedelta(days=days)
    # Examining a file again must not make it live longer than was promised the first time.
    earlier = db.scalar(
        select(func.min(Original.expires_at))
        .join(Analysis, Analysis.id == Original.analysis_id)
        .where(Analysis.sha256 == analysis.sha256)
    )
    until = min(until, earlier or until, limit or until)
    if until > datetime.now(UTC):
        db.add(Original(analysis_id=analysis.id, email=email, expires_at=until))


def limit_age(db: Session, days: int) -> None:
    """Called when the setting changes, in the same transaction. 0 days means keep nothing."""
    if days == 0:
        db.execute(delete(Original))
        return
    until = Analysis.created_at + timedelta(days=days)
    # Only ever shortens: emails that are already here were kept under the earlier promise.
    db.execute(
        update(Original)
        .where(Original.analysis_id == Analysis.id, Original.expires_at > until)
        .values(expires_at=until)
        .execution_options(synchronize_session=False)
    )
    _delete_expired(db)


def _delete_expired(db: Session) -> None:
    db.execute(delete(Original).where(Original.expires_at <= datetime.now(UTC)))


def delete_expired(db: Session) -> None:
    """Called once an hour by the worker."""
    _delete_expired(db)
    db.commit()


def days_kept(db: Session) -> int:
    return db.scalars(select(Option.original_days).where(Option.id == 1)).one()


def find(db: Session, user: CurrentUser, analysis_id: uuid.UUID) -> Kept:
    analysis, _ = analyses.get(db, user, analysis_id)
    until = db.scalar(
        select(Original.expires_at).where(
            Original.analysis_id == analysis_id, Original.expires_at > datetime.now(UTC)
        )
    )
    return Kept(
        until=until,
        can_delete=until is not None and analyses.may_delete(user, analysis.submitter_id),
        can_open_attached=until is not None and _attached(analysis) != set(),
    )


def _attached(analysis: Analysis) -> set[int]:
    """The attached emails that can be examined from the kept file."""
    # Numbers count from the outermost email. In the result of an attached email they count from
    # that email, so here they would point at the wrong one.
    if analysis.embedded_index is not None:
        return set()
    return {message["index"] for message in analysis.result["embedded_messages"]}


def open_again(
    db: Session, user: CurrentUser, analysis_id: uuid.UUID, embedded_index: int | None
) -> Email:
    """The kept email, or one attached to it. The caller commits, together with the new job."""
    analysis, _ = analyses.get(db, user, analysis_id)
    if embedded_index is not None and embedded_index not in _attached(analysis):
        raise NotFoundError("This attached email cannot be examined from here.")
    kept = db.execute(
        select(Original.email, Original.expires_at).where(
            Original.analysis_id == analysis_id, Original.expires_at > datetime.now(UTC)
        )
    ).first()
    if kept is None:
        raise NotFoundError(_GONE)
    audit.record(db, "original.examined_again", actor=user.id, subject=("analysis", analysis_id))
    return Email(
        data=kept.email,
        name=analysis.name,
        input_type=InputType(analysis.input_type),
        embedded_index=analysis.embedded_index if embedded_index is None else embedded_index,
        until=kept.expires_at,
    )


def delete_one(db: Session, user: CurrentUser, analysis_id: uuid.UUID) -> None:
    analysis, _ = analyses.get(db, user, analysis_id)
    if not analyses.may_delete(user, analysis.submitter_id):
        raise ForbiddenError("Only an administrator can delete the email of someone else.")
    gone = db.scalar(
        delete(Original)
        .where(Original.analysis_id == analysis_id, Original.expires_at > datetime.now(UTC))
        .returning(Original.analysis_id)
    )
    if gone is None:
        raise NotFoundError("The original email is not kept, so there is nothing to delete.")
    audit.record(db, "original.deleted", actor=user.id, subject=("analysis", analysis_id))
    db.commit()
