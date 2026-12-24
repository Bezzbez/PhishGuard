"""Who is asking, and may they? Every endpoint except login and health uses one of these."""

from collections.abc import Callable, Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.db.models import Role
from app.services import auth
from app.services.auth import CurrentUser
from app.services.errors import ForbiddenError, SecondStepRequiredError
from app.settings import Settings

# The __Host- prefix makes browsers insist on Secure and on this exact host.
COOKIE = "__Host-phishguard"
# Holds the place between the password and the code. It opens nothing by itself.
STEP_COOKIE = "__Host-phishguard-step"
_RANK = {Role.VIEWER: 0, Role.ANALYST: 1, Role.ADMINISTRATOR: 2}


def get_settings_of(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_db(request: Request) -> Iterator[Session]:
    with request.app.state.sessions() as db:
        yield db


Config = Annotated[Settings, Depends(get_settings_of)]
Db = Annotated[Session, Depends(get_db)]


def identified(request: Request, settings: Config) -> CurrentUser:
    """Anyone with a session, even if they still have to set up their second step."""
    reads = request.method in {"GET", "HEAD"}
    # A short session of its own, so a long analysis does not hold a connection.
    with request.app.state.sessions() as db:
        user = auth.authenticate(
            db,
            settings,
            request.cookies.get(COOKIE),
            attended=not reads or "x-unattended" not in request.headers,
        )
    if not reads and not auth.csrf_matches(user, request.headers.get("x-csrf-token", "")):
        raise ForbiddenError("The page is out of date. Reload it and try again.")
    return user


def signed_in(user: Annotated[CurrentUser, Depends(identified)]) -> CurrentUser:
    if user.must_set_up:
        raise SecondStepRequiredError("Set up your second sign-in step first.")
    return user


def _at_least(role: Role) -> Callable[[CurrentUser], CurrentUser]:
    def check(user: Annotated[CurrentUser, Depends(signed_in)]) -> CurrentUser:
        if _RANK[user.role] < _RANK[role]:
            raise ForbiddenError("Your role does not allow this.")
        return user

    return check


analyst = _at_least(Role.ANALYST)
administrator = _at_least(Role.ADMINISTRATOR)
