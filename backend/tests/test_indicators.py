"""Indicators, what emails have in common, and the domains that analysts trust."""

import base64
import csv
import io
import threading
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db.admin import connect
from app.db.models import (
    AllowlistEntry,
    Analysis,
    AuditEvent,
    Indicator,
    IndicatorSighting,
    Role,
    User,
)
from app.db.session import Sessions, make_sessions
from app.engine.allowlist import _FROM_VERIFIED, without_trusted
from app.engine.analyze import analyze
from app.engine.config import load_config
from app.engine.headers.rules import sender_hits
from app.engine.models import AnalysisResult, InputType, Known, Limits
from app.engine.parsing.parser import parse_email
from app.engine.scoring.catalog import CATALOG
from app.services import allowlist, indicators
from app.services.errors import InvalidError
from app.settings import Settings
from tests.conftest import MakeClient, add_user, examine
from tests.helpers import email, link, rule_ids
from tests.test_dkim import Key, answering, crlf, key, sign

__all__ = ["key"]  # a fixture, shared with test_dkim.py

API = "/api/v1"
TOMORROW = datetime.now(UTC).date() + timedelta(days=1)


def page(
    url: str, *, text: str = "Open", subject: str = "Thursday", sender: str = "ann@example.org"
) -> bytes:
    body = f'<p>Hi Sam, here is the page.</p><a href="{url}">{text}</a>'
    return email(body, html=True, Subject=subject, From=f"Ann <{sender}>")


def listed(client: TestClient, query: str = "") -> list[Any]:
    response = client.get(f"{API}/indicators{query}")
    assert response.status_code == 200, response.text
    return list(response.json()["items"])


def values(client: TestClient, query: str = "") -> list[str]:
    return [i["value"] for i in listed(client, query)]


def elsewhere(client: TestClient, analysis: dict[str, Any]) -> Any:
    response = client.get(f"{API}/analyses/{analysis['id']}/indicators")
    assert response.status_code == 200, response.text
    return response.json()


def classify(client: TestClient, value: str, how: str, reason: str = "Seen it before") -> None:
    (found,) = [i for i in listed(client, "?limit=100") if i["value"] == value]
    body = {"classification": how, "reason": reason}
    assert client.patch(f"{API}/indicators/{found['id']}", json=body).status_code == 204


def trust(client: TestClient, domain: str, expires_on: date = TOMORROW) -> Any:
    body = {"domain": domain, "reason": "Our mailing service", "expires_on": str(expires_on)}
    return client.post(f"{API}/allowlist", json=body)


def found(raw: bytes, kind: InputType = InputType.EMAIL) -> set[tuple[str, str]]:
    return {(str(f.kind), f.value) for f in indicators.found_in(analyze(raw, kind))}


# --- What is stored ---


def test_an_email_gives_domains_links_senders_and_files() -> None:
    raw = email(
        "Look at https://login.shop.example.net/a and http://192.0.2.7/b",
        attachment=("list.pdf", b"%PDF-1.4 test"),
        Reply_To="Desk <Help@Example.NET>",
    )
    everything = found(raw)
    assert {f for f in everything if f[0] != "file"} == {
        ("domain", "example[.]net"),
        ("domain", "192[.]0[.]2[.]7"),
        ("url", "hxxps://login[.]shop[.]example[.]net/a"),
        ("url", "hxxp://192[.]0[.]2[.]7/b"),
        ("sender", "morgan@example.org"),
        ("sender", "help@example.net"),
    }
    assert [len(v) for k, v in everything if k == "file"] == [64]


def test_pasted_text_gives_links_only() -> None:
    assert found(b"Go to www.shop.test now", InputType.TEXT) == {
        ("domain", "shop[.]test"),
        ("url", "www[.]shop[.]test"),
    }


@pytest.mark.parametrize(
    "raw",
    [
        # Links into the recipient's own organization, and colleagues who write.
        link("https://intranet.example.com/a"),
        email(From="Boss <boss@example.com>", Reply_To="sam@example.com"),
        # Only a finding knows the mailbox when the email was sent as a blind copy.
        email(
            '<a href="https://a.test/#sam@example.com">x</a>',
            html=True,
            To="undisclosed-recipients:;",
            Delivered_To="sam@example.com",
        ),
    ],
)
def test_the_recipient_is_never_an_indicator(raw: bytes) -> None:
    assert not [v for _, v in found(raw) if "example.com" in v or "example[.]com" in v]


SAM = base64.urlsafe_b64encode(b"sam@example.com").decode()


@pytest.mark.parametrize(
    ("url", "stored"),
    [
        ("https://a.test/x#sam@example.com", "hxxps://a[.]test/x#[recipient]"),
        ("https://a.test/x?e=SAM%40example%2Ecom&b=1", "hxxps://a[.]test/x?e=[recipient]&b=1"),
        ("https://a.test/x?u%3Dsam%40example.com", "hxxps://a[.]test/x?u%3D[recipient]"),
        (f"https://a.test/{SAM}/x", "hxxps://a[.]test/[recipient]/x"),
        ("https://sam@example.com@a.test/x", "hxxps://[recipient]@a[.]test/x"),
        ("https://a.test/?org=example.com", "hxxps://a[.]test/?org=[recipient]"),
        # Not the recipient's domain, but the attacker's.
        ("https://example.com.a.test/", "hxxps://example[.]com[.]a[.]test/"),
        ("https://a.test/notexample.com", "hxxps://a[.]test/notexample[.]com"),
        # Encoded twice: it cannot be cut out reliably, so only the domain is stored.
        ("https://a.test/x?e=sam%2540example.com", None),
    ],
)
def test_the_recipient_is_cut_out_of_links(url: str, stored: str | None) -> None:
    urls = [v for kind, v in found(link(url)) if kind == "url"]
    assert urls == ([stored] if stored else [])
    assert ("domain", "a[.]test") in found(link(url))


def test_a_logo_in_the_text_is_not_an_indicator() -> None:
    def related(name: str, data: bytes) -> bytes:
        return (
            b"From: a@example.org\nTo: sam@example.com\nMIME-Version: 1.0\n"
            b'Content-Type: multipart/related; boundary="b"\n\n--b\nContent-Type: text/html\n\n'
            b'<img src="cid:x">\n--b\nContent-Type: image/png\nContent-ID: <x>\n'
            b"Content-Transfer-Encoding: base64\n"
            b'Content-Disposition: inline; filename="%s"\n\n%s\n--b--\n'
            % (name.encode(), base64.b64encode(data))
        )

    assert "file" not in {k for k, _ in found(related("logo.png", b"\x89PNG\r\n\x1a\n1"))}
    # Calling a program inline does not hide it.
    assert "file" in {k for k, _ in found(related("logo.png", b"MZ 1"))}


def test_a_long_name_does_not_store_a_damaged_address() -> None:
    raw = email(From=f"{'x' * 300} <ann@example.org>")
    assert "sender" not in {k for k, _ in found(raw)}


# --- Saving ---


@pytest.fixture
def sessions(settings: Settings) -> Iterator[Sessions]:
    made = make_sessions(settings.database_url())
    yield made
    made.kw["bind"].dispose()


def saved(db: Session, sha256: str = "0" * 64) -> Analysis:
    user = db.scalar(select(User)) or add_user(db, Role.ANALYST)
    analysis = Analysis(
        id=uuid.uuid4(), submitter_id=user.id, created_at=datetime.now(UTC), name="a",
        input_type="email", sha256=sha256, embedded_index=None, fingerprint="", size=1,
        risk_class="LOW", score=0, subject="", sender="", engine_version="", rules_version="",
        result={},
    )  # fmt: skip
    db.add(analysis)
    db.flush()
    return analysis


def many_links(first: int, count: int) -> AnalysisResult:
    urls = range(first, first + count)
    return analyze(email("\n".join(f"https://s{i}.test/{i}" for i in urls)))


def test_two_workers_can_save_the_same_new_indicators(sessions: Sessions, db: Session) -> None:
    add_user(db, Role.ANALYST)
    # Overlapping, in a different order, and new in every round.
    problems: list[Exception] = []
    start = threading.Barrier(4)
    for turn in range(5):
        results = [many_links(turn * 1000 + i * 20, 100) for i in range(4)]

        def work(result: AnalysisResult) -> None:
            try:
                with sessions() as own:
                    analysis = saved(own)
                    start.wait(10)
                    indicators.record(own, analysis, result)
                    own.commit()
            except Exception as error:
                problems.append(error)

        threads = [threading.Thread(target=work, args=(r,)) for r in results]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        assert problems == []
    # 160 different links and domains in each round, and the sender.
    assert db.query(Indicator).count() == 5 * 320 + 1
    # Each of the 20 analyses has its 100 links, their domains and the sender.
    assert db.query(IndicatorSighting).count() == 20 * 201


def test_the_second_worker_waits_for_the_first(sessions: Sessions, db: Session) -> None:
    add_user(db, Role.ANALYST)
    result = many_links(0, 3)
    with sessions() as first, sessions() as second:
        indicators.record(first, saved(first), result)
        analysis = saved(second)
        done = threading.Event()

        def run() -> None:
            indicators.record(second, analysis, result)
            second.commit()
            done.set()

        thread = threading.Thread(target=run)
        thread.start()
        assert not done.wait(0.3)
        first.commit()
        thread.join(10)
        assert done.is_set()
    assert db.query(Indicator).count() == 7
    assert db.query(IndicatorSighting).count() == 14


def test_cleaning_does_not_take_what_another_worker_is_saving(
    sessions: Sessions, db: Session
) -> None:
    add_user(db, Role.ANALYST)
    result = many_links(0, 2)
    old = saved(db)
    indicators.record(db, old, result)
    db.commit()
    db.delete(old)
    db.commit()
    with sessions() as worker, sessions() as cleaner:
        indicators.record(worker, saved(worker), result)
        thread = threading.Thread(target=indicators.forget_unseen, args=(cleaner,))
        thread.start()
        time.sleep(0.2)
        worker.commit()
        thread.join(10)
    assert db.query(IndicatorSighting).count() == 5


def test_500_links_are_saved_quickly(db: Session) -> None:
    raw = email("\n".join(f"https://s{i}.test/{'a' * 330}?e=sam@example.com" for i in range(500)))
    result = analyze(raw)
    assert len(result.urls) == 500
    analysis = saved(db)
    before = time.perf_counter()
    indicators.record(db, analysis, result)
    db.commit()
    assert time.perf_counter() - before < 3
    assert db.query(IndicatorSighting).count() == 1001


def test_hostile_values_are_stored_as_text(make_client: MakeClient) -> None:
    client = make_client(Role.ANALYST)
    raw = email(
        '<a href="https://a.test/\'; DROP TABLE indicators; --%00\x00<b>\u202e">x</a>'
        '<a href="https://b.test/&#xD800;%ff">y</a><a href="javascript:alert(1)">z</a>',
        html=True,
        From='"=cmd|x" <=1+1@example.org>',
    )
    examine(client, raw)
    stored = values(client)
    assert {"a[.]test", "b[.]test", "=1+1@example.org"} <= set(stored)
    assert not any("\0" in v or v.startswith("javascript") for v in stored)
    exported = client.get(f"{API}/exports/indicators").content.decode("utf-8-sig")
    assert "'=1+1@example.org" in [r["value"] for r in csv.DictReader(io.StringIO(exported))]


# --- Finding and classifying ---


@pytest.fixture
def three_emails(make_client: MakeClient) -> TestClient:
    client = make_client(Role.ANALYST)
    examine(client, page("https://evil.test/100%25/login", subject="a"))
    examine(client, page("https://evil.test/other", subject="b", sender="bob@example.net"))
    examine(client, page("https://calm.test/", subject="c", sender="bob@example.net"))
    classify(client, "evil[.]test", "malicious")
    return client


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("?kind=domain", ["calm[.]test", "evil[.]test"]),
        ("?kind=domain&sort=emails", ["evil[.]test", "calm[.]test"]),
        ("?kind=domain&sort=first_seen", ["calm[.]test", "evil[.]test"]),
        ("?kind=domain&kind=sender&limit=2&offset=2", ["evil[.]test", "ann@example.org"]),
        ("?q=CALM.test&kind=domain", ["calm[.]test"]),
        ("?q=calm[.]test&kind=domain", ["calm[.]test"]),
        ("?q=https://evil.test/o", ["hxxps://evil[.]test/other"]),
        ("?q=hxxps://evil[.]test/o", ["hxxps://evil[.]test/other"]),
        ("?q=0%25", ["hxxps://evil[.]test/100%25/login"]),
        ("?q=_", []),
        ("?q=%00", None),
        ("?classification=malicious", ["evil[.]test"]),
        ("?classification=benign", []),
        ("?repeated=true&sort=emails", ["bob@example.net", "evil[.]test"]),
    ],
)
def test_finding_indicators(
    three_emails: TestClient, query: str, expected: list[str] | None
) -> None:
    result = values(three_emails, query)
    assert len(result) == 7 if expected is None else result == expected


def test_bad_queries_are_refused(three_emails: TestClient) -> None:
    for query in ("?kind=ip", "?classification=evil", "?sort=value", "?limit=101", "?offset=-1"):
        assert three_emails.get(f"{API}/indicators{query}").status_code == 422


def test_an_indicator_lists_its_emails_and_cases(make_client: MakeClient) -> None:
    client = make_client(Role.ANALYST)
    first = examine(client, page("https://evil.test/a", subject="a"))
    second = examine(client, page("https://evil.test/a", subject="b"))
    case = {"title": "Evil", "analysis_ids": [first["id"]]}
    client.post(f"{API}/cases", json=case)
    (item,) = listed(client, "?q=evil&kind=domain")
    assert item["emails"] == 2
    detail = client.get(f"{API}/indicators/{item['id']}").json()
    assert [a["id"] for a in detail["analyses"]] == [second["id"], first["id"]]
    assert [c["title"] for c in detail["cases"]] == ["Evil"]
    assert item["first_seen"] < item["last_seen"]


def test_classifying_records_who_and_why(make_client: MakeClient, db: Session) -> None:
    client = make_client(Role.ANALYST)
    examine(client, page("https://zebra.test/a", sender="zebra@example.org"))
    for _ in range(2):
        classify(client, "zebra[.]test", "suspicious", " Zebra looks odd ")
    (item,) = listed(client, "?classification=suspicious")
    assert (item["reason"], item["classified_by"]) == ("Zebra looks odd", "Test analyst")
    assert item["classified_at"]
    client.get(f"{API}/exports/indicators?kind=sender")
    trust(client, "zebra.test")
    client.delete(f"{API}/allowlist/{client.get(f'{API}/allowlist').json()['items'][0]['id']}")
    events = [
        e for e in db.scalars(select(AuditEvent).order_by(AuditEvent.id))
        if e.action.startswith(("indicator", "allowlist"))
    ]  # fmt: skip
    assert [(e.action, e.details) for e in events] == [
        ("indicator.classified", {"before": "unknown", "after": "suspicious"}),
        ("indicator.exported", {"count": "1"}),
        ("allowlist.added", {}),
        ("allowlist.removed", {}),
    ]
    every = db.scalars(select(AuditEvent))
    assert "zebra" not in str([(e.action, e.details, e.object_id) for e in every]).lower()


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"classification": "malicious"},
        {"classification": "malicious", "reason": " \0 "},
        {"classification": "malicious", "reason": "x" * 1001},
        {"classification": "evil", "reason": "x"},
        {"classification": "benign", "reason": "x", "value": "y"},
    ],
)
def test_bad_classifications_are_refused(three_emails: TestClient, body: dict[str, str]) -> None:
    (item,) = listed(three_emails, "?q=calm&kind=domain")
    url = f"{API}/indicators/{item['id']}"
    assert three_emails.patch(url, json=body).status_code == 422
    assert listed(three_emails, "?q=calm&kind=domain") == [item]


def test_the_export_holds_the_filtered_list(three_emails: TestClient) -> None:
    (item,) = listed(three_emails, "?q=evil&kind=domain")
    body = {"classification": "malicious", "reason": '=HYPERLINK("x")'}
    three_emails.patch(f"{API}/indicators/{item['id']}", json=body)
    response = three_emails.get(f"{API}/exports/indicators?kind=domain&sort=emails")
    assert "phishguard-indicators.csv" in response.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert [(r["value"], r["emails_seen_here"]) for r in rows] == [
        ("evil[.]test", "2"),
        ("calm[.]test", "1"),
    ]
    assert rows[0]["reason"] == '\'=HYPERLINK("x")'


def test_unseen_indicators_are_forgotten_unless_classified(
    make_client: MakeClient, db: Session
) -> None:
    client = make_client(Role.ANALYST)
    gone = examine(client, page("https://evil.test/a", subject="a"))
    examine(client, page("https://calm.test/a", subject="b"))
    classify(client, "evil[.]test", "malicious")
    assert client.delete(f"{API}/analyses/{gone['id']}").status_code == 204
    indicators.forget_unseen(db)
    assert set(values(client)) == {
        "evil[.]test", "calm[.]test", "hxxps://calm[.]test/a", "ann@example.org",
    }  # fmt: skip
    (kept,) = listed(client, "?classification=malicious")
    assert (kept["emails"], kept["first_seen"], kept["last_seen"]) == (0, None, None)
    # The warning still reaches the next email.
    new = elsewhere(client, examine(client, page("https://evil.test/new", subject="c")))
    assert ("evil[.]test", 0) in [(i["value"], i["emails"]) for i in new["items"]]


# --- What an email has in common with others ---


def test_an_email_shows_what_it_shares_with_others(make_client: MakeClient) -> None:
    client = make_client(Role.ANALYST)
    first = examine(client, page("https://evil.test/a", subject="a", sender="ann@example.net"))
    assert elsewhere(client, first) == {"items": [], "total": 0, "left_out": 0, "compared": 3}
    client.post(f"{API}/cases", json={"title": "Evil", "analysis_ids": [first["id"]]})
    second = examine(client, page("https://evil.test/a", subject="b"))
    classify(client, "evil[.]test", "malicious", "Fake shop")
    seen = elsewhere(client, second)
    assert [(i["value"], i["classification"], i["emails"]) for i in seen["items"]] == [
        # A warning comes first, then what is most specific.
        ("evil[.]test", "malicious", 1),
        ("hxxps://evil[.]test/a", "unknown", 1),
    ]
    assert [a["id"] for a in seen["items"][0]["analyses"]] == [first["id"]]
    assert [c["title"] for c in seen["items"][0]["cases"]] == ["Evil"]
    assert seen["items"][0]["reason"] == "Fake shop"
    assert seen["items"][0]["first_seen"] == first["created_at"]
    # The earlier email shows the later one too.
    assert elsewhere(client, first)["items"][0]["analyses"][0]["id"] == second["id"]


def test_the_same_link_to_another_person_is_recognized(make_client: MakeClient) -> None:
    client = make_client(Role.ANALYST)
    examine(client, page("https://evil.test/x#sam@example.com", sender="a@example.net"))
    other = page("https://evil.test/x#kim@example.com").replace(
        b"sam@example.com", b"kim@example.com"
    )
    seen = elsewhere(client, examine(client, other))
    assert "hxxps://evil[.]test/x#[recipient]" in [i["value"] for i in seen["items"]]


def test_the_same_file_examined_again_is_not_another_email(
    make_client: MakeClient, db: Session, settings: Settings
) -> None:
    client = make_client(Role.ANALYST)
    raw = page("https://evil.test/a")
    first = examine(client, raw)
    with connect(settings.database_url(owner=True)) as owner:
        owner.execute("UPDATE analyses SET fingerprint = 'old'")
    second = examine(client, raw)
    assert first["id"] != second["id"]
    assert elsewhere(client, second)["items"] == []
    assert {i["emails"] for i in listed(client)} == {1}


def test_common_and_trusted_domains_raise_no_notice(make_client: MakeClient) -> None:
    client = make_client(Role.ANALYST)
    for i, url in enumerate(
        ("https://www.paypal.com/a", "https://docs.google.com/forms/x", "https://bit.ly/x",
         "https://partner.test/a")
    ):  # fmt: skip
        examine(client, page(url, subject=f"first {i}", sender="ann@partner.test"))
        seen = elsewhere(
            client, examine(client, page(url, subject=str(i), sender=f"b{i}@partner.test"))
        )
        shown = [i["value"] for i in seen["items"]]
        if "paypal" in url:
            assert (shown, seen["left_out"]) == ([], 2)
        elif "partner" not in url:
            # The page itself says something, the shared service does not.
            assert (len(shown), seen["left_out"]) == (1, 1)
            assert shown[0].startswith("hxxps://")
        else:
            assert sorted(shown) == ["hxxps://partner[.]test/a", "partner[.]test"]
    assert trust(client, "partner.test").status_code == 201
    last = examine(client, page("https://partner.test/a", subject="z", sender="ann@partner.test"))
    seen = elsewhere(client, last)
    assert (seen["items"], seen["left_out"]) == ([], 3)
    # Trust does not silence a warning about exactly this link.
    classify(client, "hxxps://partner[.]test/a", "malicious", "The site was hacked")
    assert [i["value"] for i in elsewhere(client, last)["items"]] == ["hxxps://partner[.]test/a"]


def test_a_viewer_gets_nothing(make_client: MakeClient, db: Session) -> None:
    analyst, viewer = make_client(Role.ANALYST), make_client(Role.VIEWER)
    analysis = examine(analyst, page("https://evil.test/a"))
    viewer_id = db.scalar(select(User.id).where(User.role == "viewer"))
    analyst.post(f"{API}/analyses/{analysis['id']}/shares", json={"user_id": str(viewer_id)})
    assert viewer.get(f"{API}/analyses/{analysis['id']}").status_code == 200
    trust(analyst, "partner.test")
    entry = analyst.get(f"{API}/allowlist").json()["items"][0]["id"]
    one = listed(analyst)[0]["id"]
    body = {"classification": "benign", "reason": "x"}
    assert viewer.get(f"{API}/indicators").status_code == 403
    assert viewer.get(f"{API}/indicators/{one}").status_code == 403
    assert viewer.patch(f"{API}/indicators/{one}", json=body).status_code == 403
    assert viewer.get(f"{API}/analyses/{analysis['id']}/indicators").status_code == 403
    assert viewer.get(f"{API}/exports/indicators").status_code == 403
    assert viewer.get(f"{API}/allowlist").status_code == 403
    assert trust(viewer, "example.org").status_code == 403
    assert viewer.delete(f"{API}/allowlist/{entry}").status_code == 403
    assert analyst.get(f"{API}/analyses/{uuid.uuid4()}/indicators").status_code == 404


# --- The allowlist ---


@pytest.mark.parametrize(
    ("typed", "domain"),
    [
        ("example.org", "example.org"),
        (" Example[.]ORG. ", "example.org"),
        ("example(.)co(.)uk", "example.co.uk"),
        ("xn--mnchen-3ya.de", "münchen.de"),
        ("MÜNCHEN.de", "münchen.de"),
    ],
)
def test_a_domain_can_be_typed_in_several_ways(typed: str, domain: str) -> None:
    assert allowlist.clean_domain(typed) == domain


@pytest.mark.parametrize(
    ("typed", "problem"),
    [
        ("", "only a domain"),
        ("localhost", "only a domain"),
        ("https://example.org/", "only a domain"),
        ("ann@example.org", "only a domain"),
        ("*.example.org", "only a domain"),
        ("example.org evil.test", "only a domain"),
        ("a" * 64 + ".org", "only a domain"),
        ("a.org\0", "only a domain"),
        ("192.0.2.1", "IP address"),
        ("0x7f.1", "IP address"),
        ("com", "only a domain"),
        ("co.uk", "Different owners"),
        ("github.io", "Different owners"),
        ("www.example.org", "enter example[.]org"),
        ("gmail.com", "Anyone can"),
        ("bit.ly", "Anyone can"),
        ("google.com", "Anyone can"),
        ("amazonaws.com", "Anyone can"),
        ("evil.github.io", "Anyone can"),
        ("evil.hosting.test", "Anyone can"),
        # The first letter is Cyrillic.
        ("рaypal.com", "different alphabets"),
    ],
)
def test_what_cannot_be_trusted(typed: str, problem: str) -> None:
    with pytest.raises(InvalidError, match=problem.replace("[", r"\[")):
        allowlist.clean_domain(typed)


def test_trust_has_a_reason_and_an_end(make_client: MakeClient, db: Session) -> None:
    client = make_client(Role.ANALYST)
    today = datetime.now(UTC).date()
    for wrong in (today, today - timedelta(days=1), allowlist.last_day() + timedelta(days=1)):
        assert trust(client, "example.org", wrong).status_code == 422
    incomplete = {"domain": "example.org", "reason": " ", "expires_on": str(TOMORROW)}
    assert client.post(f"{API}/allowlist", json=incomplete).status_code == 422
    assert trust(client, "example.org", allowlist.last_day()).status_code == 201
    assert trust(client, "Example[.]org").status_code == 409
    (entry,) = client.get(f"{API}/allowlist").json()["items"]
    assert (entry["domain"], entry["expired"]) == ("example[.]org", False)
    assert (entry["reason"], entry["created_by"]) == ("Our mailing service", "Test analyst")
    assert client.delete(f"{API}/allowlist/{entry['id']}").status_code == 204
    assert client.delete(f"{API}/allowlist/{entry['id']}").status_code == 404


def test_an_expired_entry_stays_visible_and_does_nothing(
    make_client: MakeClient, db: Session, settings: Settings
) -> None:
    client = make_client(Role.ANALYST)
    raw = email(Return_Path="<b@mailer.test>")
    versions = [allowlist.version(db)]
    before = examine(client, raw)
    trust(client, "mailer.test")
    versions.append(allowlist.version(db))
    during = examine(client, raw)
    assert rules_of(before) == {"sender_return_path_mismatch"}
    assert rules_of(during) == set()
    assert before["id"] != during["id"]
    with connect(settings.database_url(owner=True)) as owner:
        owner.execute("UPDATE allowlist_entries SET expires_at = now()")
    db.rollback()
    versions.append(allowlist.version(db))
    assert versions[0] == versions[2] != versions[1]
    assert allowlist.trusted_domains(db) == frozenset()
    (entry,) = client.get(f"{API}/allowlist").json()["items"]
    assert entry["expired"] is True
    # Nothing is trusted, as before, so the first result is right again.
    assert examine(client, raw)["id"] == before["id"]
    # The domain can be trusted again without removing the old entry first.
    assert trust(client, "mailer.test").status_code == 201
    assert [e["expired"] for e in client.get(f"{API}/allowlist").json()["items"]] == [False]
    db.rollback()
    assert allowlist.version(db) == versions[1]
    client.delete(f"{API}/allowlist/{db.scalar(select(AllowlistEntry.id))}")
    db.rollback()
    assert allowlist.version(db) == versions[0]


def rules_of(analysis: dict[str, Any]) -> set[str]:
    return {f["rule_id"] for f in analysis["result"]["findings"]}


def test_the_database_is_still_restricted(db: Session) -> None:
    with pytest.raises(Exception, match="permission denied"):
        db.execute(text("UPDATE allowlist_entries SET expires_at = now()"))


# --- What trust changes in a result ---


def look(raw: bytes, *trusted: str, key: Key | None = None) -> AnalysisResult:
    known = Known(trusted_domains=frozenset(trusted))
    return analyze(raw, known=known, dkim_keys=answering(key.record) if key else None)


def notices(result: AnalysisResult) -> list[str]:
    return [n.message for n in result.limitations if n.code == "allowlist"]


PHISHING_PARTS = {
    "a link": link("http://paypa1.test/login", "https://www.paypal.com/signin"),
    "a file": email(attachment=("invoice.pdf.exe", b"MZ")),
    "a form": email('<form action="https://a.test/"><input type="password"></form>', html=True),
    "wording": email("Your account is suspended. Verify your password now: https://a.test/x"),
    "a brand": email(From="PayPal Support <a@example.org>"),
    "a look-alike": email(From="Help <a@rnicrosoft.test>"),
    "the recipient's organization": email(From="example.com Helpdesk <a@example.org>"),
    "another address": email(From='"boss@example.com" <a@example.org>'),
    "a personal mailbox": email(Reply_To="x@freemail.test"),
    "an old date": email(Date="Tue, 01 Dec 2020 09:15:00 +0000"),
}
EVERYTHING = ("example.org", "a.test", "paypa1.test", "rnicrosoft.test", "example.net")


@pytest.mark.parametrize("name", PHISHING_PARTS)
def test_trust_never_hides_an_attack(name: str, key: Key) -> None:
    raw = crlf(PHISHING_PARTS[name])
    plain = analyze(raw)
    assert plain.score > 0
    forged = look(raw, *EVERYTHING)
    assert (forged.score, forged.findings) == (plain.score, plain.findings)
    assert notices(forged) == []
    # Even when the trusted domain really signed it, for example from a hacked mailbox.
    signed = sign(raw, key)
    verified = look(signed, key=key)
    trusted = look(signed, *EVERYTHING, key=key)
    assert verified.authentication.verified_dkim == "PASS"
    assert (trusted.score, trusted.findings) == (verified.score, verified.findings)


def test_a_forged_trusted_sender_keeps_its_full_score() -> None:
    raw = email(
        '<a href="http://paypa1.test/login">https://www.paypal.com/signin</a>',
        html=True,
        From="PayPal <service@example.org>",
        Reply_To="a@attacker.test",
        Return_Path="<b@attacker.test>",
    )
    plain, forged = analyze(raw), look(raw, "example.org")
    assert plain.score >= 45
    assert (forged.score, forged.risk_class) == (plain.score, plain.risk_class)
    assert forged.findings == plain.findings
    assert notices(forged) == []


def test_a_trusted_mailing_service_explains_a_mismatch() -> None:
    raw = email(Reply_To="a@bounce.mailer.test", Return_Path="<b@mailer.test>")
    result = look(raw, "mailer.test")
    assert rule_ids(result) == set()
    (notice,) = notices(result)
    for part in ("Replies go to another domain", "Bounces go to another domain", "mailer[.]test"):
        assert part in notice
    # Nothing is said when nothing was left out.
    assert notices(look(email(), "mailer.test")) == []


@pytest.mark.parametrize(
    "reply_to",
    ["a@mailer.test, b@attacker.test", "b@attacker.test, a@mailer.test", "a@notmailer.test"],
)
def test_one_unknown_reply_address_keeps_the_finding(reply_to: str) -> None:
    result = look(email(Reply_To=reply_to), "mailer.test")
    assert rule_ids(result) == {"sender_reply_to_mismatch"}


def test_a_verified_trusted_sender_explains_its_own_route(key: Key) -> None:
    raw = sign(crlf(email(Return_Path="<b@example.net>", drop=("Message-ID",))), key)
    result = look(raw, "example.org", key=key)
    assert rule_ids(result) == set()
    assert "confirmed by its DKIM signature" in notices(result)[0]
    # The same email without the check, or with a signature that no longer matches.
    assert notices(look(raw, "example.org")) == []
    changed = raw.replace(b"Thursday.", b"Friday.")
    assert notices(look(changed, "example.org", key=key)) == []


def test_an_added_reply_address_is_not_covered_by_the_signature() -> None:
    def left(signed: str, *more: str) -> set[str]:
        headers = "".join(f"{h}\n" for h in more)
        raw = f"{headers}DKIM-Signature: v=1; h={signed}; b=x\n".encode()
        raw += email(Reply_To="club@example.net")
        mail = parse_email(raw, Limits())
        hits = [h for h in sender_hits(mail, load_config()) if "reply" in h.rule_id]
        trusted = frozenset({"example.org"})
        return {h.rule_id for h in without_trusted(hits, mail, trusted, sender_verified=True)[0]}

    assert left("from:reply-to:subject") == set()
    assert left("from:\n reply-to") == set()
    for case in (left("from:subject"), left("from:x-reply-to"), left("from; x=reply-to")):
        assert case == {"sender_reply_to_mismatch"}
    # One of two signatures does not cover it, or there are two Reply-To headers.
    assert left("from:reply-to", "DKIM-Signature: v=1; h=from; b=x")
    assert left("from:reply-to", "Reply-To: b@attacker.test")


def test_only_weak_rules_about_the_route_can_be_left_out() -> None:
    config = load_config()
    eased = {"sender_reply_to_mismatch", *_FROM_VERIFIED}
    assert eased <= config.scoring.verified_sender_rules
    for rule_id in eased:
        assert CATALOG[rule_id].category == "sender"
        assert config.rules[rule_id].weight <= 5
