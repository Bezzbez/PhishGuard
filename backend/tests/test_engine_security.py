"""Ways around the engine and false alarms, found in the review of 2026-12-23."""

import base64
import re
import time

import pytest

from app.engine.analyze import analyze
from app.engine.config import load_config
from app.engine.defang import defang_text, defang_url
from app.engine.domains import belongs_to
from app.engine.models import AnalysisResult, InputType, RiskClass
from app.qr.reader import QrReport
from app.reports import text as report_text
from tests.helpers import TRUSTED, email, rule_ids, rules

WORDS = (
    "<p>Dear customer, your account has been suspended. Verify your account within 24 hours.</p>"
)
LINK = '<a href="https://203.0.113.9/login">Open</a>'
PHISHING = WORDS + LINK
TOP = (
    "Received: from a.example.org by mx.example.com; Tue, 08 Dec 2026 09:15:04 +0000\n"
    "Date: Tue, 08 Dec 2026 09:15:00 +0000\nMessage-ID: <1@example.org>\n"
    "From: Morgan <morgan@example.org>\nTo: Sam <sam@example.com>\nSubject: Thursday\n"
)
B64 = base64.encodebytes(PHISHING.encode()).decode()


def raw(headers: str, body: str) -> AnalysisResult:
    return analyze(f"{TOP}{headers}\n{body}".encode())


def page(markup: str) -> AnalysisResult:
    return analyze(email(markup, html=True))


@pytest.mark.parametrize(
    ("headers", "body"),
    [
        ('Content-Type: text/html; charset=utf-8; name="m.txt"\n', PHISHING),
        ('Content-Type: text/html\nContent-Disposition: inline; filename="message"\n', PHISHING),
        ("Content-Type: text/html (note); charset=utf-8\n", PHISHING),
        ("Content-Type: text/html\nContent-Transfer-Encoding: base64 (note)\n", B64),
    ],
)
def test_a_body_is_read_however_it_is_labelled(headers: str, body: str) -> None:
    result = raw(headers, body)
    assert "url_ip_host" in rule_ids(result)
    assert result.risk_class is RiskClass.HIGH


def test_a_named_body_is_also_listed_as_a_file() -> None:
    result = raw('Content-Type: text/html; name="invoice.html"\n', PHISHING)
    assert [a.filename for a in result.attachments] == ["invoice.html"]
    assert "attachment_html" in rule_ids(result)


def test_an_attached_text_file_is_not_the_body() -> None:
    result = raw(
        'Content-Type: text/html\nContent-Disposition: attachment; filename="a.txt"\n', LINK
    )
    assert not result.urls


def test_parts_that_cannot_be_separated_are_never_low() -> None:
    result = raw(
        'Content-Type: multipart/mixed; boundary="x"\n', f"Content-Type: text/html\n\n{LINK}"
    )
    assert result.risk_class is not RiskClass.LOW


@pytest.mark.parametrize(
    "markup",
    [
        '<a href="https://203.0.113.9/login" href="https://www.example.org/">Open</a>',
        '<base href="https://203.0.113.9/"><a href="login">Open</a>',
        '<a href="login">Open</a><base href="https://203.0.113.9/">',
        '<a href="\x01https://203.0.113.9/login">Open</a>',
        '<a href="///203.0.113.9/login">Open</a>',
        '<a href="/\\203.0.113.9/login">Open</a>',
        '<a href="\\\\203.0.113.9\\login">Open</a>',
        f"<!--[if mso]>{LINK}<![endif]-->",
        '<!--[if gte mso 9]><v:roundrect href="https://203.0.113.9/login">Open</v:roundrect><![endif]-->',
        "<b>click</b>https://203.0.113.9/login",
    ],
)
def test_the_real_target_of_a_link_is_found(markup: str) -> None:
    result = page(f"<p>Hi Sam, here is the page.</p>{markup}")
    assert "url_ip_host" in rule_ids(result)
    assert not re.search(r"(?i)https?://", result.model_dump_json())


def test_a_form_uses_the_base_of_the_page() -> None:
    result = page(
        '<base href="https://203.0.113.9/"><form action="save"><input type="password"></form>'
    )
    assert "url_ip_host" in rule_ids(result)


def test_comments_that_outlook_does_not_show_stay_out() -> None:
    result = page(f"<p>Hi Sam.</p><!--{LINK}--><!--[if !mso]>{LINK}<![endif]-->")
    assert not result.urls
    settings = "<!--[if mso]><xml><o:PixelsPerInch>96</o:PixelsPerInch></xml><![endif]-->"
    assert page(f"{settings}<p>Hi Sam.</p>").email.text == "Hi Sam."


@pytest.mark.parametrize(
    "markup",
    [
        f'<table><tr><td style="font-size:0px"><div style="font-size:13px">{PHISHING}</div>',
        f'<div style="display:none;display:block">{PHISHING}</div>',
        f'<div style="font-size:0;font-size:12px">{PHISHING}</div>',
        f'<div style="visibility:hidden"><div style="visibility:visible">{PHISHING}</div></div>',
        f'<p style="display:none">before{PHISHING}',
    ],
)
def test_text_that_the_reader_sees_is_not_hidden(markup: str) -> None:
    result = page(markup)
    assert "your account has been suspended" in result.email.text
    assert "content_urgent_credentials" in rule_ids(result)


@pytest.mark.parametrize(
    "style",
    [
        "display:none",
        "display:none!important;display:block",
        "font-size:0px",
        "font-size:0.0em",
        "visibility:hidden",
        "opacity:0",
        "max-height:0;overflow:hidden",
        "display:/**/none",
    ],
)
def test_text_that_nobody_sees_is_hidden(style: str) -> None:
    result = page(
        f'<p>Hi Sam.</p><div style="{style}"><b style="font-size:2em">{"x" * 401}</b></div>'
    )
    assert result.email.text == "Hi Sam."
    assert "content_hidden_text" in rule_ids(result)


def test_a_newsletter_with_common_wrappers_has_no_findings() -> None:
    text = "This month we show the new garden, the summer programme and the opening hours. " * 8
    result = page(
        f'<table><tr><td style="font-size:0px"><div style="font-size:13px">{text}</div>'
        '<img src="cid:a"></td></tr></table><a href="https://www.example.org/">Read more</a>'
    )
    assert not result.findings


@pytest.mark.parametrize(
    "piece",
    ["<p>", "<p><span>", "<table><p><b>", "<!--[if mso]><p><![endif]-->", "<!--[if mso]>",
     '<a href="x">', '<b style="font-size:0;">', '<b style="/*', "<base href=//a.test/>"],
)  # fmt: skip
def test_hostile_markup_stays_fast(piece: str) -> None:
    start = time.process_time()
    analyze(email(piece * (300_000 // len(piece)), html=True))
    assert time.process_time() - start < 5


@pytest.mark.parametrize(
    "body", ["\n" * 20_000, "-\n" * 20_000, "--\n" * 20_000, "from:a\n" * 20_000]
)
def test_a_small_email_cannot_block_the_worker(body: str) -> None:
    start = time.process_time()
    analyze(email(f"Hi{body}"))
    assert time.process_time() - start < 3


def test_a_slow_text_encoding_is_refused() -> None:
    start = time.process_time()
    raw("Content-Type: text/plain; charset=punycode\n", "abc-" + "a9" * 100_000)
    assert time.process_time() - start < 3


@pytest.mark.parametrize(
    "marker",
    [
        "---------- Forwarded message ---------",
        "> -----Original Message-----",
        "Begin forwarded message:",
        "From: A <a@example.org>\nSent: Monday\nTo: B <b@example.com>\nSubject: Hi",
        "*From:* A <a@example.org>\n\n*Date:* Monday\n\n*Subject:* Hi",
    ],
)
def test_forwarded_emails_are_still_recognized(marker: str) -> None:
    result = analyze(email(f"See below.\n\n{marker}\n\nHello"))
    assert "forwarded" in {n.code for n in result.limitations}


@pytest.mark.parametrize("name", ["From", "To", "Cc", "Reply-To", "Return-Path"])
def test_nested_comments_in_an_address_do_not_stop_the_analysis(name: str) -> None:
    analyze(f"{name}: {'(' * 3000} a@example.org\n{TOP}\nHi Sam.".encode())


@pytest.mark.parametrize("kind", ["plain", "html"])
def test_broken_characters_do_not_stop_the_analysis(kind: str) -> None:
    result = raw(f"Content-Type: text/{kind}; charset=utf-7\n", "hello +2AA- world")
    assert result.model_dump_json().encode()
    analyze(email(Subject="=?utf-7?Q?+2AA-?="))


def test_a_broken_character_does_not_hide_a_program() -> None:
    result = raw(
        "Content-Type: application/octet-stream\n"
        "Content-Disposition: attachment; filename*=utf-7''invoice+2AA-.exe\n",
        "abc",
    )
    assert "attachment_executable" in rule_ids(result)


MIXED = 'Content-Type: multipart/{}; boundary="b"\n'
TWO = (
    "--b\nContent-Type: text/html\n\n<p>please open the page here</p>\n"
    "--b\nContent-Type: text/plain\n\n{}\n--b--\n"
)


@pytest.mark.parametrize("kind", ["mixed", "alternative"])
def test_a_link_in_the_other_text_part_is_found(kind: str) -> None:
    result = raw(
        MIXED.format(kind), TWO.format("please open the page here https://203.0.113.9/login")
    )
    assert "url_ip_host" in rule_ids(result)


def test_two_versions_of_the_same_text_are_shown_once() -> None:
    result = raw(MIXED.format("alternative"), TWO.format("please open the page here"))
    assert result.email.text == "please open the page here"


def test_a_name_at_a_hosting_service_is_not_the_brand() -> None:
    page_ = email('<p>Hi Sam</p><a href="https://paypal.github.io/login">Open</a>', html=True)
    assert "url_brand_in_host" in rules(page_)
    paypal = next(b for b in load_config().brands if b.label == "paypal")
    assert not belongs_to(paypal, "paypal.github.io")
    assert belongs_to(paypal, "paypal.fr")
    assert belongs_to(paypal, "paypal.com.au")


def test_images_that_were_never_checked_prevent_low() -> None:
    images = "".join(
        f'<img src="data:image/png;base64,{base64.b64encode(bytes([i])).decode()}">'
        for i in range(21)
    )
    data = email(f"<p>Hi Sam, the pictures.</p>{images}", html=True)
    some = analyze(data, read_images=lambda i: QrReport(((),) * len(i), 1, 1))
    assert some.risk_class is not RiskClass.LOW
    every = analyze(data, read_images=lambda i: QrReport(((),) * len(i), 0))
    assert every.risk_class is RiskClass.LOW


def test_quoted_text_cannot_add_a_result_to_a_trusted_header() -> None:
    header = 'mx.example.com; spf=pass smtp.mailfrom="a;dmarc=pass "@x.test; dmarc=fail (p=none)'
    result = analyze(email(Authentication_Results=header), trusted_authserv_ids=TRUSTED)
    assert "auth_reported_dmarc_fail" in rule_ids(result)


def test_direction_characters_and_links_in_names_are_made_harmless() -> None:
    result = analyze(
        email(
            '<a href="https://evil.test/\u202emoc.elpmaxe">x</a>',
            html=True,
            attachment=None,
        )
    )
    assert not re.search("[\u202a-\u202e\u2066-\u2069]", result.model_dump_json())
    named = analyze(email(attachment=("https://evil.test/a.pdf.exe", b"x")))
    assert "attachment_executable" in rule_ids(named)
    assert "https://" not in named.model_dump_json()
    assert defang_url("https://a\u202e.test") == "hxxps://a\ufffd[.]test"
    assert defang_text("clickhttps://evil.test") == "clickhxxps://evil[.]test"


@pytest.mark.parametrize(
    "written", ["[evil-login.com]", "see...evil-login.com", "(evil-login.com)"]
)
def test_reports_leave_no_live_host(written: str) -> None:
    assert "evil-login[.]com" in report_text.line(written)
    assert "evil-login[.]com" in report_text.block(written)
    assert report_text.line("hxxps://a[.]example[.]com/x") == "hxxps://a[.]example[.]com/x"


@pytest.mark.parametrize(
    "body",
    [
        "I have access to your computer now, so I can fix the driver. The camera should work again "
        "after a restart.",
        "I got access to your account for the migration. I will add your contacts tomorrow.",
        "J'ai eu accès à votre dossier partagé. Les vidéos de vous au séminaire sont en ligne.",
        "The Heritage Trust board met on Monday. We received funds for the roof repair. For more "
        "information, see the minutes.",
        "Attached is our business proposal for the new website. The total of the project is "
        "unchanged. I look forward to your reply.",
        "The village lottery takes place on Saturday. All funds go to the school. Contact me if "
        "you want to help.",
        "The solicitor wrote about my late father and his house. The sum of the costs is on page "
        "two. Your reply can wait.",
        "La journée de l'héritage culturel est financée par les fonds de la région. "
        "Contactez-nous pour réserver votre place.",
        "Your payment information has been updated. The next payment is on 1 January.",
        "Welcome. Here are your new account details for the customer portal. Invoices are listed "
        "there every month.",
    ],
)
def test_ordinary_sentences_raise_no_finding(body: str) -> None:
    assert not analyze(email(f"Hi Sam,\n\n{body}\n\nMorgan")).findings


@pytest.mark.parametrize(
    ("rule_id", "body"),
    [
        (
            "content_extortion",
            "I have access to your device and your webcam. Send 900 USD in bitcoin.",
        ),
        ("content_extortion", "J'ai piraté votre ordinateur. Envoyez 500 euros en bitcoins."),
        (
            "content_advance_fee",
            "I am the next of kin of a dormant account. Help me transfer the funds. Reply to me.",
        ),
        (
            "content_advance_fee",
            "Je vous lègue mon héritage de 2.500.000 euros. Merci de me contacter.",
        ),
        ("content_payment_change", "Please pay the invoice to our new account details below."),
        ("content_payment_change", "Our bank details have changed. Use them for the next payment."),
    ],
)
def test_the_real_stories_are_still_found(rule_id: str, body: str) -> None:
    assert rule_id in rule_ids(analyze(email(f"Hello,\n\n{body}")))


def test_recipients_are_known_but_never_leave() -> None:
    result = analyze(email(Cc="Ann <ann@example.com>", Bcc="bob@example.com"))
    assert {"sam@example.com", "ann@example.com", "bob@example.com"} <= result.recipients
    assert "ann@example.com" not in result.model_dump_json()
    assert "recipients" not in AnalysisResult.model_json_schema(mode="serialization")["properties"]


def test_pasted_text_still_works() -> None:
    result = analyze(b"see https://203.0.113.9/login", InputType.TEXT)
    assert "url_ip_host" in rule_ids(result)
