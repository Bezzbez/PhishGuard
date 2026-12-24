"""Rate limits for guessing: passwords, password links and codes. Also the hash of random tokens."""

import hashlib
import math
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db.models import LoginAttempt
from app.services.errors import TooManyAttemptsError
from app.settings import Settings


def digest(token: str) -> bytes:
    # Tokens are long and random, so a fast hash is enough.
    return hashlib.sha256(token.encode()).digest()


def limit(
    db: Session, settings: Settings, limits: list[tuple[bytes, int]], now: datetime
) -> list[int]:
    """Count this attempt, then refuse it if there were too many. Counting first stops races.

    Returns what was counted, in the order of `limits`, for `take_back`.
    """
    window = timedelta(minutes=settings.login_window_minutes)
    db.execute(delete(LoginAttempt).where(LoginAttempt.at < now - window))
    counted = [LoginAttempt(key=key, at=now) for key, _ in limits]
    db.add_all(counted)
    db.commit()
    for key, most in limits:
        recent = (LoginAttempt.key == key, LoginAttempt.at >= now - window)
        count = db.scalar(select(func.count()).select_from(LoginAttempt).where(*recent)) or 0
        if count > most:
            # Refused attempts count too. Enough of them must be over to leave room for the next.
            query = select(LoginAttempt.at).where(*recent).order_by(LoginAttempt.at)
            frees = db.scalars(query.offset(count - most).limit(1)).first() or now
            wait = max(1, math.ceil((frees + window - now).total_seconds()))
            raise TooManyAttemptsError(
                f"Too many attempts. Try again in {wait // 60 + 1} minutes.", wait
            )
    return [attempt.id for attempt in counted]


def take_back(db: Session, attempt: int) -> None:
    """This one was no guess."""
    db.execute(delete(LoginAttempt).where(LoginAttempt.id == attempt))


def forget(db: Session, key: bytes) -> None:
    db.execute(delete(LoginAttempt).where(LoginAttempt.key == key))
