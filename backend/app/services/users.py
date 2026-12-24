"""User management, for administrators."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Role, User
from app.services import audit, auth
from app.services.errors import ConflictError, NotFoundError
from app.settings import Settings


def everyone(db: Session, offset: int, limit: int) -> tuple[list[User], int]:
    total = db.scalar(select(func.count()).select_from(User)) or 0
    query = select(User).order_by(func.lower(User.name), User.id).offset(offset).limit(limit)
    return list(db.scalars(query)), total


def active(db: Session) -> list[User]:
    """People who can be given work or access."""
    query = select(User).where(User.is_active).order_by(func.lower(User.name), User.id)
    return list(db.scalars(query.limit(1000)))


def create(
    db: Session, settings: Settings, actor: uuid.UUID | None, email: str, name: str, role: Role
) -> tuple[User, str]:
    """Returns the user and a token for choosing their first password."""
    user = User(email=email.strip(), name=name.strip(), role=role.value, is_active=True)
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ConflictError("Someone already uses this email address.") from None
    db.refresh(user)
    token = auth.issue_password_link(db, settings, user.id)
    audit.record(db, "user.created", actor=actor, subject=("user", user.id), role=role.value)
    db.commit()
    return user, token


def _find(db: Session, user_id: uuid.UUID) -> User:
    user = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if user is None:
        raise NotFoundError("This user does not exist.")
    return user


def update(
    db: Session,
    actor: uuid.UUID,
    user_id: uuid.UUID,
    *,
    name: str | None,
    role: Role | None,
    is_active: bool | None,
) -> User:
    # Locking the administrators in a fixed order means two of them cannot remove each other
    # at the same moment and leave nobody in charge.
    admins = select(User.id).where(User.role == Role.ADMINISTRATOR, User.is_active)
    still = set(db.scalars(admins.order_by(User.id).with_for_update()))
    if actor not in still:
        raise NotFoundError("This user does not exist.")
    user = _find(db, user_id)
    changes_access = (role is not None and role.value != user.role) or (
        is_active is not None and is_active != user.is_active
    )
    if changes_access and user.id == actor:
        raise ConflictError("You cannot change your own role or access. Ask another administrator.")
    if name is not None and name.strip() != user.name:
        # The log shows people under their present name.
        audit.record(
            db, "user.renamed", actor=actor, subject=("user", user.id),
            before=user.name, after=name.strip(),
        )  # fmt: skip
        user.name = name.strip()
    if role is not None and role.value != user.role:
        audit.record(
            db, "user.role_changed", actor=actor, subject=("user", user.id),
            before=user.role, after=role.value,
        )  # fmt: skip
        user.role = role.value
    if is_active is not None and is_active != user.is_active:
        action = "user.reactivated" if is_active else "user.deactivated"
        audit.record(db, action, actor=actor, subject=("user", user.id))
        user.is_active = is_active
    if changes_access:
        auth.end_sessions(db, user.id)
        # A link from before must not open an account that has other rights now.
        auth.withdraw_password_links(db, user.id)
    db.commit()
    return user


def new_password_link(db: Session, settings: Settings, actor: uuid.UUID, user_id: uuid.UUID) -> str:
    user = _find(db, user_id)
    if not user.is_active:
        raise ConflictError("Reactivate this user first.")
    token = auth.issue_password_link(db, settings, user.id)
    audit.record(db, "password.link_created", actor=actor, subject=("user", user.id))
    db.commit()
    return token
