"""Letting a viewer read one analysis or one case."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.models import Role, Share, User
from app.services import analyses, audit
from app.services.auth import CurrentUser
from app.services.errors import InvalidError


def add(
    db: Session,
    viewer_id: uuid.UUID,
    *,
    analysis_id: uuid.UUID | None = None,
    case_id: uuid.UUID | None = None,
) -> bool:
    """Returns False when it was shared already. The caller checks access and commits."""
    viewer = db.get(User, viewer_id)
    if viewer is None or not viewer.is_active or viewer.role != Role.VIEWER:
        raise InvalidError("Share with an active viewer. Analysts can read everything already.")
    made = db.scalar(
        insert(Share)
        .values(
            user_id=viewer_id,
            analysis_id=analysis_id,
            case_id=case_id,
            created_at=datetime.now(UTC),
        )
        .on_conflict_do_nothing()
        .returning(Share.id)
    )
    return made is not None


def readers_of(db: Session, analysis_id: uuid.UUID) -> list[User]:
    """The viewers an analysis was shared with directly. A shared case can add others."""
    query = (
        select(User)
        .join(Share, Share.user_id == User.id)
        .where(Share.analysis_id == analysis_id)
        .order_by(func.lower(User.name), User.id)
    )
    return list(db.scalars(query))


def share_analysis(
    db: Session, user: CurrentUser, analysis_id: uuid.UUID, viewer_id: uuid.UUID
) -> None:
    analyses.get(db, user, analysis_id)
    with analyses.still_there(db):
        added = add(db, viewer_id, analysis_id=analysis_id)
    if added:
        subject = ("analysis", analysis_id)
        audit.record(db, "analysis.shared", actor=user.id, subject=subject, user=str(viewer_id))
    db.commit()


def unshare_analysis(
    db: Session, user: CurrentUser, analysis_id: uuid.UUID, viewer_id: uuid.UUID
) -> None:
    analyses.get(db, user, analysis_id)
    gone = delete(Share).where(Share.analysis_id == analysis_id, Share.user_id == viewer_id)
    if db.scalar(gone.returning(Share.id)) is not None:
        subject = ("analysis", analysis_id)
        audit.record(db, "analysis.unshared", actor=user.id, subject=subject, user=str(viewer_id))
    db.commit()
