"""What a trusted domain changes in a result. Findings about links and files always stay.

Anyone can write any address into From, so a trusted sender counts only when a DKIM signature
confirms it. Without that, a trusted domain only explains why bounces or replies go there.
"""

import re

from app.engine.defang import defang_host
from app.engine.domains import registered_domain
from app.engine.models import Address, Hit, Notice, ParsedEmail
from app.engine.scoring.catalog import CATALOG

_REPLY, _RETURN = "sender_reply_to_mismatch", "sender_return_path_mismatch"
# The only rules that trust can answer. All of them are weak and about the route of the email.
# An unusual date stays: it can be the only sign that an old signed email was sent again.
_FROM_VERIFIED = (_RETURN, "sender_message_id_anomaly", "sender_received_anomaly")


def without_trusted(
    hits: list[Hit], mail: ParsedEmail, trusted: frozenset[str], *, sender_verified: bool
) -> tuple[list[Hit], list[Notice]]:
    """The hits that still count, and a notice about what was left out."""
    if not trusted or not mail.from_:
        return hits, []
    sender = registered_domain(mail.from_[0].domain)
    reasons: dict[str, str] = {}
    for rule_id, addresses in ((_REPLY, mail.reply_to), (_RETURN, mail.return_path)):
        others = _other_domains(addresses, sender)
        # One unknown address among trusted ones is enough to keep the finding.
        if others and others <= trusted:
            reasons[rule_id] = ", ".join(defang_host(d) for d in sorted(others))
    if sender_verified and len(mail.from_) == 1 and sender in trusted:
        reason = f"sender {defang_host(sender)}, confirmed by its DKIM signature"
        for rule_id in (*_FROM_VERIFIED, *((_REPLY,) if _signs_reply_to(mail) else ())):
            reasons.setdefault(rule_id, reason)

    left_out = dict.fromkeys(h.rule_id for h in hits if h.rule_id in reasons)
    if not left_out:
        return hits, []
    what = "; ".join(f"“{CATALOG[rule_id].title}” ({reasons[rule_id]})" for rule_id in left_out)
    message = (
        f"Left out, because analysts trust the domain: {what}. "
        "Findings about links, files, wording and imitation are never left out."
    )
    kept = [h for h in hits if h.rule_id not in left_out]
    return kept, [Notice(code="allowlist", message=message)]


def _other_domains(addresses: tuple[Address, ...], sender: str) -> set[str]:
    domains = {registered_domain(a.domain) for a in addresses}
    return domains - {"", sender}


def _signs_reply_to(mail: ParsedEmail) -> bool:
    """A signature may leave out Reply-To. Then someone can add their own and send it again.

    It is not known here which signature was valid, so each of them has to cover it.
    """
    signatures = mail.header("DKIM-Signature")
    return (
        len(mail.header("Reply-To")) == 1
        and bool(signatures)
        and all(
            re.search(r"(?i)(?:^|;)\s*h\s*=[^;]*(?<![\w-])reply-to(?![\w-])", s) for s in signatures
        )
    )
