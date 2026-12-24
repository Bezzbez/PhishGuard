import logging
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from fastapi.routing import APIRoute
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api import (
    accounts,
    analyses,
    batches,
    cases,
    detection,
    indicators,
    originals,
    reports,
    stats,
)
from app.db.admin import connect, migrate
from app.db.models import AuditEvent, Base, LoginSession, PasswordResetToken, Role, User
from app.db.session import make_sessions
from app.services import passwords
from app.settings import Settings
from tests import (
    matrix_batches,
    matrix_detection,
    matrix_indicators,
    matrix_originals,
    matrix_reports,
    matrix_stats,
)
from tests.conftest import OTHER_OPTIONS, PASSWORD, MakeClient, add_user, sign_in
from tests.helpers import email

API = "/api/v1"
NEW_PASSWORD = "a different long passphrase"  # noqa: S105
ID = "00000000-0000-0000-0000-000000000001"
RAW = {"Content-Type": "application/octet-stream"}

# For each endpoint: a request, then the status for nobody, viewer, analyst and administrator.
MATRIX: dict[tuple[str, str], tuple[dict[str, object], tuple[int, int, int, int]]] = {
    ("GET", "/health"): ({}, (200, 200, 200, 200)),
    ("POST", "/auth/login"): ({"json": {"email": "x@example.com", "password": "x"}}, (401,) * 4),
    ("POST", "/auth/password-reset"): (
        {"json": {"token": "wrong", "password": NEW_PASSWORD}},
        (400,) * 4,
    ),
    ("POST", "/auth/login/code"): ({"json": {"code": "123456"}}, (401,) * 4),
    ("GET", "/auth/second-step"): ({}, (401, 200, 200, 200)),
    ("POST", "/auth/second-step"): ({"json": {"password": "wrong"}}, (401, 422, 422, 422)),
    ("POST", "/auth/second-step/confirm"): ({"json": {"code": "123456"}}, (401, 409, 409, 409)),
    ("POST", "/auth/second-step/recovery-codes"): (
        {"json": {"code": "123456"}},
        (401, 409, 409, 409),
    ),
    ("POST", "/auth/second-step/off"): ({"json": {"code": "123456"}}, (401, 409, 409, 409)),
    ("DELETE", "/users/{user_id}/second-step"): ({}, (401, 403, 403, 404)),
    ("GET", "/auth/me"): ({}, (401, 200, 200, 200)),
    ("POST", "/auth/logout"): ({}, (401, 204, 204, 204)),
    ("POST", "/analyses"): ({"content": email(), "headers": RAW}, (401, 403, 202, 202)),
    ("GET", "/settings"): ({}, (401, 403, 403, 200)),
    ("PUT", "/settings"): (
        {"json": {"dkim_lookup": False, "dns_servers": [], **OTHER_OPTIONS}},
        (401, 403, 403, 200),
    ),
    ("GET", "/analyses"): ({}, (401, 200, 200, 200)),
    ("GET", "/analyses/{analysis_id}"): ({}, (401, 404, 404, 404)),
    ("DELETE", "/analyses/{analysis_id}"): ({}, (401, 403, 404, 404)),
    ("GET", "/jobs/{job_id}"): ({}, (401, 404, 404, 404)),
    ("GET", "/exports/analyses"): ({}, (401, 403, 200, 200)),
    ("GET", "/users"): ({}, (401, 403, 403, 200)),
    ("POST", "/users"): (
        {"json": {"email": "new@example.com", "name": "New", "role": "viewer"}},
        (401, 403, 403, 201),
    ),
    ("PATCH", "/users/{user_id}"): ({"json": {"name": "Other"}}, (401, 403, 403, 404)),
    ("POST", "/users/{user_id}/password-link"): ({}, (401, 403, 403, 404)),
    ("GET", "/audit"): ({}, (401, 403, 403, 200)),
    ("GET", "/cases"): ({}, (401, 200, 200, 200)),
    ("POST", "/cases"): ({"json": {"title": "A case"}}, (401, 403, 201, 201)),
    ("GET", "/cases/{case_id}"): ({}, (401, 404, 404, 404)),
    ("PATCH", "/cases/{case_id}"): ({"json": {"title": "Other"}}, (401, 403, 404, 404)),
    ("POST", "/cases/{case_id}/notes"): ({"json": {"text": "x"}}, (401, 403, 404, 404)),
    ("PUT", "/cases/{case_id}/analyses/{analysis_id}"): ({}, (401, 403, 404, 404)),
    ("DELETE", "/cases/{case_id}/analyses/{analysis_id}"): ({}, (401, 403, 404, 404)),
    ("POST", "/cases/{case_id}/shares"): ({"json": {"user_id": ID}}, (401, 403, 404, 404)),
    ("DELETE", "/cases/{case_id}/shares/{user_id}"): ({}, (401, 403, 404, 404)),
    ("POST", "/analyses/{analysis_id}/shares"): (
        {"json": {"user_id": ID}},
        (401, 403, 404, 404),
    ),
    ("DELETE", "/analyses/{analysis_id}/shares/{user_id}"): ({}, (401, 403, 404, 404)),
    ("POST", "/analyses/{analysis_id}/verdicts"): (
        {"json": {"kind": "spam", "reason": "x"}},
        (401, 403, 404, 404),
    ),
    ("GET", "/people"): ({}, (401, 403, 200, 200)),
    ("GET", "/disagreements"): ({}, (401, 403, 200, 200)),
    **matrix_batches.ROWS,
    **matrix_detection.ROWS,
    **matrix_indicators.ROWS,
    **matrix_originals.ROWS,
    **matrix_reports.ROWS,
    **matrix_stats.ROWS,
}
PARTS = (accounts, analyses, batches, cases, detection, indicators, originals, reports, stats)
ROLES = (None, Role.VIEWER, Role.ANALYST, Role.ADMINISTRATOR)


def test_the_matrix_covers_every_endpoint() -> None:
    routes = [r for m in PARTS for r in m.router.routes if isinstance(r, APIRoute)]
    found = {(method, r.path.removeprefix(API)) for r in routes for method in r.methods or ()}
    assert found == set(MATRIX)


@pytest.mark.parametrize("role", ROLES, ids=lambda r: r or "nobody")
def test_permissions(make_client: MakeClient, role: Role | None) -> None:
    for (method, path), (request, expected) in MATRIX.items():
        # One sign-in per endpoint is more than the login limit allows.
        client = make_client(role, login_max_per_ip=1000)
        url = API + re.sub(r"{\w+}", ID, path)
        response = client.request(method, url, **request)  # type: ignore[arg-type]
        assert response.status_code == expected[ROLES.index(role)], f"{method} {path}"
        # Each client is an app of its own. Together they would use up the database's connections.
        client.app.state.sessions.kw["bind"].dispose()  # type: ignore[attr-defined]


@pytest.mark.parametrize("token", ["", "wrong", "0" * 64])
def test_changes_need_the_csrf_token(make_client: MakeClient, token: str) -> None:
    client = make_client(Role.ADMINISTRATOR)
    client.headers["X-CSRF-Token"] = token
    for (method, path), (request, _) in MATRIX.items():
        if method == "GET" or path in {"/auth/login", "/auth/login/code", "/auth/password-reset"}:
            continue
        url = API + re.sub(r"{\w+}", ID, path)
        response = client.request(method, url, **request)  # type: ignore[arg-type]
        assert response.status_code == 403, f"{method} {path}"


def test_other_websites_cannot_trigger_a_login(make_client: MakeClient) -> None:
    response = make_client().post(
        f"{API}/auth/login",
        json={"email": "a@example.com", "password": "x"},
        headers={"Sec-Fetch-Site": "cross-site"},
    )
    assert response.json()["code"] == "cross_site"


def test_session_cookie_is_protected_and_stored_as_a_hash(
    make_client: MakeClient, db: Session
) -> None:
    add_user(db, Role.VIEWER)
    client = make_client()
    response = client.post(
        f"{API}/auth/login", json={"email": "VIEWER@example.com", "password": PASSWORD}
    )
    cookie = response.headers["set-cookie"]
    for part in ("__Host-phishguard=", "HttpOnly", "Secure", "SameSite=lax", "Path=/"):
        assert part in cookie
    token = re.search(r"phishguard=([^;]+)", cookie)
    assert token
    stored = db.query(LoginSession).one().token_hash
    assert token[1].encode() not in stored
    assert len(stored) == 32


def test_wrong_password_and_unknown_account_look_the_same(
    make_client: MakeClient, db: Session
) -> None:
    add_user(db, Role.VIEWER)
    client = make_client()
    answers = [
        client.post(f"{API}/auth/login", json={"email": e, "password": "wrong"}).json()
        for e in ("viewer@example.com", "nobody@example.com")
    ]
    assert answers[0]["message"] == answers[1]["message"]
    assert answers[0]["code"] == answers[1]["code"]


def test_login_is_limited_without_locking_the_user_out_elsewhere(
    make_client: MakeClient, db: Session
) -> None:
    add_user(db, Role.VIEWER)
    attacker = make_client(login_max_per_account_and_ip=3)
    wrong = {"email": "viewer@example.com", "password": "wrong"}
    codes = [attacker.post(f"{API}/auth/login", json=wrong).status_code for _ in range(4)]
    assert codes == [401, 401, 401, 429]
    # Even the right password is refused there, so guessing cannot continue.
    right = {"email": "viewer@example.com", "password": PASSWORD}
    blocked = attacker.post(f"{API}/auth/login", json=right)
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0
    elsewhere = make_client(peer="127.0.0.2", login_max_per_account_and_ip=3)
    assert elsewhere.post(f"{API}/auth/login", json=right).status_code == 200


def test_one_address_cannot_try_many_accounts(make_client: MakeClient) -> None:
    client = make_client(login_max_per_ip=3)
    codes = [
        client.post(
            f"{API}/auth/login", json={"email": f"u{i}@example.com", "password": "x"}
        ).status_code
        for i in range(4)
    ]
    assert codes == [401, 401, 401, 429]


@pytest.mark.parametrize(
    ("column", "minutes"), [("last_seen_at", 61), ("expires_at", 1), ("last_seen_at", 59)]
)
def test_sessions_expire(make_client: MakeClient, db: Session, column: str, minutes: int) -> None:
    client = make_client(Role.VIEWER)
    past = datetime.now(UTC) - timedelta(minutes=minutes)
    db.execute(update(LoginSession).values({column: past}))
    db.commit()
    expected = 200 if minutes == 59 else 401
    assert client.get(f"{API}/auth/me").status_code == expected


def test_logout_ends_the_session_on_the_server(make_client: MakeClient) -> None:
    client = make_client(Role.VIEWER)
    cookies = dict(client.cookies)
    assert client.post(f"{API}/auth/logout").status_code == 204
    client.cookies.update(cookies)
    assert client.get(f"{API}/auth/me").status_code == 401


def test_new_user_chooses_a_password_once(make_client: MakeClient) -> None:
    admin = make_client(Role.ADMINISTRATOR)
    body = {"email": "Ann@example.com", "name": "Ann", "role": "analyst"}
    created = admin.post(f"{API}/users", json=body).json()
    assert created["user"]["has_password"] is False
    ann = make_client()
    url = f"{API}/auth/password-reset"
    short = ann.post(url, json={"token": created["token"], "password": "short"})
    assert short.status_code == 400
    choice = {"token": created["token"], "password": NEW_PASSWORD}
    assert ann.post(url, json=choice).status_code == 204
    assert ann.post(url, json=choice).status_code == 400
    sign_in(ann, "ann@example.com", NEW_PASSWORD)
    # Addresses differ only in case, so this is the same person.
    duplicate = admin.post(f"{API}/users", json={**body, "email": "ANN@example.com"})
    assert duplicate.status_code == 409


def test_password_reset_ends_old_sessions_and_old_links(
    make_client: MakeClient, db: Session
) -> None:
    viewer = make_client(Role.VIEWER)
    admin = make_client(Role.ADMINISTRATOR)
    viewer_id = viewer.get(f"{API}/auth/me").json()["id"]
    first, second = (
        admin.post(f"{API}/users/{viewer_id}/password-link").json()["token"] for _ in range(2)
    )
    url = f"{API}/auth/password-reset"
    reset = {"password": NEW_PASSWORD}
    assert make_client().post(url, json={**reset, "token": first}).status_code == 400
    db.execute(update(PasswordResetToken).values(expires_at=datetime.now(UTC)))
    db.commit()
    assert make_client().post(url, json={**reset, "token": second}).status_code == 400
    third = admin.post(f"{API}/users/{viewer_id}/password-link").json()["token"]
    assert viewer.get(f"{API}/auth/me").status_code == 200
    assert make_client().post(url, json={**reset, "token": third}).status_code == 204
    assert viewer.get(f"{API}/auth/me").status_code == 401


@pytest.mark.parametrize("change", [{"role": "viewer"}, {"is_active": False}])
def test_access_changes_end_sessions(make_client: MakeClient, change: dict[str, object]) -> None:
    analyst = make_client(Role.ANALYST)
    admin = make_client(Role.ADMINISTRATOR)
    user_id = analyst.get(f"{API}/auth/me").json()["id"]
    assert admin.patch(f"{API}/users/{user_id}", json=change).status_code == 200
    assert analyst.get(f"{API}/auth/me").status_code == 401
    login = {"email": "analyst@example.com", "password": PASSWORD}
    again = make_client().post(f"{API}/auth/login", json=login).status_code
    assert again == (401 if "is_active" in change else 200)


def test_an_administrator_cannot_lock_everyone_out(make_client: MakeClient) -> None:
    admin = make_client(Role.ADMINISTRATOR)
    own_id = admin.get(f"{API}/auth/me").json()["id"]
    for change in ({"role": "viewer"}, {"is_active": False}):
        assert admin.patch(f"{API}/users/{own_id}", json=change).status_code == 409


def test_audit_log_records_actions_without_personal_data(make_client: MakeClient) -> None:
    admin = make_client(Role.ADMINISTRATOR)
    body = {"email": "secret-address@example.com", "name": "Secret Name", "role": "viewer"}
    user_id = admin.post(f"{API}/users", json=body).json()["user"]["id"]
    admin.patch(f"{API}/users/{user_id}", json={"role": "analyst"})
    response = admin.get(f"{API}/audit")
    events = response.json()["items"]
    actions = [e["action"] for e in events]
    assert actions == ["user.role_changed", "user.created", "login.succeeded"]
    assert events[0]["details"] == {"before": "viewer", "after": "analyst"}
    assert events[0]["object_id"] == user_id
    assert "secret" not in response.text.lower()


def test_audit_log_pages_do_not_overlap(make_client: MakeClient, db: Session) -> None:
    admin = make_client(Role.ADMINISTRATOR)
    db.add_all(AuditEvent(action=f"test.{i}", details={}) for i in range(5))
    db.commit()
    first = admin.get(f"{API}/audit?limit=4").json()
    second = admin.get(f"{API}/audit?limit=4&before={first['next_before']}").json()
    ids = [e["id"] for e in first["items"] + second["items"]]
    assert ids == sorted(set(ids), reverse=True)
    assert len(ids) == 6
    assert second["next_before"] is None


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_events SET action = 'x'",
        "DELETE FROM audit_events",
        "TRUNCATE audit_events",
        "DELETE FROM users",
        "UPDATE analyses SET score = 0",
        "UPDATE findings SET position = 0",
        "UPDATE case_notes SET text = 'x'",
        "DELETE FROM case_notes",
        "DELETE FROM case_events",
        "UPDATE verdicts SET kind = 'spam'",
        "DELETE FROM cases",
        "DROP TABLE audit_events",
        "CREATE TABLE public.extra (id int)",
    ],
)
def test_the_app_account_cannot_rewrite_history(settings: Settings, statement: str) -> None:
    with (
        connect(settings.database_url()) as db,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        db.execute(statement.encode())


def test_logs_never_contain_credentials(
    make_client: MakeClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    client = make_client(Role.ADMINISTRATOR)
    body = {"email": "zebra@example.com", "name": "Zebra", "role": "viewer"}
    token = client.post(f"{API}/users", json=body).json()["token"]
    client.post(f"{API}/users", json=body)
    client.post(f"{API}/auth/login", json={"email": "zebra@example.com", "password": "zebra-pw"})
    logged = caplog.text.lower()
    for secret in ("zebra", token.lower(), PASSWORD, client.cookies["__Host-phishguard"].lower()):
        assert secret not in logged


def test_migrations_match_the_models_and_can_be_undone(settings: Settings) -> None:
    owner = settings.database_url(owner=True)
    sessions = make_sessions(owner)
    with sessions() as db:
        context = MigrationContext.configure(db.connection(), opts={"compare_type": True})
        assert compare_metadata(context, Base.metadata) == []
    migrate(owner, "base")
    migrate(owner)
    with sessions() as db:
        assert db.query(User).count() == 0
    sessions.kw["bind"].dispose()


def test_unknown_ids_are_not_found(make_client: MakeClient) -> None:
    admin = make_client(Role.ADMINISTRATOR)
    response = admin.patch(f"{API}/users/{uuid.uuid4()}", json={"name": "X"})
    assert response.status_code == 404


def test_dkim_lookup_is_off_until_an_administrator_turns_it_on(
    make_client: MakeClient, db: Session
) -> None:
    admin = make_client(Role.ADMINISTRATOR)
    url = f"{API}/settings"
    assert admin.get(url).json() == {"dkim_lookup": False, "dns_servers": [], **OTHER_OPTIONS}
    for servers in ([], ["dns.example.com"], ["192.0.2.1", "192.0.2.2", "192.0.2.3", "192.0.2.4"]):
        body = {"dkim_lookup": True, "dns_servers": servers, **OTHER_OPTIONS}
        assert admin.put(url, json=body).status_code == 422
    on = {"dkim_lookup": True, "dns_servers": ["192.0.2.53"], **OTHER_OPTIONS}
    for _ in range(2):
        assert admin.put(url, json=on).json() == on
    assert admin.get(url).json() == on
    query = select(AuditEvent.details).where(AuditEvent.action == "settings.dkim_lookup_changed")
    assert db.scalars(query).all() == [{"before": "off", "after": "on", "servers": "192.0.2.53"}]


def test_only_a_few_passwords_are_checked_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    running, most, lock = 0, 0, threading.Lock()

    class Slow:
        def verify(self, *_: object) -> bool:
            nonlocal running, most
            with lock:
                running += 1
                most = max(most, running)
            time.sleep(0.02)
            with lock:
                running -= 1
            return True

    monkeypatch.setattr(passwords, "_hasher", Slow())
    with ThreadPoolExecutor(20) as pool:
        assert all(pool.map(lambda _: passwords.verify("hash", "password"), range(20)))
    assert most <= 4
