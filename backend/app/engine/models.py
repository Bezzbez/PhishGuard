"""Data shapes shared by the detection engine. No database or web imports belong here."""

from collections.abc import Callable, Sequence
from enum import StrEnum
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class InputType(StrEnum):
    EMAIL = "email"
    TEXT = "text"


class Category(StrEnum):
    SENDER = "sender"
    AUTHENTICATION = "authentication"
    URLS = "urls"
    ATTACHMENTS = "attachments"
    CONTENT = "content"


class Severity(StrEnum):
    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class Confidence(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class RiskClass(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class AuthStatus(StrEnum):
    PASS = "PASS"  # noqa: S105  # nosec B105 - an authentication result
    FAIL = "FAIL"
    SOFTFAIL = "SOFTFAIL"
    NEUTRAL = "NEUTRAL"
    NONE = "NONE"
    TEMPERROR = "TEMPERROR"
    PERMERROR = "PERMERROR"
    UNKNOWN = "UNKNOWN"
    NOT_CHECKED = "NOT_CHECKED"


class CheckState(StrEnum):
    CHECKED = "checked"
    PARTIAL = "partial"
    NOT_CHECKED = "not_checked"


class Limits(Frozen):
    max_parts: int = 100
    max_depth: int = 10
    max_urls: int = 500
    max_text_chars: int = 200_000


class Notice(Frozen):
    """A parser warning or a limitation of this analysis."""

    code: str
    message: str


# --- Parser output (internal, holds raw values) ---


class Address(Frozen):
    display: str
    address: str
    domain: str


class Link(Frozen):
    url: str
    text: str
    source: str


class Form(Frozen):
    action: str
    has_password: bool


class AttachmentData(Frozen):
    filename: str
    declared_type: str
    size: int
    sha256: str
    head: bytes
    inline: bool


class EmbeddedMessage(Frozen):
    index: int
    subject: str
    sender: str


class Known(Frozen):
    """What this organization knows besides the email itself."""

    # Registered domains that analysts trust.
    trusted_domains: frozenset[str] = frozenset()


class ParsedEmail(Frozen):
    headers_present: bool = False
    # Outlook files can lack the original headers. A gap is then unknown, not suspicious.
    headers_rebuilt: bool = False
    headers: tuple[tuple[str, str], ...] = ()
    subject: str = ""
    from_: tuple[Address, ...] = ()
    reply_to: tuple[Address, ...] = ()
    return_path: tuple[Address, ...] = ()
    to: tuple[Address, ...] = ()
    recipients: frozenset[str] = frozenset()
    message_id: str = ""
    date: str = ""
    text: str = ""
    hidden_text: str = ""
    links: tuple[Link, ...] = ()
    forms: tuple[Form, ...] = ()
    image_count: int = 0
    images: tuple[bytes, ...] = Field(default=(), repr=False)
    remote_images: int = 0
    attachments: tuple[AttachmentData, ...] = ()
    embedded: tuple[EmbeddedMessage, ...] = ()
    encrypted: bool = False
    truncated: bool = False
    forwarded_inline: bool = False
    warnings: tuple[Notice, ...] = ()

    def header(self, name: str) -> list[str]:
        return [v for k, v in self.headers if k.lower() == name.lower()]


class ImageReport(Protocol):
    """What an image reader found: the texts of the QR codes, one entry per image."""

    @property
    def texts(self) -> tuple[tuple[str, ...], ...]: ...
    @property
    def not_read(self) -> int: ...
    @property
    def left_out(self) -> int:
        """How many were never tried, because there were too many."""


# The engine never decodes images itself. The caller passes in a sandboxed reader.
type ImageReader = Callable[[Sequence[bytes]], ImageReport]


# --- Analysis output (safe to display: URLs are always defanged) ---


class Place(StrEnum):
    """Where in the displayed email a piece of evidence can be pointed at."""

    FROM = "from"
    REPLY_TO = "reply_to"
    RETURN_PATH = "return_path"
    MESSAGE_ID = "message_id"
    DATE = "date"
    SUBJECT = "subject"
    BODY = "body"
    URLS = "urls"


class Evidence(Frozen):
    label: str
    value: str
    place: Place | None = None
    mark: str = Field(default="", description="Exact text to highlight at that place")


class Hit(Frozen):
    """A rule that fired. The catalog and the config add the rest."""

    rule_id: str
    evidence: tuple[Evidence, ...] = Field(min_length=1)
    confidence: Confidence = Confidence.MEDIUM


class Finding(Frozen):
    rule_id: str
    category: Category
    severity: Severity
    title: str
    description: str
    evidence: tuple[Evidence, ...]
    source: str
    confidence: Confidence
    recommended_action: str
    innocent_explanations: tuple[str, ...]
    weight: float
    points: float = Field(description="Points added to the score after grouping and category caps")


class UrlInfo(Frozen):
    defanged: str
    scheme: str
    host: str
    registered_domain: str
    source: str
    display_text: str
    unwrapped: bool = Field(description="True when decoded from a known link rewriter")
    rule_ids: tuple[str, ...]


class AttachmentInfo(Frozen):
    filename: str
    extension: str
    declared_type: str
    detected_type: str
    size: int
    sha256: str
    inline: bool
    rule_ids: tuple[str, ...]


class ReportedAuth(Frozen):
    method: str
    status: AuthStatus
    detail: str


class DkimSignature(Frozen):
    """A signature that was checked with the public key of its domain."""

    status: AuthStatus
    domain: str
    selector: str
    aligned: bool = Field(description="Signed by the domain in the From address")
    note: str


class AuthenticationSummary(Frozen):
    reported: tuple[ReportedAuth, ...]
    reporting_server: str
    reported_trusted: bool
    verified_dkim: AuthStatus = AuthStatus.NOT_CHECKED
    signatures: tuple[DkimSignature, ...] = ()
    notes: tuple[str, ...]


class CheckSummary(Frozen):
    category: Category
    state: CheckState
    note: str


class CategoryScore(Frozen):
    category: Category
    points: float
    cap: float


class EmailSummary(Frozen):
    subject: str
    from_: tuple[str, ...]
    reply_to: tuple[str, ...]
    return_path: tuple[str, ...]
    to: tuple[str, ...]
    date: str
    message_id: str
    text: str
    text_shortened: bool


class ScoreThresholds(Frozen):
    medium: float
    high: float
    critical: float


class Versions(Frozen):
    engine: str
    rules_config: str
    model: str | None = None


class AnalysisResult(Frozen):
    input_type: InputType
    sha256: str
    size: int
    risk_class: RiskClass
    score: int = Field(ge=0, le=100, description="Rule points from 0 to 100. Not a probability.")
    class_reason: str
    thresholds: ScoreThresholds
    findings: tuple[Finding, ...]
    category_scores: tuple[CategoryScore, ...]
    checks: tuple[CheckSummary, ...]
    email: EmailSummary
    authentication: AuthenticationSummary
    urls: tuple[UrlInfo, ...]
    attachments: tuple[AttachmentInfo, ...]
    embedded_messages: tuple[EmbeddedMessage, ...]
    warnings: tuple[Notice, ...]
    limitations: tuple[Notice, ...]
    versions: Versions
    # Everyone who received the email, to keep them out of the indicators. Never saved or shown.
    recipients: frozenset[str] = Field(default=frozenset(), exclude=True, repr=False)
