"""Makes URLs inert before they leave the engine."""

import re

_SCHEME = re.compile(r"(?i)(h)(tt)(ps?)(?=:)|(f)(t)(p)(?=:)")
_SCRIPT = re.compile(r"(?i)\b(javascript|vbscript|data|file):")
# These can reorder text on screen, so they never reach the interface.
_BIDI = re.compile("[\u202a-\u202e\u2066-\u2069]")
_IN_TEXT = re.compile(r"(?i)(?:h(?:tt|xx)ps?|f(?:t|x)p)://[^\s<>\"]+|\bwww\.[^\s<>\"]+")


def defang_host(host: str) -> str:
    return _BIDI.sub("\ufffd", host).replace("[.]", ".").replace(".", "[.]")


def defang_url(url: str) -> str:
    """`https://a.example.com/x` becomes `hxxps://a[.]example[.]com/x`."""
    url = _SCHEME.sub(
        lambda m: f"{m[1]}xx{m[3]}" if m[1] else f"{m[4]}x{m[6]}",
        url,
    )
    url = _SCRIPT.sub(lambda m: f"{m[1]}[:]", url)
    # Dots after the host are harmless, but a nested URL is not, so replace them all.
    return defang_host(url)


def defang_text(text: str) -> str:
    """Defang every URL inside free text and show direction characters as a mark."""
    return _IN_TEXT.sub(lambda m: defang_url(m[0]), _BIDI.sub("\ufffd", text))


def excerpt(text: str, limit: int = 200) -> str:
    """A short, single-line, defanged piece of evidence."""
    flat = " ".join(text.split())
    if len(flat) > limit:
        flat = flat[: limit - 1] + "…"
    return defang_text(flat)
