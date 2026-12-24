"""Everything besides the email that can change its result, loaded once per analysis."""

from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.engine.models import Known
from app.services import allowlist, options


@dataclass(frozen=True)
class Lookups:
    # Empty while the DKIM lookup is off.
    dns_servers: tuple[str, ...] = ()
    known: Known = field(default_factory=Known)
    # Changes whenever the allowlist changes.
    version: str = ""


def version(db: Session) -> str:
    return allowlist.version(db)


def load(db: Session) -> Lookups:
    option = options.get(db)
    # Read once: the version must describe exactly the domains that the analysis uses.
    trusted = allowlist.trusted_domains(db)
    return Lookups(
        dns_servers=tuple(option.dns_servers) if option.dkim_lookup else (),
        known=Known(trusted_domains=trusted),
        version=allowlist.version_of(trusted),
    )
