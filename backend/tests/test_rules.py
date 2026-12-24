"""Every rule: one email that triggers it and one legitimate email that must not."""

import time

import pytest

from app.engine.analyze import analyze
from app.engine.config import load_config
from app.engine.content.text import language
from app.engine.models import RiskClass
from app.engine.scoring.catalog import CATALOG
from tests.helpers import email, link, rules

AUTH = "mx.example.com; spf={spf} smtp.mailfrom=a.example.org; dkim={dkim}; dmarc={dmarc}"


def auth(spf: str = "pass", dkim: str = "pass", dmarc: str = "pass") -> bytes:
    return email(Authentication_Results=AUTH.format(spf=spf, dkim=dkim, dmarc=dmarc))


def attach(name: str, data: bytes = b"plain bytes") -> bytes:
    return email(attachment=(name, data))


def html(body: str) -> bytes:
    return email(body, html=True)


VERIFY = "Please verify your account at https://a.example.org/x"
PDF = b"%PDF-1.4 test"
ZIP = b"PK\x03\x04 test"
OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1 test"
WORDS = "This page has enough ordinary words to count as a real message for the reader today. "

CASES: dict[str, tuple[bytes, bytes]] = {
    "sender_reply_to_mismatch": (
        email(Reply_To="x@example.net"),
        email(Reply_To="desk@support.example.org"),
    ),
    "sender_reply_to_freemail": (
        email(Reply_To="x@freemail.test"),
        email(From="Ann <ann@freemail.test>", Reply_To="ann2@gmail.com"),
    ),
    "sender_return_path_mismatch": (
        email(Return_Path="<b@example.net>"),
        email(Return_Path="<b@bounce.example.org>"),
    ),
    "sender_brand_display_name": (
        email(From="PayPal Support <a@example.org>"),
        email(From="Chase Miller <chase@example.org>"),
    ),
    "sender_claims_recipient_org": (
        email(From="example.com Helpdesk <a@example.org>"),
        email(From="example.com Helpdesk <it@example.com>"),
    ),
    "sender_address_in_display_name": (
        email(From='"boss@example.com" <a@example.net>'),
        email(From='"a@example.net" <a@example.net>'),
    ),
    "sender_lookalike_domain": (
        email(From="Help <a@rnicrosoft.test>"),
        email(From="Help <a@accountprotection.microsoft.com>"),
    ),
    "sender_from_invalid": (email(drop=("From",)), email()),
    "sender_starter_address": (
        email(From="Games <a@example.onmicrosoft.com>"),
        email(From="Games <a@example.org>"),
    ),
    "sender_message_id_anomaly": (email(drop=("Message-ID",)), email()),
    "sender_date_anomaly": (
        email(Date="Tue, 01 Dec 2020 09:15:00 +0000"),
        email(Date="Tue, 08 Dec 2026 04:14:00 -0500"),
    ),
    "sender_received_anomaly": (
        email(
            Received="from b by mx.example.com; Tue, 08 Dec 2026 09:15:04 +0000\n"
            "Received: from a by b; Tue, 08 Dec 2026 14:15:04 +0000"
        ),
        email(
            Received="from b by mx.example.com; Tue, 08 Dec 2026 09:15:04 +0000\n"
            "Received: from a by b; Tue, 08 Dec 2026 09:14:04 +0000"
        ),
    ),
    "auth_reported_dmarc_fail": (auth(dmarc="fail"), auth()),
    "auth_reported_spf_fail": (auth(spf="fail"), auth(spf="softfail")),
    "auth_reported_dkim_fail": (auth(dkim="fail"), auth(dkim="fail; dkim=pass")),
    "url_text_mismatch": (
        link("https://example.net/a", "https://www.example.com/login"),
        link("https://news.example.com/a", "www.example.com"),
    ),
    "url_ip_host": (link("http://203.0.113.5/a"), link("https://v1.2.example.com/a")),
    "url_shortener": (link("https://shorten.test/a"), link("https://example.com/shorten.test")),
    "url_userinfo": (
        link("https://www.example.com@example.net/"),
        link("https://example.com/@sam?mail=a@example.org"),
    ),
    "url_mixed_script": (link("https://exаmple.test/"), link("https://пример.test/")),
    "url_punycode": (link("https://xn--mnchen-3ya.test/"), link("https://munchen.test/")),
    "url_lookalike_domain": (link("https://paypa1.test/"), link("https://www.paypal.com/")),
    "url_brand_in_host": (
        link("https://paypal.com.signin.example.net/"),
        link("https://example.com/paypal.com"),
    ),
    "url_unusual_scheme": (link("java\nscript:alert(1)"), link("mailto:a@example.org")),
    "url_heavy_encoding": (
        link("https://example.com/%6c%6f%67%69%6e"),
        link("https://example.com/caf%C3%A9%20menu%20for%20the%20week"),
    ),
    "url_recipient_fragment": (
        link("https://example.net/a#c2FtQGV4YW1wbGUuY29t"),
        link("https://example.net/a#section-about-the-meeting"),
    ),
    "url_recipient_in_link": (
        link("https://example.net/a?e=sam%40example.com"),
        link("https://www.example.org/a?e=sam%40example.com"),
    ),
    "url_free_hosting": (link("https://x.hosting.test/a"), link("https://nothosting.test/")),
    "url_site_internals": (
        link("https://example.net/wp-content/plugins/x/index.html"),
        link("https://example.net/wp-content/uploads/menu.pdf"),
    ),
    "url_open_redirect": (
        link("https://example.com/go?u=https%3A%2F%2Fexample.net%2Fa"),
        link("https://example.com/go?u=https%3A%2F%2Fwww.example.com%2Fa"),
    ),
    "attachment_double_extension": (attach("scan.pdf.js"), attach("report.v2.pdf", PDF)),
    "attachment_type_mismatch": (attach("scan.pdf", b"MZ test"), attach("scan.pdf", PDF)),
    "attachment_rtl_override": (attach("scan\u202efdp.exe"), attach("تقرير.pdf", PDF)),
    "attachment_executable": (attach("setup.scr"), attach("setup.txt")),
    "attachment_disk_image": (attach("files.iso"), attach("photo.jpg", b"\xff\xd8\xff test")),
    "attachment_macro_office": (attach("a.xlsm", ZIP), attach("a.xlsx", ZIP)),
    "attachment_html": (attach("form.html", b"<html>"), attach("notes.txt")),
    "attachment_archive": (attach("files.zip", ZIP), attach("a.docx", ZIP)),
    "content_urgent_credentials": (
        email(f"Your account has been suspended. {VERIFY}"),
        email("It is urgent that we move the server today. https://a.example.org/plan"),
    ),
    "content_credential_link": (email(VERIFY), email("Your account manager says hello.")),
    "content_document_lure": (
        email("Ann shared a document with you. View the document: https://example.net/a"),
        email("Ann shared a document with you. View the document: https://www.example.org/a"),
    ),
    "content_document_web_page": (
        email("Please find attached the invoice.", attachment=("invoice.html", b"<p>x</p>")),
        email("Please find attached the invoice.", attachment=("invoice.pdf", PDF)),
    ),
    "content_urgent_lure": (
        email("Your mailbox is full. Act now to avoid mail interruption: https://a.example.net/x"),
        email("Your mailbox is full. Get more space: https://www.example.org/x"),
    ),
    "content_complaint": (
        email(
            "We received several complaints from guests about your staff. Access to your listing "
            "may be restricted: https://a.example.net/x"
        ),
        email("We had two complaints from guests about the coffee. Menu: https://a.example.net/x"),
    ),
    "content_payment_problem": (
        email("We could not process your payment. Continue here: https://a.example.net/x"),
        # A real company links to its own site.
        email("We could not process your payment. Continue here: https://www.example.org/x"),
    ),
    "content_mailbox_problem": (
        email("Your mailbox is almost full. Get more space: https://a.example.net/x"),
        email("The storage room is full of boxes. Photos: https://a.example.net/x"),
    ),
    "content_parcel": (
        email("Your parcel is on hold until the fee is paid: https://a.example.net/x"),
        email("The parcel arrived this morning, thanks! Photos: https://a.example.net/x"),
    ),
    "content_wallet": (
        email("Please synchronize your wallet today: https://a.example.net/x"),
        email("I lost my wallet on the train. The form is at https://a.example.net/x"),
    ),
    "content_prize": (
        email("You have been selected to receive a reward: https://a.example.net/x"),
        email("Priya was selected for the team. Results: https://a.example.net/x"),
    ),
    "content_advance_fee": (
        email("My late husband left the sum of $4,500,000. Please contact me for details."),
        email("The inheritance tax seminar is on Monday. Please contact me for details."),
    ),
    "content_extortion": (
        email("I am a hacker and I have access to your device. Send 900 USD in bitcoin."),
        email("I have access to your account settings now, so I can add the new printer."),
    ),
    "content_mixed_script": (
        email("Your Соinbаsе wallet needs attention."),
        email("The angle α and the constant π are given. Привет from the team."),
    ),
    "content_payment_change": (
        email("Our bank details have changed. Please send the payment there."),
        email("Payment for the invoice goes to the same account as last time."),
    ),
    "content_brand_claim": (
        email(f"PayPal needs you to act. {VERIFY}"),
        email("You can pay the club fee with PayPal or in cash. https://a.example.org/fee"),
    ),
    "content_generic_greeting": (email("Dear customer,\nHello."), email("Dear Sam,\nHello.")),
    "content_hidden_text": (
        html(f'<p>Hello</p><div style="display: none">{WORDS * 8}</div>'),
        html('<p>Hello</p><div style="display:none">Preview of the news</div>'),
    ),
    "content_form": (
        html('<form action="https://example.net/a"><input name="q"></form>'),
        html("<p>Please use the form on our website.</p>"),
    ),
    "content_password_form": (
        html('<form action="https://example.net/a"><input type="password"></form>'),
        html('<form action="https://example.net/a"><input type="text"></form>'),
    ),
    "content_image_only": (
        html('<a href="https://example.net/a"><img src="cid:1"></a>'),
        html(f'{WORDS * 2}<a href="https://example.net/a"><img src="cid:1"></a>'),
    ),
    "content_callback": (
        email(
            "Your subscription was renewed and you were charged 300 USD. "
            "To cancel, call us at (202) 555-0143.",
            From="Billing <b@freemail.test>",
        ),
        email("Thanks for your purchase. Questions? Call us at (202) 555-0143."),
    ),
    "content_bec": (
        email(
            "Are you available? I need you to buy gift cards. Keep this between us.",
            From="Dana, CEO <d@freemail.test>",
        ),
        email(
            "Can you help me choose a gift card for Priya's birthday? It is a surprise.",
        ),
    ),
}


def test_every_rule_has_a_case_a_weight_and_a_description() -> None:
    # This rule needs a public key. test_dkim_analysis.py has its two cases.
    assert set(CASES) | {"auth_dkim_fail"} == set(CATALOG) == set(load_config().rules)


@pytest.mark.parametrize("rule_id", sorted(CASES))
def test_rule_triggers(rule_id: str) -> None:
    assert rule_id in rules(CASES[rule_id][0])


@pytest.mark.parametrize("rule_id", sorted(CASES))
def test_rule_ignores_legitimate_lookalike(rule_id: str) -> None:
    assert rule_id not in rules(CASES[rule_id][1])


def test_ordinary_email_has_no_findings() -> None:
    assert rules(email()) == set()


FRENCH = {
    "content_urgent_credentials": (
        "Votre compte a été suspendu. Veuillez confirmer vos informations sous 24 heures : "
        "https://a.example.net/x",
        "Il est urgent de réserver la salle avant demain. Le plan : https://a.example.net/x",
    ),
    "content_document_lure": (
        "Un document a été partagé avec vous. Consulter le document : https://a.example.net/x",
        "Merci pour le document, je le lis ce soir. À demain, https://a.example.net/x",
    ),
    "content_payment_change": (
        "Voici notre nouveau RIB. Merci de l'utiliser pour le prochain virement.",
        "Le virement de la facture est parti ce matin, sur le même compte que d'habitude.",
    ),
    "content_payment_problem": (
        "Votre dernier paiement a été refusé. Continuez ici : https://a.example.net/x",
        "Votre paiement a bien été reçu. Le reçu est ici : https://a.example.net/x",
    ),
    "content_mailbox_problem": (
        "Votre boîte mail est presque pleine. Plus d'espace : https://a.example.net/x",
        "La boîte de vis est sur mon bureau. La photo : https://a.example.net/x",
    ),
    "content_urgent_lure": (
        "Votre boîte mail est pleine. Dernier avertissement : https://a.example.net/x",
        "Votre boîte mail est pleine. Plus d'espace : https://www.example.org/x",
    ),
    "content_complaint": (
        "Nous avons reçu des plaintes de plusieurs clients. Votre annonce sera suspendue : "
        "https://a.example.net/x",
        "Les plaintes des clients sur le café sont résolues. Le menu : https://a.example.net/x",
    ),
    "content_parcel": (
        "Votre colis est en attente. Des frais de livraison de 1,99 € restent à régler : "
        "https://a.example.net/x",
        "Le colis est bien arrivé ce matin, merci ! Les photos : https://a.example.net/x",
    ),
    "content_wallet": (
        "Vous devez synchroniser votre portefeuille aujourd'hui : https://a.example.net/x",
        "J'ai perdu mon portefeuille dans le train. Le formulaire : https://a.example.net/x",
    ),
    "content_prize": (
        "Félicitations, vous avez été sélectionné pour un cadeau : https://a.example.net/x",
        "Le cadeau pour Priya est choisi. La photo : https://a.example.net/x",
    ),
    "content_advance_fee": (
        "Notre défunt client a laissé la somme de 2 500 000 euros. Merci de me contacter.",
        "La conférence sur l'héritage de Molière est lundi. Merci de me contacter.",
    ),
    "content_extortion": (
        "Je suis un pirate et j'ai eu accès à votre ordinateur. Payez 900 euros en bitcoin.",
        "J'ai accès à votre dossier partagé, je dépose les plans demain matin.",
    ),
    "content_generic_greeting": ("Cher client,\nBonjour.", "Cher Sam,\nBonjour."),
}


@pytest.mark.parametrize("rule_id", sorted(FRENCH))
def test_french_wording(rule_id: str) -> None:
    suspicious, ordinary = FRENCH[rule_id]
    assert rule_id in rules(email(suspicious))
    assert rule_id not in rules(email(ordinary))


def test_french_without_accents_and_across_lines() -> None:
    text = "Votre compte a ete\nsuspendu. Veuillez confirmer vos\ninformations : https://a.example.net/x"
    assert "content_urgent_credentials" in rules(email(text))


def test_french_executive_and_callback() -> None:
    assert "content_bec" in rules(
        email(
            "Es-tu disponible ? J'ai besoin de cartes cadeaux pour un client. Cela reste entre nous.",
            From="Dana Martin, PDG <d@freemail.test>",
        )
    )
    assert "content_callback" in rules(
        email(
            "Votre abonnement est renouvelé et vous serez débité de 399 euros. "
            "Pour annuler, appelez-nous au 01 99 00 12 34.",
            From="Facturation <b@freemail.test>",
        )
    )


def test_french_document_that_is_a_web_page() -> None:
    text = "Vous trouverez ci-joint votre facture."
    assert "content_document_web_page" in rules(email(text, attachment=("facture.htm", b"<p>")))
    assert "content_document_web_page" not in rules(email(text, attachment=("facture.pdf", PDF)))


def test_an_ip_address_written_as_one_octal_number() -> None:
    assert "url_ip_host" in rules(link("http://030052000402/x"))
    assert "url_ip_host" not in rules(link("http://030052000402.example.org/x"))


def test_name_uses_a_part_of_the_recipients_domain() -> None:
    assert "sender_claims_recipient_org" in rules(email(From="portal.example.com <a@example.org>"))
    # A person's address in the name is covered by its own rule.
    assert rules(email(From='"it@mail.example.com" <a@example.org>')) == {
        "sender_address_in_display_name"
    }
    assert "sender_claims_recipient_org" not in rules(email(From="notexample.com <a@example.org>"))


def test_sender_domain_that_cannot_exist_on_the_internet() -> None:
    assert "sender_from_invalid" in rules(email(From="Offers <no-reply@qwkjhzx>"))


def test_brand_name_on_a_starter_address_of_microsoft() -> None:
    claim = "Office 365 Team <a@example.onmicrosoft.com>"
    assert "sender_brand_display_name" in rules(email(From=claim))
    assert "sender_brand_display_name" not in rules(email(From="Office 365 <a@microsoft.com>"))


CHARGE = "Your subscription expires today. Immediate action required: call our support team at (202) 555-0143."


def test_support_number_from_somebody_who_claims_a_brand() -> None:
    assert "content_callback" in rules(email(CHARGE, From="QuickBooks <a@example.org>"))
    assert "content_callback" not in rules(email(CHARGE, From="QuickBooks <a@intuit.com>"))
    assert "content_callback" not in rules(email(CHARGE, From="Example Hosting <a@example.org>"))


@pytest.mark.parametrize(
    "text",
    [
        "Your wallet is not verified. Scan the QR code to continue.",
        "Votre portefeuille n'est pas vérifié. Scannez le code pour continuer.",
    ],
)
def test_a_code_to_scan_counts_as_a_way_in(text: str) -> None:
    assert "content_wallet" in rules(email(text))
    assert "content_wallet" not in rules(email("Your wallet is not verified by our shop staff."))


def test_prize_and_fortune_in_other_words() -> None:
    prize = "Take a survey for a chance to win a tool set: https://a.example.net/x"
    assert "content_prize" in rules(email(prize))
    assert "content_prize" not in rules(
        email("There is a chance to see snow today. Photos: https://a.example.net/x")
    )
    fortune = "Your inheritance funds of $12.6m will be released. Reconfirm your full name."
    assert "content_advance_fee" in rules(email(fortune))


def test_an_address_in_the_text_does_not_claim_a_brand() -> None:
    assert "content_brand_claim" not in rules(email(f"Write to ann@gmail.com. {VERIFY}"))
    assert "content_brand_claim" in rules(email(f"Google Support. {VERIFY}"))


def test_real_mailbox_notice_from_a_provider_is_not_high() -> None:
    result = analyze(
        email(
            "Dear Sam, your mailbox is almost full. Free some space within 7 days, or new "
            "messages will be delayed. Help: https://help.example.net/storage",
            From="Example Mail <support@example.org>",
        )
    )
    assert result.risk_class in {RiskClass.LOW, RiskClass.MEDIUM}


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("Bonjour Sam, la réunion est déplacée à jeudi. Merci de prévenir les autres de l'équipe.", "fr"),
        ("Hello Sam, the meeting is on Thursday. Please tell the others in the team.", "en"),
        ("Hallo Sam, das Treffen ist am Donnerstag. Bitte sag den anderen im Team Bescheid.", "other"),
        ("Merci !", None),
    ],
)  # fmt: skip
def test_language(body: str, expected: str | None) -> None:
    assert language(body) == expected


def test_a_brand_owns_its_own_ending() -> None:
    found = rules(email(VERIFY, From="Sam in Microsoft Teams <no-reply@teams.mail.microsoft>"))
    assert not found & {"sender_lookalike_domain", "sender_brand_display_name"}


def test_real_payment_notice_is_not_high() -> None:
    result = analyze(
        email(
            "Dear Sam, we could not process your payment and your account will be suspended. "
            "Please update your payment method at https://www.example.org/billing",
            From="Example Shop <billing@example.org>",
        )
    )
    assert result.risk_class in {RiskClass.LOW, RiskClass.MEDIUM}


@pytest.mark.parametrize(
    "text", ["votre compte " * 9000, "a " * 60_000, "i have access to your " * 5000, "payment " * 15_000,
             "complaints from " * 5000, "attached invoice " * 5000, "scan the " * 8000,
             "wallet not " * 8000, "restrict your " * 6000, "chance to win " * 6000]
)  # fmt: skip
def test_hostile_text_is_fast(text: str) -> None:
    start = time.perf_counter()
    analyze(email(text + "https://a.example.net/x"))
    assert time.perf_counter() - start < 2
