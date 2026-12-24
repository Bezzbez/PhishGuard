import logging
import os
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from app.db.models import Role
from app.engine.models import InputType, Limits
from app.logs import NoQueryStrings
from app.openapi import reference
from app.services import isolation
from app.settings import Settings
from tests.conftest import MakeClient, examine, submit
from tests.helpers import email

SAMPLES = Path(__file__).parents[2] / "samples"
HEADERS = {"Content-Type": "application/octet-stream"}
URL = "/api/v1/analyses"


def test_sample_gives_a_verdict_with_evidence(make_client: MakeClient) -> None:
    data = (SAMPLES / "phishing/credential-paypal.eml").read_bytes()
    result = examine(make_client(Role.ANALYST), data)["result"]
    assert result["risk_class"] == "CRITICAL"
    assert all(f["evidence"] for f in result["findings"])


def test_text_input(make_client: MakeClient) -> None:
    saved = examine(make_client(Role.ANALYST), b"Hello Sam", "?input_type=text")
    assert saved["result"]["risk_class"] == "INSUFFICIENT_EVIDENCE"


@pytest.mark.parametrize(
    ("data", "query", "code"),
    [
        (b"no headers here", "", "not_an_email"),
        (b"", "", "not_an_email"),
        (email(), "?embedded_index=3", "embedded_not_found"),
    ],
)
def test_unusable_emails_fail_with_a_reason(
    make_client: MakeClient, data: bytes, query: str, code: str
) -> None:
    job = submit(make_client(Role.ANALYST), data, query)
    assert job["status"] == "failed"
    assert job["error_code"] == code
    assert job["error_message"]


@pytest.mark.parametrize(
    ("query", "data", "headers", "status", "code"),
    [
        ("", b"x" * 2000, HEADERS, 413, "too_large"),
        ("", email(), {"Content-Type": "text/plain"}, 415, "wrong_content_type"),
        ("?input_type=other", email(), HEADERS, 422, "invalid_request"),
    ],
)
def test_errors_share_one_format(
    make_client: MakeClient,
    query: str,
    data: bytes,
    headers: dict[str, str],
    status: int,
    code: str,
) -> None:
    response = make_client(Role.ANALYST, max_upload_bytes=1000).post(
        URL + query, content=data, headers=headers
    )
    assert response.status_code == status
    body = response.json()
    assert set(body) == {"code", "message", "request_id"}
    assert body["code"] == code
    assert body["message"]


def test_other_machines_and_hosts_are_refused(make_client: MakeClient) -> None:
    assert make_client(peer="192.0.2.7").get("/api/v1/health").status_code == 403
    rebound = make_client().get("/api/v1/health", headers={"Host": "attacker.test"})
    assert rebound.status_code == 400
    assert make_client().get("/api/v1/health").json() == {"status": "up"}


def test_a_huge_request_is_cut_off_before_signing_in(make_client: MakeClient) -> None:
    sent = 0

    def body() -> Iterator[bytes]:
        nonlocal sent
        for _ in range(50):
            sent += 1
            yield b" " * 100_000

    for path in ("/api/v1/auth/login", "/api/v1/auth/password-reset", "/api/v1/cases"):
        response = make_client().post(path, content=body())
        assert response.status_code == 413, path
        assert response.json()["message"] == "The request is too large."
    # An email may be larger, but not from a stranger.
    assert make_client().post(URL, content=b" " * 2_000_000, headers=HEADERS).status_code == 401


PRODUCTION = {"environment": "production", "public_host": "phishguard.example.com"}


def test_production_serves_other_machines_over_https_only(make_client: MakeClient) -> None:
    api = make_client(peer="192.0.2.7", **PRODUCTION)
    proxied = {"Host": "phishguard.example.com", "X-Forwarded-For": "198.51.100.4"}
    health = "http://127.0.0.1/api/v1/health"
    https = api.get(health, headers={**proxied, "X-Forwarded-Proto": "https"})
    assert https.status_code == 200
    assert https.headers["Strict-Transport-Security"] == "max-age=31536000"
    assert api.get(health, headers={**proxied, "X-Forwarded-Proto": "http"}).status_code == 403
    assert api.get(health).status_code == 403
    other = {**proxied, "X-Forwarded-Proto": "https", "Host": "attacker.test"}
    assert api.get(health, headers=other).status_code == 400
    # The container's own health check.
    assert make_client(**PRODUCTION).get(health).status_code == 200


def test_login_limits_use_the_address_from_the_proxy_in_production_only(
    make_client: MakeClient,
) -> None:
    def statuses(api: TestClient, host: str) -> list[int]:
        return [
            api.post(
                "/api/v1/auth/login",
                json={"email": "nobody@example.com", "password": "wrong wrong wrong"},
                headers={
                    "Host": host,
                    "X-Forwarded-For": f"198.51.100.{i}",
                    "X-Forwarded-Proto": "https",
                },
            ).status_code
            for i in range(3)
        ]

    # In development, a made-up address must not start a new count.
    local = make_client(login_max_per_ip=2)
    assert statuses(local, "127.0.0.1") == [401, 401, 429]
    api = make_client(peer="192.0.2.7", login_max_per_ip=2, **PRODUCTION)
    assert statuses(api, "phishguard.example.com") == [401, 401, 401]


@pytest.mark.parametrize(
    "change",
    [
        {"public_host": ""},
        {"public_host": "https://phishguard.example.com"},
        {"public_host": "phishguard.example.com:8443"},
        {"public_host": "*"},
        {"db_app_password": ""},
        {"db_app_password": "changeme"},
        {"db_owner_password": "postgres"},
        {"db_owner_password": "a" * 32},
    ],
)
def test_production_refuses_unsafe_settings(change: dict[str, str]) -> None:
    good = {
        **PRODUCTION,
        "db_app_password": "a" * 32,
        "db_owner_password": "b" * 32,
    }
    assert Settings.model_validate(good).public_url == "https://phishguard.example.com"
    assert Settings.model_validate({**good, "db_owner_password": ""}).is_production
    with pytest.raises(ValidationError):
        Settings.model_validate({**good, **change})


@pytest.mark.parametrize("key", ["", "changeme"])
def test_the_web_app_needs_a_long_secret_key_in_production(
    make_client: MakeClient, key: str
) -> None:
    make_client(secret_key=SecretStr(key))
    with pytest.raises(ValueError, match="PHISHGUARD_SECRET_KEY"):
        make_client(secret_key=SecretStr(key), **PRODUCTION)


def test_lookups_cannot_be_turned_on_without_a_way_to_the_internet(make_client: MakeClient) -> None:
    admin = make_client(Role.ADMINISTRATOR, allow_lookups=False)
    body = {
        "dkim_lookup": True,
        "dns_servers": ["192.0.2.53"],
        "original_days": 0,
        "require_second_step": False,
    }
    refused = admin.put("/api/v1/settings", json=body)
    assert refused.status_code == 422
    assert "off the internet" in refused.json()["message"]
    assert admin.put("/api/v1/settings", json={**body, "dkim_lookup": False}).status_code == 200


def test_logs_never_contain_email_content(
    make_client: MakeClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    caplog.set_level(logging.WARNING, "httpx")  # the test client, not the app
    api = make_client(Role.ANALYST)
    submit(api, email("zebra-body", Subject="zebra-subject"), name="zebra-name.eml")
    submit(api, b"zebra-only")
    api.get("/api/v1/analyses?q=zebra-search")
    assert "zebra" not in caplog.text


def _hang(*args: object, **kwargs: object) -> None:
    time.sleep(60)


def _die(*args: object, **kwargs: object) -> None:
    os._exit(3)


def _run(timeout: float) -> None:
    isolation.run_isolated(
        email(),
        InputType.EMAIL,
        limits=Limits(),
        trusted=frozenset(),
        embedded_index=None,
        timeout=timeout,
    )


def test_a_hanging_analysis_is_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(isolation, "_work", _hang)
    start = time.perf_counter()
    with pytest.raises(isolation.AnalysisTimeoutError):
        _run(timeout=1)
    assert time.perf_counter() - start < 10


def test_a_crashing_analysis_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(isolation, "_work", _die)
    with pytest.raises(isolation.AnalysisCrashedError):
        _run(timeout=20)


def test_responses_carry_a_strict_content_policy(make_client: MakeClient) -> None:
    headers = make_client().get("/api/v1/health").headers
    assert "script-src 'self'" in headers["content-security-policy"]
    assert "unsafe" not in headers["content-security-policy"]
    assert headers["cache-control"] == "no-store"


def test_the_start_file_stays_light() -> None:
    """Every analysis process loads it again, so a heavy import would slow each analysis."""
    code = "import sys, app.__main__, app.services.isolation as _; print(*sys.modules)"
    loaded = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    ).stdout.split()
    assert not {"sqlalchemy", "fastapi", "uvicorn", "alembic", "argon2"} & set(loaded)


def test_access_log_drops_search_words() -> None:
    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1", "GET", "/api/v1/analyses?q=sam%40example.com", "1.1", 200), None,
    )  # fmt: skip
    assert NoQueryStrings().filter(record)
    assert record.getMessage() == '127.0.0.1:1 - "GET /api/v1/analyses HTTP/1.1" 200'


def test_the_api_reference_is_up_to_date() -> None:
    written = (SAMPLES.parent / "docs" / "API.md").read_text("utf-8")
    assert "| `POST /api/v1/auth/login` |" in written
    assert written == reference(), "Run: uv run python -m app.openapi reference > ../docs/API.md"
