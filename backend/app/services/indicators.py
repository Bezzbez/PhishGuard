"""Domains, links, senders and files that were seen in analyses.

How values are written, so that equal things have equal values:
- domain and url: defanged, exactly as in the result. A link to an IP address gives a domain
  entry too, because the address is what several emails have in common.
- sender: the address of From and Reply-To in lower case, without the name beside it.
- file: the SHA-256 of an attachment. Pictures inside the text are left out, because a logo or a
  signature would connect unrelated emails.

The person who received the email is not an indicator. Their address, their organization's domain
and senders from that domain are not stored. Links often carry the recipient's address, so it is
replaced by [recipient]. This also makes the same link equal in emails to different people. The
host of a link stays as it is: in `example.com.evil.test` it belongs to the attacker.
"""

import base64
import hashlib
import re
import uuid
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, NamedTuple
from urllib.parse import unquote

from sqlalchemy import (
    ColumnElement,
    Select,
    Subquery,
    Uuid,
    delete,
    distinct,
    exists,
    func,
    literal,
    or_,
    select,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import SQLCoreOperations

from app.db.models import (
    Analysis,
    Case,
    CaseAnalysis,
    Classification,
    Indicator,
    IndicatorKind,
    IndicatorSighting,
    User,
)
from app.engine.config import load_config
from app.engine.defang import defang_url
from app.engine.domains import is_ip, registered_domain, to_unicode, within
from app.engine.models import AnalysisResult, UrlInfo
from app.engine.urls.extract import split_url
from app.services import allowlist, analyses, audit, cases
from app.services.allowlist import refang, shared_services
from app.services.analyses import EXPORT_LIMIT, _cell, _storable
from app.services.auth import CurrentUser
from app.services.errors import NotFoundError
from app.services.searching import like

RECIPIENT = "[recipient]"
SHOWN_EMAILS = 50
SHOWN_CASES = 20
SEEN_SHOWN = 20
SEEN_EXAMPLES = 3

_BAD = (Classification.MALICIOUS.value, Classification.SUSPICIOUS.value)
# Any number, as long as nothing else in PhishGuard uses it.
_LOCK = 7_231_004
_ADDRESS = re.compile(r"[^\s<>@]{1,128}@[^\s<>@]{1,253}")
_CHUNKS = (re.compile(r"[A-Za-z0-9+_-]{12,}={0,2}"), re.compile(r"[A-Za-z0-9+/_-]{12,}={0,2}"))
_AUTHORITY = re.compile(r"(?s)([a-z][a-z0-9+.-]*:[/\\]*)?([^/?#\\]*)(.*)", re.IGNORECASE)


class Found(NamedTuple):
    kind: str
    value: str

    @property
    def digest(self) -> bytes:
        return hashlib.sha256(f"{self.kind}\0{self.value}".encode()).digest()


# --- What to store ---


def _address(shown: str) -> str:
    """The bare address in `Ann <ann@example.com>`, or nothing when it was cut off."""
    text = shown.rpartition("<")[2].removesuffix(">") if shown.endswith(">") else shown
    return text.lower() if _ADDRESS.fullmatch(text) else ""


def _owner(host: str) -> str:
    """One spelling for a registered domain: not defanged, not in punycode."""
    return registered_domain(to_unicode(refang(host).lower()))


def _addresses(shown: Iterable[str]) -> set[str]:
    return {a for s in shown if (a := _address(s))}


def _recipients(result: AnalysisResult) -> tuple[set[str], set[str]]:
    """Addresses of the people who received the email, and the domains of their organizations."""
    addresses = _addresses(result.email.to) | {a.lower() for a in result.recipients}
    domains: set[str] = set()
    # Results that were saved do not name everybody, but findings name some of them.
    for finding in result.findings:
        for item in finding.evidence:
            if item.label.startswith("Recipient's address"):
                addresses |= _addresses([item.value])
            elif item.label == "Recipient's domain":
                domains.add(_owner(item.value))
    domains |= {_owner(a.rpartition("@")[2]) for a in addresses}
    # Nobody owns gmail.com just because they have a mailbox there.
    return addresses, {d for d in domains if "." in d} - shared_services()


def _spelled(text: str) -> str:
    """A pattern for text inside a defanged link, where any character can be percent-encoded."""

    def one(char: str) -> str:
        plain = r"(?:\[\.\]|\.)" if char == "." else re.escape(char)
        codes = {"".join(f"%{b:02x}" for b in c.encode()) for c in (char, char.upper())}
        return f"(?:{'|'.join([plain, *sorted(codes)])})"

    return "".join(one(c) for c in text)


def _without_recipient(url: str, addresses: set[str], domains: set[str]) -> str:
    """The link with the recipient cut out, or nothing when that did not work."""

    def names_someone(text: str) -> bool:
        return any(a in text for a in addresses)

    def packed(match: re.Match[str]) -> str:
        text = match[0].rstrip("=").replace("+", "-").replace("/", "_")
        text = text[:-1] if len(text) % 4 == 1 else text
        decoded = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4)).lower()
        return RECIPIENT if names_someone(decoded.decode("latin-1")) else match[0]

    def clean(text: str) -> str:
        plain = refang(unquote(text)).lower()
        for known in sorted(addresses | domains, key=lambda k: (-len(k), k)):
            if known in plain:
                # A domain must stand alone. `%3D` before it is an equals sign, not a letter.
                edge = "" if known in addresses else r"(?:(?<![\w-])|(?<=%[0-9a-f]{2}))"
                pattern = edge + _spelled(known) + (r"(?![\w-])" if edge else "")
                text = re.sub(pattern, RECIPIENT, text, flags=re.IGNORECASE)
        for chunk in _CHUNKS:
            text = chunk.sub(packed, text)
        return text

    match = _AUTHORITY.fullmatch(url)
    if match is None:
        return ""
    scheme, authority, rest = match[1] or "", match[2], match[3]
    userinfo, at, host = authority.rpartition("@")
    cleaned = f"{scheme}{clean(userinfo)}{at}{host}{clean(rest)}"
    left = cleaned
    for _ in range(3):
        left = unquote(left)
    return "" if names_someone(refang(left).lower()) else cleaned


def _links(urls: Iterable[UrlInfo], addresses: set[str], domains: set[str]) -> Iterator[Found]:
    for url in urls:
        owner = _owner(url.registered_domain)
        # Without a dot it is a name inside a private network.
        if not owner or owner in domains or not ("." in owner or is_ip(owner)):
            continue
        yield Found(IndicatorKind.DOMAIN, url.registered_domain)
        if value := _without_recipient(url.defanged, addresses, domains):
            yield Found(IndicatorKind.URL, value)


def found_in(result: AnalysisResult) -> list[Found]:
    """Everything worth remembering, each once, in the order in which it must be saved."""
    addresses, domains = _recipients(result)
    found = set(_links(result.urls, addresses, domains))
    for sender in _addresses((*result.email.from_, *result.email.reply_to)):
        if sender not in addresses and _owner(sender.rpartition("@")[2]) not in domains:
            found.add(Found(IndicatorKind.SENDER, sender))
    for item in result.attachments:
        picture = item.detected_type.endswith(" image") and item.detected_type != "SVG image"
        if item.size and not (item.inline and picture and not item.rule_ids):
            found.add(Found(IndicatorKind.FILE, item.sha256))
    storable = {Found(f.kind, _storable(f.value)) for f in found}
    return sorted(storable, key=lambda f: f.digest)


def record(db: Session, analysis: Analysis, result: AnalysisResult) -> None:
    """Called when an analysis is saved, in the same transaction."""
    found = found_in(result)
    if not found:
        return
    # Keeps forget_unseen away until these rows have their sighting. Workers do not block
    # each other with it.
    db.execute(select(func.pg_advisory_xact_lock_shared(_LOCK)))
    # Always in the order of the digest. Two workers with the same new rows then wait for each
    # other in one direction only, never in a circle.
    db.execute(
        insert(Indicator).on_conflict_do_nothing(index_elements=[Indicator.digest]),
        [{"id": uuid.uuid4(), "digest": f.digest, "kind": f.kind, "value": f.value} for f in found],
    )
    rows = select(Indicator.id, literal(analysis.id, Uuid)).where(
        Indicator.digest.in_([f.digest for f in found])
    )
    db.execute(insert(IndicatorSighting).from_select(["indicator_id", "analysis_id"], rows))


def forget_unseen(db: Session) -> None:
    """Called once an hour by the worker, after old analyses were deleted."""
    db.execute(select(func.pg_advisory_xact_lock(_LOCK)))
    db.execute(
        delete(Indicator).where(
            Indicator.classification == Classification.UNKNOWN,
            ~exists().where(IndicatorSighting.indicator_id == Indicator.id),
        )
    )
    db.commit()


# --- Lists ---


@dataclass(frozen=True)
class IndicatorFilters:
    text: str = ""
    kinds: list[IndicatorKind] = field(default_factory=list)
    classifications: list[Classification] = field(default_factory=list)
    repeated: bool = False


type Sort = Literal["last_seen", "first_seen", "emails"]


@dataclass(frozen=True)
class Seen:
    """An indicator and how often it was seen. The same file examined twice is one email."""

    indicator: Indicator
    classified_by: str | None
    emails: int
    first_seen: datetime | None
    last_seen: datetime | None


@dataclass(frozen=True)
class Details:
    seen: Seen
    analyses: list[tuple[Analysis, str]]
    cases: list[Case]


@dataclass(frozen=True)
class Shared:
    """What one email has in common with others. Counts and dates are those of the others."""

    items: list[Details]
    total: int
    # Seen elsewhere, but trusted or so common that it says nothing.
    left_out: int
    # How many indicators this email has. None are stored for emails examined by older versions.
    compared: int


type Rows = Select[Indicator, str, int, datetime, datetime]


def _rows(*which: ColumnElement[bool]) -> tuple[Rows, Subquery]:
    """All indicators, with how often each was seen in the analyses that `which` selects."""
    seen = (
        select(
            IndicatorSighting.indicator_id,
            func.count(distinct(Analysis.sha256)).label("emails"),
            func.min(Analysis.created_at).label("first_seen"),
            func.max(Analysis.created_at).label("last_seen"),
        )
        .join(Analysis, Analysis.id == IndicatorSighting.analysis_id)
        .where(*which)
        .group_by(IndicatorSighting.indicator_id)
        .subquery()
    )
    query = (
        select(
            Indicator,
            User.name,
            func.coalesce(seen.c.emails, 0),
            seen.c.first_seen,
            seen.c.last_seen,
        )
        .outerjoin(seen, seen.c.indicator_id == Indicator.id)
        .outerjoin(User, User.id == Indicator.classified_by_id)
    )
    return query, seen


def _filtered(user: CurrentUser, filters: IndicatorFilters) -> tuple[Rows, Subquery]:
    query, seen = _rows(analyses.visible_to(user))
    if text := filters.text.strip():
        # Links and domains are stored defanged. Accept them typed either way.
        plain = refang(text)
        spellings = {text, plain, defang_url(plain)}
        query = query.where(or_(*(Indicator.value.ilike(like(s)) for s in sorted(spellings))))
    if filters.kinds:
        query = query.where(Indicator.kind.in_([k.value for k in filters.kinds]))
    if filters.classifications:
        query = query.where(
            Indicator.classification.in_([c.value for c in filters.classifications])
        )
    if filters.repeated:
        query = query.where(seen.c.emails > 1)
    return query, seen


def _order(seen: Subquery, sort: Sort) -> tuple[SQLCoreOperations[Any], ...]:
    columns = {
        "last_seen": (seen.c.last_seen,),
        "first_seen": (seen.c.first_seen,),
        "emails": (seen.c.emails, seen.c.last_seen),
    }[sort]
    return (*(c.desc().nulls_last() for c in columns), Indicator.value, Indicator.id)


def search(
    db: Session, user: CurrentUser, filters: IndicatorFilters, sort: Sort, offset: int, limit: int
) -> tuple[list[Seen], int]:
    query, seen = _filtered(user, filters)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.execute(query.order_by(*_order(seen, sort)).offset(offset).limit(limit))
    return [Seen(*row) for row in rows], total


def _emails(
    db: Session, user: CurrentUser, ids: list[uuid.UUID], each: int, without: str | None = None
) -> dict[uuid.UUID, list[tuple[Analysis, str]]]:
    """The newest emails with each indicator. Of a file examined twice, only the newest result."""
    copies = (
        select(
            IndicatorSighting.indicator_id,
            Analysis.id,
            Analysis.created_at,
            func.row_number()
            .over(
                partition_by=(IndicatorSighting.indicator_id, Analysis.sha256),
                order_by=(Analysis.created_at.desc(), Analysis.id),
            )
            .label("copy"),
        )
        .join(Analysis, Analysis.id == IndicatorSighting.analysis_id)
        .where(IndicatorSighting.indicator_id.in_(ids), analyses.visible_to(user))
    )
    if without is not None:
        copies = copies.where(Analysis.sha256 != without)
    newest = copies.subquery()
    ranked = (
        select(
            newest.c.indicator_id,
            newest.c.id,
            func.row_number()
            .over(
                partition_by=newest.c.indicator_id,
                order_by=(newest.c.created_at.desc(), newest.c.id),
            )
            .label("place"),
        )
        .where(newest.c.copy == 1)
        .subquery()
    )
    rows = db.execute(
        select(ranked.c.indicator_id, Analysis, User.name)
        .join(Analysis, Analysis.id == ranked.c.id)
        .join(User, User.id == Analysis.submitter_id)
        .where(ranked.c.place <= each)
        .order_by(ranked.c.place)
    )
    found: dict[uuid.UUID, list[tuple[Analysis, str]]] = {}
    for indicator_id, analysis, name in rows:
        found.setdefault(indicator_id, []).append((analysis, name))
    return found


def _cases(
    db: Session, user: CurrentUser, ids: list[uuid.UUID], each: int, without: str | None = None
) -> dict[uuid.UUID, list[Case]]:
    """The newest cases that hold an email with each indicator."""
    links = (
        select(IndicatorSighting.indicator_id, CaseAnalysis.case_id)
        .join(CaseAnalysis, CaseAnalysis.analysis_id == IndicatorSighting.analysis_id)
        .join(Analysis, Analysis.id == IndicatorSighting.analysis_id)
        .where(IndicatorSighting.indicator_id.in_(ids))
        .distinct()
    )
    if without is not None:
        links = links.where(Analysis.sha256 != without)
    pairs = links.subquery()
    place = func.row_number().over(partition_by=pairs.c.indicator_id, order_by=Case.number.desc())
    ranked = (
        select(pairs.c.indicator_id, Case.id, place.label("place"))
        .join(Case, Case.id == pairs.c.case_id)
        .where(cases.visible_to(user))
        .subquery()
    )
    rows = db.execute(
        select(ranked.c.indicator_id, Case)
        .join(Case, Case.id == ranked.c.id)
        .where(ranked.c.place <= each)
        .order_by(Case.number.desc())
    )
    found: dict[uuid.UUID, list[Case]] = {}
    for indicator_id, case in rows:
        found.setdefault(indicator_id, []).append(case)
    return found


def details(db: Session, user: CurrentUser, indicator_id: uuid.UUID) -> Details:
    query, _ = _filtered(user, IndicatorFilters())
    row = db.execute(query.where(Indicator.id == indicator_id)).first()
    if row is None:
        raise _missing()
    emails = _emails(db, user, [indicator_id], SHOWN_EMAILS)
    held = _cases(db, user, [indicator_id], SHOWN_CASES)
    return Details(Seen(*row), emails.get(indicator_id, []), held.get(indicator_id, []))


def _missing() -> NotFoundError:
    return NotFoundError(
        "This indicator does not exist. It disappears when the last email with it is deleted."
    )


# --- What one email has in common with others ---


def _is_noise(indicator: Indicator, trusted: frozenset[str]) -> bool:
    """True when it is normal to see this in many emails, so a repeat says nothing."""
    # Someone looked at exactly this and warned about it. That counts more than a trusted domain.
    if indicator.classification in _BAD or indicator.kind == IndicatorKind.FILE:
        return False
    if indicator.kind == IndicatorKind.SENDER:
        return _owner(indicator.value.rpartition("@")[2]) in trusted
    config = load_config()
    known = trusted | {d for brand in config.brands for d in brand.domains}
    if indicator.kind == IndicatorKind.DOMAIN:
        return _owner(indicator.value) in known | shared_services()
    # Two emails with the same page on a hosting service or the same short link do say something.
    plain = re.sub(r"(?i)^(h|f)xx?(p|ps)(?=:)", _scheme, refang(indicator.value))
    host = to_unicode(split_url(plain)[2])
    return registered_domain(host) in known and not within(host, config.lists.free_hosting)


def _scheme(match: re.Match[str]) -> str:
    return ("htt" if match[1].lower() == "h" else "ft") + match[2]


def shared_with_others(db: Session, user: CurrentUser, analysis_id: uuid.UUID) -> Shared:
    """Indicators of an analysis that are also in other emails, or that somebody warned about."""
    analysis, _ = analyses.get(db, user, analysis_id)
    mine = select(IndicatorSighting.indicator_id).where(
        IndicatorSighting.analysis_id == analysis_id
    )
    query, others = _rows(
        IndicatorSighting.indicator_id.in_(mine),
        # The same file examined again is not another email.
        Analysis.sha256 != analysis.sha256,
        analyses.visible_to(user),
    )
    rows = db.execute(
        query.where(
            Indicator.id.in_(mine),
            or_(others.c.emails > 0, Indicator.classification.in_(_BAD)),
        )
    )
    trusted = allowlist.trusted_domains(db)
    everything = [Seen(*row) for row in rows]
    telling = [s for s in everything if not _is_noise(s.indicator, trusted)]
    telling.sort(key=_importance)
    shown = telling[:SEEN_SHOWN]
    ids = [s.indicator.id for s in shown]
    emails = _emails(db, user, ids, SEEN_EXAMPLES, analysis.sha256)
    held = _cases(db, user, ids, SEEN_EXAMPLES, analysis.sha256)
    return Shared(
        items=[
            Details(s, emails.get(s.indicator.id, []), held.get(s.indicator.id, [])) for s in shown
        ],
        total=len(telling),
        left_out=len(everything) - len(telling),
        compared=db.scalar(select(func.count()).select_from(mine.subquery())) or 0,
    )


_WARNING = {c: i for i, c in enumerate((*_BAD, "unknown", "benign"))}
# A file or a full link in common says more than a domain in common.
_PRECISION = {k: i for i, k in enumerate(("file", "url", "sender", "domain"))}


def _importance(seen: Seen) -> tuple[int, int, int, str]:
    i = seen.indicator
    return _WARNING[i.classification], _PRECISION[i.kind], -seen.emails, i.value


# --- Changes and export ---


def classify(
    db: Session,
    user: CurrentUser,
    indicator_id: uuid.UUID,
    classification: Classification,
    reason: str,
) -> None:
    indicator = db.get(Indicator, indicator_id, with_for_update=True)
    if indicator is None:
        raise _missing()
    before = indicator.classification
    if (before, indicator.reason) != (classification, reason):
        indicator.classification, indicator.reason = classification.value, reason
        indicator.classified_by_id, indicator.classified_at = user.id, func.now()
        audit.record(
            db,
            "indicator.classified",
            actor=user.id,
            subject=("indicator", indicator_id),
            before=before,
            after=classification.value,
        )
    db.commit()


def export_csv(
    db: Session, user: CurrentUser, filters: IndicatorFilters, sort: Sort
) -> Iterator[str]:
    query, seen = _filtered(user, filters)
    rows = db.execute(query.order_by(*_order(seen, sort)).limit(EXPORT_LIMIT)).all()
    audit.record(db, "indicator.exported", actor=user.id, count=str(len(rows)))
    db.commit()
    columns = ("kind", "value", "classification", "reason", "classified_by", "emails_seen_here",
               "first_seen_here", "last_seen_here")  # fmt: skip
    # The mark at the start tells Excel that the file is UTF-8.
    yield "\ufeff" + ",".join(columns) + "\r\n"
    for i, name, emails, first, last in rows:
        values = (
            i.kind, i.value, i.classification, i.reason, name or "", emails,
            first.isoformat(timespec="seconds") if first else "",
            last.isoformat(timespec="seconds") if last else "",
        )  # fmt: skip
        yield ",".join(_cell(v) for v in values) + "\r\n"
