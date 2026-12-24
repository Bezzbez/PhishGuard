"""Saved analyses: who may see them, search, deletion and retention."""

import re
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal

from sqlalchemy import ColumnElement, Select, and_, delete, exists, func, or_, select, true, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import (
    Analysis,
    AttachmentRow,
    Batch,
    BatchItem,
    Case,
    CaseAnalysis,
    CaseEvent,
    CaseStatus,
    FindingRow,
    Job,
    Role,
    Share,
    UrlRow,
    User,
    Verdict,
)
from app.engine.models import AnalysisResult, RiskClass
from app.services import audit
from app.services.auth import CurrentUser
from app.services.errors import ForbiddenError, NotFoundError
from app.services.excerpts import shorten
from app.services.searching import like

EXPORT_LIMIT = 10_000
# Takes the place of a file name or subject when the analysis it belonged to is gone.
DELETED = "Deleted email"
# How much of the first file name becomes the name of a batch.
FIRST_NAME_CHARS = 150
# No real domain is longer. An index refuses much longer values, and a hostile link can hold one.
_DOMAIN_CHARS = 255


@dataclass(frozen=True)
class Filters:
    text: str = ""
    risk: list[RiskClass] = field(default_factory=list)
    first_day: date | None = None
    last_day: date | None = None
    mine: bool = False
    undecided: bool = False


def visible_to(user: CurrentUser) -> ColumnElement[bool]:
    """The one place that decides which analyses a user may see."""
    if user.role is not Role.VIEWER:
        return true()
    # Viewers see what is shared with them, directly or through a case.
    return or_(
        exists().where(Share.analysis_id == Analysis.id, Share.user_id == user.id),
        exists().where(
            CaseAnalysis.analysis_id == Analysis.id,
            CaseAnalysis.case_id == Share.case_id,
            Share.user_id == user.id,
        ),
    )


def may_delete(user: CurrentUser, submitter_id: uuid.UUID) -> bool:
    return user.role is Role.ADMINISTRATOR or (
        user.role is Role.ANALYST and submitter_id == user.id
    )


def _storable(value: Any) -> Any:
    """PostgreSQL cannot store NUL or broken Unicode, and a hostile email may contain both."""
    if isinstance(value, str):
        return value.replace("\0", "\ufffd").encode("utf-8", "replace").decode("utf-8")
    if isinstance(value, dict):
        return {k: _storable(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_storable(v) for v in value]
    return value


def save(db: Session, job: Job, full: AnalysisResult, fingerprint: str) -> Analysis:
    result = shorten(AnalysisResult.model_validate(_storable(full.model_dump())))
    analysis = Analysis(
        id=uuid.uuid4(),
        submitter_id=job.submitter_id,
        created_at=datetime.now(UTC),
        name=job.name,
        input_type=result.input_type.value,
        sha256=result.sha256,
        embedded_index=job.embedded_index,
        fingerprint=fingerprint,
        size=result.size,
        risk_class=result.risk_class.value,
        score=result.score,
        subject=result.email.subject,
        sender=", ".join(result.email.from_),
        engine_version=result.versions.engine,
        rules_version=result.versions.rules_config,
        result=result.model_dump(mode="json", exclude={"findings", "urls", "attachments"}),
    )
    db.add(analysis)
    db.flush()
    for i, finding in enumerate(result.findings):
        db.add(
            FindingRow(
                analysis_id=analysis.id,
                position=i,
                rule_id=finding.rule_id,
                data=finding.model_dump(mode="json"),
            )
        )
    for i, url in enumerate(result.urls):
        db.add(
            UrlRow(
                analysis_id=analysis.id,
                position=i,
                registered_domain=url.registered_domain[:_DOMAIN_CHARS],
                data=url.model_dump(mode="json"),
            )
        )
    for i, item in enumerate(result.attachments):
        db.add(
            AttachmentRow(
                analysis_id=analysis.id,
                position=i,
                sha256=item.sha256,
                data=item.model_dump(mode="json"),
            )
        )
    return analysis


def get(db: Session, user: CurrentUser, analysis_id: uuid.UUID) -> tuple[Analysis, str]:
    """The analysis and the name of the person who submitted it."""
    row = db.execute(
        select(Analysis, User.name)
        .join(User, User.id == Analysis.submitter_id)
        .where(Analysis.id == analysis_id, visible_to(user))
    ).first()
    if row is None:
        raise NotFoundError("This analysis does not exist. It may have been deleted.")
    return row[0], row[1]


@contextmanager
def still_there(db: Session) -> Iterator[None]:
    """Around adding a row to an analysis that somebody may be deleting right now."""
    try:
        yield
        db.flush()
    except IntegrityError:
        db.rollback()
        raise NotFoundError("This analysis was deleted a moment ago.") from None


def full_result(db: Session, analysis: Analysis) -> AnalysisResult:
    def parts(table: type[FindingRow | UrlRow | AttachmentRow]) -> list[dict[str, Any]]:
        query = select(table.data).where(table.analysis_id == analysis.id).order_by(table.position)
        return list(db.scalars(query))

    return AnalysisResult.model_validate(
        {
            **analysis.result,
            "findings": parts(FindingRow),
            "urls": parts(UrlRow),
            "attachments": parts(AttachmentRow),
        }
    )


def between(first_day: date | None, last_day: date | None) -> ColumnElement[bool]:
    """Analyses of these days, both included, in UTC."""
    limits: list[ColumnElement[bool]] = [true()]
    if first_day:
        limits.append(Analysis.created_at >= datetime.combine(first_day, time.min, UTC))
    if last_day:
        end = datetime.combine(last_day, time.min, UTC) + timedelta(days=1)
        limits.append(Analysis.created_at < end)
    return and_(*limits)


def _filtered(user: CurrentUser, filters: Filters) -> Select[Analysis, str]:
    query = (
        select(Analysis, User.name)
        .join(User, User.id == Analysis.submitter_id)
        .where(visible_to(user), between(filters.first_day, filters.last_day))
    )
    if text := filters.text.strip():
        # Domains are stored defanged. Accept them typed either way.
        domain = text.replace("[.]", ".").replace(".", "[.]")
        query = query.where(
            or_(
                Analysis.subject.ilike(like(text)),
                Analysis.sender.ilike(like(text)),
                Analysis.name.ilike(like(text)),
                Analysis.sha256 == text.lower(),
                exists().where(
                    UrlRow.analysis_id == Analysis.id, UrlRow.registered_domain.ilike(like(domain))
                ),
            )
        )
    if filters.risk:
        query = query.where(Analysis.risk_class.in_([r.value for r in filters.risk]))
    if filters.mine:
        query = query.where(Analysis.submitter_id == user.id)
    if filters.undecided:
        query = query.where(~exists().where(Verdict.analysis_id == Analysis.id))
    return query


def search(
    db: Session,
    user: CurrentUser,
    filters: Filters,
    sort: Literal["newest", "oldest", "score"],
    offset: int,
    limit: int,
) -> tuple[list[tuple[Analysis, str]], int]:
    query = _filtered(user, filters)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    order = {
        "newest": (Analysis.created_at.desc(), Analysis.id),
        "oldest": (Analysis.created_at, Analysis.id),
        "score": (Analysis.score.desc(), Analysis.created_at.desc(), Analysis.id),
    }[sort]
    rows = db.execute(query.order_by(*order).offset(offset).limit(limit))
    return [(analysis, name) for analysis, name in rows], total


def delete_one(db: Session, user: CurrentUser, analysis_id: uuid.UUID) -> None:
    analysis, _ = get(db, user, analysis_id)
    if not may_delete(user, analysis.submitter_id):
        raise ForbiddenError("Only an administrator can delete someone else's analysis.")
    links = _links(db, Analysis.id == analysis_id)
    gone = delete(Analysis).where(Analysis.id == analysis_id).returning(Analysis.id)
    # Of two people who delete it at the same time, the second waits here and finds nothing.
    if db.scalar(gone.execution_options(synchronize_session=False)) is None:
        db.rollback()
        raise NotFoundError("This analysis was deleted a moment ago.")
    _note_in_cases(db, links, "analysis_deleted", user.id)
    _forget_names(db)
    audit.record(db, "analysis.deleted", actor=user.id, subject=("analysis", analysis_id))
    db.commit()


def _forget_names(db: Session) -> None:
    """File names and subjects of deleted analyses also stand in batches and finished jobs."""
    gone = (
        BatchItem.finished_at.is_not(None)
        & BatchItem.analysis_id.is_(None)
        & BatchItem.error_message.is_(None)
        & (BatchItem.name != DELETED)
    )
    # The name of a batch begins with the name of its first email.
    first = select(Batch, BatchItem.name).join(BatchItem, BatchItem.batch_id == Batch.id)
    for batch, name in db.execute(first.where(gone, BatchItem.position == 0)).all():
        if batch.name.startswith(name[:FIRST_NAME_CHARS]):
            batch.name = DELETED + batch.name[len(name[:FIRST_NAME_CHARS]) :]
    db.execute(
        update(BatchItem)
        .where(gone)
        .values(name=DELETED)
        .execution_options(synchronize_session=False)
    )
    db.execute(
        update(Job)
        .where(Job.status == "done", Job.analysis_id.is_(None), Job.name != DELETED)
        .values(name=DELETED)
        .execution_options(synchronize_session=False)
    )


def _links(db: Session, which: ColumnElement[bool]) -> list[tuple[uuid.UUID, uuid.UUID]]:
    query = select(CaseAnalysis.case_id, CaseAnalysis.analysis_id).join(
        Analysis, Analysis.id == CaseAnalysis.analysis_id
    )
    return [(case_id, analysis_id) for case_id, analysis_id in db.execute(query.where(which))]


def _note_in_cases(
    db: Session, links: list[tuple[uuid.UUID, uuid.UUID]], action: str, actor: uuid.UUID | None
) -> None:
    """The history of a case says why an analysis is no longer in it."""
    for case_id, analysis_id in links:
        db.add(
            CaseEvent(
                case_id=case_id,
                actor_id=actor,
                at=datetime.now(UTC),
                action=action,
                details={"analysis": str(analysis_id)},
            )
        )


def delete_expired(db: Session, days: int) -> int:
    limit = datetime.now(UTC) - timedelta(days=days)
    in_open_case = exists().where(
        CaseAnalysis.analysis_id == Analysis.id,
        CaseAnalysis.case_id == Case.id,
        Case.status != CaseStatus.CLOSED,
    )
    expired = (Analysis.created_at < limit) & ~in_open_case
    links = _links(db, expired)
    gone = set(db.scalars(delete(Analysis).where(expired).returning(Analysis.id)))
    if gone:
        _note_in_cases(db, [link for link in links if link[1] in gone], "analysis_expired", None)
        audit.record(db, "analysis.expired", actor=None, count=str(len(gone)))
    _forget_names(db)
    db.commit()
    return len(gone)


# Programs that split on semicolons or tabs see new cells inside a quoted one. Always matches after
# a separator, formula or not, so that the time stays linear.
_NEXT_CELL = re.compile(r"""([;\t\r\n][\s";]*)([=+\-@|%]?)""")


def _cell(value: object) -> str:
    """Stop a spreadsheet from running a cell as a formula, and quote it for CSV."""
    text = str(value)
    if text.lstrip().startswith(("=", "+", "-", "@", "|", "%")) or text.startswith(
        ("\t", "\r", "\n")
    ):
        text = "'" + text
    text = _NEXT_CELL.sub(lambda m: f"{m[1]}'{m[2]}" if m[2] else m[1], text)
    return '"' + text.replace('"', '""') + '"'


def export_csv(db: Session, user: CurrentUser, filters: Filters) -> Iterator[str]:
    query = _filtered(user, filters).order_by(Analysis.created_at.desc()).limit(EXPORT_LIMIT)
    rows = db.execute(query).all()
    audit.record(db, "analysis.exported", actor=user.id, count=str(len(rows)))
    db.commit()
    columns = ("created_at", "risk", "score", "subject", "sender", "file", "submitted_by",
               "sha256", "rules_version")  # fmt: skip
    # The mark at the start tells Excel that the file is UTF-8.
    yield "\ufeff" + ",".join(columns) + "\r\n"
    for a, submitter in rows:
        values = (
            a.created_at.isoformat(timespec="seconds"), a.risk_class, a.score, a.subject, a.sender,
            a.name, submitter, a.sha256, a.rules_version,
        )  # fmt: skip
        yield ",".join(_cell(v) for v in values) + "\r\n"
