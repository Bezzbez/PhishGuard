"""Login, users and the audit log."""

import ipaddress
import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, SecretStr, StringConstraints
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.deps import COOKIE, STEP_COOKIE, Config, Db, administrator, identified
from app.api.errors import ApiError
from app.db.models import Option, Role, User
from app.services import audit, auth, options, second_step, users
from app.services.auth import CurrentUser, SignIn

router = APIRouter(prefix="/api/v1")

Email = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+$")
]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


def _whole(secret: SecretStr) -> SecretStr:
    """Refuse half characters, which JSON can hold but nobody can hash."""
    if secret.get_secret_value() != secret.get_secret_value().encode("utf-8", "replace").decode():
        raise ValueError("not valid text")
    return secret


Secret = Annotated[SecretStr, AfterValidator(_whole)]
Admin = Annotated[CurrentUser, Depends(administrator)]
Identified = Annotated[CurrentUser, Depends(identified)]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginBody(Body):
    email: Annotated[str, StringConstraints(max_length=254)]
    password: Annotated[Secret, Field(max_length=1000)]


class PasswordBody(Body):
    token: Annotated[Secret, Field(max_length=200)]
    password: Annotated[Secret, Field(max_length=1000)]


class CodeBody(Body):
    code: Annotated[Secret, Field(max_length=100, description="From the app, or a recovery code")]


class OwnPasswordBody(Body):
    password: Annotated[Secret, Field(max_length=1000)]


class NewUser(Body):
    email: Email
    name: Name
    role: Role


class UserChange(Body):
    name: Name | None = None
    role: Role | None = None
    is_active: bool | None = None


class Options(Body):
    dkim_lookup: bool = Field(description="Fetch DKIM public keys over DNS")
    dns_servers: list[Annotated[str, StringConstraints(max_length=60)]] = Field(
        max_length=10, description="IP addresses of the DNS servers to ask"
    )
    original_days: int = Field(
        ge=0, le=90, description="Keep uploaded emails for this many days. 0 deletes them at once"
    )
    require_second_step: bool = Field(description="Nobody can work without a second sign-in step")


class Me(BaseModel):
    id: uuid.UUID
    name: str
    email: str
    role: Role
    csrf_token: str
    second_step: bool = Field(description="Whether signing in also needs a code")
    must_set_up_second_step: bool = Field(description="Everything else is refused until then")


class LoginResult(BaseModel):
    me: Me | None = Field(description="Empty when a code is needed: send it to /auth/login/code")


class SecondStep(BaseModel):
    enabled: bool
    required: bool
    recovery_codes_left: int


class NewSecondStep(BaseModel):
    secret: str = Field(description="For typing into the app by hand. Shown once.")
    qr: list[str] = Field(description="Rows of the QR code to scan. 1 is a dark square.")


class RecoveryCodes(BaseModel):
    codes: list[str] = Field(description="Shown once. Each works one time.")


class UserOut(BaseModel):
    id: uuid.UUID
    name: str
    email: str
    role: Role
    is_active: bool
    has_password: bool
    second_step: bool
    created_at: datetime


class UserPage(BaseModel):
    items: list[UserOut]
    total: int


class PasswordLink(BaseModel):
    token: str = Field(description="Shown once. It is stored only as a hash.")
    valid_hours: int


class CreatedUser(PasswordLink):
    user: UserOut


class AuditOut(BaseModel):
    id: int
    at: datetime
    actor_name: str | None
    action: str
    object_type: str | None
    object_id: str | None
    details: dict[str, str]


class AuditPage(BaseModel):
    items: list[AuditOut]
    next_before: int | None


def _me(user: CurrentUser) -> Me:
    return Me(
        id=user.id,
        name=user.name,
        email=user.email,
        role=user.role,
        csrf_token=user.csrf_token,
        second_step=user.second_step,
        must_set_up_second_step=user.must_set_up,
    )


def _user(user: User, second_step: bool) -> UserOut:
    return UserOut(
        id=user.id,
        name=user.name,
        email=user.email,
        role=Role(user.role),
        is_active=user.is_active,
        has_password=user.password_hash is not None,
        second_step=second_step,
        created_at=user.created_at,
    )


def _ip(request: Request) -> str:
    """Who is asking, for the limits. One home or office has a whole /64 of IPv6 addresses."""
    host = request.client.host if request.client else "unknown"
    try:
        address = ipaddress.ip_address(host.partition("%")[0])
    except ValueError:
        return host
    if isinstance(address, ipaddress.IPv4Address):
        return str(address)
    if address.ipv4_mapped:
        return str(address.ipv4_mapped)
    return str(ipaddress.ip_network((address, 64), strict=False))


def _set_cookie(response: Response, name: str, token: str, seconds: int) -> None:
    response.set_cookie(
        name, token, max_age=seconds, httponly=True, secure=True, samesite="lax", path="/"
    )


def _clear_cookie(response: Response, name: str) -> None:
    response.delete_cookie(name, path="/", secure=True, httponly=True, samesite="lax")


def _signed_in(response: Response, settings: Config, result: SignIn) -> LoginResult:
    if result.user is None:
        _set_cookie(response, STEP_COOKIE, result.token, auth.CHALLENGE_MINUTES * 60)
        return LoginResult(me=None)
    _set_cookie(response, COOKIE, result.token, settings.session_max_hours * 3600)
    return LoginResult(me=_me(result.user))


@router.post("/auth/login", summary="Sign in with a password")
def login(
    body: LoginBody, request: Request, response: Response, db: Db, settings: Config
) -> LoginResult:
    result = auth.login(db, settings, body.email, body.password.get_secret_value(), _ip(request))
    return _signed_in(response, settings, result)


@router.post("/auth/login/code", summary="The second step: a code from the app")
def login_with_code(
    body: CodeBody, request: Request, response: Response, db: Db, settings: Config
) -> LoginResult:
    token = request.cookies.get(STEP_COOKIE, "")
    result = auth.login_with_code(db, settings, token, body.code.get_secret_value())
    _clear_cookie(response, STEP_COOKIE)
    return _signed_in(response, settings, result)


@router.post("/auth/logout", status_code=204)
def logout(
    request: Request,
    response: Response,
    db: Db,
    user: Identified,
) -> None:
    auth.logout(db, user, request.cookies.get(COOKIE, ""))
    _clear_cookie(response, COOKIE)


@router.get("/auth/me")
def me(user: Identified) -> Me:
    return _me(user)


@router.get("/auth/second-step", summary="Is my second sign-in step on?")
def read_second_step(user: Identified, db: Db) -> SecondStep:
    return SecondStep(
        enabled=user.second_step,
        required=options.get(db).require_second_step,
        recovery_codes_left=second_step.recovery_codes_left(db, user.id),
    )


@router.post("/auth/second-step", status_code=201, summary="Get a secret for an authenticator app")
def start_second_step(
    body: OwnPasswordBody, user: Identified, db: Db, settings: Config
) -> NewSecondStep:
    made = second_step.start(db, settings, user.id, body.password.get_secret_value())
    return NewSecondStep(secret=made.secret, qr=made.qr)


@router.post("/auth/second-step/confirm", summary="Turn the second step on with a first code")
def confirm_second_step(
    body: CodeBody, request: Request, user: Identified, db: Db, settings: Config
) -> RecoveryCodes:
    token = request.cookies.get(COOKIE, "")
    codes = second_step.confirm(db, settings, user.id, body.code.get_secret_value(), token)
    return RecoveryCodes(codes=codes)


@router.post("/auth/second-step/recovery-codes", summary="Replace all recovery codes")
def replace_recovery_codes(
    body: CodeBody, user: Identified, db: Db, settings: Config
) -> RecoveryCodes:
    codes = second_step.replace_recovery_codes(db, settings, user.id, body.code.get_secret_value())
    return RecoveryCodes(codes=codes)


@router.post("/auth/second-step/off", status_code=204, summary="Turn the second step off")
def turn_off_second_step(body: CodeBody, user: Identified, db: Db, settings: Config) -> None:
    second_step.turn_off(db, settings, user.id, body.code.get_secret_value())


@router.post("/auth/password-reset", status_code=204, summary="Choose a password with a link")
def set_password(body: PasswordBody, request: Request, db: Db, settings: Config) -> None:
    auth.set_password(
        db,
        settings,
        body.token.get_secret_value(),
        body.password.get_secret_value(),
        _ip(request),
    )


@router.get("/users")
def list_users(
    _: Admin,
    db: Db,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> UserPage:
    items, total = users.everyone(db, offset, limit)
    secured = second_step.having(db, [u.id for u in items])
    return UserPage(items=[_user(u, u.id in secured) for u in items], total=total)


@router.post("/users", status_code=201)
def create_user(body: NewUser, actor: Admin, db: Db, settings: Config) -> CreatedUser:
    user, token = users.create(db, settings, actor.id, body.email, body.name, body.role)
    return CreatedUser(
        user=_user(user, False), token=token, valid_hours=settings.password_link_hours
    )


@router.patch("/users/{user_id}")
def change_user(user_id: uuid.UUID, body: UserChange, actor: Admin, db: Db) -> UserOut:
    changed = users.update(
        db, actor.id, user_id, name=body.name, role=body.role, is_active=body.is_active
    )
    return _user(changed, bool(second_step.having(db, [user_id])))


@router.post("/users/{user_id}/password-link", status_code=201)
def create_password_link(
    user_id: uuid.UUID, actor: Admin, db: Db, settings: Config
) -> PasswordLink:
    token = users.new_password_link(db, settings, actor.id, user_id)
    return PasswordLink(token=token, valid_hours=settings.password_link_hours)


@router.delete("/users/{user_id}/second-step", status_code=204, summary="Remove a lost second step")
def reset_second_step(user_id: uuid.UUID, actor: Admin, db: Db) -> None:
    second_step.reset(db, actor.id, user_id)


def _options(option: Option) -> Options:
    return Options.model_validate(option, from_attributes=True)


@router.get("/settings")
def read_settings(_: Admin, db: Db) -> Options:
    return _options(options.get(db))


@router.put("/settings")
def change_settings(body: Options, actor: Admin, db: Db, settings: Config) -> Options:
    changed = options.change(
        db, actor.id, **body.model_dump(), lookups_allowed=settings.allow_lookups
    )
    return _options(changed)


@router.get("/audit")
def audit_log(
    _: Admin,
    db: Db,
    before: Annotated[int | None, Query(ge=1)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> AuditPage:
    rows = audit.page(db, before, limit + 1)
    items = [
        AuditOut(
            id=e.id,
            at=e.at,
            actor_name=name,
            action=e.action,
            object_type=e.object_type,
            object_id=e.object_id,
            details=e.details,
        )
        for e, name in rows[:limit]
    ]
    return AuditPage(items=items, next_before=items[-1].id if len(rows) > limit else None)


@router.get("/health", summary="Is the service up?")
def health(db: Db) -> dict[Literal["status"], Literal["up"]]:
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        raise ApiError(503, "down", "The database does not answer.") from None
    return {"status": "up"}
