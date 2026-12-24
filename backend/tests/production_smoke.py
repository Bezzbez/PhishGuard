"""Checks a fresh production installation from outside, over HTTPS.

python tests/production_smoke.py <password link from create-admin> <proxy's root.crt> <email>
"""

import base64
import hmac
import http.cookiejar
import json
import ssl
import struct
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

PASSWORD = "correct horse battery staple"  # noqa: S105 - for a throwaway installation
SAMPLES = Path(__file__).parents[2] / "samples" / "phishing"


def main(link: str, certificate: str, email: str) -> None:
    site, token = urlsplit(link), urlsplit(link).fragment
    root = f"https://{site.netloc}"
    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=certificate)),
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
    )
    headers: dict[str, str] = {}

    def call(method: str, path: str, body: object = None) -> Any:
        raw = isinstance(body, bytes)
        kind = "application/octet-stream" if raw else "application/json"
        request = urllib.request.Request(  # noqa: S310 - always https
            f"{root}/api/v1{path}",
            data=body if raw else None if body is None else json.dumps(body).encode(),  # type: ignore[arg-type]
            headers={**headers, "Content-Type": kind},
            method=method,
        )
        try:
            with opener.open(request, timeout=20) as response:
                return json.loads(response.read() or b"null")
        except urllib.error.HTTPError as error:
            raise SystemExit(f"{method} {path}: {error.code} {error.read().decode()}") from None

    with opener.open(f"{root}/", timeout=20) as page:
        assert b"<title>PhishGuard" in page.read()
        assert page.headers["Strict-Transport-Security"]
        assert "default-src 'none'" in page.headers["Content-Security-Policy"]
        assert "Server" not in page.headers
    status, location = _without_following(f"http://{site.netloc}/")
    assert (status, location) == (308, f"{root}/")

    call("POST", "/auth/password-reset", {"token": token, "password": PASSWORD})
    me = call("POST", "/auth/login", {"email": email, "password": PASSWORD})["me"]
    headers["X-CSRF-Token"] = me["csrf_token"]
    for sample, risk in (("credential-paypal.eml", "CRITICAL"), ("qr-code.eml", None)):
        sent = call("POST", "/analyses", (SAMPLES / sample).read_bytes())
        analysis = sent["analysis_id"]  # Known at once when this email was examined before.
        deadline = time.monotonic() + 60
        while analysis is None:
            assert time.monotonic() < deadline, "the worker did not answer"
            time.sleep(0.5)
            job = call("GET", f"/jobs/{sent['job_id']}")
            assert job["status"] != "failed", job
            analysis = job["analysis_id"]
        saved = call("GET", f"/analyses/{analysis}")["result"]
        assert risk in {None, saved["risk_class"]}
        print(sample, saved["risk_class"], saved["score"])
        if sample == "qr-code.eml":
            # Proves that the image reader works inside the locked-down container.
            assert any(u["source"] == "QR code" for u in saved["urls"]), saved["urls"]
    status = call("GET", "/status")
    assert status["worker_running"]

    # Proves that the key for the second step reaches the web app, and only the web app.
    secret = call("POST", "/auth/second-step", {"password": PASSWORD})["secret"]
    codes = call("POST", "/auth/second-step/confirm", {"code": _code(secret, -1)})["codes"]
    assert len(codes) == 10
    login = {"email": email, "password": PASSWORD}
    for code in (_code(secret), codes[0]):
        assert call("POST", "/auth/login", login)["me"] is None
        me = call("POST", "/auth/login/code", {"code": code})["me"]
        headers["X-CSRF-Token"] = me["csrf_token"]
    print("production works:", status)


def _code(secret: str, ahead: int = 0) -> str:
    """What an authenticator app shows, `ahead` periods of 30 seconds from now."""
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    digest = hmac.new(key, struct.pack(">Q", int(time.time()) // 30 + ahead), "sha1").digest()
    number = struct.unpack_from(">I", digest, digest[-1] & 15)[0] & 0x7FFFFFFF
    return f"{number % 1_000_000:06}"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def _without_following(url: str) -> tuple[int, str | None]:
    try:
        with urllib.request.build_opener(_NoRedirect).open(url, timeout=20) as answer:
            return answer.status, None
    except urllib.error.HTTPError as error:
        return error.code, error.headers["Location"]


if __name__ == "__main__":
    main(*sys.argv[1:4])
