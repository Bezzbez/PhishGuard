"""Cases: who may see them, what may change when, and the history of every change."""

import uuid
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import ColumnElement, Select, delete, exists, func, or_, select, true
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import (
    Analysis,
    Case,
    CaseAnalysis,
    CaseEvent,
    CaseNote,
    CaseStatus,
    Role,
    Share,
    User,
)
from app.services import analyses, audit, shares
from app.services.auth import CurrentUser
from app.services.errors import ConflictError, InvalidError, NotFoundError
from app.services.searching import like

MAX_ANALYSES = 200
MAX_NOTES = 500
EVENTS_SHOWN = 200

# NEW, UNDER REVIEW, REVIEWED, CLOSED, one step at a time. A review can be taken back or reopened.
NEXT: dict[CaseStatus, tuple[CaseStatus, ...]] = {
    CaseStatus.NEW: (CaseStatus.UNDER_REVIEW,),
    CaseStatus.UNDER_REVIEW: (CaseStatus.REVIEWED,),
    CaseStatus.REVIEWED: (CaseStatus.CLOSED, CaseStatus.UNDER_REVIEW),
    CaseStatus.CLOSED: (CaseStatus.UNDER_REVIEW,),
}
# Sharing concerns people, so a viewer does not learn who else can read the case.
_HIDDEN_FROM_VIEWERS = ("shared", "unshared")


@dataclass(frozen=True)
class CaseFilters:
    text: str = ""
    status: list[CaseStatus] = field(default_factory=list)
    mine: bool = False


@dataclass(frozen=True)
class Summary:
    """One line in a list of cases."""

    case: Case
    assignee: str | None
    analyses: int
    # The class of the analysis with the highest score.
    top_risk: str | None


@dataclass(frozen=True)
class Details:
    summary: Summary
    analyses: list[tuple[Analysis, str]]
    notes: list[tuple[CaseNote, str]]
    # The event, who did it, and the name of the person it concerns.
    events: list[tuple[CaseEvent, str | None, str | None]]
    shared_with: list[User]


def visible_to(user: CurrentUser) -> ColumnElement[bool]:
    """The one place that decides which cases a user may see."""
    if user.role is not Role.VIEWER:
        return true()
    return exists().where(Share.case_id == Case.id, Share.user_id == user.id)


def _find(db: Session, user: CurrentUser, case_id: uuid.UUID, *, lock: bool = False) -> Case:
    query = select(Case).where(Case.id == case_id, visible_to(user))
    case = db.scalar(query.with_for_update() if lock else query)
    if case is None:
        raise NotFoundError("This case does not exist.")
    return case


def _open(db: Session, user: CurrentUser, case_id: uuid.UUID) -> Case:
    """The case, locked, so two people cannot change it at the same moment."""
    case = _find(db, user, case_id, lock=True)
    if case.status == CaseStatus.CLOSED:
        raise ConflictError("This case is closed. Reopen it to change it.")
    return case


def _log(db: Session, case: Case, actor: CurrentUser, action: str, **details: str) -> None:
    """Every change goes to the history of the case and to the audit log."""
    now = datetime.now(UTC)
    db.add(CaseEvent(case_id=case.id, actor_id=actor.id, at=now, action=action, details=details))
    audit.record(db, f"case.{action}", actor=actor.id, subject=("case", case.id), **details)
    case.updated_at = now


def _summaries(db: Session, rows: Sequence[tuple[Case, str | None]]) -> list[Summary]:
    ids = [case.id for case, _ in rows]
    linked = db.execute(
        select(CaseAnalysis.case_id, Analysis.risk_class)
        .join(Analysis, Analysis.id == CaseAnalysis.analysis_id)
        .where(CaseAnalysis.case_id.in_(ids))
        .order_by(Analysis.score)
    ).all()
    counts = Counter(case_id for case_id, _ in linked)
    # Sorted by score, so the highest one is written last.
    top = {case_id: risk for case_id, risk in linked}  # noqa: C416
    return [Summary(case, name, counts[case.id], top.get(case.id)) for case, name in rows]


def _with_assignee() -> Select[Case, str | None]:
    return select(Case, User.name).outerjoin(User, User.id == Case.assignee_id)


def search(
    db: Session, user: CurrentUser, filters: CaseFilters, offset: int, limit: int
) -> tuple[list[Summary], int]:
    query = _with_assignee().where(visible_to(user))
    if text := filters.text.strip():
        matches: list[ColumnElement[bool]] = [Case.title.ilike(like(text))]
        number = text.removeprefix("#")
        if number.isascii() and number.isdigit() and len(number) < 19:
            matches.append(Case.number == int(number))
        query = query.where(or_(*matches))
    if filters.status:
        query = query.where(Case.status.in_([s.value for s in filters.status]))
    if filters.mine:
        query = query.where(Case.assignee_id == user.id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    page = query.order_by(Case.updated_at.desc(), Case.number.desc()).offset(offset).limit(limit)
    return _summaries(db, [(case, name) for case, name in db.execute(page)]), total


def containing(db: Session, user: CurrentUser, analysis_id: uuid.UUID) -> list[Case]:
    """The cases that hold an analysis, as far as this user may see them."""
    query = (
        select(Case)
        .join(CaseAnalysis, CaseAnalysis.case_id == Case.id)
        .where(CaseAnalysis.analysis_id == analysis_id, visible_to(user))
        .order_by(Case.number)
    )
    return list(db.scalars(query))


def details(db: Session, user: CurrentUser, case_id: uuid.UUID) -> Details:
    row = db.execute(
        _with_assignee().where(Case.id == case_id, visible_to(user))
    ).first()  # fmt: skip
    if row is None:
        raise NotFoundError("This case does not exist.")
    viewer = user.role is Role.VIEWER
    linked = db.execute(
        select(Analysis, User.name)
        .join(CaseAnalysis, CaseAnalysis.analysis_id == Analysis.id)
        .join(User, User.id == Analysis.submitter_id)
        .where(CaseAnalysis.case_id == case_id)
        .order_by(Analysis.score.desc(), Analysis.created_at, Analysis.id)
    )
    notes = db.execute(
        select(CaseNote, User.name)
        .join(User, User.id == CaseNote.author_id)
        .where(CaseNote.case_id == case_id)
        .order_by(CaseNote.id)
    )
    history = (
        select(CaseEvent, User.name)
        .outerjoin(User, User.id == CaseEvent.actor_id)
        .where(CaseEvent.case_id == case_id)
        .order_by(CaseEvent.id.desc())
        .limit(EVENTS_SHOWN)
    )
    if viewer:
        history = history.where(CaseEvent.action.not_in(_HIDDEN_FROM_VIEWERS))
    events = [(event, name) for event, name in db.execute(history)]
    concerned = {uuid.UUID(e.details["user"]) for e, _ in events if "user" in e.details}
    people = select(User.id, User.name).where(User.id.in_(concerned))
    names = {str(user_id): name for user_id, name in db.execute(people)}
    return Details(
        summary=_summaries(db, [(row[0], row[1])])[0],
        analyses=[(analysis, name) for analysis, name in linked],
        notes=[(note, name) for note, name in notes],
        events=[(e, name, names.get(e.details.get("user", ""))) for e, name in events],
        shared_with=[]
        if viewer
        else list(
            db.scalars(
                select(User)
                .join(Share, Share.user_id == User.id)
                .where(Share.case_id == case_id)
                .order_by(func.lower(User.name), User.id)
            )
        ),
    )


def create(
    db: Session, user: CurrentUser, title: str, analysis_ids: Sequence[uuid.UUID]
) -> uuid.UUID:
    now = datetime.now(UTC)
    case = Case(
        id=uuid.uuid4(), title=title, status=CaseStatus.NEW.value, created_at=now, updated_at=now
    )
    db.add(case)
    db.flush()
    _log(db, case, user, "created")
    for analysis_id in dict.fromkeys(analysis_ids):
        _link(db, user, case, analysis_id)
    db.commit()
    return case.id


def _link(db: Session, user: CurrentUser, case: Case, analysis_id: uuid.UUID) -> None:
    analyses.get(db, user, analysis_id)
    if db.get(CaseAnalysis, (case.id, analysis_id)) is not None:
        return
    held = select(func.count()).where(CaseAnalysis.case_id == case.id)
    if (db.scalar(held) or 0) >= MAX_ANALYSES:
        raise ConflictError(f"A case can hold at most {MAX_ANALYSES} analyses.")
    db.add(CaseAnalysis(case_id=case.id, analysis_id=analysis_id, added_at=datetime.now(UTC)))
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise NotFoundError("This analysis was deleted a moment ago.") from None
    _log(db, case, user, "analysis_added", analysis=str(analysis_id))


def add_analysis(
    db: Session, user: CurrentUser, case_id: uuid.UUID, analysis_id: uuid.UUID
) -> None:
    _link(db, user, _open(db, user, case_id), analysis_id)
    db.commit()


def remove_analysis(
    db: Session, user: CurrentUser, case_id: uuid.UUID, analysis_id: uuid.UUID
) -> None:
    case = _open(db, user, case_id)
    link = db.get(CaseAnalysis, (case_id, analysis_id))
    if link is None:
        raise NotFoundError("This analysis is not in the case.")
    db.delete(link)
    _log(db, case, user, "analysis_removed", analysis=str(analysis_id))
    db.commit()


def add_note(db: Session, user: CurrentUser, case_id: uuid.UUID, text: str) -> None:
    case = _open(db, user, case_id)
    if (db.scalar(select(func.count()).where(CaseNote.case_id == case_id)) or 0) >= MAX_NOTES:
        raise ConflictError(f"A case can hold at most {MAX_NOTES} notes.")
    db.add(CaseNote(case_id=case_id, author_id=user.id, created_at=datetime.now(UTC), text=text))
    _log(db, case, user, "note_added")
    db.commit()


def rename(db: Session, user: CurrentUser, case_id: uuid.UUID, title: str) -> None:
    case = _open(db, user, case_id)
    if case.title != title:
        case.title = title
        _log(db, case, user, "renamed")
    db.commit()


def assign(
    db: Session, user: CurrentUser, case_id: uuid.UUID, assignee_id: uuid.UUID | None
) -> None:
    case = _open(db, user, case_id)
    if case.assignee_id != assignee_id:
        if assignee_id is None:
            _log(db, case, user, "unassigned")
        else:
            person = db.get(User, assignee_id)
            if person is None or not person.is_active or person.role == Role.VIEWER:
                raise InvalidError("Only an active analyst or administrator can work on a case.")
            _log(db, case, user, "assigned", user=str(assignee_id))
        case.assignee_id = assignee_id
    db.commit()


def move(db: Session, user: CurrentUser, case_id: uuid.UUID, status: CaseStatus) -> None:
    case = _find(db, user, case_id, lock=True)
    before = CaseStatus(case.status)
    if before is not status:
        if status not in NEXT[before]:
            raise ConflictError(
                "The case cannot go to that status from where it is now. "
                "Someone may have changed it. Reload the page."
            )
        case.status = status.value
        _log(db, case, user, "status_changed", before=before.value, after=status.value)
    db.commit()


def share(db: Session, user: CurrentUser, case_id: uuid.UUID, viewer_id: uuid.UUID) -> None:
    case = _find(db, user, case_id, lock=True)
    if shares.add(db, viewer_id, case_id=case_id):
        _log(db, case, user, "shared", user=str(viewer_id))
    db.commit()


def unshare(db: Session, user: CurrentUser, case_id: uuid.UUID, viewer_id: uuid.UUID) -> None:
    case = _find(db, user, case_id, lock=True)
    gone = delete(Share).where(Share.case_id == case_id, Share.user_id == viewer_id)
    if db.scalar(gone.returning(Share.id)) is not None:
        _log(db, case, user, "unshared", user=str(viewer_id))
    db.commit()
