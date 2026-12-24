"""What analysts decided, and where they disagree with the rules.

A verdict never changes an analysis and never trains anything.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import ColumnElement, and_, func, select
from sqlalchemy.orm import Session, aliased

from app.db.models import Analysis, FindingRow, User, Verdict, VerdictKind
from app.services import analyses, audit
from app.services.auth import CurrentUser

_FLAGGED = Analysis.risk_class.in_(["HIGH", "CRITICAL"])


class Disagreement(StrEnum):
    MISSED = "missed"
    FALSE_ALARM = "false_alarm"


@dataclass(frozen=True)
class Agreement:
    judged: int
    agreed: int
    unsure: int
    missed: int
    false_alarms: int


@dataclass(frozen=True)
class Report:
    totals: Agreement
    # Rule ID, title, and the number of false alarms it took part in.
    rules: list[tuple[str, str, int]]
    # The analysis, who submitted it, the verdict, and who gave it.
    items: list[tuple[Analysis, str, Verdict, str]]


def add(
    db: Session, user: CurrentUser, analysis_id: uuid.UUID, kind: VerdictKind, reason: str
) -> None:
    analyses.get(db, user, analysis_id)
    with analyses.still_there(db):
        db.add(
            Verdict(
                analysis_id=analysis_id,
                author_id=user.id,
                created_at=datetime.now(UTC),
                kind=kind.value,
                reason=reason,
            )
        )
    subject = ("analysis", analysis_id)
    audit.record(db, "analysis.judged", actor=user.id, subject=subject, verdict=kind.value)
    db.commit()


def newest(db: Session, analysis_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, VerdictKind]:
    """What was decided last about each analysis. Who may see the analysis may see this."""
    last = (
        select(func.max(Verdict.id))
        .where(Verdict.analysis_id.in_(analysis_ids))
        .group_by(Verdict.analysis_id)
    )
    query = select(Verdict.analysis_id, Verdict.kind).where(Verdict.id.in_(last))
    return {analysis_id: VerdictKind(kind) for analysis_id, kind in db.execute(query)}


def of(db: Session, analysis_id: uuid.UUID) -> list[tuple[Verdict, str]]:
    """Newest first, with the name of the analyst."""
    query = (
        select(Verdict, User.name)
        .join(User, User.id == Verdict.author_id)
        .where(Verdict.analysis_id == analysis_id)
        .order_by(Verdict.id.desc())
    )
    return [(verdict, name) for verdict, name in db.execute(query)]


NEWEST = Verdict.id.in_(select(func.max(Verdict.id)).group_by(Verdict.analysis_id))
MISSED: ColumnElement[bool] = and_(Verdict.kind == VerdictKind.PHISHING, ~_FLAGGED)
# Spam is not phishing, so a flagged spam email counts as a false alarm.
FALSE_ALARM: ColumnElement[bool] = and_(
    Verdict.kind.in_([VerdictKind.LEGITIMATE, VerdictKind.SPAM]), _FLAGGED
)


def agreement(db: Session, *which: ColumnElement[bool]) -> Agreement:
    """Compares the newest verdict on each analysis with its class."""
    judged, unsure, missed, false_alarms = db.execute(
        select(
            func.count(),
            func.count().filter(Verdict.kind == VerdictKind.UNSURE),
            func.count().filter(MISSED),
            func.count().filter(FALSE_ALARM),
        )
        .select_from(Verdict)
        .join(Analysis, Analysis.id == Verdict.analysis_id)
        .where(NEWEST, *which)
    ).one()
    agreed = judged - unsure - missed - false_alarms
    return Agreement(judged, agreed, unsure, missed, false_alarms)


def report(db: Session, kind: Disagreement, offset: int, limit: int) -> Report:
    title = func.max(FindingRow.data["title"].astext)
    hits = func.count(FindingRow.analysis_id.distinct())
    rules = db.execute(
        select(FindingRow.rule_id, title, hits)
        .join(Analysis, Analysis.id == FindingRow.analysis_id)
        .join(Verdict, Verdict.analysis_id == Analysis.id)
        .where(NEWEST, FALSE_ALARM)
        .group_by(FindingRow.rule_id)
        .order_by(hits.desc(), FindingRow.rule_id)
        .limit(10)
    )
    submitter = aliased(User)
    items = db.execute(
        select(Analysis, submitter.name, Verdict, User.name)
        .join(Verdict, Verdict.analysis_id == Analysis.id)
        .join(User, User.id == Verdict.author_id)
        .join(submitter, submitter.id == Analysis.submitter_id)
        .where(NEWEST, MISSED if kind is Disagreement.MISSED else FALSE_ALARM)
        .order_by(Verdict.id.desc())
        .offset(offset)
        .limit(limit)
    )
    return Report(
        totals=agreement(db),
        rules=[(rule, name, count) for rule, name, count in rules],
        items=[(a, sender, verdict, author) for a, sender, verdict, author in items],
    )
