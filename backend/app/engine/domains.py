"""Domain helpers. Everything here works on strings: nothing is ever resolved."""

import contextlib
import ipaddress
import re
import unicodedata
from functools import lru_cache

from publicsuffixlist import PublicSuffixList

from app.engine.config import Brand

# The list bundled with the pinned package. It never updates itself at runtime.
# Private suffixes stay on, so customers of a hosting service are told apart.
_PSL = PublicSuffixList()
# Only endings run by registries, such as `co.uk`, without those of hosting services.
_REGISTRIES = PublicSuffixList(only_icann=True)

# Characters that look like ASCII letters. Deliberately short: only close matches.
_CONFUSABLES = str.maketrans(
    {
        "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "х": "x", "у": "y", "і": "i",  # noqa: RUF001
        "ѕ": "s", "ј": "j", "ԁ": "d", "ո": "n", "м": "m", "т": "t", "к": "k", "в": "b",  # noqa: RUF001
        "н": "h", "ԛ": "q", "ԝ": "w", "ɡ": "g", "ı": "i", "ɑ": "a",  # noqa: RUF001
        "α": "a", "ο": "o", "ρ": "p", "ν": "v", "ι": "i", "κ": "k", "τ": "t", "υ": "u",  # noqa: RUF001
        "0": "o", "1": "l", "3": "e", "5": "s", "4": "a", "7": "t", "|": "l",
    }
)  # fmt: skip


def is_ip(host: str) -> bool:
    """True for IP literals, including the decimal, octal and hex forms browsers accept."""
    bare = host.strip("[]")
    try:
        ipaddress.ip_address(bare)
    except ValueError:
        parts = bare.split(".")
        return len(parts) <= 4 and all(
            re.fullmatch(r"0x[0-9a-f]{1,8}|0[0-7]{1,12}|[0-9]{1,10}", p) is not None for p in parts
        )
    return True


@lru_cache(maxsize=4096)
def registered_domain(host: str) -> str:
    """The registrable part of a host, or the host itself when there is none."""
    host = host.lower().rstrip(".")
    if not host or is_ip(host):
        return host
    try:
        return _PSL.privatesuffix(host) or host
    except ValueError, UnicodeError:
        return host


def to_unicode(host: str) -> str:
    """Decode punycode labels, for display and comparison."""
    labels = []
    for label in host.split("."):
        if label.startswith("xn--"):
            with contextlib.suppress(UnicodeError, ValueError, OverflowError):
                decoded = label[4:].encode("ascii").decode("punycode")
                # A plain result is invalid: `xn--bank-` must not be shown as the real `bank`.
                label = label if decoded.isascii() else decoded
        labels.append(label)
    return ".".join(labels)


def has_mixed_script(host: str) -> bool:
    """True when one label mixes Latin letters with Cyrillic or Greek ones."""
    for label in to_unicode(host).split("."):
        scripts = {unicodedata.name(ch, "UNKNOWN").split(" ")[0] for ch in label if ch.isalpha()}
        if "LATIN" in scripts and scripts & {"CYRILLIC", "GREEK", "ARMENIAN"}:
            return True
    return False


def within(host: str, parents: frozenset[str]) -> str:
    """The listed parent this host equals or sits below, or an empty string."""
    labels = host.split(".")
    for i in range(max(0, len(labels) - 6), len(labels)):
        if (candidate := ".".join(labels[i:])) in parents:
            return candidate
    return ""


def skeleton(label: str) -> str:
    """Reduce a label to the ASCII shape a reader would see."""
    folded = "".join(
        c
        for c in unicodedata.normalize("NFKD", to_unicode(label.lower()))
        if not unicodedata.combining(c)
    )
    return folded.translate(_CONFUSABLES).replace("rn", "m").replace("vv", "w")


def fold_foreign_letters(text: str) -> str:
    """Replace look-alike letters from other alphabets, leaving ASCII as it is."""
    return "".join(c if c.isascii() else c.translate(_CONFUSABLES) for c in text)


def one_edit_apart(a: str, b: str) -> bool:
    """One insertion, deletion, substitution or swap of neighbours."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        if len(diff) == 1:
            return True
        return (
            len(diff) == 2
            and diff[1] == diff[0] + 1
            and a[diff[0]] == b[diff[1]]
            and a[diff[1]] == b[diff[0]]
        )
    if len(a) > len(b):
        a, b = b, a
    return any(b[:i] + b[i + 1 :] == a for i in range(len(b)))


def is_starter_address(domain: str) -> bool:
    """True for the address every new Microsoft 365 customer gets. Anybody can open one."""
    return domain == "onmicrosoft.com" or domain.endswith(".onmicrosoft.com")


def belongs_to(brand: Brand, domain: str) -> bool:
    """True when a registered domain is the brand's own, including country versions."""
    if domain in brand.domains:
        return True
    # Only the brand itself can register names under an ending such as .microsoft.
    if domain.rpartition(".")[2] == brand.label:
        return True
    label, _, suffix = domain.partition(".")
    return (
        label == brand.label
        and len(suffix.rsplit(".", 1)[-1]) == 2
        # Anybody can get `paypal.github.io`.
        and _REGISTRIES.publicsuffix(domain) == suffix
    )


def lookalike_of(domain: str, brands: tuple[Brand, ...]) -> Brand | None:
    """The brand whose name this registered domain imitates by spelling, if any."""
    if is_ip(domain) or any(belongs_to(b, domain) for b in brands):
        return None
    label = domain.partition(".")[0]
    shape = skeleton(label)
    for brand in brands:
        if label != brand.label and shape == skeleton(brand.label):
            return brand
        # Short names are one letter away from too many ordinary words.
        if len(brand.label) >= 7 and one_edit_apart(label, brand.label):
            return brand
    return None


def brand_in_host(host: str, brands: tuple[Brand, ...]) -> Brand | None:
    """A brand named somewhere in a host the brand does not own, if any."""
    domain = registered_domain(host)
    if is_ip(domain) or any(belongs_to(b, domain) for b in brands):
        return None
    tokens = {t for t in re.split(r"[.\-_]", to_unicode(host.lower())) if t}
    for brand in brands:
        if brand.label in tokens:
            return brand
        if len(brand.label) >= 6 and any(brand.label in t for t in tokens):
            return brand
    return None
