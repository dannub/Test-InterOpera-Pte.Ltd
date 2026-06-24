"""GFOA sample / government investment policy patterns."""

from __future__ import annotations

import re
from typing import Any

from src.extraction.parsers.base import make_candidate

PARSER_ID = "gfoa_parser"

_GFOA_MARKER = re.compile(
    r"GFOA|Government Finance Officers Association",
    re.IGNORECASE,
)

_GFOA_STYLE = re.compile(
    r"Suitable and Authorized Investments|delivery vs\.?\s*payment",
    re.IGNORECASE,
)

_SECTION_VII = re.compile(
    r"VII\.\s+Suitable and Authorized Investments(.*?)(?:VIII\.|IX\.\s+Reporting)",
    re.IGNORECASE | re.DOTALL,
)

_INVESTMENT_BULLET = re.compile(
    r"^•\s+(.+?)\s*$",
    re.MULTILINE,
)

_RATING_A_OR_BETTER = re.compile(
    r"(Obligations of state, provincial and local governments and public authorities rated\s+(A)\s+or better)",
    re.IGNORECASE,
)

_CP_HIGHEST_TIER = re.compile(
    r"(Commercial paper, rated in the highest tier[^;]{0,200})",
    re.IGNORECASE,
)

_DERIVATIVES_APPROVAL = re.compile(
    r"(Investment in derivatives of the above instruments shall require authorization by the appropriate\s+governing authority)",
    re.IGNORECASE | re.DOTALL,
)

_COLLATERALIZATION = re.compile(
    r"(full collateralization will be required on all\s+demand deposit accounts[^.]{0,160})",
    re.IGNORECASE | re.DOTALL,
)

_DVP = re.compile(
    r"(All trades of marketable securities will be executed by delivery vs\.?\s*payment\s*\(DVP\)[^.]{0,120})",
    re.IGNORECASE,
)

_MAX_MATURITY_YEARS = re.compile(
    r"(will not directly invest in\s+securities maturing more than\s+(\w+)\s*\((\d+)\)\s+years from the date of purchase)",
    re.IGNORECASE,
)

_MIN_BID = re.compile(
    r"(competitive bids from at least\s+(\w+)\s+brokers? or financial\s+institutions[^.\n]{0,120})",
    re.IGNORECASE | re.DOTALL,
)

_QUARTERLY_REVIEW = re.compile(
    r"(conduct a quarterly review of these guidelines[^.\n]{0,80})",
    re.IGNORECASE,
)

_ANNUAL_POLICY_REVIEW = re.compile(
    r"(This policy shall be reviewed on an annual basis[^.\n]{0,100})",
    re.IGNORECASE,
)

_FORMAL_POLICY_APPROVAL = re.compile(
    r"(investment policy shall be formally approved and adopted by the governing body[^.\n]{0,120})",
    re.IGNORECASE,
)

_QUARTERLY_REPORT = re.compile(
    r"(investment officer shall prepare an investment report at least quarterly[^.\n]{0,100})",
    re.IGNORECASE,
)

_LIMITING_SECTION_VII = re.compile(
    r"(Limiting investments to the types of securities listed in Section VII[^.\n]{0,100})",
    re.IGNORECASE,
)

_WORD_TO_NUM = {
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "ten": "10",
}


def _word_number(word: str) -> str:
    lower = word.lower().strip()
    if lower.isdigit():
        return lower
    return _WORD_TO_NUM.get(lower, lower)


def _is_gfoa_document(pages: list[tuple[int, str]]) -> bool:
    head = "\n".join(text for _, text in pages[:2])[:1200]
    full = "\n".join(text for _, text in pages)
    if _GFOA_MARKER.search(head):
        return True
    return bool(_GFOA_STYLE.search(full))


def _find_on_page(
    pages: list[tuple[int, str]], pattern: re.Pattern[str]
) -> list[tuple[int, str]]:
    hits: list[tuple[int, str]] = []
    for page_num, text in pages:
        for match in pattern.finditer(text):
            hits.append((page_num, match.group(0).strip()))
    return hits


def _extract_authorized_investments(
    pages: list[tuple[int, str]], seen: set[str]
) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []
    full = "\n".join(t for _, t in pages)
    section = _SECTION_VII.search(full)
    if not section:
        return rules
    body = section.group(1)
    bullets = [b.strip() for b in _INVESTMENT_BULLET.findall(body) if len(b.strip()) > 15]
    if not bullets:
        return rules
    paragraph = "Authorized investments: " + "; ".join(bullets[:8])
    key = "approved|" + str(len(bullets))
    if key in seen:
        return rules
    seen.add(key)
    page_num = next(
        (pn for pn, t in pages if "Suitable and Authorized Investments" in t),
        pages[0][0] if pages else 1,
    )
    rules.append(
        make_candidate(
            parser_id=PARSER_ID,
            pattern_id="gfoa.approved_investments",
            rule_name="Authorized investment types (Section VII)",
            rule_category="Operational Rule",
            rule_type="approved_investments",
            description=paragraph,
            metric_type="investment_eligibility",
            source_page=page_num,
            source_paragraph=paragraph,
        )
    )
    return rules


def parse_gfoa_rules(pages: list[tuple[int, str]]) -> list[dict[str, Any]]:
    if not _is_gfoa_document(pages):
        return []

    rules: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _add(key: str, **kwargs: Any) -> None:
        if key in seen:
            return
        seen.add(key)
        rules.append(make_candidate(parser_id=PARSER_ID, **kwargs))

    rules.extend(_extract_authorized_investments(pages, seen))

    for page_num, text in pages:
        for match in _RATING_A_OR_BETTER.finditer(text):
            paragraph = match.group(1).strip()
            _add(
                f"rating-a|{page_num}",
                pattern_id="gfoa.gov_rating_floor",
                rule_name="Minimum government obligation rating",
                rule_category="Credit Risk",
                rule_type="credit_rating_limit",
                description=paragraph,
                metric_type="minimum_rating",
                minimum_value=f"{match.group(2)} or better",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _CP_HIGHEST_TIER.finditer(text):
            paragraph = match.group(1).strip()
            _add(
                f"cp-tier|{page_num}",
                pattern_id="gfoa.cp_highest_tier",
                rule_name="Commercial paper highest tier rating",
                rule_category="Credit Risk",
                rule_type="credit_rating_limit",
                description=paragraph,
                metric_type="minimum_rating",
                minimum_value="A-1 / P-1 / F-1 / D-1 or higher",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _DERIVATIVES_APPROVAL.finditer(text):
            paragraph = match.group(1).strip()
            _add(
                f"deriv-approval|{page_num}",
                pattern_id="gfoa.derivatives_approval",
                rule_name="Governing authority approval for derivatives",
                rule_category="Operational Rule",
                rule_type="approval_requirement",
                description=paragraph,
                metric_type="approval_requirement",
                subject="derivatives",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _COLLATERALIZATION.finditer(text):
            paragraph = match.group(1).strip()
            _add(
                f"collateral|{page_num}",
                pattern_id="gfoa.collateralization",
                rule_name="Full collateralization on demand deposits",
                rule_category="Credit Risk",
                rule_type="collateralization_requirement",
                description=paragraph,
                metric_type="collateralization",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _DVP.finditer(text):
            paragraph = match.group(1).strip()
            _add(
                f"dvp|{page_num}",
                pattern_id="gfoa.delivery_vs_payment",
                rule_name="Delivery vs. payment (DVP) requirement",
                rule_category="Operational Rule",
                rule_type="settlement_requirement",
                description=paragraph,
                metric_type="settlement",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _MAX_MATURITY_YEARS.finditer(text):
            years = match.group(3)
            paragraph = match.group(1).strip()
            _add(
                f"maturity|{page_num}|{years}",
                pattern_id="gfoa.max_maturity_years",
                rule_name="Maximum security maturity at purchase",
                rule_category="Market Risk",
                rule_type="maturity_limit",
                description=paragraph,
                metric_type="maturity",
                maximum_value=f"{years} years",
                units="years",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _MIN_BID.finditer(text):
            count = _word_number(match.group(2))
            paragraph = match.group(1).strip()
            _add(
                f"bid|{page_num}|{count}",
                pattern_id="gfoa.minimum_bid",
                rule_name="Minimum competitive bid requirement",
                rule_category="Operational Rule",
                rule_type="minimum_bid_requirement",
                description=paragraph,
                metric_type="broker_bids",
                minimum_value=count,
                units="brokers",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _QUARTERLY_REVIEW.finditer(text):
            paragraph = match.group(1).strip()
            _add(
                f"qreview|{page_num}",
                pattern_id="gfoa.quarterly_governance_review",
                rule_name="Quarterly diversification guideline review",
                rule_category="Operational Rule",
                rule_type="governance_requirement",
                description=paragraph,
                metric_type="governance_process",
                monitoring_frequency="quarterly",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _ANNUAL_POLICY_REVIEW.finditer(text):
            paragraph = match.group(1).strip()
            _add(
                f"annual|{page_num}",
                pattern_id="gfoa.annual_policy_review",
                rule_name="Annual investment policy review",
                rule_category="Operational Rule",
                rule_type="policy_review_requirement",
                description=paragraph,
                metric_type="policy_review",
                monitoring_frequency="annual",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _FORMAL_POLICY_APPROVAL.finditer(text):
            paragraph = match.group(1).strip()
            _add(
                f"formal-approval|{page_num}",
                pattern_id="gfoa.formal_policy_approval",
                rule_name="Formal governing body approval of investment policy",
                rule_category="Operational Rule",
                rule_type="approval_requirement",
                description=paragraph,
                metric_type="approval_requirement",
                subject="investment_policy",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _QUARTERLY_REPORT.finditer(text):
            paragraph = match.group(1).strip()
            _add(
                f"qreport|{page_num}",
                pattern_id="gfoa.quarterly_report",
                rule_name="Quarterly investment reporting",
                rule_category="Reporting Requirement",
                rule_type="reporting_requirement",
                description=paragraph,
                metric_type="reporting_frequency",
                monitoring_frequency="quarterly",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _LIMITING_SECTION_VII.finditer(text):
            paragraph = match.group(1).strip()
            _add(
                f"limit-vii|{page_num}",
                pattern_id="gfoa.limit_section_vii",
                rule_name="Investments limited to Section VII types",
                rule_category="Operational Rule",
                rule_type="approved_investments",
                description=paragraph,
                metric_type="investment_eligibility",
                source_page=page_num,
                source_paragraph=paragraph,
            )

    return rules
