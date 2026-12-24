from compare import compare


def test_counts_agreement_and_flags_separately() -> None:
    key = {
        "a": {"source": "x", "original_label": "phishing"},
        "b": {"source": "x", "original_label": "phishing"},
        "c": {"source": "y", "original_label": "legitimate"},
    }
    answers = {
        "a": {"label": "PHISHING"},
        "b": {"label": "SPAM_NON_PHISHING"},
        "c": {"label": "LEGITIMATE"},
    }
    report = compare(answers, key, {"a": "HIGH", "b": "LOW", "c": "MEDIUM"})
    assert report["labels_confirmed"]["count"] == 2
    assert report["sources"]["x"]["confirmed"]["rate"] == 0.5
    assert report["rules_flagged"]["original"]["phishing"]["rate"] == 0.5
    assert report["rules_flagged"]["reviewer"]["PHISHING"]["rate"] == 1.0
    assert report["rules_flagged"]["both_agree"]["LEGITIMATE"]["count"] == 0
