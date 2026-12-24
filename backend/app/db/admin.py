"""Owner-level database work: roles and migrations. The web app never uses this."""

from pathlib import Path

import psycopg
from alembic import command
from alembic.config import Config
from psycopg import sql
from sqlalchemy import URL

from app.settings import APP_ROLE

_ROOT = Path(__file__).parents[2]


def connect(url: URL, database: str | None = None) -> psycopg.Connection:
    return psycopg.connect(
        host=url.host,
        port=url.port,
        user=url.username,
        password=url.password,
        dbname=database or url.database,
        autocommit=True,
        connect_timeout=5,
    )


def ensure_app_role(url: URL, password: str) -> None:
    with connect(url) as db:
        # Two setups at once would collide. The lock ends with the connection.
        db.execute("SELECT pg_advisory_lock(72616)")
        found = db.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [APP_ROLE]).fetchone()
        db.execute(
            sql.SQL("{} ROLE {} LOGIN PASSWORD {}").format(
                sql.SQL("ALTER" if found else "CREATE"),
                sql.Identifier(APP_ROLE),
                sql.Literal(password),
            )
        )


def migrate(url: URL, revision: str = "head") -> None:
    config = Config(str(_ROOT / "alembic.ini"))
    config.attributes["url"] = url
    if revision == "base":
        command.downgrade(config, "base")
    else:
        command.upgrade(config, revision)
