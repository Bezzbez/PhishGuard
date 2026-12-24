import json
import re
import socket
import time
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.engine.analyze import analyze
from app.engine.config import load_config
from app.engine.defang import defang_text, defang_url
from app.engine.models import AuthStatus, Category, CheckState, InputType, Limits, Place, RiskClass
from app.engine.parsing.parser import NotAnEmailError, parse_email
from app.engine.urls.extract import split_url, unwrap
from app.qr.reader import read_qr_codes
from tests.helpers import TRUSTED, email, link, rule_ids

SAMPLES = Path(__file__).parents[2] / "samples"
EXPECTED = Path(__file__).with_name("expected_samples.json")
LIVE_URL = re.compile(r"(?i)\b(?:https?|ftp)://|\bjavascript:")


def test_samples_match_the_recorded_results() -> None:
    """A weight change must show exactly which verdicts moved.

    After an intended change, run `uv run python -m tests.record_samples` and review the diff.
    """
    from tests.record_samples import current_results

    assert current_results() == json.loads(EXPECTED.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", sorted(SAMPLES.glob("phishing/*")), ids=lambda p: p.stem)
def test_phishing_samples_are_flagged(path: Path) -> None:
    result = analyze(path.read_bytes(), read_images=read_qr_codes)
    assert result.risk_class in {RiskClass.HIGH, RiskClass.CRITICAL}


@pytest.mark.parametrize("path", sorted(SAMPLES.glob("legitimate/*.eml")), ids=lambda p: p.stem)
def test_legitimate_samples_are_low(path: Path) -> None:
    assert analyze(path.read_bytes()).risk_class is RiskClass.LOW


def test_analysis_opens_no_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("the engine tried to use the network")

    for name in ("connect", "connect_ex", "sendto", "bind"):
        monkeypatch.setattr(socket.socket, name, refuse)
    for name in ("getaddrinfo", "gethostbyname", "gethostbyname_ex", "create_connection"):
        monkeypatch.setattr(socket, name, refuse)
    for path in SAMPLES.rglob("*.eml"):
        if path.stem != "not-an-email":
            analyze(path.read_bytes())


def test_same_input_gives_the_same_result() -> None:
    raw = (SAMPLES / "phishing/credential-paypal.eml").read_bytes()
    assert analyze(raw).model_dump_json() == analyze(raw).model_dump_json()


def test_output_never_contains_a_live_url() -> None:
    raws = [p.read_bytes() for p in SAMPLES.rglob("*.eml") if p.stem != "not-an-email"]
    raws.append(
        email(
            "<a href='javascript:x'>http://a.example.com</a><form action='HTTPS://b.example.net'>"
            "<input type=password></form> hxxp://c.example.com ftp://d.example.com",
            html=True,
            Subject="see https://example.com/x",
            From='"https://example.com" <a@example.org>',
            Message_ID="<https://example.com/x>",
        )
    )
    for raw in raws:
        assert not LIVE_URL.search(analyze(raw).model_dump_json())


def test_defanging() -> None:
    assert defang_url("https://a.example.com/x.html") == "hxxps://a[.]example[.]com/x[.]html"
    assert defang_url("javascript:alert(1)") == "javascript[:]alert(1)"
    assert defang_text("go to www.example.com now.") == "go to www[.]example[.]com now."
    assert defang_text("Version 1.2 is out.") == "Version 1.2 is out."


@given(st.binary(max_size=2000))
@settings(max_examples=150, deadline=None)
def test_parser_survives_random_bytes(data: bytes) -> None:
    try:
        analyze(b"From: a@example.org\n" + data)
    except NotAnEmailError:
        pytest.fail("the From header should be enough")


_PIECES = st.sampled_from(
    [
        "Content-Type: multipart/mixed; boundary=b\n", "Content-Type: message/rfc822\n", "\n--b\n",
        "--b--\n", "Content-Type: text/html; charset=utf-7\n", "Subject: =?utf-8?B?/w==?=\n",
        "From: =?x?q?a?= <\n", "Content-Transfer-Encoding: base64\n", "\n", "<a href='//[::1'>",
        "http://[bad", "<form><input type=password>", "Content-Type: text/plain; charset*=x''%\n",
        "Content-Disposition: attachment; filename*0*=utf-8''%ff; filename*2=x\n", "\x00", "é",
        "https://a@b@c:99999/%zz?u=http://x", "Date: 99 Foo 0000 99:99\n", "Received: x; y\n",
        "Authentication-Results: ;;spf=;dkim=(((\n", "xn--\x80.test", "To: <>,,@,\n",
    ]
)  # fmt: skip


@given(st.lists(_PIECES, max_size=25))
@settings(max_examples=250, deadline=None)
def test_parser_survives_broken_structure(pieces: list[str]) -> None:
    analyze(("To: a@example.org\n" + "".join(pieces)).encode())


@pytest.mark.parametrize(
    "body",
    [
        "a@" * 50_000,
        "http://" * 30_000,
        "<div>" * 40_000 + "</span>" * 40_000,
        "<a href='" * 20_000,
        "update your " * 20_000,
        "from: a\n" * 25_000,
        "+1 (202) " * 25_000,
        "%68" * 60_000,
        "a." * 100_000,
        "<!--" * 50_000,
        "password aaa " * 20_000,
        "shared aaa " * 20_000,
    ],
    ids=lambda b: b[:12],
)
@pytest.mark.parametrize("html", [False, True])
def test_hostile_repetition_stays_fast(body: str, html: bool) -> None:
    # Computing time, so that other programs on a busy machine do not count.
    start = time.process_time()
    analyze(email(body, html=html))
    assert time.process_time() - start < 3


def test_deep_nesting_gives_a_partial_result() -> None:
    raw = "From: a@example.org\n"
    for i in range(3000):
        raw += f"Content-Type: multipart/mixed; boundary=b{i}\n\n--b{i}\n"
    result = analyze(raw.encode())
    assert "too_deep" in {w.code for w in result.warnings}
    assert result.risk_class is RiskClass.INSUFFICIENT_EVIDENCE


def test_limits_are_reported() -> None:
    many = "".join(f"--b\nContent-Type: text/plain\n\npart {i}\n" for i in range(30))
    raw = f"From: a@example.org\nContent-Type: multipart/mixed; boundary=b\n\n{many}--b--"
    parsed = analyze(raw.encode(), limits=Limits(max_parts=10))
    assert "too_many_parts" in {w.code for w in parsed.warnings}
    urls = analyze(
        email(" ".join(f"https://example.com/{i}" for i in range(20))), limits=Limits(max_urls=5)
    )
    assert len(urls.urls) == 5
    assert "too_many_urls" in {n.code for n in urls.limitations}
    assert urls.risk_class is RiskClass.INSUFFICIENT_EVIDENCE


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"", "empty"),
        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1 rest", "Outlook"),
        (b"just words\nand more", "No email headers"),
        (b"\x00\x01\x02" * 100, "No email headers"),
    ],
)
def test_unusable_input_is_refused_with_a_reason(data: bytes, message: str) -> None:
    with pytest.raises(NotAnEmailError, match=message):
        analyze(data)


def test_untrusted_authentication_results_never_score() -> None:
    raw = email(Authentication_Results="mx.example.com; spf=fail; dkim=fail; dmarc=fail")
    result = analyze(raw)
    assert not result.authentication.reported_trusted
    assert {r.status for r in result.authentication.reported} == {AuthStatus.FAIL}
    assert not any(f.category is Category.AUTHENTICATION for f in result.findings)


def test_only_the_topmost_authentication_header_can_be_trusted() -> None:
    raw = email(
        Authentication_Results="other.example.net; dmarc=pass\n"
        "Authentication-Results: mx.example.com; dmarc=fail"
    )
    result = analyze(raw, trusted_authserv_ids=TRUSTED)
    assert not result.authentication.reported_trusted
    assert rule_ids(result) == set()


def test_plain_text_cannot_be_rated_low() -> None:
    result = analyze(b"See you on Thursday at the office.", InputType.TEXT)
    assert result.risk_class is RiskClass.INSUFFICIENT_EVIDENCE
    states = {c.category: c.state for c in result.checks}
    assert states[Category.SENDER] is CheckState.NOT_CHECKED
    assert not any(f.category is Category.SENDER for f in result.findings)


def test_forwarded_email_asks_for_the_original() -> None:
    body = "FYI\n\n---------- Forwarded message ---------\nFrom: X <x@example.net>\nSubject: Hi"
    result = analyze(email(body))
    assert "forwarded" in {n.code for n in result.limitations}
    assert result.risk_class is RiskClass.INSUFFICIENT_EVIDENCE


def test_attached_email_can_be_analyzed_instead() -> None:
    inner = email(From="PayPal Support <a@example.net>", Subject="Inner").decode()
    raw = (
        "From: Sam <sam@example.com>\nSubject: Outer\n"
        "Content-Type: multipart/mixed; boundary=z\n\n--z\n"
        f"Content-Type: message/rfc822\n\n{inner}\n--z--\n"
    ).encode()
    outer = analyze(raw)
    assert [e.subject for e in outer.embedded_messages] == ["Inner"]
    assert outer.risk_class is RiskClass.INSUFFICIENT_EVIDENCE
    result = analyze(raw, embedded_index=0)
    assert result.email.subject == "Inner"
    assert "sender_brand_display_name" in rule_ids(result)


def test_text_in_another_language_is_reported_as_limited() -> None:
    text = (
        "Hallo Sam, das Treffen am Mittwoch ist auf Donnerstag verschoben, wir sehen uns im Saal."
    )
    assert "language" in {n.code for n in analyze(email(text)).limitations}


def test_same_cause_does_not_count_twice() -> None:
    raw = email(From="PayPal Support <a@paypa1.test>")
    by_rule = {f.rule_id: f for f in analyze(raw).findings}
    assert by_rule["sender_lookalike_domain"].points == 35
    residual = load_config().scoring.group_residual
    assert by_rule["sender_brand_display_name"].points == pytest.approx(30 * residual)


def test_category_caps_hold() -> None:
    raw = email(
        "<a href='http://1.2.3.4@203.0.113.5/%6c%6f%67%69%6e'>www.example.com</a>"
        "<a href='https://paypa1.test/#sam@example.com'>x</a>",
        html=True,
    )
    result = analyze(raw)
    for row in result.category_scores:
        assert row.points <= row.cap + 0.5


def test_critical_needs_two_strong_categories() -> None:
    result = analyze(email(attachment=("a.pdf.exe", b"MZ")))
    assert result.risk_class is not RiskClass.CRITICAL


def test_link_rewriters_are_unwrapped() -> None:
    safe = "https://x.safelinks.protection.outlook.com/?url=http%3A%2F%2Fpaypa1.test%2Fa&data=1"
    result = analyze(link(safe))
    assert result.urls[0].unwrapped
    assert result.urls[0].registered_domain == "paypa1[.]test"
    v2 = "https://urldefense.proofpoint.com/v2/url?u=https-3A__example.net_a&d=x"
    assert unwrap(*split_url(v2)[2:]) == "https://example.net/a"
    v3 = "https://urldefense.com/v3/__https://example.net/a*b__;Iw!!abc$"
    assert unwrap(*split_url(v3)[2:]) == "https://example.net/a#b"


def test_encoded_headers_and_bodies_are_decoded() -> None:
    parsed = parse_email(
        b"From: =?utf-8?q?Caf=C3=A9=2C_Bar?= <a@example.org>\nTo: b@example.com\n"
        b"Content-Transfer-Encoding: quoted-printable\n\nna=C3=AFve"
    )
    assert parsed.from_[0].display == "Café, Bar"
    assert parsed.from_[0].address == "a@example.org"


def test_direction_characters_never_reach_the_output() -> None:
    raw = email("Read \u202egpj.exe", attachment=("a\u202efdp.exe", b"x"), Subject="\u202eabc")
    assert "\u202e" not in analyze(raw).model_dump_json()


def test_unquoted_comma_in_the_sender_name() -> None:
    sender = parse_email(b"From: Dana, CEO <d@example.org>\n\nhi").from_
    assert [(a.display, a.address) for a in sender] == [("Dana, CEO", "d@example.org")]


def test_content_evidence_points_at_words_the_reader_can_see() -> None:
    for path in SAMPLES.glob("phishing/*"):
        result = analyze(path.read_bytes())
        for finding in result.findings:
            for item in finding.evidence:
                if item.place is Place.BODY:
                    assert item.mark in result.email.text
                elif item.place is Place.SUBJECT:
                    assert item.mark in result.email.subject


def test_link_text_is_not_listed_as_a_second_link() -> None:
    result = analyze(link("https://example.net/a", "https://www.example.com/login"))
    assert [u.defanged for u in result.urls] == ["hxxps://example[.]net/a"]


def test_a_long_email_says_that_its_end_was_not_read_for_wording() -> None:
    result = analyze(email("The meeting is on Thursday and we will have the report. " * 500))
    content = next(c for c in result.checks if c.category == "content")
    assert content.state == "partial"
    assert "20,000" in content.note


def test_an_invalid_punycode_name_is_not_shown_as_the_real_domain() -> None:
    result = analyze(email(From="PayPal <service@xn--paypal-.com>"))
    assert "sender_brand_display_name" in rule_ids(result)
    assert "xn--paypal-" in result.email.from_[0]


def test_a_damaged_encoded_header_does_not_stop_the_analysis() -> None:
    raw = (
        b"From: =?utf-8?B?UGF5UGFs?= =?utf-8?B?YWJjZ?= <a@example.test>\n"
        b"Subject: =?utf-8?B?YWJjZ?=\nX-Other: =?utf-8?B?YWJjZ?= =?utf-8?Q?fine?=\n\nHello there\n"
    )
    mail = parse_email(raw)
    assert "PayPal" in mail.from_[0].display
    assert mail.from_[0].address == "a@example.test"
    assert analyze(raw).score >= 0
