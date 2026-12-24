"""The audit log. It stores who, what, when and an ID, never addresses or email content."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditEvent, User


def record(
    db: Session,
    action: str,
    *,
    actor: uuid.UUID | None,
    subject: tuple[str, uuid.UUID | str] | None = None,
    **details: str,
) -> None:
    db.add(
        AuditEvent(
            actor_id=actor,
            action=action,
            object_type=subject[0] if subject else None,
            object_id=str(subject[1]) if subject else None,
            details=details,
        )
    )


def page(db: Session, before: int | None, limit: int) -> list[tuple[AuditEvent, str | None]]:
    """Newest first, with the name of the person who acted."""
    query = (
        select(AuditEvent, User.name)
        .outerjoin(User, User.id == AuditEvent.actor_id)
        .order_by(AuditEvent.id.desc())
        .limit(limit)
    )
    if before is not None:
        query = query.where(AuditEvent.id < before)
    return [(event, name) for event, name in db.execute(query)]
