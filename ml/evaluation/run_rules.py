"""Measure the rules on public data. "Flagged" means HIGH or CRITICAL (SPEC section 2).

Tune on the dev split only. Run the holdout and unseen splits after the rules are fixed.
Usage, from backend/: uv run python ../ml/evaluation/run_rules.py --split dev
"""

import argparse
import hashlib
import json
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(Path(__file__).parent)]

import datasets  # noqa: E402

from app.engine.analyze import analyze  # noqa: E402
from app.engine.config import load_config  # noqa: E402
from app.engine.parsing.parser import NotAnEmailError  # noqa: E402
from app.qr.reader import read_qr_codes  # noqa: E402

FLAGGED = {"HIGH", "CRITICAL"}


def measure(raw: bytes) -> tuple[str, int, tuple[str, ...], float]:
    start = time.perf_counter()
    try:
        result = analyze(raw, read_images=read_qr_codes)
    except NotAnEmailError:
        return "REFUSED", 0, (), 0.0
    took = time.perf_counter() - start
    return result.risk_class.value, result.score, tuple(f.rule_id for f in result.findings), took


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=["dev", "holdout", "unseen", "final"], required=True)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    seen: set[str] = set()
    report: dict[str, object] = {
        "rules_config": load_config().version,
        "split": args.split,
        "flagged_means": sorted(FLAGGED),
        "datasets": {},
    }
    totals = {"phishing": [0, 0], "legitimate": [0, 0]}
    times: list[float] = []
    with ProcessPoolExecutor(args.workers) as pool:
        for data in datasets.load(args.split):
            datasets.fetch(data)
            messages, duplicates = [], 0
            for raw in data.messages():
                # Compare bodies only, because every copy has its own headers.
                body = raw.replace(b"\r\n", b"\n").partition(b"\n\n")[2]
                key = hashlib.sha256(b" ".join(body.split())).hexdigest()
                if key in seen:
                    duplicates += 1
                    continue
                seen.add(key)
                messages.append(raw)
            rows = list(pool.map(measure, messages, chunksize=20))
            classes = Counter(r[0] for r in rows)
            usable = [r for r in rows if r[0] != "REFUSED"]
            flagged = sum(r[0] in FLAGGED for r in usable)
            times += [r[3] for r in usable]
            totals[data.label][0] += flagged
            totals[data.label][1] += len(usable)
            fired = Counter(rule for r in usable for rule in r[2])
            report["datasets"][data.name] = {  # type: ignore[index]
                "label": data.label,
                "sha256": hashlib.sha256(data.path.read_bytes()).hexdigest(),
                "emails": len(usable),
                "exact_duplicates_removed": duplicates,
                "flagged": flagged,
                "flagged_rate": round(flagged / len(usable), 4),
                "classes": dict(sorted(classes.items())),
                "rule_rates": {k: round(v / len(usable), 4) for k, v in fired.most_common()},
            }
    tp, positives = totals["phishing"]
    fp, negatives = totals["legitimate"]
    times.sort()
    report["summary"] = {
        "recall": round(tp / positives, 4),
        "false_positive_rate": round(fp / negatives, 4),
        "precision_on_this_mix": round(tp / (tp + fp), 4) if tp + fp else None,
        "confusion": {"tp": tp, "fn": positives - tp, "fp": fp, "tn": negatives - fp},
        "seconds_median": round(times[len(times) // 2], 4),
        "seconds_max": round(times[-1], 3),
    }
    out = Path(__file__).parent / "results" / f"rules-{args.split}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report["summary"], indent=2))
    for name, row in report["datasets"].items():  # type: ignore[attr-defined]
        print(name, row["emails"], "flagged", row["flagged_rate"], row["classes"])


if __name__ == "__main__":
    main()
