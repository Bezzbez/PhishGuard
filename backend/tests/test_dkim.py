"""DKIM: signed by dkimpy with a key made for the test run, verified by our code.

No test sends a real DNS query: keys come from a dict or from a fake server on 127.0.0.1.
"""

import base64
import logging
import random
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from typing import Any, NamedTuple

import dkim as dkimpy  # type: ignore[import-untyped]
import dns.flags
import dns.message
import dns.rcode
import dns.rrset
import pytest
from dkim.canonicalization import (  # type: ignore[import-untyped]
    CanonicalizationPolicy,
    Relaxed,
    Simple,
)
from hypothesis import given
from hypothesis import settings as hypothesis_settings
from hypothesis import strategies as st

from app.engine.headers import dkim as engine
from app.engine.headers.dkim import KeyAnswer, KeyLookup, verify_dkim
from app.engine.models import AuthStatus, DkimSignature
from app.services.dkim_dns import dns_lookup
from tests.helpers import email

SIGNED = ("from", "to", "subject", "date", "message-id")


# --- A test key, made with the standard library ---


class Key(NamedTuple):
    private: dict[str, int]
    pem: bytes
    record: bytes


def _is_prime(n: int, rng: random.Random) -> bool:
    if any(n % p == 0 for p in (3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37)):
        return False
    odd, twos = n - 1, 0
    while odd % 2 == 0:
        odd, twos = odd // 2, twos + 1
    for _ in range(12):
        x = pow(rng.randrange(2, n - 1), odd, n)
        if x in (1, n - 1):
            continue
        for _ in range(twos - 1):
            x = x * x % n
            if x == n - 1:
                break
        else:
            return False
    return True


def _prime(bits: int, rng: random.Random) -> int:
    while True:
        n = rng.getrandbits(bits) | (3 << (bits - 2)) | 1
        if n % 65537 != 1 and _is_prime(n, rng):
            return n


def _der(tag: int, body: bytes) -> bytes:
    size = len(body)
    if size < 128:
        return bytes([tag, size]) + body
    length = size.to_bytes((size.bit_length() + 7) // 8)
    return bytes([tag, 0x80 | len(length)]) + length + body


def _integers(*values: int) -> bytes:
    return _der(0x30, b"".join(_der(2, v.to_bytes(v.bit_length() // 8 + 1)) for v in values))


def record_for(modulus: int, exponent: int = 65537) -> bytes:
    rsa_id = _der(0x30, bytes.fromhex("06092a864886f70d0101010500"))
    spki = _der(0x30, rsa_id + _der(3, b"\0" + _integers(modulus, exponent)))
    return b"v=DKIM1; k=rsa; p=" + base64.b64encode(spki)


def make_key(bits: int) -> Key:
    rng = random.Random(bits)  # noqa: S311 - a throwaway test key, the same on every run
    p, q = _prime(bits // 2, rng), _prime(bits // 2, rng)
    d = pow(65537, -1, (p - 1) * (q - 1))
    numbers = (0, p * q, 65537, d, p, q, d % (p - 1), d % (q - 1), pow(q, -1, p))
    names = "version modulus publicExponent privateExponent prime1 prime2 exponent1 exponent2"
    private = dict(zip([*names.split(), "coefficient"], numbers, strict=True))
    pem = b"--\n" + base64.b64encode(_integers(*numbers)) + b"\n--"
    return Key(private, pem, record_for(p * q))


@pytest.fixture(scope="session")
def key() -> Key:
    return make_key(2048)


@pytest.fixture(scope="session")
def small_key() -> Key:
    return make_key(768)


# --- Signing and checking ---


def crlf(raw: bytes) -> bytes:
    return raw.replace(b"\n", b"\r\n")


def sign(
    raw: bytes,
    key: Key,
    *,
    headers: tuple[str, ...] = SIGNED,
    canon: str = "relaxed/relaxed",
    length: int | None = None,
    **tags: str | None,
) -> bytes:
    """Sign with dkimpy's own header generator, which lets a test choose every tag."""
    algorithm = (tags.pop("a", None) or "rsa-sha256").encode()
    signer = dkimpy.DKIM(raw, signature_algorithm=algorithm)
    signer.hasher = dkimpy.HASH_ALGORITHMS[algorithm]
    policy = CanonicalizationPolicy.from_c_value(canon.encode())
    body = policy.canonicalize_body(signer.body)[:length]
    fields: dict[str, str | None] = {
        "v": "1",
        "a": algorithm.decode(),
        "c": canon,
        "d": "example.org",
        "s": "sel",
        "h": ":".join(headers),
        "bh": base64.b64encode(signer.hasher(body).digest()).decode(),
        "l": None if length is None else str(length),
    }
    fields |= tags
    listed = [(k.encode(), v.encode()) for k, v in fields.items() if v is not None]
    names = [h.encode() for h in headers]
    value = signer.gen_header(
        [*listed, (b"b", b"0" * 60)], names, policy, b"DKIM-Signature", key.private
    )
    return b"DKIM-Signature: " + bytes(value) + raw


def answering(record: bytes | None, problem: Any = "") -> KeyLookup:
    return lambda selector, domain: KeyAnswer(record, problem)


def check(raw: bytes, record: bytes | Key, sender: str = "example.org") -> DkimSignature:
    record = record.record if isinstance(record, Key) else record
    (result,) = verify_dkim(raw, sender, answering(record))
    return result


def never(selector: str, domain: str) -> KeyAnswer:
    raise AssertionError("no lookup expected")


# --- The acceptance criterion ---


@pytest.mark.parametrize(
    "canon", ["relaxed/relaxed", "relaxed/simple", "simple/relaxed", "simple/simple"]
)
@pytest.mark.parametrize("line_ending", ["crlf", "lf"])
def test_a_signed_email_verifies_and_a_modified_copy_fails(
    key: Key, canon: str, line_ending: str
) -> None:
    raw = sign(crlf(email()), key, canon=canon)
    if line_ending == "lf":
        raw = raw.replace(b"\r\n", b"\n")
    good = check(raw, key)
    assert (good.status, good.domain, good.selector, good.aligned) == (
        AuthStatus.PASS,
        "example.org",
        "sel",
        True,
    )
    assert "not that the message is safe" in good.note

    for old, new in (
        (b"Thursday. See", b"Friday. See"),
        (b"Subject: Thursday", b"Subject: Urgent"),
        (b"Morgan Diaz", b"Morgan Dias"),
    ):
        assert old in raw
        bad = check(raw.replace(old, new), key)
        assert bad.status is AuthStatus.FAIL
        assert "weak evidence" in bad.note


def test_dkimpys_own_signature_verifies(key: Key) -> None:
    raw = crlf(email())
    raw = dkimpy.sign(raw, b"sel", b"example.org", key.pem) + raw
    assert dkimpy.verify(raw, dnsfunc=lambda name, timeout=5: key.record)
    assert check(raw, key).status is AuthStatus.PASS


def test_leading_blank_lines_bom_and_mbox_line_are_skipped(key: Key) -> None:
    raw = sign(crlf(email()), key)
    for start in (b"\xef\xbb\xbf", b"\r\n\r\n", b"\xef\xbb\xbf\r\n", b"From a@example.org x\r\n"):
        assert check(start + raw, key).status is AuthStatus.PASS


def test_email_without_a_body_verifies(key: Key) -> None:
    raw = sign(b"From: a@example.org\r\n\r\n", key, headers=("from",))
    assert check(raw, key).status is AuthStatus.PASS
    assert check(raw.removesuffix(b"\r\n"), key).status is AuthStatus.PASS


def test_wrong_key_fails(key: Key) -> None:
    raw = sign(crlf(email()), key)
    other = make_key(1024)
    assert check(raw, other).status is AuthStatus.FAIL
    assert check(sign(crlf(email()), other), other).status is AuthStatus.PASS


# --- Alignment and tricks with headers ---


def test_alignment(key: Key) -> None:
    raw = crlf(email())
    cases = [
        ("mail.example.org", "example.org", True),
        ("example.org", "news.example.org", True),
        ("example.org", "EXAMPLE.ORG", True),
        ("example.net", "example.org", False),
        ("example.org", "", False),
        ("co.uk", "co.uk", False),
        ("github.io", "victim.github.io", False),
        ("xn--bcher-kva.example", "bücher.example", True),
    ]
    for domain, sender, aligned in cases:
        result = check(sign(raw, key, d=domain), key, sender)
        assert (result.status, result.aligned) == (AuthStatus.PASS, aligned), domain
    assert check(sign(raw, key, d="xn--bcher-kva.example"), key).domain == "bücher.example"


def test_second_from_header_is_never_an_aligned_pass(key: Key) -> None:
    raw = sign(crlf(email()), key)
    result = check(b"From: Boss <boss@example.org>\r\n" + raw, key)
    assert (result.status, result.aligned) == (AuthStatus.NEUTRAL, False)
    assert "more than one From" in result.note
    # The signer named From twice, so the addition breaks the signature itself.
    oversigned = sign(crlf(email()), key, headers=("from", *SIGNED))
    assert check(oversigned, key).status is AuthStatus.PASS
    result = check(b"From: Boss <boss@example.org>\r\n" + oversigned, key)
    assert (result.status, result.aligned) == (AuthStatus.FAIL, False)


def test_replayed_email_with_another_subject_is_not_a_pass(key: Key) -> None:
    result = check(b"Subject: Pay now\r\n" + sign(crlf(email()), key), key)
    assert result.status is AuthStatus.NEUTRAL
    assert "more than one Subject" in result.note


def test_pass_names_the_headers_that_are_not_signed(key: Key) -> None:
    raw = sign(crlf(email()), key, headers=("from", "date"))
    result = check(b"Reply-To: x@example.net\r\n" + raw, key)
    assert result.status is AuthStatus.PASS
    assert "not covered by the signature: Subject, Reply-To, Content-Type." in result.note


@pytest.mark.parametrize(
    "line",
    [
        b"X-A: 1\rFrom: x@example.net\r\n",
        b"X-A: 1\n\nAnother body\r\n",
        b"X-A: 1\r\rAnother body\r\n",
        b"X-A: \x00\r\n",
        b"not a header\r\n",
        b"From : x@example.net\r\n",
    ],
)
def test_headers_that_programs_read_differently_are_not_checked(key: Key, line: bytes) -> None:
    (result,) = verify_dkim(line + sign(crlf(email()), key), "example.org", never)
    assert (result.status, result.aligned) == (AuthStatus.NOT_CHECKED, False)


def test_from_must_be_signed(key: Key) -> None:
    raw = sign(crlf(email()), key, headers=("to", "subject"))
    (result,) = verify_dkim(raw, "example.org", never)
    assert result.status is AuthStatus.PERMERROR
    assert "From" in result.note


# --- Signature tags ---


def test_length_tag_is_never_a_pass(key: Key) -> None:
    plain = crlf(email())
    size = len(plain.partition(b"\r\n\r\n")[2])
    raw = sign(plain, key, length=size)
    whole = check(raw, key)
    assert whole.status is AuthStatus.NEUTRAL
    assert "could be added" in whole.note
    longer = check(raw + b"Now pay this invoice.\r\n", key)
    assert longer.status is AuthStatus.NEUTRAL
    assert "was added after the signed part" in longer.note
    assert check(sign(plain, key, l=str(size + 1)), key).status is AuthStatus.FAIL


def test_dates(key: Key) -> None:
    now = int(time.time())
    raw = crlf(email())
    assert check(sign(raw, key, t=str(now), x=str(now + 900)), key).status is AuthStatus.PASS
    expired = check(sign(raw, key, t=str(now - 900), x=str(now - 60)), key)
    assert expired.status is AuthStatus.NEUTRAL
    assert "expired" in expired.note
    assert check(sign(raw, key, t=str(now + 90000)), key).status is AuthStatus.NEUTRAL
    assert check(sign(raw, key, t="20", x="10"), key).status is AuthStatus.PERMERROR
    assert check(sign(raw, key, x="9" * 5000), key).status is AuthStatus.PERMERROR


@pytest.mark.parametrize(
    ("tags", "status"),
    [
        ({"a": "rsa-sha1"}, AuthStatus.PERMERROR),
        ({"v": "2"}, AuthStatus.PERMERROR),
        ({"bh": None}, AuthStatus.PERMERROR),
        ({"q": "http"}, AuthStatus.PERMERROR),
        ({"i": "@example.net"}, AuthStatus.PERMERROR),
        ({"i": "@badexample.org"}, AuthStatus.PERMERROR),
        ({"d": "org"}, AuthStatus.PERMERROR),
        ({"d": "192.0.2.1"}, AuthStatus.PERMERROR),
        ({"d": "*.example.org"}, AuthStatus.PERMERROR),
        ({"d": "exa mple.org"}, AuthStatus.PERMERROR),
        ({"d": f"{'a' * 64}.org"}, AuthStatus.PERMERROR),
        ({"d": ".".join(["a" * 60] * 5)}, AuthStatus.PERMERROR),
        ({"d": "xn--example-.org"}, AuthStatus.PERMERROR),  # decodes to example.org
        ({"s": "a/b"}, AuthStatus.PERMERROR),
        ({"s": "a..b"}, AuthStatus.PERMERROR),
    ],
)
def test_unusable_signatures_cause_no_lookup(
    key: Key, tags: dict[str, str | None], status: AuthStatus
) -> None:
    raw = sign(crlf(email()), key, **tags)  # type: ignore[arg-type]
    (result,) = verify_dkim(raw, "example.org", never)
    assert result.status is status


def test_ed25519_is_not_checked_rather_than_failed(key: Key) -> None:
    raw = sign(crlf(email()), key).replace(b"a=rsa-sha256", b"a=ed25519-sha256")
    (result,) = verify_dkim(raw, "example.org", never)
    assert result.status is AuthStatus.NOT_CHECKED
    assert "Ed25519" in result.note


def test_unknown_canonicalization_and_repeated_tags(key: Key) -> None:
    raw = sign(crlf(email()), key)
    for old, new in ((b"c=relaxed/relaxed", b"c=nowsp"), (b"v=1;", b"v=1; v=1;")):
        assert old in raw
        assert check(raw.replace(old, new), key).status is AuthStatus.PERMERROR


def test_modified_body_causes_no_lookup(key: Key) -> None:
    (result,) = verify_dkim(sign(crlf(email()), key) + b"More", "example.org", never)
    assert result.status is AuthStatus.FAIL


# --- Keys ---


@pytest.mark.parametrize(
    ("answer", "status"),
    [
        (KeyAnswer(None, "missing"), AuthStatus.PERMERROR),
        (KeyAnswer(None, "temporary"), AuthStatus.TEMPERROR),
        (KeyAnswer(None, "refused"), AuthStatus.NOT_CHECKED),
        (KeyAnswer(None), AuthStatus.PERMERROR),
        (KeyAnswer(b"v=DKIM1; p="), AuthStatus.PERMERROR),
        (KeyAnswer(b"v=DKIM1"), AuthStatus.PERMERROR),
        (KeyAnswer(b""), AuthStatus.PERMERROR),
        (KeyAnswer(b"p=!!!"), AuthStatus.PERMERROR),
        (KeyAnswer(b"p=MIIBIjANBgkq"), AuthStatus.PERMERROR),
        (KeyAnswer(b"\xff\x00;;="), AuthStatus.PERMERROR),
        (KeyAnswer(b"p=" + b"A" * 5000), AuthStatus.PERMERROR),
    ],
)
def test_key_problems(key: Key, answer: KeyAnswer, status: AuthStatus) -> None:
    (result,) = verify_dkim(sign(crlf(email()), key), "example.org", lambda s, d: answer)
    assert result.status is status


def test_key_restrictions(key: Key) -> None:
    raw = sign(crlf(email()), key)
    subdomain = sign(crlf(email()), key, i="@news.example.org")
    cases = [
        (raw, b"; t=y", AuthStatus.NEUTRAL),
        (raw, b"; t=s", AuthStatus.PASS),
        (subdomain, b"", AuthStatus.PASS),
        (subdomain, b"; t=s", AuthStatus.PERMERROR),
        (subdomain, b"; t=y:s", AuthStatus.PERMERROR),
        (raw, b"; h=sha1", AuthStatus.PERMERROR),
        (raw, b"; h=sha1:sha256", AuthStatus.PASS),
        (raw, b"; s=tlsrpt", AuthStatus.PERMERROR),
        (raw, b"; s=email", AuthStatus.PASS),
    ]
    for data, extra, status in cases:
        assert check(data, key.record + extra).status is status, extra
    assert check(raw, key.record.replace(b"k=rsa", b"k=ed25519")).status is AuthStatus.PERMERROR


def test_key_size_limits(key: Key, small_key: Key) -> None:
    weak = check(sign(crlf(email()), small_key), small_key)
    assert weak.status is AuthStatus.PERMERROR
    assert "768 bits" in weak.note
    raw = sign(crlf(email()), key)
    assert check(raw, record_for((1 << 4999) | 1)).status is AuthStatus.NOT_CHECKED
    for modulus, exponent in ((1 << 2047, 65537), ((1 << 2047) | 1, 1), (1 << 2047 | 1, 1 << 900)):
        assert check(raw, record_for(modulus, exponent)).status is AuthStatus.PERMERROR


# --- Several signatures, limits and hostile input ---


def test_signatures_are_limited_and_keys_are_asked_once(key: Key) -> None:
    raw = crlf(email())
    for number in range(8):
        raw = sign(raw, key, s=f"s{number % 2}")
    asked = []

    def lookup(selector: str, domain: str) -> KeyAnswer:
        asked.append((selector, domain))
        return KeyAnswer(key.record)

    results = verify_dkim(raw, "example.org", lookup)
    assert [r.status for r in results] == [AuthStatus.PASS] * 5 + [AuthStatus.NOT_CHECKED]
    assert "3 more" in results[-1].note
    assert sorted(asked) == [("s0", "example.org"), ("s1", "example.org")]


def test_unsigned_email_has_no_result() -> None:
    assert verify_dkim(email(), "example.org", never) == ()
    assert verify_dkim(b"", "", never) == ()


def test_a_failing_lookup_is_a_temporary_error(key: Key) -> None:
    (result,) = verify_dkim(sign(crlf(email()), key), "example.org", never)
    assert result.status is AuthStatus.TEMPERROR


def test_nothing_is_logged(key: Key, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    raw = sign(crlf(email()), key)
    for data in (raw, raw + b"x", raw.replace(b"Thursday", b"Friday")):
        check(data, key)
        check(data, b"p=broken")
    assert caplog.records == []


def test_hostile_sizes_are_fast(key: Key) -> None:
    head = sign(crlf(email()), key).partition(b"\r\n\r\n")[0]
    fold = b"b=" + b" \r\n" * 4000
    inputs = [
        head + b"\r\n\r\n" + b" \t" * 5_000_000 + b"x",
        head + b"\r\n\r\n" + b"\r\n" * 5_000_000 + b"x",
        head + b"\r\n\r\n" + b"\r\n" * 5_000_000,
        b"X: " + b"a" * 5_000_000 + b"\r\n" + head,
        b"X: 1\r\n" * 160_000 + head,
        b"DKIM-Signature: v=1; " + fold + b"\r\n" + head,
        b"DKIM-Signature: h=" + b"from:" * 200_000 + b"\r\n" + head,
        b"DKIM-Signature: v=1\r\n" * 40_000 + head,
    ]
    for data in inputs:
        start = time.perf_counter()
        assert verify_dkim(data, "example.org", answering(key.record))
        assert time.perf_counter() - start < 5


@pytest.fixture(scope="session")
def signed_bytes(key: Key) -> bytes:
    return sign(crlf(email()), key, t="1", x="99999999999", i="@example.org")


@hypothesis_settings(max_examples=400, deadline=None)
@given(
    edits=st.lists(
        st.tuples(st.floats(0, 1), st.integers(0, 40), st.binary(max_size=12)),
        min_size=1,
        max_size=6,
    ),
    sender=st.sampled_from(["example.org", "", "\ud800", "..", "xn--\x00"]),
)
def test_random_mutations_never_raise(
    signed_bytes: bytes, key: Key, edits: list[tuple[float, int, bytes]], sender: str
) -> None:
    data, record = signed_bytes, key.record
    for where, cut, new in edits:
        at = int(where * len(data))
        data = data[:at] + new + data[at + cut :]
        at = int(where * len(record))
        record = record[:at] + new + record[at + cut :]
    for raw, answer in ((data, key.record), (signed_bytes, record), (data, record)):
        for result in verify_dkim(raw, sender, answering(answer)):
            assert result.note.endswith(".")


@hypothesis_settings(max_examples=300, deadline=None)
@given(st.lists(st.sampled_from([b" ", b"\t", b"\r\n", b"a", b"\r", b"\n"])).map(b"".join))
def test_body_canonicalization_agrees_with_dkimpy(body: bytes) -> None:
    body += b"\r\n"
    assert engine._canonical_body(body, True) == Relaxed.canonicalize_body(body)
    assert engine._canonical_body(body, False) == Simple.canonicalize_body(body)


def test_engine_module_does_not_load_dns() -> None:
    code = (
        "import sys, app.engine.headers.dkim; print(any(m in sys.modules for m in ('dns', 'dkim')))"
    )
    done = subprocess.run(  # noqa: S603 - our own interpreter and code
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert done.stdout.strip() == "False"


# --- DNS, against a fake server ---


class FakeDns:
    """Answers TXT queries on 127.0.0.1 and counts every packet."""

    def __init__(self) -> None:
        self.reply: Callable[[dns.message.Message], dns.message.Message | None] = lambda q: None
        self.names: list[str] = []
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.socket.bind(("127.0.0.1", 0))
        self.port: int = self.socket.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while True:
            try:
                wire, peer = self.socket.recvfrom(4096)
            except ConnectionResetError:  # Windows, after a client went away
                continue
            except OSError:
                return
            query = dns.message.from_wire(wire)
            self.names.append(query.question[0].to_text())
            answer = self.reply(query)
            if answer is not None:
                self.socket.sendto(answer.to_wire(max_size=65535), peer)

    def txt(self, *records: str) -> None:
        def reply(query: dns.message.Message) -> dns.message.Message:
            response = dns.message.make_response(query)
            name = query.question[0].name
            if records:
                response.answer.append(dns.rrset.from_text(name, 60, "IN", "TXT", *records))
            return response

        self.reply = reply

    def code(self, rcode: dns.rcode.Rcode) -> None:
        def reply(query: dns.message.Message) -> dns.message.Message:
            response = dns.message.make_response(query)
            response.set_rcode(rcode)
            return response

        self.reply = reply


@pytest.fixture
def server() -> Iterator[FakeDns]:
    fake = FakeDns()
    yield fake
    fake.socket.close()


def ask(server: FakeDns, domain: str = "phish.dev", selector: str = "sel") -> KeyAnswer:
    return dns_lookup(["127.0.0.1"], 1.0, port=server.port)(selector, domain)


def test_dns_joins_split_strings_and_verifies(server: FakeDns, key: Key) -> None:
    text = key.record.decode()
    server.txt(f'"{text[:200]}" "{text[200:]}"')
    assert ask(server) == KeyAnswer(key.record)
    assert server.names == ["sel._domainkey.phish.dev. IN TXT"]
    lookup = dns_lookup(["127.0.0.1"], port=server.port)
    (result,) = verify_dkim(sign(crlf(email()), key, d="phish.dev"), "phish.dev", lookup)
    assert (result.status, result.aligned) == (AuthStatus.PASS, True)


def test_dns_problems(server: FakeDns) -> None:
    server.code(dns.rcode.NXDOMAIN)
    assert ask(server) == KeyAnswer(None, "missing")
    server.txt()
    assert ask(server) == KeyAnswer(None, "missing")
    server.code(dns.rcode.SERVFAIL)
    assert ask(server) == KeyAnswer(None, "temporary")
    server.code(dns.rcode.REFUSED)
    assert ask(server) == KeyAnswer(None, "temporary")


def test_dns_picks_the_only_key_record(server: FakeDns) -> None:
    server.txt('"v=spf1 -all"', '"v=DKIM1; p=abc"', '"v=DMARC1; p=none"')
    assert ask(server) == KeyAnswer(b"v=DKIM1; p=abc")
    server.txt('"v=DKIM1; p="')
    assert ask(server) == KeyAnswer(b"v=DKIM1; p=")
    server.txt('"v=DKIM1; p=abc"', '"v=DKIM1; p=xyz"')
    assert ask(server) == KeyAnswer(None, "missing")
    server.txt("p=" + " ".join(['"' + "A" * 250 + '"'] * 20))
    assert ask(server) == KeyAnswer(None, "missing")


def test_dns_timeout_is_bounded(server: FakeDns) -> None:
    for servers in (["127.0.0.1"], ["127.0.0.1"] * 3):
        start = time.perf_counter()
        answer = dns_lookup(servers, 0.6, port=server.port)("sel", "phish.dev")
        assert answer == KeyAnswer(None, "temporary")
        assert time.perf_counter() - start < 1.5


def test_dns_truncated_answer_without_tcp_is_temporary(server: FakeDns) -> None:
    def reply(query: dns.message.Message) -> dns.message.Message:
        response = dns.message.make_response(query)
        response.flags |= dns.flags.TC
        return response

    server.reply = reply
    assert ask(server) == KeyAnswer(None, "temporary")


@pytest.mark.parametrize(
    "domain",
    [
        "printer.local", "db.corp.internal", "a.localhost", "abc.onion", "router.home.arpa",
        "mail.test", "a.invalid", "a.example", "example.com", "mail.example.net", "example.org",
        "nas.lan", "single", "10.0.0.1", "*.phish.dev", "phish..dev", "phish.dev.", "ph ish.dev",
        f"{'a' * 64}.dev", "",
    ],
)  # fmt: skip
def test_dns_refused_names_send_nothing(server: FakeDns, domain: str) -> None:
    server.txt('"p=abc"')
    assert ask(server, domain) == KeyAnswer(None, "refused")
    assert ask(server, "phish.dev", "a b") == KeyAnswer(None, "refused")
    assert server.names == []


@pytest.mark.parametrize(
    "server_text", ["", "dns.google", "1.2.3", "8.8.8.8:53", "::", "224.0.0.1"]
)
def test_dns_server_must_be_an_address(server_text: str) -> None:
    with pytest.raises(ValueError):  # noqa: PT011
        dns_lookup([server_text])


def test_dns_settings_are_validated() -> None:
    with pytest.raises(ValueError, match="server"):
        dns_lookup([])
    with pytest.raises(ValueError, match="timeout"):
        dns_lookup(["127.0.0.1"], 0)
