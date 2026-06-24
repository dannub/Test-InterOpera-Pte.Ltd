"""Post-extraction validation — category counts, suspicious extraction, UNJSPF checklist."""

from __future__ import annotations

import re
from typing import Any

_ALLOCATION_TYPES = frozenset({"allocation_band", "allocation_limit", "target_allocation"})
_CREDIT_TYPES = frozenset(
    {
        "credit_rating_limit",
        "credit_rating_floor",
        "credit_quality_minimum",
        "rating_bucket_limit",
    }
)
_RESTRICTED_TYPES = frozenset({"prohibited_industry", "prohibited_activity", "currency_restriction"})
_GOVERNANCE_TYPES = frozenset(
    {
        "governance_requirement",
        "reporting_requirement",
        "rebalancing_rule",
        "monitoring_metric",
        "policy_review_requirement",
    }
)
_REMEDIATION_TYPES = frozenset({"remediation_requirement", "liquidity_limit"})

_UNJSPF_REQUIRED_CHECKS: list[tuple[str, str, callable]] = [
    (
        "global_equity_band",
        "Global Equity allocation band",
        lambda r: _has_allocation(r, "global equity"),
    ),
    (
        "developed_equity_band",
        "Developed Market Equity allocation band",
        lambda r: _has_allocation(r, "developed market equity"),
    ),
    (
        "emerging_equity_band",
        "Emerging Market Equity allocation band",
        lambda r: _has_allocation(r, "emerging market equity"),
    ),
    (
        "private_equity_band",
        "Private Equity allocation band",
        lambda r: _has_allocation(r, "private equity"),
    ),
    (
        "real_estate_band",
        "Real Estate allocation band",
        lambda r: _has_allocation(r, "real estate"),
    ),
    (
        "infrastructure_band",
        "Infrastructure allocation band",
        lambda r: _has_allocation(r, "infrastructure"),
    ),
    (
        "fixed_income_band",
        "Fixed Income allocation band",
        lambda r: _has_allocation(r, "fixed income"),
    ),
    (
        "cash_band",
        "Cash allocation band",
        lambda r: _has_allocation(r, "cash"),
    ),
    (
        "credit_b3",
        "Minimum credit rating B-/B3",
        lambda r: "b-/b3" in _rule_blob(r) or "b3" in _rule_blob(r),
    ),
    (
        "tobacco",
        "Tobacco restriction",
        lambda r: "tobacco" in _rule_blob(r) and _is_restricted(r),
    ),
    (
        "fossil_fuel",
        "Fossil fuel restriction",
        lambda r: "fossil" in _rule_blob(r) and _is_restricted(r),
    ),
    (
        "weapons",
        "Weapons prohibition",
        lambda r: "military weapons" in _rule_blob(r) or "weapons prohibition" in _rule_blob(r),
    ),
    (
        "military_component_10",
        "Military component revenue threshold (10%)",
        lambda r: "10" in _rule_blob(r) and "component" in _rule_blob(r),
    ),
    (
        "monthly_review",
        "Monthly review rule",
        lambda r: "monthly" in _rule_blob(r) and ("review" in _rule_blob(r) or "iic" in _rule_blob(r)),
    ),
    (
        "remediation_90",
        "90-day remediation rule",
        lambda r: r.get("remediation_days") == 90
        or "90 days" in _rule_blob(r)
        or "90-day" in _rule_blob(r),
    ),
]


def _rule_blob(rule: dict[str, Any]) -> str:
    return " ".join(
        str(rule.get(f) or "")
        for f in (
            "rule_name",
            "description",
            "source_text",
            "source_paragraph",
            "asset_class",
            "industry",
        )
    ).lower()


def _has_allocation(rule: dict[str, Any], asset_keyword: str) -> bool:
    if rule.get("rule_type") not in _ALLOCATION_TYPES:
        return False
    blob = _rule_blob(rule)
    return asset_keyword in blob


def _is_restricted(rule: dict[str, Any]) -> bool:
    return (rule.get("rule_type") in _RESTRICTED_TYPES) or "restrict" in _rule_blob(rule)


def _is_unjspf_ips(pages: list[tuple[int, str]]) -> bool:
    sample = "\n".join(text for _, text in pages[:6])
    return "UNJSPF" in sample or "United Nations Joint Staff Pension Fund" in sample


def categorize_rule(rule: dict[str, Any]) -> str | None:
    rule_type = rule.get("rule_type") or ""
    blob = _rule_blob(rule)

    if rule_type in _ALLOCATION_TYPES or (
        rule_type in {"liquidity_limit"} and "cash" in blob and rule.get("minimum_value")
    ):
        return "allocation"
    if rule_type in _CREDIT_TYPES or "minimum rating" in blob or "b-/b3" in blob:
        return "credit"
    if rule_type in _RESTRICTED_TYPES or re.search(
        r"\b(prohibited|restricted|shall not invest|may not invest)\b", blob
    ):
        return "restricted"
    if rule_type in _GOVERNANCE_TYPES or re.search(
        r"\b(review monthly|review quarterly|monitor daily|rebalance within)\b", blob
    ):
        return "governance"
    if rule_type in _REMEDIATION_TYPES or re.search(
        r"\b(within \d+ days|correct breach|restore compliance|remediat)\b", blob
    ):
        return "remediation"
    if rule.get("remediation_days") is not None:
        return "remediation"
    return None


def build_validation_summary(rules: list[dict[str, Any]]) -> dict[str, int]:
    counts = {
        "allocation_rules": 0,
        "credit_rules": 0,
        "restricted_industry_rules": 0,
        "governance_rules": 0,
        "remediation_rules": 0,
        "total_rules": len(rules),
    }
    for rule in rules:
        cat = categorize_rule(rule)
        if cat == "allocation":
            counts["allocation_rules"] += 1
        elif cat == "credit":
            counts["credit_rules"] += 1
        elif cat == "restricted":
            counts["restricted_industry_rules"] += 1
        elif cat == "governance":
            counts["governance_rules"] += 1
        elif cat == "remediation":
            counts["remediation_rules"] += 1
    return counts


def validate_unjspf_extraction(
    rules: list[dict[str, Any]],
    pages: list[tuple[int, str]],
) -> dict[str, Any]:
    if not _is_unjspf_ips(pages):
        return {"is_unjspf": False}

    checks: dict[str, bool] = {}
    missing: list[str] = []
    for check_id, label, predicate in _UNJSPF_REQUIRED_CHECKS:
        found = any(predicate(r) for r in rules)
        checks[check_id] = found
        if not found:
            missing.append(label)

    passed = len(missing) == 0
    return {
        "is_unjspf": True,
        "checks": checks,
        "missing_required": missing,
        "extraction_failed": not passed,
        "status": "failed" if not passed else "passed",
    }


def validate_extraction_result(
    rules: list[dict[str, Any]],
    pages: list[tuple[int, str]],
    *,
    document_type: str | None = None,
) -> dict[str, Any]:
    summary = build_validation_summary(rules)
    suspicious = False
    reasons: list[str] = []

    if document_type == "investment_policy" and summary["total_rules"] < 5:
        suspicious = True
        reasons.append(
            f"IPS document produced only {summary['total_rules']} rules (expected >= 5)"
        )

    unjspf = validate_unjspf_extraction(rules, pages)
    if unjspf.get("is_unjspf") and unjspf.get("extraction_failed"):
        suspicious = True
        reasons.append(
            f"UNJSPF IPS checklist failed: missing {len(unjspf.get('missing_required', []))} required rules"
        )

    return {
        "summary": summary,
        "suspicious": suspicious,
        "suspicious_reasons": reasons,
        "unjspf_check": unjspf if unjspf.get("is_unjspf") else None,
    }
