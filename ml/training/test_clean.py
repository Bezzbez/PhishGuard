"""The model must learn from wording, not from traces of where an email was collected."""

import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "backend")]

from clean import clean_words  # noqa: E402


def test_keeps_only_the_wording() -> None:
    body = (
        "Dear customer,\n"
        "Your account 88213 was suspended on Monday, 12 March 2024.\n"
        "Visit https://login.example.com/x?y=1 or www.example.test, or write to help@example.com.\n"
    )
    words = clean_words("Urgent: verify", body)
    assert " ".join(words) == (
        "urgent verify dear customer your account was suspended on visit or or write to"
    )


def test_drops_quotes_signature_and_list_footer() -> None:
    body = (
        "See my answer below.\n"
        "On Tue, Alex Example wrote:\n"
        "> old text\n"
        "_______________________________________________\n"
        "Example mailing list\n"
        "To unsubscribe click here\n"
        "-- \n"
        "Alex, Example Corp\n"
    )
    assert clean_words("", body) == ["see", "my", "answer", "below"]


def test_drops_names_of_the_collections() -> None:
    assert clean_words("Enron meeting", "monkey jose hello") == ["meeting", "hello"]


def test_undoes_foreign_look_alike_letters() -> None:
    assert clean_words("", "ver\u0456fy your p\u0430ssword") == ["verify", "your", "password"]


def test_long_hostile_text_is_fast() -> None:
    for text in ("a." * 200_000, "on " * 200_000, "a@" * 200_000, "-" * 400_000):
        start = time.perf_counter()
        clean_words("", text)
        assert time.perf_counter() - start < 1
