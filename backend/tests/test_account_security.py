"""Sign-in and deployment problems found in the review of 2026-12-23."""

import importlib
import logging
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app import cli
from app.db.models import LoginAttempt, LoginSession, Role
from app.db.session import make_sessions
from app.services import auth, passwords
from app.services.attempts import digest, limit
from app.services.errors import SignInRequiredError, TooManyAttemptsError
from app.settings import Settings
from tests.conftest import OTHER_OPTIONS, PASSWORD, MakeClient, add_user, sign_in

API = "/api/v1"
NEW_PASSWORD = "a completely new password 77"  # noqa: S105
ROOT = Path(__file__).parents[2]
load = importlib.import_module("yaml").safe_load  # Installed with the security checker.


def try_password(client: object, email: str, password: str = "wrong") -> int:  # noqa: S107
    response = client.post(  # type: ignore[attr-defined]
        f"{API}/auth/login", json={"email": email, "password": password}
    )
    return int(response.status_code)


@pytest.mark.parametrize("change", ["password", "deactivation"])
def test_a_change_during_the_password_check_wins(
    change: str,
    make_client: MakeClient,
    db: Session,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = add_user(db, Role.ANALYST)
    token = auth.issue_password_link(db, settings, user.id)
    db.commit()
    real = passwords.verify
    done: list[int] = []

    def slow(stored: str | None, password: str) -> bool:
        correct = real(stored, password)
        if not done:
            done.append(1)
            sessions = make_sessions(settings.database_url())
            with sessions() as other:
                if change == "password":
                    auth.set_password(other, settings, token, NEW_PASSWORD, "192.0.2.1")
                else:
                    other.merge(user).is_active = False
                    other.commit()
            sessions.kw["bind"].dispose()
        return correct

    monkeypatch.setattr(passwords, "verify", slow)
    assert try_password(make_client(), user.email, PASSWORD) == 401
    assert db.scalar(select(func.count()).select_from(LoginSession)) == 0


@pytest.mark.parametrize(
    "changes",
    [({"role": "administrator"},), ({"is_active": False}, {"is_active": True})],
)
def test_a_password_link_ends_when_access_changes(
    changes: tuple[dict[str, object], ...], make_client: MakeClient
) -> None:
    admin = make_client(Role.ADMINISTRATOR)
    made = admin.post(
        f"{API}/users", json={"email": "v@example.com", "name": "V", "role": "viewer"}
    ).json()
    for change in changes:
        url = f"{API}/users/{made['user']['id']}"
        assert admin.patch(url, json=change).status_code == 200
    used = make_client().post(
        f"{API}/auth/password-reset", json={"token": made["token"], "password": PASSWORD}
    )
    assert used.status_code == 400


def test_ipv6_addresses_of_one_network_share_a_limit(make_client: MakeClient, db: Session) -> None:
    add_user(db, Role.ANALYST)
    settings = {"environment": "production", "public_host": "pg.example.com"}
    found = []
    for i in range(7):
        client = make_client(peer=f"2001:db8:1:1::{i + 1:x}", **settings)
        client.base_url = "https://pg.example.com"
        found.append(try_password(client, "analyst@example.com"))
    assert found == [401] * 5 + [429] * 2
    other = make_client(peer="2001:db8:1:2::1", **settings)
    other.base_url = "https://pg.example.com"
    assert try_password(other, "analyst@example.com") == 401


def test_correct_passwords_do_not_use_up_the_limit_of_an_office(
    make_client: MakeClient, db: Session
) -> None:
    client = make_client(login_max_per_ip=3)
    for i in range(6):
        add_user(db, Role.VIEWER, f"u{i}@example.com")
        assert try_password(client, f"u{i}@example.com", PASSWORD) == 200
    # Somebody's correct password does not forgive the guesses of others.
    found = []
    for i in range(4):
        found.append(try_password(client, f"nobody{i}@example.com"))
        if i == 1:
            assert try_password(client, "u0@example.com", PASSWORD) == 200
    assert found == [401, 401, 401, 429]


def test_waiting_as_long_as_told_is_enough(
    db: Session, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_user(db, Role.ANALYST)
    clock = [datetime.now(UTC)]

    class Clock(datetime):
        @classmethod
        def now(cls, tz: object = None) -> datetime:  # type: ignore[override]
            return clock[0]

    def enter(password: str) -> None:
        auth.login(db, settings, "analyst@example.com", password, "192.0.2.9")

    monkeypatch.setattr(auth, "datetime", Clock)
    for _ in range(5):
        with pytest.raises(SignInRequiredError):
            enter("wrong")
        clock[0] += timedelta(seconds=10)
    wait = 0
    for _ in range(3):
        clock[0] += timedelta(minutes=2)
        with pytest.raises(TooManyAttemptsError) as refused:
            enter(PASSWORD)
        wait = refused.value.retry_after
    # A session would need the real time, so only the limit is checked here.
    clock[0] += timedelta(seconds=wait + 1)
    limit(db, settings, [(digest("login|analyst@example.com|192.0.2.9"), 5)], clock[0])


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("POST", "/auth/login", b'{"email": "a\\u0000@example.com", "password": "x"}'),
        ("POST", "/auth/login", b'{"email": "a@example.com", "password": "x\\ud800"}'),
        ("POST", "/auth/password-reset", b'{"token": "a\\ud800", "password": "x"}'),
        ("POST", "/users", b'{"email": "b@example.com", "name": "B\\u0000", "role": "viewer"}'),
        ("GET", "/audit?before=99999999999999999999", None),
        ("GET", "/users?offset=99999999999999999999", None),
    ],
)
def test_odd_input_is_refused_and_not_a_server_error(
    method: str, path: str, body: bytes | None, make_client: MakeClient
) -> None:
    admin = make_client(Role.ADMINISTRATOR)
    headers = {"Content-Type": "application/json"}
    response = admin.request(method, f"{API}{path}", content=body, headers=headers)
    assert response.status_code == 422, response.text


def test_a_page_that_refreshes_alone_does_not_keep_the_session(
    make_client: MakeClient, db: Session
) -> None:
    client = make_client(Role.ANALYST)

    def seen_after(headers: dict[str, str]) -> timedelta:
        earlier = datetime.now(UTC) - timedelta(minutes=30)
        db.execute(update(LoginSession).values(last_seen_at=earlier))
        db.commit()
        assert client.get(f"{API}/stats", headers=headers).status_code == 200
        db.rollback()
        return datetime.now(UTC) - db.scalars(select(LoginSession.last_seen_at)).one()

    assert seen_after({"X-Unattended": "1"}) > timedelta(minutes=29)
    assert seen_after({}) < timedelta(minutes=1)


def test_a_session_that_ends_during_a_request_is_no_server_error(
    make_client: MakeClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = make_client(Role.ANALYST)
    db.execute(update(LoginSession).values(last_seen_at=datetime.now(UTC) - timedelta(minutes=5)))
    db.commit()

    def ends(**amount: float) -> timedelta:
        if amount == {"minutes": 1}:
            db.execute(delete(LoginSession))
            db.commit()
        return timedelta(**amount)

    monkeypatch.setattr(auth, "timedelta", ends)
    assert client.get(f"{API}/auth/me").status_code == 200
    assert client.get(f"{API}/auth/me").status_code == 401


def test_renaming_leaves_a_trace(make_client: MakeClient) -> None:
    admin = make_client(Role.ADMINISTRATOR)
    me = admin.get(f"{API}/auth/me").json()
    admin.patch(f"{API}/users/{me['id']}", json={"name": "Somebody Else"})
    event = admin.get(f"{API}/audit").json()["items"][0]
    assert event["action"] == "user.renamed"
    assert event["details"] == {"before": me["name"], "after": "Somebody Else"}
    # The same name again is no change.
    admin.patch(f"{API}/users/{me['id']}", json={"name": "Somebody Else"})
    assert admin.get(f"{API}/audit").json()["items"][0]["id"] == event["id"]


def test_addresses_with_unusual_capitals_can_sign_in(make_client: MakeClient, db: Session) -> None:
    add_user(db, Role.VIEWER, "ΝΙΚΟΣ@example.com")
    sign_in(make_client(), "ΝΙΚΟΣ@example.com")


def test_a_short_address_does_not_forbid_every_password() -> None:
    passwords.check_strength("purple-Jungle-441", "j@example.com")
    with pytest.raises(Exception, match="email address"):
        passwords.check_strength("jordan-Purple-441", "jordan@example.com")


def test_setup_fills_empty_lines(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    file = tmp_path / ".env"
    file.write_text("PHISHGUARD_DB_OWNER_PASSWORD=kept\nPHISHGUARD_DB_APP_PASSWORD=\n")
    monkeypatch.setattr(cli, "ENV_FILE", file)
    cli.setup()
    made = Settings(_env_file=file)
    assert made.db_owner_password.get_secret_value() == "kept"
    assert len(made.db_app_password.get_secret_value()) >= 20
    assert len(made.secret_key.get_secret_value()) >= 20


def test_the_command_line_says_when_the_database_is_down(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "Settings", lambda: settings.model_copy(update={"db_port": 1}))
    command = ["cli", "create-admin", "--email", "a@example.com", "--name", "A"]
    monkeypatch.setattr(sys, "argv", command)
    assert cli.main() == 1
    assert "does not answer" in capsys.readouterr().err


def test_a_server_error_can_be_found_in_the_log(
    make_client: MakeClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    client = make_client(Role.ANALYST)

    def fail(*_: object, **__: object) -> None:
        raise RuntimeError("private text")

    monkeypatch.setattr("app.services.stats.collect", fail)
    with caplog.at_level(logging.ERROR, "phishguard"):
        response = client.get(f"{API}/stats")
    assert response.status_code == 500
    assert response.json()["request_id"] in caplog.text
    assert "private text" not in caplog.text


def test_settings_refuse_an_odd_dns_server(make_client: MakeClient) -> None:
    admin = make_client(Role.ADMINISTRATOR)
    body = {"dkim_lookup": True, "dns_servers": ["fe80::1%a\0"], **OTHER_OPTIONS}
    assert admin.put(f"{API}/settings", json=body).status_code == 422


@pytest.mark.parametrize("name", ["compose.yaml", "compose.production.yaml"])
def test_the_database_log_leaves_out_values(name: str) -> None:
    services = load((ROOT / name).read_text("utf-8"))["services"]
    assert "log_error_verbosity=terse" in services["db"]["command"]


def test_the_worker_shares_no_network_with_the_api() -> None:
    services = load((ROOT / "compose.production.yaml").read_text("utf-8"))["services"]
    assert not set(services["worker"]["networks"]) & set(services["api"]["networks"])


def test_attempts_hold_no_address(make_client: MakeClient, db: Session) -> None:
    try_password(make_client(), "somebody@example.com")
    keys = db.scalars(select(LoginAttempt.key)).all()
    assert keys
    assert all(len(k) == 32 for k in keys)
