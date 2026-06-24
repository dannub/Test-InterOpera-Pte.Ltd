"""
Filter extracted rules to portfolio / holdings evaluable investment compliance only.

Excludes actuarial, pension funding, mortality, and governance text that
cannot be tested against a holdings dataset.
"""

from __future__ import annotations

import re
from typing import Any

# Actuarial / pension / funding — NOT portfolio compliance
EXCLUDE_KEYWORDS = (
    "mortality",
    "bridge pension",
    "actuarial",
    "funding ratio",
    "funding policy",
    "discount rate",
    "shared risk",
    "pension benefit",
    "benefit payment",
    "benefit index",
    "employer contribution",
    "employee contribution",
    "solvency",
    "life expectancy",
    "census",
    "going concern",
    "wind-up",
    "wind up",
    "annuity purchase",
    "liability discount",
    "past service",
    "service cost",
    "accrued liability",
    "demographic",
    "longevity",
)

# Investment / portfolio compliance signals
INCLUDE_KEYWORDS = (
    "allocation",
    "asset class",
    "exposure",
    "holdings",
    "portfolio",
    "issuer",
    "concentration",
    "position",
    "credit rating",
    "rated",
    "quality",
    "duration",
    "benchmark",
    "liquidity",
    "cash",
    "equity",
    "bond",
    "corporate",
    "counterparty",
    "leverage",
    "derivative",
    "sector",
    "country",
    "maturity",
    "nav",
    "high yield",
    "infrastructure",
    "real estate",
    "functional currency",
    "denominated",
    "currency",
    "government bond",
    "universe bond",
    "affiliated",
    "bbb",
    "investment grade",
    "short term",
    "short-term",
)

PORTFOLIO_CATEGORIES = frozenset(
    {
        "Allocation Limit",
        "Concentration Limit",
        "Liquidity Risk",
        "Market Risk",
        "Credit Risk",
        "Operational Rule",
    }
)


def _rule_text(rule: dict[str, Any]) -> str:
    parts = [
        rule.get("rule_name"),
        rule.get("description"),
        rule.get("metric_type"),
        rule.get("source_paragraph"),
        rule.get("minimum_value"),
        rule.get("maximum_value"),
        rule.get("units"),
    ]
    return " ".join(str(p) for p in parts if p).lower()


def _exclude_reason(text: str) -> str | None:
    for kw in EXCLUDE_KEYWORDS:
        if kw in text:
            return f"actuarial/pension keyword: {kw!r}"
    return None


def _has_include_signal(text: str) -> bool:
    return any(kw in text for kw in INCLUDE_KEYWORDS)


def _has_measurable_limit(rule: dict[str, Any]) -> bool:
    if rule.get("minimum_value") or rule.get("maximum_value"):
        return True
    text = _rule_text(rule)
    return bool(
        re.search(
            r"\d+(?:\.\d+)?%|\d+(?:\.\d+)?\s+years|minimum average quality|rated\s+[A-Z]",
            text,
            re.I,
        )
    )


def is_portfolio_rule(rule: dict[str, Any]) -> tuple[bool, str | None]:
    """
    Return (keep, reject_reason).
    Only keep rules evaluable against portfolio holdings.
    """
    text = _rule_text(rule)
    category = rule.get("rule_category")

    reason = _exclude_reason(text)
    if reason:
        return False, reason

    if category in PORTFOLIO_CATEGORIES:
        return True, None

    if category in ("Operational Rule", "Reporting Requirement"):
        return False, "operational/reporting — not holdings evaluable"

    if _has_include_signal(text) and _has_measurable_limit(rule):
        return True, None

    if _has_include_signal(text) and any(
        k in text for k in ("duration", "rating", "quality", "affiliated", "concentration")
    ):
        return True, None

    return False, "not evaluable against portfolio holdings"


def filter_portfolio_rules(
    rules: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split rules into kept (portfolio) and excluded."""
    kept: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []

    for rule in rules:
        ok, reason = is_portfolio_rule(rule)
        if ok:
            rule = dict(rule)
            rule["evaluation_status"] = rule.get("evaluation_status") or "PARTIAL"
            kept.append(rule)
        else:
            excluded.append(
                {
                    "rule_name": rule.get("rule_name"),
                    "rule_category": rule.get("rule_category"),
                    "exclusion_reason": reason,
                    "source_page": rule.get("source_page"),
                }
            )

    return kept, excluded
