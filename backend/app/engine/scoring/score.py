"""Turns rule hits into a score and a risk class."""

from app.engine.config import EngineConfig
from app.engine.models import Category, CategoryScore, Finding, Hit, RiskClass, Severity
from app.engine.scoring.catalog import CATALOG


def build_findings(
    hits: list[Hit], config: EngineConfig, *, sender_verified: bool = False
) -> list[Finding]:
    """One finding per rule, with points after grouping and category caps."""
    merged: dict[str, Hit] = {}
    extra: dict[str, int] = {}
    for hit in hits:
        first = merged.setdefault(hit.rule_id, hit)
        # The same rule firing on 30 links is one finding. Keep three examples.
        if first is not hit:
            extra[hit.rule_id] = extra.get(hit.rule_id, 0) + 1
            if extra[hit.rule_id] <= 2:
                merged[hit.rule_id] = first.model_copy(
                    update={"evidence": (*first.evidence, *hit.evidence)}
                )

    # Highest weight first, then by name, so that equal inputs give equal output.
    ordered = sorted(merged, key=lambda r: (-config.rules[r].weight, r))
    eased = config.scoring.verified_sender_rules if sender_verified else frozenset()
    seen_groups: set[str] = set()
    points: dict[str, float] = {}
    for rule_id in ordered:
        group = CATALOG[rule_id].group
        weight = config.rules[rule_id].weight
        points[rule_id] = weight * (config.scoring.group_residual if group in seen_groups else 1)
        if rule_id in eased:
            points[rule_id] *= config.scoring.verified_sender_factor
        seen_groups.add(group)
    for category, cap in config.category_caps.items():
        members = [r for r in ordered if CATALOG[r].category is category]
        total = sum(points[r] for r in members)
        if total > cap:
            for r in members:
                points[r] *= cap / total

    findings = []
    for rule_id in ordered:
        info, rule = CATALOG[rule_id], config.rules[rule_id]
        more = extra.get(rule_id, 0) - 2
        note = f" It happened {more} more times in this email." if more > 0 else ""
        if rule_id in eased:
            note += " It counts less, because a verified DKIM signature confirms the From domain."
        findings.append(
            Finding(
                rule_id=rule_id,
                category=info.category,
                severity=rule.severity,
                title=info.title,
                description=info.description + note,
                evidence=merged[rule_id].evidence,
                source="PhishGuard rules",
                confidence=merged[rule_id].confidence,
                recommended_action=info.action,
                innocent_explanations=info.innocent,
                weight=rule.weight,
                points=round(points[rule_id], 1),
            )
        )
    return sorted(findings, key=lambda f: (-f.points, f.rule_id))


def category_scores(findings: list[Finding], config: EngineConfig) -> tuple[CategoryScore, ...]:
    return tuple(
        CategoryScore(
            category=c,
            points=round(sum(f.points for f in findings if f.category is c), 1),
            cap=config.category_caps[c],
        )
        for c in Category
    )


def classify(
    findings: list[Finding], gaps: list[str], config: EngineConfig
) -> tuple[int, RiskClass, str]:
    """Score, class and the reason for the class. `gaps` are reasons LOW cannot be supported."""
    score = min(100, round(sum(f.points for f in findings)))
    strong = {f.category for f in findings if f.severity is Severity.HIGH}
    limits = config.thresholds
    needed = config.scoring.critical_min_strong_categories
    if score >= limits.critical and len(strong) >= needed:
        return score, RiskClass.CRITICAL, f"Strong findings in {len(strong)} separate categories."
    if score >= limits.critical:
        return (
            score,
            RiskClass.HIGH,
            (
                "The score is in the critical range, but critical also needs strong findings "
                f"in at least {needed} categories."
            ),
        )
    if score >= limits.high:
        return score, RiskClass.HIGH, "Several signs of phishing add up."
    if score >= limits.medium:
        return score, RiskClass.MEDIUM, "Some signs of phishing. Check the evidence."
    if gaps:
        return score, RiskClass.INSUFFICIENT_EVIDENCE, " ".join(gaps)
    return score, RiskClass.LOW, "Few or no signs of phishing in what could be checked."
