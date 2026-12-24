"""The web application."""

import ipaddress
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app.api import (
    accounts,
    analyses,
    batches,
    cases,
    detection,
    errors,
    indicators,
    originals,
    reports,
    stats,
)
from app.db.session import make_sessions
from app.logs import protect_access_log
from app.settings import Settings, get_settings


class PrivateMiddleware:
    """Refuse unencrypted requests from other machines, even if the server listens on 0.0.0.0.

    In production, HTTPS requests from the proxy may come from anywhere.
    """

    def __init__(self, app: ASGIApp, allow_https: bool) -> None:
        self.app = app
        self.allow_https = allow_https

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] == "http"
            and not self._is_local(scope)
            and not (self.allow_https and scope["scheme"] == "https")
        ):
            body = errors.ErrorBody(
                code="local_only", message="Only this computer may connect.", request_id=""
            )
            await JSONResponse(body.model_dump(), status_code=403)(scope, receive, send)
            return
        await self.app(scope, receive, send)

    @staticmethod
    def _is_local(scope: Scope) -> bool:
        client = scope.get("client")
        try:
            return client is not None and ipaddress.ip_address(client[0]).is_loopback
        except ValueError:
            return False


class BodyLimitMiddleware:
    """Stop reading a body that is too large, before anyone has to sign in.

    The endpoints that take an email measure it themselves, after checking who sends it.
    """

    MOST = 1024 * 1024
    UPLOADS = frozenset({"/api/v1/analyses", "/api/v1/analyses/batch/csv"})

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] in self.UPLOADS:
            await self.app(scope, receive, send)
            return
        seen = 0

        async def limited() -> Message:
            nonlocal seen
            message = await receive()
            seen += len(message.get("body", b""))
            if seen > self.MOST:
                raise HTTPException(413, "The request is too large.")
            return message

        await self.app(scope, limited, send)


class SameSiteOnlyMiddleware:
    """Refuse changes that another website asks the browser to make.

    Session tokens protect signed-in requests. This also covers login, which has no session yet.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] not in {"GET", "HEAD", "OPTIONS"}:
            site = Headers(scope=scope).get("sec-fetch-site", "none")
            if site not in {"same-origin", "none"}:
                body = errors.ErrorBody(
                    code="cross_site", message="Another website made this request.", request_id=""
                )
                await JSONResponse(body.model_dump(), status_code=403)(scope, receive, send)
                return
        await self.app(scope, receive, send)


class WebFiles(StaticFiles):
    """Serves the interface. Page addresses such as /users belong to the single index page."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            return await super().get_response(path, scope)
        except HTTPException as error:
            if error.status_code == 404 and not path.startswith("api") and "." not in path:
                return await super().get_response("index.html", scope)
            raise


_CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self'; "
    "connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'"
)
PARTS = (analyses, accounts, batches, cases, detection, indicators, originals, reports, stats)
_WEB = Path(__file__).parents[2] / "frontend" / "dist"


class SecurityHeadersMiddleware:
    """Even if email content were ever rendered as markup, it could not run or load anything."""

    def __init__(self, app: ASGIApp, https_only: bool) -> None:
        self.app = app
        self.https_only = https_only

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Content-Security-Policy"] = _CSP
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
                if self.https_only:
                    # For one year, browsers refuse to open this host without encryption.
                    headers["Strict-Transport-Security"] = "max-age=31536000"
                if scope["path"].startswith("/api/"):
                    headers["Cache-Control"] = "no-store"
            await send(message)

        await self.app(scope, receive, with_headers)


def create_app(settings: Settings | None = None) -> FastAPI:
    protect_access_log()
    settings = settings or get_settings()
    settings.require_secret_key()
    # The default docs page loads scripts from a CDN, so it stays off.
    app = FastAPI(title="PhishGuard", version="0.1.0", docs_url=None, redoc_url=None)
    app.state.settings = settings
    app.state.sessions = make_sessions(settings.database_url())
    errors.install(app)
    for part in PARTS:
        app.include_router(part.router)
    app.add_middleware(BodyLimitMiddleware)
    # The host check stops a website from reaching the API through DNS rebinding.
    # 127.0.0.1 stays allowed in production for the health check inside the container.
    hosts = ["127.0.0.1", settings.public_host if settings.is_production else "localhost"]
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts, www_redirect=False)
    app.add_middleware(SameSiteOnlyMiddleware)
    app.add_middleware(PrivateMiddleware, allow_https=settings.is_production)
    if settings.is_production:
        # Only the proxy can reach the API container, and it replaces any address that a visitor
        # claims. In development nothing may claim an address, or login limits could be avoided.
        app.add_middleware(ProxyHeadersMiddleware, trusted_hosts="*")
    app.add_middleware(SecurityHeadersMiddleware, https_only=settings.is_production)
    # Present after `npm run build`. During development Vite serves the interface instead.
    if _WEB.is_dir():
        app.mount("/", WebFiles(directory=_WEB, html=True))
    return app
