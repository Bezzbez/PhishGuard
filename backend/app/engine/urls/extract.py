"""Collects URLs from an email and splits them. Nothing is fetched or resolved."""

import base64
import re
from collections.abc import Iterable
from urllib.parse import parse_qs, unquote

from app.engine.models import Frozen, Link, ParsedEmail

_TEXT_URL = re.compile(
    # `clickhttps://` is a link too: browsers and mail programs find the address inside a word.
    r"(?i)(?:https?|ftp)://[^\s<>\"]{1,4000}|\bwww\.[^\s<>\"/]{1,253}[^\s<>\"]{0,2000}"
)
_SCHEME = re.compile(r"(?i)^([a-z][a-z0-9+.-]{0,30}):")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
_MAX_UNWRAP = 3
_EDGES = "".join(map(chr, range(0x21)))


class UrlParts(Frozen):
    raw: str
    scheme: str
    userinfo: str
    host: str
    rest: str
    source: str
    text: str
    unwrapped: bool = False


def split_url(raw: str) -> tuple[str, str, str, str]:
    """Scheme, userinfo, host and the rest, split the way a browser does."""
    # Browsers drop these characters, so attackers use them to hide the scheme.
    url = re.sub(r"[\t\r\n]", "", raw).strip(_EDGES)
    match = _SCHEME.match(url)
    if not match:
        if url.lower().startswith("www."):
            scheme, tail = "http", url
        elif re.match(r"[/\\]{2}", url):
            scheme, tail = "http", url.replace("\\", "/").lstrip("/")
        else:
            return "", "", "", url
    else:
        scheme = match[1].lower()
        tail = url[match.end() :]
        if scheme not in {"http", "https", "ftp"}:
            return scheme, "", "", tail
        tail = tail.replace("\\", "/").lstrip("/")
    cut = min((i for i in (tail.find(c) for c in "/?#") if i >= 0), default=len(tail))
    authority, rest = tail[:cut], tail[cut:]
    userinfo, _, hostport = authority.rpartition("@")
    host = hostport if hostport.startswith("[") else hostport.partition(":")[0]
    host = unquote(host).replace("\u3002", ".").lower().strip(". ")
    return scheme, userinfo, host, rest


def unwrap(host: str, rest: str) -> str | None:
    """Decode the target of a known link rewriter, or return None."""
    path, _, query = rest.partition("?")
    try:
        params = parse_qs(query, max_num_fields=50)
    except ValueError:
        return None
    if host.endswith(".safelinks.protection.outlook.com"):
        return next(iter(params.get("url", [])), None)
    if host == "urldefense.proofpoint.com" and path.startswith("/v2/"):
        encoded = next(iter(params.get("u", [])), None)
        return unquote(encoded.replace("-", "%").replace("_", "/")) if encoded else None
    if host == "urldefense.com" and path.startswith("/v3/__"):
        body, found, tail = rest[len("/v3/__") :].partition("__;")
        if not found:
            return None
        # Each * stands for one character stored in the base64 block.
        packed = tail.partition("!")[0]
        try:
            chars = base64.urlsafe_b64decode(packed + "=" * (-len(packed) % 4)).decode("utf-8")
        except ValueError, UnicodeError:
            return body
        if "**" in body:
            return body
        for char in chars:
            body = body.replace("*", char, 1)
        return body
    if re.fullmatch(r"www\.google\.[a-z.]{2,6}", host) and path == "/url":
        return next(iter(params.get("q", []) or params.get("url", [])), None)
    return None


def _trim(url: str) -> str:
    """Drop punctuation that belongs to the sentence around a URL."""
    url = url.rstrip(".,;:!?'*_\u2019\u201d\u00bb")
    for left, right in (("(", ")"), ("[", "]"), ("{", "}")):
        while url.endswith(right) and url.count(right) > url.count(left):
            url = url[:-1].rstrip(".,;:!?'")
    return url


def text_urls(text: str) -> list[str]:
    return [_trim(m[0]) for m in _TEXT_URL.finditer(text)]


def qr_links(texts: Iterable[str]) -> tuple[Link, ...]:
    """Web addresses in QR codes. Codes also hold contacts, Wi-Fi access and payment data."""
    clean = (_CONTROL.sub("\ufffd", t) for t in texts)
    return tuple(Link(url=u, text="", source="QR code") for t in clean for u in text_urls(t))


def _parts(link: Link) -> UrlParts | None:
    raw, unwrapped = link.url[:8000], False
    scheme, userinfo, host, rest = split_url(raw)
    for _ in range(_MAX_UNWRAP):
        target = unwrap(host, rest)
        if not target:
            break
        inner = split_url(target)
        if inner[0] not in {"http", "https"}:
            break
        raw, unwrapped = target, True
        scheme, userinfo, host, rest = inner
    if not scheme or (scheme in {"http", "https", "ftp"} and not host):
        return None
    return UrlParts(
        raw=raw,
        scheme=scheme,
        userinfo=userinfo,
        host=host,
        rest=rest,
        source=link.source,
        text=link.text,
        unwrapped=unwrapped,
    )


def extract_urls(mail: ParsedEmail, limit: int) -> tuple[list[UrlParts], bool]:
    """Distinct URLs in order, and whether the limit cut the list short."""
    shown = {link.text for link in mail.links}
    links = [
        *mail.links,
        *(Link(url=f.action, text="", source="form") for f in mail.forms if f.action),
        # The words of a link can look like a URL, but they are not where it goes.
        *(Link(url=u, text="", source="text") for u in text_urls(mail.text) if u not in shown),
    ]
    seen: set[tuple[str, str]] = set()
    urls: set[str] = set()
    result: list[UrlParts] = []
    for link in links:
        parts = _parts(link)
        if parts is None or parts.scheme in {"mailto", "tel", "cid", "mid", "sms"}:
            continue
        # Keep the same URL twice only if its displayed text differs.
        if (parts.raw, parts.text) in seen or (not parts.text and parts.raw in urls):
            continue
        if len(result) >= limit:
            return result, True
        seen.add((parts.raw, parts.text))
        urls.add(parts.raw)
        result.append(parts)
    return result, False
