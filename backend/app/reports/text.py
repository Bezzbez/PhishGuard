"""Makes hostile text safe to read in any format: nothing hidden, nothing live, nothing endless."""

import ipaddress
import re
import unicodedata
from itertools import groupby

from publicsuffixlist import PublicSuffixList

from app.engine.defang import defang_host, defang_text

LINE_CHARS = 500
BLOCK_CHARS = 12_000

# Control, format, broken, private and unassigned characters, and line separators.
_UNSEEN = {"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"}
# These have other categories, but draw nothing either.
_BLANK = re.compile(
    "[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2800\u3164\ufe00-\ufe0f\uffa0\U000e0100-\U000e01ef]"
)
# More marks than this on one letter can cover the lines around it.
_MARKS_ON_A_LETTER = 2
_SPACES = re.compile(" {5,}")
_GAPS = re.compile(r"[ \t\r\n]+")
_SCHEME = re.compile(r"(?i)\b(?!hxxps?:|fxp:)([a-z][a-z0-9+.-]{0,30}):(?=//)")
# Not the part of an address before the @, where dots are harmless, and not what follows a `[.]`.
_HOST = re.compile(r"(?<![\w-])(?<!\[\.\])(?>[\w-]+(?:\.[\w-]+)+)(?!@)")
_SUFFIXES = PublicSuffixList(accept_unknown=False)
# Reserved names are missing from that list.
_RESERVED = {"test", "example", "invalid", "local", "localhost", "onion"}


def code(char: str, count: int = 1) -> str:
    return f"[U+{ord(char):04X}]" if count == 1 else f"[U+{ord(char):04X}×{count}]"  # noqa: RUF001


def reveal(text: str) -> str:
    """Show invisible and direction-changing characters as codes such as [U+202E]."""
    if text.isascii() and text.isprintable():
        return text
    out: list[str] = []
    marks = _MARKS_ON_A_LETTER  # A mark at the start would sit on whatever comes before.
    for char, run in groupby(text):
        count = sum(1 for _ in run)
        category = unicodedata.category(char)
        if char != "\n" and (category in _UNSEEN or _BLANK.match(char)):
            out.append(code(char, count))
        elif category in {"Mn", "Me"}:
            kept = min(count, _MARKS_ON_A_LETTER - marks)
            out.append(char * kept)
            if count > kept:
                out.append(code(char, count - kept))
            marks += kept
        else:
            out.append(char * count)
            marks = _MARKS_ON_A_LETTER if char == "\n" else 0
    return "".join(out)


def _bare_host(match: re.Match[str]) -> str:
    host = match[0]
    try:
        ipaddress.IPv4Address(host)
    except ValueError:
        after_at = match.string[match.start() - 1 : match.start()] == "@"
        known = after_at or host.lower().rpartition(".")[2] in _RESERVED
        if not known and _SUFFIXES.publicsuffix(host.lower()) is None:
            return host
    return defang_host(host)


def _inert(text: str) -> str:
    """No program may turn a part of this text into a link."""
    return _SCHEME.sub(r"\1[:]", defang_text(text))


def _cut(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return f"{text[:limit]} [… {len(text) - limit:,} more characters]"


def _one_line(text: str) -> str:
    flat = _GAPS.sub(lambda m: m[0] if set(m[0]) == {" "} else " ", text)
    # Long gaps push the end of a name out of sight.
    return _SPACES.sub(lambda m: code(" ", len(m[0])), reveal(flat))


def line(text: str) -> str:
    return _cut(_HOST.sub(_bare_host, _inert(_one_line(text))), LINE_CHARS)


def file_name(text: str) -> str:
    """Like `line`, but `invoice.com` stays as it is: here it is a program, not a website."""
    return _cut(_inert(_one_line(text)), LINE_CHARS)


def block(text: str) -> str:
    """Text written by a person, with its line breaks."""
    text = reveal(re.sub(r"\r\n?", "\n", text).replace("\t", "    "))
    text = re.sub(r"\n(?:[ ]*\n){2,}", "\n\n", text)
    return _cut(_HOST.sub(_bare_host, _inert(text)), BLOCK_CHARS)
