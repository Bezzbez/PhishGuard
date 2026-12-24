"""Problems found in the review of stored data on 2026-12-23, and guards around their fixes."""

import csv
import io
import random
import string
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.db.models import Analysis, AuditEvent, Batch, BatchItem, Job, Option, Original, Role
from app.db.models import Indicator as IndicatorRow
from app.db.session import make_sessions
from app.engine.analyze import analyze
from app.engine.models import AnalysisResult
from app.services import analyses, csv_emails, indicators, jobs
from app.services.errors import InvalidError
from app.settings import Settings
from app.worker.run import clean_up
from tests.conftest import MakeClient, add_user, examine, sign_in, submit, work
from tests.helpers import email, link
from tests.test_batches import announce, lines, put, send_csv
from tests.test_indicators import found

API = "/api/v1"


# --- An email that cannot be saved ---


def test_a_link_with_an_endless_host_is_analyzed(make_client: MakeClient, db: Session) -> None:
    # Random, because the index compresses repeated letters.
    letters = random.Random(1).choices(string.ascii_lowercase + string.digits, k=7000)  # noqa: S311
    client = make_client(Role.ANALYST)
    job = submit(client, link(f"http://{''.join(letters)}.com/x"))
    assert job["status"] == "done", job
    saved = client.get(f"{API}/analyses/{job['analysis_id']}").json()
    assert len(saved["result"]["urls"][0]["registered_domain"]) > 7000
    # It can still be found and it still is an indicator.
    assert db.scalar(select(func.count()).where(IndicatorRow.kind == "domain")) == 1


def test_a_result_the_database_refuses_ends_the_job_at_once(
    make_client: MakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = make_client(Role.ANALYST)

    def refused(db: Session, job: Job, result: AnalysisResult, mark: str) -> Analysis:
        db.execute(update(Job).values(attempts=2**40))
        raise AssertionError

    monkeypatch.setattr(analyses, "save", refused)
    job = submit(client, email())
    assert (job["status"], job["error_code"]) == ("failed", "analysis_failed")


# --- Recipients ---


@pytest.mark.parametrize("header", ["Cc", "Bcc", "To"])
def test_nobody_who_received_the_email_becomes_an_indicator(header: str) -> None:
    others = ", ".join(f"p{i}@corp{i}.example" for i in range(25))
    to: dict[str, Any] = {"To": "list@other.example", header: f"{others}, Sam <Sam@example.com>"}
    body = '<a href="https://a.test/x?e=sam@example.com">x</a>'
    everything = found(email(body, html=True, **to))
    assert ("url", "hxxps://a[.]test/x?e=[recipient]") in everything
    assert not [v for _, v in everything if "sam@" in v]
    # A colleague of somebody in copy is no indicator either.
    assert ("sender", "boss@example.com") not in found(email(From="boss@example.com", **to))


def test_the_answer_and_the_database_do_not_list_everybody(
    make_client: MakeClient, db: Session
) -> None:
    client = make_client(Role.ANALYST)
    saved = examine(client, email(Bcc="hidden@third.example"))
    assert "hidden@third.example" not in str(saved)
    assert "hidden@third.example" not in str(db.scalars(select(Analysis.result)).one())


# --- Exports ---


@pytest.mark.parametrize(
    "text",
    [
        "Invoice;=cmd|' /C calc'!A0;",
        'Invoice;"=cmd|1',
        'Invoice; ";" @SUM(1)',
        "a\t+1",
        "a\n-1",
        ";;=1",
        "=1;=2",
    ],
)
@pytest.mark.parametrize("separator", [",", ";", "\t"])
def test_no_program_finds_a_formula_in_an_export(text: str, separator: str) -> None:
    line = ",".join(analyses._cell(v) for v in ("first", text, "last")) + "\r\n"
    for row in csv.reader(io.StringIO(line, newline=""), delimiter=separator):
        for cell in row:
            assert not cell.strip(' "\t\r\n').startswith(tuple("=+-@|%")), row
    if separator == ",":
        (row,) = csv.reader(io.StringIO(line, newline=""))
        assert row[1].replace("'", "") == text.replace("'", "")


def test_a_long_run_of_separators_is_exported_quickly() -> None:
    began = time.perf_counter()
    analyses._cell("\n;" * 100_000)
    analyses._cell("; " * 100_000 + "=")
    assert time.perf_counter() - began < 1


# --- Originals ---


def test_deleting_an_original_leaves_the_copies_of_others(
    make_client: MakeClient, db: Session
) -> None:
    """The interface says so. Changing this needs a new text there."""
    client = make_client(Role.ANALYST)
    db.execute(update(Option).values(original_days=7))
    add_user(db, Role.ANALYST, "other@example.com")
    other = make_client()
    sign_in(other, "other@example.com")
    first = examine(client, email())["id"]
    job = other.post(f"{API}/analyses/{first}/examinations", json={}).json()["job_id"]
    work(other)
    second = other.get(f"{API}/jobs/{job}").json()["analysis_id"]
    limits = dict(db.execute(select(Original.analysis_id, Original.expires_at)).tuples().all())
    assert limits[uuid.UUID(second)] <= limits[uuid.UUID(first)]
    db.rollback()
    assert client.delete(f"{API}/analyses/{first}/original").status_code == 204
    assert client.get(f"{API}/analyses/{first}/original").json()["kept_until"] is None
    assert other.get(f"{API}/analyses/{second}/original").json()["kept_until"] is not None


# --- Names of deleted emails ---


@pytest.mark.parametrize("how", ["by a person", "by age"])
def test_the_name_goes_with_the_analysis(
    how: str, make_client: MakeClient, db: Session, settings: Settings
) -> None:
    client = make_client(Role.ANALYST)
    batch = announce(client, "Salary of Jane Roe.eml", "other.eml")
    put(client, batch, 0, email("The first one."))
    put(client, batch, 1, email("The second one."))
    rows = send_csv(client, "subject,body\nSalary of Jane Roe,Hello\nOther,Bye\n").json()["id"]
    work(client)
    private = [lines(client, b)[0]["analysis"]["id"] for b in (batch, rows)]
    if how == "by a person":
        for analysis in private:
            assert client.delete(f"{API}/analyses/{analysis}").status_code == 204
    else:
        old = datetime.now(UTC) - timedelta(days=400)
        sessions = make_sessions(settings.database_url(owner=True))
        with sessions() as owner:
            ids = [uuid.UUID(a) for a in private]
            owner.execute(update(Analysis).where(Analysis.id.in_(ids)).values(created_at=old))
            owner.commit()
        sessions.kw["bind"].dispose()
        state: Any = client.app.state  # type: ignore[attr-defined]
        clean_up(state.sessions, settings)
    for number, kept in ((batch, "other.eml"), (rows, "Row 3: Other")):
        assert [i["name"] for i in lines(client, number)] == ["Deleted email", kept]
        assert "Jane Roe" not in client.get(f"{API}/exports/batches/{number}").text
    everything = [db.scalars(select(t.name)).all() for t in (Job, Batch, BatchItem)]
    assert "Jane Roe" not in str(everything)
    assert "Deleted email and 1 more" in everything[1]
    assert "list.csv" in everything[1]


# --- CSV ---


def test_a_csv_of_empty_rows_is_refused_quickly() -> None:
    began = time.perf_counter()
    with pytest.raises(InvalidError, match="empty rows"):
        csv_emails.read(b"body\n" + b"\n" * (25 * 2**20), 100)
    assert time.perf_counter() - began < 2
    assert len(csv_emails.read(b"body\n" + b"\n" * 900 + b"Hello\n", 100)) == 1


# --- Deleting while somebody else works with it ---


@pytest.fixture
def vanishing(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    """The analysis is deleted right after the check that it exists."""
    real = analyses.get

    def check(db: Session, user: Any, analysis_id: uuid.UUID) -> tuple[Analysis, str]:
        result = real(db, user, analysis_id)
        _delete(settings, analysis_id)
        return result

    monkeypatch.setattr(analyses, "get", check)


def _delete(settings: Settings, analysis_id: uuid.UUID) -> None:
    sessions = make_sessions(settings.database_url())
    with sessions() as other:
        other.execute(delete(Analysis).where(Analysis.id == analysis_id))
        other.commit()
    sessions.kw["bind"].dispose()


@pytest.mark.parametrize("what", ["verdict", "share"])
def test_an_analysis_that_just_disappeared_is_not_found(
    what: str, make_client: MakeClient, db: Session, request: pytest.FixtureRequest
) -> None:
    client = make_client(Role.ANALYST)
    viewer = add_user(db, Role.VIEWER)
    url = f"{API}/analyses/{examine(client, email())['id']}"
    request.getfixturevalue("vanishing")
    if what == "verdict":
        body = {"kind": "phishing", "reason": "Seen before"}
        response = client.post(f"{url}/verdicts", json=body)
    else:
        response = client.post(f"{url}/shares", json={"user_id": str(viewer.id)})
    assert response.status_code == 404, response.text


def test_a_batch_examines_again_when_the_earlier_result_disappears(
    make_client: MakeClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = make_client(Role.ANALYST)
    examine(client, email())
    batch = announce(client, "again.eml")
    real = jobs._earlier

    def earlier(*given: Any) -> uuid.UUID | None:
        analysis_id = real(*given)
        assert analysis_id is not None
        _delete(settings, analysis_id)
        return analysis_id

    monkeypatch.setattr(jobs, "_earlier", earlier)
    response = put(client, batch, 0, email())
    assert response.status_code == 202, response.text
    monkeypatch.undo()
    work(client)
    assert [i["state"] for i in lines(client, batch)] == ["done"]


def test_two_people_deleting_leave_one_event(
    make_client: MakeClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = make_client(Role.ANALYST)
    analysis = examine(client, email())["id"]
    case = client.post(f"{API}/cases", json={"title": "T", "analysis_ids": [analysis]}).json()
    real, both = analyses.get, threading.Barrier(2)

    def together(*given: Any) -> tuple[Analysis, str]:
        result = real(*given)
        both.wait(10)
        return result

    monkeypatch.setattr(analyses, "get", together)
    codes: list[int] = []

    def remove() -> None:
        codes.append(client.delete(f"{API}/analyses/{analysis}").status_code)

    threads = [threading.Thread(target=remove) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    assert sorted(codes) == [204, 404]
    events = client.get(f"{API}/cases/{case['id']}").json()["events"]
    assert [e["action"] for e in events].count("analysis_deleted") == 1
    noted = select(func.count()).where(AuditEvent.action == "analysis.deleted")
    assert db.scalar(noted) == 1


def test_the_worst_link_and_many_recipients_stay_fast() -> None:
    many = ", ".join(f"person{i}@corp{i}.example" for i in range(200))
    urls = " ".join(f"https://s{i}.test/{'QWxhZGRpbjpvcGVu' * 8}/{i}" for i in range(200))
    raw = email(urls, To=many, Cc=many.replace("person", "other"))
    result = analyze(raw)
    began = time.perf_counter()
    assert indicators.found_in(result)
    assert time.perf_counter() - began < 5
