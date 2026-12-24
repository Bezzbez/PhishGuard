"""Numbers for the dashboard, counted from saved analyses only. Days are in UTC.

Deleted and expired analyses are gone from every number.
"""

import uuid
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import ColumnElement, exists, func, select
from sqlalchemy.orm import Session

from app.db.models import Analysis, Case, CaseStatus, FindingRow, UrlRow, Verdict
from app.engine.models import Category, RiskClass
from app.engine.scoring.catalog import CATALOG
from app.services import analyses, audit, cases, verdicts
from app.services.auth import CurrentUser
from app.services.cases import CaseFilters, Summary
from app.services.errors import InvalidError
from app.services.verdicts import Agreement

DEFAULT_DAYS = 30
MAX_DAYS = 3660
TOP = 8
OPEN_CASES = 5
# The chart draws single emails up to this number. A narrow page changes to bars earlier.
MAX_LINES = 300
FLAGGED = (RiskClass.CRITICAL, RiskClass.HIGH)
_OPEN = [CaseStatus.NEW, CaseStatus.UNDER_REVIEW, CaseStatus.REVIEWED]


@dataclass(frozen=True)
class Period:
    first_day: date
    last_day: date

    @property
    def days(self) -> int:
        return (self.last_day - self.first_day).days + 1


@dataclass(frozen=True)
class Column:
    """One column of the chart: a day, a week from Monday or a month, cut to the period."""

    first_day: date
    last_day: date
    counts: dict[RiskClass, int]


@dataclass(frozen=True)
class Line:
    """One email in the chart. Nothing that it says, only how it was rated."""

    id: uuid.UUID
    day: date
    risk_class: RiskClass
    score: int
    decided: bool


@dataclass(frozen=True)
class RuleCount:
    rule_id: str
    title: str
    category: Category | None
    emails: int


@dataclass(frozen=True)
class DomainCount:
    # Defanged.
    domain: str
    emails: int


@dataclass(frozen=True)
class Stats:
    period: Period
    unit: str
    counts: dict[RiskClass, int]
    columns: list[Column]
    rules: list[RuleCount]
    authentication: list[RuleCount]
    attachments: list[RuleCount]
    domains: list[DomainCount]
    agreement: Agreement


@dataclass(frozen=True)
class OpenCases:
    """As they are now, whatever period the rest shows."""

    counts: dict[CaseStatus, int]
    recent: list[Summary]


def period(first_day: date | None, last_day: date | None) -> Period:
    last = last_day or datetime.now(UTC).date()
    try:
        first = first_day or last - timedelta(days=DEFAULT_DAYS - 1)
    except OverflowError:
        raise InvalidError("Choose a later last day.") from None
    if first > last:
        raise InvalidError("The first day must not be after the last day.")
    chosen = Period(first, last)
    if chosen.days > MAX_DAYS:
        raise InvalidError("Choose a period of at most ten years.")
    return chosen


def _empty() -> dict[RiskClass, int]:
    return dict.fromkeys(RiskClass, 0)


def _unit(days: int) -> str:
    return "day" if days <= 92 else "week" if days <= 183 else "month"


def _start(day: date, unit: str) -> date:
    if unit == "week":
        return day - timedelta(days=day.weekday())
    return day.replace(day=1) if unit == "month" else day


def _columns(daily: dict[tuple[date, RiskClass], int], chosen: Period) -> list[Column]:
    """Every column of the period, also those without an email."""
    unit = _unit(chosen.days)
    columns: list[Column] = []
    start: date | None = None
    for i in range(chosen.days):
        day = chosen.first_day + timedelta(days=i)
        if _start(day, unit) != start:
            start = _start(day, unit)
            columns.append(Column(day, day, _empty()))
        last = columns[-1]
        counts = {risk: n + daily.get((day, risk), 0) for risk, n in last.counts.items()}
        columns[-1] = Column(last.first_day, day, counts)
    return columns


def _rules(db: Session, inside: ColumnElement[bool]) -> list[RuleCount]:
    emails = func.count(FindingRow.analysis_id.distinct())
    rows = db.execute(
        select(FindingRow.rule_id, func.max(FindingRow.data["title"].astext), emails)
        .join(Analysis, Analysis.id == FindingRow.analysis_id)
        .where(inside)
        .group_by(FindingRow.rule_id)
        .order_by(emails.desc(), FindingRow.rule_id)
    )
    # A rule of an older version may be missing from the catalog.
    return [
        RuleCount(rule_id, title, CATALOG[rule_id].category if rule_id in CATALOG else None, count)
        for rule_id, title, count in rows
    ]


def _domains(db: Session, inside: ColumnElement[bool]) -> list[DomainCount]:
    """Domains of links that triggered a rule, in emails rated High or Critical."""
    emails = func.count(UrlRow.analysis_id.distinct())
    rows = db.execute(
        select(UrlRow.registered_domain, emails)
        .join(Analysis, Analysis.id == UrlRow.analysis_id)
        .where(
            inside,
            Analysis.risk_class.in_([r.value for r in FLAGGED]),
            UrlRow.registered_domain != "",
            func.jsonb_array_length(UrlRow.data["rule_ids"]) > 0,
        )
        .group_by(UrlRow.registered_domain)
        .order_by(emails.desc(), UrlRow.registered_domain)
        .limit(TOP)
    )
    return [DomainCount(domain, count) for domain, count in rows]


def collect(db: Session, chosen: Period) -> Stats:
    inside = analyses.between(chosen.first_day, chosen.last_day)
    day = func.date(func.timezone("UTC", Analysis.created_at))
    daily = {
        (when, RiskClass(risk)): count
        for when, risk, count in db.execute(
            select(day, Analysis.risk_class, func.count())
            .where(inside)
            .group_by(day, Analysis.risk_class)
        )
    }
    counts = _empty()
    for (_, risk), count in daily.items():
        counts[risk] += count
    rules = _rules(db, inside)
    return Stats(
        period=chosen,
        unit=_unit(chosen.days),
        counts=counts,
        columns=_columns(daily, chosen),
        rules=rules[:TOP],
        authentication=[r for r in rules if r.category is Category.AUTHENTICATION][:TOP],
        attachments=[r for r in rules if r.category is Category.ATTACHMENTS][:TOP],
        domains=_domains(db, inside),
        agreement=verdicts.agreement(db, inside),
    )


def lines(db: Session, stats: Stats) -> list[Line] | None:
    """Every email of the period, oldest first. None when the chart shows bars anyway."""
    if stats.unit != "day" or sum(stats.counts.values()) > MAX_LINES:
        return None
    day = func.date(func.timezone("UTC", Analysis.created_at))
    decided = exists().where(Verdict.analysis_id == Analysis.id)
    rows = db.execute(
        select(Analysis.id, day, Analysis.risk_class, Analysis.score, decided)
        .where(analyses.between(stats.period.first_day, stats.period.last_day))
        .order_by(Analysis.created_at, Analysis.id)
    )
    return [Line(id_, when, RiskClass(risk), score, done) for id_, when, risk, score, done in rows]


def open_cases(db: Session, user: CurrentUser) -> OpenCases:
    found = Counter(db.scalars(select(Case.status).where(cases.visible_to(user))))
    recent, _ = cases.search(db, user, CaseFilters(status=_OPEN), 0, OPEN_CASES)
    return OpenCases({status: found[status] for status in _OPEN}, recent)


def export_csv(db: Session, user: CurrentUser, chosen: Period) -> Iterator[str]:
    """One table for all numbers: what is counted, its name, the days and the count."""
    stats = collect(db, chosen)
    audit.record(db, "stats.exported", actor=user.id)
    db.commit()
    whole = (chosen.first_day, chosen.last_day)
    rows: list[tuple[object, ...]] = [
        ("emails by class", risk, *whole, count) for risk, count in stats.counts.items()
    ]
    rows += [
        (f"emails by {stats.unit} and class", risk, c.first_day, c.last_day, count)
        for c in stats.columns
        for risk, count in c.counts.items()
    ]
    rows += [("emails with rule", r.rule_id, *whole, r.emails) for r in stats.rules]
    rows += [("authentication", r.rule_id, *whole, r.emails) for r in stats.authentication]
    rows += [("attachments", r.rule_id, *whole, r.emails) for r in stats.attachments]
    rows += [("suspicious link domain", d.domain, *whole, d.emails) for d in stats.domains]
    a = stats.agreement
    for name, count in (
        ("judged", a.judged),
        ("agreed", a.agreed),
        ("missed phishing", a.missed),
        ("false alarms", a.false_alarms),
        ("not sure", a.unsure),
    ):
        rows.append(("analyst verdicts", name, *whole, count))
    # The mark at the start tells Excel that the file is UTF-8.
    yield "\ufeffwhat,name,first_day,last_day,emails\r\n"
    for row in rows:
        yield ",".join(analyses._cell(v) for v in row) + "\r\n"
