"""Loads the versioned rule configuration."""

import tomllib
from functools import lru_cache
from pathlib import Path

from pydantic import Field

from app.engine.models import Category, Frozen, Severity


class RuleConfig(Frozen):
    weight: float = Field(ge=0, le=100)
    severity: Severity


class Thresholds(Frozen):
    medium: float
    high: float
    critical: float


class Scoring(Frozen):
    group_residual: float = Field(ge=0, le=1)
    critical_min_strong_categories: int = Field(ge=1)
    verified_sender_factor: float = Field(ge=0, le=1)
    verified_sender_rules: frozenset[str]


class Lists(Frozen):
    freemail: frozenset[str]
    shorteners: frozenset[str]
    free_hosting: frozenset[str]


class Brand(Frozen):
    name: str
    names: tuple[str, ...]
    label: str
    domains: frozenset[str]


class EngineConfig(Frozen):
    version: str
    thresholds: Thresholds
    scoring: Scoring
    category_caps: dict[Category, float]
    rules: dict[str, RuleConfig]
    lists: Lists
    brands: tuple[Brand, ...]


@lru_cache(maxsize=1)
def load_config() -> EngineConfig:
    path = Path(__file__).with_name("rules.toml")
    return EngineConfig.model_validate(tomllib.loads(path.read_text(encoding="utf-8")))
