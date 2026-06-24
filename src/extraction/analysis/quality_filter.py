"""Reject structurally invalid or non-evaluable extracted rules."""

from __future__ import annotations

import re
from typing import Any

_TEMPLATE_PLACEHOLDER = re.compile(r"\bxx\b", re.IGNORECASE)

_THRESHOLD_TYPES = frozenset(
    {
        "allocation_limit",
        "liquidity_limit",
        "issuer_concentration",
        "position_concentration",
        "rating_bucket_limit",
        "foreign_exposure_limit",
        "sector_concentration",
        "illiquid_asset_limit",
        "ownership_limit",
        "corporate_issuer_limit",
        "allocation_band",
        "maturity_limit",
    }
)


def _parse_pct(value: str | None) -> float | None:
    if not value:
        return None
    match = re.search(r"(\d+(?:\.\d+)?)", str(value))
    if not match:
        return None
    return float(match.group(1))


def _is_template_placeholder(rule: dict[str, Any]) -> bool:
    """GFOA and similar templates use 'xx' as unfilled numeric placeholders."""
    pid = rule.get("pattern_id") or ""
    if pid.startswith("gfoa.template") or ".template_" in pid:
        return True
    if "(template)" in (rule.get("rule_name") or "").lower():
        return True
    for field in ("minimum_value", "maximum_value", "target_value", "units"):
        val = str(rule.get(field) or "")
        if val and _TEMPLATE_PLACEHOLDER.search(val):
            return True
    combined = " ".join(
        str(rule.get(f) or "")
        for f in ("source_paragraph", "description", "rule_name")
    )
    if _TEMPLATE_PLACEHOLDER.search(combined) and not _parse_pct(
        rule.get("minimum_value")
    ) and not _parse_pct(rule.get("maximum_value")):
        return True
    return False


def _has_threshold(rule: dict[str, Any]) -> bool:
    if _parse_pct(rule.get("minimum_value")) is not None:
        return True
    if _parse_pct(rule.get("maximum_value")) is not None:
        return True
    if rule.get("target_value") and _parse_pct(rule.get("target_value")) is not None:
        return True
    if rule.get("remediation_days") is not None:
        return True
    if rule.get("rating"):
        return True
    rule_type = rule.get("rule_type") or rule.get("library_match")
    return rule_type in {
        "currency_restriction",
        "counterparty_eligibility",
        "duration_limit",
        "collateralization_requirement",
        "credit_rating_limit",
    }


_NON_NUMERIC_ENFORCEABLE = frozenset(
    {
        "governance_requirement",
        "prohibited_industry",
        "prohibited_activity",
        "remediation_requirement",
        "rebalancing_rule",
        "regulatory_eligibility",
        "remediation_requirement",
        "reporting_requirement",
        "investment_eligibility",
        "approved_investments",
        "approval_requirement",
    }
)


def _is_enforceable_without_threshold(rule: dict[str, Any]) -> bool:
    rule_type = rule.get("rule_type") or rule.get("library_match")
    if rule_type in _NON_NUMERIC_ENFORCEABLE:
        return True
    if rule.get("metric_type") in {"prohibited_activity", "investment_eligibility", "rebalancing_frequency"}:
        return True
    text = " ".join(
        str(rule.get(f) or "")
        for f in ("rule_name", "description", "source_paragraph")
    ).lower()
    return any(
        kw in text
        for kw in (
            "prohibited",
            "restricted investment",
            "not permitted",
            "shall not",
            "may be held only",
            "report monthly",
            "report quarterly",
            "rebalance",
            "must stay within",
            "risk manual",
        )
    )


def reject_reason(rule: dict[str, Any]) -> str | None:
    """Return rejection reason, or None if the rule should be kept."""
    if _is_template_placeholder(rule):
        return "template_placeholder: unfilled xx% — not a concrete compliance rule"

    min_v = _parse_pct(rule.get("minimum_value"))
    max_v = _parse_pct(rule.get("maximum_value"))

    if min_v is not None and max_v is not None and max_v < min_v:
        return "inverted_limits: maximum_value < minimum_value"

    rule_type = rule.get("rule_type") or rule.get("library_match")
    if rule_type in _THRESHOLD_TYPES and not _has_threshold(rule):
        if _is_enforceable_without_threshold(rule):
            return None
        return "missing_threshold: no numeric limit for compliance rule type"

    if rule.get("evaluation_status") == "PARTIAL" and not _has_threshold(rule):
        name = (rule.get("rule_name") or "").lower()
        if name in {"exposure limit", "maximum per position"}:
            return "missing_threshold: partial rule without extractable limit"

    return None


def filter_rule_quality(
    rules: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split rules into kept candidates and auto-rejected entries."""
    kept: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []

    for rule in rules:
        reason = reject_reason(rule)
        if reason:
            entry = dict(rule)
            entry["validation_status"] = "REJECTED"
            entry["status"] = "TEMPLATE_PLACEHOLDER" if "template_placeholder" in reason else "REJECTED"
            entry["rejection_reason"] = reason
            rejected.append(entry)
            continue
        kept.append(rule)

    return kept, rejected
