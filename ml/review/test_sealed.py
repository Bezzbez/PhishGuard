import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "evaluation"))

from run_sealed import summarize, without_copies


def row(risk: str, language: str = "en") -> dict[str, object]:
    return {"risk": risk, "rules": ["a"], "language": language, "year": "2026"}


def test_counts_emails_and_templates() -> None:
    rows = [row("HIGH"), row("LOW"), row("MEDIUM", "fr"), row("CRITICAL")]
    found = summarize(rows, [1, 1, 2, 3])
    assert (found["all"]["flagged"]["count"], found["all"]["flagged"]["of"]) == (2, 4)
    assert found["all"]["medium_or_higher"]["count"] == 3
    # The first email of a template stands for all of them.
    assert (found["one_per_template"]["flagged"]["count"]) == 2
    assert found["one_per_template"]["flagged"]["of"] == 3
    assert found["by_language"]["fr"]["flagged"]["count"] == 0
    assert found["largest_templates"][0] == 2


def test_copies_differ_only_in_headers_and_spaces() -> None:
    mails = {"a": b"To: x\n\nHello  you", "b": b"To: y\r\n\r\nHello you", "c": b"To: x\n\nBye"}
    assert len(without_copies(mails)) == 2
