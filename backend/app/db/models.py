"""Database tables. Every change here needs an Alembic migration."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    LargeBinary,
    MetaData,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Role(StrEnum):
    VIEWER = "viewer"
    ANALYST = "analyst"
    ADMINISTRATOR = "administrator"


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {  # noqa: RUF012
        str: Text,
        datetime: DateTime(timezone=True),
        dict[str, Any]: JSONB,
    }


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('viewer', 'analyst', 'administrator')", name="role"),
        Index("uq_users_email_lower", text("lower(email)"), unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str]
    name: Mapped[str]
    role: Mapped[str]
    # Empty until the person chooses a password through their link.
    password_hash: Mapped[str | None]
    is_active: Mapped[bool] = mapped_column(server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class LoginSession(Base):
    __tablename__ = "sessions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime]
    last_seen_at: Mapped[datetime]
    expires_at: Mapped[datetime]


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime]
    expires_at: Mapped[datetime]


class LoginChallenge(Base):
    """The password was right, and the code from the second step is still missing."""

    __tablename__ = "login_challenges"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    expires_at: Mapped[datetime]


class SecondFactor(Base):
    """The authenticator app of a user. It counts once a code has confirmed it."""

    __tablename__ = "second_factors"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    # Encrypted with the secret key of the server, which is not in the database.
    secret: Mapped[bytes] = mapped_column(LargeBinary)
    confirmed_at: Mapped[datetime | None]
    # The time step of the last code used, so that no code works twice.
    last_step: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    # Wrong codes in a row.
    failures: Mapped[int] = mapped_column(server_default=text("0"))


class RecoveryCode(Base):
    """Works once, instead of a code from the app."""

    __tablename__ = "recovery_codes"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    code_hash: Mapped[bytes] = mapped_column(LargeBinary)


class LoginAttempt(Base):
    """Recent attempts, for rate limiting. Keys are hashes, so no address is stored."""

    __tablename__ = "login_attempts"
    __table_args__ = (Index("ix_login_attempts_key_at", "key", "at"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    key: Mapped[bytes] = mapped_column(LargeBinary)
    at: Mapped[datetime] = mapped_column(index=True)


class AuditEvent(Base):
    """Append-only. The app's database account cannot update or delete these rows."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    at: Mapped[datetime] = mapped_column(server_default=func.now())
    # No foreign key: events outlive what they describe.
    actor_id: Mapped[uuid.UUID | None]
    action: Mapped[str]
    object_type: Mapped[str | None]
    object_id: Mapped[str | None]
    details: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))


class Analysis(Base):
    """A finished analysis. It holds short excerpts, never the whole email."""

    __tablename__ = "analyses"
    __table_args__ = (
        CheckConstraint("score BETWEEN 0 AND 100", name="score"),
        CheckConstraint(
            "risk_class IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL', 'INSUFFICIENT_EVIDENCE')",
            name="risk_class",
        ),
        CheckConstraint("input_type IN ('email', 'text')", name="input_type"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    submitter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(index=True)
    name: Mapped[str]
    input_type: Mapped[str]
    sha256: Mapped[str] = mapped_column(index=True)
    embedded_index: Mapped[int | None]
    # Same file and same fingerprint means the same result, so it need not run again.
    fingerprint: Mapped[str]
    size: Mapped[int]
    risk_class: Mapped[str] = mapped_column(index=True)
    score: Mapped[int]
    subject: Mapped[str]
    sender: Mapped[str]
    engine_version: Mapped[str]
    rules_version: Mapped[str]
    # Everything else in the result. Findings, URLs and attachments have their own tables.
    result: Mapped[dict[str, Any]]


class _Part:
    """Columns shared by the rows that belong to one analysis and disappear with it."""

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int]
    data: Mapped[dict[str, Any]]


class FindingRow(_Part, Base):
    __tablename__ = "findings"

    rule_id: Mapped[str] = mapped_column(index=True)


class UrlRow(_Part, Base):
    __tablename__ = "urls"

    registered_domain: Mapped[str] = mapped_column(index=True)


class AttachmentRow(_Part, Base):
    __tablename__ = "attachments"

    sha256: Mapped[str] = mapped_column(index=True)


class Option(Base):
    """Settings that administrators change while the app runs. There is exactly one row."""

    __tablename__ = "options"
    __table_args__ = (
        CheckConstraint("id = 1", name="one_row"),
        CheckConstraint("NOT dkim_lookup OR dns_servers <> '[]'::jsonb", name="lookup_has_server"),
        CheckConstraint("original_days BETWEEN 0 AND 90", name="original_days"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    dkim_lookup: Mapped[bool] = mapped_column(server_default=text("false"))
    dns_servers: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    # 0 means that uploaded emails are deleted as soon as their analysis ends.
    original_days: Mapped[int] = mapped_column(server_default=text("0"))
    require_second_step: Mapped[bool] = mapped_column(server_default=text("false"))


class Job(Base):
    """Work for the worker process. The email is held here only until the job ends."""

    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint("status IN ('queued', 'running', 'done', 'failed')", name="status"),
        CheckConstraint(
            "(status IN ('queued', 'running')) = (email IS NOT NULL)", name="email_only_while_open"
        ),
        Index("ix_jobs_status_created_at", "status", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    submitter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    status: Mapped[str]
    created_at: Mapped[datetime]
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    attempts: Mapped[int] = mapped_column(server_default=text("0"))
    name: Mapped[str]
    input_type: Mapped[str]
    embedded_index: Mapped[int | None]
    email: Mapped[bytes | None] = mapped_column(LargeBinary)
    analysis_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("analyses.id", ondelete="SET NULL"), index=True
    )
    error_code: Mapped[str | None]
    error_message: Mapped[str | None]
    # Set when a kept original is examined again: the copy may not live longer than its source.
    keep_until: Mapped[datetime | None]


class CaseStatus(StrEnum):
    NEW = "NEW"
    UNDER_REVIEW = "UNDER_REVIEW"
    REVIEWED = "REVIEWED"
    CLOSED = "CLOSED"


class Case(Base):
    __tablename__ = "cases"
    __table_args__ = (
        CheckConstraint("status IN ('NEW', 'UNDER_REVIEW', 'REVIEWED', 'CLOSED')", name="status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # The short number people use when they talk about a case.
    number: Mapped[int] = mapped_column(BigInteger, Identity(always=True), unique=True)
    title: Mapped[str]
    status: Mapped[str] = mapped_column(index=True)
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime] = mapped_column(index=True)


class CaseAnalysis(Base):
    __tablename__ = "case_analyses"

    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), primary_key=True)
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    added_at: Mapped[datetime]


class CaseNote(Base):
    """Append-only, so nobody can change what was written during an investigation."""

    __tablename__ = "case_notes"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime]
    text: Mapped[str]


class CaseEvent(Base):
    """Who changed what in a case. Append-only. Details hold IDs and statuses only."""

    __tablename__ = "case_events"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    # Empty when PhishGuard did it, for example when an analysis expired.
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    at: Mapped[datetime]
    action: Mapped[str]
    details: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))


class Share(Base):
    """Lets one viewer read exactly one analysis or one case."""

    __tablename__ = "shares"
    __table_args__ = (
        CheckConstraint("num_nonnulls(analysis_id, case_id) = 1", name="one_object"),
        Index("uq_shares_user_id_analysis_id", "user_id", "analysis_id", unique=True),
        Index("uq_shares_user_id_case_id", "user_id", "case_id", unique=True),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    analysis_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"), index=True
    )
    case_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cases.id"), index=True)
    created_at: Mapped[datetime]


class VerdictKind(StrEnum):
    PHISHING = "phishing"
    LEGITIMATE = "legitimate"
    SPAM = "spam"
    UNSURE = "unsure"


class Verdict(Base):
    """What an analyst decided. Append-only, and it never changes the analysis."""

    __tablename__ = "verdicts"
    __table_args__ = (
        CheckConstraint("kind IN ('phishing', 'legitimate', 'spam', 'unsure')", name="kind"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"), index=True
    )
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime]
    kind: Mapped[str]
    reason: Mapped[str]


class IndicatorKind(StrEnum):
    DOMAIN = "domain"
    URL = "url"
    SENDER = "sender"
    FILE = "file"


class Classification(StrEnum):
    MALICIOUS = "malicious"
    SUSPICIOUS = "suspicious"
    BENIGN = "benign"
    UNKNOWN = "unknown"


class Indicator(Base):
    """Something that can appear in several emails. First and last seen come from its sightings."""

    __tablename__ = "indicators"
    __table_args__ = (
        CheckConstraint("kind IN ('domain', 'url', 'sender', 'file')", name="kind"),
        CheckConstraint(
            "classification IN ('malicious', 'suspicious', 'benign', 'unknown')",
            name="classification",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # SHA-256 of kind and value. A long URL does not fit in a database index.
    digest: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    kind: Mapped[str] = mapped_column(index=True)
    # Written as in a result: links and domains are defanged.
    value: Mapped[str]
    classification: Mapped[str] = mapped_column(server_default=text("'unknown'"), index=True)
    # Who classified it and why. Empty while nobody has.
    classified_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    classified_at: Mapped[datetime | None]
    reason: Mapped[str] = mapped_column(server_default=text("''"))


class IndicatorSighting(Base):
    __tablename__ = "indicator_sightings"

    indicator_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("indicators.id", ondelete="CASCADE"), primary_key=True
    )
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class AllowlistEntry(Base):
    """A registered domain that analysts trust until a date."""

    __tablename__ = "allowlist_entries"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    domain: Mapped[str] = mapped_column(unique=True)
    reason: Mapped[str]
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime]
    expires_at: Mapped[datetime] = mapped_column(index=True)


class Batch(Base):
    """Several emails that were submitted together."""

    __tablename__ = "batches"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    submitter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(index=True)
    name: Mapped[str]


class BatchItem(Base):
    """One email of a batch. Jobs are forgotten after a day, so the outcome is copied here."""

    __tablename__ = "batch_items"
    __table_args__ = (
        Index("uq_batch_items_batch_id_position", "batch_id", "position", unique=True),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("batches.id", ondelete="CASCADE"))
    position: Mapped[int]
    name: Mapped[str]
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL"), index=True
    )
    analysis_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("analyses.id", ondelete="SET NULL"), index=True
    )
    # Set when the item was finished, with or without a result.
    finished_at: Mapped[datetime | None]
    error_message: Mapped[str | None]


class Original(Base):
    """An uploaded email that is kept for a limited time, only if an administrator chose so."""

    __tablename__ = "originals"

    analysis_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"), primary_key=True
    )
    email: Mapped[bytes] = mapped_column(LargeBinary)
    expires_at: Mapped[datetime] = mapped_column(index=True)


class WorkerStatus(Base):
    """When any worker last said that it is alive. At most one row."""

    __tablename__ = "worker_status"
    __table_args__ = (CheckConstraint("id = 1", name="one_row"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    seen_at: Mapped[datetime]
