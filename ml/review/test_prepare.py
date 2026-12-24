"""The page must stay harmless, whatever an email contains."""

import json
import re

import prepare

HOSTILE = b"""From: "Support" <help@example.net>
To: john.smith@example.com
Subject: </script><script>alert(1)</script> john.smith
MIME-Version: 1.0
Content-Type: multipart/mixed; boundary=b

--b
Content-Type: text/html

<p>Dear john.smith, your account \xe2\x80\xaewas closed.</p><script>alert(2)</script>
<a href="https://login.example.net/?u=john.smith@example.com">Sign in</a>
<img src=x onerror=alert(3)>
--b
Content-Type: application/octet-stream
Content-Disposition: attachment; filename="invoice.exe"

MZ secret-content
--b--
"""


def _card() -> dict[str, object]:
    result = prepare.read(HOSTILE)
    assert result
    return prepare.card(result)


def test_only_harmless_text_comes_out() -> None:
    text = json.dumps(_card(), ensure_ascii=False)
    assert "https://" not in text
    assert "hxxps://" in text
    assert "smith" not in text  # also not as john[.]smith inside the link
    assert "[recipient]" in text
    assert "invoice.exe" in text
    assert "secret-content" not in text
    assert "\u202e" not in text


def test_an_email_cannot_break_out_of_the_page() -> None:
    html = prepare.page([{"id": "1", **_card()}], "test")
    template = (prepare.HERE / "page.html").read_text(encoding="utf-8")
    assert html.count("<script") == template.count("<script")
    block = re.search(r'id="data">(.*?)</script>', html, re.DOTALL)
    assert block
    assert "alert(1)" in json.loads(block[1])["emails"][0]["subject"]
    assert "default-src 'none'" in html
    assert "unsafe" not in html


def test_the_collection_cannot_be_recognized() -> None:
    raw = HOSTILE.replace(b"Dear john.smith", b"Dear jose@monkey.org, phishing@pot, Jose")
    result = prepare.read(raw)
    assert result
    text = json.dumps(prepare.card(result)).lower()
    assert not any(clue in text for clue in ("monkey", "jose", "@pot"))


def test_the_page_does_not_tell_what_others_think() -> None:
    assert not {"source", "score", "risk", "findings", "label"} & _card().keys()
