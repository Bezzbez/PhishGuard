"""Measures the rules once on Phishing Pot emails that nobody has read
(docs/evaluation/DATA_FEASIBILITY.md).

These files were added after the version that every other test uses. They stay in memory, each one
is read in its own process, and only counts are saved. "Flagged" means HIGH or CRITICAL.

Usage, from backend/: uv run --group ml python ../ml/evaluation/run_sealed.py
"""

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "review")]

from compare import FLAGGED, share  # noqa: E402
from prepare import clean_words, datasets, group_similar, language, read  # noqa: E402

from app.engine.config import load_config  # noqa: E402

REPO = "https://github.com/rf-peixoto/phishing_pot/tree/"
USED = REPO + "9bd4695f987b79e67d72c3b274aa91458b041b52"
SEALED = REPO + "78fc6276213ebf1518f1320f01f156a654bff152"
OUT = HERE / "results" / "rules-sealed.json"
SHOWN = FLAGGED | {"MEDIUM"}


def rates(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    return {
        "flagged": share(sum(r["risk"] in FLAGGED for r in rows), len(rows)),
        "medium_or_higher": share(sum(r["risk"] in SHOWN for r in rows), len(rows)),
    }


def summarize(rows: Sequence[dict[str, Any]], groups: Sequence[int]) -> dict[str, Any]:
    """`groups` says which emails share a template. One email each stands for its template."""
    first = dict(zip(reversed(groups), reversed(rows), strict=True))
    fired = Counter(rule for r in rows for rule in r["rules"])
    return {
        "all": rates(rows),
        "one_per_template": rates(list(first.values())),
        "largest_templates": [n for _, n in Counter(groups).most_common(5)],
        "by_language": {
            name: rates([r for r in rows if r["language"] == name])
            for name in sorted({r["language"] for r in rows})
        },
        "by_year": {
            name: rates([r for r in rows if r["year"] == name])
            for name in sorted({r["year"] for r in rows})
        },
        "classes": dict(sorted(Counter(r["risk"] for r in rows).items())),
        "rule_rates": {k: round(v / len(rows), 4) for k, v in fired.most_common()},
    }


def without_copies(files: dict[str, bytes]) -> list[bytes]:
    """Compares bodies only, because every copy has its own headers."""
    kept: dict[bytes, bytes] = {}
    for raw in files.values():
        body = raw.replace(b"\r\n", b"\n").partition(b"\n\n")[2]
        kept.setdefault(hashlib.sha256(b" ".join(body.split())).digest(), raw)
    return list(kept.values())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rehearse", type=int, default=0, help="try the script on this many used emails"
    )
    rehearse = parser.parse_args().rehearse
    if OUT.exists() and not rehearse:
        raise SystemExit("The sealed emails were already used. This test only counts once.")

    old = datasets.github_tree(USED)
    if rehearse:
        url = USED
        blobs = {n: old[n] for n in sorted(old, key=datasets._rank)[:rehearse]}
    else:
        url, known = SEALED, set(old.values())
        blobs = {n: h for n, h in datasets.github_tree(SEALED).items() if h not in known}
    print(len(blobs), "files", flush=True)
    files = datasets.github_blobs(url, blobs)
    print(round(sum(map(len, files.values())) / 1e6), "MB in memory", flush=True)

    mails = without_copies(files)
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(read, mails))
    rows, texts = [], []
    for result in results:
        if result is None:
            continue
        mail = result.email
        year = re.search(r"\b20[0-3]\d\b", mail.date)
        rows.append(
            {
                "risk": result.risk_class.value,
                "rules": [f.rule_id for f in result.findings],
                "language": language(mail.text) or "too short",
                "year": year[0] if year else "unknown",
            }
        )
        # Emails with too little text to compare stay on their own.
        texts.append(" ".join(clean_words(mail.subject, mail.text)))
    report = {
        "rules_config": load_config().version,
        "source": url,
        "files": len(files),
        "exact_copies_removed": len(files) - len(mails),
        "not_readable": len(mails) - len(rows),
        "labels": "As published. A person confirmed 14 of 22 other emails of this source.",
        **summarize(rows, group_similar(texts)),
    }
    if not rehearse:
        OUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
