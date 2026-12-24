"""When a worker was last alive, for the dashboard."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "worker_status",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("id = 1", name=op.f("ck_worker_status_one_row")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_worker_status")),
    )
    op.execute("GRANT SELECT, INSERT, UPDATE ON worker_status TO phishguard_app")


def downgrade() -> None:
    op.drop_table("worker_status")
