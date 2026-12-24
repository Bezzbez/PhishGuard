"""Train on some sources, choose every setting there, then measure on sources never seen before.

Usage, from backend/: uv run --group ml python ../ml/training/experiment.py
Writes ml/evaluation/results/model.json, and ml/data/errors.json for the manual review (private).
"""

import hashlib
import json
import pickle
import platform
from collections import Counter
from pathlib import Path

import corpus  # first: it makes the backend importable
import numpy as np
import sklearn
from clean import CLEAN_VERSION
from sklearn.base import clone
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold, cross_val_predict, train_test_split
from sklearn.naive_bayes import MultinomialNB
from sklearn.pipeline import Pipeline, make_pipeline

from app.engine.config import load_config

SEED = 7
HIGH = 45  # "flagged" in SPEC section 2
MAX_FP = 0.01  # stricter than the 2% target, because new sources are harder
POINTS = (15, 25, 35, 40)  # always under HIGH: the model alone never flags an email
RESULTS = corpus.ROOT / "ml" / "evaluation" / "results" / "model.json"
CACHE = corpus.ROOT / "ml" / "data" / "corpus.pickle"
ERRORS = corpus.ROOT / "ml" / "data" / "errors.json"


def load_corpus(
    *splits: str,
    cache: Path = CACHE,
) -> tuple[list[corpus.Mail], dict[str, Counter[str]]]:
    """Reading takes minutes, so keep it until the engine, this folder or the data list changes."""
    root = corpus.ROOT
    code = [*(root / "backend/app/engine").rglob("*"), root / "backend/app/qr/reader.py",
            *Path(corpus.__file__).parent.glob("c*.py"),
            root / "ml/evaluation/datasets.py"]  # fmt: skip
    digest = hashlib.sha256(repr(splits).encode())
    for path in sorted(p for p in code if p.suffix in {".py", ".toml"}):
        digest.update(path.read_bytes())
    digest.update(repr(corpus.datasets.load(*splits)).encode())
    if cache.exists():
        # Written by this script on this computer, in a folder that git ignores.
        key, mails, left_out = pickle.loads(cache.read_bytes())  # noqa: S301
        if key == digest.hexdigest():
            return mails, left_out
    mails, left_out = corpus.build(splits)
    cache.write_bytes(pickle.dumps((digest.hexdigest(), mails, left_out)))
    return mails, left_out


def separate(mails, left_out):
    """One email per near-duplicate group, and no group in both training and test."""
    order = {"train": 0, "dev": 0, "holdout": 1, "unseen": 1}
    training_groups = {m.group for m in mails if m.words and order[m.split] == 0}
    labels: dict[int, set[bool]] = {}
    for m in mails:
        labels.setdefault(m.group, set()).add(m.phishing)
    kept, used = [], set()
    for m in sorted(mails, key=lambda m: order[m.split]):
        if m.words:
            if order[m.split] == 1 and m.group in training_groups:
                left_out[m.source]["near-duplicate of training"] += 1
                continue
            if m.group in used:
                left_out[m.source]["near-duplicate"] += 1
                continue
            if len(labels[m.group]) == 2:
                left_out[m.source]["same text with both labels"] += 1
                continue
            used.add(m.group)
        kept.append(m)
    return kept


def candidates() -> dict[str, Pipeline]:
    def tfidf(**kw):
        return TfidfVectorizer(token_pattern=r"\S+",  # noqa: S106 - a word pattern
                               sublinear_tf=True, min_df=5, max_df=0.5,
                               max_features=30_000, **kw)  # fmt: skip

    found = {}
    for n in (1, 2):
        for c in (1.0, 10.0):
            model = LogisticRegression(alpha=1 / c, class_weight="balanced", max_iter=2000)
            found[f"logistic regression, 1-{n} words, C={c}"] = make_pipeline(
                tfidf(ngram_range=(1, n)), model
            )
        for a in (0.1, 1.0):
            found[f"naive bayes, 1-{n} words, alpha={a}"] = make_pipeline(
                tfidf(ngram_range=(1, n)), MultinomialNB(alpha=a, fit_prior=False)
            )
    return found


def odds(model, texts) -> np.ndarray:
    if not len(texts):
        return np.empty(0)
    p = model.predict_log_proba(texts)
    return p[:, 1] - p[:, 0]


def source_folds(mails):
    """Every fold tests on collections that its model was not trained on."""
    sources = sorted({m.source for m in mails})
    old, new = [], []
    for name in sources:
        early = name == "enron-inbox" or name in {f"nazario-{y}" for y in range(2015, 2020)}
        (old if early else new).append(name)
    index = {name: [i for i, m in enumerate(mails) if m.source == name] for name in sources}
    a, b = ([i for n in part for i in index[n]] for part in (old, new))
    return [(np.array(a), np.array(b)), (np.array(b), np.array(a))]


def rates(flags, phishing) -> dict:
    flags, phishing = np.asarray(flags, bool), np.asarray(phishing, bool)
    tp, fp = int((flags & phishing).sum()), int((flags & ~phishing).sum())
    fn, tn = int((~flags & phishing).sum()), int((~flags & ~phishing).sum())
    out = {"tp": tp, "fn": fn, "fp": fp, "tn": tn}
    if tp + fn:
        out["recall"] = round(tp / (tp + fn), 4)
    if fp + tn:
        out["false_positive_rate"] = round(fp / (fp + tn), 4)
    if tp + fn and fp + tn:
        out["precision_on_this_mix"] = round(tp / (tp + fp), 4) if tp + fp else None
        out["f1_on_this_mix"] = round(2 * tp / (2 * tp + fp + fn), 4)
    return out


def limit_for(values, phishing, max_fp) -> float:
    """The lowest limit that keeps false alarms at or under max_fp."""
    legit = np.sort(np.asarray(values)[~np.asarray(phishing)])[::-1]
    return float(np.nextafter(legit[int(max_fp * len(legit))], np.inf))


def main() -> None:
    splits = ("dev", "holdout", "train", "unseen")
    mails, left_out = load_corpus(*splits)
    total = Counter(m.source for m in mails)
    kept = separate(mails, left_out)
    known = [m for m in kept if m.split in {"train", "dev"}]
    train = [m for m in known if m.words]
    texts = np.array([m.words for m in train], dtype=object)
    y = np.array([m.phishing for m in train])
    groups = np.array([m.group for m in train])
    print(len(train), "training emails,", int(y.sum()), "phishing")

    # 1. Choose the model on training sources only.
    folds = source_folds(train)
    grouped = list(StratifiedGroupKFold(5, shuffle=True, random_state=SEED).split(texts, y, groups))
    table, best = {}, ("", -1.0, None)
    for name, model in candidates().items():
        oof = np.empty(len(y))
        aucs, recalls = [], []
        for fit, test in folds:
            oof[test] = odds(clone(model).fit(texts[fit], y[fit]), texts[test])
            aucs.append(roc_auc_score(y[test], oof[test]))
            recalls.append((oof[test] >= limit_for(oof[test], y[test], MAX_FP))[y[test]].mean())
        table[name] = {
            "auc_other_sources": round(float(np.mean(aucs)), 4),
            "recall_at_1_percent_fp_other_sources": round(float(np.mean(recalls)), 4),
        }
        print(name, table[name])
        if np.mean(recalls) > best[1]:
            best = (name, float(np.mean(recalls)), oof)
    name, _, oof = best
    model = candidates()[name]
    random_oof = cross_val_predict(model, texts, y, cv=grouped, method="predict_log_proba")
    random_odds = random_oof[:, 1] - random_oof[:, 0]

    # 2. Choose the limit and the points, still on training sources only.
    base = np.array([m.score for m in train])
    ml_limit = limit_for(oof, y, MAX_FP)
    options = []
    for limit in np.unique(np.quantile(oof, np.linspace(0.3, 0.995, 80))):
        for points in POINTS:
            r = rates(base + points * (oof >= limit) >= HIGH, y)
            if r["false_positive_rate"] <= MAX_FP:
                options.append((r["recall"], -points, float(limit)))
    recall, points, limit = max(options)
    points = -points
    print("chosen:", name, "| odds limit", round(limit, 3), "| points", points, "| recall", recall)

    # 3. Train once on everything known and measure on the rest.
    fitted = clone(model).fit(texts, y)

    def measure(part) -> dict:
        phishing = np.array([m.phishing for m in part])
        score = np.array([m.score for m in part])
        value = np.full(len(part), -np.inf)
        usable = np.array([bool(m.words) for m in part])
        value[usable] = odds(fitted, [m.words for m in part if m.words])
        hybrid = score + points * (value >= limit)
        for m, v, h in zip(part, value, hybrid, strict=True):
            m.value, m.hybrid = float(v), int(h)
        out = {
            "emails": len(part),
            "phishing": int(phishing.sum()),
            "judged_by_model": int(usable.sum()),
            "rules": rates(score >= HIGH, phishing),
            "model": rates(value >= ml_limit, phishing),
            "hybrid": rates(hybrid >= HIGH, phishing),
        }
        if 0 < phishing.sum() < len(part):
            seen = phishing[usable]
            out["model"]["auc_on_judged"] = round(roc_auc_score(seen, value[usable]), 4)
            out["rules"]["auc"] = round(roc_auc_score(phishing, score), 4)
            out["hybrid"]["auc"] = round(roc_auc_score(phishing, hybrid), 4)
            # Fair comparison: loosen the rules until they raise as many false alarms.
            same = max(limit_for(score, phishing, out["hybrid"]["false_positive_rate"]), 1)
            out["rules_at_hybrid_false_positive_rate"] = rates(score >= same, phishing)
        return out

    tests = {}
    for split in ("holdout", "unseen"):
        part = [m for m in kept if m.split == split]
        tests[split] = {"all": measure(part)}
        for source in sorted({m.source for m in part}):
            tests[split][source] = measure([m for m in part if m.source == source])
    plens = [m for m in kept if m.source.startswith("phishplens")]
    tests["unseen"]["phishplens, both labels"] = measure(plens)
    english = [m for m in kept if m.split == "unseen" and m.english]
    tests["unseen"]["english only"] = measure(english)

    # 4. Leakage: can a model tell where a cleaned text comes from?
    leakage = {}
    for title, phishing in (("phishing", True), ("legitimate", False)):
        part = [m for m in kept if m.words and m.phishing is phishing]
        where = np.array([m.source.split("-")[0] for m in part])
        x = np.array([m.words for m in part], dtype=object)
        a, b, ya, yb = train_test_split(x, where, test_size=0.3, random_state=SEED, stratify=where)
        guess = clone(candidates()["logistic regression, 1-1 words, C=1.0"]).fit(a, ya).predict(b)
        leakage[title] = {
            "collections": dict(Counter(where.tolist())),
            "accuracy": round(accuracy_score(yb, guess), 4),
            "always_guessing_the_largest": round(max(Counter(yb.tolist()).values()) / len(yb), 4),
        }

    vectorizer, classifier = fitted[0], fitted[-1]
    weights = (
        classifier.coef_[0] if hasattr(classifier, "coef_")
        else classifier.feature_log_prob_[1] - classifier.feature_log_prob_[0]
    )  # fmt: skip
    words = vectorizer.get_feature_names_out()
    ranked = np.argsort(weights)
    report = {
        "command": "uv run --group ml python ../ml/training/experiment.py",
        "flagged_means": f"score of at least {HIGH}",
        "versions": {
            "rules_config": load_config().version, "cleaning": CLEAN_VERSION,
            "scikit_learn": sklearn.__version__, "python": platform.python_version(),
        },
        "datasets": {
            d.name: {
                "split": d.split, "label": d.label, "sha256": d.sha256,
                "read": total[d.name], "used": sum(m.source == d.name for m in kept),
                "not_english": sum(m.source == d.name and not m.english for m in kept),
                "left_out": dict(left_out.get(d.name, {})),
            }
            for d in corpus.datasets.load(*splits)
        },
        "model_choice": table,
        "chosen": {"model": name, "odds_limit": round(limit, 4), "points": points},
        "training": {
            "emails": len(train), "phishing": int(y.sum()),
            "random_folds": rates(random_odds >= limit_for(random_odds, y, MAX_FP), y)
            | {"auc": round(roc_auc_score(y, random_odds), 4)},
            "other_source_folds": {
                "rules": rates(base >= HIGH, y),
                "model": rates(oof >= ml_limit, y),
                "hybrid": rates(base + points * (oof >= limit) >= HIGH, y),
            },
        },
        "tests": tests,
        "source_leakage": leakage,
        "strongest_words": {
            "phishing": [str(words[i]) for i in ranked[::-1][:40]],
            "legitimate": [str(words[i]) for i in ranked[:40]],
        },
    }  # fmt: skip
    RESULTS.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")

    # Private: excerpts of real emails, for reading by hand. The folder is ignored by git.
    rng = np.random.default_rng(SEED)
    unseen = [m for m in kept if m.split in {"unseen", "holdout"}]
    kinds = {
        "hybrid false alarm": [m for m in unseen if not m.phishing and m.hybrid >= HIGH],
        "model false alarm": [m for m in unseen if not m.phishing and m.value >= limit],
        "missed phishing": [m for m in unseen if m.phishing and m.hybrid < HIGH],
    }
    ERRORS.write_text(json.dumps({
        kind: {"count": len(found), "sample": [
            {"source": found[i].source, "score": found[i].score, "odds": found[i].value,
             "rules": found[i].rules, "english": found[i].english,
             "words": found[i].words[:400]}
            for i in rng.permutation(len(found))[:40]]}
        for kind, found in kinds.items()}, indent=1), encoding="utf-8")  # fmt: skip
    for split, rows in tests.items():
        for source, row in rows.items():
            print(split, source, row["emails"], *(
                f"{k}: {row[k].get('recall', '-')}/{row[k].get('false_positive_rate', '-')}"
                for k in ("rules", "model", "hybrid")))  # fmt: skip


if __name__ == "__main__":
    main()
