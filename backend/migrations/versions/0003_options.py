"""Settings that administrators change in the interface."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "options",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("dkim_lookup", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "dns_servers",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.CheckConstraint("id = 1", name=op.f("ck_options_one_row")),
        sa.CheckConstraint(
            "NOT dkim_lookup OR dns_servers <> '[]'::jsonb",
            name=op.f("ck_options_lookup_has_server"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_options")),
    )
    op.execute("INSERT INTO options (id) VALUES (1)")
    op.execute("GRANT SELECT, UPDATE ON options TO phishguard_app")


def downgrade() -> None:
    op.drop_table("options")
