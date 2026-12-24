"""Reads every collection, runs the rules, cleans the text and groups near-duplicates."""

import hashlib
import sys
from collections import Counter
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from zlib import crc32

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "ml" / "evaluation")]

import datasets  # noqa: E402
from clean import MIN_WORDS, clean_words, plain_text  # noqa: E402

from app.engine.analyze import analyze  # noqa: E402
from app.engine.content.text import language  # noqa: E402
from app.engine.parsing.parser import NotAnEmailError, parse_email  # noqa: E402
from app.qr.reader import read_qr_codes  # noqa: E402

PERMUTATIONS, BANDS = 64, 16
SIMILAR = 0.7


@dataclass
class Mail:
    source: str
    phishing: bool
    split: str
    words: str  # empty when the model cannot judge it: too short, or not English
    english: bool
    score: int
    risk: str
    rules: tuple[str, ...]
    text: str = field(repr=False)  # any language
    group: int = -1


def _read(item: tuple[str, bool, str, bytes]) -> Mail | None:
    source, phishing, split, raw = item
    try:
        mail = parse_email(raw)
        result = analyze(raw, read_images=read_qr_codes)
    except NotAnEmailError:
        return None
    english = language(mail.text) in {"en", None}
    words = clean_words(mail.subject, mail.text)
    return Mail(
        source, phishing, split,
        " ".join(words) if english and len(words) >= MIN_WORDS else "",
        english, result.score, result.risk_class.value,
        tuple(f.rule_id for f in result.findings), plain_text(mail.subject, mail.text),
    )  # fmt: skip


def build(splits: Sequence[str], workers: int = 6) -> tuple[list[Mail], dict[str, Counter[str]]]:
    """All emails without exact copies, and what was left out per source."""
    left_out: dict[str, Counter[str]] = {}
    items, seen = [], set()
    for data in datasets.load(*splits):
        datasets.fetch(data)
        count = left_out.setdefault(data.name, Counter())
        for raw in data.messages():
            # Compare bodies only, because every copy has its own headers.
            body = raw.replace(b"\r\n", b"\n").partition(b"\n\n")[2]
            key = hashlib.sha256(b" ".join(body.split())).digest()
            if key in seen:
                count["exact copy"] += 1
                continue
            seen.add(key)
            items.append((data.name, data.label == "phishing", data.split, raw))
    with ProcessPoolExecutor(workers) as pool:
        rows = list(pool.map(_read, items, chunksize=25))
    mails = []
    for item, row in zip(items, rows, strict=True):
        if row is None:
            left_out[item[0]]["not an email"] += 1
        else:
            mails.append(row)
    groups = group_similar([m.words for m in mails])
    for mail, group in zip(mails, groups, strict=True):
        mail.group = group
    return mails, left_out


def group_similar(texts: Sequence[str]) -> list[int]:
    """MinHash with banding. Texts that share about 70% of their 4-word pieces get one group."""
    rng = np.random.default_rng(1)
    a = rng.integers(1, 2**63, PERMUTATIONS, dtype=np.uint64) | np.uint64(1)
    b = rng.integers(0, 2**63, PERMUTATIONS, dtype=np.uint64)
    parent = list(range(len(texts)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    signatures: list[np.ndarray | None] = []
    for text in texts:
        words = text.split()
        pieces = {crc32(" ".join(words[i : i + 4]).encode()) for i in range(len(words) - 3)}
        if not pieces:
            signatures.append(None)
            continue
        hashed = np.fromiter(pieces, np.uint64)[:, None] * a + b  # wraps around on purpose
        signatures.append((hashed >> np.uint64(32)).min(axis=0))
    rows = PERMUTATIONS // BANDS
    for band in range(BANDS):
        buckets: dict[bytes, int] = {}
        for i, sig in enumerate(signatures):
            if sig is None:
                continue
            first = buckets.setdefault(sig[band * rows : (band + 1) * rows].tobytes(), i)
            other = signatures[first]
            if first != i and other is not None and (sig == other).mean() >= SIMILAR:
                parent[root(i)] = root(first)
    return [root(i) for i in range(len(texts))]
