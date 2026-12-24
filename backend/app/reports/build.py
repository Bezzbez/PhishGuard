"""Turns saved results into the report, and decides what is left out."""

import re
from collections.abc import Iterable, Sequence

from app.engine.models import AnalysisResult, InputType, RiskClass
from app.reports.model import (
    Authentication,
    CheckItem,
    EmailDetails,
    EmailReport,
    EvidenceItem,
    FileItem,
    LinkItem,
    NoteItem,
    ReportedFinding,
    ReportedResult,
    Status,
    VerdictItem,
    VerifiedSignature,
)

# Links, files and verdicts shown per email. An attacker decides how many links an email has.
MAX_LINKS = 25
MAX_FILES = 25
MAX_VERDICTS = 10
MAX_ADDRESSES = 10
# Lengths over the whole report, in characters, with every line break counted as a full line.
EMAIL_ROOM = 900_000
NOTE_ROOM = 300_000
_LINE = 80
# Letters beyond the European alphabets, which take eight characters each in the PDF.
_WIDE = re.compile("[\u0590-\u1dff\u2c00-\U0010ffff]")

ABOUT = (
    "The verdict is advice from published rules. An attacker can read them and write around them.",
    "The score counts rule points from 0 to 100. It is not a probability.",
    "“Unknown” and “not checked” mean neither malicious nor safe.",
    "Web addresses are changed so that nobody opens them by accident: hxxps://example[.]com stands "
    "for a real address. Invisible or direction-changing characters appear as codes, such as "
    "[U+202E]. The PDF also shows letters that its font does not have this way.",
    "Left out on purpose: the recipients in the To field, the text of the emails except for the "
    "short passages that are evidence, and who can read this case. A recipient's name or address "
    "can still appear inside the evidence.",
)
ADVICE = {
    RiskClass.LOW: (
        "Low means the rules found little or nothing. It does not mean the email is safe."
    ),
    RiskClass.MEDIUM: "Check the evidence before anyone acts on this email.",
    RiskClass.HIGH: "Treat it as phishing until the sender is confirmed another way.",
    RiskClass.CRITICAL: "Treat it as phishing. Do not open its links or files.",
    RiskClass.INSUFFICIENT_EVIDENCE: (
        "Too little could be checked. This does not mean the email is safe."
    ),
}
STATUS_WORDS: dict[Status, str] = {
    "NEW": "New",
    "UNDER_REVIEW": "Under review",
    "REVIEWED": "Reviewed",
    "CLOSED": "Closed",
}


def details_of(result: AnalysisResult, given: Sequence[VerdictItem]) -> EmailDetails:
    auth = result.authentication
    # Links and files that a rule reacted to come first, so a cut never hides them behind others.
    links = sorted(result.urls, key=lambda u: not u.rule_ids)
    files = sorted(result.attachments, key=lambda a: not a.rule_ids)
    return EmailDetails(
        findings=tuple(
            ReportedFinding(
                number=i,
                evidence=tuple(EvidenceItem(label=e.label, value=e.value) for e in f.evidence),
                **f.model_dump(
                    include={
                        "rule_id", "category", "severity", "confidence", "points", "title",
                        "description", "recommended_action", "innocent_explanations", "source",
                    }
                ),
            )
            for i, f in enumerate(result.findings, 1)
        ),
        authentication=Authentication(
            verified_dkim=tuple(
                VerifiedSignature(status=s.status, domain=s.domain, aligned=s.aligned, note=s.note)
                for s in auth.signatures
            ),
            reported_by_headers=tuple(
                ReportedResult(method=r.method, status=r.status, detail=r.detail)
                for r in auth.reported
            ),
            reporting_server=auth.reporting_server,
            reporting_server_trusted=auth.reported_trusted,
            notes=auth.notes,
        )
        if result.input_type is InputType.EMAIL
        else None,
        links=tuple(
            LinkItem(
                address=u.defanged, shown_as=u.display_text, found_in=u.source, rule_ids=u.rule_ids
            )
            for u in links[:MAX_LINKS]
        ),
        links_left_out=max(0, len(links) - MAX_LINKS),
        files=tuple(
            FileItem(
                name=a.filename,
                declared_type=a.declared_type,
                detected_type=a.detected_type,
                size=a.size,
                sha256=a.sha256,
                rule_ids=a.rule_ids,
            )
            for a in files[:MAX_FILES]
        ),
        files_left_out=max(0, len(files) - MAX_FILES),
        checks=tuple(
            CheckItem(category=c.category, state=c.state, note=c.note) for c in result.checks
        ),
        limitations=tuple(n.message for n in (*result.warnings, *result.limitations)),
        verdicts=tuple(given[:MAX_VERDICTS]),
        verdicts_left_out=max(0, len(given) - MAX_VERDICTS),
    )  # fmt: skip


def addresses(shown: Sequence[str]) -> tuple[str, ...]:
    more = len(shown) - MAX_ADDRESSES
    return (*shown[:MAX_ADDRESSES], *([f"and {more} more"] if more > 0 else []))


def _length(item: EmailReport | NoteItem) -> int:
    dumped = item.model_dump_json()
    return len(dumped) + _LINE * dumped.count("\\n") + 7 * len(_WIDE.findall(dumped))


def fit_emails(emails: Iterable[EmailReport]) -> tuple[tuple[EmailReport, ...], tuple[str, ...]]:
    """Every email keeps its place and its class. Details that no longer fit are left out."""
    kept: list[EmailReport] = []
    used = short = 0
    for email in emails:
        length = _length(email)
        if used + length > EMAIL_ROOM:
            short += 1
            kept.append(email.model_copy(update={"details": None}))
        else:
            used += length
            kept.append(email)
    if not short:
        return tuple(kept), ()
    return tuple(kept), (
        f"The findings, links, files and verdicts of {_count(short, 'email')} are left out, "
        "because the report would be too long. Open these analyses in PhishGuard.",
    )


def fit_notes(notes: Sequence[NoteItem]) -> tuple[tuple[NoteItem, ...], tuple[str, ...]]:
    """The newest notes stay, because they hold the conclusions."""
    used = kept = 0
    for note in reversed(notes):
        used += _length(note)
        if used > NOTE_ROOM:
            break
        kept += 1
    cut = len(notes) - kept
    if not cut:
        return tuple(notes), ()
    return tuple(notes[cut:]), (
        f"{_count(cut, 'note')} left out, oldest first, because the report would be too long. "
        "Read the whole case in PhishGuard.",
    )


def _count(number: int, what: str) -> str:
    return f"1 {what}" if number == 1 else f"{number} {what}s"


def describe(action: str, person: str | None, before: Status | None, after: Status | None) -> str:
    """The same words as on the page of the case."""
    if action == "assigned":
        return f"assigned the case to {person or 'someone'}"
    if action == "status_changed" and before and after:
        return f"moved the case from {STATUS_WORDS[before]} to {STATUS_WORDS[after]}"
    return _CHANGES[action]


_CHANGES = {
    "created": "opened the case",
    "renamed": "changed the title",
    "unassigned": "removed the assignee",
    "status_changed": "changed the status",
    "analysis_added": "added an email",
    "analysis_removed": "removed an email from the case",
    "analysis_deleted": "deleted the analysis of an email",
    "analysis_expired": "deleted an analysis that was past its storage limit",
}
# Sharing is missing on purpose. Notes are in the report themselves.
HISTORY = frozenset({"assigned", *_CHANGES})
