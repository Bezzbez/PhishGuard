"""The second sign-in step. Time is moved by hand, because every code works once."""

import base64
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import cli
from app.db.admin import connect
from app.db.models import AuditEvent, RecoveryCode, Role, SecondFactor
from app.services import second_step
from app.services.second_step import code_at
from app.settings import Settings
from tests.conftest import OTHER_OPTIONS, PASSWORD, MakeClient, add_user, sign_in

API = "/api/v1"
STEP = f"{API}/auth/second-step"
ANALYST = "analyst@example.com"


class Clock:
    """The time that the second step sees."""

    def __init__(self) -> None:
        self.at = datetime.now(UTC)

    def now(self, _: object) -> datetime:
        return self.at

    def later(self, seconds: int = 30) -> None:
        self.at += timedelta(seconds=seconds)

    def code(self, secret: bytes, steps: int = 0) -> str:
        return code_at(secret, int(self.at.timestamp()) // 30 + steps)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    clock = Clock()
    monkeypatch.setattr(second_step, "datetime", clock)
    return clock


def enroll(client: TestClient, clock: Clock) -> tuple[bytes, list[str]]:
    """Turn the second step on. The next code is free to use."""
    made = client.post(STEP, json={"password": PASSWORD})
    assert made.status_code == 201, made.text
    secret = base64.b32decode(made.json()["secret"])
    done = client.post(f"{STEP}/confirm", json={"code": clock.code(secret)})
    assert done.status_code == 200, done.text
    clock.later()
    return secret, done.json()["codes"]


def password_step(client: TestClient, email: str = ANALYST) -> Any:
    response = client.post(f"{API}/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return response.json()["me"]


def code_step(client: TestClient, code: str) -> int:
    status: int = client.post(f"{API}/auth/login/code", json={"code": code}).status_code
    return status


def test_codes_match_the_standard() -> None:
    # RFC 6238, appendix B, the last six digits.
    secret = b"12345678901234567890"
    for time, code in ((59, "287082"), (1111111109, "081804"), (20000000000, "353130")):
        assert code_at(secret, time // 30) == code


def test_signing_in_needs_the_password_and_a_code(
    make_client: MakeClient, clock: Clock, db: Session
) -> None:
    secret, _ = enroll(make_client(Role.ANALYST), clock)
    client = make_client()
    assert password_step(client) is None
    # The password alone opens nothing.
    assert "__Host-phishguard" not in client.cookies
    assert client.get(f"{API}/auth/me").status_code == 401
    assert client.get(f"{API}/analyses").status_code == 401
    succeeded = select(AuditEvent).where(AuditEvent.action == "login.succeeded")
    before = len(db.scalars(succeeded).all())
    assert code_step(client, "000000") == 422
    assert client.get(f"{API}/auth/me").status_code == 401
    assert code_step(client, clock.code(secret)) == 200
    me = client.get(f"{API}/auth/me").json()
    assert me["second_step"] is True
    assert me["email"] == ANALYST
    assert len(db.scalars(succeeded).all()) == before + 1


def test_a_code_works_once_and_not_for_long(make_client: MakeClient, clock: Clock) -> None:
    secret, _ = enroll(make_client(Role.ANALYST), clock)
    code = clock.code(secret)
    first, second = make_client(), make_client()
    password_step(first)
    password_step(second)
    assert code_step(first, code) == 200
    # Someone who watched the code being typed cannot use it again.
    assert code_step(second, code) == 422
    clock.later(120)
    assert code_step(second, clock.code(secret, -2)) == 422
    # A phone that is half a minute behind still works, and spaces do not matter.
    late = clock.code(secret, -1)
    assert code_step(second, f" {late[:3]} {late[3:]} ") == 200


def test_the_place_between_the_steps_is_short_and_used_once(
    make_client: MakeClient, clock: Clock, settings: Settings
) -> None:
    secret, _ = enroll(make_client(Role.ANALYST), clock)
    client = make_client()
    password_step(client)
    cookie = client.cookies["__Host-phishguard-step"]
    assert code_step(client, clock.code(secret)) == 200
    clock.later()
    again = make_client()
    again.cookies.set("__Host-phishguard-step", cookie)
    assert code_step(again, clock.code(secret)) == 401
    password_step(again)
    with connect(settings.database_url(owner=True)) as owner:
        owner.execute("UPDATE login_challenges SET expires_at = now()")
    assert code_step(again, clock.code(secret)) == 401
    assert code_step(make_client(), clock.code(secret)) == 401


def test_guessing_codes_is_limited_across_addresses(
    make_client: MakeClient, clock: Clock, db: Session
) -> None:
    secret, _ = enroll(make_client(Role.ANALYST), clock)
    attackers = [make_client() for _ in range(3)]
    for attacker in attackers:
        password_step(attacker)
    seen = [code_step(attackers[i % 3], "000000") for i in range(6)]
    assert seen == [422] * 5 + [429]
    # Even the right code has to wait now.
    assert code_step(attackers[0], clock.code(secret)) == 429
    assert db.scalar(select(SecondFactor.failures)) == 5


def test_too_many_wrong_codes_lock_the_step(
    make_client: MakeClient, clock: Clock, db: Session
) -> None:
    secret, recovery = enroll(make_client(Role.ANALYST), clock)
    db.execute(update(SecondFactor).values(failures=second_step.MOST_FAILURES))
    db.commit()
    client = make_client()
    password_step(client)
    for code in (clock.code(secret), recovery[0]):
        assert code_step(client, code) == 409
    assert client.get(f"{API}/auth/me").status_code == 401


def test_a_recovery_code_works_once(make_client: MakeClient, clock: Clock, db: Session) -> None:
    _, codes = enroll(make_client(Role.ANALYST), clock)
    assert len(set(codes)) == 10
    stored = db.scalars(select(RecoveryCode.code_hash)).all()
    assert all(c.encode() not in stored for c in codes)
    client = make_client()
    password_step(client)
    assert code_step(client, codes[0].lower().replace("-", " ")) == 200
    assert client.get(STEP).json() == {
        "enabled": True, "required": False, "recovery_codes_left": 9,
    }  # fmt: skip
    password_step(client)
    assert code_step(client, codes[0]) == 422


def test_the_password_is_needed_to_attach_a_phone(
    make_client: MakeClient, clock: Clock, db: Session
) -> None:
    client = make_client(Role.ANALYST)
    statuses = [client.post(STEP, json={"password": "wrong"}).status_code for _ in range(6)]
    assert statuses == [422] * 5 + [429]
    assert db.scalars(select(SecondFactor)).all() == []


def test_an_unfinished_setup_changes_nothing(make_client: MakeClient, clock: Clock) -> None:
    client = make_client(Role.ANALYST)
    first = base64.b32decode(client.post(STEP, json={"password": PASSWORD}).json()["secret"])
    assert client.get(STEP).json()["enabled"] is False
    assert password_step(make_client()) is not None
    # Starting again replaces the first secret.
    second = base64.b32decode(client.post(STEP, json={"password": PASSWORD}).json()["secret"])
    confirm = f"{STEP}/confirm"
    assert client.post(confirm, json={"code": clock.code(first)}).status_code == 422
    assert client.post(confirm, json={"code": clock.code(second)}).status_code == 200
    # Once it is on, a session cannot swap the phone.
    assert client.post(STEP, json={"password": PASSWORD}).status_code == 409


def test_turning_it_on_ends_other_sessions(make_client: MakeClient, clock: Clock) -> None:
    here, elsewhere = make_client(Role.ANALYST), make_client(Role.ANALYST)
    enroll(here, clock)
    assert here.get(f"{API}/auth/me").status_code == 200
    assert elsewhere.get(f"{API}/auth/me").status_code == 401


def test_turning_it_off_and_new_recovery_codes_need_a_code(
    make_client: MakeClient, clock: Clock
) -> None:
    client = make_client(Role.ANALYST)
    secret, old = enroll(client, clock)
    for action in ("recovery-codes", "off"):
        assert client.post(f"{STEP}/{action}", json={"code": "000000"}).status_code == 422
    new = client.post(f"{STEP}/recovery-codes", json={"code": clock.code(secret)}).json()["codes"]
    assert not set(new) & set(old)
    assert client.post(f"{STEP}/off", json={"code": old[1]}).status_code == 422
    assert client.post(f"{STEP}/off", json={"code": new[1]}).status_code == 204
    assert password_step(make_client()) is not None


def test_a_new_password_does_not_skip_the_code(make_client: MakeClient, clock: Clock) -> None:
    analyst = make_client(Role.ANALYST)
    enroll(analyst, clock)
    user_id = analyst.get(f"{API}/auth/me").json()["id"]
    waiting = make_client()
    password_step(waiting)
    link = make_client(Role.ADMINISTRATOR).post(f"{API}/users/{user_id}/password-link").json()
    body = {"token": link["token"], "password": PASSWORD}
    assert make_client().post(f"{API}/auth/password-reset", json=body).status_code == 204
    # A sign-in that began with the old password has to start again.
    assert code_step(waiting, "000000") == 401
    assert password_step(make_client()) is None


def test_an_administrator_can_remove_a_lost_phone(
    make_client: MakeClient, clock: Clock, db: Session
) -> None:
    analyst, admin = make_client(Role.ANALYST), make_client(Role.ADMINISTRATOR)
    enroll(analyst, clock)
    enroll(admin, clock)
    shown = {u["email"]: u for u in admin.get(f"{API}/users").json()["items"]}
    assert shown[ANALYST]["second_step"] is True
    url = f"{API}/users/{shown[ANALYST]['id']}/second-step"
    assert analyst.delete(url).status_code == 403
    assert admin.delete(url).status_code == 204
    assert admin.delete(url).status_code == 409
    assert analyst.get(f"{API}/auth/me").status_code == 401
    assert password_step(make_client()) is not None
    # Their own needs a code, as for everyone.
    me = shown["administrator@example.com"]["id"]
    assert admin.delete(f"{API}/users/{me}/second-step").status_code == 409
    actions = db.scalars(select(AuditEvent.action)).all()
    assert {"second_step.enabled", "second_step.reset"} <= set(actions)


def test_it_can_be_required_for_everyone(make_client: MakeClient, clock: Clock) -> None:
    admin, viewer = make_client(Role.ADMINISTRATOR), make_client(Role.VIEWER)
    body = {"dkim_lookup": False, "dns_servers": [], **OTHER_OPTIONS, "require_second_step": True}
    # Otherwise administrators would lock themselves out with a setting they never tried.
    assert admin.put(f"{API}/settings", json=body).status_code == 409
    enroll(admin, clock)
    assert admin.put(f"{API}/settings", json=body).status_code == 200

    # A session that was already open, and a new one.
    for client in (viewer, make_client(Role.VIEWER)):
        assert client.get(f"{API}/auth/me").json()["must_set_up_second_step"] is True
        for path in ("/analyses", "/cases", "/users"):
            refused = client.get(API + path)
            assert refused.status_code == 403
            assert refused.json()["code"] == "second_step_required"
    secret, _ = enroll(viewer, clock)
    assert viewer.get(f"{API}/cases").status_code == 200
    assert viewer.post(f"{STEP}/off", json={"code": clock.code(secret)}).status_code == 409


def test_secrets_are_encrypted_and_bound_to_the_user(
    make_client: MakeClient, clock: Clock, db: Session, settings: Settings
) -> None:
    secret, _ = enroll(make_client(Role.ANALYST), clock)
    factor = db.scalars(select(SecondFactor)).one()
    assert secret not in factor.secret
    other = add_user(db, Role.VIEWER)
    db.add(SecondFactor(user_id=other.id, secret=factor.secret, confirmed_at=datetime.now(UTC)))
    db.commit()
    moved = make_client()
    password_step(moved, other.email)
    assert code_step(moved, clock.code(secret)) == 409
    # The same with another key, for example after restoring only the database.
    changed = make_client(secret_key=SecretStr("another key, also only for tests"))
    password_step(changed)
    assert code_step(changed, clock.code(secret)) == 409


def test_without_a_secret_key_nothing_is_stored(make_client: MakeClient, db: Session) -> None:
    client = make_client(Role.ANALYST, secret_key=SecretStr(""))
    refused = client.post(STEP, json={"password": PASSWORD})
    assert refused.status_code == 409
    assert "setup command" in refused.json()["message"]
    assert db.scalars(select(SecondFactor)).all() == []


def test_the_qr_code_holds_the_secret(make_client: MakeClient) -> None:
    from app.qr.reader import read_qr_codes

    made = make_client(Role.ANALYST).post(STEP, json={"password": PASSWORD}).json()
    size = len(made["qr"])
    assert all(len(row) == size for row in made["qr"])
    image = Image.new("L", (size + 8, size + 8), 255)
    for y, row in enumerate(made["qr"]):
        for x, dot in enumerate(row):
            if dot == "1":
                image.putpixel((x + 4, y + 4), 0)
    import io

    file = io.BytesIO()
    image.resize((image.width * 8, image.height * 8), Image.Resampling.NEAREST).save(file, "PNG")
    [[text]] = read_qr_codes([file.getvalue()]).texts
    url = urlsplit(text)
    assert (url.scheme, url.netloc) == ("otpauth", "totp")
    assert unquote(url.path) == f"/PhishGuard:{ANALYST}"
    assert parse_qs(url.query) == {"secret": [made["secret"]], "issuer": ["PhishGuard"]}


def test_secrets_and_codes_never_reach_the_log(
    make_client: MakeClient, clock: Clock, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")
    caplog.set_level("WARNING", "httpx")
    client = make_client(Role.ANALYST)
    secret, codes = enroll(client, clock)
    password_step(client)
    assert code_step(client, codes[0]) == 200
    for private in (base64.b32encode(secret).decode(), codes[0], codes[0].replace("-", "")):
        assert private not in caplog.text


def test_the_command_line_can_remove_a_lost_step(
    make_client: MakeClient, clock: Clock, db: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    enroll(make_client(Role.ADMINISTRATOR), clock)
    cli.reset_second_step(db, " Administrator@example.com ")
    assert "Removed" in capsys.readouterr().out
    sign_in(make_client(), "administrator@example.com")


def test_setup_adds_only_what_is_missing(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    file = tmp_path / ".env"
    file.write_text("PHISHGUARD_DB_OWNER_PASSWORD=keep\nPHISHGUARD_DB_APP_PASSWORD=this", "utf-8")
    monkeypatch.setattr(cli, "ENV_FILE", file)
    cli.setup()
    lines = file.read_text("utf-8").splitlines()
    assert lines[:2] == ["PHISHGUARD_DB_OWNER_PASSWORD=keep", "PHISHGUARD_DB_APP_PASSWORD=this"]
    assert len(lines) == 3
    assert lines[2].startswith("PHISHGUARD_SECRET_KEY=")
    assert lines[2].partition("=")[2] not in capsys.readouterr().out
    cli.setup()
    assert file.read_text("utf-8").splitlines() == lines
