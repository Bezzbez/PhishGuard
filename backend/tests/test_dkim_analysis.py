"""DKIM results from the email to the verdict. The verification itself is tested in test_dkim.py."""

from app.engine.analyze import analyze
from app.engine.models import AnalysisResult, AuthStatus, InputType, Limits
from app.services.isolation import run_isolated
from tests.helpers import email, link, rule_ids
from tests.test_dkim import Key, answering, crlf, key, sign

__all__ = ["key"]  # a fixture, shared with test_dkim.py


def look(raw: bytes, key: Key) -> AnalysisResult:
    return analyze(raw, dkim_keys=answering(key.record))


def test_a_signed_email_verifies_and_a_modified_copy_fails(key: Key) -> None:
    raw = sign(crlf(email()), key)
    good, bad = look(raw, key), look(raw.replace(b"Thursday.", b"Friday."), key)
    assert good.authentication.verified_dkim is AuthStatus.PASS
    assert good.authentication.signatures[0].domain == "example[.]org"
    assert rule_ids(good) == set()
    assert bad.authentication.verified_dkim is AuthStatus.FAIL
    assert rule_ids(bad) == {"auth_dkim_fail"}
    # Weak evidence: it must not raise the class by itself.
    assert bad.risk_class == "LOW"


def test_a_valid_signature_only_eases_doubts_about_the_sender(key: Key) -> None:
    raw = crlf(email(Reply_To="club@example.net"))
    before = {f.rule_id: f.points for f in analyze(raw).findings}
    after = {f.rule_id: f.points for f in look(sign(raw, key), key).findings}
    assert after["sender_reply_to_mismatch"] == before["sender_reply_to_mismatch"] / 2


def test_a_valid_signature_never_excuses_a_bad_link(key: Key) -> None:
    raw = crlf(link("http://paypa1.test/login", "https://www.paypal.com/signin"))
    assert look(sign(raw, key), key).score == analyze(raw).score > 0


def test_a_signature_of_another_domain_changes_nothing(key: Key) -> None:
    raw = crlf(email(Reply_To="club@example.net", From="Ann <ann@example.com>"))
    result = look(sign(raw, key), key)
    assert result.authentication.verified_dkim is AuthStatus.PASS
    assert not result.authentication.signatures[0].aligned
    assert result.score == analyze(raw).score


def test_without_the_lookup_nothing_is_claimed(key: Key) -> None:
    result = analyze(sign(crlf(email()), key))
    assert result.authentication.verified_dkim is AuthStatus.NOT_CHECKED
    assert result.authentication.signatures == ()
    assert any("not checked" in n for n in result.authentication.notes)


def test_an_attached_email_is_not_verified_with_the_outer_signature(key: Key) -> None:
    inner = "MIME-Version: 1.0\nContent-Type: message/rfc822\n\nFrom: a@example.org\n\nHi"
    raw = b"From: b@example.org\n" + inner.encode()
    result = analyze(raw, embedded_index=0, dkim_keys=answering(key.record))
    assert result.authentication.verified_dkim is AuthStatus.NOT_CHECKED


def test_the_isolated_process_uses_the_dns_lookup(key: Key) -> None:
    # example.org is reserved, so the real lookup refuses it without sending anything.
    result = run_isolated(
        sign(crlf(email()), key),
        InputType.EMAIL,
        limits=Limits(),
        trusted=frozenset(),
        embedded_index=None,
        timeout=30,
        dns_servers=("192.0.2.53",),
    )
    (signature,) = result.authentication.signatures
    assert signature.status is AuthStatus.NOT_CHECKED
    assert "reserved" in signature.note
