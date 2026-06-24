"""Deduplicate candidate rules — prefer specific parsers over generic patterns."""

from __future__ import annotations

import re
from typing import Any

_PARSER_PRIORITY = {
    "table_rule_extractor": 35,
    "pbgc_ips_parser": 34,
    "unjspf_ips_parser": 33,
    "policy_template_parser": 30,
    "pension_ips_parser": 27,
    "gfoa_parser": 28,
    "ips_parser": 25,
    "approved_pattern_parser": 24,
    "tabular_parser": 20,
    "prose_parser": 5,
    "universal_parser": 1,
}


def _completeness_boost(rule: dict[str, Any]) -> int:
    boost = 0
    if rule.get("maximum_value") or rule.get("minimum_value"):
        boost += 8
    if rule.get("target_value"):
        boost += 4
    return boost


def _normalize_para(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower().strip())[:220]


def _dedupe_key(rule: dict[str, Any]) -> str:
    """Same page + same source text = duplicate (prefer complete rule)."""
    para = _normalize_para(rule.get("source_paragraph") or rule.get("description") or "")
    page = rule.get("source_page")
    name = (rule.get("rule_name") or "").lower().strip()
    if para:
        return f"para|{page}|{name}|{para}"
    name = (rule.get("rule_name") or "").lower().strip()
    min_v = (rule.get("minimum_value") or "").strip()
    max_v = (rule.get("maximum_value") or "").strip()
    target = (rule.get("target_value") or "").strip()
    return f"name|{page}|{name}|{min_v}|{max_v}|{target}"


def _rule_priority(rule: dict[str, Any]) -> int:
    parser = rule.get("parser_id") or ""
    base = _PARSER_PRIORITY.get(parser, 0)
    pid = rule.get("pattern_id") or ""
    if pid.startswith("template.") or pid.startswith("ips.") or pid.startswith("gfoa.") or pid.startswith("pension.") or pid.startswith("universal."):
        base += 10
    if rule.get("rule_type"):
        base += 5
    return base + _completeness_boost(rule)


def dedupe_rules(rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    best: dict[str, dict[str, Any]] = {}
    order: list[str] = []

    for rule in rules:
        key = _dedupe_key(rule)
        if key not in best:
            best[key] = rule
            order.append(key)
            continue
        if _rule_priority(rule) > _rule_priority(best[key]):
            best[key] = rule

    return [best[k] for k in order]
