"""How the detection works and how good it is: the rules, and what was measured."""

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.api.analyses import Reader
from app.api.deps import Db
from app.db.models import Role
from app.engine.config import load_config
from app.engine.models import Category, ScoreThresholds, Severity
from app.engine.scoring.catalog import CATALOG
from app.services import rules
from app.services.quality import Quality, load_quality

router = APIRouter(prefix="/api/v1")


class RuleUseOut(BaseModel):
    """Counts emails. A verdict is about the whole email, never about one rule."""

    emails: int = Field(description="Saved emails in which the rule matched")
    judged: int = Field(description="Those with a verdict of a person. The newest one counts")
    unsure: int
    missed: int = Field(description="A person said phishing, but the email was not flagged")
    false_alarms: int = Field(description="A person said harmless or spam, but it was flagged")


class RuleOut(BaseModel):
    id: str
    category: Category
    title: str
    description: str
    action: str
    innocent: list[str] = Field(description="Harmless reasons why the rule can match")
    weight: float = Field(description="Points before the limit of the category")
    severity: Severity
    use: RuleUseOut | None = Field(description="Null for viewers, who cannot read every email")


class RulesOut(BaseModel):
    version: str
    thresholds: ScoreThresholds
    category_limits: dict[Category, float] = Field(description="The most points of each category")
    emails: int | None = Field(description="Saved emails of any rules version. Null for viewers")
    rules: list[RuleOut]


class QualityOut(Quality):
    current_rules: str
    current_measured: bool = Field(description="Whether a test below used the current rules")


@router.get("/rules")
def list_rules(db: Db, user: Reader) -> RulesOut:
    config = load_config()
    total, used = (None, None) if user.role is Role.VIEWER else rules.use(db)
    return RulesOut(
        version=config.version,
        thresholds=ScoreThresholds(**config.thresholds.model_dump()),
        category_limits=config.category_caps,
        emails=total,
        rules=[
            RuleOut(
                id=rule_id,
                category=info.category,
                title=info.title,
                description=info.description,
                action=info.action,
                innocent=list(info.innocent),
                weight=config.rules[rule_id].weight,
                severity=config.rules[rule_id].severity,
                use=None
                if used is None
                else RuleUseOut.model_validate(
                    used.get(rule_id, rules.RuleUse()), from_attributes=True
                ),
            )
            for rule_id, info in CATALOG.items()
        ],
    )


@router.get("/quality")
def read_quality(user: Reader) -> QualityOut:
    quality, version = load_quality(), load_config().version
    return QualityOut(
        **dict(quality),
        current_rules=version,
        current_measured=any(test.rules_version == version for test in quality.tests),
    )
