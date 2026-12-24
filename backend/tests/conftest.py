"""Tests use their own database on the real PostgreSQL server and drop it afterwards."""

import secrets
from collections.abc import Callable, Iterator
from typing import Any
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from pydantic import SecretStr
from sqlalchemy.orm import Session

from app.db.admin import connect, ensure_app_role, migrate
from app.db.models import Job, Role, User
from app.db.session import make_sessions
from app.engine.analyze import analyze
from app.engine.models import AnalysisResult, InputType
from app.main import create_app
from app.services import passwords
from app.services.lookups import Lookups
from app.settings import Settings
from app.worker.run import run_once

PASSWORD = "correct horse battery staple"  # noqa: S105
_HASH = passwords.hash_password(PASSWORD)
_TABLES = (
    "users, sessions, password_reset_tokens, login_attempts, audit_events, analyses, findings, "
    "urls, attachments, jobs, cases, case_analyses, case_notes, case_events, shares, verdicts, "
    "indicators, indicator_sightings, allowlist_entries, batches, batch_items, originals, "
    "worker_status, second_factors, recovery_codes, login_challenges"
)

# The settings a test does not care about, as they are after installation.
OTHER_OPTIONS = {"original_days": 0, "require_second_step": False}

type MakeClient = Callable[..., TestClient]


@pytest.fixture(scope="session")
def database() -> Iterator[Settings]:
    base = Settings()
    name = f"phishguard_test_{secrets.token_hex(4)}"
    owner = base.database_url(owner=True)
    key = SecretStr("only for tests, not a secret")
    settings = base.model_copy(update={"db_name": name, "secret_key": key})
    ensure_app_role(owner, base.db_app_password.get_secret_value())
    with connect(owner) as db:
        db.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        migrate(settings.database_url(owner=True))
        yield settings
    finally:
        with connect(owner) as db:
            db.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
def settings(database: Settings) -> Settings:
    with connect(database.database_url(owner=True)) as db:
        db.execute(f"TRUNCATE {_TABLES} RESTART IDENTITY".encode())
        db.execute(
            "UPDATE options SET dkim_lookup = false, dns_servers = '[]', original_days = 0, "
            "require_second_step = false"
        )
    return database


@pytest.fixture
def db(settings: Settings) -> Iterator[Session]:
    sessions = make_sessions(settings.database_url())
    with sessions() as session:
        yield session
    sessions.kw["bind"].dispose()


def add_user(db: Session, role: Role, email: str | None = None) -> User:
    user = User(
        email=email or f"{role.value}@example.com",
        name=f"Test {role.value}",
        role=role.value,
        password_hash=_HASH,
        is_active=True,
    )
    db.add(user)
    db.commit()
    return user


def sign_in(client: TestClient, email: str, password: str = PASSWORD) -> None:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    client.headers["X-CSRF-Token"] = response.json()["me"]["csrf_token"]


@pytest.fixture
def make_client(settings: Settings, db: Session) -> Iterator[MakeClient]:
    """Builds API clients. Give a role to get one that is signed in."""
    apps = []

    def make(role: Role | None = None, *, peer: str = "127.0.0.1", **changes: object) -> TestClient:
        app = create_app(settings.model_copy(update=changes))
        apps.append(app)
        # HTTPS, because the session cookie is Secure.
        client = TestClient(
            app, base_url="https://127.0.0.1", client=(peer, 5000), raise_server_exceptions=False
        )
        if role is not None:
            email = f"{role.value}@example.com"
            if db.query(User).filter(User.email == email).first() is None:
                add_user(db, role)
            sign_in(client, email)
        return client

    yield make
    for app in apps:
        app.state.sessions.kw["bind"].dispose()


def quick(settings: Settings, job: Job, found: Lookups) -> AnalysisResult:
    """Runs the engine in this process. Isolation has its own tests."""
    return analyze(
        job.email or b"",
        InputType(job.input_type),
        limits=settings.limits(),
        trusted_authserv_ids=settings.trusted_ids(),
        embedded_index=job.embedded_index,
        known=found.known,
    )


def work(client: TestClient) -> None:
    state: Any = client.app.state  # type: ignore[attr-defined]
    while run_once(state.sessions, state.settings, quick):
        pass


def submit(client: TestClient, data: bytes, query: str = "", name: str = "a.eml") -> Any:
    """Submit an email, run the worker, and return the finished job."""
    headers = {"Content-Type": "application/octet-stream", "X-File-Name": quote(name)}
    response = client.post(f"/api/v1/analyses{query}", content=data, headers=headers)
    assert response.status_code == 202, response.text
    if response.json()["job_id"] is None:
        return response.json()
    work(client)
    return client.get(f"/api/v1/jobs/{response.json()['job_id']}").json()


def examine(client: TestClient, data: bytes, query: str = "", name: str = "a.eml") -> Any:
    """Submit an email and return the saved analysis."""
    job = submit(client, data, query, name)
    return client.get(f"/api/v1/analyses/{job['analysis_id']}").json()
