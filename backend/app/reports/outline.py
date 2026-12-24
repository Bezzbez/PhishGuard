"""The report as a plain sequence of blocks. HTML and PDF only draw them, so both say the same."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from app.engine.models import (
    AuthStatus,
    Category,
    CheckState,
    Confidence,
    InputType,
    RiskClass,
    Severity,
)
from app.reports.build import STATUS_WORDS
from app.reports.model import Authentication, EmailDetails, EmailReport, Kind, Report

type Tone = Literal["low", "medium", "high", "quiet", "plain"]


@dataclass(frozen=True)
class Cell:
    text: str
    # Copied from an email: shown in a fixed-width font, in the order it is stored.
    raw: bool = False
    tone: Tone = "plain"


@dataclass(frozen=True)
class Title:
    above: str
    text: str


@dataclass(frozen=True)
class Heading:
    text: str
    small: bool = False


@dataclass(frozen=True)
class Paragraph:
    text: str
    tone: Tone = "plain"


@dataclass(frozen=True)
class Facts:
    rows: tuple[tuple[str, Cell], ...]


@dataclass(frozen=True)
class Table:
    name: str
    head: tuple[str, ...]
    # Shares of the full width, which add up to 100.
    widths: tuple[int, ...]
    rows: tuple[tuple[Cell, ...], ...]


@dataclass(frozen=True)
class EmailStart:
    """Begins a new page."""

    number: int
    total: int
    word: str
    tone: Tone
    score: int
    # Where the classes begin, with their names.
    limits: tuple[tuple[str, float], ...]
    line: str


@dataclass(frozen=True)
class Numbered:
    number: int
    title: str
    points: str
    strength: str
    tone: Tone
    text: str
    rows: tuple[tuple[str, Cell], ...]


@dataclass(frozen=True)
class Remark:
    """Something a person wrote."""

    by: str
    text: str


type Block = (
    Title | Heading | Paragraph | Facts | Table | EmailStart | Numbered | Remark
)  # fmt: skip

RISK_WORDS: dict[RiskClass, tuple[str, Tone]] = {
    RiskClass.LOW: ("Low", "low"),
    RiskClass.MEDIUM: ("Medium", "medium"),
    RiskClass.HIGH: ("High", "high"),
    RiskClass.CRITICAL: ("Critical", "high"),
    RiskClass.INSUFFICIENT_EVIDENCE: ("Not enough evidence", "quiet"),
}
KIND_WORDS: dict[Kind, str] = {
    "phishing": "Phishing",
    "legitimate": "Legitimate",
    "spam": "Spam",
    "unsure": "Not sure",
}
STRENGTH: dict[Severity, tuple[str, Tone]] = {
    Severity.HIGH: ("Strong sign", "high"),
    Severity.MEDIUM: ("Moderate sign", "medium"),
    Severity.LOW: ("Weak sign", "quiet"),
    Severity.INFO: ("Very weak sign", "quiet"),
}
CONFIDENCE = {
    Confidence.HIGH: "high confidence",
    Confidence.MEDIUM: "medium confidence",
    Confidence.LOW: "low confidence",
}
AREAS = {
    Category.SENDER: "Sender",
    Category.AUTHENTICATION: "Authentication",
    Category.URLS: "Links",
    Category.ATTACHMENTS: "Files",
    Category.CONTENT: "Wording",
}
STATES: dict[CheckState, tuple[str, Tone]] = {
    CheckState.CHECKED: ("Checked", "plain"),
    CheckState.PARTIAL: ("Partly checked", "medium"),
    CheckState.NOT_CHECKED: ("Not checked", "quiet"),
}
DKIM_WORDS = {
    AuthStatus.PASS: "valid",
    AuthStatus.FAIL: "does not match",
    AuthStatus.SOFTFAIL: "soft fail",
    AuthStatus.NEUTRAL: "matches, with a doubt",
    AuthStatus.NONE: "none",
    AuthStatus.TEMPERROR: "key not reachable",
    AuthStatus.PERMERROR: "not usable",
    AuthStatus.UNKNOWN: "unknown",
    AuthStatus.NOT_CHECKED: "not checked",
}


def moment(at: datetime) -> str:
    return f"{at.astimezone(UTC):%Y-%m-%d %H:%M} UTC"


def _points(value: float) -> str:
    return f"{value:g}"


def outline(report: Report) -> Iterator[Block]:
    yield from _cover(report)
    for email in report.emails:
        yield from _email(email, len(report.emails))
    yield Heading("Notes")
    for note in report.notes:
        yield Remark(f"{note.author}, {moment(note.written_at)}", note.text)
    if not report.notes:
        yield Paragraph("There are no notes in this report.", "quiet")
    yield Heading("What happened")
    yield Table(
        "History",
        ("When", "Who", "What"),
        (26, 26, 48),
        tuple(
            (Cell(moment(c.at)), Cell(c.actor or "PhishGuard"), Cell(c.what))
            for c in report.history
        ),
    )


def _cover(report: Report) -> Iterator[Block]:
    case = report.case
    yield Title(f"Case {case.number}", case.title)
    yield Facts(
        (
            ("Status", Cell(STATUS_WORDS[case.status])),
            ("Assigned to", Cell(case.assignee or "Nobody")),
            ("Opened", Cell(moment(case.opened_at))),
            ("Last change", Cell(moment(case.changed_at))),
            ("Report made", Cell(f"{moment(report.created_at)}, by {report.created_by}")),
            ("Case ID", Cell(str(case.id), raw=True)),
        )
    )
    for text in report.left_out:
        yield Paragraph(text, "medium")
    count = len(report.emails)
    yield Heading("1 email" if count == 1 else f"{count} emails")
    if report.emails:
        yield Table(
            "Emails in this case",
            ("No.", "Risk", "Score", "Subject and sender", "Analyst"),
            (7, 18, 9, 50, 16),
            tuple(_summary(email) for email in report.emails),
        )
    else:
        yield Paragraph("There is no email in this case.", "quiet")
    yield Heading("How to read this report")
    for text in report.about:
        yield Paragraph(text)


def _summary(email: EmailReport) -> tuple[Cell, ...]:
    word, tone = RISK_WORDS[email.risk_class]
    newest = KIND_WORDS[email.analyst_verdict] if email.analyst_verdict else "No verdict"
    subject = email.subject or "(no subject)"
    return (
        Cell(str(email.number)),
        Cell(word, tone=tone),
        Cell(str(email.score)),
        Cell("\n".join([subject, *email.sender[:1]])),
        Cell(newest, tone="plain" if email.analyst_verdict else "quiet"),
    )


def _email(email: EmailReport, total: int) -> Iterator[Block]:
    word, tone = RISK_WORDS[email.risk_class]
    limits = email.thresholds
    yield EmailStart(
        number=email.number,
        total=total,
        word=word,
        tone=tone,
        score=email.score,
        limits=(("Medium", limits.medium), ("High", limits.high), ("Critical", limits.critical)),
        line=f"Score {email.score} of 100. These are rule points, not a probability.",
    )
    yield Paragraph(f"{email.reason} {email.advice}")
    yield Facts(tuple(_facts(email)))
    if email.details:
        yield from _details(email.details)
    else:
        yield Paragraph(
            "The findings, links, files and verdicts of this email are left out, because the "
            "report would be too long. Open the analysis in PhishGuard.",
            "medium",
        )


def _facts(email: EmailReport) -> Iterator[tuple[str, Cell]]:
    if email.input_type is InputType.EMAIL:
        yield "Subject", Cell(email.subject or "(none)")
        yield "From", Cell("\n".join(email.sender) or "(none)", raw=True)
        if email.reply_to:
            yield "Reply-To", Cell("\n".join(email.reply_to), raw=True)
        if email.return_path:
            yield "Return-Path", Cell("\n".join(email.return_path), raw=True)
        yield "Date in the email", Cell(email.date or "(none)", raw=True)
        yield "Message-ID", Cell(email.message_id or "(none)", raw=True)
    else:
        yield "Kind", Cell("Pasted text, without sender or headers")
    yield "File", Cell(email.file_name, raw=True)
    yield "Size", Cell(f"{email.size:,} bytes")
    yield "SHA-256", Cell(email.sha256, raw=True)
    yield "Examined", Cell(f"{moment(email.examined_at)}, submitted by {email.submitted_by}")
    model = email.model_version or "not used"
    yield (
        "Versions",
        Cell(f"engine {email.engine_version}, rules {email.rules_version}, ML model {model}"),
    )


def _details(found: EmailDetails) -> Iterator[Block]:
    yield Heading("Findings", small=True)
    for f in found.findings:
        strength, tone = STRENGTH[f.severity]
        yield Numbered(
            number=f.number,
            title=f.title,
            points=f"+{_points(f.points)}",
            strength=f"{strength}, {CONFIDENCE[f.confidence]}. {f.source}, {f.rule_id}",
            tone=tone,
            text=f.description,
            rows=(
                *((e.label, Cell(e.value, raw=True)) for e in f.evidence),
                ("What to do", Cell(f.recommended_action)),
                ("Could be innocent", Cell(" ".join(f.innocent_explanations))),
            ),
        )
    if not found.findings:
        yield Paragraph(
            "No rule matched this email. That is not proof that it is safe. "
            "See below for what was not checked."
        )
    if found.authentication:
        yield from _authentication(found.authentication)
    yield from _links_and_files(found)
    yield Heading("What was checked, and what was not", small=True)
    yield Table(
        "What was checked",
        ("Part", "State", "Note"),
        (22, 22, 56),
        tuple(
            (Cell(AREAS[c.category]), Cell(STATES[c.state][0], tone=STATES[c.state][1]),
             Cell(c.note))
            for c in found.checks
        ),
    )  # fmt: skip
    for text in found.limitations:
        yield Paragraph(text)
    yield Heading("Verdicts of analysts", small=True)
    for v in found.verdicts:
        yield Remark(f"{KIND_WORDS[v.kind]}. {v.author}, {moment(v.given_at)}", v.reason)
    if found.verdicts_left_out:
        yield Paragraph(f"{found.verdicts_left_out} older verdicts are left out.", "medium")
    if not found.verdicts:
        yield Paragraph("No analyst has given a verdict on this email.", "quiet")


def _authentication(auth: Authentication) -> Iterator[Block]:
    yield Heading("Authentication verified by PhishGuard", small=True)
    if auth.verified_dkim:
        yield Table(
            "DKIM signatures",
            ("DKIM", "Signed by", "Note"),
            (22, 30, 48),
            tuple(
                (
                    Cell(DKIM_WORDS[s.status]),
                    Cell(s.domain or "(unknown)", raw=True),
                    Cell(
                        s.note
                        if s.aligned or s.status is not AuthStatus.PASS
                        else f"The signing domain is not the domain in the From address. {s.note}"
                    ),
                )
                for s in auth.verified_dkim
            ),
        )
    else:
        yield Paragraph("Nothing was verified.", "quiet")
    trusted = auth.reporting_server_trusted
    yield Heading("Authentication reported by the headers, not verified", small=True)
    if auth.reported_by_headers:
        trust = (
            "a trusted server"
            if trusted
            else "not a trusted server. Anyone can write such results, so they count as not checked"
        )
        yield Paragraph(f"Reported by {auth.reporting_server or 'an unnamed server'}, {trust}.")
        yield Table(
            "Reported results",
            ("Method", "Result", "Detail"),
            (22, 22, 56),
            tuple(
                (
                    Cell(r.method, raw=True),
                    Cell(r.status.value if trusted else "Not checked"),
                    Cell(
                        r.detail if trusted else f"Claimed: {r.status.value}. {r.detail}",
                        raw=True,
                    ),
                )
                for r in auth.reported_by_headers
            ),
        )
    else:
        yield Paragraph("The headers report nothing.", "quiet")
    for note in auth.notes:
        yield Paragraph(note)


def _links_and_files(found: EmailDetails) -> Iterator[Block]:
    yield Heading("Links", small=True)
    if found.links:
        yield Table(
            "Links",
            ("Address, not opened", "Shown as", "Found in"),
            (54, 28, 18),
            tuple(
                (Cell(u.address, raw=True), Cell(u.shown_as, raw=True), Cell(u.found_in))
                for u in found.links
            ),
        )
    else:
        yield Paragraph("No link was found.", "quiet")
    if found.links_left_out:
        yield Paragraph(
            f"{found.links_left_out} more links are left out. Links with a finding come first.",
            "medium",
        )
    yield Heading("Files", small=True)
    for f in found.files:
        yield Facts(
            (
                ("Name", Cell(f.name or "(no name)", raw=True)),
                ("Type", Cell(f"declared {f.declared_type or 'nothing'}, "
                              f"detected {f.detected_type or 'unknown'}")),
                ("Size", Cell(f"{f.size:,} bytes")),
                ("SHA-256", Cell(f.sha256, raw=True)),
            )
        )  # fmt: skip
    if not found.files:
        yield Paragraph("No attached file was found.", "quiet")
    if found.files_left_out:
        yield Paragraph(
            f"{found.files_left_out} more files are left out. Files with a finding come first.",
            "medium",
        )
