"""Fetches DKIM public keys from DNS. This is opt-in: it tells the signer's DNS that someone looks.

Only the selector and the signing domain leave the system.
"""

import ipaddress
import re
from collections.abc import Sequence

import dns.exception
import dns.name
import dns.rdatatype
import dns.resolver
from dns.rdtypes.ANY.TXT import TXT

from app.engine.domains import within
from app.engine.headers.dkim import MAX_KEY_RECORD_BYTES, KeyAnswer, KeyLookup, valid_key_name

# Names that never have a public key: reserved by RFC 2606, 6761, 6762, 7686, 8375 and 9476,
# kept out of public DNS by ICANN, or commonly used inside networks. Asking a resolver for them
# would only leak them.
_RESERVED = frozenset(
    {
        "alt", "arpa", "example", "internal", "invalid", "local", "localhost", "onion", "test",
        "corp", "home", "mail",
        "domain", "intranet", "lan", "localdomain", "private", "workgroup",
        "example.com", "example.net", "example.org",
    }
)  # fmt: skip

_HAS_KEY = re.compile(rb"(?:^|;)\s*p\s*=")
_OTHER_VERSION = re.compile(rb"\s*v\s*=(?!\s*DKIM1\s*(?:;|$))")


def dns_lookup(servers: Sequence[str], timeout: float = 3.0, *, port: int = 53) -> KeyLookup:
    """Build a lookup that asks only the given servers, by IP address.

    The timeout covers a whole lookup, whatever the number of servers.
    """
    addresses = [_server(s) for s in servers]
    if not addresses:
        raise ValueError("At least one DNS server is needed.")
    if not 0 < timeout <= 30:
        raise ValueError("The DNS timeout must be between 0 and 30 seconds.")

    # configure=False: the system's servers and search domains are never read.
    resolver = dns.resolver.Resolver(configure=False)
    resolver.nameservers = addresses
    resolver.port = port
    resolver.search = []
    resolver.lifetime = timeout
    # Leaves time for two rounds, so one lost packet or one dead server is not the end.
    resolver.timeout = timeout / (2 * len(addresses))
    resolver.use_edns(0, 0, 1232)

    def lookup(selector: str, domain: str) -> KeyAnswer:
        selector, domain = selector.lower(), domain.lower()
        if not valid_key_name(selector, domain) or _reserved(domain):
            return KeyAnswer(None, "refused")
        name = dns.name.from_text(f"{selector}._domainkey.{domain}.")
        try:
            answer = resolver.resolve(name, dns.rdatatype.TXT, search=False)
        except dns.resolver.NXDOMAIN, dns.resolver.NoAnswer:
            return KeyAnswer(None, "missing")
        except dns.exception.DNSException, OSError:
            return KeyAnswer(None, "temporary")
        return _choose([b"".join(r.strings) for r in answer if isinstance(r, TXT)])

    return lookup


def _server(text: str) -> str:
    address = ipaddress.ip_address(text)
    if address.is_unspecified or address.is_multicast:
        raise ValueError("A DNS server must be the address of one machine.")
    return str(address)


def _reserved(domain: str) -> bool:
    return bool(within(domain, _RESERVED))


def _choose(records: list[bytes]) -> KeyAnswer:
    """Pick the key among the TXT records, which may include SPF or wildcard text."""
    keys = {
        r
        for r in records
        if len(r) <= MAX_KEY_RECORD_BYTES and _HAS_KEY.search(r) and not _OTHER_VERSION.match(r)
    }
    # RFC 6376 leaves several keys undefined. DNS returns them in any order, so picking one would
    # make the result change from one run to the next.
    return KeyAnswer(keys.pop()) if len(keys) == 1 else KeyAnswer(None, "missing")
