"""Gap analysis — evaluability and missing fields report."""

from __future__ import annotations

from typing import Any

from src.extraction.schema import compute_evaluation_status

_REQUIRED_FOR_EVALUABLE = (
    "rule_category",
    "metric_type",
    "required_fields",
    "calculation_method",
)


_NO_LIMIT_RULE_TYPES = frozenset(
    {
        "currency_restriction",
        "counterparty_eligibility",
        "target_allocation",
        "approved_investments",
        "approval_requirement",
        "regulatory_eligibility",
        "performance_watchlist_rule",
        "collateralization_requirement",
        "governance_requirement",
        "policy_review_requirement",
    }
)


def missing_fields(rule: dict[str, Any]) -> list[str]:
    missing: list[str] = []
    if not rule.get("rule_category"):
        missing.append("rule_category")
    if not rule.get("metric_type"):
        missing.append("metric_type")
    if not rule.get("required_fields"):
        missing.append("required_fields")
    if not rule.get("calculation_method"):
        missing.append("calculation_method")
    rule_type = rule.get("rule_type") or rule.get("library_match")
    has_threshold = bool(
        rule.get("minimum_value")
        or rule.get("maximum_value")
        or rule.get("target_value")
    )
    if rule_type not in _NO_LIMIT_RULE_TYPES and not has_threshold:
        missing.append("minimum_value_or_maximum_value")
    return missing


def gap_notes(rule: dict[str, Any]) -> list[str]:
    notes: list[str] = []
    category = rule.get("rule_category")
    rule_type = rule.get("rule_type") or rule.get("library_match")

    if rule_type in {
        "settlement_requirement",
        "governance_requirement",
        "policy_review_requirement",
        "minimum_bid_requirement",
        "reporting_requirement",
    }:
        notes.append("Operational/governance rule — not evaluable against portfolio holdings")
    elif category in ("Operational Rule", "Reporting Requirement"):
        notes.append("Operational/reporting rule — may require non-holdings data")
    if rule_type in ("approved_investments", "investment_eligibility"):
        notes.append("Requires approved security list / security master mapping")
    if rule_type == "approval_requirement":
        notes.append("Requires approval workflow or board authorization records")
    if rule_type == "target_allocation":
        notes.append("Policy target allocation — monitor drift, not a hard compliance ceiling")
    if rule_type == "allocation_band":
        notes.append("Strategic allocation band — min/target/max; breach only outside band range")
    max_v = str(rule.get("maximum_value") or "")
    if "benchmark" in max_v.lower():
        notes.append("Limit is relative to benchmark — requires benchmark_duration at evaluation time")
    if not rule.get("rule_type") and not rule.get("library_match"):
        notes.append("No rule_type matched in ontology — review classification")
    return notes


def _public_status(internal: str) -> str:
    if internal == "DESCRIPTIVE_ONLY":
        return "NOT_EVALUATABLE"
    return internal


def _evaluability_label(public_status: str) -> str:
    if public_status == "EVALUATABLE":
        return "evaluable"
    if public_status == "PARTIAL":
        return "partially_evaluable"
    return "non_evaluable"


def analyze_gaps(rules: list[dict[str, Any]]) -> dict[str, Any]:
    """Build gap analysis block for extraction output."""
    evaluable = partial = not_evaluable = 0
    details: list[dict[str, Any]] = []

    for rule in rules:
        status = compute_evaluation_status(rule)
        public = _public_status(status)
        mf = missing_fields(rule)
        gn = gap_notes(rule)

        if public == "EVALUATABLE":
            evaluable += 1
        elif public == "PARTIAL":
            partial += 1
        else:
            not_evaluable += 1

        details.append(
            {
                "rule_name": rule.get("rule_name"),
                "rule_type": rule.get("rule_type") or rule.get("library_match"),
                "evaluation_status": public,
                "missing_fields": mf,
                "gap_notes": gn,
                "source_page": rule.get("source_page"),
            }
        )

        rule["missing_fields"] = mf
        rule["gap_notes"] = gn
        rule["evaluation_status"] = public
        rule["evaluability"] = _evaluability_label(public)

    return {
        "summary": {
            "evaluable": evaluable,
            "partial": partial,
            "not_evaluable": not_evaluable,
            "partially_evaluable": partial,
        },
        "rules": details,
    }
