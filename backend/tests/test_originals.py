import base64
import logging
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.admin import connect
from app.db.models import Analysis, AuditEvent, Base, Job, Option, Original, Role
from app.db.session import make_sessions
from app.services import analyses, jobs, originals
from app.services.lookups import Lookups
from app.settings import Settings
from app.worker.run import clean_up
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
RAW = {"Content-Type": "application/octet-stream"}
# Longer than any stored excerpt, so the end of the body exists in the original only.
SECRET = "UNRELATED-SECRET"  # noqa: S105
_FILLER = " ".join(f"word{i}" for i in range(900))
MAIL = email(f"Hello Sam. {_FILLER} {SECRET} {_FILLER}", Subject="Quarterly zebra")


def keep_for(admin: TestClient, days: int) -> None:
    body = {"dkim_lookup": False, "dns_servers": [], **OTHER_OPTIONS, "original_days": days}
    response = admin.put(f"{API}/settings", json=body)
    assert response.status_code == 200, response.text


def original(client: TestClient, analysis_id: str) -> Any:
    response = client.get(f"{API}/analyses/{analysis_id}/original")
    assert response.status_code == 200, response.text
    return response.json()


def again(client: TestClient, analysis_id: str, body: dict[str, object] | None = None) -> Any:
    """Examine the kept email again and return the new analysis."""
    url = f"{API}/analyses/{analysis_id}/examinations"
    response = client.post(url, json=body or {})
    assert response.status_code == 202, response.text
    work(client)
    job = client.get(f"{API}/jobs/{response.json()['job_id']}").json()
    assert job["status"] == "done", job
    return client.get(f"{API}/analyses/{job['analysis_id']}").json()


def age(settings: Settings, analysis_id: str, days: float) -> None:
    """Pretend that the analysis and its original are older. The app's own account may not."""
    by = timedelta(days=days)
    with connect(settings.database_url(owner=True)) as admin:
        admin.execute(
            "UPDATE analyses SET created_at = created_at - %s WHERE id = %s", (by, analysis_id)
        )
        admin.execute(
            "UPDATE originals SET expires_at = expires_at - %s WHERE analysis_id = %s",
            (by, analysis_id),
        )


def places(settings: Settings, raw: bytes = MAIL) -> set[str]:
    """The tables that hold a part of the email that no excerpt contains."""
    found = set()
    # Bytes are shown as hexadecimal, or as base64 inside JSON.
    marks = (SECRET, SECRET.encode().hex(), base64.b64encode(raw).decode()[4000:4100])
    with connect(settings.database_url(owner=True)) as admin:
        for table in Base.metadata.tables:
            query = f"SELECT t::text FROM {table} t"  # noqa: S608
            for row in admin.execute(query.encode()).fetchall():
                if any(mark in row[0] for mark in marks):
                    found.add(table)
    return found


def test_nothing_is_kept_by_default(make_client: MakeClient, settings: Settings) -> None:
    client = make_client(Role.ANALYST)
    assert client.get(f"{API}/retention").json() == {"original_days": 0}
    saved = examine(client, MAIL)
    assert places(settings) == set()
    assert original(client, saved["id"]) == {
        "kept_until": None, "can_delete": False, "can_open_attached": False,
    }  # fmt: skip
    url = f"{API}/analyses/{saved['id']}"
    assert client.post(f"{url}/examinations", json={}).status_code == 404
    assert client.delete(f"{url}/original").status_code == 404


def test_a_kept_email_is_examined_again(
    make_client: MakeClient, settings: Settings, db: Session
) -> None:
    keep_for(make_client(Role.ADMINISTRATOR), 7)
    client = make_client(Role.ANALYST)
    assert client.get(f"{API}/retention").json() == {"original_days": 7}
    first = examine(client, MAIL, name="zebra.eml")
    # The search above works: it does find an email that is kept.
    assert places(settings) == {"originals"}
    kept = original(client, first["id"])
    promised = datetime.fromisoformat(first["created_at"]) + timedelta(days=7)
    assert datetime.fromisoformat(kept["kept_until"]) == promised
    assert kept["can_delete"]
    second = again(client, first["id"])
    assert second["id"] != first["id"]
    assert (second["name"], second["result"]) == ("zebra.eml", first["result"])
    assert set(db.scalars(select(Job.email))) == {None}
    query = select(AuditEvent).where(AuditEvent.action == "original.examined_again")
    event = db.scalars(query).one()
    assert (event.object_id, event.details) == (first["id"], {})


def test_pasted_text_stays_text(make_client: MakeClient) -> None:
    keep_for(make_client(Role.ADMINISTRATOR), 7)
    client = make_client(Role.ANALYST)
    first = examine(client, b"Please confirm your password today.", "?input_type=text")
    assert again(client, first["id"])["result"] == first["result"]


def test_no_answer_contains_the_original(make_client: MakeClient) -> None:
    keep_for(make_client(Role.ADMINISTRATOR), 7)
    client = make_client(Role.ANALYST)
    url = f"{API}/analyses/{examine(client, MAIL)['id']}"
    for answer in (
        client.get(url),
        client.get(f"{url}/original"),
        client.post(f"{url}/examinations", json={}),
        client.delete(f"{url}/original"),
    ):
        assert answer.is_success
        assert SECRET not in answer.text


def test_examining_again_does_not_extend_the_promise(
    make_client: MakeClient, settings: Settings
) -> None:
    admin = make_client(Role.ADMINISTRATOR)
    keep_for(admin, 7)
    client = make_client(Role.ANALYST)
    first = examine(client, MAIL)
    age(settings, first["id"], 5)
    until = original(client, first["id"])["kept_until"]
    second = again(client, first["id"])
    assert original(client, second["id"])["kept_until"] == until
    keep_for(admin, 90)
    third = again(client, second["id"])
    assert original(client, third["id"])["kept_until"] == until
    # Another file is not affected.
    other = examine(client, email())
    left = datetime.fromisoformat(original(client, other["id"])["kept_until"]) - datetime.now(UTC)
    assert left > timedelta(days=89)


def test_the_promise_holds_when_the_source_disappears_in_the_queue(
    make_client: MakeClient, db: Session
) -> None:
    admin, client = make_client(Role.ADMINISTRATOR), make_client(Role.ANALYST)
    keep_for(admin, 10)
    first = examine(client, MAIL)
    until = db.scalar(select(Original.expires_at))
    db.rollback()
    keep_for(admin, 90)
    url = f"{API}/analyses/{first['id']}"
    assert client.post(f"{url}/examinations", json={}).status_code == 202
    assert client.delete(f"{url}/original").status_code == 204
    work(client)
    assert db.scalars(select(Original.expires_at)).all() == [until]


def test_an_email_that_expires_in_the_queue_is_not_kept_again(
    make_client: MakeClient, settings: Settings, db: Session
) -> None:
    keep_for(make_client(Role.ADMINISTRATOR), 7)
    client = make_client(Role.ANALYST)
    first = examine(client, MAIL)["id"]
    assert client.post(f"{API}/analyses/{first}/examinations", json={}).status_code == 202
    age(settings, first, 8)
    work(client)
    assert db.scalar(select(func.count()).select_from(Analysis)) == 2
    assert db.scalars(select(Original.analysis_id).where(Original.analysis_id != first)).all() == []


def test_an_expired_email_is_unusable_before_the_clean_up(
    make_client: MakeClient, settings: Settings, db: Session
) -> None:
    keep_for(make_client(Role.ADMINISTRATOR), 7)
    client = make_client(Role.ANALYST)
    first = examine(client, MAIL)["id"]
    # The case keeps the analysis, not the email.
    case = {"title": "Open case", "analysis_ids": [first]}
    assert client.post(f"{API}/cases", json=case).status_code == 201
    age(settings, first, 7.01)
    url = f"{API}/analyses/{first}"
    assert original(client, first)["kept_until"] is None
    assert client.post(f"{url}/examinations", json={}).status_code == 404
    assert client.delete(f"{url}/original").status_code == 404
    assert places(settings) == {"originals"}
    clean_up(make_sessions(settings.database_url()), settings)
    assert places(settings) == set()
    assert client.get(url).status_code == 200


def test_the_clean_up_leaves_emails_that_are_still_promised(
    make_client: MakeClient, settings: Settings
) -> None:
    keep_for(make_client(Role.ADMINISTRATOR), 1)
    first = examine(make_client(Role.ANALYST), MAIL)["id"]
    clean_up(make_sessions(settings.database_url()), settings)
    assert original(make_client(Role.ANALYST), first)["kept_until"] is not None


def test_changing_the_setting_only_shortens(
    make_client: MakeClient, settings: Settings, db: Session
) -> None:
    admin, client = make_client(Role.ADMINISTRATOR), make_client(Role.ANALYST)
    keep_for(admin, 30)
    old, young = examine(client, MAIL), examine(client, email())
    age(settings, old["id"], 10)
    before = original(client, old["id"])["kept_until"]
    keep_for(admin, 90)
    assert original(client, old["id"])["kept_until"] == before
    keep_for(admin, 20)
    created = client.get(f"{API}/analyses/{old['id']}").json()["created_at"]
    until = datetime.fromisoformat(original(client, old["id"])["kept_until"])
    assert until == datetime.fromisoformat(created) + timedelta(days=20)
    # Too old for the new number: deleted at once, not at the next clean-up.
    keep_for(admin, 5)
    assert places(settings) == set()
    assert original(client, old["id"])["kept_until"] is None
    assert original(client, young["id"])["kept_until"] is not None
    keep_for(admin, 0)
    assert db.scalar(select(func.count()).select_from(Original)) == 0
    keep_for(admin, 90)
    assert original(client, young["id"])["kept_until"] is None


def test_turning_it_off_deletes_everything_at_once(
    make_client: MakeClient, settings: Settings
) -> None:
    admin, client = make_client(Role.ADMINISTRATOR), make_client(Role.ANALYST)
    keep_for(admin, 7)
    first = examine(client, MAIL)["id"]
    assert places(settings) == {"originals"}
    keep_for(admin, 0)
    assert places(settings) == set()
    # Turned off while an email waits in the queue.
    keep_for(admin, 7)
    client.post(f"{API}/analyses", content=MAIL + b"\n", headers=RAW)
    keep_for(admin, 0)
    work(client)
    assert places(settings) == set()
    assert client.get(f"{API}/analyses/{first}").status_code == 200


def _in_a_thread(run: Callable[[], object]) -> threading.Thread:
    thread = threading.Thread(target=run)
    thread.start()
    # Enough to reach the lock. If it is too short the test passes without testing the order.
    time.sleep(0.5)
    return thread


def _waiting_job(client: TestClient, settings: Settings, db: Session) -> Job:
    client.post(f"{API}/analyses", content=MAIL, headers=RAW)
    job = jobs.claim(db, settings)
    assert job is not None
    return job


def test_turning_it_off_while_a_result_is_being_saved(
    make_client: MakeClient, settings: Settings, db: Session
) -> None:
    admin, client = make_client(Role.ADMINISTRATOR), make_client(Role.ANALYST)
    keep_for(admin, 7)
    job = _waiting_job(client, settings, db)
    result = quick(settings, job, Lookups())
    saved = analyses.save(db, job, result, "")
    originals.keep(db, saved, MAIL)
    db.flush()
    change = _in_a_thread(lambda: keep_for(admin, 0))
    assert change.is_alive()
    db.commit()
    change.join(10)
    assert db.scalar(select(func.count()).select_from(Original)) == 0


def test_saving_a_result_while_it_is_turned_off(
    make_client: MakeClient, settings: Settings, db: Session
) -> None:
    client = make_client(Role.ANALYST)
    keep_for(make_client(Role.ADMINISTRATOR), 7)
    job = _waiting_job(client, settings, db)
    result = quick(settings, job, Lookups())
    with make_sessions(settings.database_url())() as other:
        # The first half of options.change, before its commit.
        other.get_one(Option, 1, with_for_update=True).original_days = 0
        originals.limit_age(other, 0)
        other.flush()
        saving = _in_a_thread(lambda: jobs.finish(db, settings, job, result, Lookups()))
        assert saving.is_alive()
        other.commit()
        saving.join(10)
    assert places(settings) == set()
    assert db.scalar(select(func.count()).select_from(Analysis)) == 1


def test_the_original_is_deleted_before_its_time(
    make_client: MakeClient, settings: Settings, db: Session
) -> None:
    keep_for(make_client(Role.ADMINISTRATOR), 7)
    owner = make_client(Role.ANALYST)
    add_user(db, Role.ANALYST, "other@example.com")
    other = make_client()
    sign_in(other, "other@example.com")
    first = examine(owner, MAIL)["id"]
    url = f"{API}/analyses/{first}"
    # Any analyst may examine it, but only the owner and administrators may delete it.
    assert original(other, first)["kept_until"] is not None
    assert not original(other, first)["can_delete"]
    assert other.delete(f"{url}/original").status_code == 403
    assert owner.delete(f"{url}/original").status_code == 204
    assert places(settings) == set()
    assert owner.delete(f"{url}/original").status_code == 404
    assert owner.get(url).status_code == 200
    event = db.scalars(select(AuditEvent).where(AuditEvent.action == "original.deleted")).one()
    assert (event.object_id, event.details) == (first, {})
    admin = make_client(Role.ADMINISTRATOR)
    second = examine(owner, MAIL + b"\n")["id"]
    assert admin.delete(f"{API}/analyses/{second}/original").status_code == 204


def test_the_original_disappears_with_its_analysis(
    make_client: MakeClient, settings: Settings
) -> None:
    keep_for(make_client(Role.ADMINISTRATOR), 7)
    client = make_client(Role.ANALYST)
    first = examine(client, MAIL)["id"]
    assert places(settings) == {"originals"}
    assert client.delete(f"{API}/analyses/{first}").status_code == 204
    assert places(settings) == set()


def test_an_attached_email_is_examined_from_the_original(make_client: MakeClient) -> None:
    def around(inner: bytes, subject: str) -> bytes:
        return (
            f"From: Sam <sam@example.com>\nSubject: {subject}\n"
            f'Content-Type: multipart/mixed; boundary="{subject}"\n\n--{subject}\n'
            f"Content-Type: message/rfc822\n\n{inner.decode()}\n--{subject}--\n"
        ).encode()

    keep_for(make_client(Role.ADMINISTRATOR), 7)
    client = make_client(Role.ANALYST)
    first = examine(client, around(around(email(Subject="Inner"), "Middle"), "Outer"))
    assert original(client, first["id"])["can_open_attached"]
    middle = again(client, first["id"], {"embedded_index": 0})
    assert middle["result"]["email"]["subject"] == "Middle"
    # Without a number, the same attached email is examined again.
    assert again(client, middle["id"])["result"]["email"]["subject"] == "Middle"
    # Its own attachment has number 0 too, but in the file that number is "Middle".
    assert middle["result"]["embedded_messages"][0]["subject"] == "Inner"
    assert not original(client, middle["id"])["can_open_attached"]
    for source, index in ((middle, 0), (first, 1)):
        url = f"{API}/analyses/{source['id']}/examinations"
        assert client.post(url, json={"embedded_index": index}).status_code == 404
    url = f"{API}/analyses/{first['id']}/examinations"
    assert client.post(url, json={"embedded_index": -1}).status_code == 422


def test_viewers_learn_nothing_about_originals(make_client: MakeClient, db: Session) -> None:
    keep_for(make_client(Role.ADMINISTRATOR), 7)
    client = make_client(Role.ANALYST)
    viewer = make_client(Role.VIEWER)
    first = examine(client, MAIL)["id"]
    reader = viewer.get(f"{API}/auth/me").json()["id"]
    url = f"{API}/analyses/{first}"
    assert client.post(f"{url}/shares", json={"user_id": reader}).status_code == 204
    assert viewer.get(url).status_code == 200
    assert viewer.get(f"{url}/original").status_code == 403
    assert viewer.post(f"{url}/examinations", json={}).status_code == 403
    assert viewer.delete(f"{url}/original").status_code == 403


def test_a_full_queue_leaves_no_trace(make_client: MakeClient, db: Session) -> None:
    keep_for(make_client(Role.ADMINISTRATOR), 7)
    client = make_client(Role.ANALYST, max_open_jobs_per_user=1)
    first = submit(client, MAIL)["analysis_id"]
    url = f"{API}/analyses/{first}/examinations"
    assert [client.post(url, json={}).status_code for _ in range(2)] == [202, 429]
    query = select(func.count()).where(AuditEvent.action == "original.examined_again")
    assert db.scalar(query) == 1


def test_logs_and_audit_log_hold_no_content(
    make_client: MakeClient, db: Session, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        keep_for(make_client(Role.ADMINISTRATOR), 7)
        client = make_client(Role.ANALYST)
        first = examine(client, MAIL, name="zebra.eml")["id"]
        again(client, first)
        client.delete(f"{API}/analyses/{first}/original")
    events = " ".join(
        f"{e.action} {e.object_id} {e.details}" for e in db.scalars(select(AuditEvent))
    )
    assert "original.deleted" in events
    for text in (caplog.text, events):
        for private in ("zebra", SECRET, SECRET.encode().hex(), "morgan"):
            assert private not in text
