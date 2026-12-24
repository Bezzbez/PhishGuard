"""Setup and administration: `uv run python -m app.cli <command>`."""

import argparse
import secrets
import sys

import psycopg
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.db.admin import ensure_app_role, migrate
from app.db.models import Role, User
from app.db.session import make_sessions
from app.services import second_step, users
from app.services.errors import NotFoundError, ServiceError
from app.settings import ENV_FILE, Settings

_SECRETS = ("DB_OWNER_PASSWORD", "DB_APP_PASSWORD", "SECRET_KEY")


def setup() -> None:
    """Add the random secrets that .env does not have yet. Existing ones are left alone."""
    before = ENV_FILE.read_text("utf-8") if ENV_FILE.exists() else ""
    # A line without a value, as in .env.example, does not count. The last line of a name wins.
    lines = (line.partition("=") for line in before.splitlines())
    present = {name.strip() for name, _, value in lines if value.strip()}
    missing = [n for n in (f"PHISHGUARD_{s}" for s in _SECRETS) if n not in present]
    if not missing:
        print(f"{ENV_FILE} already has every secret. Nothing was changed.")
        return
    with ENV_FILE.open("a", encoding="utf-8", newline="\n") as file:
        if before and not before.endswith("\n"):
            file.write("\n")
        file.writelines(f"{name}={secrets.token_urlsafe(24)}\n" for name in missing)
    print(f"Added to {ENV_FILE}: {', '.join(missing)}")


def migrate_all(settings: Settings) -> None:
    owner = settings.database_url(owner=True)
    ensure_app_role(owner, settings.db_app_password.get_secret_value())
    migrate(owner)
    print("The database is up to date.")


def create_admin(settings: Settings, db: Session, email: str, name: str) -> None:
    _, token = users.create(db, settings, None, email, name, Role.ADMINISTRATOR)
    print(f"Open this link within {settings.password_link_hours} hours to choose a password:")
    print(f"{settings.public_url}/set-password#{token}")


def reset_second_step(db: Session, email: str) -> None:
    user = db.scalar(select(User).where(func.lower(User.email) == func.lower(email.strip())))
    if user is None:
        raise NotFoundError("Nobody uses this email address.")
    second_step.reset(db, None, user.id)
    print("Removed. This person can now sign in with the password alone.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup", help="create .env with random database passwords")
    commands.add_parser("migrate", help="create or update the database tables")
    admin = commands.add_parser("create-admin", help="create an administrator")
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", required=True)
    lost = commands.add_parser("reset-second-step", help="for a lost phone")
    lost.add_argument("--email", required=True)
    args = parser.parse_args()
    if args.command == "setup":
        setup()
        return 0
    try:
        settings = Settings()
        if args.command == "migrate":
            migrate_all(settings)
        else:
            with make_sessions(settings.database_url(owner=True))() as db:
                if args.command == "create-admin":
                    create_admin(settings, db, args.email, args.name)
                else:
                    reset_second_step(db, args.email)
    except ValidationError as error:
        # Never print the values: some are passwords.
        print(*(e["msg"] for e in error.errors(include_input=False)), sep="\n", file=sys.stderr)
        return 1
    except (ServiceError, RuntimeError) as error:
        print(error, file=sys.stderr)
        return 1
    except psycopg.OperationalError, OperationalError:
        print("The database does not answer. Run: docker compose up -d --wait", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
