"""Login, sessions and password links."""

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.db.models import (
    LoginChallenge,
    LoginSession,
    Option,
    PasswordResetToken,
    Role,
    SecondFactor,
    User,
)
from app.services import audit, passwords, second_step
from app.services.attempts import digest, forget, limit, take_back
from app.services.errors import ServiceError, SignInRequiredError
from app.settings import Settings


@dataclass(frozen=True)
class CurrentUser:
    id: uuid.UUID
    name: str
    email: str
    role: Role
    csrf_token: str
    second_step: bool
    # The administrator requires the second step, and this user has not set it up yet.
    must_set_up: bool


@dataclass(frozen=True)
class SignIn:
    """The token is for a session, or only for the second step when there is no user yet."""

    token: str
    user: CurrentUser | None


CHALLENGE_MINUTES = 5


def csrf_token(session_token: str) -> str:
    """Derived from the session, so it needs no storage and ends with it."""
    return hmac.new(session_token.encode(), b"csrf", hashlib.sha256).hexdigest()


def csrf_matches(user: CurrentUser, sent: str) -> bool:
    return hmac.compare_digest(user.csrf_token.encode(), sent.encode())


def login(db: Session, settings: Settings, email: str, password: str, ip: str) -> SignIn:
    now = datetime.now(UTC)
    email = email.strip()
    # The account limit includes the address, so an attacker elsewhere cannot lock a user out.
    pair = digest(f"login|{email.lower()}|{ip}")
    _, by_address = limit(
        db,
        settings,
        [
            (pair, settings.login_max_per_account_and_ip),
            (digest(f"login|{ip}"), settings.login_max_per_ip),
        ],
        now,
    )
    # The database lowers both sides, because Python treats some Greek letters differently.
    user = db.scalar(select(User).where(func.lower(User.email) == func.lower(email)))
    checked = user.password_hash if user else None
    correct = passwords.verify(checked, password)
    if user is not None:
        # Checking takes a moment. A new password or a deactivation in the meantime must win.
        same = select(User).where(User.id == user.id).with_for_update()
        user = db.scalar(same.execution_options(populate_existing=True))
        correct = correct and user is not None and user.password_hash == checked
    if user is None or not correct or not user.is_active:
        audit.record(db, "login.failed", actor=None, subject=("user", user.id) if user else None)
        db.commit()
        raise SignInRequiredError("The email address or password is wrong.")
    if user.password_hash and passwords.needs_rehash(user.password_hash):
        user.password_hash = passwords.hash_password(password)
    forget(db, pair)
    # Colleagues behind one address sign in often. Only failures count for the address.
    take_back(db, by_address)
    if not second_step.having(db, [user.id]):
        return _open_session(db, settings, user, now)
    token = secrets.token_urlsafe(32)
    db.execute(delete(LoginChallenge).where(LoginChallenge.expires_at < now))
    db.add(
        LoginChallenge(
            token_hash=digest(token),
            user_id=user.id,
            expires_at=now + timedelta(minutes=CHALLENGE_MINUTES),
        )
    )
    db.commit()
    return SignIn(token, None)


def login_with_code(db: Session, settings: Settings, token: str, code: str) -> SignIn:
    """The second step, after the password was right."""
    now = datetime.now(UTC)
    user = db.scalar(
        select(User)
        .join(LoginChallenge, LoginChallenge.user_id == User.id)
        .where(
            LoginChallenge.token_hash == digest(token),
            LoginChallenge.expires_at > now,
            User.is_active,
        )
    )
    if user is None:
        raise SignInRequiredError("This took too long. Enter your password again.")
    second_step.check(db, settings, user.id, code)
    # One password entry gives one session, even if two correct codes arrive together.
    if not db.execute(
        delete(LoginChallenge)
        .where(LoginChallenge.token_hash == digest(token))
        .returning(LoginChallenge.id)
    ).first():
        raise SignInRequiredError("Enter your password again.")
    return _open_session(db, settings, user, now)


def _open_session(db: Session, settings: Settings, user: User, now: datetime) -> SignIn:
    token = secrets.token_urlsafe(32)
    db.execute(delete(LoginSession).where(LoginSession.expires_at < now))
    db.add(
        LoginSession(
            token_hash=digest(token),
            user_id=user.id,
            created_at=now,
            last_seen_at=now,
            expires_at=now + timedelta(hours=settings.session_max_hours),
        )
    )
    audit.record(db, "login.succeeded", actor=user.id, subject=("user", user.id))
    db.commit()
    return SignIn(token, authenticate(db, settings, token))


def authenticate(
    db: Session, settings: Settings, token: str | None, *, attended: bool = True
) -> CurrentUser:
    """`attended` is False for a page that refreshes while nobody uses it. Then the session still
    ends after the idle time."""
    now = datetime.now(UTC)
    row = (
        db.execute(
            select(LoginSession, User, SecondFactor.confirmed_at.is_not(None), Option)
            .join(User, User.id == LoginSession.user_id)
            .join(Option, Option.id == 1)
            .outerjoin(SecondFactor, SecondFactor.user_id == User.id)
            .where(
                LoginSession.token_hash == digest(token),
                LoginSession.expires_at > now,
                LoginSession.last_seen_at > now - timedelta(minutes=settings.session_idle_minutes),
                User.is_active,
            )
        ).first()
        if token
        else None
    )
    if row is None or token is None:
        raise SignInRequiredError("Sign in to continue.")
    session, user, has_second_step, option = row
    if attended and now - session.last_seen_at > timedelta(minutes=1):
        # No error when the session ends at this very moment.
        seen = update(LoginSession).where(LoginSession.id == session.id).values(last_seen_at=now)
        db.execute(seen.execution_options(synchronize_session=False))
        db.commit()
    return CurrentUser(
        id=user.id,
        name=user.name,
        email=user.email,
        role=Role(user.role),
        csrf_token=csrf_token(token),
        second_step=has_second_step,
        must_set_up=option.require_second_step and not has_second_step,
    )


def logout(db: Session, user: CurrentUser, token: str) -> None:
    db.execute(delete(LoginSession).where(LoginSession.token_hash == digest(token)))
    audit.record(db, "logout", actor=user.id, subject=("user", user.id))
    db.commit()


def end_sessions(db: Session, user_id: uuid.UUID) -> None:
    """Also ends a sign-in that waits for its code."""
    db.execute(delete(LoginChallenge).where(LoginChallenge.user_id == user_id))
    db.execute(delete(LoginSession).where(LoginSession.user_id == user_id))


def withdraw_password_links(db: Session, user_id: uuid.UUID) -> None:
    db.execute(delete(PasswordResetToken).where(PasswordResetToken.user_id == user_id))


def issue_password_link(db: Session, settings: Settings, user_id: uuid.UUID) -> str:
    """A new single-use token. Earlier links for this user stop working."""
    now = datetime.now(UTC)
    token = secrets.token_urlsafe(32)
    withdraw_password_links(db, user_id)
    db.add(
        PasswordResetToken(
            token_hash=digest(token),
            user_id=user_id,
            created_at=now,
            expires_at=now + timedelta(hours=settings.password_link_hours),
        )
    )
    return token


def set_password(db: Session, settings: Settings, token: str, password: str, ip: str) -> None:
    now = datetime.now(UTC)
    limit(db, settings, [(digest(f"reset|{ip}"), settings.login_max_per_ip)], now)
    # The lock makes two simultaneous uses of one link wait for each other.
    link = db.scalar(
        select(PasswordResetToken)
        .where(PasswordResetToken.token_hash == digest(token))
        .with_for_update()
    )
    user = db.get(User, link.user_id) if link else None
    if link is None or user is None or link.expires_at <= now or not user.is_active:
        raise ServiceError("This link is no longer valid. Ask an administrator for a new one.")
    passwords.check_strength(password, user.email)
    user.password_hash = passwords.hash_password(password)
    db.delete(link)
    end_sessions(db, user.id)
    audit.record(db, "password.set", actor=user.id, subject=("user", user.id))
    db.commit()
