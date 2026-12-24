"""The second sign-in step: codes from an authenticator app (TOTP, RFC 6238) and recovery codes."""

import base64
import hashlib
import hmac
import math
import secrets
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import quote

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.models import LoginChallenge, LoginSession, Option, RecoveryCode, SecondFactor, User
from app.services import attempts, audit, passwords
from app.services.errors import ConflictError, InvalidError, NotFoundError
from app.settings import Settings

STEP_SECONDS = 30
RECOVERY_CODES = 10
# In a row, over any time. Someone who knows the password could otherwise guess for months.
MOST_FAILURES = 50
_NONCE = 12
_WRONG = "This code is wrong or was already used. Wait for the next one and try again."


@dataclass(frozen=True)
class Enrollment:
    secret: str
    # One string per row of the QR code, "1" for a dark square.
    qr: list[str]


def code_at(secret: bytes, step: int) -> str:
    mac = hmac.digest(secret, step.to_bytes(8, "big"), hashlib.sha1)
    start = mac[-1] & 15
    number = int.from_bytes(mac[start : start + 4], "big") & 0x7FFFFFFF
    return f"{number % 1_000_000:06}"


def _matching_step(secret: bytes, code: str, now: datetime, after: int) -> int | None:
    """The time step of this code, if it is current and newer than the last one used."""
    current = int(now.timestamp()) // STEP_SECONDS
    # Phones and servers disagree about the time by a few seconds.
    for step in (current, current - 1, current + 1):
        if step > after and hmac.compare_digest(code_at(secret, step), code):
            return step
    return None


def _cipher(settings: Settings) -> AESGCM:
    key = settings.secret_key.get_secret_value()
    if not key:
        raise ConflictError(
            "This server has no secret key yet. An administrator must run the setup command again "
            "and restart PhishGuard."
        )
    return AESGCM(hashlib.sha256(b"second step|" + key.encode()).digest())


def _seal(settings: Settings, user_id: uuid.UUID, secret: bytes) -> bytes:
    nonce = secrets.token_bytes(_NONCE)
    # The user ID is part of the seal, so a secret cannot be moved to another account.
    return nonce + _cipher(settings).encrypt(nonce, secret, user_id.bytes)


def _open(settings: Settings, factor: SecondFactor) -> bytes:
    sealed = factor.secret
    try:
        return _cipher(settings).decrypt(sealed[:_NONCE], sealed[_NONCE:], factor.user_id.bytes)
    except InvalidTag:
        raise ConflictError(
            "The secret key of this server has changed, so codes cannot be checked. "
            "Ask an administrator to remove your second step."
        ) from None


def having(db: Session, user_ids: Iterable[uuid.UUID]) -> set[uuid.UUID]:
    """Those of these users who have the second step turned on."""
    query = select(SecondFactor.user_id).where(
        SecondFactor.user_id.in_(list(user_ids)), SecondFactor.confirmed_at.is_not(None)
    )
    return set(db.scalars(query))


def _qr(text: str) -> list[str]:
    # Loaded here, because only this needs it.
    import zxingcpp

    image = zxingcpp.create_barcode(text, zxingcpp.BarcodeFormat.QRCode).to_image(
        scale=1, add_quiet_zones=False
    )
    dots = memoryview(image).tobytes()  # One byte per square: 0 is dark.
    size = math.isqrt(len(dots))
    return [
        "".join("0" if dot else "1" for dot in dots[row : row + size])
        for row in range(0, len(dots), size)
    ]


def start(db: Session, settings: Settings, user_id: uuid.UUID, password: str) -> Enrollment:
    """A new secret for the authenticator app. Nothing changes until a code confirms it."""
    key = attempts.digest(f"start|{user_id}")
    now = datetime.now(UTC)
    attempts.limit(db, settings, [(key, settings.login_max_per_account_and_ip)], now)
    user = db.get_one(User, user_id)
    # A stolen session alone must not be enough to attach somebody else's phone.
    if not passwords.verify(user.password_hash, password):
        raise InvalidError("The password is wrong.")
    if having(db, [user_id]):
        raise ConflictError("The second step is already on.")
    secret = secrets.token_bytes(20)
    values = {"secret": _seal(settings, user_id, secret), "last_step": 0, "failures": 0}
    row = insert(SecondFactor).values(user_id=user_id, **values)
    db.execute(
        row.on_conflict_do_update(
            index_elements=[SecondFactor.user_id],
            set_=values,
            where=SecondFactor.confirmed_at.is_(None),
        )
    )
    attempts.forget(db, key)
    db.commit()
    text = base64.b32encode(secret).decode()
    label = quote(f"PhishGuard:{user.email}", safe="")
    return Enrollment(
        secret=text, qr=_qr(f"otpauth://totp/{label}?secret={text}&issuer=PhishGuard")
    )


def confirm(
    db: Session, settings: Settings, user_id: uuid.UUID, code: str, session_token: str
) -> list[str]:
    """Turn the second step on. Returns the recovery codes, which are shown only now."""
    factor = _factor(db, settings, user_id, confirmed=False)
    if factor is None:
        raise ConflictError("Start again: there is no second step to confirm.")
    _use_code(db, settings, factor, code)
    now = datetime.now(UTC)
    factor.confirmed_at = now
    codes = _new_recovery_codes(db, user_id)
    # Whoever else is signed in as this user got in with the password alone.
    db.execute(
        delete(LoginSession).where(
            LoginSession.user_id == user_id,
            LoginSession.token_hash != attempts.digest(session_token),
        )
    )
    audit.record(db, "second_step.enabled", actor=user_id, subject=("user", user_id))
    db.commit()
    return codes


def check(db: Session, settings: Settings, user_id: uuid.UUID, code: str) -> None:
    """Accept a code from the app or a recovery code, once. The caller commits."""
    factor = _factor(db, settings, user_id, confirmed=True)
    if factor is None:
        raise ConflictError("The second step is not on.")
    _use_code(db, settings, factor, code)


def replace_recovery_codes(
    db: Session, settings: Settings, user_id: uuid.UUID, code: str
) -> list[str]:
    check(db, settings, user_id, code)
    codes = _new_recovery_codes(db, user_id)
    audit.record(db, "second_step.codes_replaced", actor=user_id, subject=("user", user_id))
    db.commit()
    return codes


def turn_off(db: Session, settings: Settings, user_id: uuid.UUID, code: str) -> None:
    if db.get_one(Option, 1).require_second_step:
        raise ConflictError("Your administrator requires the second step for everyone.")
    check(db, settings, user_id, code)
    _remove(db, user_id)
    audit.record(db, "second_step.disabled", actor=user_id, subject=("user", user_id))
    db.commit()


def reset(db: Session, actor: uuid.UUID | None, user_id: uuid.UUID) -> None:
    """For someone who lost their phone and their recovery codes."""
    if db.get(User, user_id) is None:
        raise NotFoundError("This user does not exist.")
    if actor == user_id:
        raise ConflictError("Turn off your own second step on your account page.")
    if not having(db, [user_id]):
        raise ConflictError("The second step is not on for this user.")
    _remove(db, user_id)
    db.execute(delete(LoginSession).where(LoginSession.user_id == user_id))
    audit.record(db, "second_step.reset", actor=actor, subject=("user", user_id))
    db.commit()


def recovery_codes_left(db: Session, user_id: uuid.UUID) -> int:
    return len(db.scalars(select(RecoveryCode.id).where(RecoveryCode.user_id == user_id)).all())


def _remove(db: Session, user_id: uuid.UUID) -> None:
    for table in (SecondFactor, RecoveryCode, LoginChallenge):
        db.execute(delete(table).where(table.user_id == user_id))


def _factor(
    db: Session, settings: Settings, user_id: uuid.UUID, *, confirmed: bool
) -> SecondFactor | None:
    """The locked row, after counting this attempt."""
    key = attempts.digest(f"code|{user_id}")
    # Not per address: someone who guesses codes knows the password and may use many addresses.
    attempts.limit(db, settings, [(key, settings.login_max_per_account_and_ip)], datetime.now(UTC))
    factor = db.scalar(
        select(SecondFactor).where(SecondFactor.user_id == user_id).with_for_update()
    )
    return factor if factor and (factor.confirmed_at is not None) == confirmed else None


def _use_code(db: Session, settings: Settings, factor: SecondFactor, code: str) -> None:
    if factor.failures >= MOST_FAILURES:
        raise ConflictError(
            "The second step is locked after too many wrong codes. Someone may know your password. "
            "Ask an administrator to remove the step and to send you a new password link."
        )
    code = "".join(code.split()).replace("-", "").upper()
    if code.isascii() and code.isdigit() and len(code) == 6:
        step = _matching_step(_open(settings, factor), code, datetime.now(UTC), factor.last_step)
        if step is not None:
            factor.last_step = step
    else:
        step = None
        if factor.confirmed_at is not None:
            used = delete(RecoveryCode).where(
                RecoveryCode.user_id == factor.user_id,
                RecoveryCode.code_hash == attempts.digest(code),
            )
            step = db.scalar(used.returning(1))
    if step is None:
        factor.failures += 1
        audit.record(db, "second_step.failed", actor=None, subject=("user", factor.user_id))
        db.commit()
        raise InvalidError(_WRONG)
    factor.failures = 0
    attempts.forget(db, attempts.digest(f"code|{factor.user_id}"))


def _new_recovery_codes(db: Session, user_id: uuid.UUID) -> list[str]:
    db.execute(delete(RecoveryCode).where(RecoveryCode.user_id == user_id))
    codes = [base64.b32encode(secrets.token_bytes(10)).decode() for _ in range(RECOVERY_CODES)]
    db.add_all(RecoveryCode(user_id=user_id, code_hash=attempts.digest(c)) for c in codes)
    return ["-".join(c[i : i + 4] for i in range(0, 16, 4)) for c in codes]
