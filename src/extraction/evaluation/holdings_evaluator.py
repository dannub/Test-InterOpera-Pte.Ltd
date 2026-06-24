"""Evaluate compliance rules against portfolio holdings."""

from __future__ import annotations

import html
import re
from typing import Any, Literal

from src.extraction.evaluation.asset_class_ontology import (
    HIGH_CONFIDENCE_THRESHOLD,
    PARTIAL_MATCH_REASON,
    PARTIAL_MATCH_STATUS,
    _rule_asset_label,
    map_holdings_to_rule,
    mapping_diagnostic,
    normalize_label,
    resolve_rule_holdings_mapping,
    rule_to_canonical,
)
from src.extraction.evaluation.firm_config import FirmConfig, format_percentage
from src.extraction.library.rule_library import get_evaluation_rules
from src.extraction.schema import compute_evaluation_status, is_reporting_requirement

RuleSourceMode = Literal["extracted", "library", "library_file"]

_RATING_ORDER = [
    "AAA",
    "AA+",
    "AA",
    "AA-",
    "A+",
    "A",
    "A-",
    "BBB+",
    "BBB",
    "BBB-",
    "BB+",
    "BB",
    "BB-",
    "B+",
    "B",
    "B-",
    "CCC+",
    "CCC",
    "CCC-",
    "CC",
    "C",
    "D",
]
_RATING_RANK = {r: i + 1 for i, r in enumerate(_RATING_ORDER)}

_GOVERNMENT_ISSUER_TYPES = frozenset({"government", "sovereign", "gov", "agency"})

_LIQUID_ASSET_KEYWORDS = (
    "singapore government",
    "sgs",
    "mas bill",
    "cash & cash equivalent",
)

_CASH_CCE_LABELS = frozenset(
    {
        "cash & cash equivalents",
        "cash and cash equivalents",
        "cash equivalents",
        "cash & equivalent",
        "cash & equivalents",
    }
)

_NON_IG_ASSET_KEYWORDS = (
    "high yield",
    "structured credit",
    "abs",
    "mbs",
)

_ALLOCATION_TYPES = frozenset(
    {"allocation_limit", "allocation_band", "liquidity_limit", "illiquid_asset_limit"}
)
_TARGET_ALLOCATION_TYPES = frozenset({"target_allocation"})
_MONITORING_TYPES = frozenset({"tracking_error_limit", "monitoring_metric"})
_ISSUER_TYPES = frozenset(
    {"issuer_concentration", "corporate_issuer_limit", "ownership_limit", "position_concentration"}
)
_RATING_TYPES = frozenset(
    {"credit_rating_limit", "credit_rating_floor", "credit_quality_minimum", "rating_bucket_limit"}
)
_SKIP_WITHOUT_EXTRA_DATA = frozenset({"ownership_limit"})
_TARGET_DRIFT_TOLERANCE_PCT = 1.0


def _rule_text_blob(rule: dict[str, Any]) -> str:
    return _normalize_text(
        " ".join(
            filter(
                None,
                [
                    rule.get("rule_name"),
                    rule.get("metric_type"),
                    rule.get("description"),
                    rule.get("source_paragraph"),
                    rule.get("maximum_value"),
                    rule.get("minimum_value"),
                    rule.get("units"),
                ],
            )
        )
    )


def _is_holdings_unavailable_metric(rule: dict[str, Any]) -> bool:
    text = _rule_text_blob(rule)
    unavailable_markers = (
        "tracking error",
        "value-at-risk",
        "expected shortfall",
        "interest rate sensitivity",
    )
    return any(marker in text for marker in unavailable_markers)


def _is_dv01_rule(rule: dict[str, Any]) -> bool:
    return "portfolio dv01" in _rule_text_blob(rule)


def _should_skip_monitoring_rule(rule: dict[str, Any], holdings: dict[str, Any]) -> bool:
    """DV01 is computable from modified_duration + market_value when present."""
    if _is_dv01_rule(rule):
        return not _portfolio_has_duration_data(holdings)
    return rule.get("rule_type") in _MONITORING_TYPES or _is_holdings_unavailable_metric(rule)


def _is_duration_metric(rule: dict[str, Any]) -> bool:
    if is_reporting_requirement(rule):
        return False
    if _is_holdings_unavailable_metric(rule):
        return False
    text = _rule_text_blob(rule)
    units = _normalize_text(str(rule.get("units") or ""))
    max_v = str(rule.get("maximum_value") or "")
    min_v = str(rule.get("minimum_value") or "")
    if "%" in max_v or "%" in min_v or "annualised" in text or "annualized" in text:
        return False
    return "duration" in text or "years" in units or "years" in max_v.lower() or "years" in min_v.lower()


def _normalize_text(value: str) -> str:
    text = html.unescape(value or "")
    return re.sub(r"\s+", " ", text.lower().strip())


def _parse_percent(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    match = re.search(r"([\d.]+)\s*%", text)
    if match:
        return float(match.group(1))
    match = re.search(r"([\d.]+)\s*percent", text, re.IGNORECASE)
    if match:
        return float(match.group(1))
    try:
        return float(text.replace(",", ""))
    except ValueError:
        return None


def _parse_number(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    match = re.search(r"([\d.]+)", text)
    if match:
        return float(match.group(1))
    return None


def _normalize_rating(value: str | None) -> str:
    if not value:
        return ""
    text = re.sub(r"\s+", "", str(value).upper().replace("−", "-"))
    moody_map = {
        "B3": "B-",
        "B2": "B",
        "B1": "B+",
        "BA3": "BB-",
        "BA2": "BB",
        "BA1": "BB+",
    }
    return moody_map.get(text, text)


def _rating_rank(value: str | None) -> int:
    return _RATING_RANK.get(_normalize_rating(value), 0)


def _parse_rating_floor(rule: dict[str, Any]) -> str | None:
    raw = str(rule.get("minimum_value") or rule.get("rating") or "").strip()
    if raw:
        composite = re.split(r"[/|,]", raw)
        candidates = [_normalize_rating(part) for part in composite if part.strip()]
        ranked = [c for c in candidates if _rating_rank(c) > 0]
        if ranked:
            return max(ranked, key=_rating_rank)

    floor = _normalize_rating(rule.get("minimum_value"))
    if floor and _rating_rank(floor) > 0:
        return floor

    text = " ".join(
        filter(None, [rule.get("description"), rule.get("source_paragraph"), rule.get("rule_name")])
    )
    match = re.search(
        r"(?:minimum rating|minimum)\s+(?:accepted\s+for\s+any\s+rated\s+eligible\s+security\s+is\s+)?"
        r"([AB][-/]?[0-3]?|BBB[-+]?|BB[-+]?|CCC[-+]?|AAA|AA[-+]?)",
        text,
        re.IGNORECASE,
    )
    if match:
        parsed = _normalize_rating(match.group(1))
        if _rating_rank(parsed) > 0:
            return parsed
    match = re.search(
        r"at least\s+([AB][-+]?|BBB[-+]?|BB[-+]?|CCC[-+]?|AAA|AA[-+]?)\s+or equivalent",
        text,
        re.IGNORECASE,
    )
    if match:
        parsed = _normalize_rating(match.group(1))
        if _rating_rank(parsed) > 0:
            return parsed
    return None


def _is_worse_than_rating(rating: str | None, threshold: str) -> bool:
    rank = _rating_rank(rating)
    floor = _rating_rank(_normalize_rating(threshold))
    return rank > 0 and floor > 0 and rank > floor


def _aggregation_key(pos: dict[str, Any], aggregation: str) -> str | None:
    if aggregation == "parent_issuer":
        return (
            pos.get("parent_issuer")
            or pos.get("issuer_name")
            or pos.get("instrument_id")
        )
    return pos.get("issuer_name") or pos.get("instrument_id")


def _collect_non_ig_positions(
    holdings: dict[str, Any],
    firm_config: FirmConfig | None,
) -> list[dict[str, Any]]:
    cfg = firm_config or FirmConfig()
    selected: list[dict[str, Any]] = []
    for pos in holdings.get("positions", []):
        ac = _normalize_text(pos.get("asset_class") or "")
        if any(kw in ac for kw in cfg.aggregate_non_ig_asset_classes):
            selected.append(pos)
            continue
        if cfg.aggregate_non_ig_include_fallen_angels and _is_worse_than_rating(
            pos.get("credit_rating"), cfg.aggregate_non_ig_ig_threshold
        ):
            selected.append(pos)
    return selected


def _positions_weight(holdings: dict[str, Any], positions: list[dict[str, Any]]) -> float:
    nav = holdings.get("summary", {}).get("total_nav_sgd", 0.0)
    if not nav:
        return 0.0
    total = sum(float(p.get("market_value_sgd") or 0) for p in positions)
    return round(total / nav * 100, 2)


def _apply_firm_reporting(result: dict[str, Any], firm_config: FirmConfig | None) -> dict[str, Any]:
    """Apply firm output formatting without changing underlying numeric checks."""
    out = dict(result)
    raw = out.pop("computed_value_raw", None)
    if raw is not None:
        out["computed_value"] = format_percentage(float(raw), firm_config)
        out["computed_value_raw"] = float(raw)
    util = out.get("utilization_pct")
    if util is not None:
        out["utilization_display"] = format_percentage(float(util), firm_config)
    return out


def _is_government_issuer(pos: dict[str, Any]) -> bool:
    issuer_type = _normalize_text(pos.get("issuer_type") or "")
    if issuer_type in _GOVERNMENT_ISSUER_TYPES:
        return True

    issuer_name = _normalize_text(pos.get("issuer_name") or "")
    if any(
        token in issuer_name
        for token in (
            "government",
            "monetary authority",
            "treasury",
            "republic of",
            "ministry of",
        )
    ):
        return True

    asset_class = _normalize_text(pos.get("asset_class") or "")
    if any(token in asset_class for token in ("government", "sgs", "mas bill", "sovereign")):
        return True
    return False


def _is_equity_position(pos: dict[str, Any]) -> bool:
    asset_class = _normalize_text(pos.get("asset_class") or "")
    instrument = _normalize_text(pos.get("instrument_name") or "")
    return "equity" in asset_class or "common stock" in instrument or "equity" in instrument


def _issuer_rule_scope(rule: dict[str, Any]) -> str:
    """Return issuer filter scope: corporate | equity | gre | all."""
    text = _normalize_text(
        " ".join(
            filter(
                None,
                [
                    rule.get("rule_type"),
                    rule.get("rule_name"),
                    rule.get("description"),
                    rule.get("source_paragraph"),
                ],
            )
        )
    )

    if rule.get("rule_type") == "corporate_issuer_limit" or "corporate issuer" in text:
        return "corporate"
    if any(
        token in text
        for token in (
            "common stock",
            "capital stock",
            "convertible stock",
            "issuing company",
            "outstanding capital stock",
        )
    ):
        return "equity"
    if "gre" in text or "government-related" in text:
        return "gre"
    if "counterparty" in text:
        return "counterparty"
    if "public equity" in text and "issuer" in text:
        return "equity"
    # Issuer concentration limits in IPS documents target corporate/non-sovereign issuers.
    return "corporate"


def _asset_classes(holdings: dict[str, Any]) -> list[str]:
    return [row["name"] for row in holdings.get("summary", {}).get("by_asset_class", [])]


def _weight_for_asset_class(holdings: dict[str, Any], asset_class: str) -> float:
    for row in holdings.get("summary", {}).get("by_asset_class", []):
        if row["name"] == asset_class:
            return float(row["weight_pct"])
    return 0.0


def _match_asset_class(rule: dict[str, Any], asset_classes: list[str]) -> str | None:
    """Legacy direct match — prefer ontology via _resolve_holdings_classes."""
    matched, _, _ = map_holdings_to_rule(rule, asset_classes)
    return matched[0] if matched else None


def _resolve_holdings_classes(
    rule: dict[str, Any], holdings: dict[str, Any]
) -> tuple[list[str], dict[str, Any], bool]:
    """Map rule to holdings; return (eligible labels, diagnostic, compliance_eligible)."""
    asset_classes = _asset_classes(holdings)
    resolution = resolve_rule_holdings_mapping(rule, asset_classes)
    diagnostic = resolution.to_dict()
    diagnostic["unmapped_portfolio_classes"] = [
        c
        for c in asset_classes
        if c not in resolution.matched_holdings_classes
        and c not in resolution.approximate_labels
    ]
    return resolution.matched_holdings_classes, diagnostic, resolution.compliance_eligible


def _asset_classes_for_keywords(holdings: dict[str, Any], keywords: tuple[str, ...]) -> list[str]:
    matched: list[str] = []
    for asset_class in _asset_classes(holdings):
        ac = _normalize_text(html.unescape(asset_class))
        if any(kw in ac for kw in keywords):
            matched.append(asset_class)
    return matched


def _is_cash_cce_allocation_rule(rule: dict[str, Any]) -> bool:
    label = normalize_label(
        html.unescape(str(rule.get("asset_class") or _rule_asset_label(rule) or ""))
    )
    if label in _CASH_CCE_LABELS:
        return True
    name = _normalize_text(html.unescape(str(rule.get("rule_name") or "")))
    return "cash" in name and "equivalent" in name and "allocation" in name


def _resolve_cash_cce_classes(
    holdings: dict[str, Any],
    firm_config: FirmConfig | None,
) -> list[str]:
    cfg = firm_config or FirmConfig()
    matched: list[str] = []
    for asset_class in _asset_classes(holdings):
        label = normalize_label(html.unescape(asset_class))
        if label in _CASH_CCE_LABELS:
            matched.append(asset_class)
        elif cfg.cash_allocation_include_mas_bills and label == "mas bills":
            matched.append(asset_class)
    return matched


def _resolve_liquid_assets_classes(
    holdings: dict[str, Any],
    firm_config: FirmConfig | None,
) -> list[str]:
    cfg = firm_config or FirmConfig()
    targets = {normalize_label(html.unescape(c)) for c in cfg.liquid_assets_classes}
    return [
        ac
        for ac in _asset_classes(holdings)
        if normalize_label(html.unescape(ac)) in targets
    ]


def _combined_weight(holdings: dict[str, Any], asset_classes: list[str]) -> float:
    return round(sum(_weight_for_asset_class(holdings, ac) for ac in asset_classes), 2)


def _limit_display(rule: dict[str, Any]) -> str:
    min_v = rule.get("minimum_value")
    max_v = rule.get("maximum_value")
    target = rule.get("target_value")
    if min_v and max_v:
        parsed_min = _parse_percent(min_v)
        parsed_max = _parse_percent(max_v)
        if parsed_min is not None and parsed_max is not None:
            return f"{parsed_min:g}% – {parsed_max:g}%"
        return f"{min_v} – {max_v}"
    if max_v:
        parsed = _parse_percent(max_v)
        return f"max {parsed:g}%" if parsed is not None else f"max {max_v}"
    if min_v:
        parsed = _parse_percent(min_v)
        if parsed is not None:
            return f"min {parsed:g}%"
        floor = _parse_rating_floor(rule)
        if floor:
            return f"min {floor}"
        return f"min {min_v}"
    if target:
        return f"target {target}"
    return ""


def _warning_reason(
    value: float,
    min_v: float | None,
    max_v: float | None,
) -> str | None:
    if max_v is not None and abs(value - max_v) <= 0.05:
        return (
            f"Value at or within 0.05% of maximum limit "
            f"(current {value:g}%, limit max {max_v:g}%)."
        )
    if min_v is not None and abs(value - min_v) <= 0.05:
        return (
            f"Value at or within 0.05% of minimum limit "
            f"(current {value:g}%, limit min {min_v:g}%)."
        )
    return None


def _rule_trace_fields(rule: dict[str, Any]) -> dict[str, Any]:
    """Source citation fields for audit trail."""
    return {
        k: rule.get(k)
        for k in (
            "source_document",
            "source_page",
            "source_paragraph",
            "description",
            "monitoring_frequency",
        )
        if rule.get(k) is not None
    }


def _enrich_outcome(rule: dict[str, Any], outcome: dict[str, Any]) -> dict[str, Any]:
    enriched = {**outcome, **_rule_trace_fields(rule)}
    raw = outcome.get("computed_value_raw")
    if raw is None:
        raw = _parse_percent(outcome.get("computed_value"))
    if raw is None:
        parsed = _parse_number(str(outcome.get("computed_value", "")).replace(" years", ""))
        raw = parsed
    if outcome.get("status") == "WARNING" and raw is not None:
        reason = _warning_reason(
            float(raw),
            outcome.get("minimum_value"),
            outcome.get("maximum_value"),
        )
        if reason:
            enriched["warning_reason"] = reason
    return enriched


def _status_for_range(
    value: float,
    min_v: float | None,
    max_v: float | None,
    *,
    compliance_eligible: bool = True,
) -> tuple[str, bool | None]:
    if not compliance_eligible:
        return PARTIAL_MATCH_STATUS, None
    if min_v is not None and value < min_v:
        return "FAIL", False
    if max_v is not None and value > max_v:
        return "FAIL", False
    if max_v is not None and abs(value - max_v) <= 0.05:
        return "WARNING", True
    if min_v is not None and abs(value - min_v) <= 0.05:
        return "WARNING", True
    return "PASS", True


def _positions_for_asset_class(holdings: dict[str, Any], asset_class: str) -> list[dict[str, Any]]:
    return [p for p in holdings.get("positions", []) if p.get("asset_class") == asset_class]


def _infer_rule_type(rule: dict[str, Any]) -> str | None:
    if is_reporting_requirement(rule):
        return "reporting_requirement"
    name = _normalize_text(rule.get("rule_name") or "")
    category = _normalize_text(rule.get("rule_category") or "")
    metric = _normalize_text(rule.get("metric_type") or "")
    combined = f"{name} {metric} {category}"

    if "tracking error" in combined:
        return "tracking_error_limit"
    if any(
        kw in combined
        for kw in ("value-at-risk", "expected shortfall", "portfolio dv01", "interest rate sensitivity")
    ):
        return "monitoring_metric"
    if "corporate issuer" in name:
        return "corporate_issuer_limit"
    if "counterparty" in combined:
        return "issuer_concentration"
    if "concentration" in name or "concentration" in category:
        return "issuer_concentration"
    if "target allocation" in name or rule.get("target_value"):
        return "target_allocation"
    if "duration" in combined and _is_duration_metric(rule):
        return "duration_limit"
    if "liquid assets" in name or "liquidity" in category:
        return "liquidity_limit"
    if "credit rating" in name or "rating" in category:
        return "credit_rating_limit"
    if "allocation" in name or "allocation" in category:
        return "allocation_limit"
    return None


def _resolve_rule_type(rule: dict[str, Any]) -> str | None:
    if is_reporting_requirement(rule):
        return "reporting_requirement"
    inferred = _infer_rule_type(rule)
    explicit = rule.get("rule_type")
    if explicit in {"duration_limit"} and inferred in _MONITORING_TYPES:
        return inferred
    if explicit in {"duration_limit"} and inferred == "issuer_concentration":
        return inferred
    return explicit or inferred


def _prepare_rule(raw: dict[str, Any]) -> dict[str, Any] | None:
    rule = dict(raw)
    resolved = _resolve_rule_type(rule)
    if resolved:
        rule["rule_type"] = resolved

    if compute_evaluation_status(rule) == "DESCRIPTIVE_ONLY":
        return None

    rule_type = rule.get("rule_type") or ""
    if rule_type in _SKIP_WITHOUT_EXTRA_DATA:
        return None

    has_limit = bool(rule.get("minimum_value") or rule.get("maximum_value") or rule.get("target_value"))
    if not has_limit and rule_type not in _ISSUER_TYPES | _RATING_TYPES:
        return None
    return rule


def rules_from_extraction(extracted_rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Use only rules extracted from the uploaded policy document."""
    rules: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()

    for raw in extracted_rules:
        rule = _prepare_rule(raw)
        if not rule:
            continue
        key = (
            rule.get("rule_type"),
            rule.get("rule_name"),
            rule.get("minimum_value"),
            rule.get("maximum_value"),
            rule.get("target_value"),
        )
        if key in seen:
            continue
        seen.add(key)
        rules.append(rule)
    return rules


def merge_evaluation_rules(
    *,
    source_document: str | None = None,
    extracted_rules: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Deprecated — use evaluate_holdings(rule_source_mode=...) instead."""
    if extracted_rules is not None:
        return rules_from_extraction(extracted_rules)
    return list(get_evaluation_rules(source_document=source_document))


def resolve_rule_set(
    *,
    rule_source_mode: RuleSourceMode,
    extracted_rules: list[dict[str, Any]] | None = None,
    library_document: str | None = None,
) -> tuple[list[dict[str, Any]], str, str | None]:
    """Resolve which rules to use for compliance checking."""
    if rule_source_mode == "extracted":
        if extracted_rules is None:
            raise ValueError(
                "No extracted rules were provided. "
                "Upload a guideline PDF or choose a library rule source."
            )
        if not extracted_rules:
            raise ValueError(
                "The uploaded guideline produced no extractable rules. "
                "Try scope «All», add patterns to the rule library, or choose a library rule source."
            )
        return rules_from_extraction(extracted_rules), "extracted", None

    if rule_source_mode == "library_file":
        doc = (library_document or "").strip()
        if not doc:
            raise ValueError("Select a library document for rule source.")
        rules = get_evaluation_rules(source_document=doc)
        if not rules:
            raise ValueError(f"No approved rules found for library document: {doc}")
        return rules, "library_file", doc

    rules = get_evaluation_rules()
    if not rules:
        raise ValueError("Approved rule library is empty.")
    return rules, "library", None


def _issuer_groups(
    holdings: dict[str, Any],
    *,
    scope: str = "corporate",
    firm_config: FirmConfig | None = None,
) -> list[dict[str, Any]]:
    cfg = firm_config or FirmConfig()
    nav = holdings.get("summary", {}).get("total_nav_sgd", 0.0)
    buckets: dict[str, dict[str, Any]] = {}

    for pos in holdings.get("positions", []):
        if scope == "gre":
            issuer_type = _normalize_text(pos.get("issuer_type") or "")
            if issuer_type != "gre" and not pos.get("parent_issuer"):
                continue
            key = _aggregation_key(pos, cfg.gre_aggregation)
        elif scope == "equity":
            if not _is_equity_position(pos):
                continue
            if _is_government_issuer(pos):
                continue
            key = _aggregation_key(pos, "issuer")
        elif scope == "corporate":
            if _is_government_issuer(pos):
                continue
            issuer_type = _normalize_text(pos.get("issuer_type") or "")
            if issuer_type == "gre":
                continue
            key = _aggregation_key(pos, cfg.corporate_aggregation)
        elif scope == "counterparty":
            key = pos.get("counterparty")
            if not key:
                continue
        else:
            key = _aggregation_key(pos, "issuer")

        if not key:
            continue
        bucket = buckets.setdefault(
            key,
            {"name": key, "market_value_sgd": 0.0, "positions": []},
        )
        bucket["market_value_sgd"] += float(pos["market_value_sgd"])
        bucket["positions"].append(pos)

    rows: list[dict[str, Any]] = []
    for bucket in buckets.values():
        weight = round(bucket["market_value_sgd"] / nav * 100, 2) if nav else 0.0
        rows.append({**bucket, "weight_pct": weight})
    return sorted(rows, key=lambda r: r["weight_pct"], reverse=True)


def _extract_percent_from_text(text: str) -> float | None:
    return _parse_percent(text)


def _evaluate_allocation(
    rule: dict[str, Any],
    holdings: dict[str, Any],
    *,
    firm_config: FirmConfig | None = None,
) -> dict[str, Any] | None:
    name = _normalize_text(rule.get("rule_name") or "")
    description = _normalize_text(rule.get("description") or "")

    asset_classes: list[str]
    metric: str
    mapping: dict[str, Any]
    compliance_eligible = True
    partial_reason: str | None = None

    if "liquid assets" in name or "liquid assets" in description:
        asset_classes = _resolve_liquid_assets_classes(holdings, firm_config)
        metric = "Liquid assets (SGS + MAS Bills + Cash)"
        mapping = {
            "rule_asset_class": rule.get("asset_class") or "Liquid assets",
            "matched_holdings_classes": asset_classes,
            "mapping_method": "config_liquid_assets",
            "include_sgs": True,
            "include_mas_bills": True,
            "include_cash": True,
            "overall_match_type": "alias_match",
            "overall_confidence": 0.98,
            "compliance_eligible": True,
        }
    elif _is_cash_cce_allocation_rule(rule):
        asset_classes = _resolve_cash_cce_classes(holdings, firm_config)
        metric = "Cash & Cash Equivalents"
        mapping = {
            "rule_asset_class": normalize_label(
                html.unescape(str(rule.get("asset_class") or _rule_asset_label(rule) or ""))
            ),
            "matched_holdings_classes": asset_classes,
            "mapping_method": "config_cash_cce",
            "include_mas_bills": (firm_config or FirmConfig()).cash_allocation_include_mas_bills,
            "overall_match_type": "exact_match" if asset_classes else "no_match",
            "overall_confidence": 1.0 if asset_classes else 0.0,
            "compliance_eligible": bool(asset_classes),
        }
    elif "non-investment-grade" in name or "non-ig" in name or "non investment grade" in description:
        positions = _collect_non_ig_positions(holdings, firm_config)
        value = _positions_weight(holdings, positions)
        asset_classes = sorted({p.get("asset_class") for p in positions if p.get("asset_class")})
        metric = "Aggregate non-IG exposure"
        mapping = {
            "rule_asset_class": rule.get("asset_class") or "Non-IG",
            "matched_holdings_classes": asset_classes,
            "mapping_method": "firm_config_non_ig",
            "include_fallen_angels": (firm_config or FirmConfig()).aggregate_non_ig_include_fallen_angels,
            "overall_match_type": "alias_match",
            "overall_confidence": 0.95,
            "compliance_eligible": True,
        }
        compliance_eligible = True
        partial_reason = None
        min_v = _parse_percent(rule.get("minimum_value"))
        max_v = _parse_percent(rule.get("maximum_value"))
        if min_v is None and max_v is None:
            max_v = _extract_percent_from_text(
                rule.get("source_paragraph") or rule.get("description") or ""
            )
        status, passed = _status_for_range(value, min_v, max_v, compliance_eligible=True)
        mapping["portfolio_exposure_pct"] = value
        return _apply_firm_reporting(
            {
                "metric": metric,
                "computed_value_raw": value,
                "limit_display": _limit_display(rule),
                "minimum_value": min_v,
                "maximum_value": max_v,
                "status": status,
                "pass": passed,
                "contributing_positions": positions,
                "mapping": mapping,
            },
            firm_config,
        )
    else:
        asset_classes, mapping, compliance_eligible = _resolve_holdings_classes(rule, holdings)
        has_holdings_mapping = bool(
            asset_classes
            or mapping.get("approximate_holdings_classes")
            or mapping.get("selected_match_tier") not in (None, "no_match")
        )
        if not has_holdings_mapping and not rule_to_canonical(rule):
            return None
        rule_label = rule.get("asset_class") or normalize_label(rule.get("rule_name") or "").title()
        approx = mapping.get("approximate_holdings_classes") or []

        if mapping.get("partial_mapping"):
            partial_reason = PARTIAL_MATCH_REASON
            if approx:
                approx_weight = _combined_weight(holdings, approx)
                metric = (
                    f"{rule_label} (approx. {approx_weight:.1f}% via "
                    f"{', '.join(approx)} — not compliance-tested)"
                )
            else:
                metric = f"{rule_label} (partial mapping only)"
        elif asset_classes:
            metric = f"{rule_label} ({', '.join(asset_classes)})"
        else:
            metric = f"{rule_label} (0% mapped exposure)"

    value = _combined_weight(holdings, asset_classes)
    mapping["portfolio_exposure_pct"] = value
    min_v = _parse_percent(rule.get("minimum_value"))
    max_v = _parse_percent(rule.get("maximum_value"))
    if min_v is None and max_v is None:
        max_v = _extract_percent_from_text(rule.get("source_paragraph") or rule.get("description") or "")

    status, passed = _status_for_range(value, min_v, max_v, compliance_eligible=compliance_eligible)
    if not compliance_eligible or partial_reason:
        status = PARTIAL_MATCH_STATUS
        passed = None
        partial_reason = partial_reason or PARTIAL_MATCH_REASON
        mapping["partial_mapping_reason"] = partial_reason

    positions: list[dict[str, Any]] = []
    for ac in asset_classes:
        positions.extend(_positions_for_asset_class(holdings, ac))

    result: dict[str, Any] = _apply_firm_reporting(
        {
            "metric": metric,
            "computed_value_raw": value,
            "limit_display": _limit_display(rule),
            "minimum_value": min_v,
            "maximum_value": max_v,
            "status": status,
            "pass": passed,
            "contributing_positions": positions,
            "mapping": mapping,
        },
        firm_config,
    )
    if partial_reason:
        result["reason"] = partial_reason
    return result


def _evaluate_issuer_rule(
    rule: dict[str, Any],
    holdings: dict[str, Any],
    *,
    firm_config: FirmConfig | None = None,
) -> dict[str, Any] | None:
    text = _normalize_text(
        " ".join(
            filter(
                None,
                [
                    rule.get("rule_name"),
                    rule.get("description"),
                    rule.get("source_paragraph"),
                ],
            )
        )
    )
    max_v = _parse_percent(rule.get("maximum_value")) or _extract_percent_from_text(text)
    if max_v is None:
        return None

    scope = _issuer_rule_scope(rule)
    if scope == "counterparty" and not any(
        pos.get("counterparty") for pos in holdings.get("positions", [])
    ):
        return None

    groups = _issuer_groups(holdings, scope=scope, firm_config=firm_config)
    if not groups:
        return None

    worst = max(groups, key=lambda g: g["weight_pct"])
    value = worst["weight_pct"]
    status, passed = _status_for_range(value, None, max_v)
    utilization_pct = round(value / max_v * 100, 3) if max_v else None

    scope_label = {
        "corporate": "corporate issuer",
        "equity": "equity issuer",
        "gre": "GRE issuer",
        "counterparty": "counterparty",
    }.get(scope, "issuer")

    return _apply_firm_reporting(
        {
            "metric": f"Largest {scope_label}",
            "computed_value_raw": value,
            "limit_display": _limit_display(rule) or f"max {max_v:g}%",
            "minimum_value": None,
            "maximum_value": max_v,
            "status": status,
            "pass": passed,
            "contributing_positions": worst.get("positions", []),
            "issuer": worst.get("name"),
            "issuer_scope": scope,
            "aggregation": (
                (firm_config or FirmConfig()).gre_aggregation
                if scope == "gre"
                else (firm_config or FirmConfig()).corporate_aggregation
            ),
            "utilization_pct": utilization_pct,
        },
        firm_config,
    )


def _evaluate_rating_rule(rule: dict[str, Any], holdings: dict[str, Any]) -> dict[str, Any] | None:
    floor = _parse_rating_floor(rule)
    if not floor:
        return None
    floor_rank = _rating_rank(floor)

    breaches: list[dict[str, Any]] = []
    checked = 0
    for pos in holdings.get("positions", []):
        asset_class = _normalize_text(pos.get("asset_class") or "")
        if "cash" in asset_class:
            continue
        rating = pos.get("credit_rating")
        if not rating:
            continue
        checked += 1
        rank = _rating_rank(rating)
        if rank == 0 or rank > floor_rank:
            breaches.append(pos)

    if checked == 0:
        return None

    passed = not breaches
    worst = breaches[0] if breaches else None
    return {
        "metric": rule.get("rule_name") or "Credit rating floor",
        "computed_value": f"{len(breaches)} breach(es)" if breaches else "0 breaches",
        "limit_display": f"min {floor}",
        "minimum_value": floor,
        "maximum_value": None,
        "status": "FAIL" if breaches else "PASS",
        "pass": passed,
        "contributing_positions": breaches[:10],
        "worst_rating": worst.get("credit_rating") if worst else None,
    }


def _parse_sgd_amount(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).replace(",", "")
    match = re.search(r"([\d.]+)", text)
    if not match:
        return None
    try:
        return float(match.group(1))
    except ValueError:
        return None


def _position_dv01_sgd(market_value_sgd: float, modified_duration: float) -> float:
    """Approximate DV01 (SGD per 1bp): MV × modified_duration × 0.0001."""
    return market_value_sgd * modified_duration * 0.0001


def _evaluate_dv01_rule(rule: dict[str, Any], holdings: dict[str, Any]) -> dict[str, Any] | None:
    if not _portfolio_has_duration_data(holdings):
        return None

    max_v = _parse_sgd_amount(rule.get("maximum_value"))
    if max_v is None:
        max_v = _parse_sgd_amount(
            rule.get("source_paragraph") or rule.get("description") or ""
        )

    total_dv01 = 0.0
    used: list[dict[str, Any]] = []
    dv01_breakdown: list[dict[str, Any]] = []

    for pos in holdings.get("positions", []):
        if "modified_duration" not in pos:
            continue
        duration = float(pos.get("modified_duration") or 0.0)
        mv = float(pos["market_value_sgd"])
        dv01 = round(_position_dv01_sgd(mv, duration), 2)
        total_dv01 += dv01
        enriched = {
            **pos,
            "duration_years": duration,
            "dv01_sgd": dv01,
        }
        used.append(enriched)
        dv01_breakdown.append(
            {
                "instrument_id": pos.get("instrument_id"),
                "instrument_name": pos.get("instrument_name"),
                "asset_class": pos.get("asset_class"),
                "market_value_sgd": mv,
                "duration_years": duration,
                "dv01_sgd": dv01,
            }
        )

    if not used:
        return None

    total_dv01 = round(total_dv01, 2)
    status, passed = _status_for_range(total_dv01, None, max_v)
    utilization_pct = round(total_dv01 / max_v * 100, 1) if max_v else None

    return {
        "metric": rule.get("rule_name") or "Portfolio DV01",
        "computed_value_raw": total_dv01,
        "computed_value": f"SGD {total_dv01:,.0f} / bp",
        "limit_display": _limit_display(rule) or (f"max {max_v:,.0f}" if max_v else ""),
        "minimum_value": None,
        "maximum_value": max_v,
        "status": status,
        "pass": passed,
        "utilization_pct": utilization_pct,
        "utilization_display": f"{utilization_pct:g}%" if utilization_pct is not None else None,
        "contributing_positions": used,
        "dv01_breakdown": dv01_breakdown,
        "calculation_method": "sum(market_value_sgd × modified_duration × 0.0001)",
    }


def _portfolio_has_duration_data(holdings: dict[str, Any]) -> bool:
    return any("modified_duration" in p for p in holdings.get("positions", []))


def _evaluate_duration_rule(rule: dict[str, Any], holdings: dict[str, Any]) -> dict[str, Any] | None:
    """NAV-weighted modified duration: Σ(MV_i × D_i) / NAV (cash contributes 0)."""
    nav = float(holdings.get("summary", {}).get("total_nav_sgd", 0.0) or 0.0)
    positions = holdings.get("positions", [])
    if nav <= 0 or not positions:
        return None
    if not _portfolio_has_duration_data(holdings):
        return None

    weighted = 0.0
    used: list[dict[str, Any]] = []
    duration_breakdown: list[dict[str, Any]] = []

    for pos in positions:
        if "modified_duration" not in pos:
            continue
        duration = float(pos.get("modified_duration") or 0.0)
        mv = float(pos["market_value_sgd"])
        weight_pct = round(mv / nav * 100, 2)
        contribution = round(mv / nav * duration, 4)
        weighted += mv * duration
        enriched = {
            **pos,
            "weight_pct": weight_pct,
            "duration_years": duration,
            "duration_contribution_years": contribution,
        }
        used.append(enriched)
        duration_breakdown.append(
            {
                "instrument_id": pos.get("instrument_id"),
                "instrument_name": pos.get("instrument_name"),
                "asset_class": pos.get("asset_class"),
                "weight_pct": weight_pct,
                "duration_years": duration,
                "duration_contribution_years": contribution,
            }
        )

    if not used:
        return None

    value = round(weighted / nav, 2)
    min_v = _parse_number(rule.get("minimum_value"))
    max_v = _parse_number(rule.get("maximum_value"))
    status, passed = _status_for_range(value, min_v, max_v)
    return {
        "metric": rule.get("rule_name") or "Portfolio modified duration",
        "computed_value_raw": value,
        "computed_value": f"{value:.2f} years",
        "limit_display": _limit_display(rule),
        "minimum_value": min_v,
        "maximum_value": max_v,
        "status": status,
        "pass": passed,
        "contributing_positions": used,
        "duration_breakdown": duration_breakdown,
        "calculation_method": "sum(market_value_sgd × modified_duration) / total_nav_sgd",
    }


def _evaluate_target_allocation(
    rule: dict[str, Any],
    holdings: dict[str, Any],
    *,
    firm_config: FirmConfig | None = None,
) -> dict[str, Any] | None:
    if not rule_to_canonical(rule):
        return None

    matched, mapping, compliance_eligible = _resolve_holdings_classes(rule, holdings)
    value = _combined_weight(holdings, matched) if matched else 0.0

    target = _parse_percent(rule.get("target_value"))
    if target is None:
        return None

    drift = round(value - target, 2)
    partial_reason = None
    if mapping.get("partial_mapping") or not compliance_eligible:
        status, passed = PARTIAL_MATCH_STATUS, None
        partial_reason = PARTIAL_MATCH_REASON
    elif abs(drift) <= _TARGET_DRIFT_TOLERANCE_PCT:
        status, passed = "PASS", True
    else:
        status, passed = "WARNING", True

    drift_sign = f"+{drift:g}" if drift > 0 else f"{drift:g}"
    metric = matched[0] if matched else (rule.get("asset_class") or rule.get("rule_name") or "Unmapped")
    mapping["portfolio_exposure_pct"] = value
    result = {
        "metric": metric,
        "computed_value": f"{value:.1f}%",
        "limit_display": f"target {target:g}% (drift {drift_sign}%)",
        "target_value": target,
        "drift_pct": drift,
        "minimum_value": None,
        "maximum_value": None,
        "status": status,
        "pass": passed,
        "contributing_positions": [
            p for ac in matched for p in _positions_for_asset_class(holdings, ac)
        ],
        "mapping": mapping,
    }
    if partial_reason:
        result["reason"] = partial_reason
    return result


def _required_holdings_field(rule: dict[str, Any]) -> str | None:
    text = _rule_text_blob(rule)
    if "tracking error" in text:
        return "tracking_error"
    if "value-at-risk" in text or "var" in text.split():
        return "portfolio_var"
    if "expected shortfall" in text:
        return "expected_shortfall"
    if "portfolio dv01" in text:
        return "portfolio_dv01"
    if "interest rate sensitivity" in text:
        return "interest_rate_sensitivity"
    return None


def _evaluate_rule(
    rule: dict[str, Any],
    holdings: dict[str, Any],
    *,
    firm_config: FirmConfig | None = None,
) -> dict[str, Any] | None:
    rule_type = rule.get("rule_type") or ""
    if rule_type in _TARGET_ALLOCATION_TYPES:
        return _evaluate_target_allocation(rule, holdings, firm_config=firm_config)
    if rule_type in _ALLOCATION_TYPES:
        return _evaluate_allocation(rule, holdings, firm_config=firm_config)
    if rule_type in _ISSUER_TYPES:
        return _evaluate_issuer_rule(rule, holdings, firm_config=firm_config)
    if rule_type in _RATING_TYPES:
        return _evaluate_rating_rule(rule, holdings)
    if rule_type == "duration_limit":
        if not _is_duration_metric(rule):
            return None
        return _evaluate_duration_rule(rule, holdings)
    if _is_dv01_rule(rule):
        return _evaluate_dv01_rule(rule, holdings)

    if rule_type in {"foreign_exposure_limit", "sector_concentration"}:
        matched = _match_asset_class(rule, _asset_classes(holdings))
        if matched:
            return _evaluate_allocation({**rule, "subject": matched}, holdings)
    return None


def evaluate_holdings(
    holdings: dict[str, Any],
    *,
    rules: list[dict[str, Any]] | None = None,
    rule_source_mode: RuleSourceMode = "library",
    extracted_rules: list[dict[str, Any]] | None = None,
    library_document: str | None = None,
    source_document: str | None = None,
    firm_config: FirmConfig | None = None,
) -> dict[str, Any]:
    """Match policy rules against holdings using the selected rule source."""
    if rules is not None:
        rule_set = rules
        rule_source = "custom"
        resolved_doc = source_document
        active_mode: str = "custom"
    else:
        rule_set, rule_source, resolved_doc = resolve_rule_set(
            rule_source_mode=rule_source_mode,
            extracted_rules=extracted_rules,
            library_document=library_document or source_document,
        )
        active_mode = rule_source_mode

    results: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    for rule in rule_set:
        prepared = dict(rule)
        resolved = _resolve_rule_type(prepared)
        if resolved:
            prepared["rule_type"] = resolved

        if _should_skip_monitoring_rule(prepared, holdings):
            field = _required_holdings_field(prepared)
            if _is_dv01_rule(prepared):
                reason = "requires modified_duration — not in holdings CSV"
            elif field:
                reason = f"requires {field} — not in holdings CSV"
            else:
                reason = "not evaluable from holdings"
            skipped.append(
                {
                    "rule_id": prepared.get("id"),
                    "rule_name": prepared.get("rule_name"),
                    "rule_type": prepared.get("rule_type"),
                    "status": "SKIP",
                    "pass": None,
                    "reason": reason,
                    "limit_display": _limit_display(prepared),
                }
            )
            continue

        if prepared.get("rule_type") in _RATING_TYPES and not _parse_rating_floor(prepared):
            skipped.append(
                {
                    "rule_id": prepared.get("id"),
                    "rule_name": prepared.get("rule_name"),
                    "rule_type": prepared.get("rule_type"),
                    "status": "INFO",
                    "pass": None,
                    "reason": "monitoring rule — not a numeric holdings limit",
                    "limit_display": _limit_display(prepared),
                }
            )
            continue

        evaluation_status = compute_evaluation_status(prepared)
        if is_reporting_requirement(prepared) or prepared.get("rule_type") == "reporting_requirement":
            skipped.append(
                {
                    "rule_id": prepared.get("id"),
                    "rule_name": prepared.get("rule_name"),
                    "rule_type": "reporting_requirement",
                    "evaluation_status": "DESCRIPTIVE_ONLY",
                    "status": "INFO",
                    "pass": None,
                    "reason": "operational/reporting requirement — not evaluable from holdings",
                    "limit_display": _limit_display(prepared),
                    **_rule_trace_fields(prepared),
                }
            )
            continue

        if evaluation_status == "DESCRIPTIVE_ONLY" and prepared.get("rule_type") in {
            "rebalancing_rule",
            "governance_requirement",
            "reporting_requirement",
            "approval_requirement",
            "minimum_bid_requirement",
            "manager_eligibility",
            "regulatory_eligibility",
            "performance_watchlist_rule",
        }:
            skipped.append(
                {
                    "rule_id": prepared.get("id"),
                    "rule_name": prepared.get("rule_name"),
                    "rule_type": prepared.get("rule_type"),
                    "status": "SKIP",
                    "pass": None,
                    "reason": "not evaluable from holdings",
                }
            )
            continue

        outcome = _evaluate_rule(prepared, holdings, firm_config=firm_config)
        if outcome is None:
            if (
                prepared.get("minimum_value")
                or prepared.get("maximum_value")
                or prepared.get("target_value")
                or prepared.get("rule_type") in _ISSUER_TYPES | _RATING_TYPES
            ):
                rule_canonicals = rule_to_canonical(prepared)
                diagnostic = mapping_diagnostic(prepared, _asset_classes(holdings))
                matched = diagnostic.get("matched_holdings_classes") or []
                if prepared.get("rule_type") in _ALLOCATION_TYPES | _TARGET_ALLOCATION_TYPES:
                    if matched:
                        reason = "evaluation failed — check rule limits and holdings fields"
                    elif not rule_canonicals and not diagnostic.get("selected_match_tier"):
                        reason = "missing asset-class ontology mapping for rule label"
                    else:
                        reason = "evaluation failed — check rule limits and holdings fields"
                elif _issuer_rule_scope(prepared) == "counterparty":
                    reason = "requires counterparty — not in holdings CSV"
                elif prepared.get("rule_type") == "duration_limit":
                    reason = (
                        "requires modified_duration — not in holdings CSV"
                        if not _portfolio_has_duration_data(holdings)
                        else "duration evaluation failed — check holdings fields"
                    )
                else:
                    reason = "no matching holdings data"
                skipped.append(
                    {
                        "rule_id": prepared.get("id"),
                        "rule_name": prepared.get("rule_name"),
                        "rule_type": prepared.get("rule_type"),
                        "status": "SKIP",
                        "pass": None,
                        "reason": reason,
                        "mapping": diagnostic,
                        **_rule_trace_fields(prepared),
                    }
                )
            continue

        results.append(
            {
                "rule_id": prepared.get("id"),
                "rule_name": prepared.get("rule_name"),
                "rule_type": prepared.get("rule_type"),
                "evaluation_status": evaluation_status,
                **_enrich_outcome(prepared, outcome),
            }
        )

    evaluated = [r for r in results if r.get("pass") is not None]
    partial_matches = [r for r in results if r.get("status") == PARTIAL_MATCH_STATUS]
    inconclusive = partial_matches
    failed = [r for r in evaluated if r.get("status") == "FAIL"]
    warnings = [r for r in evaluated if r.get("status") == "WARNING"]
    passed = [r for r in evaluated if r.get("status") == "PASS"]

    return {
        "summary": {
            "rule_source": rule_source,
            "rule_source_mode": active_mode,
            "library_document": resolved_doc,
            "source_document": source_document or resolved_doc,
            "firm_id": (firm_config.firm_id if firm_config else None),
            "firm_name": (firm_config.firm_name if firm_config else None),
            "rules_in_scope": len(rule_set),
            "evaluated": len(evaluated),
            "inconclusive": len(inconclusive),
            "partial_matches": len(partial_matches),
            "passed": len(passed),
            "breached": len(failed),
            "warnings": len(warnings),
            "skipped": len(skipped),
            "all_pass": len(failed) == 0 and len(evaluated) > 0,
        },
        "results": results,
        "skipped": skipped,
    }
