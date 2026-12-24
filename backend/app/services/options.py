"""Settings that administrators change in the interface. Everything here is off by default."""

import ipaddress
import uuid
from collections.abc import Sequence

from sqlalchemy.orm import Session

from app.db.models import Option
from app.services import audit, originals, second_step
from app.services.errors import ConflictError, InvalidError

MAX_SERVERS = 3


def get(db: Session) -> Option:
    return db.get_one(Option, 1)


def change(
    db: Session,
    actor: uuid.UUID,
    *,
    dkim_lookup: bool,
    dns_servers: Sequence[str],
    original_days: int,
    require_second_step: bool,
    lookups_allowed: bool = True,
) -> Option:
    try:
        servers = [str(ipaddress.ip_address(s.strip())) for s in dns_servers if s.strip()]
    except ValueError:
        raise InvalidError("A DNS server must be an IP address, such as 192.0.2.53.") from None
    servers = list(dict.fromkeys(servers))
    if len(servers) > MAX_SERVERS:
        raise InvalidError(f"Use at most {MAX_SERVERS} DNS servers.")
    if dkim_lookup and not lookups_allowed:
        raise InvalidError(
            "This installation keeps the worker off the internet, so lookups cannot work. "
            "The installation guide explains how to allow them."
        )
    if dkim_lookup and not servers:
        raise InvalidError("Enter the DNS server that should answer the lookups.")
    option = db.get_one(Option, 1, with_for_update=True)
    if (option.dkim_lookup, option.dns_servers) != (dkim_lookup, servers):
        _log(db, actor, "dkim_lookup", option.dkim_lookup, dkim_lookup, servers=", ".join(servers))
        option.dkim_lookup, option.dns_servers = dkim_lookup, servers
    if option.original_days != original_days:
        _log(db, actor, "original_days", option.original_days, original_days)
        option.original_days = original_days
        originals.limit_age(db, original_days)
    if option.require_second_step != require_second_step:
        if require_second_step and not second_step.having(db, [actor]):
            raise ConflictError("Turn on the second step for your own account first.")
        _log(db, actor, "require_second_step", option.require_second_step, require_second_step)
        option.require_second_step = require_second_step
    db.commit()
    return option


def _log(db: Session, actor: uuid.UUID, name: str, before: int, after: int, **details: str) -> None:
    def say(value: int) -> str:
        return ("on" if value else "off") if isinstance(value, bool) else str(value)

    audit.record(
        db,
        f"settings.{name}_changed",
        actor=actor,
        subject=None,
        before=say(before),
        after=say(after),
        **details,
    )
