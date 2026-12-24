"""Accounts, sessions and the audit log."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

APP = "phishguard_app"


def at(name: str, **extra: object) -> sa.Column[object]:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, **extra)  # type: ignore[arg-type]


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text()),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        at("created_at", server_default=sa.func.now()),
        sa.CheckConstraint(
            "role IN ('viewer', 'analyst', 'administrator')", name=op.f("ck_users_role")
        ),
    )
    op.create_index("uq_users_email_lower", "users", [sa.text("lower(email)")], unique=True)
    for table, *extra in (("sessions", at("last_seen_at")), ("password_reset_tokens",)):
        op.create_table(
            table,
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("token_hash", sa.LargeBinary(), nullable=False),
            sa.Column("user_id", sa.Uuid(), nullable=False),
            at("created_at"),
            *extra,
            at("expires_at"),
            sa.UniqueConstraint("token_hash", name=op.f(f"uq_{table}_token_hash")),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f(f"fk_{table}_user_id")),
        )
        op.create_index(op.f(f"ix_{table}_user_id"), table, ["user_id"])
    op.create_table(
        "login_attempts",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("key", sa.LargeBinary(), nullable=False),
        at("at"),
    )
    op.create_index("ix_login_attempts_key_at", "login_attempts", ["key", "at"])
    op.create_index(op.f("ix_login_attempts_at"), "login_attempts", ["at"])
    op.create_table(
        "audit_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        at("at", server_default=sa.func.now()),
        sa.Column("actor_id", sa.Uuid()),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("object_type", sa.Text()),
        sa.Column("object_id", sa.Text()),
        sa.Column(
            "details", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False
        ),
    )
    # Users with history are deactivated, never deleted, so the app may not delete them.
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON users TO {APP}")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON sessions, password_reset_tokens, login_attempts "
        f"TO {APP}"
    )
    op.execute(f"GRANT SELECT, INSERT ON audit_events TO {APP}")


def downgrade() -> None:
    for table in ("audit_events", "login_attempts", "password_reset_tokens", "sessions", "users"):
        op.drop_table(table)
