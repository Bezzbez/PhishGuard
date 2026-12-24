"""What each rule means, in words an analyst can use. Weights live in rules.toml."""

from app.engine.models import Category, Frozen

S, A, U, F, C = (
    Category.SENDER,
    Category.AUTHENTICATION,
    Category.URLS,
    Category.ATTACHMENTS,
    Category.CONTENT,
)


class RuleInfo(Frozen):
    category: Category
    group: str
    title: str
    description: str
    action: str
    innocent: tuple[str, ...]


def _rule(
    category: Category, group: str, title: str, description: str, action: str, *innocent: str
) -> RuleInfo:
    return RuleInfo(
        category=category,
        group=group,
        title=title,
        description=description,
        action=action,
        innocent=innocent,
    )


_VERIFY_SENDER = "Contact the claimed sender through a channel you already know."
_NO_CLICK = "Do not open the link. Reach the service through its known address."
_NO_OPEN = "Do not open the attachment. Ask the sender about it through a known channel."
_MAILING = "Newsletters, ticket systems and mailing services do this routinely."

CATALOG: dict[str, RuleInfo] = {
    "sender_reply_to_mismatch": _rule(
        S, "reply", "Replies go to another domain",
        "The Reply-To domain differs from the From domain.",
        "Check that the reply address belongs to the same organization.", _MAILING),
    "sender_reply_to_freemail": _rule(
        S, "reply", "Replies go to a personal mail service",
        "The sender uses an organization's domain, but replies go to a free mail account.",
        _VERIFY_SENDER, "Small organizations sometimes collect replies in a personal mailbox."),
    "sender_return_path_mismatch": _rule(
        S, "return_path", "Bounces go to another domain",
        "The Return-Path domain differs from the From domain. This is weak evidence.",
        "No action needed for this alone.", _MAILING),
    "sender_brand_display_name": _rule(
        S, "brand", "Display name claims a brand",
        "The sender's name claims a well-known brand, but the address does not belong to it.",
        _VERIFY_SENDER, "A reseller or partner may name the brand in its sender name."),
    "sender_claims_recipient_org": _rule(
        S, "brand", "Pretends to come from the recipient's organization",
        "The sender's name uses the recipient's own domain, but the address is somewhere else.",
        "Ask the real IT team or the named department.",
        "An outside service may send notices on behalf of the organization."),
    "sender_address_in_display_name": _rule(
        S, "display_address", "Display name shows a different address",
        "The sender's name contains an email address that is not the real one.",
        "Compare the real address with the one shown.",
        "Mailing lists and shared mailboxes sometimes rewrite the sender this way."),
    "sender_lookalike_domain": _rule(
        S, "brand", "Sender domain resembles a brand",
        "The sender's domain imitates or contains a brand it does not belong to.",
        _VERIFY_SENDER, "The brand may own this domain without it being in PhishGuard's list.",
        "An unrelated organization can have a similar name."),
    "sender_from_invalid": _rule(
        S, "from", "Sender address is missing or ambiguous",
        "The email does not have exactly one From address that can exist on the internet.",
        "Check the original message in the mail system.",
        "Broken software and old exports can damage this header.",
        "Devices inside an organization sometimes use a short name without a domain."),
    "sender_starter_address": _rule(
        S, "starter", "Sender uses a starter address of Microsoft 365",
        "Every new customer gets an address under onmicrosoft.com. Criminals open such accounts "
        "because they need no domain of their own.",
        _VERIFY_SENDER, "Small organizations sometimes never set up their own domain."),
    "sender_message_id_anomaly": _rule(
        S, "trace", "Unusual Message-ID",
        "The Message-ID is missing or malformed.",
        "No action needed for this alone.", "Scripts and older mail software often omit it."),
    "sender_date_anomaly": _rule(
        S, "trace", "Unusual date",
        "The Date is missing, unreadable or far from the time the email was received.",
        "No action needed for this alone.", "The sender's clock may be wrong.",
        "The email may have waited in a queue."),
    "sender_received_anomaly": _rule(
        S, "trace", "Delivery times out of order",
        "A later delivery step has an earlier time than the step before it.",
        "Compare the Received headers with your mail server's logs.",
        "One of the mail servers may have a wrong clock."),
    "auth_dkim_fail": _rule(
        A, "authentication", "A DKIM signature does not match",
        "The signature was checked with the public key of its domain and does not match.",
        "Ask for the original file, or check whether the email was forwarded or modified.",
        "Forwarding and mailing lists change emails, and domains replace their keys over time."),
    "auth_reported_dmarc_fail": _rule(
        A, "authentication", "DMARC failure reported",
        "Your trusted server reported that the email failed DMARC for the From domain.",
        _VERIFY_SENDER, "Forwarding and mailing lists can break authentication."),
    "auth_reported_spf_fail": _rule(
        A, "authentication", "SPF failure reported",
        "Your trusted server reported that the sending server was not authorized.",
        "Check whether the email was forwarded.", "Forwarding usually breaks SPF."),
    "auth_reported_dkim_fail": _rule(
        A, "authentication", "DKIM failure reported",
        "Your trusted server reported that a DKIM signature did not match.",
        "Check whether the email was forwarded or modified.",
        "Mailing lists and footers change the message and break signatures."),
    "url_text_mismatch": _rule(
        U, "link_disguise", "Link text shows a different site",
        "The link displays one domain but leads to another.",
        _NO_CLICK, "Click tracking in newsletters sends links through another domain."),
    "url_ip_host": _rule(
        U, "url_ip", "Link to a bare IP address",
        "The link uses an IP address instead of a domain name.",
        _NO_CLICK, "Internal tools and network devices are sometimes linked this way."),
    "url_shortener": _rule(
        U, "url_shortener", "Shortened link",
        "A link shortener hides the real destination.",
        "Do not open the link. Ask the sender for the full address.",
        "Shorteners are common in marketing and social media."),
    "url_userinfo": _rule(
        U, "link_disguise", "Link hides its host behind an @ sign",
        "Everything before the @ is ignored by the browser. The real host comes after it.",
        _NO_CLICK, "Some FTP and internal links include a username."),
    "url_mixed_script": _rule(
        U, "url_brand", "Link mixes alphabets",
        "The host mixes Latin letters with similar-looking ones from another alphabet.",
        _NO_CLICK, "Rarely, a real name combines two alphabets."),
    "url_punycode": _rule(
        U, "url_brand", "Internationalized domain",
        "The host uses characters outside ASCII, which can imitate other letters.",
        "Read the decoded host name carefully.", "Many languages need these characters."),
    "url_lookalike_domain": _rule(
        U, "url_brand", "Link domain resembles a brand",
        "The link's domain imitates the spelling of a well-known brand.",
        _NO_CLICK, "An unrelated organization can have a similar name."),
    "url_brand_in_host": _rule(
        U, "url_brand", "Brand name in an unrelated host",
        "The link's host names a brand, but the domain does not belong to it.",
        _NO_CLICK, "Partners, fan sites and support tools may name the brand.",
        "The brand may own this domain without it being in PhishGuard's list."),
    "url_unusual_scheme": _rule(
        U, "url_scheme", "Unusual link type",
        "The link does not use HTTP or HTTPS. It could run code or open a file.",
        "Do not open the link.", "Old websites still offer FTP downloads.",
        "Broken web pages sometimes leave script links behind."),
    "url_heavy_encoding": _rule(
        U, "url_encoding", "Needlessly encoded link",
        "Ordinary letters or digits in the link are encoded, which hides its meaning.",
        _NO_CLICK, "Some tracking systems encode everything."),
    "url_recipient_fragment": _rule(
        U, "url_recipient", "Link is prepared for this recipient",
        "The recipient's address follows a # in the link. Fake sign-in pages use this to fill in "
        "the victim's address, and it never reaches the web server's logs.",
        _NO_CLICK, "A few web applications pass an address this way."),
    "url_recipient_in_link": _rule(
        U, "url_recipient", "Link contains the recipient's address",
        "Opening the link would confirm that the address is in use.",
        "Do not open the link if the sender is unknown.",
        "Unsubscribe and preference links often contain the address."),
    "url_free_hosting": _rule(
        U, "url_hosting", "Page on a public hosting service",
        "Anyone can publish on this host, so its name says nothing about who made the page.",
        "Judge the page by its author, not by the hosting company.",
        "Many real projects and forms use these services."),
    "url_site_internals": _rule(
        U, "url_hosting", "Link into a website's internal folder",
        "The link points into a system folder of a website. Phishing pages are often hidden in "
        "such folders after a site is hacked.",
        _NO_CLICK, "Images and downloads sometimes live in these folders."),
    "url_open_redirect": _rule(
        U, "url_redirect", "Link carries another address",
        "The link contains a second address on another domain and may redirect to it.",
        "Check the redirect target, not only the first domain.",
        "Click tracking and sign-in pages work this way."),
    "attachment_double_extension": _rule(
        F, "attachment_program", "Double file extension",
        "The name pretends to be a document, but the real extension is different.",
        _NO_OPEN, "Files are occasionally renamed by mistake."),
    "attachment_type_mismatch": _rule(
        F, "attachment_type", "File is not what its name says",
        "The first bytes of the file do not match its extension.",
        _NO_OPEN, "Some programs save files with the wrong extension."),
    "attachment_rtl_override": _rule(
        F, "attachment_program", "Filename reverses its own text",
        "Hidden direction characters make the filename display a false extension.",
        _NO_OPEN, "Names in right-to-left languages can contain such characters."),
    "attachment_executable": _rule(
        F, "attachment_program", "Program or script attached",
        "Opening this file could run code.",
        _NO_OPEN, "Developers and administrators sometimes send scripts."),
    "attachment_disk_image": _rule(
        F, "attachment_program", "Disk image attached",
        "Disk images can hide programs and avoid download warnings.",
        _NO_OPEN, "Software is sometimes distributed as a disk image."),
    "attachment_macro_office": _rule(
        F, "attachment_macro", "Office file that can contain macros",
        "This Office format can run macros. PhishGuard did not open it to check.",
        "Do not enable macros. Confirm the file with the sender.",
        "Many organizations still use macros and older Office formats."),
    "attachment_html": _rule(
        F, "attachment_html", "Web page attached",
        "An attached web page can show a fake sign-in form without any visible link.",
        _NO_OPEN, "Some secure mail and reporting systems send HTML files."),
    "attachment_archive": _rule(
        F, "attachment_archive", "Archive attached",
        "The archive was not unpacked, so its contents are unknown.",
        "Confirm the archive with the sender before opening it.",
        "Archives are a normal way to send several files."),
    "content_urgent_credentials": _rule(
        C, "credentials", "Pressure to confirm an account",
        "The email combines urgency with a request to sign in or confirm account details.",
        _NO_CLICK, "Real services send security alerts and expiry reminders."),
    "content_credential_link": _rule(
        C, "credentials", "Request to sign in or confirm details",
        "The email asks for an account action and offers a link, form or file.",
        "Reach the service through its known address.", "Real services send such messages."),
    "content_document_lure": _rule(
        C, "credentials", "Invitation to open a document",
        "The email offers a document, voicemail or invoice through a link to another domain.",
        "Ask the sender about the document through a known channel.",
        "File-sharing and signing services send such messages."),
    "content_document_web_page": _rule(
        C, "credentials", "Document that is really a web page",
        "The email announces a document, but the attached file is a web page.",
        _NO_OPEN, "Secure mail systems and some banks send documents this way."),
    "content_urgent_lure": _rule(
        C, "credentials", "Pressure to solve a problem",
        "The email hurries the reader to solve a problem that is only described in the email.",
        _NO_CLICK, "Real companies also set deadlines for unpaid invoices and full mailboxes."),
    "content_complaint": _rule(
        C, "lure", "Threatens action because of a complaint",
        "The email reports complaints and says that an account or page may be restricted.",
        "Sign in to the platform through its known address and look for the complaint there.",
        "Booking and sales platforms do forward complaints."),
    "content_payment_problem": _rule(
        C, "lure", "Says a payment failed",
        "The email reports a payment problem and offers a link, form or file to solve it.",
        "Check the payment in the service itself, not through this email.",
        "Real companies report failed payments and unpaid invoices."),
    "content_mailbox_problem": _rule(
        C, "lure", "Says the mailbox has a problem",
        "The email says that the mailbox is full or that messages are held back, and offers a way "
        "to act.",
        "Ask your IT team. Do not sign in through this email.",
        "Mail systems do send storage and quarantine notices."),
    "content_parcel": _rule(
        C, "lure", "Tells a delivery story",
        "The email says that a delivery is blocked or needs a fee or confirmation.",
        "Check the parcel on the carrier's own website with your tracking number.",
        "Shops and carriers send real delivery problems."),
    "content_wallet": _rule(
        C, "lure", "Asks for action on a crypto wallet",
        "The email asks to verify, connect or restore a crypto wallet, or offers coins.",
        "Never enter a recovery phrase. Open the wallet app directly.",
        "Wallet companies send product news and security advice."),
    "content_prize": _rule(
        C, "lure", "Promises a prize or reward",
        "The email says that the reader was selected or can claim a gift.",
        "Do not enter personal or card details to receive a prize.",
        "Loyalty programs and surveys offer real rewards."),
    "content_advance_fee": _rule(
        C, "lure", "Promises a fortune from a stranger",
        "The email combines an inheritance, donation or similar story with a large sum and a "
        "request to get in touch.",
        "Do not reply and do not send money or documents.",
        "Notaries, charities and news articles use some of the same words."),
    "content_extortion": _rule(
        C, "extortion", "Threatens the reader",
        "The writer claims to have hacked the reader's device or account and mentions a payment, "
        "camera or contacts.",
        "Do not pay and do not reply. Report it. These claims are nearly always invented.",
        "Security articles quote such messages."),
    "content_mixed_script": _rule(
        C, "obfuscation", "Look-alike letters inside words",
        "Some words mix Latin letters with similar ones from another alphabet, "
        "which hides them from filters.",
        "Treat the email as deliberately disguised.",
        "Scientific texts can combine Greek and Latin letters."),
    "content_payment_change": _rule(
        C, "payment", "Change of payment details",
        "The email announces new bank details in connection with a payment.",
        "Confirm by calling a number you already have. Do not use one from this email.",
        "Suppliers do change banks, but a call should confirm it."),
    "content_brand_claim": _rule(
        C, "brand", "Speaks for a brand from an unrelated address",
        "The email names a brand and asks for an account action, "
        "but the sender's domain does not belong to that brand.",
        _VERIFY_SENDER, "A partner or administrator may write about a brand's service."),
    "content_generic_greeting": _rule(
        C, "greeting", "Generic greeting",
        "The email does not address the recipient by name. This is weak evidence.",
        "No action needed for this alone.", "Bulk notices often use a generic greeting."),
    "content_hidden_text": _rule(
        C, "hidden", "Hidden text",
        "The email contains a long passage that readers cannot see.",
        "Read the hidden text for signs of filter evasion.",
        "Newsletters hide preview text and mobile layouts."),
    "content_form": _rule(
        C, "form", "Form inside the email",
        "The email contains a form that sends what is typed to a website.",
        "Do not fill in the form.", "Some surveys and newsletters embed a form."),
    "content_password_form": _rule(
        C, "form", "Password field inside the email",
        "The email itself asks for a password. Real services do not do this.",
        "Do not fill in the form. Change the password if someone already did.",
        "Very old services sometimes embedded a login box."),
    "content_image_only": _rule(
        C, "image_only", "Almost no text, only images",
        "The message is in images, which PhishGuard does not read.",
        "Look at the original in a safe viewer.", "Some marketing emails are a single image."),
    "content_callback": _rule(
        C, "callback", "Unexpected charge with a number to call",
        "The email reports a charge and asks the reader to call a number, "
        "and it comes from a personal address or from somebody who only claims to be the company.",
        "Do not call the number. Check the charge with the company or bank directly.",
        "A very small business may send receipts from a personal address."),
    "content_bec": _rule(
        C, "payment", "Possible impersonation of an executive",
        "A short request for money or gift cards that uses a personal mail service.",
        "Confirm the request in person or by calling a known number.",
        "An executive may write from a personal account."),
}  # fmt: skip
