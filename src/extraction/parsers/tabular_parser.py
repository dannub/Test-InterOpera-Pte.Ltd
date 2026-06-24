"""
Meridian / tabular fund guideline parser.

PDF text → regex on allocation tables → structured candidate rules.
"""

from __future__ import annotations

import re
from typing import Any, Callable

from src.extraction.parsers.base import make_candidate

PARSER_ID = "tabular_parser"

_ALLOCATION_BASIS = re.compile(
    r"(All limits are\s+expressed as a percentage of Net Asset Value \(NAV\).*?end-of-day basis\.)",
    re.IGNORECASE | re.DOTALL,
)
_SKIP_ROW_LABELS = frozenset(
    {
        "asset class",
        "min allocation",
        "max allocation",
        "notes",
        "risk metric",
        "limit",
        "monitoring frequency",
        "breach action",
        "report name",
        "frequency",
        "recipients",
        "key data points",
        "retention",
        "parameter",
        "specification",
    }
)

_ALLOCATION_ROW = re.compile(
    r"^(.+?)\n(\d+(?:\.\d+)?%)\n(\d+(?:\.\d+)?%)\n(.+)$",
    re.MULTILINE,
)

_MARKET_RISK_RANGE = re.compile(
    r"^([^\n]+?)\n(\d+(?:\.\d+)?\s*[–-]\s*\d+(?:\.\d+)?\s+years)\n(Daily|Weekly|Monthly)\n([^\n]+)$",
    re.MULTILINE | re.IGNORECASE,
)

_MARKET_RISK_MAX = re.compile(
    r"^([^\n]+?)\n(≤[^\n]+)\n(Daily|Weekly|Monthly)\n([^\n]+)$",
    re.MULTILINE | re.IGNORECASE,
)

_AGGREGATE_NON_IG = re.compile(
    r"(Note: Aggregate exposure to non-investment-grade instruments[^\n]+(?:\n[^\n]+)?)",
    re.IGNORECASE,
)

_SINGLE_ISSUER = re.compile(
    r"(Single Issuer Concentration:[^\n]+(?:\n[^\n]+)?more\s+than\s+\d+%\s+of\s+NAV\.)",
    re.IGNORECASE | re.DOTALL,
)

_GRE_CAP = re.compile(
    r"(Government-related entities \(GREs\) are capped at \d+% per issuer\.)",
    re.IGNORECASE,
)

_COUNTERPARTY = re.compile(
    r"(net exposure to any single\s+counterparty must not exceed \d+% of NAV\.)",
    re.IGNORECASE,
)

_CREDIT_MONITORING = re.compile(
    r"(Credit Rating Monitoring:[^\n]+(?:\n[^\n]+){0,3})",
    re.IGNORECASE,
)

_LIQUIDITY = re.compile(
    r"(Liquid assets \(SGS \+ MAS Bills \+ Cash\) must constitute a minimum of \d+% of NAV under\s+normal conditions and \d+% under stress[^\.]+\.)",
    re.IGNORECASE | re.DOTALL,
)

_REPORTING_ROW = re.compile(
    r"^(Daily NAV Report|Portfolio Holdings Report|Risk Dashboard|"
    r"Monthly Performance Report|Quarterly Investor Letter|Annual Compliance Report)\n"
    r"(Daily T\+1|Monthly T\+5|Quarterly T\+15|Annual)\n"
    r"([^\n]+)\n([^\n]+)\n([^\n]+)$",
    re.MULTILINE,
)

_AUDIT_BULLET = re.compile(
    r"(\x7f [^\n]+(?:\n(?!\x7f )[^\n]+)*)",
    re.MULTILINE,
)

_BREACH_REPORTING = re.compile(
    r"(Any breach of the investment guidelines set out in this document must be reported[^\n]+(?:\n[^\n]+){0,4})",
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


def _extract_allocation_limits(pages: list[tuple[int, str]]) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []
    nav_context = (
        "All limits are expressed as a percentage of Net Asset Value (NAV) "
        "and must be maintained on both a pre-trade and end-of-day basis."
    )

    for page_num, text in pages:
        for match in _ALLOCATION_ROW.finditer(text):
            name = match.group(1).strip()
            if name.lower() in _SKIP_ROW_LABELS:
                continue
            min_val = match.group(2).strip()
            max_val = match.group(3).strip()
            notes = match.group(4).strip()
            paragraph = match.group(0).strip()
            rules.append(
                _make_rule(
                    "tabular.allocation_row",
                    rule_name=f"{name} allocation limit",
                    rule_category="Allocation Limit",
                    description=notes,
                    metric_type="NAV percentage",
                    minimum_value=min_val,
                    maximum_value=max_val,
                    units="% of NAV",
                    source_page=page_num,
                    source_paragraph=paragraph,
                )
            )

    # Section intro (NAV basis) — verbatim when present
    for page_num, paragraph in _find_on_page(pages, _ALLOCATION_BASIS):
        rules.insert(
            0,
            _make_rule(
                "tabular.allocation_basis",
                rule_name="Allocation limits basis",
                rule_category="Allocation Limit",
                description=paragraph,
                metric_type="NAV percentage",
                units="% of NAV",
                source_page=page_num,
                source_paragraph=paragraph,
            ),
        )
        break

    return rules


def _extract_aggregate_non_ig(pages: list[tuple[int, str]]) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []
    for page_num, paragraph in _find_on_page(pages, _AGGREGATE_NON_IG):
        max_match = re.search(r"must not exceed\s+(\d+(?:\.\d+)?%)\s+of NAV", paragraph, re.I)
        breach_match = re.search(
            r"Breaches of allocation limits must be reported to the Risk & Compliance Committee "
            r"within 24 hours and remedied within 5 business days\.",
            paragraph,
            re.I,
        )
        rules.append(
            _make_rule(
                "tabular.aggregate_non_ig",
                rule_name="Aggregate non-investment-grade exposure limit",
                rule_category="Allocation Limit",
                description=paragraph,
                metric_type="NAV percentage",
                maximum_value=max_match.group(1) if max_match else None,
                units="% of NAV",
                breach_action=breach_match.group(0) if breach_match else None,
                source_page=page_num,
                source_paragraph=paragraph,
            )
        )
    return rules


def _extract_market_risk(pages: list[tuple[int, str]]) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []

    for page_num, text in pages:
        for pattern in (_MARKET_RISK_RANGE, _MARKET_RISK_MAX):
            for match in pattern.finditer(text):
                name = match.group(1).strip()
                if name.lower() in _SKIP_ROW_LABELS:
                    continue
                limit_val = match.group(2).strip()
                frequency = match.group(3).strip()
                breach = match.group(4).strip()
                paragraph = match.group(0).strip()

                min_val = None
                max_val = None
                if "–" in limit_val or "-" in limit_val:
                    parts = re.split(r"\s*[–-]\s*", limit_val, maxsplit=1)
                    if len(parts) == 2:
                        min_val = parts[0].strip()
                        max_val = parts[1].strip()
                else:
                    max_val = limit_val

                name_lower = name.lower()
                if "tracking error" in name_lower:
                    rule_type = "tracking_error_limit"
                elif any(
                    kw in name_lower
                    for kw in (
                        "value-at-risk",
                        "expected shortfall",
                        "portfolio dv01",
                        "interest rate sensitivity",
                    )
                ):
                    rule_type = "monitoring_metric"
                elif "duration" in name_lower or (
                    "years" in limit_val.lower()
                    and re.search(r"\d", limit_val)
                    and ("–" in limit_val or "-" in limit_val or limit_val.strip().startswith("≤"))
                ):
                    rule_type = "duration_limit"
                else:
                    rule_type = "monitoring_metric"

                rules.append(
                    _make_rule(
                        "tabular.market_risk",
                        rule_name=name,
                        rule_category="Market Risk",
                        rule_type=rule_type,
                        description=limit_val,
                        metric_type=name,
                        minimum_value=min_val,
                        maximum_value=max_val,
                        units=limit_val if "years" in limit_val.lower() else None,
                        breach_action=breach,
                        monitoring_frequency=frequency,
                        source_page=page_num,
                        source_paragraph=paragraph,
                    )
                )
    return rules


def _extract_concentration(pages: list[tuple[int, str]]) -> list[dict[str, Any]]:
    specs: list[tuple[re.Pattern[str], str, str]] = [
        (_SINGLE_ISSUER, "Single issuer concentration limit", "Concentration Limit"),
        (_GRE_CAP, "GRE issuer concentration limit", "Concentration Limit"),
        (_COUNTERPARTY, "Single counterparty exposure limit", "Credit Risk"),
    ]
    rules: list[dict[str, Any]] = []

    for pattern, rule_name, category in specs:
        for page_num, paragraph in _find_on_page(pages, pattern):
            normalized = re.sub(r"\s+", " ", paragraph)
            max_match = re.search(
                r"(?:more than|capped at|exceed(?:ed)?)\s+(\d+(?:\.\d+)?%)(?:\s+of NAV|\s+per issuer)?",
                normalized,
                re.I,
            )
            rules.append(
                _make_rule(
                    "tabular.concentration",
                    rule_name=rule_name,
                    rule_category=category,
                    rule_type="issuer_concentration",
                    description=paragraph,
                    metric_type="NAV percentage",
                    maximum_value=max_match.group(1) if max_match else None,
                    units="% of NAV",
                    source_page=page_num,
                    source_paragraph=paragraph,
                )
            )
    return rules


def _extract_credit_monitoring(pages: list[tuple[int, str]]) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []
    for page_num, paragraph in _find_on_page(pages, _CREDIT_MONITORING):
        freq_match = re.search(r"on a (daily basis)", paragraph, re.I)
        rules.append(
            _make_rule(
                "tabular.credit_monitoring",
                rule_name="Credit rating monitoring",
                rule_category="Credit Risk",
                description=paragraph,
                metric_type="credit rating",
                monitoring_frequency=freq_match.group(1) if freq_match else None,
                source_page=page_num,
                source_paragraph=paragraph.strip(),
            )
        )
    return rules


def _extract_liquidity(pages: list[tuple[int, str]]) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []
    for page_num, paragraph in _find_on_page(pages, _LIQUIDITY):
        paragraph = paragraph.strip()
        normal = re.search(
            r"minimum of (\d+(?:\.\d+)?%) of NAV under\s+normal conditions",
            paragraph,
            re.I,
        )
        stress = re.search(r"and (\d+(?:\.\d+)?%) under stress", paragraph, re.I)
        if normal:
            rules.append(
                _make_rule(
                    "tabular.liquidity_normal",
                    rule_name="Liquid assets minimum (normal conditions)",
                    rule_category="Liquidity Risk",
                    rule_type="liquidity_limit",
                    description=paragraph,
                    metric_type="NAV percentage",
                    minimum_value=normal.group(1),
                    units="% of NAV",
                    source_page=page_num,
                    source_paragraph=paragraph,
                )
            )
        if stress:
            rules.append(
                _make_rule(
                    "tabular.liquidity_stress",
                    rule_name="Liquid assets minimum (stress conditions)",
                    rule_category="Liquidity Risk",
                    rule_type="liquidity_limit",
                    description=paragraph,
                    metric_type="NAV percentage",
                    minimum_value=stress.group(1),
                    units="% of NAV",
                    source_page=page_num,
                    source_paragraph=paragraph,
                )
            )
    return rules


def _extract_reporting(pages: list[tuple[int, str]]) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []
    for page_num, text in pages:
        for match in _REPORTING_ROW.finditer(text):
            name = match.group(1).strip()
            frequency = match.group(2).strip()
            recipients = match.group(3).strip()
            data_points = match.group(4).strip()
            retention = match.group(5).strip()
            paragraph = match.group(0).strip()
            rules.append(
                _make_rule(
                    "tabular.reporting_row",
                    rule_name=name,
                    rule_category="Reporting Requirement",
                    rule_type="reporting_requirement",
                    description=f"Recipients: {recipients}. Key data: {data_points}. Retention: {retention}.",
                    monitoring_frequency=frequency,
                    source_page=page_num,
                    source_paragraph=paragraph,
                )
            )
    return rules


def _extract_operational(pages: list[tuple[int, str]]) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []

    for page_num, paragraph in _find_on_page(pages, _BREACH_REPORTING):
        hours_match = re.search(r"within (\d+ hours)", paragraph, re.I)
        rules.append(
            _make_rule(
                "tabular.breach_reporting",
                rule_name="Guideline breach reporting",
                rule_category="Operational Rule",
                description=paragraph.strip(),
                breach_action=paragraph.strip(),
                monitoring_frequency=hours_match.group(1) if hours_match else None,
                source_page=page_num,
                source_paragraph=paragraph.strip(),
            )
        )

    for page_num, text in pages:
        if "5.1 Audit Trail Requirements" not in text:
            continue
        for match in _AUDIT_BULLET.finditer(text):
            paragraph = match.group(1).strip()
            label_match = re.match(r"\x7f\s*([^:]+):", paragraph)
            rules.append(
                _make_rule(
                    "tabular.audit_trail",
                    rule_name=label_match.group(1).strip() if label_match else "Audit trail requirement",
                    rule_category="Operational Rule",
                    description=paragraph,
                    source_page=page_num,
                    source_paragraph=paragraph,
                )
            )
    return rules


_EXTRACTORS: list[Callable[[list[tuple[int, str]]], list[dict[str, Any]]]] = [
    _extract_allocation_limits,
    _extract_aggregate_non_ig,
    _extract_market_risk,
    _extract_concentration,
    _extract_credit_monitoring,
    _extract_liquidity,
    _extract_reporting,
    _extract_operational,
]


def parse_tabular_rules(pages: list[tuple[int, str]]) -> list[dict[str, Any]]:
    """Run all tabular extractors and return candidate rules."""
    rules: list[dict[str, Any]] = []
    for extractor in _EXTRACTORS:
        rules.extend(extractor(pages))
    return rules
