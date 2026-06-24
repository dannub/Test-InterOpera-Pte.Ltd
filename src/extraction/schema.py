"""Compliance rule schema, validation, and evaluation metadata."""

from __future__ import annotations

import re
from typing import Any

ALLOWED_CATEGORIES = frozenset(
    {
        "Allocation Limit",
        "Concentration Limit",
        "Liquidity Risk",
        "Market Risk",
        "Credit Risk",
        "Operational Rule",
        "Reporting Requirement",
    }
)

_CATEGORY_ALIASES = {
    "credit & counterparty risk": "Credit Risk",
    "counterparty risk": "Credit Risk",
    "market risk limits": "Market Risk",
    "allocation limits": "Allocation Limit",
    "concentration limits": "Concentration Limit",
    "liquidity risk limits": "Liquidity Risk",
    "reporting requirements": "Reporting Requirement",
    "operational rules": "Operational Rule",
}

RULE_FIELDS = (
    "rule_name",
    "rule_category",
    "description",
    "metric_type",
    "required_fields",
    "calculation_method",
    "minimum_value",
    "maximum_value",
    "target_value",
    "subject",
    "units",
    "breach_action",
    "monitoring_frequency",
    "source_page",
    "source_paragraph",
    "source_text",
    "extraction_reason",
    # Extended extraction export fields
    "asset_class",
    "rating",
    "frequency",
    "remediation_days",
    "industry",
    "evaluability",
)

METADATA_FIELDS = (
    "status",
    "confidence",
    "evaluation_status",
    "extraction_method",
    "validation_status",
    "rule_type",
    "library_match",
    "library_confidence",
    "parser_id",
    "pattern_id",
    "match_method",
    "missing_fields",
    "gap_notes",
)

ALL_FIELDS = RULE_FIELDS + METADATA_FIELDS

# Fully evaluable against standard portfolio holdings
_HOLDINGS_EVALUABLE_TYPES = frozenset(
    {
        "allocation_limit",
        "liquidity_limit",
        "issuer_concentration",
        "position_concentration",
        "credit_rating_limit",
        "credit_quality_minimum",
        "credit_rating_floor",
        "rating_bucket_limit",
        "foreign_exposure_limit",
        "sector_concentration",
        "illiquid_asset_limit",
        "ownership_limit",
        "corporate_issuer_limit",
        "duration_limit",
        "maturity_limit",
        "collateralization_requirement",
        "counterparty_minimum_assets",
    }
)

# Needs supplementary reference data beyond core holdings
_PARTIAL_TYPES = frozenset(
    {
        "approved_investments",
        "investment_eligibility",
        "approval_requirement",
        "counterparty_eligibility",
        "target_allocation",
        "allocation_band",
        "manager_eligibility",
        "regulatory_eligibility",
        "performance_watchlist_rule",
        "currency_restriction",
        "tracking_error_limit",
        "monitoring_metric",
    }
)

# Governance, trading, settlement — not evaluable from holdings
_NOT_HOLDINGS_TYPES = frozenset(
    {
        "settlement_requirement",
        "reporting_requirement",
        "governance_requirement",
        "policy_review_requirement",
        "minimum_bid_requirement",
        "rebalancing_rule",
        "performance_objective",
        "prohibited_industry",
        "prohibited_activity",
        "prohibited_activity",
        "remediation_requirement",
    }
)

_NON_NUMERIC_HOLDINGS_OK = frozenset({"collateralization_requirement"})

_REPORTING_RULE_NAMES = frozenset(
    {
        "daily nav report",
        "portfolio holdings report",
        "risk dashboard",
        "monthly performance report",
        "quarterly investor letter",
        "annual compliance report",
    }
)

_REPORTING_ROW_FREQUENCY = re.compile(
    r"^(Daily T\+1|Monthly T\+5|Quarterly T\+15|Annual)$",
    re.IGNORECASE,
)


def is_reporting_requirement(rule: dict[str, Any]) -> bool:
    """Operational reporting rows — not portfolio risk limits."""
    if rule.get("rule_type") == "reporting_requirement":
        return True
    name = re.sub(r"\s+", " ", str(rule.get("rule_name") or "").lower().strip())
    if name in _REPORTING_RULE_NAMES or name.endswith(" report"):
        return True
    description = str(rule.get("description") or "").lower()
    if "recipients:" in description and "retention:" in description:
        return True
    paragraph = str(rule.get("source_paragraph") or "")
    if _REPORTING_ROW_FREQUENCY.search(paragraph):
        return True
    if re.search(
        r"^(Daily NAV Report|Portfolio Holdings Report|Risk Dashboard|"
        r"Monthly Performance Report|Quarterly Investor Letter|Annual Compliance Report)\n",
        paragraph,
        re.MULTILINE,
    ):
        return True
    return False


def _normalize_category(value: Any) -> str | None:
    if value is None:
        return None
    if value in ALLOWED_CATEGORIES:
        return value
    alias = _CATEGORY_ALIASES.get(str(value).lower().strip())
    if alias:
        return alias
    lower = str(value).lower()
    for cat in ALLOWED_CATEGORIES:
        if cat.lower() in lower or lower in cat.lower():
            return cat
    return None


def compute_evaluation_status(rule: dict[str, Any]) -> str:
    """Whether a rule has enough structure for deterministic evaluation."""
    rule_type = rule.get("rule_type") or rule.get("library_match")
    has_limit = bool(
        rule.get("minimum_value") or rule.get("maximum_value") or rule.get("target_value")
    )
    has_category = bool(rule.get("rule_category"))
    has_metric = bool(rule.get("metric_type"))
    has_fields = bool(rule.get("required_fields"))
    has_calc = bool(rule.get("calculation_method"))
    has_structure = has_category and has_metric and has_fields and has_calc

    if rule_type in _NOT_HOLDINGS_TYPES:
        return "DESCRIPTIVE_ONLY"

    if rule_type in _PARTIAL_TYPES:
        if has_structure or (has_category and has_metric):
            return "PARTIAL"
        return "DESCRIPTIVE_ONLY"

    if rule_type in _HOLDINGS_EVALUABLE_TYPES:
        limit_ok = has_limit or rule_type in _NON_NUMERIC_HOLDINGS_OK
        if limit_ok and has_structure:
            return "EVALUATABLE"
        if has_category and (has_limit or has_metric or has_fields):
            return "PARTIAL"
        return "DESCRIPTIVE_ONLY"

    if has_limit and has_structure:
        return "EVALUATABLE"
    if has_category and (has_limit or has_metric or has_fields):
        return "PARTIAL"
    return "DESCRIPTIVE_ONLY"


def map_evaluability(evaluation_status: str | None) -> str:
    """Map internal evaluation_status to extraction export labels."""
    if evaluation_status == "EVALUATABLE":
        return "evaluable"
    if evaluation_status == "PARTIAL":
        return "partially_evaluable"
    return "non_evaluable"


def enrich_export_fields(rule: dict[str, Any]) -> dict[str, Any]:
    """Populate extended export fields from canonical rule fields."""
    out = dict(rule)
    status = out.get("evaluation_status") or compute_evaluation_status(out)
    out["evaluability"] = map_evaluability(
        "NOT_EVALUATABLE" if status == "DESCRIPTIVE_ONLY" else status
    )
    if not out.get("asset_class"):
        out["asset_class"] = out.get("subject")
    if not out.get("frequency"):
        out["frequency"] = out.get("monitoring_frequency")
    rule_type = out.get("rule_type") or ""
    if not out.get("rating") and rule_type in {
        "credit_rating_limit",
        "credit_rating_floor",
        "credit_quality_minimum",
        "rating_bucket_limit",
    }:
        out["rating"] = out.get("minimum_value")
    if out.get("remediation_days") is None and out.get("breach_action"):
        match = re.search(r"(\d+)\s+(?:business\s+)?days?", str(out["breach_action"]), re.I)
        if match:
            out["remediation_days"] = int(match.group(1))
    return out


def to_export_rule(rule: dict[str, Any]) -> dict[str, Any]:
    """Compact rule view matching extraction engine output spec."""
    enriched = enrich_export_fields(rule)
    return {
        "rule_name": enriched.get("rule_name"),
        "rule_type": enriched.get("rule_type"),
        "asset_class": enriched.get("asset_class"),
        "minimum_value": enriched.get("minimum_value"),
        "maximum_value": enriched.get("maximum_value"),
        "target_value": enriched.get("target_value"),
        "rating": enriched.get("rating"),
        "frequency": enriched.get("frequency"),
        "remediation_days": enriched.get("remediation_days"),
        "industry": enriched.get("industry"),
        "description": enriched.get("description"),
        "confidence": enriched.get("confidence"),
        "evaluability": enriched.get("evaluability"),
        "source_page": enriched.get("source_page"),
        "source_text": enriched.get("source_text"),
        "extraction_reason": enriched.get("extraction_reason"),
    }


_HOLDINGS_EVAL_DEFAULTS: dict[str, dict[str, Any]] = {
    "allocation_band": {
        "required_fields": ["asset_class", "market_value_sgd"],
        "calculation_method": "sum(mapped_positions.market_value_sgd) / total_nav * 100",
    },
    "allocation_limit": {
        "required_fields": ["asset_class", "market_value_sgd"],
        "calculation_method": "sum(mapped_positions.market_value_sgd) / total_nav * 100",
    },
    "target_allocation": {
        "required_fields": ["asset_class", "market_value_sgd"],
        "calculation_method": "weight_pct - target_value",
    },
    "liquidity_limit": {
        "required_fields": ["asset_class", "market_value_sgd"],
        "calculation_method": "sum(liquid_positions.market_value_sgd) / total_nav * 100",
    },
    "credit_rating_limit": {
        "required_fields": ["credit_rating"],
        "calculation_method": "min(position.credit_rating) vs rule floor",
    },
    "issuer_concentration": {
        "required_fields": ["issuer_name", "market_value_sgd"],
        "calculation_method": "max(issuer_weight_pct)",
    },
}


def _apply_holdings_eval_defaults(rule: dict[str, Any]) -> dict[str, Any]:
    """Fill evaluation scaffolding for holdings-testable rule types."""
    out = dict(rule)
    rule_type = out.get("rule_type") or ""
    defaults = _HOLDINGS_EVAL_DEFAULTS.get(rule_type)
    if not defaults:
        return out
    for field, value in defaults.items():
        if not out.get(field):
            out[field] = value
    return out


def attach_metadata(
    rule: dict[str, Any],
    *,
    extraction_method: str,
    confidence: float | None = None,
) -> dict[str, Any]:
    """Add extraction metadata and derive evaluation_status."""
    enriched = _apply_holdings_eval_defaults(rule)
    out = {field: enriched.get(field) for field in ALL_FIELDS}
    out["status"] = "EXTRACTED"
    out["confidence"] = confidence if confidence is not None else 1.0
    out["extraction_method"] = extraction_method
    out["evaluation_status"] = compute_evaluation_status(out)
    return enrich_export_fields(out)


def normalize_rule(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize a single rule to the canonical schema."""
    rule: dict[str, Any] = {}
    for field in ALL_FIELDS:
        value = raw.get(field)
        if field == "rule_category":
            value = _normalize_category(value)
        if field == "required_fields" and value is not None:
            if not isinstance(value, list):
                value = None
        if field in ("missing_fields", "gap_notes") and value is not None:
            if not isinstance(value, list):
                value = None
        if field == "source_page" and value is not None:
            if isinstance(value, str) and value.isdigit():
                value = int(value)
            if not isinstance(value, int):
                value = None
        if field == "confidence" and value is not None:
            if not isinstance(value, (int, float)) or not (0 <= value <= 1):
                value = None
        if field == "library_confidence" and value is not None:
            if not isinstance(value, (int, float)) or not (0 <= value <= 1):
                value = None
        if field == "library_confidence" and value is None:
            legacy = raw.get("ontology_confidence")
            if isinstance(legacy, (int, float)) and 0 <= legacy <= 1:
                value = legacy
        rule[field] = value

    if rule.get("evaluation_status") is None:
        rule["evaluation_status"] = compute_evaluation_status(rule)
    if rule.get("status") is None:
        rule["status"] = "EXTRACTED"
    return enrich_export_fields(rule)


def validate_extraction(data: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize extraction output."""
    if not isinstance(data, dict):
        raise ValueError("Output must be a JSON object")
    if "rules" not in data:
        raise ValueError("Output must contain a 'rules' key")
    if not isinstance(data["rules"], list):
        raise ValueError("'rules' must be an array")

    rules = [normalize_rule(r) for r in data["rules"] if isinstance(r, dict)]
    result: dict[str, Any] = {"rules": rules}

    if "gap_analysis" in data:
        result["gap_analysis"] = data["gap_analysis"]

    if "meta" in data:
        result["meta"] = data["meta"]
    return result
