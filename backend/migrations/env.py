"""Runs migrations with the owner account. Start them with `python -m app.cli migrate`."""

from alembic import context
from sqlalchemy import create_engine

from app.db.models import Base
from app.settings import get_settings

url = context.config.attributes.get("url") or get_settings().database_url(owner=True)
engine = create_engine(url, hide_parameters=True)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
