"""Prepares emails for a person to label, as one offline page
(docs/evaluation/DATA_FEASIBILITY.md, section 6).

The original emails stay in memory and are never written to disk. Each one is read in its own
process with a time limit. Only text comes out, with links that cannot be clicked. The page shows
neither the source nor the label of the publisher nor PhishGuard's result, so that they do not
influence anybody.

Usage, from backend/: uv run --group ml python ../ml/review/prepare.py
"""

import base64
import hashlib
import io
import json
import re
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [
    str(ROOT / "backend"),
    str(ROOT / "ml" / "evaluation"),
    str(ROOT / "ml" / "training"),
]

import datasets  # noqa: E402
from clean import clean_words  # noqa: E402
from corpus import group_similar  # noqa: E402

from app.engine.content.text import language  # noqa: E402
from app.engine.models import AnalysisResult, InputType, Limits  # noqa: E402
from app.engine.parsing.parser import NotAnEmailError  # noqa: E402
from app.services.isolation import (  # noqa: E402
    AnalysisCrashedError,
    AnalysisTimeoutError,
    run_isolated,
)

OUT = ROOT / "ml" / "data" / "review"
BATCH = "2026-12-23-a"
# How many of each to label, and how many to read to find enough in English.
WANTED = {
    "phishing-pot": (40, 120),
    "nazario-2025": (20, 60),
    "phishplens-phishing": (17, 120),
    "phishplens-legitimate": (23, 60),
}
MOST_PER_TEMPLATE = 3
_ADDRESS = re.compile(r"[\w.+-]+@[\w\[\].-]+\w")
# The owners of the collections. Their addresses would tell which collection it is.
_COLLECTORS = re.compile(
    r"phishing@pot|\b(?:jose(?:@|%40))?monkey(?:\.|\[\.\])org\b|\bjose\b", re.IGNORECASE
)
# They can reverse the order of letters on the screen.
_DIRECTION = re.compile("[\u202a-\u202e\u2066-\u2069]")


class _Memory(io.BytesIO):
    def read_bytes(self) -> bytes:
        return self.getvalue()


class _InMemory(datasets.Dataset):
    content: bytes = b""

    @property
    def path(self) -> Any:
        return _Memory(self.content)


def fetch() -> dict[str, list[tuple[str, bytes]]]:
    """Emails with their name or position, always in the same order that looks random."""
    known = {d.name: d for d in datasets.load()}
    archives: dict[str, bytes] = {}
    found: dict[str, list[tuple[str, bytes]]] = {}
    for name, (_, count) in WANTED.items():
        data = known[name]
        if data.format == "github":
            found[name] = list(datasets.github_files(data, count).items())
            continue
        if data.url not in archives:
            archives[data.url] = datasets.download(data.url)
        content = archives[data.url]
        if hashlib.sha256(content).hexdigest() != data.sha256:
            raise SystemExit(f"{name}: the file does not match the recorded SHA-256")
        held = _InMemory(**vars(data))
        object.__setattr__(held, "content", content)
        mails = [(str(i), raw) for i, raw in enumerate(held.messages())]
        found[name] = sorted(mails, key=lambda m: hashlib.sha256(m[1]).hexdigest())[:count]
    return found


def read(raw: bytes) -> AnalysisResult | None:
    try:
        return run_isolated(
            raw,
            InputType.EMAIL,
            limits=Limits(),
            trusted=frozenset(),
            embedded_index=None,
            timeout=30,
        )
    except NotAnEmailError, AnalysisTimeoutError, AnalysisCrashedError:
        return None


def card(result: AnalysisResult) -> dict[str, Any]:
    """What the reviewer sees. Everything here is text that the engine has already made harmless."""
    mail = result.email
    shown = {
        "subject": mail.subject,
        "from": list(mail.from_),
        "reply_to": list(mail.reply_to),
        "date": mail.date,
        "text": mail.text,
        "shortened": mail.text_shortened,
        "links": [
            {"to": u.defanged, "text": u.display_text, "source": u.source} for u in result.urls[:40]
        ],
        "more_links": max(0, len(result.urls) - 40),
        "files": [f"{a.filename or 'no name'} ({a.detected_type})" for a in result.attachments],
        "inside": [e.subject for e in result.embedded_messages],
    }
    return _hide(shown, _recipient(mail.to))


def _recipient(to: tuple[str, ...]) -> re.Pattern[str] | None:
    addresses = {a for line in to for a in _ADDRESS.findall(line)}
    # The part before the @ often stands alone, as in "Dear john.smith".
    names = {n for a in addresses if len(n := a.partition("@")[0]) >= 5}
    words = sorted(addresses | names, key=len, reverse=True)
    # Links are already written with [.] and the address in them must disappear too.
    dots = [re.escape(w.replace("[.]", ".")).replace(r"\.", r"(?:\.|\[\.\])") for w in words]
    return re.compile("|".join(dots), re.IGNORECASE) if dots else None


def _hide(value: Any, recipient: re.Pattern[str] | None) -> Any:
    if isinstance(value, dict):
        return {k: _hide(v, recipient) for k, v in value.items()}
    if isinstance(value, list):
        return [_hide(v, recipient) for v in value]
    if isinstance(value, str):
        value = _COLLECTORS.sub("[recipient]", _DIRECTION.sub("", value))
        return recipient.sub("[recipient]", value) if recipient else value
    return value


def choose(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Counter[str]]]:
    left_out = {name: Counter() for name in WANTED}  # type: dict[str, Counter[str]]
    usable = []
    for row in rows:
        result = row["result"]
        if result is None:
            left_out[row["source"]]["could not be read"] += 1
        elif language(result.email.text) != "en":
            left_out[row["source"]]["not recognized as English"] += 1
        else:
            usable.append(row)
    words = [clean_words(r["result"].email.subject, r["result"].email.text) for r in usable]
    groups = group_similar([" ".join(w) for w in words])
    per_template: Counter[int] = Counter()
    chosen: dict[str, list[dict[str, Any]]] = {name: [] for name in WANTED}
    for row, group in zip(usable, groups, strict=True):
        source = row["source"]
        if len(chosen[source]) == WANTED[source][0]:
            continue
        if per_template[group] == MOST_PER_TEMPLATE:
            left_out[source]["same template"] += 1
            continue
        per_template[group] += 1
        chosen[source].append(row)
    short = {n: len(rows) for n, rows in chosen.items() if len(rows) < WANTED[n][0]}
    if short:
        raise SystemExit(f"not enough emails: {short}")
    # Mixed, so that the position does not give the source away.
    mixed = sorted((r for rows in chosen.values() for r in rows), key=lambda r: r["id"])
    return mixed, left_out


def page(cards: list[dict[str, Any]], batch: str = BATCH) -> str:
    """One file without any connection. The browser runs only this script and shows only text."""
    template = (HERE / "page.html").read_text(encoding="utf-8")

    def allowed(tag: str) -> str:
        body = re.search(rf"<{tag}>(.*?)</{tag}>", template, re.DOTALL)
        if not body:
            raise ValueError(f"page.html has no <{tag}>")
        digest = hashlib.sha256(body[1].encode()).digest()
        return f"'sha256-{base64.b64encode(digest).decode()}'"

    policy = (
        f"default-src 'none'; script-src {allowed('script')}; style-src {allowed('style')}; "
        "base-uri 'none'; form-action 'none'"
    )
    data = json.dumps({"batch": batch, "emails": cards}, ensure_ascii=True)
    # "<" must not end the block early, whatever an email contains.
    data = data.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    return template.replace("{{policy}}", policy).replace("{{data}}", data)


def main() -> None:
    start = time.monotonic()
    items = [(s, name, raw) for s, mails in fetch().items() for name, raw in mails]
    print(f"{time.monotonic() - start:.0f} s: {len(items)} emails read into memory", flush=True)
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda item: read(item[2]), items))
    labels = {d.name: d.label for d in datasets.load()}
    rows, seen = [], set()
    for (source, name, raw), result in zip(items, results, strict=True):
        digest = hashlib.sha256(raw).hexdigest()
        if digest in seen:
            continue
        seen.add(digest)
        new = hashlib.sha256(f"{BATCH}|{digest}".encode()).hexdigest()[:12]
        rows.append({"id": new, "source": source, "name": name, "sha256": digest, "result": result})
    chosen, left_out = choose(rows)
    OUT.mkdir(parents=True, exist_ok=True)
    cards = [{"id": r["id"], **card(r["result"])} for r in chosen]
    (OUT / "label-emails.html").write_text(page(cards), encoding="utf-8", newline="\n")
    key = {
        "batch": BATCH,
        "note": "Do not open before the labels are finished.",
        "left_out": left_out,
        "emails": {
            r["id"]: {k: r[k] for k in ("source", "name", "sha256")}
            | {"original_label": labels[r["source"]]}
            for r in chosen
        },
    }
    (OUT / "key.json").write_text(json.dumps(key, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(Counter(r["source"] for r in chosen), left_out)


if __name__ == "__main__":
    main()
