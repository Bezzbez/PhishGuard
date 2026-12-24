"""QR codes from the email to the verdict. The reader itself is tested in test_qr.py."""

import base64
import io
from typing import NamedTuple

import pytest
import zxingcpp

from app.engine.analyze import analyze
from app.engine.models import AnalysisResult, InputType, Limits
from app.services.isolation import run_isolated
from tests.helpers import email, rule_ids


def qr(text: str) -> bytes:
    image = zxingcpp.create_barcode(text, zxingcpp.BarcodeFormat.QRCode).to_image(scale=5)
    from PIL import Image

    out = io.BytesIO()
    Image.fromarray(image).save(out, "PNG")
    return out.getvalue()


def isolated(raw: bytes) -> AnalysisResult:
    return run_isolated(
        raw,
        InputType.EMAIL,
        limits=Limits(),
        trusted=frozenset(),
        embedded_index=None,
        timeout=30,
    )


def codes(result: AnalysisResult) -> set[str]:
    return {n.code for n in result.limitations}


def data_uri(image: bytes) -> bytes:
    src = f"data:image/png;base64,{base64.b64encode(image).decode()}"
    return email(f'<p>Scan this code with your phone.</p><img src="{src}">', html=True)


@pytest.mark.parametrize("where", ["attached", "in the HTML"])
def test_a_link_in_a_qr_code_is_checked_like_any_other(where: str) -> None:
    image = qr("http://paypa1.test/login")
    raw = email(attachment=("scan.bin", image)) if where == "attached" else data_uri(image)
    result = isolated(raw)
    assert [(u.defanged, u.source) for u in result.urls] == [
        ("hxxp://paypa1[.]test/login", "QR code")
    ]
    assert "url_lookalike_domain" in rule_ids(result)
    assert "qr_not_read" not in codes(result)


def test_an_ordinary_qr_code_adds_no_points() -> None:
    result = isolated(email(attachment=("ticket.png", qr("https://www.example.org/ticket/12"))))
    assert len(result.urls) == 1
    assert result.score == 0


def test_a_code_without_a_link_is_mentioned_but_not_judged() -> None:
    result = isolated(email(attachment=("wifi.png", qr("WIFI:S:Office;T:WPA;P:secret;;"))))
    assert result.urls == ()
    assert result.score == 0
    assert "qr_other" in codes(result)
    assert "secret" not in result.model_dump_json()


class Report(NamedTuple):
    texts: tuple[tuple[str, ...], ...]
    not_read: int
    left_out: int = 0


def test_unreadable_images_are_reported() -> None:
    raw = email(attachment=("a.png", b"\x89PNG broken"))
    for result in (analyze(raw), analyze(raw, read_images=lambda i: Report(((),), 1))):
        assert "qr_not_read" in codes(result)
        assert next(c for c in result.checks if c.category == "urls").state == "partial"


def test_images_on_the_internet_are_named_and_never_fetched() -> None:
    result = analyze(email('<p>Hi</p><img src="https://a.example.org/x.png">', html=True))
    assert "remote_images" in codes(result)


def test_hostile_texts_stay_inert() -> None:
    texts = ("javascript:alert(1)", "https://a.example.org/\0\u202ex", "www.")
    raw = email(attachment=("a.png", b"\x89PNG"))
    dumped = analyze(raw, read_images=lambda i: Report((texts,), 0)).model_dump_json()
    assert "https://" not in dumped
    assert "\\u0000" not in dumped
