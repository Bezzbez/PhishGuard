"""The engine's entry point: bytes in, explained result out."""

import hashlib

from app.engine.allowlist import without_trusted
from app.engine.attachments.rules import attachment_hits
from app.engine.config import EngineConfig, load_config
from app.engine.content.rules import READ_CHARS, content_hits
from app.engine.content.text import language
from app.engine.defang import defang_text, excerpt
from app.engine.headers.dkim import KeyLookup, verify_dkim
from app.engine.headers.rules import reported_authentication, sender_hits, with_signatures
from app.engine.models import (
    Address,
    AnalysisResult,
    AuthenticationSummary,
    AuthStatus,
    Category,
    CheckState,
    CheckSummary,
    DkimSignature,
    EmailSummary,
    ImageReader,
    ImageReport,
    InputType,
    Known,
    Limits,
    Notice,
    ParsedEmail,
    ScoreThresholds,
    Versions,
)
from app.engine.parsing.outlook import is_msg, msg_to_email
from app.engine.parsing.parser import parse_email, parse_text
from app.engine.scoring.score import build_findings, category_scores, classify
from app.engine.urls.extract import extract_urls, qr_links
from app.engine.urls.rules import url_hits

ENGINE_VERSION = "0.2.1"


def analyze(
    data: bytes,
    input_type: InputType = InputType.EMAIL,
    *,
    limits: Limits | None = None,
    trusted_authserv_ids: frozenset[str] = frozenset(),
    embedded_index: int | None = None,
    config: EngineConfig | None = None,
    read_images: ImageReader | None = None,
    dkim_keys: KeyLookup | None = None,
    known: Known | None = None,
) -> AnalysisResult:
    limits = limits or Limits()
    config = config or load_config()
    known = known or Known()
    is_email = input_type is InputType.EMAIL
    if is_email:
        mail = _read_email(data, limits, embedded_index)
    else:
        mail = parse_text(data.decode("utf-8", "replace"), limits)

    codes = read_images(mail.images) if read_images and mail.images else None
    if codes:
        found_links = qr_links(t for texts in codes.texts for t in texts)
        mail = mail.model_copy(update={"links": (*mail.links, *found_links)})

    urls, urls_cut = extract_urls(mail, limits.max_urls)
    url_infos, hits = url_hits(urls, mail, config)
    hits += content_hits(mail, urls, config)
    attachments, found = attachment_hits(mail)
    hits += found
    signatures: tuple[DkimSignature, ...] = ()
    dkim_note = "DKIM signatures were not checked cryptographically."
    if dkim_keys and is_email:
        if embedded_index is not None or is_msg(data):
            dkim_note = (
                "DKIM can only be checked for an email that is uploaded as its own .eml file."
            )
        else:
            sender = mail.from_[0].domain if len(mail.from_) == 1 else ""
            signatures = verify_dkim(data, sender, dkim_keys)
            dkim_note = (
                "DKIM signatures were checked with the public keys in DNS."
                if signatures
                else "The email has no DKIM signature."
            )
    auth, found = reported_authentication(mail, trusted_authserv_ids, dkim_note)
    hits += found
    auth, found = with_signatures(auth, signatures)
    hits += found
    if is_email:
        hits += sender_hits(mail, config)

    spoken = language(mail.text)
    limitations = _limitations(mail, is_email, urls_cut, spoken, limits, codes)
    verified = any(s.status is AuthStatus.PASS and s.aligned for s in signatures)
    hits, notes = without_trusted(hits, mail, known.trusted_domains, sender_verified=verified)
    limitations += notes
    findings = build_findings(hits, config, sender_verified=verified)
    gaps = _gaps(mail, is_email, bool(urls), urls_cut)
    if codes and codes.left_out:
        gaps.append("There are too many images to check all of them for QR codes.")
    score, risk, reason = classify(findings, gaps, config)
    return AnalysisResult(
        recipients=mail.recipients,
        input_type=input_type,
        sha256=hashlib.sha256(data).hexdigest(),
        size=len(data),
        risk_class=risk,
        score=score,
        class_reason=reason,
        thresholds=ScoreThresholds(**config.thresholds.model_dump()),
        findings=tuple(findings),
        category_scores=category_scores(findings, config),
        checks=_checks(mail, is_email, urls_cut, spoken, auth, _unread_images(mail, codes)),
        email=_summary(mail),
        authentication=auth,
        urls=url_infos,
        attachments=attachments,
        embedded_messages=tuple(
            e.model_copy(update={"subject": excerpt(e.subject), "sender": excerpt(e.sender)})
            for e in mail.embedded
        ),
        warnings=mail.warnings,
        limitations=tuple(limitations),
        versions=Versions(engine=ENGINE_VERSION, rules_config=config.version),
    )


def _read_email(data: bytes, limits: Limits, embedded_index: int | None) -> ParsedEmail:
    if not is_msg(data):
        return parse_email(data, limits, embedded_index)
    converted = msg_to_email(data, limits)
    mail = parse_email(converted.data, limits, embedded_index)
    missing = "msg_no_headers" if embedded_index is None else "msg_embedded_no_headers"
    return mail.model_copy(
        update={
            "warnings": (*converted.warnings, *mail.warnings),
            "truncated": converted.truncated or mail.truncated,
            "headers_rebuilt": any(w.code == missing for w in converted.warnings),
        }
    )


def _summary(mail: ParsedEmail) -> EmailSummary:
    def show(addresses: tuple[Address, ...]) -> tuple[str, ...]:
        return tuple(
            excerpt(f"{a.display} <{a.address}>" if a.display else a.address) for a in addresses
        )

    return EmailSummary(
        subject=excerpt(mail.subject, 500),
        from_=show(mail.from_),
        reply_to=show(mail.reply_to),
        return_path=show(mail.return_path),
        to=show(mail.to[:20]),
        date=excerpt(mail.date),
        message_id=excerpt(mail.message_id),
        text=defang_text(mail.text),
        text_shortened=False,
    )


def _limitations(
    mail: ParsedEmail,
    is_email: bool,
    urls_cut: bool,
    spoken: str | None,
    limits: Limits,
    codes: ImageReport | None,
) -> list[Notice]:
    notes: list[Notice] = []

    def add(code: str, message: str) -> None:
        notes.append(Notice(code=code, message=message))

    if not is_email:
        add("text_only", "Only wording and links were checked. Plain text has no sender, "
            "authentication or attachment information.")  # fmt: skip
    if mail.forwarded_inline:
        add("forwarded", "This looks like a forwarded email. The original headers are gone, "
            "so the sender shown is whoever forwarded it. Ask for the original.")  # fmt: skip
    if mail.embedded:
        add("embedded", "Another email is attached. Analyze it separately: "
            "this result covers the outer email only.")  # fmt: skip
    if urls_cut:
        add("too_many_urls", f"Only the first {limits.max_urls} URLs were checked.")
    if mail.encrypted:
        add("encrypted", "The email is encrypted, so its content could not be checked.")
    if spoken == "other":
        add("language", "The text does not appear to be English or French. Content rules only "
            "support these languages, so content analysis was limited.")  # fmt: skip
    if _urls_present(mail):
        add("urls_not_visited", "Links were judged by their structure only. "
            "They were not visited or looked up.")  # fmt: skip
    if mail.image_count or mail.images:
        add("images", "Words inside images were not read.")
    if unread := _unread_images(mail, codes):
        add("qr_not_read", f"{_images(unread)} could not be fully checked for QR codes.")
    if mail.remote_images:
        add("remote_images", f"{_images(mail.remote_images)} would load from the internet. "
            "PhishGuard did not fetch them, so QR codes in them were not checked.")  # fmt: skip
    if codes and any(not qr_links([t]) for texts in codes.texts for t in texts):
        add("qr_other", "A QR code holds something other than a web address, such as contact, "
            "Wi-Fi or payment details. PhishGuard does not judge it.")  # fmt: skip
    if any(
        a.filename.lower().endswith(".pdf") or a.declared_type == "application/pdf"
        for a in mail.attachments
    ):
        add("pdf", "PDF files were not opened, so links and QR codes inside them were not checked.")
    elif mail.attachments:
        add("attachments_closed", "Attachments were not opened, except to look for QR codes in "
            "images. Only their names, sizes and first bytes were checked."
            if codes
            else "Attachments were not opened. "
            "Only their names, sizes and first bytes were checked.")  # fmt: skip
    return notes


def _unread_images(mail: ParsedEmail, codes: ImageReport | None) -> int:
    return codes.not_read if codes else len(mail.images)


def _images(count: int) -> str:
    return "1 image" if count == 1 else f"{count} images"


def _urls_present(mail: ParsedEmail) -> bool:
    return bool(mail.links or "://" in mail.text or "www." in mail.text)


def _gaps(mail: ParsedEmail, is_email: bool, has_urls: bool, urls_cut: bool) -> list[str]:
    """Reasons that make a LOW verdict impossible to defend."""
    gaps = []
    if not is_email:
        gaps.append("The sender could not be checked, because only text was provided.")
    elif not any(a.domain for a in mail.from_):
        gaps.append("The sender could not be checked.")
    if mail.encrypted:
        gaps.append("The content is encrypted.")
    elif is_email and not (mail.text.strip() or has_urls or mail.attachments):
        gaps.append("There is no readable content to check.")
    if mail.truncated or urls_cut:
        gaps.append("Part of the email could not be analyzed.")
    if mail.forwarded_inline:
        gaps.append("The original sender is unknown, because the email was forwarded.")
    if mail.embedded:
        gaps.append("The attached email was not analyzed.")
    return gaps


def _checks(
    mail: ParsedEmail,
    is_email: bool,
    urls_cut: bool,
    spoken: str | None,
    authentication: AuthenticationSummary,
    unread_images: int,
) -> tuple[CheckSummary, ...]:
    done, part, no = CheckState.CHECKED, CheckState.PARTIAL, CheckState.NOT_CHECKED

    def row(category: Category, state: CheckState, note: str) -> CheckSummary:
        return CheckSummary(category=category, state=state, note=note)

    if not is_email:
        sender = row(Category.SENDER, no, "Plain text has no headers.")
        auth = row(Category.AUTHENTICATION, no, "Plain text has no headers.")
        files = row(Category.ATTACHMENTS, no, "Plain text has no attachments.")
    else:
        sender = (
            row(Category.SENDER, part, "Headers describe the person who forwarded the email.")
            if mail.forwarded_inline
            else row(Category.SENDER, done, "Headers were read.")
            if any(a.domain for a in mail.from_)
            else row(Category.SENDER, part, "There is no usable From address.")
        )
        verified = {AuthStatus.PASS, AuthStatus.FAIL, AuthStatus.NEUTRAL}
        auth = (
            row(Category.AUTHENTICATION, part, "DKIM was verified. SPF cannot be, from a file.")
            if any(s.status in verified for s in authentication.signatures)
            else row(
                Category.AUTHENTICATION, part, "Reported by your trusted server, not verified."
            )
            if authentication.reported_trusted
            else row(Category.AUTHENTICATION, no, "Nothing trustworthy to check.")
        )
        files = (
            row(Category.ATTACHMENTS, part, "Names and first bytes only.")
            if mail.attachments
            else row(Category.ATTACHMENTS, done, "No attachments were found.")
        )
    links = row(
        Category.URLS,
        part if urls_cut or unread_images else done,
        "The URL limit was reached."
        if urls_cut
        else "Not every image could be checked for QR codes."
        if unread_images
        else "Structure only. No link was visited.",
    )
    if mail.encrypted:
        content = row(Category.CONTENT, no, "The email is encrypted.")
    elif not mail.text.strip():
        content = row(Category.CONTENT, no, "There is no text to check.")
    elif spoken == "other":
        content = row(Category.CONTENT, part, "The text does not appear to be English or French.")
    elif len(mail.text) > READ_CHARS:
        content = row(
            Category.CONTENT,
            part,
            f"Only the first {READ_CHARS:,} characters were checked.",
        )
    elif mail.truncated:
        content = row(Category.CONTENT, part, "Part of the email could not be read.")
    else:
        content = row(Category.CONTENT, done, "English and French phrase rules were applied.")
    return (sender, auth, links, files, content)
