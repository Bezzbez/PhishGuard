"""Structural URL rules. They describe how a link is built, never whether it is known bad."""

import base64
import re
from urllib.parse import unquote

from app.engine.config import EngineConfig
from app.engine.defang import defang_host, defang_text, defang_url, excerpt
from app.engine.domains import (
    brand_in_host,
    has_mixed_script,
    is_ip,
    lookalike_of,
    registered_domain,
    to_unicode,
    within,
)
from app.engine.models import Confidence, Evidence, Hit, ParsedEmail, Place, UrlInfo
from app.engine.urls.extract import UrlParts, split_url

# The displayed text must itself be a URL or a bare domain to count as a claim.
_SHOWN = re.compile(r"(?i)^(?:https?://\S+|(?:[a-z0-9-]{1,63}\.){1,6}[a-z]{2,24}(?:/\S*)?)$")
_NESTED = re.compile(r"(?i)[?&#][^=&]{0,60}=(https?(?::|%3a)(?:/|%2f){2}[^&]{1,2000})")
_ODD_SCHEMES = frozenset({"javascript", "vbscript", "data", "file", "ftp", "smb", "ms-msdt",
                          "search-ms", "ms-appinstaller", "blob"})  # fmt: skip


def _shown_domain(text: str) -> str:
    text = text.strip().strip("<>")
    if not _SHOWN.match(text):
        return ""
    host = split_url(text if "://" in text else f"http://{text}")[2]
    # "report.pdf" and "ASP.NET" look like domains. Ask for a real-looking one.
    if "://" not in text and "/" not in text and host.count(".") == 1:
        if not re.search(r"\.(?:com|org|net|gov|edu|test|example|io|co|[a-z]{2})$", host):
            return ""
        if text != text.lower():
            return ""
    return registered_domain(host)


_SITE_INTERNALS = re.compile(
    r"(?i)/(?:wp-(?:admin|includes|content/(?:themes|plugins))|\.well-known)/"
)


def _names_recipient(text: str, recipients: frozenset[str]) -> str:
    """The recipient's address if the text contains it, plain or in base64."""
    plain = unquote(text[:4000]).lower()
    for address in sorted(recipients):
        if address in plain:
            return address
    for chunk in re.findall(r"[A-Za-z0-9+/_-]{12,200}", text[:4000])[:20]:
        try:
            decoded = base64.urlsafe_b64decode(chunk + "=" * (-len(chunk) % 4))
        except ValueError:
            continue
        for address in sorted(recipients):
            if address.encode() in decoded.lower():
                return address
    return ""


def _check(
    url: UrlParts, config: EngineConfig, sender: str, recipients: frozenset[str]
) -> list[Hit]:
    hits: list[Hit] = []
    where = Evidence(
        label=f"URL ({url.source})",
        value=defang_url(url.raw[:300]),
        place=Place.BODY if len(url.text) > 2 else Place.URLS,
        mark=defang_text(url.text) if len(url.text) > 2 else defang_url(url.raw[:2000]),
    )

    def hit(rule_id: str, confidence: Confidence, *extra: Evidence) -> None:
        hits.append(Hit(rule_id=rule_id, evidence=(where, *extra), confidence=confidence))

    if url.scheme not in {"http", "https"}:
        if url.scheme in _ODD_SCHEMES:
            hit("url_unusual_scheme", Confidence.HIGH, Evidence(label="Scheme", value=url.scheme))
        if url.scheme != "ftp":
            return hits
    domain = registered_domain(url.host)
    if is_ip(url.host):
        hit("url_ip_host", Confidence.HIGH, Evidence(label="Host", value=defang_host(url.host)))
    if url.userinfo:
        hit(
            "url_userinfo",
            Confidence.HIGH,
            Evidence(label="Text before @", value=excerpt(defang_host(url.userinfo), 80)),
            Evidence(label="Real host", value=defang_host(url.host)),
        )
    if domain in config.lists.shorteners:
        hit(
            "url_shortener", Confidence.HIGH, Evidence(label="Shortener", value=defang_host(domain))
        )
    decoded = to_unicode(url.host)
    if has_mixed_script(url.host):
        hit("url_mixed_script", Confidence.HIGH, Evidence(label="Host", value=defang_host(decoded)))
    elif decoded != url.host or not url.host.isascii():
        hit("url_punycode", Confidence.LOW, Evidence(label="Host", value=defang_host(decoded)))
    if imitated := lookalike_of(domain, config.brands):
        hit(
            "url_lookalike_domain",
            Confidence.MEDIUM,
            Evidence(label="Domain", value=defang_host(domain)),
            Evidence(label="Resembles", value=imitated.name),
        )
    # A company may name a brand in its own host, for example its own help page.
    elif (named := brand_in_host(url.host, config.brands)) and domain != sender:
        hit(
            "url_brand_in_host",
            Confidence.MEDIUM,
            Evidence(label="Host", value=defang_host(url.host)),
            Evidence(label="Names", value=named.name),
        )
    if host := within(url.host, config.lists.free_hosting):
        hit("url_free_hosting", Confidence.MEDIUM, Evidence(label="Host", value=defang_host(host)))
    if domain != sender and (internal := _SITE_INTERNALS.search(url.rest[:4000])):
        hit("url_site_internals", Confidence.MEDIUM, Evidence(label="Folder", value=internal[0]))
    if domain != sender:
        before, _, fragment = url.rest.partition("#")
        if found := _names_recipient(fragment, recipients):
            hit(
                "url_recipient_fragment",
                Confidence.HIGH,
                Evidence(label="Recipient's address after #", value=found),
            )
        elif found := _names_recipient(before, recipients):
            hit(
                "url_recipient_in_link",
                Confidence.LOW,
                Evidence(label="Recipient's address in the link", value=found),
            )
    shown = _shown_domain(url.text)
    if shown and shown != domain:
        hit(
            "url_text_mismatch",
            Confidence.MEDIUM,
            Evidence(label="Displayed as", value=excerpt(defang_host(url.text), 120)),
            Evidence(label="Goes to", value=defang_host(domain)),
        )
    # Encoding letters and digits has no purpose except hiding them.
    needless = re.findall(r"(?i)%(?:3[0-9]|[46][1-9a-f]|[57][0-9a])", url.rest[:4000])
    if len(needless) >= 5:
        hit(
            "url_heavy_encoding",
            Confidence.MEDIUM,
            Evidence(label="Needlessly encoded characters", value=str(len(needless))),
        )
    nested = _NESTED.search(url.rest[:4000])
    if nested:
        target = registered_domain(split_url(unquote(nested[1]))[2])
        if target and target != domain:
            hit(
                "url_open_redirect",
                Confidence.LOW,
                Evidence(label="Redirect target", value=defang_host(target)),
            )
    return hits


def url_hits(
    urls: list[UrlParts], mail: ParsedEmail, config: EngineConfig
) -> tuple[tuple[UrlInfo, ...], list[Hit]]:
    sender = registered_domain(mail.from_[0].domain) if mail.from_ else ""
    infos, hits = [], []
    for url in urls:
        found = _check(url, config, sender, mail.recipients)
        hits += found
        infos.append(
            UrlInfo(
                defanged=defang_url(url.raw[:2000]),
                scheme=url.scheme,
                host=defang_host(to_unicode(url.host)),
                registered_domain=defang_host(registered_domain(url.host)),
                source=url.source,
                display_text=excerpt(
                    defang_host(url.text) if _shown_domain(url.text) else url.text
                ),
                unwrapped=url.unwrapped,
                rule_ids=tuple(h.rule_id for h in found),
            )
        )
    return tuple(infos), hits
