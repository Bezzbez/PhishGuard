import json
from math import comb
from pathlib import Path
from typing import Any

import pytest

from app.db.models import Role
from app.engine.config import load_config
from app.engine.models import Category
from app.engine.scoring.catalog import CATALOG
from app.services import quality
from app.services.quality import load_quality
from tests.conftest import MakeClient, examine
from tests.helpers import email
from tests.test_history import PHISHING

API = "/api/v1"
RESULTS = Path(__file__).parents[2] / "ml" / "evaluation" / "results"
MEASURED = load_quality()


def result(name: str) -> dict[str, Any]:
    found: dict[str, Any] = json.loads((RESULTS / f"{name}.json").read_text(encoding="utf-8"))
    return found


def test_the_rules_come_with_their_weight_and_their_meaning(make_client: MakeClient) -> None:
    found = make_client(Role.ANALYST).get(f"{API}/rules").json()
    config = load_config()
    assert found["version"] == config.version
    assert found["emails"] == 0
    assert found["thresholds"] == {"medium": 20, "high": 45, "critical": 70}
    assert found["category_limits"]["sender"] == config.category_caps[Category.SENDER]
    assert {r["id"]: r["weight"] for r in found["rules"]} == {
        rule_id: rule.weight for rule_id, rule in config.rules.items()
    }
    for rule in found["rules"]:
        assert rule["title"] == CATALOG[rule["id"]].title
        assert rule["description"]
        assert rule["use"] == {
            "emails": 0, "judged": 0, "unsure": 0, "missed": 0, "false_alarms": 0,
        }  # fmt: skip


def test_a_rule_counts_emails_and_the_newest_verdict(make_client: MakeClient) -> None:
    client = make_client(Role.ANALYST)
    first, second, third = (examine(client, PHISHING + b"\n" * n) for n in range(3))
    quiet = examine(client, email("See you on Thursday.", Reply_To="b@other.test"))

    def judge(analysis: dict[str, object], kind: str) -> None:
        body = {"json": {"kind": kind, "reason": "x"}}
        path = f"{API}/analyses/{analysis['id']}/verdicts"
        assert client.post(path, **body).status_code == 204

    judge(first, "spam")
    judge(first, "phishing")
    judge(second, "legitimate")
    judge(third, "unsure")
    judge(quiet, "phishing")

    found = client.get(f"{API}/rules").json()
    assert found["emails"] == 4
    use = {r["id"]: r["use"] for r in found["rules"]}
    fired = {
        f["rule_id"]
        for f in client.get(f"{API}/analyses/{first['id']}").json()["result"]["findings"]
    }
    alone = fired - {"sender_reply_to_mismatch"}
    assert alone
    for rule_id in alone:
        assert use[rule_id] == {
            "emails": 3, "judged": 3, "unsure": 1, "missed": 0, "false_alarms": 1,
        }  # fmt: skip
    assert use["sender_reply_to_mismatch"]["missed"] == 1
    other = client.get(f"{API}/analyses/{quiet['id']}").json()["result"]["findings"]
    matched = fired | {f["rule_id"] for f in other}
    assert {rule_id for rule_id, u in use.items() if u["emails"]} == matched


def test_a_viewer_reads_the_rules_without_counts(make_client: MakeClient) -> None:
    examine(make_client(Role.ANALYST), PHISHING)
    found = make_client(Role.VIEWER).get(f"{API}/rules").json()
    assert found["emails"] is None
    assert len(found["rules"]) == len(CATALOG)
    assert all(rule["use"] is None and rule["weight"] >= 0 for rule in found["rules"])


def test_quality_says_whether_the_current_rules_were_measured(
    make_client: MakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = make_client(Role.VIEWER)
    found = client.get(f"{API}/quality").json()
    versions = {test["rules_version"] for test in found["tests"]}
    assert found["current_rules"] == load_config().version
    assert found["current_measured"] is (load_config().version in versions)
    newer = MEASURED.tests[0].model_copy(update={"rules_version": load_config().version})
    changed = MEASURED.model_copy(update={"tests": (newer, *MEASURED.tests[1:])})
    monkeypatch.setattr("app.api.detection.load_quality", lambda: changed)
    assert client.get(f"{API}/quality").json()["current_measured"] is True


def test_the_published_numbers_are_the_measured_ones() -> None:
    tests = {(t.id, t.kind): t for t in MEASURED.tests}
    assert len(tests) == len(MEASURED.tests)
    for (name, kind), test in tests.items():
        if name in {"dev", "holdout", "final"}:
            saved = json.loads((RESULTS / f"rules-{name}.json").read_text(encoding="utf-8"))
            counts = saved["summary"]["confusion"]
            hit, miss = ("tp", "fn") if kind == "phishing" else ("fp", "tn")
            assert (test.flagged, test.emails) == (counts[hit], counts[hit] + counts[miss])
            assert test.rules_version == saved["rules_config"]
    english = result("rules-2026.12.23-2-approved-samples")["phishplens_legitimate_english"]
    everyday = tests["everyday", "normal"]
    assert everyday.emails == english["emails"]
    assert everyday.flagged == english[everyday.rules_version]["flagged"]
    small = f"Of {everyday.emails} modern everyday emails, {everyday.flagged} were flagged"
    assert small in tests["final", "normal"].about


def test_the_newest_test_is_split_as_measured() -> None:
    saved = json.loads((RESULTS / "rules-sealed.json").read_text(encoding="utf-8"))
    first = MEASURED.tests[0]
    share = saved["all"]["flagged"]
    assert (first.id, first.rules_version) == ("sealed", saved["rules_config"])
    assert (first.flagged, first.emails, list(first.interval)) == (
        share["count"], share["of"], share["interval"],
    )  # fmt: skip
    assert f"{saved['one_per_template']['flagged']['rate']:.1%}" in first.about
    assert {k.value: v for k, v in MEASURED.ratings.items()} == saved["classes"]
    names = {"English": "en", "French": "fr", "Other languages": "other",
             "Too short to tell": "too short"}  # fmt: skip
    assert {names[part.name] for part in MEASURED.languages} == set(saved["by_language"])
    for part in MEASURED.languages:
        share = saved["by_language"][names[part.name]]["flagged"]
        assert (part.flagged, part.emails, list(part.interval)) == (
            share["count"], share["of"], share["interval"],
        )  # fmt: skip


def at_most(count: int, total: int, share: float) -> float:
    return sum(comb(total, k) * share**k * (1 - share) ** (total - k) for k in range(count + 1))


@pytest.mark.parametrize("part", [*MEASURED.tests, *MEASURED.languages], ids=lambda p: p.name)
def test_every_interval_is_the_exact_one(part: quality.Measured) -> None:
    """The limits are where chance alone would explain the count in 1 of 40 tests."""

    def solve(count: int, goal: float) -> float:
        low, high = 0.0, 1.0
        for _ in range(40):
            middle = (low + high) / 2
            low, high = (
                (middle, high) if at_most(count, part.emails, middle) > goal else (low, middle)
            )
        return round(low, 3)

    expected = (
        solve(part.flagged - 1, 0.975) if part.flagged else 0.0,
        solve(part.flagged, 0.025),
    )
    assert part.interval == expected


def test_the_decision_matches_the_written_one() -> None:
    text = (RESULTS.parents[2] / "docs" / "evaluation" / "DATA_FEASIBILITY.md").read_text(
        encoding="utf-8"
    )
    assert ("# NO-GO" in text) is (not MEASURED.decision.go)
    labels = result("labels-2026-12-23-a")["labels_confirmed"]
    reason = MEASURED.decision.reasons[1].text
    assert f"first {labels['of']} and confirmed {labels['count']} of them" in reason
    assert f"({labels['rate']:.0%})" in reason
    assert not MEASURED.decision.go
    assert any(need.met != "yes" for need in MEASURED.decision.requirements)
