"""The API schema, from which the frontend generates its types, and the API reference.

python -m app.openapi            prints the schema
python -m app.openapi reference  prints docs/API.md
"""

import json
import sys
from collections.abc import Callable, Iterator
from typing import Any

from fastapi import FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute
from pydantic import SecretStr

from app.api import deps
from app.main import PARTS, create_app
from app.settings import Settings

_ROLES: tuple[tuple[Callable[..., Any], str], ...] = (
    (deps.administrator, "Administrator"),
    (deps.analyst, "Analyst"),
    (deps.signed_in, "Any signed-in user"),
    (deps.identified, "Any signed-in user"),
)
_EVERYONE = "Everyone, without signing in"
_INTRO = """# API reference

Generated from the code. Do not edit it by hand: run `uv run python -m app.openapi reference`.
The exact request and answer formats are in [openapi.json](../frontend/openapi.json).

- Sign in with `POST /api/v1/auth/login`. It sets a session cookie and answers with `csrf_token`.
- Send that value as the `X-CSRF-Token` header with every request that changes something.
- Emails are sent as raw bytes with the type `application/octet-stream`.
- Errors always look like `{"code": "…", "message": "…", "request_id": "…"}`.
- "Any signed-in user" does not mean everything: viewers only see what was shared with them. For
  anything else the answer is 404, as if it did not exist.
"""


def _app() -> FastAPI:
    return create_app(Settings(environment="development", db_app_password=SecretStr("unused")))


def _calls(dependant: Dependant) -> Iterator[Any]:
    for child in dependant.dependencies:
        yield child.call
        yield from _calls(child)


def reference() -> str:
    rows: dict[str, list[str]] = {}
    for part in PARTS:
        area = part.__name__.rpartition(".")[2].capitalize()
        for route in part.router.routes:
            if not isinstance(route, APIRoute):
                continue
            calls = list(_calls(route.dependant))
            role = next(
                (name for check, name in _ROLES if check in calls), "Everyone, without signing in"
            )
            method = ", ".join(sorted(route.methods or ()))
            summary = route.summary or route.name.replace("_", " ").capitalize()
            rows.setdefault(area, []).append(f"| `{method} {route.path}` | {summary} | {role} |")
    parts = [_INTRO]
    for area, lines in rows.items():
        head = f"## {area}\n\n| Request | What it does | Who may use it |\n|---|---|---|\n"
        parts.append(head + "\n".join(lines) + "\n")
    return "\n".join(parts)


if __name__ == "__main__":
    if sys.argv[1:] == ["reference"]:
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")  # type: ignore[union-attr]
        print(reference(), end="")
    else:
        print(json.dumps(_app().openapi(), indent=2))
