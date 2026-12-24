"""One error format for the whole API. Errors never include stack traces or email content."""

import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import DataError
from starlette.exceptions import HTTPException

from app.services.errors import ServiceError, TooManyAttemptsError

log = logging.getLogger("phishguard")


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: str


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(code)
        self.status, self.code, self.message = status, code, message


def _reply(
    status: int, code: str, message: str, headers: dict[str, str] | None = None
) -> JSONResponse:
    request_id = uuid.uuid4().hex
    log.info("request failed: status=%s code=%s request_id=%s", status, code, request_id)
    body = ErrorBody(code=code, message=message, request_id=request_id)
    headers = {**(headers or {}), "X-Request-ID": request_id}
    return JSONResponse(body.model_dump(), status_code=status, headers=headers)


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def api_error(_: Request, error: ApiError) -> JSONResponse:
        return _reply(error.status, error.code, error.message)

    @app.exception_handler(ServiceError)
    async def service_error(_: Request, error: ServiceError) -> JSONResponse:
        headers = (
            {"Retry-After": str(error.retry_after)}
            if isinstance(error, TooManyAttemptsError)
            else None
        )
        return _reply(error.status, error.code, error.message, headers)

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, error: HTTPException) -> JSONResponse:
        return _reply(error.status_code, "http_error", str(error.detail))

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, error: RequestValidationError) -> JSONResponse:
        fields = ", ".join(str(e["loc"][-1]) for e in error.errors())
        return _reply(422, "invalid_request", f"Invalid value for: {fields}.")

    @app.exception_handler(DataError)
    async def unstorable(_: Request, __: DataError) -> JSONResponse:
        # A NUL character or a number that is too large. Nothing was saved.
        return _reply(422, "invalid_request", "A value contains something that cannot be stored.")

    @app.exception_handler(Exception)
    async def unexpected(_: Request, error: Exception) -> JSONResponse:
        reply = _reply(500, "internal_error", "Something went wrong on the server. Try again.")
        log.error(
            "unexpected error: type=%s request_id=%s",
            type(error).__name__, reply.headers["X-Request-ID"],
        )  # fmt: skip
        return reply
