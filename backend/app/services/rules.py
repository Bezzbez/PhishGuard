"""How often each rule matched, and what people decided about those emails."""

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Analysis, FindingRow, Verdict, VerdictKind
from app.services.verdicts import FALSE_ALARM, MISSED, NEWEST


@dataclass(frozen=True)
class RuleUse:
    """Counts emails, not matches. The verdict is about the whole email, never about one rule."""

    emails: int = 0
    judged: int = 0
    unsure: int = 0
    missed: int = 0
    false_alarms: int = 0


def use(db: Session) -> tuple[int, dict[str, RuleUse]]:
    """The number of saved analyses, and the use of every rule that matched at least once."""
    fired = select(FindingRow.analysis_id, FindingRow.rule_id).distinct().subquery()
    rows = db.execute(
        select(
            fired.c.rule_id,
            func.count(),
            func.count(Verdict.id),
            func.count().filter(Verdict.kind == VerdictKind.UNSURE),
            func.count().filter(MISSED),
            func.count().filter(FALSE_ALARM),
        )
        .select_from(fired)
        .join(Analysis, Analysis.id == fired.c.analysis_id)
        .outerjoin(Verdict, (Verdict.analysis_id == Analysis.id) & NEWEST)
        .group_by(fired.c.rule_id)
    )
    found = {rule_id: RuleUse(*counts) for rule_id, *counts in rows}
    return db.scalar(select(func.count()).select_from(Analysis)) or 0, found
