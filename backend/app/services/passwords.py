import threading

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.services.errors import ServiceError

MIN_LENGTH = 12
MAX_LENGTH = 200

# Argon2id with the library's current recommended cost.
_hasher = PasswordHasher()
# One hash needs 64 MB on purpose. The others wait, so many logins at once cannot fill the memory.
_PLACES = threading.BoundedSemaphore(4)
# Checked when an account does not exist, so that both cases take the same time.
_DUMMY = _hasher.hash("no account has this password")


def check_strength(password: str, email: str) -> None:
    if not MIN_LENGTH <= len(password) <= MAX_LENGTH:
        raise ServiceError(f"Use a password of {MIN_LENGTH} to {MAX_LENGTH} characters.")
    if len(set(password)) < 5:
        raise ServiceError("Use a password with more different characters.")
    name = email.partition("@")[0].lower()
    # Shorter names are part of too many good passwords.
    if len(name) >= 4 and name in password.lower() and len(password) < 20:
        raise ServiceError("Do not base the password on your email address.")


def hash_password(password: str) -> str:
    with _PLACES:
        return _hasher.hash(password)


def verify(stored: str | None, password: str) -> bool:
    try:
        with _PLACES:
            return _hasher.verify(stored or _DUMMY, password) and stored is not None
    except VerificationError, InvalidHashError:
        return False


def needs_rehash(stored: str) -> bool:
    return _hasher.check_needs_rehash(stored)
