"""Cases, sharing with viewers, and analyst verdicts."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, BeforeValidator, ConfigDict, StringConstraints

from app.api.analyses import AnalysisItem, Analyst, PersonOut, Reader, VerdictOut, items_of
from app.api.deps import Config, Db
from app.db.models import CaseStatus, Role, VerdictKind
from app.engine.models import RiskClass
from app.services import cases, shares, users, verdicts
from app.services.cases import CaseFilters, Summary
from app.services.errors import InvalidError
from app.services.verdicts import Disagreement

router = APIRouter(prefix="/api/v1")

# PostgreSQL cannot store NUL. It is removed first, so a title of only NUL counts as empty.
_NoNul = BeforeValidator(lambda s: s.replace("\0", "") if isinstance(s, str) else s)
Title = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200), _NoNul
]
LongText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000), _NoNul
]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewCase(Body):
    title: Title
    analysis_ids: list[uuid.UUID] = []


class CaseChange(Body):
    """Send one or more fields. An assignee of null takes the case back from its analyst."""

    title: Title | None = None
    status: CaseStatus | None = None
    assignee_id: uuid.UUID | None = None


class NewNote(Body):
    text: LongText


class NewShare(Body):
    user_id: uuid.UUID


class NewVerdict(Body):
    kind: VerdictKind
    reason: LongText


class PersonWithRole(PersonOut):
    role: Role


class CaseItem(BaseModel):
    id: uuid.UUID
    number: int
    title: str
    status: CaseStatus
    assignee: PersonOut | None
    created_at: datetime
    updated_at: datetime
    analysis_count: int
    top_risk: RiskClass | None


class CasePage(BaseModel):
    items: list[CaseItem]
    total: int


class NoteOut(BaseModel):
    id: int
    created_at: datetime
    author: str
    text: str


class CaseEventOut(BaseModel):
    id: int
    at: datetime
    actor: str | None
    action: str
    person: str | None
    before: CaseStatus | None
    after: CaseStatus | None


class CaseOut(CaseItem):
    next_statuses: list[CaseStatus]
    analyses: list[AnalysisItem]
    notes: list[NoteOut]
    events: list[CaseEventOut]
    shared_with: list[PersonOut]
    retention_days: int


class CreatedCase(BaseModel):
    id: uuid.UUID


class JudgedItem(BaseModel):
    analysis: AnalysisItem
    verdict: VerdictOut


class RuleCount(BaseModel):
    rule_id: str
    title: str
    count: int


class DisagreementReport(BaseModel):
    judged: int
    agreed: int
    unsure: int
    missed: int
    false_alarms: int
    rules: list[RuleCount]
    items: list[JudgedItem]


def _item(summary: Summary) -> CaseItem:
    case = summary.case
    return CaseItem(
        id=case.id,
        number=case.number,
        title=case.title,
        status=CaseStatus(case.status),
        assignee=PersonOut(id=case.assignee_id, name=summary.assignee or "")
        if case.assignee_id
        else None,
        created_at=case.created_at,
        updated_at=case.updated_at,
        analysis_count=summary.analyses,
        top_risk=RiskClass(summary.top_risk) if summary.top_risk else None,
    )


def _case_filters(
    q: Annotated[str, Query(max_length=200, description="Title or number")] = "",
    status: Annotated[list[CaseStatus] | None, Query()] = None,
    mine: Annotated[bool, Query(description="Assigned to me")] = False,
) -> CaseFilters:
    return CaseFilters(text=q.replace("\0", ""), status=status or [], mine=mine)


@router.get("/cases")
def list_cases(
    user: Reader,
    db: Db,
    filters: Annotated[CaseFilters, Depends(_case_filters)],
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> CasePage:
    found, total = cases.search(db, user, filters, offset, limit)
    return CasePage(items=[_item(s) for s in found], total=total)


@router.post("/cases", status_code=201)
def create_case(body: NewCase, user: Analyst, db: Db) -> CreatedCase:
    return CreatedCase(id=cases.create(db, user, body.title, body.analysis_ids))


@router.get("/cases/{case_id}")
def get_case(case_id: uuid.UUID, user: Reader, db: Db, settings: Config) -> CaseOut:
    found = cases.details(db, user, case_id)
    item = _item(found.summary)
    return CaseOut(
        **item.model_dump(),
        next_statuses=[] if user.role is Role.VIEWER else list(cases.NEXT[item.status]),
        analyses=items_of(db, found.analyses),
        notes=[
            NoteOut(id=n.id, created_at=n.created_at, author=name, text=n.text)
            for n, name in found.notes
        ],
        events=[
            CaseEventOut(
                id=e.id,
                at=e.at,
                actor=actor,
                action=e.action,
                person=person,
                before=e.details.get("before"),
                after=e.details.get("after"),
            )
            for e, actor, person in found.events
        ],
        shared_with=[PersonOut(id=u.id, name=u.name) for u in found.shared_with],
        retention_days=settings.retention_days,
    )


@router.patch("/cases/{case_id}", status_code=204)
def change_case(case_id: uuid.UUID, body: CaseChange, user: Analyst, db: Db) -> None:
    if len(body.model_fields_set) != 1:
        raise InvalidError("Change one thing at a time: the title, the status or the assignee.")
    if body.title is not None:
        cases.rename(db, user, case_id, body.title)
    elif body.status is not None:
        cases.move(db, user, case_id, body.status)
    elif "assignee_id" in body.model_fields_set:
        cases.assign(db, user, case_id, body.assignee_id)
    else:
        raise InvalidError("The title and the status cannot be empty.")


@router.post("/cases/{case_id}/notes", status_code=204)
def add_note(case_id: uuid.UUID, body: NewNote, user: Analyst, db: Db) -> None:
    cases.add_note(db, user, case_id, body.text)


@router.put("/cases/{case_id}/analyses/{analysis_id}", status_code=204)
def add_to_case(case_id: uuid.UUID, analysis_id: uuid.UUID, user: Analyst, db: Db) -> None:
    cases.add_analysis(db, user, case_id, analysis_id)


@router.delete("/cases/{case_id}/analyses/{analysis_id}", status_code=204)
def remove_from_case(case_id: uuid.UUID, analysis_id: uuid.UUID, user: Analyst, db: Db) -> None:
    cases.remove_analysis(db, user, case_id, analysis_id)


@router.post("/cases/{case_id}/shares", status_code=204, summary="Let a viewer read a case")
def share_case(case_id: uuid.UUID, body: NewShare, user: Analyst, db: Db) -> None:
    cases.share(db, user, case_id, body.user_id)


@router.delete("/cases/{case_id}/shares/{user_id}", status_code=204)
def unshare_case(case_id: uuid.UUID, user_id: uuid.UUID, user: Analyst, db: Db) -> None:
    cases.unshare(db, user, case_id, user_id)


@router.post("/analyses/{analysis_id}/shares", status_code=204)
def share_analysis(analysis_id: uuid.UUID, body: NewShare, user: Analyst, db: Db) -> None:
    shares.share_analysis(db, user, analysis_id, body.user_id)


@router.delete("/analyses/{analysis_id}/shares/{user_id}", status_code=204)
def unshare_analysis(analysis_id: uuid.UUID, user_id: uuid.UUID, user: Analyst, db: Db) -> None:
    shares.unshare_analysis(db, user, analysis_id, user_id)


@router.post("/analyses/{analysis_id}/verdicts", status_code=204)
def add_verdict(analysis_id: uuid.UUID, body: NewVerdict, user: Analyst, db: Db) -> None:
    verdicts.add(db, user, analysis_id, body.kind, body.reason)


@router.get("/people", summary="Active users, to assign or share with")
def list_people(_: Analyst, db: Db) -> list[PersonWithRole]:
    return [PersonWithRole(id=u.id, name=u.name, role=Role(u.role)) for u in users.active(db)]


@router.get("/disagreements", summary="Where analysts and rules differ")
def disagreements(
    _: Analyst,
    db: Db,
    kind: Annotated[Literal["missed", "false_alarm"], Query()] = "missed",
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> DisagreementReport:
    found = verdicts.report(db, Disagreement(kind), offset, limit)
    judged = items_of(db, [(analysis, submitter) for analysis, submitter, _, _ in found.items])
    return DisagreementReport(
        judged=found.totals.judged,
        agreed=found.totals.agreed,
        unsure=found.totals.unsure,
        missed=found.totals.missed,
        false_alarms=found.totals.false_alarms,
        rules=[RuleCount(rule_id=r, title=t, count=c) for r, t, c in found.rules],
        items=[
            JudgedItem(analysis=item, verdict=VerdictOut.of(verdict, author))
            for item, (_, _, verdict, author) in zip(judged, found.items, strict=True)
        ],
    )
