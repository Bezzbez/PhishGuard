"""Second model: a pretrained language model plus the evidence found by the rules.

Usage, from backend/:
    uv run --group ml python ../ml/training/experiment2.py [--final] [--average-limit]
Everything is chosen on the development collections. --final measures the fresh emails.
--average-limit allows 2% false alarms on average instead of in every collection.
"""

import argparse
import json
from collections import Counter

import experiment as first  # first: it makes the backend importable
import numpy as np
from corpus import ROOT, Mail, group_similar
from language_model import COMMIT, vectors
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

from app.engine.config import load_config

HIGH = first.HIGH
MAX_FP = 0.02
POINTS = (15, 25, 35, 40)
# How a collection was stored decides these, not whether the email is phishing.
TRACE_RULES = {
    "sender_message_id_anomaly", "sender_return_path_mismatch", "sender_date_anomaly",
    "sender_received_anomaly", "sender_reply_to_mismatch",
}  # fmt: skip
RESULTS = ROOT / "ml" / "evaluation" / "results" / "model2.json"


def family(mail: Mail) -> str:
    if mail.source.startswith("nazario"):
        return "nazario to 2019" if int(mail.source[-4:]) < 2020 else "nazario from 2020"
    for name in ("spamassassin", "phishplens", "sicurre"):
        if mail.source.startswith(name):
            return name
    return mail.source


# Each fold tests collections that its model was not trained on.
FOLDS = (
    {"phishplens"},
    {"nazario to 2019", "enron-inbox"},
    {"nazario from 2020", "spamassassin"},
    {"nazario to 2019", "apache-lists"},
)


def unique(mails: list[Mail]) -> list[Mail]:
    """One email per near-duplicate group, always from the earliest split."""
    order = {"train": 0, "dev": 0, "holdout": 0, "unseen": 1, "final": 2}
    mails = sorted((m for m in mails if len(m.text) >= 20), key=lambda m: order[m.split])
    seen: set[int] = set()
    kept = []
    for mail, group in zip(mails, group_similar([m.text.lower() for m in mails]), strict=True):
        if group not in seen:
            seen.add(group)
            kept.append(mail)
    return kept


class Data:
    def __init__(self, mails: list[Mail]) -> None:
        self.mails = mails
        self.family = np.array([family(m) for m in mails])
        self.y = np.array([m.phishing for m in mails])
        self.score = np.array([m.score for m in mails])
        self.text = vectors([m.text for m in mails]) * 4
        self.rules = sorted({*load_config().rules} - TRACE_RULES)
        self.found = np.array([[r in m.rules for r in self.rules] for m in mails], float)

    def features(self, kind: str) -> np.ndarray:
        return self.text if kind == "text" else np.hstack([self.text, self.found])


def fit(data: Data, kind: str, c: float, rows: np.ndarray) -> LogisticRegression:
    # Large collections count less per email, so that none dominates.
    size = Counter(zip(data.family[rows].tolist(), data.y[rows].tolist(), strict=True))
    weight = np.array([size[(data.family[i], bool(data.y[i]))] ** -0.5 for i in rows])
    model = LogisticRegression(alpha=1 / c, max_iter=2000, class_weight="balanced")
    return model.fit(data.features(kind)[rows], data.y[rows], sample_weight=weight / weight.mean())


def flagged(score, value, limit: float, points: int) -> np.ndarray:
    return score + points * (value >= limit) >= HIGH


def average(flags, y, names) -> float:
    """The mean over collections, so that a large one does not decide alone."""
    return float(np.mean([flags[(names == n)].mean() for n in np.unique(names)])) if len(y) else 0.0


def within_limit(score, flags, names, on_average: bool) -> bool:
    """For legitimate email: every collection stays within MAX_FP, or no worse than the rules."""
    if on_average:
        return average(flags, flags, names) <= MAX_FP
    return all(
        flags[names == n].mean() <= max(MAX_FP, (score[names == n] >= HIGH).mean())
        for n in np.unique(names)
    )


def choose(parts, on_average: bool) -> tuple[float, int]:
    """Limit and points with the best recall while no collection gets too many false alarms."""
    y, score, value, names = (np.concatenate(p) for p in zip(*parts, strict=True))
    best = (-1.0, 0, 0.0)
    for limit in np.unique(np.quantile(value, np.linspace(0.05, 0.999, 300))):
        for points in POINTS:
            flags = flagged(score, value, limit, points)
            if within_limit(score[~y], flags[~y], names[~y], on_average):
                best = max(best, (average(flags[y], y[y], names[y]), -points, float(limit)))
    return best[2], -best[1]


def compare(y, score, value, limit, points) -> dict:
    hybrid = flagged(score, value, limit, points)
    out = {"emails": len(y), "rules": first.rates(score >= HIGH, y),
           "hybrid": first.rates(hybrid, y), "model": first.rates(value >= limit, y)}  # fmt: skip
    if 0 < y.sum() < len(y):
        out["model"]["auc"] = round(roc_auc_score(y, value), 4)
        out["rules"]["auc"] = round(roc_auc_score(y, score), 4)
        same = max(first.limit_for(score, y, out["hybrid"]["false_positive_rate"]), 1)
        out["rules_as_sensitive"] = first.rates(score >= same, y)
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--final", action="store_true")
    parser.add_argument("--average-limit", action="store_true")
    args = parser.parse_args()
    final, on_average = args.final, args.average_limit
    splits = ("dev", "holdout", "train", "unseen", "final")
    mails, _ = first.load_corpus(*splits, cache=ROOT / "ml/data/corpus2.pickle")
    kept = unique(mails)
    known = Data([m for m in kept if m.split != "final" and m.source != "phishing-pot"])
    print(Counter(known.family.tolist()))

    # 1. Choose the kind of model and its strength.
    table, best = {}, None
    for kind in ("text", "text and rules"):
        for c in (0.03, 0.1, 0.3, 1.0):
            parts, aucs = [], []
            for names in FOLDS:
                test = np.isin(known.family, list(names))
                model = fit(known, kind, c, np.where(~test)[0])
                value = model.decision_function(known.features(kind)[test])
                y = known.y[test]
                aucs.append(round(roc_auc_score(y, value), 4))
                parts.append((y, known.score[test], value, known.family[test]))
            limit, points = choose(parts, on_average)
            y, score, value, names = (np.concatenate(p) for p in zip(*parts, strict=True))
            flags = flagged(score, value, limit, points)
            row = {"recall": round(average(flags[y], y[y], names[y]), 4),
                   "false_positive_rate": round(average(flags[~y], y[~y], names[~y]), 4),
                   "auc_by_fold": aucs}  # fmt: skip
            table[f"{kind}, C={c}"] = row
            print(kind, c, row, "limit", round(limit, 2), "points", points)
            if best is None or row["recall"] > best[0]:
                best = (row["recall"], kind, c, limit, points, parts)
    _, kind, c, limit, points, parts = best

    # 2. PhishPLENS as an unseen collection: neither the model nor the limit has used it.
    inner = choose(parts[1:], on_average)
    report = {
        "command": "uv run --group ml python ../ml/training/experiment2.py --final"
        + " --average-limit" * on_average,
        "language_model": f"intfloat/multilingual-e5-small@{COMMIT}, 8-bit ONNX",
        "rules_config": load_config().version,
        "choices": table,
        "chosen": {"kind": kind, "C": c, "limit": round(limit, 4), "points": points},
        "training": dict(Counter(known.family.tolist())),
        "phishplens_left_out": compare(*parts[0][:3], *inner),
        # Same model, but the limit was chosen with these emails among others.
        "phishplens_with_chosen_limit": compare(*parts[0][:3], limit, points),
        "other_folds": {
            " + ".join(sorted(names)): compare(*part[:3], limit, points)
            for names, part in zip(FOLDS[1:], parts[1:], strict=True)
        },
    }
    if final:
        model = fit(known, kind, c, np.arange(len(known.y)))
        fresh = Data([m for m in kept if m.split == "final"])
        value = model.decision_function(fresh.features(kind))
        names = np.array([m.source for m in fresh.mails])
        rows = {"all": np.ones(len(names), bool)} | {n: names == n for n in np.unique(names)}
        rows["sicurre, both labels"] = fresh.family == "sicurre"
        rows["phishing-pot-2, English"] = np.array(
            [m.english and m.source == "phishing-pot-2" for m in fresh.mails]
        )
        report["final"] = {
            str(k): compare(fresh.y[v], fresh.score[v], value[v], limit, points)
            for k, v in rows.items()
        }
        path = RESULTS.with_name("model2-average-limit.json") if on_average else RESULTS
        path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: report[k] for k in ("chosen", "phishplens_with_chosen_limit")}))
    for k, v in report.get("final", {}).items():
        print(k, json.dumps(v))


if __name__ == "__main__":
    main()
