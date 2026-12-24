"""Checks DKIM signatures against the original bytes. No network: the caller supplies the keys.

dkimpy provides the key parsing and the RSA check. The policy is written here, because its own
verify() gives one True or False for everything: it accepts rsa-sha1, ignores l=, t=y, t=s and
h= in the key, and logs parts of the email.
"""

import base64
import binascii
import hashlib
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, NamedTuple

from app.engine.domains import is_ip, registered_domain, to_unicode
from app.engine.models import AuthStatus, DkimSignature

MAX_SIGNATURES = 5
MAX_HEADER_BYTES = 1_000_000
MAX_SIGNATURE_BYTES = 16_384
MAX_KEY_RECORD_BYTES = 4096
MIN_KEY_BITS = 1024
MAX_KEY_BITS = 4096
CLOCK_SLACK = 3600

_CRLF = b"\r\n"
_TESTING, _NO_SUBDOMAINS = b"y", b"s"  # flags in the t= tag of a key
_WSP = re.compile(rb"[ \t]+")
_LABEL = re.compile(r"[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9_])?")
_TAG_NAME = re.compile(rb"[A-Za-z][A-Za-z0-9_]*")
_HEADER = re.compile(rb"([\x21-\x39\x3b-\x7e]+):")
_STRAY_BREAK = re.compile(rb"\r(?!\n)|(?<!\r)\n|\x00")
_SIGNATURE_LINE = re.compile(rb"(?i)(?:^|[\r\n])dkim-signature[ \t]*:")

# Mail programs show one copy of these, and not always the copy that was signed.
_SINGLE = {
    b"from": "From",
    b"sender": "Sender",
    b"reply-to": "Reply-To",
    b"to": "To",
    b"cc": "Cc",
    b"subject": "Subject",
    b"date": "Date",
    b"message-id": "Message-ID",
    b"mime-version": "MIME-Version",
    b"content-type": "Content-Type",
    b"content-transfer-encoding": "Content-Transfer-Encoding",
}
_WORTH_SIGNING = (b"subject", b"reply-to", b"date", b"content-type")

_WEAK_FAILURE = (
    "which is weak evidence on its own, because forwarding, mailing lists and saving can change "
    "an email and domains replace their keys"
)


class KeyAnswer(NamedTuple):
    record: bytes | None
    problem: Literal["", "missing", "temporary", "refused"] = ""


type KeyLookup = Callable[[str, str], KeyAnswer]


class _Verdict(Exception):
    """Ends the check of one signature with this result."""

    def __init__(self, status: AuthStatus, note: str) -> None:
        super().__init__(note)
        self.status = status
        self.note = note


@dataclass(frozen=True)
class _Message:
    headers: list[tuple[bytes, bytes]]  # lower-case name, whole field without the last CRLF
    body: bytes


def valid_key_name(selector: str, domain: str) -> bool:
    """True when both are plain DNS names that are safe to put in a query."""
    labels = domain.split(".")
    return (
        len(f"{selector}._domainkey.{domain}") <= 253
        and len(labels) >= 2
        and all(_LABEL.fullmatch(label) for label in (*selector.split("."), *labels))
        and not labels[-1].isdigit()
        and not is_ip(domain)
    )


def verify_dkim(data: bytes, from_domain: str, lookup: KeyLookup) -> tuple[DkimSignature, ...]:
    """Check up to MAX_SIGNATURES signatures, topmost first. Never raises.

    Extra signatures are reported together as one last NOT_CHECKED entry without a domain.
    """
    try:
        return _verify_all(data, from_domain, lookup)
    except Exception:
        # The input is hostile, and the error text could quote the email.
        return (_unchecked("The signatures could not be read, so none was checked."),)


def _verify_all(data: bytes, from_domain: str, lookup: KeyLookup) -> tuple[DkimSignature, ...]:
    # The parser skips the same leading bytes. They are added by tools, never signed.
    data = data.removeprefix(b"\xef\xbb\xbf").lstrip(_CRLF)
    # Signatures cover the email as sent, and SMTP only sends CRLF. A file with nothing but bare
    # LF was converted when it was saved, so this restores the signed bytes. In a mixed file
    # nobody can tell which line endings were original, so it stays as it is.
    if _CRLF not in data:
        data = data.replace(b"\n", _CRLF)

    end = data.find(b"\r\n\r\n")
    head = data.removesuffix(_CRLF) if end < 0 else data[:end]
    if len(head) > MAX_HEADER_BYTES:
        return (_unchecked("The headers are too large, so any signature was not checked."),)
    # Python's parser also ends a line at a lone CR or LF. An attacker could use one in an unsigned
    # header to show another body or sender than the one the signature covers.
    if _STRAY_BREAK.search(head):
        return _unreadable(
            head,
            "The headers contain stray line breaks or control characters, so what is shown may "
            "differ from what was signed and the signatures were not checked.",
        )
    headers = _split_headers(head)
    if headers is None:
        return _unreadable(
            head,
            "The headers contain a line that is not valid, so the signatures were not checked.",
        )

    message = _Message(headers, b"" if end < 0 else data[end + 4 :])
    positions = [i for i, (name, _) in enumerate(headers) if name == b"dkim-signature"]
    one_sender = sum(name == b"from" for name, _ in headers) == 1
    answers: dict[tuple[str, str], KeyAnswer] = {}
    bodies: dict[bool, bytes] = {}

    def key_for(selector: str, domain: str) -> KeyAnswer:
        name = (selector, domain)
        if name not in answers:
            try:
                answers[name] = lookup(selector, domain)
            except Exception:
                answers[name] = KeyAnswer(None, "temporary")
        return answers[name]

    results = [
        _verify_one(message, i, from_domain if one_sender else "", key_for, bodies)
        for i in positions[:MAX_SIGNATURES]
    ]
    extra = len(positions) - MAX_SIGNATURES
    if extra > 0:
        note = f"Only the first {MAX_SIGNATURES} signatures were checked; {extra} more were not."
        results.append(_unchecked(note))
    return tuple(results)


def _unchecked(note: str) -> DkimSignature:
    return DkimSignature(
        status=AuthStatus.NOT_CHECKED, domain="", selector="", aligned=False, note=note
    )


def _unreadable(head: bytes, note: str) -> tuple[DkimSignature, ...]:
    return (_unchecked(note),) if _SIGNATURE_LINE.search(head) else ()


def _split_headers(head: bytes) -> list[tuple[bytes, bytes]] | None:
    fields: list[list[bytes]] = []
    for number, line in enumerate(head.split(_CRLF)):
        if line[:1] in (b" ", b"\t") and fields:
            fields[-1].append(line)
        elif _HEADER.match(line):
            fields.append([line])
        elif number or not re.match(rb"From [^\s:]", line):  # the first line of an mbox file
            return None
    return [(f[0].partition(b":")[0].lower(), _CRLF.join(f)) for f in fields]


def _verify_one(
    message: _Message,
    position: int,
    from_domain: str,
    key_for: KeyLookup,
    bodies: dict[bool, bytes],
) -> DkimSignature:
    domain = selector = ""
    try:
        field = message.headers[position][1]
        if len(field) > MAX_SIGNATURE_BYTES:
            raise _Verdict(AuthStatus.NOT_CHECKED, "The signature is too long to check.")
        tags = _tags(field.partition(b":")[2])
        if tags is None:
            raise _broken("it is not a valid list of tags")
        found = _text(tags.get(b"s")), _text(tags.get(b"d"))
        if not valid_key_name(*found):
            raise _broken("its selector or domain is missing or is not a valid name")
        selector, domain = found
        status, note = _check(message, position, tags, selector, domain, key_for, bodies)
    except _Verdict as verdict:
        status, note = verdict.status, verdict.note
    return DkimSignature(
        status=status,
        domain=to_unicode(domain),
        selector=selector,
        aligned=_aligned(domain, from_domain),
        note=note,
    )


def _broken(why: str) -> _Verdict:
    return _Verdict(AuthStatus.PERMERROR, f"The signature cannot be used, because {why}.")


def _bad_key(why: str) -> _Verdict:
    return _Verdict(
        AuthStatus.PERMERROR, f"The signature could not be confirmed, because the public key {why}."
    )


def _text(value: bytes | None) -> str:
    return (value or b"").decode("ascii", "replace").lower()


def _tags(value: bytes) -> dict[bytes, bytes] | None:
    """Parse a tag=value list, or return None when it is malformed."""
    parts = value.replace(_CRLF, b"").split(b";")
    if not parts[-1].strip():
        parts.pop()
    tags: dict[bytes, bytes] = {}
    for part in parts:
        name, equals, content = part.partition(b"=")
        name = name.strip()
        if not equals or not _TAG_NAME.fullmatch(name) or name in tags:
            return None
        tags[name] = content.strip()
    return tags


def _names(value: bytes) -> list[bytes]:
    return [name.strip().lower() for name in value.split(b":")]


def _decode64(value: bytes) -> bytes:
    try:
        return base64.b64decode(b"".join(value.split()), validate=True)
    except binascii.Error:
        return b""


def _number(tags: dict[bytes, bytes], name: bytes, digits: int = 12) -> int | None:
    if name not in tags:
        return None
    if not re.fullmatch(rb"[0-9]{1,%d}" % digits, tags[name]):
        raise _broken(f"its {name.decode()}= value is not a valid number")
    return int(tags[name])


def _aligned(domain: str, from_domain: str) -> bool:
    if not domain or not from_domain:
        return False
    host = to_unicode(domain)
    owner = registered_domain(host)
    # A name directly below a public suffix is its own owner, unlike one below a real domain.
    if registered_domain(f"x.{host}") != owner:
        return False
    return owner == registered_domain(to_unicode(from_domain.lower().rstrip(".")))


def _check(
    message: _Message,
    position: int,
    tags: dict[bytes, bytes],
    selector: str,
    domain: str,
    key_for: KeyLookup,
    bodies: dict[bool, bytes],
) -> tuple[AuthStatus, str]:
    signed = _check_tags(tags, domain)
    _, relaxed_body = _canonicalization(tags)
    now = int(time.time())
    signed_at, expires = _number(tags, b"t"), _number(tags, b"x")
    if signed_at is not None and expires is not None and expires < signed_at:
        raise _broken("it expires before it was made")
    length = _number(tags, b"l", digits=76)

    # The body comes first: when it does not match, no DNS query has to leave the system.
    if relaxed_body not in bodies:
        bodies[relaxed_body] = _canonical_body(message.body, relaxed_body)
    body = bodies[relaxed_body]
    if length is not None and length > len(body):
        raise _Verdict(
            AuthStatus.FAIL, f"The body is shorter than the part that was signed, {_WEAK_FAILURE}."
        )
    covered = body if length is None else memoryview(body)[:length]
    if hashlib.sha256(covered).digest() != _decode64(tags[b"bh"]):
        raise _Verdict(
            AuthStatus.FAIL, f"The body is not the one that was signed, {_WEAK_FAILURE}."
        )

    flags = _check_key(key_for(selector, domain), tags, domain, signed, message, position)

    if _TESTING in flags:
        doubt = "the domain says it is only testing DKIM"
    elif repeated := _repeated(message):
        doubt = (
            f"the email has more than one {repeated} header, so the one shown may not be the one "
            "that was signed"
        )
    elif length is not None:
        doubt = (
            "text was added after the signed part of the body"
            if length < len(body)
            else "it covers a limited length of the body, so content could be added after signing"
        )
    elif expires is not None and expires < now:
        doubt = "it has expired, so it no longer proves who sent the message"
    elif signed_at is not None and signed_at > now + CLOCK_SLACK:
        doubt = "its signing date is in the future"
    else:
        return AuthStatus.PASS, _pass_note(message, signed)
    return AuthStatus.NEUTRAL, f"The signature matches, but {doubt}."


def _pass_note(message: _Message, signed: list[bytes]) -> str:
    present = {name for name, _ in message.headers}
    loose = [_SINGLE[n] for n in _WORTH_SIGNING if n in present and n not in signed]
    note = "This proves which domain signed the message, not that the message is safe"
    if loose:
        note += f"; not covered by the signature: {', '.join(loose)}"
    return f"{note}."


def _repeated(message: _Message) -> str:
    names = [name for name, _ in message.headers]
    return next((shown for name, shown in _SINGLE.items() if names.count(name) > 1), "")


def _check_tags(tags: dict[bytes, bytes], domain: str) -> list[bytes]:
    """Check what needs neither the body nor the key. Returns the signed header names."""
    if any(not tags.get(name) for name in (b"v", b"a", b"b", b"bh", b"h")):
        raise _broken("a required tag is missing")
    if tags[b"v"] != b"1":
        raise _broken("its version is unknown")
    algorithm = tags[b"a"].lower()
    if algorithm == b"ed25519-sha256":
        raise _Verdict(
            AuthStatus.NOT_CHECKED,
            "The signature uses Ed25519, which this installation cannot verify.",
        )
    if algorithm == b"rsa-sha1":
        raise _broken("it uses SHA-1, which is no longer accepted because it can be forged")
    if algorithm != b"rsa-sha256":
        raise _broken("its algorithm is unknown")
    if b"q" in tags and b"dns/txt" not in _names(tags[b"q"]):
        raise _broken("its key is not published in DNS")
    signed = _names(tags[b"h"])
    if b"from" not in signed:
        raise _broken("it does not cover the From header")
    identity = _identity_domain(tags, domain)
    if identity != domain and not identity.endswith(f".{domain}"):
        raise _broken("the identity it names does not belong to the signing domain")
    return signed


def _identity_domain(tags: dict[bytes, bytes], domain: str) -> str:
    return _text(tags[b"i"]).rpartition("@")[2] if b"i" in tags else domain


def _canonicalization(tags: dict[bytes, bytes]) -> tuple[bool, bool]:
    header, _, body = tags.get(b"c", b"simple/simple").lower().partition(b"/")
    known = {b"simple": False, b"relaxed": True}
    body = body or b"simple"
    if header not in known or body not in known:
        raise _broken("its canonicalization is unknown")
    return known[header], known[body]


def _canonical_body(body: bytes, relaxed: bool) -> bytes:
    # Whole-buffer operations only: dkimpy's version takes quadratic time on long runs of spaces.
    if relaxed:
        body = body.replace(b"\t", b" ")
        while b"  " in body:
            body = body.replace(b"  ", b" ")
        body = body.replace(b" \r\n", _CRLF).removesuffix(b" ")
    end = len(body)
    for block in (_CRLF * 4096, _CRLF):
        while body.endswith(block, 0, end):
            end -= len(block)
    if not end:
        return b"" if relaxed else _CRLF
    return body[:end] + _CRLF


def _canonical_header(field: bytes, relaxed: bool) -> bytes:
    if not relaxed:
        return field
    name, _, value = field.partition(b":")
    value = _WSP.sub(b" ", value.replace(_CRLF, b"")).strip(b" \t")
    return name.lower() + b":" + value


def _signed_hash(
    message: _Message, position: int, signed: list[bytes], relaxed: bool
) -> hashlib._Hash:
    # Repeated names are signed from the bottom up. Naming From once more than it occurs lets the
    # signer detect an added one: the extra name finds nothing at first, and a header later.
    waiting: dict[bytes, list[bytes]] = {name: [] for name in signed}
    for i, (name, field) in enumerate(message.headers):
        if i != position and name in waiting:
            waiting[name].append(field)
    digest = hashlib.sha256()
    for name in signed:
        if waiting[name]:
            digest.update(_canonical_header(waiting[name].pop(), relaxed) + _CRLF)
    name, _, value = message.headers[position][1].partition(b":")
    parts = [
        part.partition(b"=")[0] + b"=" if part.partition(b"=")[0].strip() == b"b" else part
        for part in value.split(b";")
    ]
    digest.update(_canonical_header(name + b":" + b";".join(parts), relaxed))
    return digest


def _check_key(
    answer: KeyAnswer,
    tags: dict[bytes, bytes],
    domain: str,
    signed: list[bytes],
    message: _Message,
    position: int,
) -> list[bytes]:
    """Check the signature with the published key. Returns the flags of the key."""
    if answer.problem == "temporary":
        raise _Verdict(
            AuthStatus.TEMPERROR,
            "The public key could not be fetched from DNS, so the signature was not verified.",
        )
    if answer.problem == "refused":
        raise _Verdict(
            AuthStatus.NOT_CHECKED,
            "The signing domain is an internal or reserved name, so its key was not looked up.",
        )
    if answer.problem or answer.record is None:
        raise _bad_key("was not found, which is common for old emails because keys are replaced")
    if len(answer.record) > MAX_KEY_RECORD_BYTES:
        raise _bad_key("record is too large")
    key = _tags(answer.record)
    if key is None or b"p" not in key or key.get(b"v", b"DKIM1") != b"DKIM1":
        raise _bad_key("record is malformed")
    if not key[b"p"]:
        raise _bad_key("was revoked by the domain")
    if key.get(b"k", b"rsa").lower() != b"rsa":
        raise _bad_key("is of another type than the signature")
    if b"h" in key and b"sha256" not in _names(key[b"h"]):
        raise _bad_key("does not allow the hash this signature uses")
    if b"s" in key and not {b"*", b"email"} & set(_names(key[b"s"])):
        raise _bad_key("is not meant for email")
    flags = _names(key.get(b"t", b""))
    if _NO_SUBDOMAINS in flags and _identity_domain(tags, domain) != domain:
        raise _bad_key("does not allow signing for a subdomain")
    relaxed = _canonicalization(tags)[0]
    digest = _signed_hash(message, position, signed, relaxed)
    if not _rsa_matches(key[b"p"], _decode64(tags[b"b"]), digest):
        raise _Verdict(
            AuthStatus.FAIL,
            f"The signature does not match the headers and the current key, {_WEAK_FAILURE}.",
        )
    return flags


def _rsa_matches(encoded_key: bytes, signature: bytes, digest: hashlib._Hash) -> bool:
    # Imported late: dkimpy loads its DNS code at import, which the engine must not need to start.
    from dkim.crypto import (  # type: ignore[import-untyped]
        RSASSA_PKCS1_v1_5_verify,
        parse_public_key,
    )

    try:
        key = parse_public_key(_decode64(encoded_key))
        modulus, exponent = int(key["modulus"]), int(key["publicExponent"])
    except Exception:  # malformed ASN.1 fails in many ways
        raise _bad_key("record is malformed") from None
    bits = modulus.bit_length()
    if bits < MIN_KEY_BITS:
        raise _bad_key(f"has only {bits} bits, and keys under {MIN_KEY_BITS} bits can be broken")
    if bits > MAX_KEY_BITS:
        raise _Verdict(
            AuthStatus.NOT_CHECKED,
            f"The public key is larger than {MAX_KEY_BITS} bits, so the signature was not checked.",
        )
    if modulus % 2 == 0 or exponent < 3 or exponent % 2 == 0 or exponent.bit_length() > 64:
        raise _bad_key("is not a valid RSA key")
    if len(signature) != (bits + 7) // 8 or int.from_bytes(signature) >= modulus:
        return False
    return bool(RSASSA_PKCS1_v1_5_verify(digest, signature, key))
