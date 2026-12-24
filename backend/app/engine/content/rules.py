"""Content rules. They look for combinations, because single keywords prove nothing."""

import re

from app.engine.config import EngineConfig
from app.engine.content import text as t
from app.engine.content.lures import LURES
from app.engine.defang import defang_host, defang_text, defang_url, excerpt
from app.engine.domains import belongs_to, is_starter_address, registered_domain
from app.engine.models import AttachmentData, Confidence, Evidence, Hit, ParsedEmail, Place
from app.engine.urls.extract import UrlParts

# Only the start of a long email is read for wording. The result says so.
READ_CHARS = 20_000


# Stories that become more suspicious when the reader is hurried.
_PRESSED = frozenset(
    {
        "content_payment_problem", "content_mailbox_problem", "content_parcel", "content_wallet",
        "content_complaint",
    }
)  # fmt: skip


def _is_web_page(file: AttachmentData) -> bool:
    name = file.filename.lower().rstrip(". ")
    return name.endswith((".html", ".htm", ".shtml", ".xhtml"))


def _quote(label: str, pattern: re.Pattern[str], where: str, subject: str) -> Evidence:
    """An excerpt for reading, plus the exact words so the interface can point at them."""
    found = pattern.search(where)
    words = found[0].strip() if found else ""
    in_subject = bool(words) and words in subject
    return Evidence(
        label=label,
        value=excerpt(t.match_around(pattern, where)),
        place=(Place.SUBJECT if in_subject else Place.BODY) if words else None,
        mark=defang_text(words),
    )


def content_hits(mail: ParsedEmail, urls: list[UrlParts], config: EngineConfig) -> list[Hit]:
    # Quoted replies and long digests would combine phrases from unrelated messages.
    body = "\n".join(
        line for line in mail.text.splitlines() if not line.lstrip().startswith((">", "|"))
    )[:READ_CHARS]
    # Phrases may cross one line break, but not the empty line between subject and body.
    full = f"{mail.subject}\n\n{body}"
    sender = mail.from_[0] if mail.from_ else None
    domain = registered_domain(sender.domain) if sender else ""
    hits: list[Hit] = []

    def quote(label: str, pattern: re.Pattern[str], where: str = full) -> Evidence:
        return _quote(label, pattern, where, mail.subject)

    credentials = t.CREDENTIALS.search(full)
    urgency = t.URGENCY.search(full)
    document = t.DOCUMENT_SENT.search(full) and t.DOCUMENT_OPEN.search(full)
    # A code to scan moves the reader to a phone, away from the protection of the computer.
    scan = t.SCAN_CODE.search(full)
    way_in = bool(urls or mail.forms or mail.attachments or scan)
    if credentials and urgency and way_in:
        hits.append(
            Hit(
                rule_id="content_urgent_credentials",
                evidence=(quote("Pressure", t.URGENCY), quote("Account request", t.CREDENTIALS)),
            )
        )
    elif credentials and way_in:
        hits.append(
            Hit(
                rule_id="content_credential_link",
                evidence=(quote("Account request", t.CREDENTIALS),),
                confidence=Confidence.LOW,
            )
        )

    elif document and any(registered_domain(u.host) != domain for u in urls):
        hits.append(
            Hit(
                rule_id="content_document_lure",
                evidence=(
                    quote("Document", t.DOCUMENT_SENT),
                    quote("Request to open it", t.DOCUMENT_OPEN),
                ),
                confidence=Confidence.LOW,
            )
        )

    web_page = next((a for a in mail.attachments if _is_web_page(a)), None)
    if web_page and t.DOCUMENT_ATTACHED.search(full):
        hits.append(
            Hit(
                rule_id="content_document_web_page",
                evidence=(
                    quote("Document", t.DOCUMENT_ATTACHED),
                    Evidence(label="Attached file", value=excerpt(web_page.filename)),
                ),
            )
        )

    if mixed := t.mixed_script_words(f"{sender.display if sender else ''}\n{full}"):
        hits.append(
            Hit(
                rule_id="content_mixed_script",
                evidence=(
                    Evidence(
                        label="Words",
                        value=excerpt(", ".join(mixed)),
                        place=Place.BODY,
                        mark=mixed[0],
                    ),
                ),
                confidence=Confidence.HIGH,
            )
        )

    if t.BANK_CHANGE.search(full) and t.PAYMENT.search(full):
        hits.append(
            Hit(
                rule_id="content_payment_change",
                evidence=(
                    quote("Changed account", t.BANK_CHANGE),
                    quote("Payment", t.PAYMENT),
                ),
            )
        )

    # A real notice usually links to the company's own site.
    leaves = bool(mail.forms or mail.attachments or scan) or any(
        registered_domain(u.host) != domain for u in urls
    )
    lures = [
        lure
        for lure in LURES
        if (leaves or not lure.needs_way_in)
        and all(p.search(full) for p in (lure.pattern, *lure.also))
    ]
    for lure in lures:
        hits.append(
            Hit(
                rule_id=lure.rule_id,
                evidence=(
                    quote(lure.label, lure.pattern),
                    *(quote("Together with", p) for p in lure.also),
                ),
                confidence=Confidence.LOW,
            )
        )

    pressed = next((lure for lure in lures if lure.rule_id in _PRESSED), None)
    if urgency and pressed and not credentials:
        hits.append(
            Hit(
                rule_id="content_urgent_lure",
                evidence=(quote("Pressure", t.URGENCY), quote(pressed.label, pressed.pattern)),
            )
        )

    if domain and (credentials or document or lures):
        # The subject and opening are where a message says who it is from.
        # "Write to ann@gmail.com" does not claim to be Google.
        opening = t.ADDRESS.sub(" ", f"{mail.subject}\n{body[:600]}")
        for brand in t.brands_named(opening, config.brands):
            if not belongs_to(brand, domain) or is_starter_address(domain):
                hits.append(
                    Hit(
                        rule_id="content_brand_claim",
                        evidence=(
                            Evidence(label="Brand named", value=brand.name),
                            Evidence(label="Sender domain", value=defang_host(domain)),
                            quote("Account request", t.CREDENTIALS)
                            if credentials
                            else quote("Request to open it", t.DOCUMENT_OPEN)
                            if document
                            else quote(lures[0].label, lures[0].pattern),
                        ),
                    )
                )
                break

    if t.GREETING.search(body[:3000]):
        hits.append(
            Hit(
                rule_id="content_generic_greeting",
                evidence=(quote("Greeting", t.GREETING, body[:3000]),),
                confidence=Confidence.LOW,
            )
        )

    if len(mail.hidden_text) > 400:
        hits.append(
            Hit(
                rule_id="content_hidden_text",
                evidence=(
                    Evidence(label="Hidden characters", value=str(len(mail.hidden_text))),
                    Evidence(label="Hidden text", value=excerpt(mail.hidden_text)),
                ),
                confidence=Confidence.LOW,
            )
        )

    for form in mail.forms[:5]:
        target = Evidence(
            label="Form sends to",
            value=defang_url(form.action[:300]) or "(not stated)",
            place=Place.URLS if form.action else None,
            mark=defang_url(form.action[:2000]),
        )
        hits.append(
            Hit(
                rule_id="content_password_form" if form.has_password else "content_form",
                evidence=(target,),
                confidence=Confidence.HIGH if form.has_password else Confidence.MEDIUM,
            )
        )

    words = len(mail.text.split())
    if mail.image_count and words < 15 and mail.links:
        hits.append(
            Hit(
                rule_id="content_image_only",
                evidence=(
                    Evidence(label="Images", value=str(mail.image_count)),
                    Evidence(label="Words of text", value=str(words)),
                ),
                confidence=Confidence.LOW,
            )
        )

    phone = t.PHONE.search(full)
    # A real company signs with its own domain, so its receipts do not match.
    posing = any(
        not belongs_to(b, domain)
        for b in t.brands_named(sender.display if sender else "", config.brands)
    )
    if (
        phone
        and t.CALLBACK.search(full)
        and t.CALL_US.search(full)
        and (t.CANCEL.search(full) or (posing and urgency))
        and (not domain or domain in config.lists.freemail or posing)
    ):
        hits.append(
            Hit(
                rule_id="content_callback",
                evidence=(
                    Evidence(
                        label="Phone number",
                        value=phone[0].strip(),
                        place=Place.BODY,
                        mark=phone[0].strip(),
                    ),
                    quote("Charge", t.CALLBACK),
                    quote("Instruction", t.CALL_US),
                ),
            )
        )

    hits += _bec(mail, full, body, domain, config)
    return hits


def _bec(mail: ParsedEmail, full: str, body: str, domain: str, config: EngineConfig) -> list[Hit]:
    gift, request, secrecy = (p.search(full) for p in (t.GIFT_CARD, t.REQUEST, t.SECRECY))
    # A title counts in the sender's name or in a signature, not anywhere in a newsletter.
    signature = "\n".join(body.splitlines()[-6:])
    display = mail.from_[0].display if mail.from_ else ""
    title = t.EXECUTIVE.search(display) or t.EXECUTIVE.search(signature)
    reply = registered_domain(mail.reply_to[0].domain) if mail.reply_to else ""
    free = config.lists.freemail
    outside = domain in free or (reply in free and reply != domain)
    money = gift or t.PAYMENT.search(full)
    # These messages are short and personal. Newsletters and receipts are not.
    short = len(body.split()) < 250
    if not (short and request and money and outside and (title or (gift and secrecy))):
        return []
    evidence = [_quote("Request", t.REQUEST, full, mail.subject)]
    if title:
        evidence.append(Evidence(label="Executive title", value=title[0]))
    evidence.append(
        _quote("Payment or gift card", t.GIFT_CARD if gift else t.PAYMENT, full, mail.subject)
    )
    evidence.append(
        Evidence(
            label="Personal mail service", value=defang_host(domain if domain in free else reply)
        )
    )
    return [Hit(rule_id="content_bec", evidence=tuple(evidence))]
