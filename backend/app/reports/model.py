"""The one description of a report that HTML, PDF and JSON are all made from.

Every text field cleans its own value, so no format can receive raw text from an email.
"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, Field

from app.engine.models import (
    AuthStatus,
    Category,
    CheckState,
    Confidence,
    Frozen,
    InputType,
    RiskClass,
    ScoreThresholds,
    Severity,
)
from app.reports import text

type Line = Annotated[str, AfterValidator(text.line)]
type FileName = Annotated[str, AfterValidator(text.file_name)]
type Block = Annotated[str, AfterValidator(text.block)]
type Status = Literal["NEW", "UNDER_REVIEW", "REVIEWED", "CLOSED"]
type Kind = Literal["phishing", "legitimate", "spam", "unsure"]


class CaseFacts(Frozen):
    id: uuid.UUID
    number: int
    title: Line
    status: Status
    assignee: Line | None
    opened_at: datetime
    changed_at: datetime


class EvidenceItem(Frozen):
    label: Line
    value: Line


class ReportedFinding(Frozen):
    number: int
    rule_id: Line
    category: Category
    severity: Severity
    confidence: Confidence
    points: float
    title: Line
    description: Block
    evidence: tuple[EvidenceItem, ...]
    recommended_action: Block
    innocent_explanations: tuple[Line, ...]
    source: Line


class ReportedResult(Frozen):
    method: Line
    status: AuthStatus
    detail: Line


class VerifiedSignature(Frozen):
    status: AuthStatus
    domain: Line
    aligned: bool = Field(description="Signed by the domain in the From address")
    note: Line


class Authentication(Frozen):
    """What the headers claim and what PhishGuard checked itself are never mixed."""

    verified_dkim: tuple[VerifiedSignature, ...]
    reported_by_headers: tuple[ReportedResult, ...]
    reporting_server: Line
    reporting_server_trusted: bool
    notes: tuple[Line, ...]


class LinkItem(Frozen):
    address: Line = Field(description="Defanged")
    shown_as: Line
    found_in: Line
    rule_ids: tuple[Line, ...]


class FileItem(Frozen):
    name: FileName
    declared_type: Line
    detected_type: Line
    size: int
    sha256: Line
    rule_ids: tuple[Line, ...]


class VerdictItem(Frozen):
    kind: Kind
    author: Line
    given_at: datetime
    reason: Block


class CheckItem(Frozen):
    category: Category
    state: CheckState
    note: Line


class EmailDetails(Frozen):
    findings: tuple[ReportedFinding, ...]
    authentication: Authentication | None = Field(description="Null when only text was examined")
    links: tuple[LinkItem, ...]
    links_left_out: int
    files: tuple[FileItem, ...]
    files_left_out: int
    checks: tuple[CheckItem, ...]
    limitations: tuple[Block, ...]
    verdicts: tuple[VerdictItem, ...] = Field(description="Newest first")
    verdicts_left_out: int


class EmailReport(Frozen):
    number: int
    analysis_id: uuid.UUID
    examined_at: datetime
    submitted_by: Line
    input_type: InputType
    file_name: FileName
    size: int
    sha256: Line
    subject: Line
    sender: tuple[Line, ...]
    reply_to: tuple[Line, ...]
    return_path: tuple[Line, ...]
    date: Line
    message_id: Line
    risk_class: RiskClass
    score: int = Field(description="Rule points from 0 to 100. Not a probability.")
    thresholds: ScoreThresholds
    reason: Block
    advice: Line
    engine_version: Line
    rules_version: Line
    model_version: Line | None = Field(description="Null when machine learning was not used")
    analyst_verdict: Kind | None = Field(description="The newest one, null when there is none")
    details: EmailDetails | None = Field(description="Null when left out to limit the length")


class NoteItem(Frozen):
    author: Line
    written_at: datetime
    text: Block


class Change(Frozen):
    at: datetime
    actor: Line | None = Field(description="Null when PhishGuard did it")
    what: Line
    before: Status | None
    after: Status | None


class Report(Frozen):
    schema_: Literal["phishguard.case-report/1"] = Field(
        default="phishguard.case-report/1", serialization_alias="schema"
    )
    created_at: datetime
    created_by: Line
    case: CaseFacts
    about: tuple[Line, ...]
    left_out: tuple[Line, ...] = Field(description="What was cut to limit the length")
    emails: tuple[EmailReport, ...]
    notes: tuple[NoteItem, ...]
    history: tuple[Change, ...]
