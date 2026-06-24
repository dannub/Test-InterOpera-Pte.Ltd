"""IPS / pension fund investment policy patterns (Canadian IPS style)."""

from __future__ import annotations

import re
from typing import Any

from src.extraction.parsers.base import make_candidate

PARSER_ID = "ips_parser"

_SKIP_ALLOC = frozenset(
    {
        "asset allocation",
        "target allocation",
        "asset class",
        "target",
        "maximum",
        "minimum",
        "total",
        "policy target",
        "allocation",
        "as per",
        "return objective",
        "mandate",
    }
)

_ASSET_KEYWORDS = re.compile(
    r"bond|equity|cash|yield|estate|infra|mortgage|bill|credit|income|term|government|universe|foreign|real ",
    re.I,
)

# Canada Universe Bonds 10%  (single or multiple spaces, optional leading whitespace)
_IPS_ALLOC_PERCENT = re.compile(
    r"(?:^|\n)\s*([A-Za-z][A-Za-z0-9 &\./\-',]+?)\s+(\d+(?:\.\d+)?%)\s*(?=\n|$)",
    re.MULTILINE,
)

# Cash and Short term    0%  10%  (mandate table — line must start with label)
_CASH_MINMAX_ROW = re.compile(
    r"^Cash and Short[\s\-]?term[ \t]+(\d+(?:\.\d+)?%)[ \t]+(\d+(?:\.\d+)?%)",
    re.IGNORECASE | re.MULTILINE,
)

# Bonds      75%  100%  — line-start only; avoids "Long Bonds 30%" / value-added tables
_BONDS_MINMAX_ROW = re.compile(
    r"^Bonds[ \t]+(\d+(?:\.\d+)?%)[ \t]+(\d+(?:\.\d+)?%)",
    re.IGNORECASE | re.MULTILINE,
)

_MORTGAGES_MINMAX = re.compile(
    r"^Mortgages[ \t]+(\d+(?:\.\d+)?%)[ \t]+(\d+(?:\.\d+)?%)",
    re.IGNORECASE | re.MULTILINE,
)

_MIN_AVG_QUALITY = re.compile(
    r"(minimum average quality[^.\n]{0,80}?is to be\s+[A-Z][+-]?)",
    re.IGNORECASE | re.DOTALL,
)

_NO_PURCHASES_BB = re.compile(
    r"(No purchases may be made[\s\S]{0,200}?rated\s+BB or less)",
    re.IGNORECASE,
)

_BBB_CORP_MAX = re.compile(
    r"(maximum weighting in BBB corporate issues is\s+\d+(?:\.\d+)?%)",
    re.IGNORECASE,
)

_PER_POSITION = re.compile(
    r"(not exceeding\s+\d+(?:\.\d+)?%\s+per position)",
    re.IGNORECASE,
)

_AFFILIATED_ISSUER = re.compile(
    r"(Not more than\s+\d+(?:\.\d+)?%[\s\S]{0,200}?group of affiliated companies)",
    re.IGNORECASE,
)

_SINGLE_ISSUER_CASH = re.compile(
    r"(Maximum exposure to a single or related issuer:\s*\d+(?:\.\d+)?%\s+of Cash and Short-term)",
    re.IGNORECASE,
)

_DURATION_BENCHMARK = re.compile(
    r"(duration[\s\S]{0,200}?within a range of\s*\+/?\s*-?\s*\d+(?:\.\d+)?\s+years[\s\S]{0,120}?benchmark)",
    re.IGNORECASE,
)

_CORPORATE_TOTAL_MAX = re.compile(
    r"(Corporate issues in total should not exceed\s+\d+(?:\.\d+)?%)",
    re.IGNORECASE,
)

_FOREIGN_BONDS_MAX = re.compile(
    r"(Not more than\s+\d+(?:\.\d+)?%\s+of the Canadian fixed income component shall be in foreign)",
    re.IGNORECASE | re.DOTALL,
)


def _make_rule(pattern_id: str, **kwargs: Any) -> dict[str, Any]:
    return make_candidate(parser_id=PARSER_ID, pattern_id=pattern_id, **kwargs)


def _find_on_page(pages: list[tuple[int, str]], pattern: re.Pattern[str]) -> list[tuple[int, str]]:
    hits: list[tuple[int, str]] = []
    for page_num, text in pages:
        for match in pattern.finditer(text):
            hits.append((page_num, match.group(1).strip()))
    return hits


def _is_valid_asset_name(name: str) -> bool:
    lower = name.lower().strip()
    if lower in _SKIP_ALLOC or len(lower) < 4:
        return False
    if lower.startswith("total"):
        return False
    return bool(_ASSET_KEYWORDS.search(name))


def _is_target_allocation_page(text: str) -> bool:
    """Policy target table — not benchmark or value-added objective tables."""
    lower = text.lower()
    if "representative benchmark" in lower or "value added objective" in lower:
        return False
    if "asset allocation for the pension fund" in lower:
        return True
    if "target" in lower and "asset class" in lower and "allocation" in lower:
        return True
    return False


def _parse_pct_pair(min_v: str, max_v: str) -> bool:
    """Return False when min/max pair is nonsensical (max < min)."""
    def pct(s: str) -> float:
        m = re.search(r"(\d+(?:\.\d+)?)", s)
        return float(m.group(1)) if m else 0.0

    return pct(max_v) >= pct(min_v)


def _extract_ips_allocations(pages: list[tuple[int, str]]) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []
    seen: set[str] = set()

    for page_num, text in pages:
        if not _is_target_allocation_page(text):
            continue
        for match in _IPS_ALLOC_PERCENT.finditer(text):
            name = match.group(1).strip()
            pct = match.group(2).strip()
            if not _is_valid_asset_name(name):
                continue
            key = f"{page_num}|{name.lower()}"
            if key in seen:
                continue
            seen.add(key)
            paragraph = match.group(0).strip()
            rules.append(
                _make_rule(
                    "ips.target_allocation",
                    rule_name=f"{name} target allocation",
                    rule_category="Allocation Limit",
                    rule_type="target_allocation",
                    description=f"Policy target allocation for {name}",
                    metric_type="nav_percentage",
                    target_value=pct,
                    units="% of portfolio",
                    source_page=page_num,
                    source_paragraph=paragraph,
                )
            )
    return rules


def _extract_minmax_row(
    pages: list[tuple[int, str]],
    pattern: re.Pattern[str],
    pattern_id: str,
    rule_name: str,
    category: str,
) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []
    seen: set[str] = set()
    for page_num, text in pages:
        for match in pattern.finditer(text):
            min_v = match.group(1).strip()
            max_v = match.group(2).strip()
            if not _parse_pct_pair(min_v, max_v):
                continue
            key = f"{page_num}|{rule_name}|{min_v}|{max_v}"
            if key in seen:
                continue
            seen.add(key)
            paragraph = match.group(0).strip()
            label = rule_name.replace(" allocation limit", "")
            rules.append(
                _make_rule(
                    pattern_id,
                    rule_name=rule_name,
                    rule_category=category,
                    rule_type="allocation_limit" if category == "Allocation Limit" else "liquidity_limit",
                    description=f"{label}: minimum {min_v}, maximum {max_v}",
                    metric_type="nav_percentage",
                    minimum_value=min_v,
                    maximum_value=max_v,
                    units="% of portfolio",
                    source_page=page_num,
                    source_paragraph=paragraph,
                )
            )
    return rules


def _extract_ips_credit(pages: list[tuple[int, str]]) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []

    for page_num, paragraph in _find_on_page(pages, _MIN_AVG_QUALITY):
        q = re.search(r"is to be\s+([A-Z][+-]?)", paragraph, re.I)
        rules.append(
            _make_rule(
                "ips.min_avg_quality",
                rule_name="Minimum average credit quality",
                rule_category="Credit Risk",
                description=paragraph.strip(),
                metric_type="average_credit_quality",
                minimum_value=q.group(1) if q else None,
                source_page=page_num,
                source_paragraph=paragraph.strip(),
            )
        )

    for page_num, paragraph in _find_on_page(pages, _NO_PURCHASES_BB):
        rules.append(
            _make_rule(
                "ips.no_purchases_bb",
                rule_name="Minimum purchase credit rating (no BB or lower)",
                rule_category="Credit Risk",
                description=paragraph.strip(),
                metric_type="minimum_rating",
                maximum_value="BB or less prohibited",
                source_page=page_num,
                source_paragraph=paragraph.strip(),
            )
        )
    return rules


def _extract_ips_concentration(pages: list[tuple[int, str]]) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []

    for page_num, paragraph in _find_on_page(pages, _BBB_CORP_MAX):
        pct = re.search(r"is\s+(\d+(?:\.\d+)?%)", paragraph, re.I)
        rules.append(
            _make_rule(
                "ips.bbb_corp_max",
                rule_name="Maximum BBB corporate issues",
                rule_category="Concentration Limit",
                description=paragraph.strip(),
                metric_type="nav_percentage",
                maximum_value=pct.group(1) if pct else None,
                units="% of fund",
                source_page=page_num,
                source_paragraph=paragraph.strip(),
            )
        )

    for page_num, paragraph in _find_on_page(pages, _PER_POSITION):
        pct = re.search(r"(\d+(?:\.\d+)?%)", paragraph)
        rules.append(
            _make_rule(
                "ips.per_position",
                rule_name="Maximum per position",
                rule_category="Concentration Limit",
                description=paragraph.strip(),
                metric_type="position_weight",
                maximum_value=pct.group(1) if pct else None,
                units="% of fund",
                source_page=page_num,
                source_paragraph=paragraph.strip(),
            )
        )

    for page_num, paragraph in _find_on_page(pages, _AFFILIATED_ISSUER):
        pct = re.search(r"Not more than\s+(\d+(?:\.\d+)?%)", paragraph, re.I)
        rules.append(
            _make_rule(
                "ips.affiliated_issuer",
                rule_name="Single affiliated issuer group limit",
                rule_category="Concentration Limit",
                description=paragraph.strip(),
                metric_type="issuer_concentration",
                maximum_value=pct.group(1) if pct else None,
                units="% of fund",
                source_page=page_num,
                source_paragraph=paragraph.strip(),
            )
        )

    for page_num, paragraph in _find_on_page(pages, _SINGLE_ISSUER_CASH):
        pct = re.search(r"issuer:\s*(\d+(?:\.\d+)?%)", paragraph, re.I)
        rules.append(
            _make_rule(
                "ips.single_issuer_cash",
                rule_name="Maximum single issuer (cash and short term)",
                rule_category="Concentration Limit",
                description=paragraph.strip(),
                metric_type="issuer_concentration",
                maximum_value=pct.group(1) if pct else None,
                units="% of cash and short term",
                source_page=page_num,
                source_paragraph=paragraph.strip(),
            )
        )

    for page_num, paragraph in _find_on_page(pages, _CORPORATE_TOTAL_MAX):
        pct = re.search(r"exceed\s+(\d+(?:\.\d+)?%)", paragraph, re.I)
        rules.append(
            _make_rule(
                "ips.corporate_total_max",
                rule_name="Maximum corporate issues total",
                rule_category="Concentration Limit",
                description=paragraph.strip(),
                metric_type="nav_percentage",
                maximum_value=pct.group(1) if pct else None,
                units="% of fund",
                source_page=page_num,
                source_paragraph=paragraph.strip(),
            )
        )

    for page_num, paragraph in _find_on_page(pages, _FOREIGN_BONDS_MAX):
        pct = re.search(r"Not more than\s+(\d+(?:\.\d+)?%)", paragraph, re.I)
        rules.append(
            _make_rule(
                "ips.foreign_bonds_max",
                rule_name="Maximum foreign bond component",
                rule_category="Allocation Limit",
                description=paragraph.strip(),
                metric_type="nav_percentage",
                maximum_value=pct.group(1) if pct else None,
                units="% of Canadian fixed income",
                source_page=page_num,
                source_paragraph=paragraph.strip(),
            )
        )
    return rules


def _extract_ips_duration(pages: list[tuple[int, str]]) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []
    for page_num, paragraph in _find_on_page(pages, _DURATION_BENCHMARK):
        band = re.search(r"\+/?\s*-?\s*(\d+(?:\.\d+)?)\s+years", paragraph, re.I)
        rules.append(
            _make_rule(
                "ips.duration_benchmark",
                rule_name="Duration vs benchmark",
                rule_category="Market Risk",
                description=paragraph.strip(),
                metric_type="duration",
                maximum_value=f"benchmark ± {band.group(1)} years" if band else None,
                units="years",
                source_page=page_num,
                source_paragraph=paragraph.strip(),
            )
        )
    return rules


def parse_ips_rules(pages: list[tuple[int, str]]) -> list[dict[str, Any]]:
    """Extract IPS-style portfolio compliance rules."""
    rules: list[dict[str, Any]] = []
    rules.extend(_extract_ips_allocations(pages))
    rules.extend(_extract_minmax_row(pages, _CASH_MINMAX_ROW, "ips.cash_minmax", "Cash and short term allocation limit", "Liquidity Risk"))
    rules.extend(_extract_minmax_row(pages, _BONDS_MINMAX_ROW, "ips.bonds_minmax", "Bonds allocation limit", "Allocation Limit"))
    rules.extend(_extract_minmax_row(pages, _MORTGAGES_MINMAX, "ips.mortgages_minmax", "Mortgages allocation limit", "Allocation Limit"))
    rules.extend(_extract_ips_credit(pages))
    rules.extend(_extract_ips_concentration(pages))
    rules.extend(_extract_ips_duration(pages))
    return rules
