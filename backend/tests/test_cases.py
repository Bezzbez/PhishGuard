import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.admin import connect
from app.db.models import Analysis, AuditEvent, Role, User
from app.services.analyses import delete_expired
from app.settings import Settings
from tests.conftest import MakeClient, add_user, examine, sign_in
from tests.helpers import email

API = "/api/v1"
SAMPLES = Path(__file__).parents[2] / "samples"
PHISHING = (SAMPLES / "phishing/credential-paypal.eml").read_bytes()


def new_case(client: TestClient, *analyses: str, title: str = "Fake alerts") -> str:
    body = {"title": title, "analysis_ids": analyses}
    response = client.post(f"{API}/cases", json=body)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def read(client: TestClient, case_id: str) -> Any:
    response = client.get(f"{API}/cases/{case_id}")
    assert response.status_code == 200, response.text
    return response.json()


def user_id(db: Session, role: Role) -> str:
    return str(db.scalar(select(User.id).where(User.email == f"{role.value}@example.com")))


def test_a_case_from_start_to_reopening(make_client: MakeClient, db: Session) -> None:
    client = make_client(Role.ANALYST)
    first, second = examine(client, PHISHING), examine(client, email(Subject="Lunch"))
    case_id = new_case(client, second["id"], second["id"])
    url = f"{API}/cases/{case_id}"
    assert client.put(f"{url}/analyses/{first['id']}").status_code == 204
    me = user_id(db, Role.ANALYST)
    assert client.patch(url, json={"assignee_id": me}).status_code == 204
    assert client.post(f"{url}/notes", json={"text": " Two people clicked. "}).status_code == 204
    for status in ("UNDER_REVIEW", "REVIEWED", "CLOSED", "UNDER_REVIEW"):
        assert client.patch(url, json={"status": status}).status_code == 204

    case = read(client, case_id)
    assert (case["number"], case["status"]) == (1, "UNDER_REVIEW")
    assert case["assignee"]["name"] == "Test analyst"
    assert case["top_risk"] == "CRITICAL"
    assert case["analysis_count"] == 2
    # The most dangerous email comes first.
    assert [a["id"] for a in case["analyses"]] == [first["id"], second["id"]]
    assert [n["text"] for n in case["notes"]] == ["Two people clicked."]
    assert [e["action"] for e in case["events"]][::-1] == [
        "created", "analysis_added", "analysis_added", "assigned", "note_added",
        *["status_changed"] * 4,
    ]  # fmt: skip
    assert case["events"][0]["before"] == "CLOSED"
    assert case["events"][5]["person"] == "Test analyst"
    assert client.get(f"{API}/analyses/{first['id']}").json()["cases"][0]["number"] == 1


def test_a_status_cannot_be_skipped(make_client: MakeClient) -> None:
    client = make_client(Role.ANALYST)
    url = f"{API}/cases/{new_case(client)}"
    for status in ("REVIEWED", "CLOSED"):
        assert client.patch(url, json={"status": status}).status_code == 409
    # Two people press the same button: the second request changes nothing.
    for _ in range(2):
        assert client.patch(url, json={"status": "UNDER_REVIEW"}).status_code == 204
    assert client.patch(url, json={"status": "NEW"}).status_code == 409
    assert len(client.get(url).json()["events"]) == 2


def test_a_closed_case_does_not_change(make_client: MakeClient, db: Session) -> None:
    client = make_client(Role.ANALYST)
    analysis = examine(client, PHISHING)["id"]
    url = f"{API}/cases/{new_case(client, analysis)}"
    for status in ("UNDER_REVIEW", "REVIEWED", "CLOSED"):
        client.patch(url, json={"status": status})
    before = client.get(url).json()
    assert client.patch(url, json={"title": "x"}).status_code == 409
    assert client.patch(url, json={"assignee_id": None}).status_code == 409
    assert client.post(f"{url}/notes", json={"text": "x"}).status_code == 409
    assert client.put(f"{url}/analyses/{analysis}").status_code == 409
    assert client.delete(f"{url}/analyses/{analysis}").status_code == 409
    assert client.get(url).json() == before
    # A finished case can still be shown to someone.
    add_user(db, Role.VIEWER)
    viewer = {"user_id": user_id(db, Role.VIEWER)}
    assert client.post(f"{url}/shares", json=viewer).status_code == 204


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"title": None},
        {"title": "  "},
        {"title": "\0"},
        {"title": "x" * 201},
        {"title": "a", "status": "CLOSED"},
        {"status": "DONE"},
        {"owner": "me"},
        {"assignee_id": str(uuid.uuid4())},
    ],
)
def test_bad_changes_are_refused(make_client: MakeClient, body: dict[str, object]) -> None:
    client = make_client(Role.ANALYST)
    case_id = new_case(client)
    assert client.patch(f"{API}/cases/{case_id}", json=body).status_code == 422
    assert read(client, case_id)["title"] == "Fake alerts"


def test_only_people_who_can_work_on_a_case_are_assigned(
    make_client: MakeClient, db: Session
) -> None:
    client = make_client(Role.ANALYST)
    url = f"{API}/cases/{new_case(client)}"
    viewer = add_user(db, Role.VIEWER)
    gone = add_user(db, Role.ANALYST, "gone@example.com")
    gone.is_active = False
    db.commit()
    for person in (viewer, gone):
        assert client.patch(url, json={"assignee_id": str(person.id)}).status_code == 422
    names = [(p["name"], p["role"]) for p in client.get(f"{API}/people").json()]
    assert names == [("Test analyst", "analyst"), ("Test viewer", "viewer")]
    assert "@" not in client.get(f"{API}/people").text


def test_hostile_text_is_stored_as_text(make_client: MakeClient) -> None:
    client = make_client(Role.ANALYST)
    text = "<script>alert(1)</script> '; DROP TABLE cases; -- \u202e"
    case_id = new_case(client, title=text)
    client.post(f"{API}/cases/{case_id}/notes", json={"text": text + "\0"})
    case = read(client, case_id)
    assert case["title"] == text
    assert case["notes"][0]["text"] == text
    broken = client.post(
        f"{API}/cases",
        content=b'{"title": "\\ud800"}',
        headers={"Content-Type": "application/json"},
    )
    assert broken.status_code == 422


def shared_ids(viewer: TestClient, what: str) -> list[str]:
    return [i["id"] for i in viewer.get(f"{API}/{what}").json()["items"]]


def test_a_viewer_reaches_only_what_is_shared(make_client: MakeClient, db: Session) -> None:
    analyst, viewer = make_client(Role.ANALYST), make_client(Role.VIEWER)
    add_user(db, Role.VIEWER, "other@example.com")
    other = make_client()
    sign_in(other, "other@example.com")
    alone, inside, hidden = (examine(analyst, email(Subject=s))["id"] for s in "abc")
    case, secret = new_case(analyst, inside), new_case(analyst, inside, hidden)
    body = {"user_id": user_id(db, Role.VIEWER)}
    assert shared_ids(viewer, "analyses") == shared_ids(viewer, "cases") == []

    for _ in range(2):
        assert analyst.post(f"{API}/analyses/{alone}/shares", json=body).status_code == 204
        assert analyst.post(f"{API}/cases/{case}/shares", json=body).status_code == 204
    assert set(shared_ids(viewer, "analyses")) == {alone, inside}
    assert shared_ids(viewer, "cases") == [case]
    assert viewer.get(f"{API}/analyses/{inside}").status_code == 200
    assert viewer.get(f"{API}/analyses/{hidden}").status_code == 404
    assert viewer.get(f"{API}/cases/{secret}").status_code == 404
    assert viewer.get(f"{API}/analyses?q=c").json()["total"] == 0
    # Another viewer gained nothing.
    assert shared_ids(other, "analyses") == shared_ids(other, "cases") == []

    # The viewer does not learn about the secret case or about other readers.
    assert [c["id"] for c in viewer.get(f"{API}/analyses/{inside}").json()["cases"]] == [case]
    assert viewer.get(f"{API}/analyses/{alone}").json()["shared_with"] == []
    seen = read(viewer, case)
    assert seen["shared_with"] == seen["next_statuses"] == []
    assert "shared" not in [e["action"] for e in seen["events"]]
    assert [p["name"] for p in read(analyst, case)["shared_with"]] == ["Test viewer"]

    # Reading is all they may do.
    assert viewer.post(f"{API}/cases/{case}/notes", json={"text": "x"}).status_code == 403
    assert viewer.patch(f"{API}/cases/{case}", json={"status": "CLOSED"}).status_code == 403

    # Taking an email out of the case, or ending the sharing, works at once.
    analyst.delete(f"{API}/cases/{case}/analyses/{inside}")
    assert viewer.get(f"{API}/analyses/{inside}").status_code == 404
    analyst.delete(f"{API}/cases/{case}/shares/{body['user_id']}")
    analyst.delete(f"{API}/analyses/{alone}/shares/{body['user_id']}")
    assert shared_ids(viewer, "analyses") == shared_ids(viewer, "cases") == []


def test_only_active_viewers_can_be_given_access(make_client: MakeClient, db: Session) -> None:
    client = make_client(Role.ANALYST)
    case, analysis = new_case(client), examine(client, PHISHING)["id"]
    gone = add_user(db, Role.VIEWER)
    gone.is_active = False
    db.commit()
    for person in (str(gone.id), user_id(db, Role.ANALYST), str(uuid.uuid4())):
        for url in (f"{API}/cases/{case}/shares", f"{API}/analyses/{analysis}/shares"):
            assert client.post(url, json={"user_id": person}).status_code == 422


@pytest.fixture
def three_cases(make_client: MakeClient, db: Session) -> TestClient:
    client = make_client(Role.ANALYST)
    for title in ("Parcel scam", "100% refund", "Fake invoice"):
        new_case(client, title=title)
    ids = [c["id"] for c in client.get(f"{API}/cases").json()["items"]]
    client.patch(f"{API}/cases/{ids[2]}", json={"status": "UNDER_REVIEW"})
    client.patch(f"{API}/cases/{ids[1]}", json={"assignee_id": user_id(db, Role.ANALYST)})
    return client


@pytest.mark.parametrize(
    ("query", "titles"),
    [
        # The last changed case comes first.
        ("", ["100% refund", "Parcel scam", "Fake invoice"]),
        ("?q=SCAM", ["Parcel scam"]),
        ("?q=%23 3", []),
        ("?q=%233", ["Fake invoice"]),
        ("?q=3", ["Fake invoice"]),
        ("?q=0%25", ["100% refund"]),
        ("?q=%C2%B2", []),
        ("?q=99999999999999999999999", []),
        ("?status=NEW", ["100% refund", "Fake invoice"]),
        ("?status=NEW&status=UNDER_REVIEW&limit=1&offset=1", ["Parcel scam"]),
        ("?mine=true", ["100% refund"]),
    ],
)
def test_finding_cases(three_cases: TestClient, query: str, titles: list[str]) -> None:
    page = three_cases.get(f"{API}/cases{query}").json()
    assert [c["title"] for c in page["items"]] == titles


def test_analyses_in_an_open_case_do_not_expire(
    make_client: MakeClient, db: Session, settings: Settings
) -> None:
    client = make_client(Role.ANALYST)
    kept, closed, loose = (examine(client, email(Subject=s))["id"] for s in "abc")
    open_case, closed_case = new_case(client, kept), new_case(client, closed)
    new_case(client)
    for status in ("UNDER_REVIEW", "REVIEWED", "CLOSED"):
        client.patch(f"{API}/cases/{closed_case}", json={"status": status})
    with connect(settings.database_url(owner=True)) as owner:
        owner.execute("UPDATE analyses SET created_at = %s", [datetime.now(UTC) - timedelta(181)])
    assert delete_expired(db, 180) == 2
    assert [str(i) for i in db.scalars(select(Analysis.id))] == [kept]
    assert client.get(f"{API}/analyses/{loose}").status_code == 404
    assert read(client, open_case)["analysis_count"] == 1
    newest = read(client, closed_case)["events"][0]
    assert (newest["action"], newest["actor"]) == ("analysis_expired", None)


def test_a_case_remembers_a_deleted_analysis(make_client: MakeClient) -> None:
    client = make_client(Role.ANALYST)
    analysis = examine(client, PHISHING)["id"]
    case_id = new_case(client, analysis)
    assert client.delete(f"{API}/analyses/{analysis}").status_code == 204
    case = read(client, case_id)
    assert case["analyses"] == []
    assert case["events"][0]["action"] == "analysis_deleted"


Judge = Callable[[bytes, str], str]


@pytest.fixture
def judge(make_client: MakeClient) -> Judge:
    client = make_client(Role.ANALYST)

    def run(data: bytes, kind: str) -> str:
        analysis = examine(client, data)["id"]
        body = {"kind": kind, "reason": f"because {kind}"}
        url = f"{API}/analyses/{analysis}/verdicts"
        assert client.post(url, json=body).status_code == 204
        return str(analysis)

    return run


def test_a_verdict_never_changes_the_analysis(make_client: MakeClient, judge: Judge) -> None:
    client = make_client(Role.ANALYST)
    before = examine(client, PHISHING)
    judge(PHISHING, "legitimate")
    judge(PHISHING, "phishing")
    after = client.get(f"{API}/analyses/{before['id']}").json()
    assert after["result"] == before["result"]
    assert [v["kind"] for v in after["verdicts"]] == ["phishing", "legitimate"]
    assert after["verdicts"][0]["author"] == "Test analyst"


def test_every_list_shows_the_newest_decision(
    make_client: MakeClient, judge: Judge, db: Session
) -> None:
    analyst, viewer = make_client(Role.ANALYST), make_client(Role.VIEWER)
    judge(PHISHING, "phishing")
    judged = judge(PHISHING, "legitimate")
    open_one = examine(analyst, email(Subject="nobody looked"))["id"]
    case = new_case(analyst, judged, open_one)
    want = {judged: "legitimate", open_one: None}

    def decisions(items: list[dict[str, Any]]) -> dict[str, str | None]:
        return {i["id"]: i["decision"] for i in items}

    assert decisions(analyst.get(f"{API}/analyses").json()["items"]) == want
    assert decisions(analyst.get(f"{API}/cases/{case}").json()["analyses"]) == want
    alarms = analyst.get(f"{API}/disagreements?kind=false_alarm").json()["items"]
    assert decisions([a["analysis"] for a in alarms]) == {judged: "legitimate"}

    # A viewer sees it only for what is shared with them.
    assert viewer.get(f"{API}/analyses").json()["items"] == []
    body = {"user_id": user_id(db, Role.VIEWER)}
    assert analyst.post(f"{API}/analyses/{judged}/shares", json=body).status_code == 204
    assert decisions(viewer.get(f"{API}/analyses").json()["items"]) == {judged: "legitimate"}


def test_the_disagreement_report(make_client: MakeClient, judge: Judge) -> None:
    client = make_client(Role.ANALYST)
    empty = client.get(f"{API}/disagreements").json()
    assert empty["judged"] == 0
    other = PHISHING.replace(b"\nSubject:", b"\nX-Copy: 1\nSubject:")
    # The analyst changed their mind, so only the second verdict counts.
    judge(PHISHING, "phishing")
    alarm = judge(PHISHING, "legitimate")
    judge(other, "spam")
    missed = judge(email(Subject="a"), "phishing")
    judge(email(Subject="b"), "legitimate")
    judge(email(Subject="c"), "unsure")
    examine(client, email(Subject="nobody looked"))

    report = client.get(f"{API}/disagreements").json()
    counts = [report[k] for k in ("judged", "agreed", "unsure", "missed", "false_alarms")]
    assert counts == [5, 1, 1, 1, 2]
    assert [i["analysis"]["id"] for i in report["items"]] == [missed]
    assert report["items"][0]["verdict"]["reason"] == "because phishing"
    alarms = client.get(f"{API}/disagreements?kind=false_alarm").json()["items"]
    assert [a["verdict"]["kind"] for a in alarms] == ["spam", "legitimate"]
    assert alarms[1]["analysis"]["id"] == alarm
    fired = client.get(f"{API}/analyses/{alarm}").json()["result"]["findings"]
    assert {r["rule_id"] for r in report["rules"]} <= {f["rule_id"] for f in fired}
    assert report["rules"][0]["count"] == 2


def test_the_audit_log_holds_no_case_text(make_client: MakeClient, db: Session) -> None:
    client = make_client(Role.ANALYST)
    analysis = examine(client, PHISHING)["id"]
    case_id = new_case(client, analysis, title="ZEBRA")
    client.patch(f"{API}/cases/{case_id}", json={"title": "ZEBRA 2"})
    client.post(f"{API}/cases/{case_id}/notes", json={"text": "ZEBRA"})
    body = {"kind": "phishing", "reason": "ZEBRA"}
    client.post(f"{API}/analyses/{analysis}/verdicts", json=body)
    events = list(db.scalars(select(AuditEvent)))
    assert {"case.created", "case.renamed", "case.note_added", "analysis.judged"} <= {
        e.action for e in events
    }
    assert "ZEBRA" not in str([(e.details, e.object_id) for e in events])
