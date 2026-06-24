"""Universal fallback — always runs; catches common IPS patterns across formats."""

from __future__ import annotations

import re
from typing import Any

from src.extraction.parsers.base import make_candidate

PARSER_ID = "universal_parser"

# Pages likely to contain portfolio compliance (skip governance boilerplate)
_COMPLIANCE_PAGE = re.compile(
    r"allocation|target\s+allocation|strategic asset|approved asset|mandate|"
    r"diversification|concentration|not more than|shall not exceed|minimum|maximum|"
    r"credit rating|rated at least|maturity|duration|liquidity|rebalanc",
    re.IGNORECASE,
)

_SKIP_PAGE = re.compile(
    r"corporate governance|poison pill|board meeting|engagement policy|"
    r"proxy voting|executive compensation|stewardship principles",
    re.IGNORECASE,
)

_SKIP_NAMES = frozenset(
    {
        "total",
        "total fund",
        "asset class",
        "minimum",
        "maximum",
        "target",
        "allocation",
        "table",
        "benchmark",
        "expected return",
        "volatility",
    }
)

# Public Equity 40% 50% 60%
_BAND_THREE = re.compile(
    r"^([A-Za-z][A-Za-z0-9 &\-/']{2,55}?)\s+(\d+(?:\.\d+)?%)\s+(\d+(?:\.\d+)?%)\s+(\d+(?:\.\d+)?%)\s*$",
    re.MULTILINE,
)

# Global Equity 35.0 +/- 7
_ALLOC_SYMMETRIC = re.compile(
    r"^([A-Za-z][A-Za-z0-9 &\-/']{2,55}?)\s+(\d+(?:\.\d+)?)\s+\+/-\s+(\d+(?:\.\d+)?)\s*$",
    re.MULTILINE,
)

# Opportunistic Real Estate 2.0 +1/- 2
_ALLOC_ASYMMETRIC = re.compile(
    r"^([A-Za-z][A-Za-z0-9 &\-/']{2,55}?)\s+(\d+(?:\.\d+)?)\s+\+(\d+(?:\.\d+)?)/-\s*(\d+(?:\.\d+)?)\s*$",
    re.MULTILINE,
)

# Cash and Short term 0% 10%  OR  Bonds 75% 100%
_MINMAX_LINE = re.compile(
    r"^([A-Za-z][A-Za-z0-9 &\-/']{2,50}?)\s+(\d+(?:\.\d+)?%)\s+(\d+(?:\.\d+)?%)\s*$",
    re.MULTILINE,
)

# Canada Universe Bonds 10%  (single target on allocation pages)
_SINGLE_PCT = re.compile(
    r"(?:^|\n)\s*([A-Za-z][A-Za-z0-9 &\./\-',]{3,50}?)\s+(\d+(?:\.\d+)?%)\s*(?=\n|$)",
    re.MULTILINE,
)

_ASSET_WORD = re.compile(
    r"bond|equity|cash|yield|estate|infra|mortgage|bill|credit|income|term|"
    r"government|universe|foreign|real |hedge|loan|tips|private|fixed",
    re.I,
)

# Prose limits with real numbers (not xx placeholder)
_NOT_MORE_THAN = re.compile(
    r"(Not more than\s+((?:\d+(?:\.\d+)?))\s+percent(?!\s+of\s+the\s+portfolio\s+may\s+be\s+invested\s+beyond\s+xx)[^.]{0,140})",
    re.IGNORECASE | re.DOTALL,
)

_AT_LEAST_PCT = re.compile(
    r"(at least\s+((?:\d+(?:\.\d+)?))\s+percent(?!\s+of\s+the\s+overall\s+portfolio\s+shall\s+be\s+invested\s+in\s+overnight)[^.]{0,120})",
    re.IGNORECASE,
)

_RATING_FLOOR = re.compile(
    r"((?:rated|rating)\s+(?:at least|of)\s+[""\u201c]?([A-Z][+-]?[0-9]?)[""\u201d]?\s+or\s+(?:better|higher|above)[^.]{0,80})",
    re.IGNORECASE,
)

_MATURITY_YEARS = re.compile(
    r"((?:maturing|maturity)\s+more than\s+(?:\w+\s*)?\((\d+)\)\s+years[^.]{0,80}|"
    r"not exceed\s+(\d+)\s+months)",
    re.IGNORECASE,
)

_TEMPLATE_XX = re.compile(r"\bxx\b", re.IGNORECASE)


def _pct(value: float) -> str:
    return f"{value:g}%"


def _valid_name(name: str) -> bool:
    lower = name.lower().strip()
    if lower in _SKIP_NAMES or len(lower) < 3:
        return False
    return bool(_ASSET_WORD.search(name))


def _is_compliance_page(text: str) -> bool:
    if _SKIP_PAGE.search(text):
        return False
    return bool(_COMPLIANCE_PAGE.search(text))


def _has_target_context(text: str) -> bool:
    lower = text.lower()
    return any(
        k in lower
        for k in (
            "target allocation",
            "approved asset allocation",
            "strategic asset allocation",
            "asset allocation for",
            "mandate",
            "allocation range",
        )
    )


def parse_universal_rules(pages: list[tuple[int, str]]) -> list[dict[str, Any]]:
    """Extract common compliance patterns from any investment policy PDF."""
    rules: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _add(key: str, **kwargs: Any) -> None:
        if key in seen:
            return
        seen.add(key)
        rules.append(make_candidate(parser_id=PARSER_ID, match_method="regex", **kwargs))

    for page_num, text in pages:
        if not _is_compliance_page(text):
            continue

        for match in _BAND_THREE.finditer(text):
            name, min_v, mid_v, max_v = (g.strip() for g in match.groups())
            if not _valid_name(name):
                continue
            para = match.group(0).strip()
            _add(
                f"band|{page_num}|{name}|{mid_v}",
                pattern_id="universal.band_three",
                rule_name=f"{name} allocation band",
                rule_category="Allocation Limit",
                rule_type="allocation_band",
                description=f"{name}: min {min_v}, target {mid_v}, max {max_v}",
                metric_type="nav_percentage",
                minimum_value=min_v,
                target_value=mid_v,
                maximum_value=max_v,
                units="% of portfolio",
                source_page=page_num,
                source_paragraph=para,
            )

        for match in _ALLOC_SYMMETRIC.finditer(text):
            name = match.group(1).strip()
            if not _valid_name(name):
                continue
            target, band = float(match.group(2)), float(match.group(3))
            min_v, mid_v, max_v = _pct(target - band), _pct(target), _pct(target + band)
            para = match.group(0).strip()
            _add(
                f"symm|{page_num}|{name}|{mid_v}",
                pattern_id="universal.alloc_symmetric",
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
                source_paragraph=para,
            )

        for match in _ALLOC_ASYMMETRIC.finditer(text):
            name = match.group(1).strip()
            if not _valid_name(name):
                continue
            target, up, down = float(match.group(2)), float(match.group(3)), float(match.group(4))
            min_v, mid_v, max_v = _pct(target - down), _pct(target), _pct(target + up)
            para = match.group(0).strip()
            _add(
                f"asym|{page_num}|{name}|{mid_v}",
                pattern_id="universal.alloc_asymmetric",
                rule_name=f"{name} strategic allocation band",
                rule_category="Allocation Limit",
                rule_type="allocation_band",
                description=f"{name}: target {mid_v}, +{up:g}%/-{down:g}%",
                metric_type="nav_percentage",
                minimum_value=min_v,
                target_value=mid_v,
                maximum_value=max_v,
                units="% of fund",
                source_page=page_num,
                source_paragraph=para,
            )

        for match in _MINMAX_LINE.finditer(text):
            name = match.group(1).strip()
            if not _valid_name(name):
                continue
            min_v, max_v = match.group(2).strip(), match.group(3).strip()
            para = match.group(0).strip()
            _add(
                f"minmax|{page_num}|{name}|{min_v}|{max_v}",
                pattern_id="universal.minmax_line",
                rule_name=f"{name} allocation limit",
                rule_category="Allocation Limit",
                rule_type="allocation_limit",
                description=f"{name}: minimum {min_v}, maximum {max_v}",
                metric_type="nav_percentage",
                minimum_value=min_v,
                maximum_value=max_v,
                units="% of portfolio",
                source_page=page_num,
                source_paragraph=para,
            )

        if _has_target_context(text):
            for match in _SINGLE_PCT.finditer(text):
                name, pct = match.group(1).strip(), match.group(2).strip()
                if not _valid_name(name):
                    continue
                para = match.group(0).strip()
                _add(
                    f"target|{page_num}|{name}|{pct}",
                    pattern_id="universal.target_pct",
                    rule_name=f"{name} target allocation",
                    rule_category="Allocation Limit",
                    rule_type="target_allocation",
                    description=f"Policy target allocation for {name}",
                    metric_type="nav_percentage",
                    target_value=pct,
                    units="% of portfolio",
                    source_page=page_num,
                    source_paragraph=para,
                )

        for match in _NOT_MORE_THAN.finditer(text):
            para = match.group(1).strip()
            if _TEMPLATE_XX.search(para):
                continue
            pct = match.group(2)
            _add(
                f"nmt|{page_num}|{pct}|{para[:40]}",
                pattern_id="universal.not_more_than",
                rule_name="Portfolio exposure limit",
                rule_category="Concentration Limit",
                rule_type="issuer_concentration",
                description=para,
                metric_type="nav_percentage",
                maximum_value=f"{pct}%",
                units="% of portfolio",
                source_page=page_num,
                source_paragraph=para,
            )

        for match in _AT_LEAST_PCT.finditer(text):
            para = match.group(1).strip()
            if _TEMPLATE_XX.search(para):
                continue
            pct = match.group(2)
            _add(
                f"alt|{page_num}|{pct}|{para[:40]}",
                pattern_id="universal.at_least_pct",
                rule_name="Minimum portfolio requirement",
                rule_category="Liquidity Risk",
                rule_type="liquidity_limit",
                description=para,
                metric_type="nav_percentage",
                minimum_value=f"{pct}%",
                units="% of portfolio",
                source_page=page_num,
                source_paragraph=para,
            )

        for match in _RATING_FLOOR.finditer(text):
            para = match.group(1).strip()
            rating = match.group(2).strip()
            _add(
                f"rating|{page_num}|{rating}",
                pattern_id="universal.rating_floor",
                rule_name="Minimum credit rating",
                rule_category="Credit Risk",
                rule_type="credit_rating_limit",
                description=para,
                metric_type="minimum_rating",
                minimum_value=rating,
                source_page=page_num,
                source_paragraph=para,
            )

        for match in _MATURITY_YEARS.finditer(text):
            para = match.group(0).strip()
            years = match.group(2) or match.group(3)
            if not years:
                continue
            unit = "years" if match.group(2) else "months"
            _add(
                f"mat|{page_num}|{years}|{unit}",
                pattern_id="universal.maturity_limit",
                rule_name="Maximum maturity limit",
                rule_category="Market Risk",
                rule_type="maturity_limit" if unit == "years" else "duration_limit",
                description=para[:200],
                metric_type="maturity",
                maximum_value=f"{years} {unit}",
                units=unit,
                source_page=page_num,
                source_paragraph=para[:200],
            )

    return rules
