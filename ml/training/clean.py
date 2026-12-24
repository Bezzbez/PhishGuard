"""Turns an email into plain words for the model.

Everything that tells *where* an email was collected is removed, so that the model has to learn from
the wording: headers, addresses, links, numbers, dates, signatures, quoted replies, mailing-list
footers and names from the collections. Links, senders and files are judged by the rules.
"""

import re
import unicodedata

from app.engine.domains import fold_foreign_letters

# Raise this with every change here: a model only works with the version it was trained on.
CLEAN_VERSION = 1
MIN_WORDS = 15
MAX_CHARS = 20_000

_SIGNATURE = re.compile(r"(?m)^-- ?$")
_DROPPED_LINE = re.compile(
    r"(?i)^\s*(?:>|\||(?:from|to|cc|bcc|sent|date|subject|reply-to)\s*:|on .{5,120} wrote:)"
    r"|mailing.?list|unsubscribe|list-info|_{5,}|-{5,}|={5,}|\*{5,}"
)
# Applied to one short token at a time, so that a hostile text cannot make it slow.
_HOST = re.compile(r"[\w-]+(?:\.[\w-]+)*\.[a-z]{2,6}(?![\w.-])", re.IGNORECASE)
_WORD = re.compile(r"[a-z]+(?:'[a-z]+)?")
_DATES = """january february march april may june july august september october november december
jan feb mar apr jun jul aug sep sept oct nov dec monday tuesday wednesday thursday friday saturday
sunday mon tue tues wed thu thur thurs fri sat sun am pm gmt utc est edt cst cdt pst pdt cet cest"""
# Names of the collections, and of the people and places they were collected from.
_COLLECTIONS = """enron ect hou houston corp jose nazario monkey spamassassin razor sourceforge ilug
exmh fork zzzz zzzzteana jm jmason netnoteinc rpm freshrpms phishing pot apache asf http https www
com org net html nbsp"""
_REMOVED = frozenset(f"{_DATES} {_COLLECTIONS}".split())


def _is_address(token: str) -> bool:
    if "@" in token or "://" in token or len(token) > 80:
        return True
    return "." in token and _HOST.match(token.lstrip("(<[\"'*")) is not None


def plain_text(subject: str, body: str) -> str:
    """Readable text in any language, for the pretrained language model."""
    kept = [
        line
        for line in _SIGNATURE.split(body[:MAX_CHARS], maxsplit=1)[0].splitlines()
        if not _DROPPED_LINE.search(line[:2000])
    ]
    words = "\n".join([subject, *kept]).split()
    return " ".join(w for w in words if not _is_address(w))[:6000]


def clean_words(subject: str, body: str) -> list[str]:
    """Lower-case words in their original order."""
    text = _SIGNATURE.split(body[: 5 * MAX_CHARS], maxsplit=1)[0]
    kept = [line for line in text.splitlines() if not _DROPPED_LINE.search(line[:2000])]
    joined = f"{subject}\n" + "\n".join(kept)
    folded = fold_foreign_letters(unicodedata.normalize("NFKC", joined[:MAX_CHARS]))
    tokens = folded.replace("\u2019", "'").split()
    folded = " ".join(t for t in tokens if not _is_address(t)).lower()
    return [w for w in _WORD.findall(folded) if len(w) > 1 and w not in _REMOVED]
