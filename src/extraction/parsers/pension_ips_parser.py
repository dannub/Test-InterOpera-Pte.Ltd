"""Large public pension IPS — strategic allocation tables (LACERA-style)."""

from __future__ import annotations

import re
from typing import Any

from src.extraction.parsers.base import make_candidate

PARSER_ID = "pension_ips_parser"

_SKIP_ALLOC_NAMES = frozenset(
    {
        "total fund",
        "asset class",
        "target allocation",
        "allocation range",
        "minimum",
        "maximum",
        "table",
        "benchmark",
        "expected return",
        "volatility",
    }
)

# Global Equity 35.0 +/- 7
_ALLOC_SYMMETRIC = re.compile(
    r"^([A-Za-z][A-Za-z0-9 &\-/']+?)\s+(\d+(?:\.\d+)?)\s+\+/-\s+(\d+(?:\.\d+)?)\s*$",
    re.MULTILINE,
)

# Opportunistic Real Estate 2.0 +1/- 2
_ALLOC_ASYMMETRIC = re.compile(
    r"^([A-Za-z][A-Za-z0-9 &\-/']+?)\s+(\d+(?:\.\d+)?)\s+\+(\d+(?:\.\d+)?)/-\s*(\d+(?:\.\d+)?)\s*$",
    re.MULTILINE,
)

# Emerging manager: Global Equities 0% 5%
_EM_MINMAX = re.compile(
    r"^(Global Equities|Fixed Income|Real Estate|Private Equity|Hedge Funds\d*|Total Fund)"
    r"\s+(\d+(?:\.\d+)?)%\s+(\d+(?:\.\d+)?%)\s*$",
    re.MULTILINE | re.IGNORECASE,
)

_BBB_RATING_FLOOR = re.compile(
    r'(typically rated\s+[""\u201c]BBB[""\u201d]\s+or above[^.\n]{0,100})',
    re.IGNORECASE,
)

_REBALANCING = re.compile(
    r"(rebalances the Fund['\u2019]?s portfolio in accordance with established guidelines and procedures\s+"
    r"to adhere to its\s+approved strategic asset allocation[^.\n]{0,160})",
    re.IGNORECASE | re.DOTALL,
)

_PERFORMANCE_OBJECTIVE = re.compile(
    r"(generate risk-adjusted returns that meet or exceed its\s+defined actuarial target[^.\n]{0,120})",
    re.IGNORECASE | re.DOTALL,
)


def _is_pension_ips_document(pages: list[tuple[int, str]]) -> bool:
    sample = "\n".join(text for _, text in pages[:25])
    if "Approved Asset Allocation" in sample and "+/-" in sample:
        return True
    if "LACERA" in sample and "Strategic Asset Allocation" in sample:
        return True
    if "Target \nAllocation" in sample or "Target Allocation (%)" in sample:
        if "+/-" in sample or "+1/-" in sample:
            return True
    return False


def _valid_name(name: str) -> bool:
    lower = name.lower().strip()
    if lower in _SKIP_ALLOC_NAMES or len(lower) < 3:
        return False
    if lower.startswith("table"):
        return False
    return True


def _pct(value: float) -> str:
    return f"{value:g}%"


def _symmetric_bands(target: float, band: float) -> tuple[str, str, str]:
    return _pct(target - band), _pct(target), _pct(target + band)


def _asymmetric_bands(target: float, up: float, down: float) -> tuple[str, str, str]:
    return _pct(target - down), _pct(target), _pct(target + up)


def _in_allocation_table(text: str) -> bool:
    lower = text.lower()
    return "approved asset allocation" in lower or "table 1" in lower


def _in_emerging_manager_table(text: str) -> bool:
    return "emerging manager allocation ranges" in text.lower()


def parse_pension_ips_rules(pages: list[tuple[int, str]]) -> list[dict[str, Any]]:
    if not _is_pension_ips_document(pages):
        return []

    rules: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _add(key: str, **kwargs: Any) -> None:
        if key in seen:
            return
        seen.add(key)
        rules.append(make_candidate(parser_id=PARSER_ID, **kwargs))

    for page_num, text in pages:
        if _in_allocation_table(text):
            for match in _ALLOC_SYMMETRIC.finditer(text):
                name = match.group(1).strip()
                if not _valid_name(name):
                    continue
                target = float(match.group(2))
                band = float(match.group(3))
                min_v, mid_v, max_v = _symmetric_bands(target, band)
                paragraph = match.group(0).strip()
                _add(
                    f"symm|{name}|{mid_v}",
                    pattern_id="pension.alloc_symmetric",
                    rule_name=f"{name} strategic allocation band",
                    rule_category="Allocation Limit",
                    rule_type="allocation_band",
                    description=f"{name}: target {mid_v}, range +/- {band:g}%",
                    metric_type="nav_percentage",
                    minimum_value=min_v,
                    target_value=mid_v,
                    maximum_value=max_v,
                    units="% of fund",
                    source_page=page_num,
                    source_paragraph=paragraph,
                )

            for match in _ALLOC_ASYMMETRIC.finditer(text):
                name = match.group(1).strip()
                if not _valid_name(name):
                    continue
                target = float(match.group(2))
                up = float(match.group(3))
                down = float(match.group(4))
                min_v, mid_v, max_v = _asymmetric_bands(target, up, down)
                paragraph = match.group(0).strip()
                _add(
                    f"asym|{name}|{mid_v}",
                    pattern_id="pension.alloc_asymmetric",
                    rule_name=f"{name} strategic allocation band",
                    rule_category="Allocation Limit",
                    rule_type="allocation_band",
                    description=f"{name}: target {mid_v}, range +{up:g}%/-{down:g}%",
                    metric_type="nav_percentage",
                    minimum_value=min_v,
                    target_value=mid_v,
                    maximum_value=max_v,
                    units="% of fund",
                    source_page=page_num,
                    source_paragraph=paragraph,
                )

        if _in_emerging_manager_table(text):
            for match in _EM_MINMAX.finditer(text):
                name = match.group(1).strip()
                if name.lower().startswith("total"):
                    continue
                min_v = match.group(2).strip()
                max_v = match.group(3).strip()
                if not min_v.endswith("%"):
                    min_v = f"{min_v}%"
                paragraph = match.group(0).strip()
                _add(
                    f"em|{name}|{min_v}|{max_v}",
                    pattern_id="pension.emerging_manager_range",
                    rule_name=f"{name} emerging manager allocation range",
                    rule_category="Allocation Limit",
                    rule_type="allocation_limit",
                    description=f"{name}: minimum {min_v}, maximum {max_v} for emerging managers",
                    metric_type="nav_percentage",
                    minimum_value=min_v,
                    maximum_value=max_v,
                    units="% of asset class",
                    source_page=page_num,
                    source_paragraph=paragraph,
                )

        for match in _BBB_RATING_FLOOR.finditer(text):
            paragraph = match.group(1).strip()
            _add(
                f"bbb|{page_num}",
                pattern_id="pension.bbb_rating_floor",
                rule_name="Minimum investment grade bond rating",
                rule_category="Credit Risk",
                rule_type="credit_rating_limit",
                description=paragraph,
                metric_type="minimum_rating",
                minimum_value="BBB",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _REBALANCING.finditer(text):
            paragraph = match.group(1).strip()
            _add(
                f"rebal|{page_num}",
                pattern_id="pension.rebalancing_policy",
                rule_name="Strategic asset allocation rebalancing",
                rule_category="Operational Rule",
                rule_type="rebalancing_rule",
                description=paragraph,
                metric_type="rebalancing_frequency",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _PERFORMANCE_OBJECTIVE.finditer(text):
            paragraph = match.group(1).strip()
            _add(
                f"perf|{page_num}",
                pattern_id="pension.performance_objective",
                rule_name="Actuarial return performance objective",
                rule_category="Operational Rule",
                rule_type="performance_objective",
                description=paragraph,
                metric_type="return_objective",
                source_page=page_num,
                source_paragraph=paragraph,
            )

    return rules
