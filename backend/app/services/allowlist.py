"""Domains that analysts trust for a limited time."""

import hashlib
import re
import unicodedata
import uuid
from datetime import UTC, date, datetime, time
from functools import lru_cache

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import AllowlistEntry, User
from app.engine.config import load_config
from app.engine.defang import defang_host
from app.engine.domains import has_mixed_script, is_ip, registered_domain, to_unicode, within
from app.services import audit
from app.services.auth import CurrentUser
from app.services.errors import ConflictError, InvalidError, NotFoundError

_LABEL = r"[^\W_](?:[^\W_]|-){0,62}"
_DOMAIN = re.compile(rf"{_LABEL}(?:\.{_LABEL})+")


def refang(text: str) -> str:
    """Undo the usual ways to write a domain so that it cannot be clicked."""
    return re.sub(r"[\[({]\.[\])}]", ".", text)


@lru_cache(maxsize=1)
def shared_services() -> frozenset[str]:
    """Domains on which anyone can publish a page, shorten a link or send email.

    Their parents count too: with sites.google.com on the list, google.com is shared.
    """
    lists = load_config().lists
    labels = (h.split(".") for h in lists.freemail | lists.shorteners | lists.free_hosting)
    return frozenset(".".join(p[i:]) for p in labels for i in range(len(p) - 1))


def clean_domain(typed: str) -> str:
    """The registered domain an analyst means, or an error that says what is wrong with it."""
    text = unicodedata.normalize("NFKC", refang(typed.strip())).lower().rstrip(".")
    if len(text) > 253 or not _DOMAIN.fullmatch(text):
        raise InvalidError("Enter only a domain, such as example.com.")
    # The same form as in the addresses of an analyzed email.
    domain = to_unicode(text)
    if is_ip(domain):
        raise InvalidError("An IP address cannot be trusted. Enter a domain.")
    if has_mixed_script(domain):
        raise InvalidError("This name mixes letters of different alphabets, so it is not accepted.")
    # Below a public suffix every name is a registered domain of its own.
    if registered_domain(f"x.{domain}") == f"x.{domain}":
        raise InvalidError("Different owners register names under this ending. Enter one of them.")
    if domain in shared_services() or within(domain, load_config().lists.free_hosting):
        raise InvalidError(
            "Anyone can publish pages, shorten links or send email here, "
            "so this domain cannot be trusted as a whole."
        )
    owner = registered_domain(domain)
    if owner != domain:
        raise InvalidError(
            f"Trust applies to a whole registered domain. For this one, enter {defang_host(owner)}."
        )
    return domain


def last_day() -> date:
    """The latest day on which a new entry may expire: one year from today."""
    today = datetime.now(UTC).date()
    try:
        return today.replace(year=today.year + 1)
    except ValueError:  # 29 February
        return today.replace(year=today.year + 1, day=28)


def add(db: Session, user: CurrentUser, typed: str, reason: str, expires_on: date) -> uuid.UUID:
    """The entry stops working at the start of the day it expires, in UTC."""
    domain = clean_domain(typed)
    now = datetime.now(UTC)
    if not now.date() < expires_on <= last_day():
        raise InvalidError("Choose an expiry date after today and at most one year ahead.")
    db.execute(
        delete(AllowlistEntry).where(
            AllowlistEntry.domain == domain, AllowlistEntry.expires_at <= now
        )
    )
    entry = AllowlistEntry(
        id=uuid.uuid4(),
        domain=domain,
        reason=reason,
        created_by_id=user.id,
        created_at=now,
        expires_at=datetime.combine(expires_on, time.min, UTC),
    )
    db.add(entry)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ConflictError(
            "This domain is already trusted. To change the reason or the date, "
            "remove the entry and add it again."
        ) from None
    audit.record(db, "allowlist.added", actor=user.id, subject=("allowlist", entry.id))
    db.commit()
    return entry.id


def remove(db: Session, user: CurrentUser, entry_id: uuid.UUID) -> None:
    gone = delete(AllowlistEntry).where(AllowlistEntry.id == entry_id)
    if db.scalar(gone.returning(AllowlistEntry.id)) is None:
        raise NotFoundError("This entry does not exist. Someone may have removed it.")
    audit.record(db, "allowlist.removed", actor=user.id, subject=("allowlist", entry_id))
    db.commit()


def page(db: Session, offset: int, limit: int) -> tuple[list[tuple[AllowlistEntry, str]], int]:
    """Entries that work first, the next to expire at the top. Then the expired ones."""
    expired = AllowlistEntry.expires_at <= datetime.now(UTC)
    query = (
        select(AllowlistEntry, User.name)
        .join(User, User.id == AllowlistEntry.created_by_id)
        .order_by(expired, AllowlistEntry.expires_at, AllowlistEntry.domain)
        .offset(offset)
        .limit(limit)
    )
    total = db.scalar(select(func.count()).select_from(AllowlistEntry)) or 0
    return [(entry, name) for entry, name in db.execute(query)], total


def trusted_domains(db: Session) -> frozenset[str]:
    """Registered domains whose entry has not expired."""
    query = select(AllowlistEntry.domain).where(AllowlistEntry.expires_at > datetime.now(UTC))
    return frozenset(db.scalars(query))


def version_of(domains: frozenset[str]) -> str:
    return hashlib.sha256("\n".join(sorted(domains)).encode()).hexdigest()


def version(db: Session) -> str:
    """Changes whenever trusted_domains would."""
    return version_of(trusted_domains(db))
