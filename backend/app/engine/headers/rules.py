"""Sender and header rules, and the authentication results reported by headers."""

import itertools
import re
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

from app.engine.config import EngineConfig
from app.engine.content.text import brands_named
from app.engine.defang import defang_host, excerpt
from app.engine.domains import (
    belongs_to,
    brand_in_host,
    is_starter_address,
    lookalike_of,
    registered_domain,
)
from app.engine.models import (
    AuthenticationSummary,
    AuthStatus,
    Confidence,
    DkimSignature,
    Evidence,
    Hit,
    ParsedEmail,
    Place,
    ReportedAuth,
)

_ADDRESS = re.compile(r"[\w.+-]{1,64}@([\w-]{1,63}(?:\.[\w-]{1,63}){1,8})")
_METHOD = re.compile(r"(?i)(?:^|;)\s*(spf|dkim|dmarc|arc)\s*=\s*([a-z]+)([^;]*)")
_QUOTED_OR_COMMENT = re.compile(r'"(?:[^"\\]|\\.)*"|\([^()]*\)')
_STATUS = {
    "pass": AuthStatus.PASS,
    "fail": AuthStatus.FAIL,
    "hardfail": AuthStatus.FAIL,
    "softfail": AuthStatus.SOFTFAIL,
    "neutral": AuthStatus.NEUTRAL,
    "none": AuthStatus.NONE,
    "temperror": AuthStatus.TEMPERROR,
    "permerror": AuthStatus.PERMERROR,
}


def _parse_date(value: str) -> datetime | None:
    try:
        parsed = parsedate_to_datetime(value)
        return (parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)).astimezone(UTC)
    except ValueError, TypeError, IndexError, OverflowError:
        return None


def sender_hits(mail: ParsedEmail, config: EngineConfig) -> list[Hit]:
    hits: list[Hit] = []
    # A name without a dot cannot receive or send mail on the internet.
    if not mail.headers_rebuilt and (len(mail.from_) != 1 or "." not in mail.from_[0].domain):
        shown = "; ".join(mail.header("From")) or "(no From header)"
        hits.append(
            Hit(
                rule_id="sender_from_invalid",
                evidence=(Evidence(place=Place.FROM, label="From", value=excerpt(shown)),),
                confidence=Confidence.HIGH,
            )
        )
    if mail.from_:
        hits += _identity_hits(mail, config)
        hits += _routing_hits(mail, config)
    if not mail.headers_rebuilt:
        hits += _trace_hits(mail)
    return hits


def _identity_hits(mail: ParsedEmail, config: EngineConfig) -> list[Hit]:
    hits = []
    sender = mail.from_[0]
    domain = registered_domain(sender.domain)
    shown = Evidence(
        place=Place.FROM, label="From", value=excerpt(f"{sender.display} <{sender.address}>")
    )
    if domain:
        imitated = lookalike_of(domain, config.brands) or brand_in_host(
            sender.domain, config.brands
        )
        if imitated:
            hits.append(
                Hit(
                    rule_id="sender_lookalike_domain",
                    evidence=(
                        shown,
                        Evidence(label="Sender domain", value=defang_host(sender.domain)),
                        Evidence(label="Resembles", value=imitated.name),
                    ),
                )
            )
        for brand in brands_named(sender.display, config.brands):
            if not belongs_to(brand, domain) or is_starter_address(domain):
                hits.append(
                    Hit(
                        rule_id="sender_brand_display_name",
                        evidence=(
                            shown,
                            Evidence(label="Claimed brand", value=brand.name),
                            Evidence(label="Sender domain", value=defang_host(sender.domain)),
                        ),
                    )
                )
                break
    if is_starter_address(domain):
        hits.append(
            Hit(
                rule_id="sender_starter_address",
                evidence=(
                    shown,
                    Evidence(label="Sender domain", value=defang_host(sender.domain)),
                ),
                confidence=Confidence.LOW,
            )
        )
    if claimed := _claimed_recipient_org(mail, domain, config):
        hits.append(
            Hit(
                rule_id="sender_claims_recipient_org",
                evidence=(
                    shown,
                    Evidence(label="Recipient's domain", value=defang_host(claimed)),
                    Evidence(label="Sender domain", value=defang_host(sender.domain) or "(none)"),
                ),
            )
        )
    inner = _ADDRESS.search(sender.display)
    if inner and registered_domain(inner[1].lower()) != domain:
        hits.append(
            Hit(
                rule_id="sender_address_in_display_name",
                evidence=(
                    Evidence(label="Address shown in the name", value=inner[0]),
                    Evidence(place=Place.FROM, label="Actual address", value=sender.address),
                ),
                confidence=Confidence.HIGH,
            )
        )
    return hits


def _claimed_recipient_org(mail: ParsedEmail, domain: str, config: EngineConfig) -> str:
    """The recipient's own domain, when the sender's name uses it from somewhere else."""
    # An address in the name has its own rule.
    display = _ADDRESS.sub(" ", mail.from_[0].display.lower())
    for address in sorted(mail.recipients):
        own = registered_domain(address.rpartition("@")[2])
        if "." not in own or own == domain or own in config.lists.freemail:
            continue
        if re.search(rf"(?<![\w@-]){re.escape(own)}(?![\w-])", display):
            return own
    return ""


def _routing_hits(mail: ParsedEmail, config: EngineConfig) -> list[Hit]:
    hits: list[Hit] = []
    sender = mail.from_[0]
    domain = registered_domain(sender.domain)
    if not domain:
        return hits
    shown = Evidence(place=Place.FROM, label="From", value=sender.address)
    for reply in mail.reply_to:
        other = registered_domain(reply.domain)
        if not other or other == domain:
            continue
        freemail = other in config.lists.freemail and domain not in config.lists.freemail
        hits.append(
            Hit(
                rule_id="sender_reply_to_freemail" if freemail else "sender_reply_to_mismatch",
                evidence=(
                    shown,
                    Evidence(place=Place.REPLY_TO, label="Reply-To", value=reply.address),
                ),
                confidence=Confidence.MEDIUM if freemail else Confidence.LOW,
            )
        )
        break
    for path in mail.return_path:
        other = registered_domain(path.domain)
        if other and other != domain:
            hits.append(
                Hit(
                    rule_id="sender_return_path_mismatch",
                    evidence=(
                        shown,
                        Evidence(place=Place.RETURN_PATH, label="Return-Path", value=path.address),
                    ),
                    confidence=Confidence.LOW,
                )
            )
    return hits


def _trace_hits(mail: ParsedEmail) -> list[Hit]:
    hits = []
    if not re.fullmatch(r"<[^<>\s@]+@[^<>\s@]+>", mail.message_id):
        hits.append(
            Hit(
                rule_id="sender_message_id_anomaly",
                evidence=(
                    Evidence(
                        place=Place.MESSAGE_ID,
                        label="Message-ID",
                        value=excerpt(mail.message_id) or "(missing)",
                    ),
                ),
                confidence=Confidence.LOW,
            )
        )
    received = mail.header("Received")
    times = [(r, _parse_date(r.rpartition(";")[2].strip())) for r in received[:50]]
    hops = [(r, t) for r, t in times if t is not None]
    sent = _parse_date(mail.date)
    if sent is None:
        hits.append(
            Hit(
                rule_id="sender_date_anomaly",
                evidence=(
                    Evidence(
                        place=Place.DATE, label="Date", value=excerpt(mail.date) or "(missing)"
                    ),
                ),
                confidence=Confidence.LOW,
            )
        )
    elif hops and abs((hops[0][1] - sent).total_seconds()) > 2 * 86400:
        hits.append(
            Hit(
                rule_id="sender_date_anomaly",
                evidence=(
                    Evidence(place=Place.DATE, label="Date", value=excerpt(mail.date)),
                    Evidence(label="Last received", value=hops[0][1].isoformat()),
                ),
                confidence=Confidence.LOW,
            )
        )
    # Received headers are added on top, so times should fall as we read down.
    for (_, newer), (_, older) in itertools.pairwise(hops):
        if (older - newer).total_seconds() > 3600:
            hits.append(
                Hit(
                    rule_id="sender_received_anomaly",
                    evidence=(
                        Evidence(label="Earlier hop", value=older.isoformat()),
                        Evidence(label="Next hop", value=newer.isoformat()),
                    ),
                    confidence=Confidence.LOW,
                )
            )
            break
    return hits


def reported_authentication(
    mail: ParsedEmail, trusted_ids: frozenset[str], dkim_note: str
) -> tuple[AuthenticationSummary, list[Hit]]:
    """Read the topmost Authentication-Results header only. Lower ones are easier to forge."""
    notes = [
        "SPF cannot be verified from an uploaded file, because the connecting IP address "
        "cannot be trusted.",
        dkim_note,
    ]
    headers = mail.header("Authentication-Results")
    if not headers:
        return AuthenticationSummary(
            reported=(), reporting_server="", reported_trusted=False, notes=tuple(notes)
        ), []
    # Comments in brackets are free text and may contain anything.
    # Quoted text may contain a semicolon, which would look like the start of another result.
    value = _QUOTED_OR_COMMENT.sub(
        lambda m: m[0].replace(";", ",") if m[0][0] == '"' else " ", headers[0]
    )
    server = (value.partition(";")[0].split() or [""])[0].lower()
    trusted = server in trusted_ids
    reported = tuple(
        ReportedAuth(
            method=m[1].upper(),
            status=_STATUS.get(m[2].lower(), AuthStatus.UNKNOWN),
            detail=excerpt(m[3]),
        )
        for m in _METHOD.finditer(value)
    )[:20]
    notes.append(
        "Results reported by your trusted server. They are reported, not verified."
        if trusted
        else "These results come from a header that anyone can forge. The server is not in the "
        "trusted list, so they do not affect the score."
    )
    hits = []
    if trusted:
        for method in ("DMARC", "SPF", "DKIM"):
            results = [r for r in reported if r.method == method]
            # One valid DKIM signature is enough, even when another one fails.
            if any(r.status is AuthStatus.PASS for r in results):
                continue
            failed = next((r for r in results if r.status is AuthStatus.FAIL), None)
            if failed:
                hits.append(
                    Hit(
                        rule_id=f"auth_reported_{method.lower()}_fail",
                        evidence=(
                            Evidence(
                                label=f"{method} reported by {defang_host(server)}",
                                value=f"{failed.status} {failed.detail}".strip(),
                            ),
                        ),
                    )
                )
    return AuthenticationSummary(
        reported=reported,
        reporting_server=defang_host(server),
        reported_trusted=trusted,
        notes=tuple(notes),
    ), hits


def with_signatures(
    auth: AuthenticationSummary, signatures: tuple[DkimSignature, ...]
) -> tuple[AuthenticationSummary, list[Hit]]:
    """Add the verified signatures. One valid signature is enough, even when another one fails."""
    if not signatures:
        return auth, []
    statuses = [s.status for s in signatures]
    best = AuthStatus.PASS if AuthStatus.PASS in statuses else statuses[0]
    failed = next((s for s in signatures if s.status is AuthStatus.FAIL), None)
    hits = []
    if failed and best is not AuthStatus.PASS:
        evidence = Evidence(
            label=f"Signature of {defang_host(excerpt(failed.domain))}", value=failed.note
        )
        hits.append(Hit(rule_id="auth_dkim_fail", evidence=(evidence,), confidence=Confidence.LOW))
    shown = tuple(
        s.model_copy(
            update={"domain": defang_host(excerpt(s.domain)), "selector": excerpt(s.selector)}
        )
        for s in signatures
    )
    return auth.model_copy(update={"verified_dkim": best, "signatures": shown}), hits
