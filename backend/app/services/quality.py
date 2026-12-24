"""What was measured about the detection, and the decision about machine learning.

The numbers are part of the program, because they describe its rules and not the emails of
one installation.
"""

import tomllib
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field

from app.engine.models import Frozen, RiskClass


class Measured(Frozen):
    name: str
    flagged: int = Field(ge=0, description="Rated High or Critical")
    emails: int = Field(gt=0)
    interval: tuple[float, float] = Field(
        description="95% interval of the share, if the emails were independent and typical"
    )


class QualityTest(Measured):
    id: str
    kind: Literal["phishing", "normal"]
    independent: bool = Field(description="Nobody used these emails to write or tune the rules")
    rules_version: str
    about: str


class Targets(Frozen):
    recall: float = Field(description="At least this share of phishing should be flagged")
    false_alarms: float = Field(description="At most this share of normal mail may be flagged")


class Reason(Frozen):
    title: str
    text: str


class Requirement(Frozen):
    need: str
    met: Literal["yes", "partly", "no"]
    today: str


class Decision(Frozen):
    go: bool
    decided_on: date
    subject: str
    meaning: str
    reasons: tuple[Reason, ...]
    requirements: tuple[Requirement, ...]


class Quality(Frozen):
    targets: Targets
    tests: tuple[QualityTest, ...]
    ratings: dict[RiskClass, int] = Field(description="All emails of the first test")
    languages: tuple[Measured, ...] = Field(description="The first test, split by language")
    decision: Decision


@lru_cache(maxsize=1)
def load_quality() -> Quality:
    path = Path(__file__).parents[1] / "quality.toml"
    return Quality.model_validate(tomllib.loads(path.read_text(encoding="utf-8")))
