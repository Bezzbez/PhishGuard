"""Turns untrusted bytes into a ParsedEmail. Problems become warnings, not exceptions."""

import codecs
import hashlib
import re
import unicodedata
from email import message_from_bytes, policy
from email.errors import HeaderParseError
from email.header import decode_header
from email.message import Message
from email.parser import BytesHeaderParser
from email.utils import getaddresses

from app.engine.domains import to_unicode
from app.engine.models import (
    Address,
    AttachmentData,
    EmbeddedMessage,
    Limits,
    Link,
    Notice,
    ParsedEmail,
)
from app.engine.parsing.html import HtmlContent
from app.engine.urls.extract import split_url, text_urls

_KNOWN_HEADERS = frozenset(
    [
        "from",
        "to",
        "cc",
        "subject",
        "date",
        "message-id",
        "received",
        "return-path",
        "reply-to",
        "mime-version",
        "content-type",
        "delivered-to",
        "sender",
    ]
)
_FORWARD = re.compile(
    (
        r"(?im)^~(?:-{2,}[ \t]{0,5}forwarded message[ \t]{0,5}-{2,}|begin forwarded message:"
        r"|-{2,}[ \t]{0,5}original message[ \t]{0,5}-{2,})"
        r"|^~from:[^\n]{1,300}\n(?:~\n){0,2}~(?:sent|date):[^\n]{1,300}\n(?:~\n){0,2}"
        r"(?:~to:[^\n]{1,300}\n(?:~\n){0,2})?~subject:"
        # Quote marks and spaces. The limits keep hostile text from taking minutes.
    ).replace("~", r"[^\w\n]{0,20}")
)
# Surrogates that do not stand for an undecodable byte. No encoding accepts them.
_LONE = re.compile("[\ud800-\udc7f\udd00-\udfff]")
# These are for domain names, and slow enough on long text to block the worker.
_NOT_FOR_TEXT = frozenset({"punycode", "idna"})
_MAX_RECIPIENTS = 200
_MAX_HEADERS = 500
# PNG, JPEG, GIF, BMP and WebP. The declared type may be wrong.
_IMAGE_START = re.compile(rb"\x89PNG|\xff\xd8\xff|GIF8|BM|RIFF.{4}WEBP", re.DOTALL)
_MAX_HEADER_CHARS = 10_000


class NotAnEmailError(Exception):
    """The input has no recognizable email headers. The message is safe to display."""


class EmbeddedNotFoundError(Exception):
    """The requested attached message does not exist."""


def _clean(value: str) -> str:
    """Replace undecodable bytes and control characters.

    Invisible format characters stay, because the rules treat them as evidence.
    """
    value = _LONE.sub("\ufffd", value).encode("utf-8", "surrogateescape").decode("utf-8", "replace")
    return "".join(
        c if c.isprintable() or c in "\t\n" or unicodedata.category(c) in {"Cf", "Zs"} else "\ufffd"
        for c in value.replace("\r\n", "\n")
    )


def _decode_bytes(data: bytes, charset: str | None) -> tuple[str, bool]:
    """Decode with the declared charset, then sensible fallbacks. The flag reports a fallback."""
    if charset:
        try:
            if codecs.lookup(charset).name not in _NOT_FOR_TEXT:
                return re.sub("[\ud800-\udfff]", "\ufffd", data.decode(charset)), False
        except LookupError, UnicodeError, ValueError:
            pass
    try:
        return data.decode("utf-8"), bool(charset)
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace"), True


_ENCODED_WORD = re.compile(r"(=\?[^?\s]{1,40}\?[bBqQ]\?[^?\s]*\?=)")


def _decode_header(value: str) -> str:
    value = re.sub(r"\r?\n[ \t]*", " ", value)[:_MAX_HEADER_CHARS]
    if "=?" not in value:
        return _clean(value).strip()
    try:
        chunks = decode_header(value)
    except HeaderParseError, ValueError, LookupError:
        # One damaged part must not hide the others, so decode each part alone.
        parts = _ENCODED_WORD.split(value)
        if len(parts) == 1 or parts == ["", value, ""]:
            return _clean(value).strip()
        return "".join(_decode_header(p) if p.startswith("=?") else _clean(p) for p in parts)
    out = []
    for chunk, charset in chunks:
        if isinstance(chunk, bytes):
            out.append(_decode_bytes(chunk, None if charset == "unknown-8bit" else charset)[0])
        else:
            out.append(chunk)
    return _clean("".join(out)).strip()


def _addresses(raw: list[str], limit: int = 100) -> tuple[Address, ...]:
    # Split into addresses before decoding: an encoded name may contain commas or brackets.
    flat = [_clean(re.sub(r"\r?\n[ \t]*", " ", v)[:_MAX_HEADER_CHARS]) for v in raw]
    try:
        pairs = getaddresses(flat, strict=False)
    except ValueError, IndexError, TypeError, RecursionError:
        return ()
    result = []
    for name, addr in pairs[:limit]:
        if not addr and not name:
            continue
        domain = addr.rpartition("@")[2].strip("<> .").lower() if "@" in addr else ""
        result.append(
            Address(display=_decode_header(name), address=addr, domain=to_unicode(domain))
        )
    return tuple(result)


def _sender(raw: list[str]) -> tuple[Address, ...]:
    """Like _addresses, but rejoins a name split by an unquoted comma: `Ann, CEO <a@b>`."""
    found = _addresses(raw)
    real = [a for a in found if a.domain]
    if len(found) > 1 and len(real) == 1:
        names = (a.display or a.address for a in found if a.display or not a.domain)
        return (real[0].model_copy(update={"display": ", ".join(names)}),)
    return found


_COMMENT = re.compile(r"\([^()]*\)")


class _Collector:
    """Walks the MIME tree within the limits and gathers what the rules need."""

    def __init__(self, limits: Limits) -> None:
        self.limits = limits
        self.warnings: dict[str, Notice] = {}
        self.texts: list[tuple[str, bool]] = []  # The text, and whether it is a version.
        self.html: list[HtmlContent] = []
        self.attachments: list[AttachmentData] = []
        self.images: list[bytes] = []
        self.embedded: list[Message] = []
        self.parts = 0
        self.chars = 0
        self.encrypted = False
        self.truncated = False

    def warn(self, code: str, message: str, *, truncated: bool = False) -> None:
        self.warnings.setdefault(code, Notice(code=code, message=message))
        self.truncated = self.truncated or truncated

    def walk(self, part: Message, depth: int = 0, *, version: bool = False) -> None:
        if self.parts >= self.limits.max_parts:
            self.warn(
                "too_many_parts",
                f"Only the first {self.limits.max_parts} MIME parts were analyzed.",
                truncated=True,
            )
            return
        if depth > self.limits.max_depth:
            self.warn(
                "too_deep",
                f"Parts nested deeper than {self.limits.max_depth} levels were not analyzed.",
                truncated=True,
            )
            return
        self.parts += 1
        if part.defects:
            self.warn("malformed_mime", "The MIME structure is damaged, so parts may be missing.")
        # `text/html (note)` is HTML. Mail programs drop the comment, so do the same.
        kind = _COMMENT.sub("", part.get_content_type()).strip()
        payload = part.get_payload()
        if kind == "message/rfc822":
            if isinstance(payload, list) and payload and isinstance(payload[0], Message):
                self.embedded.append(payload[0])
            else:
                self.warn("bad_embedded", "An attached message could not be read.")
        elif isinstance(payload, list):
            if kind == "multipart/encrypted":
                self.encrypted = True
            for child in payload:
                if isinstance(child, Message):
                    self.walk(child, depth + 1, version=version or kind == "multipart/alternative")
        else:
            if kind.startswith("multipart/") and str(payload or "").strip():
                self.warn(
                    "malformed_mime",
                    "The MIME structure is damaged, so parts may be missing.",
                    truncated=True,
                )
            self._leaf(part, kind, version)

    def _leaf(self, part: Message, kind: str, version: bool) -> None:
        encoding = str(part.get("Content-Transfer-Encoding", ""))
        if "(" in encoding:
            part.replace_header("Content-Transfer-Encoding", _COMMENT.sub("", encoding).strip())
        try:
            data = part.get_payload(decode=True)
        except ValueError, LookupError, AssertionError:
            data = None
        if not isinstance(data, bytes):
            self.warn("undecodable_part", "A part could not be decoded.")
            return
        if (
            kind in {"application/pkcs7-mime", "application/x-pkcs7-mime"}
            and part.get_param("smime-type") != "signed-data"
        ):
            self.encrypted = True
        disposition = str(part.get("Content-Disposition", "")).strip().lower()
        try:
            filename = _decode_header(str(part.get_filename() or ""))
        except ValueError, LookupError, TypeError:
            filename = ""
        # Mail programs show a text part even when it has a name, so it is a body and a file.
        is_body = kind in {"text/plain", "text/html"} and not disposition.startswith("attachment")
        if not is_body or filename:
            if data and (kind.startswith("image/") or _IMAGE_START.match(data)):
                self.images.append(data)
            if data or filename:
                self.attachments.append(
                    AttachmentData(
                        filename=filename[:500],
                        declared_type=kind,
                        size=len(data),
                        sha256=hashlib.sha256(data).hexdigest(),
                        head=data[:1024],
                        inline=disposition.startswith("inline") or "Content-ID" in part,
                    )
                )
        if not is_body:
            return
        text, fallback = _decode_bytes(data, part.get_content_charset())
        if fallback:
            self.warn("charset_guessed", "The declared text encoding was wrong, so it was guessed.")
        room = self.limits.max_text_chars * 5 - self.chars
        if len(text) > room:
            text = text[: max(room, 0)]
            self.warn("body_too_long", "Only the start of the body was analyzed.", truncated=True)
        self.chars += len(text)
        if kind == "text/html":
            self.html.append(HtmlContent(text))
        else:
            self.texts.append((_clean(text), version))


def _assemble(collector: _Collector) -> tuple[str, str, list[Link]]:
    """Visible text, hidden text, and links that only an unused plain version has."""
    plain = "\n".join(t for t, version in collector.texts if version and t.strip())
    extra = "\n".join(t for t, version in collector.texts if not version and t.strip())
    rich = "\n".join(h.text for h in collector.html if h.text)
    hidden = "\n".join(h.hidden_text for h in collector.html if h.hidden_text)
    links: list[Link] = []
    if rich and plain:
        # The versions usually repeat each other. Keep both only when they say different things,
        # which is itself a known trick.
        a, b = set(plain.lower().split()), set(rich.lower().split())
        if len(a & b) >= 0.5 * min(len(a), len(b)):
            text = rich
            known = {split_url(link.url)[2] for h in collector.html for link in h.links}
            links = [
                Link(url=url, text="", source="plain version")
                for url in text_urls(plain)
                if split_url(url)[2] not in known
            ]
        else:
            text = f"{rich}\n{plain}"
    else:
        text = rich or plain
    # These parts follow each other on screen, so the reader sees all of them.
    if extra and not (text and set(extra.lower().split()) <= set(text.lower().split())):
        text = f"{text}\n{extra}" if text else extra
    return text, hidden, links


def _build(message: Message, limits: Limits) -> ParsedEmail:
    collector = _Collector(limits)
    raw_headers = list(message.raw_items())
    if len(raw_headers) > _MAX_HEADERS:
        collector.warn("too_many_headers", "Only the first 500 headers were read.", truncated=True)
        raw_headers = raw_headers[:_MAX_HEADERS]
    raw = [(_clean(k), str(v)) for k, v in raw_headers]

    def values(name: str) -> list[str]:
        return [v for k, v in raw if k.lower() == name]

    def first(name: str) -> str:
        found = values(name)
        return _decode_header(found[0]) if found else ""

    try:
        collector.walk(message)
    except RecursionError:
        collector.warn("too_deep", "The nesting is too deep to analyze fully.", truncated=True)

    text, hidden, plain_links = _assemble(collector)
    if len(text) > limits.max_text_chars:
        text = text[: limits.max_text_chars]
        collector.warn("body_too_long", "Only the start of the body was analyzed.", truncated=True)
    if not raw:
        collector.warn("no_headers", "The email has no headers.")

    embedded = []
    for i, inner in enumerate(collector.embedded):
        items = {k.lower(): str(v) for k, v in inner.raw_items()}
        embedded.append(
            EmbeddedMessage(
                index=i,
                subject=_decode_header(items.get("subject", ""))[:300],
                sender=_decode_header(items.get("from", ""))[:300],
            )
        )

    return ParsedEmail(
        headers_present=bool(raw),
        headers=tuple((k, _decode_header(v)) for k, v in raw),
        subject=first("subject"),
        from_=_sender(values("from")),
        reply_to=_addresses(values("reply-to")),
        return_path=_addresses(values("return-path")[:1]),
        to=_addresses(values("to")),
        recipients=frozenset(
            a.address.lower()
            for name in ("to", "cc", "bcc", "delivered-to", "x-original-to", "envelope-to")
            for a in _addresses(values(name), _MAX_RECIPIENTS)
            if a.domain
        ),
        message_id=first("message-id"),
        date=first("date"),
        text=text,
        hidden_text=hidden[: limits.max_text_chars],
        links=(*(link for h in collector.html for link in h.links), *plain_links),
        forms=tuple(form for h in collector.html for form in h.forms),
        image_count=sum(h.image_count for h in collector.html)
        + sum(a.declared_type.startswith("image/") for a in collector.attachments),
        images=(*collector.images, *(i for h in collector.html for i in h.images)),
        remote_images=sum(h.remote_images for h in collector.html),
        attachments=tuple(collector.attachments),
        embedded=tuple(embedded),
        encrypted=collector.encrypted,
        truncated=collector.truncated,
        forwarded_inline=_FORWARD.search(text[:20_000]) is not None,
        warnings=tuple(collector.warnings.values()),
    )


def parse_email(
    data: bytes, limits: Limits | None = None, embedded_index: int | None = None
) -> ParsedEmail:
    """Parse a raw message, or one of the messages attached to it."""
    limits = limits or Limits()
    data = data.removeprefix(b"\xef\xbb\xbf").lstrip(b"\r\n")
    if not data.strip():
        raise NotAnEmailError("The input is empty.")
    recursion_failed = False
    try:
        message = message_from_bytes(data, policy=policy.compat32)
    except RecursionError:
        recursion_failed = True
        message = BytesHeaderParser(policy=policy.compat32).parsebytes(data)
        message.set_payload("")
        message.set_type("text/plain")

    if not {k.lower() for k, _ in message.raw_items()} & _KNOWN_HEADERS:
        raise NotAnEmailError(
            "No email headers were found. Upload the original .eml file, "
            "or choose plain text to check only the wording and links."
        )
    if embedded_index is not None:
        probe = _Collector(limits)
        probe.walk(message)
        if not 0 <= embedded_index < len(probe.embedded):
            raise EmbeddedNotFoundError("That attached message does not exist.")
        message = probe.embedded[embedded_index]

    parsed = _build(message, limits)
    if recursion_failed:
        notice = Notice(
            code="too_deep",
            message="The nesting is too deep to read, so only the headers were analyzed.",
        )
        parsed = parsed.model_copy(
            update={"truncated": True, "warnings": (*parsed.warnings, notice)}
        )
    return parsed


def parse_text(text: str, limits: Limits | None = None) -> ParsedEmail:
    """Wrap pasted plain text. Only content and URL checks apply to it."""
    limits = limits or Limits()
    if not text.strip():
        raise NotAnEmailError("The input is empty.")
    warnings: tuple[Notice, ...] = ()
    truncated = len(text) > limits.max_text_chars
    if truncated:
        warnings = (
            Notice(code="body_too_long", message="Only the start of the text was analyzed."),
        )
    clean = _clean(text[: limits.max_text_chars])
    return ParsedEmail(text=clean, truncated=truncated, warnings=warnings)
