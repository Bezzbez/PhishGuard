import csv
import io
import itertools
import threading
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.admin import connect
from app.db.models import AuditEvent, Role, WorkerStatus
from app.db.session import make_sessions
from app.services import stats, status
from app.services.stats import Period
from app.settings import Settings
from app.worker.run import serve
from tests.conftest import MakeClient, examine
from tests.helpers import email
from tests.test_history import PHISHING

API = "/api/v1"
TODAY = datetime.now(UTC).date()


def at(settings: Settings, analysis_id: str, when: datetime) -> None:
    # The app itself may not change a saved analysis.
    with connect(settings.database_url(owner=True)) as db:
        db.execute("UPDATE analyses SET created_at = %s WHERE id = %s", (when, analysis_id))


def read(client: TestClient, **params: str | int) -> dict[str, object]:
    response = client.get(f"{API}/stats", params=params)
    assert response.status_code == 200, response.text
    body: dict[str, object] = response.json()
    return body


def test_an_empty_dashboard_has_zeros_and_no_gaps(make_client: MakeClient) -> None:
    found = read(make_client(Role.ANALYST))
    assert found["last_day"] == str(TODAY)
    assert found["first_day"] == str(TODAY - timedelta(days=29))
    assert found["unit"] == "day"
    assert len(found["columns"]) == 30  # type: ignore[arg-type]
    assert set(found["counts"].values()) == {0}  # type: ignore[attr-defined]
    assert found["rules"] == found["domains"] == []
    assert found["open_cases"] == {
        "counts": {"NEW": 0, "UNDER_REVIEW": 0, "REVIEWED": 0},
        "recent": [],
    }


def test_the_numbers_come_from_the_saved_analyses(make_client: MakeClient, db: Session) -> None:
    client = make_client(Role.ANALYST)
    bad = examine(client, PHISHING)
    examine(client, PHISHING + b"\n")
    good = examine(client, email("See you on Thursday."))
    client.post(f"{API}/analyses/{bad['id']}/verdicts", json={"kind": "spam", "reason": "ad"})
    client.post(f"{API}/analyses/{good['id']}/verdicts", json={"kind": "phishing", "reason": "x"})
    client.post(f"{API}/analyses/{good['id']}/verdicts", json={"kind": "legitimate", "reason": "x"})
    client.post(f"{API}/cases", json={"title": "One", "analysis_ids": [bad["id"]]})

    found: dict[str, object] = read(client)
    counts = found["counts"]
    assert isinstance(counts, dict)
    assert counts["CRITICAL"] == 2
    assert sum(counts.values()) == 3
    columns = found["columns"]
    assert isinstance(columns, list)
    assert columns[-1]["counts"] == counts
    rules = {r["rule_id"]: r["emails"] for r in found["rules"]}  # type: ignore[attr-defined]
    expected = {f["rule_id"] for f in bad["result"]["findings"]}
    assert rules
    assert set(rules) <= expected
    assert rules["url_lookalike_domain"] == 2
    assert found["domains"] == [{"domain": "paypa1[.]test", "emails": 2}]
    # Only the newest verdict on an email counts.
    assert found["agreement"] == {
        "judged": 2, "agreed": 1, "unsure": 0, "missed": 0, "false_alarms": 1,
    }  # fmt: skip
    cases = found["open_cases"]
    assert isinstance(cases, dict)
    assert cases["counts"]["NEW"] == 1
    assert cases["recent"][0]["title"] == "One"


def test_only_the_chosen_days_count_in_utc(make_client: MakeClient, settings: Settings) -> None:
    client = make_client(Role.ANALYST)
    first, last = (examine(client, email(f"Hello {i}"))["id"] for i in range(2))
    at(settings, first, datetime(2026, 3, 1, 0, 0, tzinfo=UTC))
    at(settings, last, datetime(2026, 3, 31, 23, 59, 59, tzinfo=UTC))
    march = read(client, first_day="2026-03-01", last_day="2026-03-31")
    columns = march["columns"]
    assert isinstance(columns, list)
    assert [sum(c["counts"].values()) for c in columns] == [1, *[0] * 29, 1]
    inner = read(client, first_day="2026-03-02", last_day="2026-03-30")
    assert sum(inner["counts"].values()) == 0  # type: ignore[attr-defined]


def test_the_chart_gets_each_email_without_its_content(make_client: MakeClient) -> None:
    client = make_client(Role.ANALYST)
    bad = examine(client, PHISHING)
    good = examine(client, email("See you on Thursday."))
    client.post(f"{API}/analyses/{bad['id']}/verdicts", json={"kind": "phishing", "reason": "x"})
    found = read(client)
    assert found["emails"] == [
        {
            "id": item["id"],
            "day": str(TODAY),
            "risk_class": item["result"]["risk_class"],
            "score": item["result"]["score"],
            "decided": item is bad,
        }
        for item in (bad, good)
    ]
    assert found["thresholds"] == bad["result"]["thresholds"]
    # Longer periods and busy ones are drawn as bars.
    assert read(client, first_day=str(TODAY - timedelta(days=200)))["emails"] is None


def test_too_many_emails_are_not_sent_one_by_one(
    make_client: MakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = make_client(Role.ANALYST)
    assert read(client)["emails"] == []
    examine(client, PHISHING)
    monkeypatch.setattr(stats, "MAX_LINES", 0)
    found = read(client)
    assert found["emails"] is None
    assert sum(found["counts"].values()) == 1  # type: ignore[attr-defined]


def test_the_queue_holds_only_emails_that_nobody_decided_on(make_client: MakeClient) -> None:
    client = make_client(Role.ANALYST)
    old, new = (examine(client, PHISHING + b"\n" * i)["id"] for i in range(2))
    examine(client, email("See you on Thursday."))
    waiting = {"undecided": True, "risk": ["CRITICAL", "HIGH"], "sort": "newest"}

    def queue(who: TestClient) -> list[str]:
        page = who.get(f"{API}/analyses", params=waiting).json()
        assert page["total"] == len(page["items"])
        return [item["id"] for item in page["items"]]

    assert queue(client) == [new, old]
    verdict = {"kind": "unsure", "reason": "Someone else should look."}
    assert client.post(f"{API}/analyses/{new}/verdicts", json=verdict).status_code < 300
    assert queue(client) == [old]
    # A viewer sees nothing that is not shared.
    assert queue(make_client(Role.VIEWER)) == []


@pytest.mark.parametrize(
    ("first", "last", "unit", "starts"),
    [
        (date(2026, 3, 1), date(2026, 3, 31), "day", 31),
        # A quarter still has one bar per day.
        (date(2026, 7, 1), date(2026, 9, 30), "day", 92),
        # Sunday 1 March belongs to a week that starts before the period.
        (date(2026, 3, 1), date(2026, 6, 7), "week", 15),
        (date(2026, 1, 15), date(2026, 12, 31), "month", 12),
        (date(2024, 2, 29), date(2024, 2, 29), "day", 1),
    ],
)
def test_columns_cover_the_period_exactly(first: date, last: date, unit: str, starts: int) -> None:
    columns = stats._columns({}, Period(first, last))
    assert stats._unit(Period(first, last).days) == unit
    assert len(columns) == starts
    assert (columns[0].first_day, columns[-1].last_day) == (first, last)
    for before, after in itertools.pairwise(columns):
        assert after.first_day == before.last_day + timedelta(days=1)


@pytest.mark.parametrize(
    "params",
    [
        {"first_day": "2026-03-02", "last_day": "2026-03-01"},
        {"first_day": "2000-01-01", "last_day": "2026-01-01"},
        {"last_day": "0001-01-02"},
        {"last_day": "9999-12-31"},
        {"first_day": "yesterday"},
    ],
)
def test_impossible_periods_are_refused(make_client: MakeClient, params: dict[str, str]) -> None:
    assert make_client(Role.ANALYST).get(f"{API}/stats", params=params).status_code == 422


def test_a_rule_that_no_longer_exists_is_still_counted(
    make_client: MakeClient, settings: Settings
) -> None:
    client = make_client(Role.ANALYST)
    examine(client, PHISHING)
    with connect(settings.database_url(owner=True)) as db:
        db.execute(
            "UPDATE findings SET rule_id = 'an_old_rule' WHERE rule_id = 'url_lookalike_domain'"
        )
    rules = read(client)["rules"]
    assert isinstance(rules, list)
    old = next(r for r in rules if r["rule_id"] == "an_old_rule")
    assert old["category"] is None
    assert old["title"] == "Link domain resembles a brand"


def test_the_export_holds_the_same_numbers(make_client: MakeClient, db: Session) -> None:
    client = make_client(Role.ANALYST)
    examine(client, PHISHING)
    response = client.get(f"{API}/exports/stats")
    rows = list(csv.DictReader(io.StringIO(response.text.removeprefix("\ufeff"))))
    critical = [r for r in rows if r["name"] == "CRITICAL"]
    assert sum(int(r["emails"]) for r in critical if r["what"] == "emails by class") == 1
    assert sum(int(r["emails"]) for r in critical if r["what"] == "emails by day and class") == 1
    assert {"what": "suspicious link domain", "name": "paypa1[.]test"}.items() <= next(
        r for r in rows if r["what"] == "suspicious link domain"
    ).items()
    assert db.scalar(select(AuditEvent).where(AuditEvent.action == "stats.exported"))


def test_status_tells_whether_the_worker_runs(make_client: MakeClient, db: Session) -> None:
    client = make_client(Role.ADMINISTRATOR)
    client.post(
        f"{API}/analyses", content=PHISHING, headers={"Content-Type": "application/octet-stream"}
    )
    found = client.get(f"{API}/status").json()
    assert (found["worker_running"], found["worker_seen_at"]) == (False, None)
    assert found["waiting"] == 1
    assert found["model_version"] is None
    status.beat(db)
    status.beat(db)
    assert client.get(f"{API}/status").json()["worker_running"] is True
    db.execute(update(WorkerStatus).values(seen_at=datetime.now(UTC) - timedelta(minutes=1)))
    db.commit()
    assert client.get(f"{API}/status").json()["worker_running"] is False


def test_the_worker_says_that_it_is_alive(settings: Settings, db: Session) -> None:
    stop = threading.Event()
    sessions = make_sessions(settings.database_url())
    worker = threading.Thread(target=serve, args=(sessions, settings, stop))
    worker.start()
    try:
        for _ in range(100):
            if status.read(db).worker_running:
                break
            db.rollback()
            stop.wait(0.1)
        assert status.read(db).worker_running
    finally:
        stop.set()
        worker.join()
        sessions.kw["bind"].dispose()
