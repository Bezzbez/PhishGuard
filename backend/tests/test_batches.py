import csv
import io
import threading
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db.models import Analysis, AuditEvent, Batch, BatchItem, Job, Role
from app.engine.models import AnalysisResult
from app.services import batches, jobs
from app.services.isolation import AnalysisCrashedError
from app.services.lookups import Lookups
from app.settings import Settings
from app.worker.run import run_once
from tests.conftest import MakeClient, add_user, examine, quick, sign_in, submit, work
from tests.helpers import email

API = "/api/v1"
RAW = {"Content-Type": "application/octet-stream"}
SAMPLES = Path(__file__).parents[2] / "samples"
PHISHING = (SAMPLES / "phishing/credential-paypal.eml").read_bytes()


def announce(client: TestClient, *names: str) -> str:
    response = client.post(f"{API}/analyses/batch", json={"names": names})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def put(client: TestClient, batch: str, position: int, data: bytes) -> Any:
    url = f"{API}/analyses?batch_id={batch}&position={position}"
    return client.post(url, content=data, headers=RAW)


def send_csv(client: TestClient, data: bytes | str, name: str = "list.csv") -> Any:
    return client.post(
        f"{API}/analyses/batch/csv",
        content=data,
        headers={**RAW, "X-File-Name": quote(name)},
    )


def lines(client: TestClient, batch: str) -> list[Any]:
    response = client.get(f"{API}/batches/{batch}")
    assert response.status_code == 200, response.text
    found: list[Any] = response.json()["items"]
    return found


def states(client: TestClient, batch: str) -> list[str]:
    return [line["state"] for line in lines(client, batch)]


def someone_else(make_client: MakeClient, db: Session) -> TestClient:
    add_user(db, Role.ANALYST, "other@example.com")
    other = make_client()
    sign_in(other, "other@example.com")
    return other


def to_csv(columns: list[str], *rows: list[str], separator: str = ",") -> str:
    out = io.StringIO()
    csv.writer(out, delimiter=separator).writerows([columns, *rows])
    return out.getvalue()


def test_a_batch_from_upload_to_results(make_client: MakeClient, db: Session) -> None:
    client = make_client(Role.ANALYST)
    batch = announce(client, "alert.eml", "note.txt", "lunch.eml")
    assert put(client, batch, 0, PHISHING).status_code == 202
    assert put(client, batch, 1, b"no headers here").status_code == 202
    assert states(client, batch) == ["queued", "queued", "expected"]
    work(client)
    put(client, batch, 2, email())
    work(client)

    first, second, third = lines(client, batch)
    assert (first["name"], first["state"]) == ("alert.eml", "done")
    assert first["analysis"]["risk_class"] == "CRITICAL"
    # The name comes from the announcement, so the history and the batch agree.
    assert first["analysis"]["name"] == "alert.eml"
    # A file that is not an email is a problem of that file only.
    assert (second["state"], second["analysis"]) == ("failed", None)
    assert "No email headers" in second["error"]
    assert third["state"] == "done"
    listed = client.get(f"{API}/batches").json()["items"][0]
    assert (listed["name"], listed["total"], listed["finished"]) == ("alert.eml and 2 more", 3, 3)

    # Jobs are forgotten after a day. The outcome stays.
    db.execute(update(Job).values(finished_at=datetime.now(UTC) - timedelta(days=2)))
    jobs.forget_old(db)
    assert states(client, batch) == ["done", "failed", "done"]
    assert "No email headers" in lines(client, batch)[1]["error"]


def test_equal_files_share_one_analysis(make_client: MakeClient, db: Session) -> None:
    client = make_client(Role.ANALYST)
    earlier = examine(client, PHISHING)["id"]
    batch = announce(client, "old.eml", "a.eml", "b.eml", "c.eml")
    assert put(client, batch, 0, PHISHING).json() == {"job_id": None, "analysis_id": earlier}
    # The second copy arrives while the first one is still waiting.
    jobs_of_copies = {put(client, batch, i, email()).json()["job_id"] for i in (1, 2)}
    assert len(jobs_of_copies) == 1
    work(client)
    put(client, batch, 3, email())
    found = [line["analysis"]["id"] for line in lines(client, batch)]
    assert found[0] == earlier
    assert len(set(found[1:])) == 1
    assert db.scalar(select(func.count()).select_from(Analysis)) == 2


def test_sending_an_email_again_changes_nothing(make_client: MakeClient, db: Session) -> None:
    client = make_client(Role.ANALYST)
    batch = announce(client, "a.eml")
    first = put(client, batch, 0, email()).json()
    assert put(client, batch, 0, email()).json() == first
    assert put(client, batch, 0, PHISHING).json() == first
    work(client)
    assert put(client, batch, 0, email()).json()["analysis_id"]
    assert db.scalar(select(func.count()).select_from(Job)) == 1


def test_a_hundred_emails_go_through(make_client: MakeClient) -> None:
    client = make_client(Role.ANALYST)
    batch = announce(client, *(f"{i}.eml" for i in range(100)))
    codes = {put(client, batch, i, email(Subject=str(i))).status_code for i in range(100)}
    assert codes == {202}
    # The limit for single emails is not used up.
    assert client.post(f"{API}/analyses", content=PHISHING, headers=RAW).status_code == 202
    work(client)
    assert states(client, batch) == ["done"] * 100
    assert [line["analysis"]["subject"] for line in lines(client, batch)] == [
        str(i) for i in range(100)
    ]


@pytest.mark.parametrize("names", [[], ["a"] * 101, ["x" * 2001], "a.eml"])
def test_bad_announcements_are_refused(make_client: MakeClient, db: Session, names: object) -> None:
    client = make_client(Role.ANALYST)
    assert client.post(f"{API}/analyses/batch", json={"names": names}).status_code == 422
    assert db.scalar(select(func.count()).select_from(Batch)) == 0


def test_only_the_owner_adds_emails_and_every_analyst_reads(
    make_client: MakeClient, db: Session
) -> None:
    owner, other = make_client(Role.ANALYST), someone_else(make_client, db)
    admin, viewer = make_client(Role.ADMINISTRATOR), make_client(Role.VIEWER)
    batch = announce(owner, "a.eml", "b.eml")
    put(owner, batch, 0, PHISHING)
    work(owner)
    for client in (other, admin):
        assert put(client, batch, 1, email()).status_code == 404
        # A refused upload must not leave a mark on somebody else's batch either.
        assert states(client, batch) == ["done", "expected"]
        assert client.get(f"{API}/batches").json()["total"] == 1
        assert client.get(f"{API}/batches?mine=true").json()["total"] == 0
        assert client.get(f"{API}/exports/batches/{batch}").status_code == 200
    for url in (f"/batches/{batch}", "/batches", f"/exports/batches/{batch}"):
        assert viewer.get(API + url).status_code == 403
    assert put(viewer, batch, 1, email()).status_code == 403


def test_uploads_must_fit_the_announcement(make_client: MakeClient, db: Session) -> None:
    client = make_client(Role.ANALYST, max_upload_bytes=1000)
    batch = announce(client, "a.eml", "big.eml")
    assert put(client, batch, 2, email()).status_code == 404
    assert put(client, str(uuid.uuid4()), 0, email()).status_code == 404
    for query in (
        f"batch_id={batch}",
        "position=0",
        f"batch_id={batch}&position=0&input_type=text",
        f"batch_id={batch}&position=0&embedded_index=0",
    ):
        response = client.post(f"{API}/analyses?{query}", content=email(), headers=RAW)
        assert response.status_code == 422, query
    # A file that is too large ends that item. It does not wait forever.
    assert put(client, batch, 1, b"x" * 2000).status_code == 413
    assert states(client, batch) == ["expected", "failed"]
    assert "limit" in lines(client, batch)[1]["error"]
    other = someone_else(make_client, db)
    other.app.state.settings = client.app.state.settings  # type: ignore[attr-defined]
    assert put(other, batch, 0, b"x" * 2000).status_code == 404
    assert states(client, batch) == ["expected", "failed"]


def test_an_upload_that_stopped_is_reported(make_client: MakeClient, db: Session) -> None:
    client = make_client(Role.ANALYST)
    batch = announce(client, "a.eml", "b.eml")
    put(client, batch, 0, PHISHING)
    work(client)
    long_ago = datetime.now(UTC) - timedelta(minutes=3)
    db.execute(update(Batch).values(created_at=long_ago))
    db.commit()
    # Something happened a moment ago, so the rest may still be on its way.
    assert states(client, batch) == ["done", "expected"]
    db.execute(update(BatchItem).where(BatchItem.position == 0).values(finished_at=long_ago))
    db.execute(update(Job).values(created_at=long_ago))
    db.commit()
    assert states(client, batch) == ["done", "missing"]
    # It may still arrive, for example after a retry.
    assert put(client, batch, 1, email()).status_code == 202
    assert states(client, batch) == ["done", "queued"]


def test_waiting_emails_are_limited_by_size_and_number(
    make_client: MakeClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = make_client(Role.ANALYST, max_upload_bytes=1000)
    batch = announce(client, *"abcdef")
    big = [email(str(i) * 400) for i in range(6)]
    codes = [put(client, batch, i, data).status_code for i, data in enumerate(big)]
    fits = jobs.BATCH_ROOM * 1000 // len(big[0])
    assert codes == [202] * fits + [429] * (6 - fits)
    refused = put(client, batch, fits, big[fits])
    assert int(refused.headers["Retry-After"]) > 0
    assert states(client, batch)[fits] == "expected"
    # When the worker has caught up, the same email is accepted.
    work(client)
    assert put(client, batch, fits, big[fits]).status_code == 202
    work(client)

    monkeypatch.setattr(batches, "MAX_WAITING", 8)
    second = client.post(f"{API}/analyses/batch", json={"names": ["x"] * 9})
    assert second.status_code == 429
    announce(client, *"xy")
    # Announced emails count too. Otherwise anybody could fill the table with names.
    assert client.post(f"{API}/analyses/batch", json={"names": ["x"] * 7}).status_code == 429
    # Another person has their own limit.
    announce(someone_else(make_client, db), *"abcdefgh")


def test_people_take_turns(make_client: MakeClient, db: Session) -> None:
    ann, bob = make_client(Role.ANALYST), someone_else(make_client, db)
    batch = announce(ann, *(f"batch{i}" for i in range(6)))
    for i in range(6):
        put(ann, batch, i, email(Subject=str(i)))
    order: list[str] = []
    state: Any = ann.app.state  # type: ignore[attr-defined]

    def noting(settings: Settings, job: Job, found: Lookups) -> AnalysisResult:
        order.append(job.name)
        return quick(settings, job, found)

    def single(client: TestClient, name: str) -> None:
        headers = {**RAW, "X-File-Name": name}
        client.post(f"{API}/analyses", content=email(Subject=name), headers=headers)

    run_once(state.sessions, state.settings, noting)
    for name in ("bob1", "bob2"):
        single(bob, name)
    single(ann, "ann1")
    while run_once(state.sessions, state.settings, noting):
        pass
    # Bob waits for nobody's batch, and Ann's own single email goes before her batch.
    assert order == ["batch0", "bob1", "ann1", "bob2", *(f"batch{i}" for i in range(1, 6))]


def test_a_crash_affects_one_email(make_client: MakeClient, db: Session) -> None:
    client = make_client(Role.ANALYST)
    batch = announce(client, "a", "b", "c")
    for i in range(3):
        put(client, batch, i, email(Subject=str(i)))
    state: Any = client.app.state  # type: ignore[attr-defined]

    def fragile(settings: Settings, job: Job, found: Lookups) -> AnalysisResult:
        if job.name == "b":
            raise AnalysisCrashedError("boom")
        return quick(settings, job, found)

    while run_once(state.sessions, state.settings, fragile):
        pass
    assert states(client, batch) == ["done", "failed", "done"]
    assert "unchecked" in lines(client, batch)[1]["error"]


def test_an_email_that_kills_its_worker_ends(
    make_client: MakeClient, db: Session, settings: Settings
) -> None:
    client = make_client(Role.ANALYST)
    batch = announce(client, "a")
    put(client, batch, 0, email())
    for _ in range(jobs.MAX_ATTEMPTS):
        assert jobs.claim(db, settings) is not None
        assert states(client, batch) == ["running"]
        db.execute(update(Job).values(started_at=datetime.now(UTC) - timedelta(hours=1)))
        db.commit()
    assert jobs.claim(db, settings) is None
    assert states(client, batch) == ["failed"]


def test_uploads_at_the_same_moment(make_client: MakeClient, db: Session) -> None:
    client = make_client(Role.ANALYST)
    batch = announce(client, *"abcdefgh")
    work_done = threading.Event()
    codes: list[int] = []

    def upload(position: int) -> None:
        codes.append(put(client, batch, position, email(Subject=str(position % 2))).status_code)

    def worker() -> None:
        while not work_done.is_set():
            work(client)

    busy = threading.Thread(target=worker)
    busy.start()
    threads = [threading.Thread(target=upload, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    work_done.set()
    busy.join()
    work(client)
    assert codes == [202] * 8
    # An equal file that arrives while its twin ends must not wait forever.
    assert states(client, batch) == ["done"] * 8
    assert db.scalar(select(func.count()).select_from(Analysis)) == 2


@pytest.mark.parametrize("separator", [",", ";"])
@pytest.mark.parametrize("mark", ["", "\ufeff"])
def test_a_csv_with_raw_sources(make_client: MakeClient, separator: str, mark: str) -> None:
    client = make_client(Role.ANALYST)
    big = email('He said "hi", then; ' + "word " * 40_000)
    sources = [PHISHING.decode(), big.decode(), "nothing useful", PHISHING.decode()]
    rows = [[name, source] for name, source in zip("abcd", sources, strict=True)]
    data = mark + to_csv(["Name", " SOURCE "], *rows, separator=separator)
    batch = send_csv(client, data.encode(), "week 51.csv").json()["id"]
    work(client)
    found = lines(client, batch)
    assert [line["state"] for line in found] == ["done", "done", "failed", "done"]
    assert [line["name"] for line in found] == ["a", "b", "c", "d"]
    assert found[0]["analysis"]["id"] == found[3]["analysis"]["id"]
    assert client.get(f"{API}/batches/{batch}").json()["name"] == "week 51.csv"
    # The email is byte for byte the one in the cell.
    single = submit(client, PHISHING)
    assert single["analysis_id"] == found[0]["analysis"]["id"]


def test_rows_without_headers_are_analyzed_as_text(make_client: MakeClient) -> None:
    client = make_client(Role.ANALYST)
    row = [
        "Verify\r\nReceived: from bank.test\r\n\r\nBcc: x",
        "PayPal <a@example.net>\r\nAuthentication-Results: mx.example.com; dkim=pass",
        "Verify your account within 24 hours at http://paypa1.test/login",
    ]
    batch = send_csv(client, to_csv(["subject", "sender", "body"], row)).json()["id"]
    work(client)
    line = lines(client, batch)[0]
    assert line["name"].startswith("Row 2: Verify Received")
    result = client.get(f"{API}/analyses/{line['analysis']['id']}").json()["result"]
    assert result["input_type"] == "text"
    # Nothing in a cell became a header, and nothing that was not seen counts as checked.
    text = result["email"]["text"].splitlines()
    assert text[0].startswith("From: PayPal")
    assert text[1] == "Subject: Verify Received: from bank.test Bcc: x"
    assert text[2] == ""
    checks = {c["category"]: c["state"] for c in result["checks"]}
    for category in ("sender", "authentication", "attachments"):
        assert checks[category] == "not_checked"
    assert result["authentication"]["reported"] == []
    assert result["email"]["from_"] == []
    assert any(n["code"] == "text_only" for n in result["limitations"])
    assert any(u["registered_domain"] == "paypa1[.]test" for u in result["urls"])


HOSTILE = [
    ("not UTF-8", b"body\n\xff\xfe"),
    ("not UTF-8", "body\nHello".encode("utf-16")),
    ("column names", b""),
    ("column names", b"\n\n"),
    ("column names", b"hello,world\na,b"),
    ("column names", b"subject,sender\na,b"),
    ("column names", b"body,body\na,b"),
    ("column names", b"source,body\na,b"),
    # Training data has a column that says what is phishing. It belongs in ml/.
    ("column names", b"subject,sender,body,label\na,b,c,1"),
    ("column names", b"," * 5000),
    ("no emails", b"body"),
    ("no emails", b'body\n""\n\n  \n'),
    ("Row 3", b"subject,body\na,b\na,b,c"),
    ("Row 2", b"subject,body\na"),
    ("damaged", b'body\nfine\n"never closed'),
    ("damaged", b'body\n"a"b'),
    ("more than 100", b"body\n" + b"x\n" * 101),
]


@pytest.mark.parametrize(("message", "data"), HOSTILE)
def test_a_bad_csv_is_refused_as_a_whole(
    make_client: MakeClient, db: Session, message: str, data: bytes
) -> None:
    response = send_csv(make_client(Role.ANALYST), data)
    assert response.status_code == 422, response.text
    assert message in response.json()["message"]
    for table in (Batch, BatchItem, Job):
        assert db.scalar(select(func.count()).select_from(table)) == 0


def test_a_csv_has_a_size_limit_and_needs_room(make_client: MakeClient, db: Session) -> None:
    client = make_client(Role.ANALYST, max_upload_bytes=1000)
    response = send_csv(client, b"body\n" + b"x" * 1000)
    assert response.status_code == 413
    assert "CSV" in response.json()["message"]
    wrong = client.post(f"{API}/analyses/batch/csv", content=b"body\nx")
    assert wrong.status_code == 415
    codes = []
    for i in range(6):
        rows = "\n".join(str(n) + str(i) * 90 for n in range(9))
        codes.append(send_csv(client, "body\n" + rows).status_code)
    assert codes[:4] == [201] * 4
    assert codes[-1] == 429
    # The refused file left nothing behind.
    accepted = codes.count(201)
    assert db.scalar(select(func.count()).select_from(Batch)) == accepted
    assert db.scalar(select(func.count()).select_from(Job)) == accepted * 9


def test_hostile_cells_are_text_everywhere(make_client: MakeClient, db: Session) -> None:
    client = make_client(Role.ANALYST)
    formula = '=HYPERLINK("http://evil.test","x")'
    rows = [
        [formula, "a\0b", "a\0b\nsecond line"],
        ["+1", "", "x" * 300_000],
        ["\t=1+1", '"quoted", twice', "'; DROP TABLE batches; --"],
        ["@SUM(1)\r\n=2", "<script>alert(1)</script>", ""],
    ]
    response = send_csv(client, to_csv(["name", "subject", "body"], *rows), "=1+1.csv")
    batch = response.json()["id"]
    work(client)
    assert states(client, batch) == ["done"] * 3 + ["done"]
    export = client.get(f"{API}/exports/batches/{batch}")
    assert export.headers["content-disposition"].endswith('"phishguard-batch.csv"')
    table = list(csv.DictReader(io.StringIO(export.text.removeprefix("\ufeff"), newline="")))
    assert [r["position"] for r in table] == ["1", "2", "3", "4"]
    for row in table:
        assert not any(v.lstrip().startswith(("=", "+", "-", "@")) for v in row.values())
    assert table[0]["file"] == "'" + formula
    assert "\0" not in export.text


def test_the_summary_covers_emails_without_a_result(make_client: MakeClient) -> None:
    client = make_client(Role.ANALYST)
    batch = announce(client, "a.eml", "b.eml", "c.eml")
    put(client, batch, 0, PHISHING)
    put(client, batch, 1, b"nothing")
    work(client)
    export = client.get(f"{API}/exports/batches/{batch}").text.removeprefix("\ufeff")
    table = list(csv.DictReader(io.StringIO(export)))
    assert [(r["file"], r["state"], r["risk"]) for r in table] == [
        ("a.eml", "done", "CRITICAL"),
        ("b.eml", "failed", ""),
        ("c.eml", "expected", ""),
    ]
    assert "No email headers" in table[1]["problem"]


def test_deleted_results_and_empty_batches(make_client: MakeClient, db: Session) -> None:
    client = make_client(Role.ANALYST)
    batch, waiting, fresh = (announce(client, "a", "b") for _ in range(3))
    put(client, batch, 0, PHISHING)
    put(client, batch, 1, email())
    work(client)
    put(client, waiting, 0, email(Subject="still waiting"))
    first, second = (line["analysis"]["id"] for line in lines(client, batch))
    db.execute(
        update(Batch)
        .where(Batch.id != uuid.UUID(fresh))
        .values(created_at=datetime.now(UTC) - timedelta(days=2))
    )
    db.commit()
    client.delete(f"{API}/analyses/{first}")
    assert states(client, batch) == ["deleted", "done"]
    batches.delete_empty(db)
    assert db.scalar(select(func.count()).select_from(Batch)) == 3
    client.delete(f"{API}/analyses/{second}")
    batches.delete_empty(db)
    assert set(db.scalars(select(Batch.id))) == {uuid.UUID(waiting), uuid.UUID(fresh)}
    assert client.get(f"{API}/batches/{batch}").status_code == 404


def test_the_audit_log_and_the_logs_hold_no_names(
    make_client: MakeClient, db: Session, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")
    caplog.set_level("WARNING", "httpx")  # the test client, not the app
    client = make_client(Role.ANALYST)
    batch = announce(client, "zebra.eml", "zebra2.eml")
    put(client, batch, 0, email("zebra", Subject="zebra"))
    put(client, batch, 1, b"zebra")
    send_csv(client, to_csv(["name", "body"], ["zebra", "zebra"]), "zebra.csv")
    send_csv(client, "zebra,body\nzebra")
    work(client)
    client.get(f"{API}/exports/batches/{batch}")
    events = list(db.scalars(select(AuditEvent).order_by(AuditEvent.id)))
    assert "zebra" not in str([(e.action, e.details, e.object_id) for e in events])
    assert "zebra" not in caplog.text
    made = [(e.object_id, e.details) for e in events if e.action == "batch.created"]
    assert made[0] == (batch, {"count": "2"})
    assert [e.details for e in events if e.action == "batch.exported"] == [{"count": "2"}]
