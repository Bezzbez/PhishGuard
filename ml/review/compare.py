"""Compares a person's labels with the original ones, and measures the rules on both.

Reads the same emails into memory again. Saves only counts, never an email.
Usage, from backend/: uv run --group ml python ../ml/review/compare.py <saved answers.json>
"""

import hashlib
import json
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from prepare import OUT, ROOT, fetch, read
from scipy.stats import beta

from app.engine.config import load_config

FLAGGED = {"HIGH", "CRITICAL"}
SAME = {"phishing": "PHISHING", "legitimate": "LEGITIMATE"}


def share(count: int, total: int) -> dict[str, Any]:
    """With the exact 95% interval, because the samples are small."""
    if not total:
        return {"count": 0, "of": 0}
    low = beta.ppf(0.025, count, total - count + 1) if count else 0.0
    high = beta.ppf(0.975, count + 1, total - count) if count < total else 1.0
    return {
        "count": count,
        "of": total,
        "rate": round(count / total, 3),
        "interval": [round(float(low), 3), round(float(high), 3)],
    }


def compare(
    answers: dict[str, dict[str, Any]], key: dict[str, dict[str, str]], risks: dict[str, str]
) -> dict[str, Any]:
    rows = [(key[i], a["label"], risks[i]) for i, a in sorted(answers.items())]
    sources = {}
    for name in sorted({k["source"] for k, _, _ in rows}):
        mine = [(k, label) for k, label, _ in rows if k["source"] == name]
        sources[name] = {
            "confirmed": share(sum(SAME[k["original_label"]] == lb for k, lb in mine), len(mine)),
            "labels": dict(Counter(label for _, label in mine)),
        }

    def flagged(group: list[str]) -> dict[str, Any]:
        return share(sum(r in FLAGGED for r in group), len(group))

    both = [
        (label, risk) for k, label, risk in rows if SAME[k["original_label"]] == label
    ]  # the reviewer and the publisher agree
    return {
        "labels_confirmed": share(
            sum(SAME[k["original_label"]] == label for k, label, _ in rows), len(rows)
        ),
        "sources": sources,
        "rules_flagged": {
            "original": {
                name: flagged([r for k, _, r in rows if k["original_label"] == name])
                for name in SAME
            },
            "reviewer": {
                name: flagged([r for _, label, r in rows if label == name])
                for name in sorted({label for _, label, _ in rows})
            },
            "both_agree": {
                name: flagged([r for label, r in both if label == name]) for name in SAME.values()
            },
        },
    }


def main() -> None:
    saved = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    key = json.loads((OUT / "key.json").read_text(encoding="utf-8"))
    if saved["batch"] != key["batch"]:
        raise SystemExit("these answers belong to another batch")
    ids = {key["emails"][i]["sha256"]: i for i in saved["answers"]}
    raws = {
        ids[digest]: raw
        for mails in fetch().values()
        for _, raw in mails
        if (digest := hashlib.sha256(raw).hexdigest()) in ids
    }
    with ThreadPoolExecutor(8) as pool:
        results = dict(zip(raws, pool.map(read, raws.values()), strict=True))
    risks = {i: r.risk_class.value for i, r in results.items() if r}
    report = {
        "batch": key["batch"],
        "rules_config": load_config().version,
        **compare(saved["answers"], key["emails"], risks),
    }
    out = ROOT / "ml" / "evaluation" / "results" / f"labels-{key['batch']}.json"
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
