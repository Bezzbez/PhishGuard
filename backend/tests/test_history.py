import csv
import io
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db.admin import connect
from app.db.models import Analysis, AuditEvent, Base, FindingRow, Job, Role
from app.db.session import make_sessions
from app.engine.analyze import analyze
from app.engine.models import AnalysisResult, Place
from app.services import jobs
from app.services.excerpts import MAX_CHARS, shorten
from app.services.lookups import Lookups
from app.settings import Settings
from app.worker.run import clean_up, run_once, serve
from tests.conftest import (
    OTHER_OPTIONS,
    MakeClient,
    add_user,
    examine,
    quick,
    sign_in,
    submit,
    work,
)
from tests.helpers import email

API = "/api/v1"
SAMPLES = Path(__file__).parents[2] / "samples"
PHISHING = (SAMPLES / "phishing/credential-paypal.eml").read_bytes()
RAW = {"Content-Type": "application/octet-stream"}


def test_a_saved_analysis_keeps_the_whole_verdict(make_client: MakeClient) -> None:
    saved = examine(make_client(Role.ANALYST), PHISHING, name="Bericht Ü.eml")
    direct = analyze(PHISHING).model_dump(mode="json")
    assert saved["result"] == direct
    assert saved["name"] == "Bericht Ü.eml"
    assert saved["submitted_by"] == "Test analyst"


def test_the_email_is_deleted_when_the_job_ends(make_client: MakeClient, db: Session) -> None:
    client = make_client(Role.ANALYST)
    client.post(f"{API}/analyses", content=PHISHING, headers=RAW)
    assert db.scalar(select(Job.email)) == PHISHING
    db.rollback()
    work(client)
    submit(client, b"not an email")
    assert set(db.scalars(select(Job.email))) == {None}


def test_only_excerpts_of_a_long_email_are_stored(
    make_client: MakeClient, settings: Settings
) -> None:
    filler = " ".join(f"word{i}" for i in range(900))
    body = f"Hello Sam. {filler} UNRELATED-SECRET {filler} "
    body += "Verify your account within 24 hours or it will be suspended at "
    body += f"https://a.example.org/x {filler}"
    saved = examine(make_client(Role.ANALYST), email(body))
    text = saved["result"]["email"]["text"]
    assert len(text) < MAX_CHARS + 50
    assert "Verify your account" in text
    assert saved["result"]["email"]["text_shortened"]
    # Look through every column of every table, not only the ones the API returns.
    with connect(settings.database_url(owner=True)) as admin:
        for table in Base.metadata.tables:
            query = f"SELECT t::text FROM {table} t"  # noqa: S608
            rows = admin.execute(query.encode()).fetchall()
            assert not any("UNRELATED-SECRET" in row[0] for row in rows), table


def test_excerpts_keep_every_mark_they_can() -> None:
    for path in SAMPLES.glob("phishing/*.eml"):
        result = analyze(path.read_bytes())
        short = shorten(result)
        for finding in short.findings:
            for item in finding.evidence:
                if item.place is Place.BODY:
                    assert item.mark in short.email.text


def test_hostile_characters_can_be_stored(make_client: MakeClient) -> None:
    raw = email(
        "a\0b <a href='https://www.google.com/url?q=https://example.net/%00%ff'>x\0</a>",
        html=True,
        Subject="s\0t",
        From="\0 <a\0@example.org>",
    )
    raw += b"\xff\xfe\xed\xa0\x80"
    assert examine(
        make_client(Role.ANALYST), raw, name="n\0\ud800".encode("utf-8", "replace").decode()
    )
    assert make_client(Role.ANALYST).get(f"{API}/analyses?q=%00").status_code == 200


def test_the_same_file_shows_the_earlier_result(make_client: MakeClient, db: Session) -> None:
    client = make_client(Role.ANALYST)
    first = submit(client, PHISHING)["analysis_id"]
    again = submit(client, PHISHING)
    assert again == {"job_id": None, "analysis_id": first}
    # A changed setting can change the result, so the email is analyzed again.
    changed = make_client(Role.ANALYST, trusted_authserv_ids=frozenset({"mx.example.com"}))
    assert submit(changed, PHISHING)["analysis_id"] != first


def test_viewers_see_no_analysis_and_nobody_sees_other_peoples_jobs(
    make_client: MakeClient,
) -> None:
    analyst = make_client(Role.ANALYST)
    job = submit(analyst, PHISHING)
    viewer = make_client(Role.VIEWER)
    assert viewer.get(f"{API}/analyses").json() == {"items": [], "total": 0}
    assert viewer.get(f"{API}/analyses/{job['analysis_id']}").status_code == 404
    for other in (viewer, make_client(Role.ADMINISTRATOR)):
        assert other.get(f"{API}/jobs/{job['id']}").status_code == 404


def test_deleting_is_for_the_submitter_and_administrators(
    make_client: MakeClient, db: Session
) -> None:
    owner = make_client(Role.ANALYST)
    add_user(db, Role.ANALYST, "other@example.com")
    other = make_client()
    sign_in(other, "other@example.com")
    admin = make_client(Role.ADMINISTRATOR)
    first = examine(owner, PHISHING)
    url = f"{API}/analyses/{first['id']}"
    assert first["can_delete"]
    assert not other.get(url).json()["can_delete"]
    assert other.delete(url).status_code == 403
    assert owner.delete(url).status_code == 204
    assert owner.get(url).status_code == 404
    assert db.scalar(select(func.count()).select_from(FindingRow)) == 0
    second = examine(owner, PHISHING)
    assert admin.delete(f"{API}/analyses/{second['id']}").status_code == 204
    actions = list(db.scalars(select(AuditEvent.action).order_by(AuditEvent.id)))
    assert actions.count("analysis.created") == 2
    assert actions.count("analysis.deleted") == 2


@pytest.fixture
def history(make_client: MakeClient, db: Session) -> Any:
    """Three analyses from different days, two by the analyst and one by the administrator."""
    analyst, admin = make_client(Role.ANALYST), make_client(Role.ADMINISTRATOR)
    examine(analyst, PHISHING, name="alert.eml")
    examine(analyst, email(Subject="100% normal_note"), name="note.eml")
    examine(admin, email(Subject="Lunch", From="Ann <ann@example.net>"), name="lunch.eml")
    for day, name in enumerate(("alert.eml", "note.eml", "lunch.eml"), start=1):
        when = datetime(2026, 12, day, 23, 30, tzinfo=UTC)
        # The app account may not edit analyses, so move the dates with the owner account.
        with connect(analyst.app.state.settings.database_url(owner=True)) as owner:  # type: ignore[attr-defined]
            owner.execute("UPDATE analyses SET created_at = %s WHERE name = %s", [when, name])
    return analyst


SEARCHES: list[tuple[str, list[str]]] = [
    ("", ["lunch.eml", "note.eml", "alert.eml"]),
    ("?sort=oldest", ["alert.eml", "note.eml", "lunch.eml"]),
    ("?sort=score", ["alert.eml", "lunch.eml", "note.eml"]),
    ("?risk=CRITICAL", ["alert.eml"]),
    ("?risk=CRITICAL&risk=LOW", ["lunch.eml", "note.eml", "alert.eml"]),
    ("?q=LUNCH", ["lunch.eml"]),
    ("?q=ann@example.net", ["lunch.eml"]),
    ("?q=paypa1.test", ["alert.eml"]),
    ("?q=paypa1[.]test", ["alert.eml"]),
    ("?q=100%25", ["note.eml"]),
    ("?q=l_note", ["note.eml"]),
    ("?q=l%25note", []),
    ("?q=' OR 1=1 --", []),
    ("?mine=true", ["note.eml", "alert.eml"]),
    ("?first_day=2026-12-02", ["lunch.eml", "note.eml"]),
    ("?last_day=2026-12-02", ["note.eml", "alert.eml"]),
    ("?limit=1&offset=1", ["note.eml"]),
]


def test_search_filters_and_sorting(history: Any) -> None:
    for query, names in SEARCHES:
        page = history.get(f"{API}/analyses{query}").json()
        assert [i["name"] for i in page["items"]] == names, query
        assert page["total"] == (3 if "limit" in query else len(names)), query


@pytest.mark.parametrize("query", ["?limit=101", "?offset=-1", "?risk=BAD", "?last_day=soon"])
def test_bad_filters_are_refused(make_client: MakeClient, query: str) -> None:
    assert make_client(Role.ANALYST).get(f"{API}/analyses{query}").status_code == 422


def test_export_follows_the_filters_and_disarms_formulas(
    make_client: MakeClient, db: Session
) -> None:
    client = make_client(Role.ANALYST)
    subject = '=HYPERLINK("http://example.com","x")'
    examine(client, email(Subject=subject), name="@SUM(1).eml")
    examine(client, PHISHING)
    response = client.get(f"{API}/exports/analyses?risk=LOW")
    rows = list(csv.DictReader(io.StringIO(response.text.removeprefix("\ufeff"))))
    assert len(rows) == 1
    assert rows[0]["subject"].startswith("'=HYPERLINK")
    assert rows[0]["file"] == "'@SUM(1).eml"
    assert "http://" not in response.text
    assert db.scalar(select(func.count()).where(AuditEvent.action == "analysis.exported")) == 1


def test_a_job_of_a_dead_worker_is_taken_over_and_saved_once(
    make_client: MakeClient, db: Session, settings: Settings
) -> None:
    client = make_client(Role.ANALYST)
    client.post(f"{API}/analyses", content=PHISHING, headers=RAW)
    dead = jobs.claim(db, settings)
    assert dead is not None
    db.expunge(dead)
    # Another worker leaves it alone at first, in case the first one is only slow.
    assert jobs.claim(db, settings) is None
    db.execute(update(Job).values(started_at=datetime.now(UTC) - timedelta(hours=1)))
    db.commit()
    work(client)
    assert db.scalar(select(func.count()).select_from(Analysis)) == 1
    # The first worker comes back late. Its result is dropped.
    jobs.finish(db, settings, dead, analyze(PHISHING), Lookups())
    assert db.scalar(select(func.count()).select_from(Analysis)) == 1


def test_a_job_that_always_kills_its_worker_ends(
    make_client: MakeClient, db: Session, settings: Settings
) -> None:
    client = make_client(Role.ANALYST)
    job_id = client.post(f"{API}/analyses", content=PHISHING, headers=RAW).json()["job_id"]
    for _ in range(jobs.MAX_ATTEMPTS):
        assert jobs.claim(db, settings) is not None
        db.execute(update(Job).values(started_at=datetime.now(UTC) - timedelta(hours=1)))
        db.commit()
    assert jobs.claim(db, settings) is None
    assert client.get(f"{API}/jobs/{job_id}").json()["status"] == "failed"
    assert db.scalar(select(Job.email)) is None


def test_two_workers_never_take_the_same_job(make_client: MakeClient, settings: Settings) -> None:
    client = make_client(Role.ANALYST)
    for i in range(6):
        client.post(f"{API}/analyses", content=email(Subject=str(i)), headers=RAW)
    sessions = make_sessions(settings.database_url())
    seen: list[object] = []
    start = threading.Barrier(3)

    def noting(settings: Settings, job: Job, found: Lookups) -> AnalysisResult:
        seen.append(job.id)
        return quick(settings, job, found)

    def worker() -> None:
        start.wait()
        while run_once(sessions, settings, noting):
            pass

    threads = [threading.Thread(target=worker) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    sessions.kw["bind"].dispose()
    assert len(seen) == len(set(seen)) == 6


def test_the_queue_of_one_person_is_limited(make_client: MakeClient) -> None:
    client = make_client(Role.ANALYST, max_open_jobs_per_user=2)
    codes = [
        client.post(f"{API}/analyses", content=email(Subject=str(i)), headers=RAW).status_code
        for i in range(3)
    ]
    assert codes == [202, 202, 429]


def test_old_analyses_and_jobs_are_removed(
    make_client: MakeClient, db: Session, settings: Settings
) -> None:
    client = make_client(Role.ANALYST)
    old, new = examine(client, PHISHING), examine(client, email())
    past = datetime.now(UTC) - timedelta(days=181)
    with connect(settings.database_url(owner=True)) as owner:
        owner.execute("UPDATE analyses SET created_at = %s WHERE id = %s", [past, old["id"]])
        owner.execute("UPDATE jobs SET finished_at = %s", [past])
    sessions = make_sessions(settings.database_url())
    clean_up(sessions, settings)
    sessions.kw["bind"].dispose()
    assert [str(i) for i in db.scalars(select(Analysis.id))] == [new["id"]]
    assert db.scalar(select(func.count()).select_from(Job)) == 0


def test_the_real_worker_survives_a_restart(make_client: MakeClient, settings: Settings) -> None:
    client = make_client(Role.ANALYST)
    job_id = client.post(f"{API}/analyses", content=PHISHING, headers=RAW).json()["job_id"]
    # Nothing was running when the job was queued. A worker started later still finds it.
    sessions = make_sessions(settings.database_url())
    stop = threading.Event()
    thread = threading.Thread(target=serve, args=(sessions, settings, stop))
    thread.start()
    deadline = datetime.now(UTC) + timedelta(seconds=30)
    status = ""
    while status not in {"done", "failed"} and datetime.now(UTC) < deadline:
        status = client.get(f"{API}/jobs/{job_id}").json()["status"]
        stop.wait(0.2)
    stop.set()
    thread.join()
    sessions.kw["bind"].dispose()
    assert status == "done"


def test_the_dns_servers_reach_the_analysis_only_while_the_lookup_is_on(
    make_client: MakeClient,
) -> None:
    client, admin = make_client(Role.ANALYST), make_client(Role.ADMINISTRATOR)
    state: Any = client.app.state  # type: ignore[attr-defined]
    seen: list[tuple[str, ...]] = []

    def noting(settings: Settings, job: Job, found: Lookups) -> AnalysisResult:
        seen.append(found.dns_servers)
        return quick(settings, job, found)

    # The same file each time: with the lookup on, an earlier result is never reused.
    for on in (False, True, True):
        body = {"dkim_lookup": on, "dns_servers": ["192.0.2.53"], **OTHER_OPTIONS}
        assert admin.put(f"{API}/settings", json=body).status_code == 200
        client.post(f"{API}/analyses", content=PHISHING, headers=RAW)
        run_once(state.sessions, state.settings, noting)
    assert seen == [(), ("192.0.2.53",), ("192.0.2.53",)]
