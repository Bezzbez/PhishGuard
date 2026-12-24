"""Indicators, allowlist, batches and kept originals."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "allowlist_entries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("domain", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("created_by_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], name=op.f("fk_allowlist_entries_created_by_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_allowlist_entries")),
        sa.UniqueConstraint("domain", name=op.f("uq_allowlist_entries_domain")),
    )
    op.create_index(
        op.f("ix_allowlist_entries_created_by_id"),
        "allowlist_entries",
        ["created_by_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_allowlist_entries_expires_at"), "allowlist_entries", ["expires_at"], unique=False
    )
    op.create_table(
        "batches",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("submitter_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["submitter_id"], ["users.id"], name=op.f("fk_batches_submitter_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_batches")),
    )
    op.create_index(op.f("ix_batches_created_at"), "batches", ["created_at"], unique=False)
    op.create_index(op.f("ix_batches_submitter_id"), "batches", ["submitter_id"], unique=False)
    op.create_table(
        "indicators",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("digest", sa.LargeBinary(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("classification", sa.Text(), server_default=sa.text("'unknown'"), nullable=False),
        sa.Column("classified_by_id", sa.Uuid(), nullable=True),
        sa.Column("classified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reason", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.CheckConstraint(
            "classification IN ('malicious', 'suspicious', 'benign', 'unknown')",
            name=op.f("ck_indicators_classification"),
        ),
        sa.CheckConstraint(
            "kind IN ('domain', 'url', 'sender', 'file')", name=op.f("ck_indicators_kind")
        ),
        sa.ForeignKeyConstraint(
            ["classified_by_id"], ["users.id"], name=op.f("fk_indicators_classified_by_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_indicators")),
        sa.UniqueConstraint("digest", name=op.f("uq_indicators_digest")),
    )
    op.create_index(
        op.f("ix_indicators_classification"), "indicators", ["classification"], unique=False
    )
    op.create_index(
        op.f("ix_indicators_classified_by_id"), "indicators", ["classified_by_id"], unique=False
    )
    op.create_index(op.f("ix_indicators_kind"), "indicators", ["kind"], unique=False)
    op.create_table(
        "indicator_sightings",
        sa.Column("indicator_id", sa.Uuid(), nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["analysis_id"],
            ["analyses.id"],
            name=op.f("fk_indicator_sightings_analysis_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["indicator_id"],
            ["indicators.id"],
            name=op.f("fk_indicator_sightings_indicator_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("indicator_id", "analysis_id", name=op.f("pk_indicator_sightings")),
    )
    op.create_index(
        op.f("ix_indicator_sightings_analysis_id"),
        "indicator_sightings",
        ["analysis_id"],
        unique=False,
    )
    op.create_table(
        "originals",
        sa.Column("analysis_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.LargeBinary(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["analysis_id"],
            ["analyses.id"],
            name=op.f("fk_originals_analysis_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("analysis_id", name=op.f("pk_originals")),
    )
    op.create_index(op.f("ix_originals_expires_at"), "originals", ["expires_at"], unique=False)
    op.create_table(
        "batch_items",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=True),
        sa.Column("analysis_id", sa.Uuid(), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["analysis_id"],
            ["analyses.id"],
            name=op.f("fk_batch_items_analysis_id"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["batch_id"], ["batches.id"], name=op.f("fk_batch_items_batch_id"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["job_id"], ["jobs.id"], name=op.f("fk_batch_items_job_id"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_batch_items")),
    )
    op.create_index(
        op.f("ix_batch_items_analysis_id"), "batch_items", ["analysis_id"], unique=False
    )
    op.create_index(op.f("ix_batch_items_job_id"), "batch_items", ["job_id"], unique=False)
    op.create_index(
        "uq_batch_items_batch_id_position", "batch_items", ["batch_id", "position"], unique=True
    )
    op.add_column("jobs", sa.Column("keep_until", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "options",
        sa.Column("original_days", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )

    op.create_check_constraint(
        op.f("ck_options_original_days"), "options", "original_days BETWEEN 0 AND 90"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON indicators, batches, batch_items, originals "
        "TO phishguard_app"
    )
    op.execute(
        "GRANT SELECT, INSERT, DELETE ON indicator_sightings, allowlist_entries TO phishguard_app"
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_options_original_days"), "options", type_="check")
    op.drop_column("options", "original_days")
    op.drop_column("jobs", "keep_until")
    op.drop_index("uq_batch_items_batch_id_position", table_name="batch_items")
    op.drop_index(op.f("ix_batch_items_job_id"), table_name="batch_items")
    op.drop_index(op.f("ix_batch_items_analysis_id"), table_name="batch_items")
    op.drop_table("batch_items")
    op.drop_index(op.f("ix_originals_expires_at"), table_name="originals")
    op.drop_table("originals")
    op.drop_index(op.f("ix_indicator_sightings_analysis_id"), table_name="indicator_sightings")
    op.drop_table("indicator_sightings")
    op.drop_index(op.f("ix_indicators_kind"), table_name="indicators")
    op.drop_index(op.f("ix_indicators_classified_by_id"), table_name="indicators")
    op.drop_index(op.f("ix_indicators_classification"), table_name="indicators")
    op.drop_table("indicators")
    op.drop_index(op.f("ix_batches_submitter_id"), table_name="batches")
    op.drop_index(op.f("ix_batches_created_at"), table_name="batches")
    op.drop_table("batches")
    op.drop_index(op.f("ix_allowlist_entries_expires_at"), table_name="allowlist_entries")
    op.drop_index(op.f("ix_allowlist_entries_created_by_id"), table_name="allowlist_entries")
    op.drop_table("allowlist_entries")
