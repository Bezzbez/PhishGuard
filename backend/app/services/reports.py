"""The report of a case: loads what the user may see, and hands it to app.reports."""

import threading
import uuid
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Analysis, CaseEvent, User
from app.reports import build
from app.reports.html import render_html
from app.reports.model import (
    CaseFacts,
    Change,
    EmailReport,
    NoteItem,
    Report,
    VerdictItem,
)
from app.reports.pdf import render_pdf
from app.services import analyses, audit, cases, verdicts
from app.services.auth import CurrentUser
from app.services.errors import TooManyAttemptsError

MAX_CHANGES = 500
# A long report takes seconds of work. More at once would keep other people waiting.
_PLACES = threading.BoundedSemaphore(3)


class ReportFormat(StrEnum):
    HTML = "html"
    PDF = "pdf"
    JSON = "json"


MEDIA_TYPES = {
    ReportFormat.HTML: "text/html; charset=utf-8",
    ReportFormat.PDF: "application/pdf",
    ReportFormat.JSON: "application/json",
}


@dataclass(frozen=True)
class File:
    name: str
    media_type: str
    data: bytes


def create(db: Session, user: CurrentUser, case_id: uuid.UUID, kind: ReportFormat) -> File:
    if not _PLACES.acquire(blocking=False):
        raise TooManyAttemptsError("Other reports are being made. Try again in a moment.", 10)
    try:
        report = _load(db, user, case_id)
        # Gives the database connection back while the report is drawn.
        db.commit()
        data = _render(report, kind)
    finally:
        _PLACES.release()
    subject = ("case", case_id)
    audit.record(db, "case.report_created", actor=user.id, subject=subject, format=kind.value)
    db.commit()
    # The number only: a title may quote an email.
    name = f"phishguard-case-{report.case.number}.{kind.value}"
    return File(name, MEDIA_TYPES[kind], data)


def _render(report: Report, kind: ReportFormat) -> bytes:
    if kind is ReportFormat.HTML:
        return render_html(report)
    if kind is ReportFormat.PDF:
        return render_pdf(report)
    return report.model_dump_json(by_alias=True, indent=2).encode()


def _load(db: Session, user: CurrentUser, case_id: uuid.UUID) -> Report:
    # One picture of the case, even if a colleague deletes an analysis meanwhile.
    db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
    # Decides whether this user may read the case at all.
    found = cases.details(db, user, case_id)
    case = found.summary.case
    emails, cut_emails = build.fit_emails(
        _email(db, i, analysis, submitter)
        for i, (analysis, submitter) in enumerate(found.analyses, 1)
    )
    notes, cut_notes = build.fit_notes(
        [
            NoteItem(author=author, written_at=note.created_at, text=note.text)
            for note, author in found.notes
        ]
    )
    history, cut_history = _history(db, case_id)
    return Report(
        created_at=datetime.now(UTC).replace(microsecond=0),
        created_by=user.name,
        case=CaseFacts.model_validate(
            {
                "id": case.id,
                "number": case.number,
                "title": case.title,
                "status": case.status,
                "assignee": found.summary.assignee,
                "opened_at": case.created_at,
                "changed_at": case.updated_at,
            }
        ),
        about=build.ABOUT,
        left_out=(*cut_emails, *cut_notes, *cut_history),
        emails=emails,
        notes=notes,
        history=history,
    )


def _email(db: Session, number: int, analysis: Analysis, submitter: str) -> EmailReport:
    result = analyses.full_result(db, analysis)
    given = [
        VerdictItem.model_validate(
            {"kind": v.kind, "author": author, "given_at": v.created_at, "reason": v.reason}
        )
        for v, author in verdicts.of(db, analysis.id)
    ]
    risk = result.risk_class
    return EmailReport(
        number=number,
        analysis_id=analysis.id,
        examined_at=analysis.created_at,
        submitted_by=submitter,
        input_type=result.input_type,
        file_name=analysis.name,
        size=result.size,
        sha256=result.sha256,
        subject=result.email.subject,
        sender=build.addresses(result.email.from_),
        reply_to=build.addresses(result.email.reply_to),
        return_path=build.addresses(result.email.return_path),
        date=result.email.date,
        message_id=result.email.message_id,
        risk_class=risk,
        score=result.score,
        thresholds=result.thresholds,
        reason=result.class_reason,
        advice=build.ADVICE[risk],
        engine_version=result.versions.engine,
        rules_version=result.versions.rules_config,
        model_version=result.versions.model,
        analyst_verdict=given[0].kind if given else None,
        details=build.details_of(result, given),
    )


def _history(db: Session, case_id: uuid.UUID) -> tuple[tuple[Change, ...], tuple[str, ...]]:
    """Oldest first, without sharing: a report never says who else can read the case.

    The page shows the last 200 events of any kind. Here many notes must not push out the
    changes of status, so this asks for the wanted kinds only.
    """
    query = (
        select(CaseEvent, User.name)
        .outerjoin(User, User.id == CaseEvent.actor_id)
        .where(CaseEvent.case_id == case_id, CaseEvent.action.in_(build.HISTORY))
        .order_by(CaseEvent.id.desc())
        .limit(MAX_CHANGES + 1)
    )
    rows = [(event, name) for event, name in db.execute(query)]
    kept = rows[:MAX_CHANGES]
    people = select(User.id, User.name).where(User.id.in_(set(_assignees(kept))))
    names = {str(user_id): name for user_id, name in db.execute(people)}
    changes = tuple(_change(e, actor, names.get(e.details.get("user", ""))) for e, actor in kept)
    cut = (f"Only the last {MAX_CHANGES} changes of the case are listed.",)
    return changes[::-1], cut if len(rows) > MAX_CHANGES else ()


def _assignees(rows: Sequence[tuple[CaseEvent, str | None]]) -> Iterator[uuid.UUID]:
    for event, _ in rows:
        if "user" in event.details:
            yield uuid.UUID(event.details["user"])


def _change(event: CaseEvent, actor: str | None, person: str | None) -> Change:
    details: dict[str, Any] = event.details
    before, after = details.get("before"), details.get("after")
    return Change(
        at=event.at,
        actor=actor,
        what=build.describe(event.action, person, before, after),
        before=before,
        after=after,
    )
