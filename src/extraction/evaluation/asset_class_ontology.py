"""Asset-class ontology with geography-aware, confidence-scored mapping."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from typing import Any, Literal

MatchType = Literal[
    "exact_match",
    "alias_match",
    "category_match",
    "parent_class_match",
    "approximate_match",
    "no_match",
]

MATCH_TIER_ORDER: tuple[MatchType, ...] = (
    "exact_match",
    "alias_match",
    "category_match",
    "parent_class_match",
    "approximate_match",
)

HIGH_CONFIDENCE_THRESHOLD = 0.8

# Explicit high-confidence cross-taxonomy pairs (rule key, holding key) → confidence.
# US-specific rules are intentionally excluded — geography must appear in holdings.
EXPLICIT_ALIASES: dict[tuple[str, str], float] = {
    ("cash & equivalent", "cash & cash equivalents"): 0.98,
    ("cash & equivalents", "cash & cash equivalents"): 0.98,
    ("non core bonds", "high yield bonds"): 0.88,
    ("non core bonds", "foreign currency bonds"): 0.88,
    ("emd local currency", "foreign currency bonds"): 0.85,
    ("fixed income", "singapore government securities"): 0.9,
    ("fixed income", "investment grade corporate bonds"): 0.9,
    ("fixed income", "high yield bonds"): 0.9,
    ("fixed income", "structured credit"): 0.9,
    ("fixed income", "foreign currency bonds"): 0.9,
    ("us high yield", "high yield bonds"): 0.95,
}

HOLDINGS_ALIASES: dict[str, tuple[str, ...]] = {
    "singapore government securities": ("government_bonds", "sovereign_debt", "fixed_income"),
    "sgs": ("government_bonds", "sovereign_debt", "fixed_income"),
    "mas bills": ("government_bonds", "sovereign_debt", "fixed_income"),
    "investment grade corporate bonds": ("corporate_bonds", "investment_grade", "fixed_income"),
    "high yield bonds": ("high_yield", "non_investment_grade"),
    "structured credit": ("structured_products", "securitized", "fixed_income"),
    "foreign currency bonds": ("foreign_currency_bonds", "fixed_income", "non_core_bonds"),
    "cash & cash equivalents": ("cash", "cash_equivalent"),
    "cash and cash equivalents": ("cash", "cash_equivalent"),
    "cash equivalents": ("cash", "cash_equivalent"),
}

RULE_ALIASES: dict[str, tuple[str, ...]] = {
    "global equity": ("global_equity",),
    "developed market equity": ("developed_market_equity",),
    "emerging market equity": ("emerging_market_equity",),
    "private equity": ("private_equity",),
    "real estate": ("real_estate", "real_assets"),
    "infrastructure": ("infrastructure", "real_assets"),
    "real assets": ("real_assets",),
    "timberland and farmland": ("real_assets", "infrastructure"),
    "private debt": ("private_debt",),
    "fixed income": ("fixed_income",),
    "us core bonds": ("government_bonds", "corporate_bonds", "investment_grade"),
    "us core bods": ("government_bonds", "corporate_bonds", "investment_grade"),
    "us treasuries": ("government_bonds", "sovereign_debt"),
    "us corporates": ("corporate_bonds", "investment_grade"),
    "us securitized": ("securitized", "structured_products"),
    "us gov't related": ("government_bonds",),
    "us government related": ("government_bonds",),
    "non core bonds": ("non_core_bonds", "high_yield", "foreign_currency_bonds", "emerging_market_debt"),
    "us high yield": ("high_yield", "non_investment_grade"),
    "emd local currency": ("emerging_market_debt", "foreign_currency_bonds"),
    "cash & equivalent": ("cash", "cash_equivalent"),
    "cash & equivalents": ("cash", "cash_equivalent"),
    "total cash": ("cash", "cash_equivalent"),
}

CANONICAL_PARENTS: dict[str, tuple[str, ...]] = {
    "government_bonds": ("fixed_income",),
    "sovereign_debt": ("fixed_income", "government_bonds"),
    "corporate_bonds": ("fixed_income",),
    "investment_grade": ("fixed_income", "corporate_bonds"),
    "high_yield": ("fixed_income", "non_core_bonds"),
    "non_investment_grade": ("fixed_income", "non_core_bonds"),
    "securitized": ("fixed_income",),
    "structured_products": ("fixed_income", "securitized"),
    "foreign_currency_bonds": ("fixed_income", "non_core_bonds"),
    "emerging_market_debt": ("fixed_income", "non_core_bonds"),
    "cash_equivalent": ("cash",),
    "infrastructure": ("real_assets",),
    "real_estate": ("real_assets",),
    "developed_market_equity": ("global_equity",),
    "emerging_market_equity": ("global_equity",),
}

_GEO_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("singapore", re.compile(r"\b(singapore|sgs|mas bill)\b", re.I)),
    ("us", re.compile(r"\b(us|u\.s\.|united states|treasur)\b", re.I)),
    ("emerging", re.compile(r"\bemerging\s+market", re.I)),
    ("developed", re.compile(r"\bdeveloped\s+market", re.I)),
    ("global", re.compile(r"\bglobal\b", re.I)),
    ("europe", re.compile(r"\b(europe|european)\b", re.I)),
]

_GEO_SPECIFIC_RULE_MARKERS = re.compile(
    r"\b(us|u\.s\.|singapore|emerging\s+market|developed\s+market|europe|european|global)\b",
    re.I,
)

_US_GEO_RULE = re.compile(
    r"^us\s+|\bus\s+(treasur|bond|corporate|gov|government|high\s+yield|securitiz|core)",
    re.I,
)

PARTIAL_MATCH_STATUS = "PARTIAL_MATCH"
PARTIAL_MATCH_REASON = "PARTIAL_MATCH: geography-specific rule without matching holdings geography"


@dataclass
class HoldingMatch:
    holding_label: str
    match_type: MatchType
    confidence: float
    reason: str


@dataclass
class MappingResolution:
    rule_label: str
    rule_canonical: list[str]
    rule_geography: str | None
    matches: list[HoldingMatch] = field(default_factory=list)
    matched_holdings_classes: list[str] = field(default_factory=list)
    approximate_labels: list[str] = field(default_factory=list)
    selected_match_tier: MatchType | None = None
    overall_match_type: MatchType = "no_match"
    overall_confidence: float = 0.0
    partial_mapping: bool = False
    compliance_eligible: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule_asset_class": self.rule_label,
            "rule_canonical": self.rule_canonical,
            "rule_geography": self.rule_geography,
            "matched_holdings_classes": self.matched_holdings_classes,
            "approximate_holdings_classes": self.approximate_labels,
            "selected_match_tier": self.selected_match_tier,
            "match_details": [
                {
                    "holding": m.holding_label,
                    "match_type": m.match_type,
                    "confidence": round(m.confidence, 2),
                    "reason": m.reason,
                }
                for m in self.matches
            ],
            "overall_match_type": self.overall_match_type,
            "overall_confidence": round(self.overall_confidence, 2),
            "partial_mapping": self.partial_mapping,
            "compliance_eligible": self.compliance_eligible,
        }


def normalize_label(value: str | None) -> str:
    text = html.unescape(value or "")
    text = re.sub(r"\s+", " ", text.lower().strip())
    text = re.sub(r"\s*\([^)]*\)", "", text).strip()
    return text


def extract_geography(label: str) -> str | None:
    for geo, pattern in _GEO_PATTERNS:
        if pattern.search(label):
            return geo
    return None


def rule_requires_geography(label: str) -> bool:
    return bool(_GEO_SPECIFIC_RULE_MARKERS.search(label))


def is_us_geography_rule(label: str) -> bool:
    """True for US Treasuries, US Corporates, US Gov't Related, US Core Bonds, etc."""
    key = normalize_label(label)
    return extract_geography(key) == "us" or bool(_US_GEO_RULE.search(key))


def holding_has_rule_geography(rule_label: str, holding_label: str) -> bool:
    """Holdings must carry explicit geography before US/EU/etc. rules can breach-test."""
    rule_geo = extract_geography(normalize_label(rule_label))
    if not rule_geo:
        return True
    hold_geo = extract_geography(normalize_label(holding_label))
    return hold_geo == rule_geo


def _expand_canonicals(slugs: set[str]) -> set[str]:
    expanded = set(slugs)
    for slug in list(slugs):
        for parent in CANONICAL_PARENTS.get(slug, ()):
            expanded.add(parent)
    return expanded


def holdings_to_canonical(asset_class: str) -> set[str]:
    key = normalize_label(asset_class)
    if not key:
        return set()
    if key in HOLDINGS_ALIASES:
        return set(HOLDINGS_ALIASES[key])

    slugs: set[str] = set()
    if "cash" in key:
        slugs.add("cash")
    if any(tok in key for tok in ("government", "sovereign", "sgs")):
        slugs.update({"government_bonds", "sovereign_debt", "fixed_income"})
    if "treasury" in key and "bill" not in key:
        slugs.update({"government_bonds", "sovereign_debt", "fixed_income"})
    if "corporate" in key and "bond" in key:
        slugs.update({"corporate_bonds", "fixed_income"})
    if "high yield" in key:
        slugs.update({"high_yield", "non_investment_grade", "fixed_income"})
    if "structured" in key or "abs" in key:
        slugs.update({"structured_products", "securitized", "fixed_income"})
    if "equity" in key:
        if "emerging" in key:
            slugs.add("emerging_market_equity")
        elif "developed" in key:
            slugs.add("developed_market_equity")
        else:
            slugs.add("global_equity")
    if "bill" in key or "money market" in key:
        slugs.update({"cash_equivalent", "cash"})
    if "bond" in key or "fixed income" in key:
        slugs.add("fixed_income")
    return slugs


def _rule_asset_label(rule: dict[str, Any]) -> str:
    for field_name in ("asset_class", "subject"):
        value = rule.get(field_name)
        if value:
            return normalize_label(str(value))
    name = normalize_label(rule.get("rule_name") or "")
    return re.sub(
        r"\s+(strategic allocation band|allocation limit|allocation range|target allocation)$",
        "",
        name,
    )


def rule_to_canonical(rule: dict[str, Any]) -> set[str]:
    label = _rule_asset_label(rule)
    if not label:
        return set()
    if label in RULE_ALIASES:
        return set(RULE_ALIASES[label])
    if label in HOLDINGS_ALIASES:
        return set(HOLDINGS_ALIASES[label])
    slugs: set[str] = set()
    if "equity" in label:
        if "emerging" in label:
            slugs.add("emerging_market_equity")
        elif "developed" in label:
            slugs.add("developed_market_equity")
        elif "private" in label:
            slugs.add("private_equity")
        else:
            slugs.add("global_equity")
    if "real estate" in label:
        slugs.add("real_estate")
    if "infrastructure" in label:
        slugs.add("infrastructure")
    if "fixed income" in label or "bond" in label:
        slugs.add("fixed_income")
    if "cash" in label:
        slugs.update({"cash", "cash_equivalent"})
    return slugs


def _direct_canonical_overlap(rule_canonicals: set[str], holding_canonicals: set[str]) -> bool:
    return bool(rule_canonicals & holding_canonicals)


def _parent_class_overlap(rule_canonicals: set[str], holding_canonicals: set[str]) -> bool:
    """Overlap only via parent rollup on holdings side (not direct slug match)."""
    if not rule_canonicals:
        return False
    expanded = _expand_canonicals(holding_canonicals)
    return bool((rule_canonicals & expanded) - (rule_canonicals & holding_canonicals))


def _canonical_overlap(rule_canonicals: set[str], holding_canonicals: set[str]) -> bool:
    return _direct_canonical_overlap(rule_canonicals, holding_canonicals) or _parent_class_overlap(
        rule_canonicals, holding_canonicals
    )


def _is_sovereign_family(canonicals: set[str]) -> bool:
    return bool(canonicals & {"government_bonds", "sovereign_debt"})


def _us_geo_partial_match(rule_label: str, holding_label: str) -> HoldingMatch:
    return HoldingMatch(
        holding_label=holding_label,
        match_type="approximate_match",
        confidence=0.35,
        reason=(
            f"US-specific rule '{rule_label}' cannot map to '{holding_label}' "
            f"without explicit US geography in holdings (confidence ≤ 0.8)"
        ),
    )


def _score_pair(rule_label: str, holding_label: str) -> HoldingMatch:
    r_key = normalize_label(rule_label)
    h_key = normalize_label(holding_label)

    if r_key == h_key:
        return HoldingMatch(
            holding_label=holding_label,
            match_type="exact_match",
            confidence=1.0,
            reason="Exact label match",
        )

    alias_conf = EXPLICIT_ALIASES.get((r_key, h_key))
    if alias_conf is not None:
        return HoldingMatch(
            holding_label=holding_label,
            match_type="alias_match",
            confidence=alias_conf,
            reason="Registered cross-taxonomy alias",
        )

    if is_us_geography_rule(r_key) and not holding_has_rule_geography(rule_label, holding_label):
        rule_canonicals = (
            set(RULE_ALIASES[r_key])
            if r_key in RULE_ALIASES
            else rule_to_canonical({"asset_class": rule_label})
        )
        holding_canonicals = holdings_to_canonical(holding_label)
        if _canonical_overlap(rule_canonicals, holding_canonicals):
            return _us_geo_partial_match(rule_label, holding_label)
        return HoldingMatch(
            holding_label=holding_label,
            match_type="no_match",
            confidence=0.0,
            reason="No shared asset-class family",
        )

    rule_canonicals = (
        set(RULE_ALIASES[r_key])
        if r_key in RULE_ALIASES
        else rule_to_canonical({"asset_class": rule_label})
    )
    holding_canonicals = holdings_to_canonical(holding_label)

    if not _canonical_overlap(rule_canonicals, holding_canonicals):
        return HoldingMatch(
            holding_label=holding_label,
            match_type="no_match",
            confidence=0.0,
            reason="No shared asset-class family",
        )

    if _direct_canonical_overlap(rule_canonicals, holding_canonicals):
        match_type: MatchType = "category_match"
        confidence = 0.9
        reason = "Shared canonical asset-class slug"
    else:
        match_type = "parent_class_match"
        confidence = 0.82
        reason = "Shared parent asset-class family only"

    rule_geo = extract_geography(r_key)
    hold_geo = extract_geography(h_key)

    if rule_geo and hold_geo and rule_geo != hold_geo:
        return HoldingMatch(
            holding_label=holding_label,
            match_type="approximate_match",
            confidence=0.35,
            reason=(
                f"Geography mismatch: rule targets {rule_geo}, "
                f"holding is {hold_geo} (same bond family, not interchangeable)"
            ),
        )

    if rule_geo and not hold_geo:
        if _is_sovereign_family(rule_canonicals) and _is_sovereign_family(holding_canonicals):
            return HoldingMatch(
                holding_label=holding_label,
                match_type="approximate_match",
                confidence=0.35,
                reason=(
                    f"Rule requires {rule_geo} sovereign debt; "
                    f"holding is sovereign without matching geography"
                ),
            )

    return HoldingMatch(
        holding_label=holding_label,
        match_type=match_type,
        confidence=confidence,
        reason=reason,
    )


def _select_match_tier(matches: list[HoldingMatch]) -> MatchType | None:
    """Pick highest-priority tier present; lower tiers are excluded."""
    for tier in MATCH_TIER_ORDER:
        if any(m.match_type == tier for m in matches):
            return tier
    return None


def _apply_match_priority(resolution: MappingResolution) -> None:
    """Enforce exact > alias > category > parent_class; never mix tiers."""
    if not resolution.matches:
        return

    tier = _select_match_tier(resolution.matches)
    resolution.selected_match_tier = tier
    if not tier:
        return

    tier_matches = [m for m in resolution.matches if m.match_type == tier]
    resolution.matches = tier_matches

    if tier == "approximate_match":
        resolution.approximate_labels = [m.holding_label for m in tier_matches]
        resolution.matched_holdings_classes = []
        return

    resolution.approximate_labels = []
    resolution.matched_holdings_classes = [
        m.holding_label
        for m in tier_matches
        if m.confidence >= HIGH_CONFIDENCE_THRESHOLD
    ]


def resolve_rule_holdings_mapping(
    rule: dict[str, Any],
    holdings_asset_classes: list[str],
) -> MappingResolution:
    rule_label = rule.get("asset_class") or _rule_asset_label(rule)
    rule_canonicals = sorted(rule_to_canonical(rule))
    rule_geo = extract_geography(normalize_label(rule_label))

    resolution = MappingResolution(
        rule_label=rule_label,
        rule_canonical=rule_canonicals,
        rule_geography=rule_geo,
    )

    if not rule_canonicals and not rule_label:
        return resolution

    all_matches: list[HoldingMatch] = []
    for holding_label in holdings_asset_classes:
        scored = _score_pair(rule_label, holding_label)
        if scored.match_type != "no_match":
            all_matches.append(scored)

    resolution.matches = all_matches
    _apply_match_priority(resolution)

    if resolution.matches:
        best = max(resolution.matches, key=lambda m: m.confidence)
        resolution.overall_match_type = best.match_type
        resolution.overall_confidence = best.confidence

    resolution.partial_mapping = bool(
        resolution.approximate_labels
        or (
            resolution.matches
            and resolution.selected_match_tier == "approximate_match"
        )
        or (
            resolution.matches
            and not resolution.matched_holdings_classes
            and resolution.selected_match_tier not in (None, "approximate_match")
        )
        or (
            is_us_geography_rule(normalize_label(rule_label))
            and resolution.matches
            and not resolution.matched_holdings_classes
        )
    )
    resolution.compliance_eligible = bool(
        resolution.matched_holdings_classes
        and not resolution.partial_mapping
        and (
            not is_us_geography_rule(normalize_label(rule_label))
            or all(
                holding_has_rule_geography(rule_label, label)
                for label in resolution.matched_holdings_classes
            )
        )
    ) or (
        not resolution.matches and not resolution.partial_mapping
    )
    return resolution


def map_holdings_to_rule(
    rule: dict[str, Any],
    holdings_asset_classes: list[str],
) -> tuple[list[str], set[str], set[str]]:
    """Backward-compatible API — returns only high-confidence matches."""
    resolution = resolve_rule_holdings_mapping(rule, holdings_asset_classes)
    matched_canonicals: set[str] = set()
    for label in resolution.matched_holdings_classes:
        matched_canonicals.update(holdings_to_canonical(label))
    return (
        resolution.matched_holdings_classes,
        set(resolution.rule_canonical),
        matched_canonicals,
    )


def mapping_diagnostic(
    rule: dict[str, Any],
    holdings_asset_classes: list[str],
) -> dict[str, Any]:
    resolution = resolve_rule_holdings_mapping(rule, holdings_asset_classes)
    unmapped = [
        c
        for c in holdings_asset_classes
        if c not in resolution.matched_holdings_classes
        and c not in resolution.approximate_labels
    ]
    out = resolution.to_dict()
    out["unmapped_portfolio_classes"] = unmapped
    out["portfolio_exposure_pct"] = 0.0
    return out
