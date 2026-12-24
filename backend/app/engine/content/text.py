"""Phrase patterns and small text helpers. Every pattern must run in linear time."""

import re
import unicodedata

from app.engine.config import Brand
from app.engine.content import french
from app.engine.domains import fold_foreign_letters, has_mixed_script


def _any(*phrases: str) -> re.Pattern[str]:
    return re.compile((r"\b(?:" + "|".join(phrases) + r")\b").replace(" ", r"\s"), re.IGNORECASE)


URGENCY = _any(
    r"(?:will be|has been|have been|was|were|is|are) (?:\w{1,20} ){0,2}(?:suspended|locked|limited|disabled"
    r"|deactivated|terminated|blocked|restricted|stopped|cancelled|canceled|blacklisted|quarantined)",
    r"action (?:is )?required", r"temporary hold", r"(?:avoid|prevent) (?:\w{1,20} ){0,2}(?:termination|delay|loss|closure)",
    r"(?:pending|undelivered|blocked|incoming) (?:\w{1,20} ){0,2}(?:messages|e-?mails|mails)",
    r"for security reasons",
    r"(?:terminate|deactivat(?:e|ing)|clos(?:e|ing)|delet(?:e|ing)) (?:your|all old|every old|inactive) (?:\S{1,30} ){0,2}(?:accounts?|mailbox(?:es)?|versions?|e-?mail)",
    r"urgent(?:ly)?", r"immediately", r"immediate action", r"act now", r"as soon as possible",
    r"within (?:the next )?(?:\d{1,3}|twenty[- ]four|forty[- ]eight) ?(?:hours?|hrs?|days?|minutes?)",
    r"(?:will|has|have) (?:be|been) (?:suspended|locked|limited|disabled|deactivated|terminated"
    r"|closed|blocked|restricted|deleted)",
    r"(?:is|was) (?:suspended|locked|limited|restricted|on hold)",
    r"expires? (?:today|soon|tomorrow|in \d)", r"(?:final|last) (?:notice|warning|reminder)",
    r"avoid (?:\w{1,20} ){0,2}(?:suspension|termination|interruptions?|closure|losing)", r"failure to",
    r"unusual (?:activity|sign[- ]?in|log[- ]?in)", r"suspicious (?:activity|sign[- ]?in|log[- ]?in)",
    r"unauthori[sz]ed (?:access|activity|transaction|login)",
    *french.URGENCY,
)  # fmt: skip
CREDENTIALS = _any(
    r"(?:keep|use) (?:my |your |the )?(?:same |current )+password",
    r"password (?:\S{1,60} ){0,4}(?:will expire|expires|expired|to expire)",
    r"(?:account|profile|mailbox|e-?mail) (?:\S{1,30} ){0,3}(?:needs? verification|(?:needs? to|must) be (?:verified|updated|validated|confirmed))",
    r"(?:verify|validate|upgrade|confirm|reconfirm|update|re-?activate) (?:e-?mail|mailbox|account|webmail|ownership)",
    r"(?:confirm|reconfirm|verify) (?:\S{1,40} ){0,3}ownership",
    r"(?:release|retrieve|recover|unblock|restore|deliver) (?:\w{1,20} ){0,3}(?:messages?|e-?mails?|mails?)",
    r"(?:verify|confirm|validate|update|re-?activate|restore|unlock|secure|review|re-?confirm)"
    r" (?:your|the|my) (?:[\w-]{1,20} ){0,2}(?:account|identity|password|information|details"
    r"|billing|payment (?:details|method|information)|mailbox|e-?mail|credentials|profile|records)",
    r"(?:enter|provide|submit) your (?:[\w-]{1,20} ){0,2}(?:password|credentials|pin|details)",
    r"(?:log|sign)[- ]?in (?:to|below|here|now|using|with)", r"keep (?:the )?(?:same|current) password",
    r"password (?:will expire|has expired|expires|expiration|expiry)", r"account verification",
    r"verification (?:required|process)", r"social security number", r"card number",
    *french.CREDENTIALS,
)  # fmt: skip
DOCUMENT_SENT = _any(
    r"(?:shared|sent|received|signed|have) (?:\S{1,40} ){0,6}(?:document|documents|file|files|invoice|voice ?mail|voice message|fax)",
    r"new (?:\w{1,20} ){0,2}(?:document|voice ?mail|voice message|fax|shared file)",
    *french.DOCUMENT_SENT,
)
DOCUMENT_ATTACHED = _any(
    r"attached (?:\S{1,30} ){0,4}(?:documents?|files?|invoices?|statement|remittance|receipt|payment|contract)",
    r"(?:documents?|files?|invoices?|statement|remittance|receipt|contract) (?:\S{1,30} ){0,3}attached",
    *french.DOCUMENT_ATTACHED,
)  # fmt: skip
SCAN_CODE = _any(
    r"scan(?:ning)? (?:\S{1,20} ){0,3}(?:qr|barcode)", r"qr[- ]?code (?:\S{1,20} ){0,4}(?:camera|phone|mobile)",
    *french.SCAN_CODE,
)  # fmt: skip
DOCUMENT_OPEN = _any(
    r"(?:view|show|review|open|access|download|see|listen to|play) (?:\w{1,20} ){0,3}(?:document|documents|file|files|folder|invoice"
    r"|voice ?mail|message|fax|pdf)",
    *french.DOCUMENT_OPEN,
)
BANK_CHANGE = _any(
    r"(?:new|updated|changed|different|revised) (?:bank(?:ing)?|wire|remittance)"
    r" (?:account|details|information|instructions|coordinates)",
    # "Your new account details" is an ordinary welcome. "Our new account details" moves money.
    r"(?:our|my|use the|to the|use this|to this) (?:new|updated|changed|different|revised)"
    r" (?:account|payment) (?:details|information|instructions)",
    r"(?:bank(?:ing)?|remittance|wire|our account|our payment|my account)"
    r" (?:details|information|instructions|account) (?:has|have) (?:been )?(?:changed|updated)",
    r"chang(?:e|ed|ing) (?:of |our |my |the )?(?:bank(?:ing)?|direct deposit|payroll)"
    r"(?: (?:account|details|information))?",
    r"update (?:my|our) (?:direct deposit|bank(?:ing)?|payroll)(?: (?:account|details|information))?",
    *french.BANK_CHANGE,
)  # fmt: skip
PAYMENT = _any(
    r"invoices?", r"payments?", r"wire(?: transfer)?", r"remittance", r"transfer", r"salary",
    r"payroll", r"paid", r"direct deposit",
    *french.PAYMENT,
)  # fmt: skip
GIFT_CARD = _any(
    r"(?:gift|itunes|google play|steam|amazon) ?cards?",
    r"e-?gift cards?",
    *french.GIFT_CARD,
)
REQUEST = _any(
    r"are you (?:available|at your desk|in the office|free|around)", r"i need you to", r"need a favou?r",
    r"can you (?:help|handle|process|make|purchase|buy|get)", r"kindly", r"let me know (?:if|when) you",
    r"quick (?:task|favou?r|request)", r"(?:please )?(?:process|arrange|send|purchase|buy)",
    *french.REQUEST,
)  # fmt: skip
SECRECY = _any(
    r"confidential(?:ly)?", r"keep this between us", r"discreet(?:ly)?", r"in a meeting",
    r"can(?:no|')t (?:talk|call|take calls)", r"do not (?:discuss|tell|mention)", r"don't (?:tell|mention)",
    r"surprise",
    *french.SECRECY,
)  # fmt: skip
EXECUTIVE = _any(
    r"ceo", r"cfo", r"coo", r"chief \w{1,20} officer", r"(?:vice )?president", r"managing director",
    r"executive director", r"chair(?:man|woman|person)",
    *french.EXECUTIVE,
)  # fmt: skip
CALLBACK = _any(
    r"invoice", r"subscription", r"renew(?:al|ed)", r"auto-?renew(?:al|ed)?", r"order (?:number|id|confirmation)",
    r"charged", r"debited", r"purchase", r"transaction",
    *french.CALLBACK,
)  # fmt: skip
CALL_US = _any(
    r"call (?:us|our|the|now|immediately|on|at|\+?\d|\(|toll)", r"contact (?:us|our) (?:\w{1,20} ){0,3}(?:at|on)",
    r"toll[- ]?free", r"(?:help ?desk|help ?line|customer (?:care|service|support)|support) ?(?:number|team at|:|at)",
    *french.CALL_US,
)  # fmt: skip
CANCEL = _any(
    r"cancel(?:lation)?", r"refunds?", r"dispute", r"if you (?:did not|didn't|do not|don't)", r"not (?:you|authori[sz]ed)",
    *french.CANCEL,
)  # fmt: skip
ADDRESS = re.compile(r"[\w.+-]{1,64}@[\w.-]{1,255}")
GREETING = re.compile(
    r"(?im)^\W{0,5}(?:(?:dear|hello|hi|attention|attn|greetings)[ ,:]{1,3}"
    r"(?:valued |esteemed |our )?(?:customer|user|client|member|account ?holder|sir ?(?:/|or) ?madam"
    r"|sir|beneficiary|e-?mail user|webmail user|subscriber|friend|cardholder)"
    rf"|{french.GREETING})\b"
)
PHONE = re.compile(
    r"(?<![\w.-])(?:\+?1?[ .-]?\(?[2-9]\d{2}\)?[ .-]{1,3}\d{3}[ .-]{1,3}\d{4}"
    rf"|{french.PHONE})(?![\w-])"
)

_ENGLISH = frozenset(
    [
        "the",
        "and",
        "to",
        "of",
        "a",
        "in",
        "is",
        "you",
        "that",
        "it",
        "for",
        "on",
        "with",
        "your",
        "are",
        "this",
        "be",
        "have",
        "we",
        "will",
        "from",
        "or",
        "by",
        "not",
        "please",
        "if",
        "our",
        "as",
        "at",
        "can",
    ]
)


def match_around(pattern: re.Pattern[str], text: str, margin: int = 40) -> str:
    """The first match with a little context, or an empty string."""
    found = pattern.search(text)
    if not found:
        return ""
    start, end = max(0, found.start() - margin), min(len(text), found.end() + margin)
    return ("…" if start else "") + text[start:end] + ("…" if end < len(text) else "")


def brands_named(text: str, brands: tuple[Brand, ...]) -> list[Brand]:
    """Brands whose name appears as whole words."""
    folded = " ".join(
        re.findall(
            r"[^\W_]+", fold_foreign_letters(unicodedata.normalize("NFKC", text[:5000])).lower()
        )
    )
    padded = f" {folded} "
    return [b for b in brands if any(f" {name} " in padded for name in b.names)]


def mixed_script_words(text: str) -> list[str]:
    """Words that hide Cyrillic or Greek letters among Latin ones."""
    if text.isascii():
        return []
    found = (
        w for w in re.findall(r"[^\W\d_]{4,40}", text) if not w.isascii() and has_mixed_script(w)
    )
    return list(dict.fromkeys(found))[:10]


def language(text: str) -> str | None:
    """Return "en", "fr" or "other". None when there is too little text to tell."""
    words = re.findall(r"[^\W\d_]+", text[:20_000].lower())
    if len(words) < 12:
        return None
    english = sum(w in _ENGLISH for w in words) / len(words)
    french_share = sum(w in french.WORDS for w in words) / len(words)
    if max(english, french_share) < 0.12:
        return "other"
    return "en" if english >= french_share else "fr"
