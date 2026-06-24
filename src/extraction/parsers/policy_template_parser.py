"""Short-term investment policy & public pension IPS template patterns."""

from __future__ import annotations

import re
from typing import Any

from src.extraction.parsers.base import make_candidate

PARSER_ID = "policy_template_parser"

_CATEGORY_MAX = re.compile(
    r"\b((?:U\.S\.|Corporate|Bank|ABS/MBS))\s+(\d+(?:\.\d+)?%)",
    re.IGNORECASE,
)

_BAND_ALLOC = re.compile(
    r"^(Public Equity|Fixed Income|Real Assets|Alternative Investments|Cash)"
    r"\s+(\d+(?:\.\d+)?%)\s+(\d+(?:\.\d+)?%)\s+(\d+(?:\.\d+)?%)\s*$",
    re.MULTILINE | re.IGNORECASE,
)

_ILLIQUID_LIMIT = re.compile(
    r"(No more than\s+\d+(?:\.\d+)?\s+percent of the portfolio may be invested in securities\s+"
    r"lacking an active secondary market[^.]{0,220})",
    re.IGNORECASE | re.DOTALL,
)

_LIQUIDITY_ANNUAL = re.compile(
    r"(No more than\s+(\d+(?:\.\d+)?)\s+percent of the portfolio can be invested in vehicles that provide liquidity on a\s+"
    r"greater than annual basis[^.\n]{0,80})",
    re.IGNORECASE,
)

_LIQUIDITY_LOCKUP = re.compile(
    r"(No more than\s+(\d+(?:\.\d+)?)\s+percent of the portfolio can be invested in vehicles that provide liquidity on a\s+"
    r"greater than three-year lock-up period[^.\n]{0,80})",
    re.IGNORECASE,
)

_APOST = r"['\u2019]"

_ISSUER_FUND_ASSETS = re.compile(
    r"(No more than\s+(\d+(?:\.\d+)?)\s+percent of the system" + _APOST + r"?s total assets may be invested in the common stock,"
    r"\s+capital\s+stock or convertible stock of any single issuing company[^.\n]{0,120})",
    re.IGNORECASE | re.DOTALL,
)

_OWNERSHIP_LIMIT = re.compile(
    r"(aggregate investment\s+in any single company shall not exceed\s+(\d+(?:\.\d+)?)\s+percent of the outstanding capital stock[^.\n]{0,80})",
    re.IGNORECASE | re.DOTALL,
)

_CORPORATE_ISSUER_LIMIT = re.compile(
    r"(No more than\s+(\d+(?:\.\d+)?)\s+percent of the fund" + _APOST + r"?s? total assets may be invested in the securities of any single\s+corporate issuer[^.\n]{0,80})",
    re.IGNORECASE | re.DOTALL,
)

_CONCENTRATION_LIMIT = re.compile(
    r"(\d+(?:\.\d+)?%)\s+limit per organization",
    re.IGNORECASE,
)

_CP_RATING = re.compile(
    r"(commercial paper rating of\s+P-1\s+or better[^.\n]{0,160})",
    re.IGNORECASE,
)

_RATING_FLOOR_B = re.compile(
    r"(All securities must be rated at least\s+(B-)\s+or equivalent[^.\n]{0,60})",
    re.IGNORECASE,
)

_DURATION_MONTHS = re.compile(
    r"(The average duration of any short-term investment portfolio must not\s+"
    r"exceed\s+(\d+)\s+months)",
    re.IGNORECASE,
)

_CURRENCY_RESTRICTION = re.compile(
    r"(all investments must be\s+denominated in the functional currency of the entity making the investment)",
    re.IGNORECASE,
)

_TOP50_BANKS = re.compile(
    r"(Top 50 banks as determined by the US Federal Reserve from an Asset\s+Basis[^.]{0,220})",
    re.IGNORECASE | re.DOTALL,
)

_US_BANK_ASSETS = re.compile(
    r"(U\.S\. banks must have total assets of at least\s+(\$[\d.]+\s+billion)[^.]{0,120})",
    re.IGNORECASE,
)

_FOREIGN_BANK_ASSETS = re.compile(
    r"(Foreign banks must have total assets of at least\s+(\$[\d.]+\s+billion)[^.]{0,160})",
    re.IGNORECASE,
)

_REBALANCING = re.compile(
    r"(allocation levels for rebalancing at least quarterly[^.\n]{0,40})",
    re.IGNORECASE,
)

_APPROVED_CLASS = re.compile(
    r"^\s*\d+\.\s+(Public Equity|Fixed Income|Real Assets|Alternative Investments|Cash)\s*$",
    re.MULTILINE | re.IGNORECASE,
)

_BOARD_APPROVAL_DERIVATIVES = re.compile(
    r"((?:exchange-traded )?futures, options, or other\s+derivatives are permitted only with approval from the board[^.\n]{0,40})",
    re.IGNORECASE,
)

_MINIMUM_BID = re.compile(
    r"(Competitive bids shall be obtained from at least\s+(\w+)\s+brokers? or financial institutions[^.\n]{0,120})",
    re.IGNORECASE,
)

_MANAGER_TRACK_RECORD = re.compile(
    r"(performance record of\s+(\w+)\s+years or more for the\s+specific investment product[^.\n]{0,120})",
    re.IGNORECASE | re.DOTALL,
)

_SEC_REGISTRATION = re.compile(
    r"(must have registered with the U\.S\. Securities and Exchange Commission\s*\(SEC\)[^.\n]{0,120})",
    re.IGNORECASE | re.DOTALL,
)

_WATCHLIST_BENCHMARK = re.compile(
    r"(If the manager" + _APOST + r"?s rolling, five-year return \(net of fees\) falls below the rolling, five-year\s+"
    r"benchmark return for three consecutive quarters[^.\n]{0,80})",
    re.IGNORECASE | re.DOTALL,
)

_WATCHLIST_PEER = re.compile(
    r"(If the manager" + _APOST + r"?s rolling, five-year return \(net of fees\) for three consecutive quarters ranks\s+"
    r"in the bottom third of the investment consultant" + _APOST + r"?s peer group universe[^.\n]{0,80})",
    re.IGNORECASE | re.DOTALL,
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


def _find_on_page(
    pages: list[tuple[int, str]], pattern: re.Pattern[str]
) -> list[tuple[int, str]]:
    hits: list[tuple[int, str]] = []
    for page_num, text in pages:
        for match in pattern.finditer(text):
            hits.append((page_num, match.group(0).strip()))
    return hits


def _find_groups(
    pages: list[tuple[int, str]], pattern: re.Pattern[str]
) -> list[tuple[int, str, tuple[str, ...]]]:
    hits: list[tuple[int, str, tuple[str, ...]]] = []
    for page_num, text in pages:
        for match in pattern.finditer(text):
            groups = tuple(g.strip() for g in match.groups() if g is not None)
            hits.append((page_num, match.group(0).strip(), groups))
    return hits


def parse_policy_template_rules(pages: list[tuple[int, str]]) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _add(key: str, **kwargs: Any) -> None:
        if key in seen:
            return
        seen.add(key)
        rules.append(make_candidate(parser_id=PARSER_ID, **kwargs))

    for page_num, text in pages:
        for match in _CATEGORY_MAX.finditer(text):
            category = match.group(1).strip()
            pct = match.group(2).strip()
            paragraph = match.group(0).strip()
            _add(
                f"cat|{category}|{pct}",
                pattern_id="template.category_max",
                rule_name=f"{category} allocation limit",
                rule_category="Allocation Limit",
                rule_type="allocation_limit",
                description=paragraph,
                metric_type="nav_percentage",
                maximum_value=pct,
                units="% of total portfolio",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _BAND_ALLOC.finditer(text):
            name = match.group(1).strip()
            min_v, mid_v, max_v = match.group(2), match.group(3), match.group(4)
            paragraph = match.group(0).strip()
            _add(
                f"band|{name}|{min_v}|{mid_v}|{max_v}",
                pattern_id="template.band_allocation",
                rule_name=f"{name} strategic allocation band",
                rule_category="Allocation Limit",
                rule_type="allocation_band",
                description=f"{name}: min {min_v}, target {mid_v}, max {max_v}",
                metric_type="nav_percentage",
                minimum_value=min_v,
                target_value=mid_v,
                maximum_value=max_v,
                units="% of portfolio",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        if "authorized investments" in text.lower():
            classes = _APPROVED_CLASS.findall(text)
            if classes:
                paragraph = "Authorized Investments: " + ", ".join(classes)
                _add(
                    f"approved|{page_num}|{','.join(classes)}",
                    pattern_id="template.approved_investments",
                    rule_name="Authorized investment asset classes",
                    rule_category="Operational Rule",
                    rule_type="approved_investments",
                    description=paragraph,
                    metric_type="investment_eligibility",
                    source_page=page_num,
                    source_paragraph=paragraph,
                )

        for match in _DURATION_MONTHS.finditer(text):
            months = match.group(2)
            paragraph = match.group(1).strip()
            _add(
                f"duration|{page_num}",
                pattern_id="template.duration_months",
                rule_name="Maximum portfolio duration",
                rule_category="Market Risk",
                rule_type="duration_limit",
                description=paragraph,
                metric_type="duration",
                maximum_value=f"{months} months",
                units="months",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _CURRENCY_RESTRICTION.finditer(text):
            paragraph = match.group(1).strip()
            _add(
                f"currency|{page_num}",
                pattern_id="template.currency_restriction",
                rule_name="Functional currency requirement",
                rule_category="Operational Rule",
                rule_type="currency_restriction",
                description=paragraph,
                metric_type="currency",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _REBALANCING.finditer(text):
            paragraph = match.group(1).strip()
            _add(
                f"rebal|{page_num}",
                pattern_id="template.rebalancing",
                rule_name="Portfolio rebalancing frequency",
                rule_category="Operational Rule",
                rule_type="rebalancing_rule",
                description=paragraph,
                metric_type="rebalancing_frequency",
                monitoring_frequency="quarterly",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _RATING_FLOOR_B.finditer(text):
            rating = match.group(2).strip()
            paragraph = match.group(1).strip()
            _add(
                f"rating|{page_num}|{rating}",
                pattern_id="template.rating_floor_b",
                rule_name="Minimum credit rating",
                rule_category="Credit Risk",
                rule_type="credit_rating_limit",
                description=paragraph,
                metric_type="minimum_rating",
                minimum_value=rating,
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _BOARD_APPROVAL_DERIVATIVES.finditer(text):
            paragraph = match.group(1).strip()
            _add(
                f"approval|derivatives|{page_num}",
                pattern_id="template.board_approval_derivatives",
                rule_name="Board approval for derivatives",
                rule_category="Operational Rule",
                rule_type="approval_requirement",
                description=paragraph,
                metric_type="approval_requirement",
                subject="derivatives",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _MINIMUM_BID.finditer(text):
            count = _word_number(match.group(2))
            paragraph = match.group(1).strip()
            _add(
                f"bid|{page_num}|{count}",
                pattern_id="template.minimum_bid",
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

        for match in _MANAGER_TRACK_RECORD.finditer(text):
            years = _word_number(match.group(2))
            paragraph = match.group(1).strip()
            _add(
                f"manager|{page_num}|{years}",
                pattern_id="template.manager_track_record",
                rule_name="Manager minimum track record",
                rule_category="Operational Rule",
                rule_type="manager_eligibility",
                description=paragraph,
                metric_type="manager_track_record",
                minimum_value=f"{years} years",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _SEC_REGISTRATION.finditer(text):
            paragraph = match.group(1).strip()
            _add(
                f"sec|{page_num}",
                pattern_id="template.sec_registration",
                rule_name="SEC investment adviser registration",
                rule_category="Operational Rule",
                rule_type="regulatory_eligibility",
                description=paragraph,
                metric_type="regulatory_registration",
                subject="SEC investment adviser",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _TOP50_BANKS.finditer(text):
            paragraph = match.group(1).strip()
            _add(
                f"top50|{page_num}",
                pattern_id="template.counterparty_top50",
                rule_name="Top 50 bank eligibility",
                rule_category="Credit Risk",
                rule_type="counterparty_eligibility",
                description=paragraph,
                metric_type="counterparty_eligibility",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _US_BANK_ASSETS.finditer(text):
            paragraph = match.group(1).strip()
            _add(
                f"usbank|{page_num}",
                pattern_id="template.us_bank_min_assets",
                rule_name="U.S. bank minimum total assets",
                rule_category="Credit Risk",
                rule_type="counterparty_minimum_assets",
                description=paragraph,
                metric_type="counterparty_assets",
                minimum_value=match.group(2).strip(),
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _FOREIGN_BANK_ASSETS.finditer(text):
            paragraph = match.group(1).strip()
            _add(
                f"foreignbank|{page_num}",
                pattern_id="template.foreign_bank_min_assets",
                rule_name="Foreign bank minimum total assets",
                rule_category="Credit Risk",
                rule_type="counterparty_minimum_assets",
                description=paragraph,
                metric_type="counterparty_assets",
                minimum_value=match.group(2).strip(),
                source_page=page_num,
                source_paragraph=paragraph,
            )

    for page_num, paragraph, groups in _find_groups(pages, _ILLIQUID_LIMIT):
        pct = re.search(r"No more than\s+(\d+(?:\.\d+)?)\s+percent", paragraph, re.I)
        _add(
            f"illiquid|{page_num}",
            pattern_id="template.illiquid_secondary_market",
            rule_name="Illiquid securities limit (no active secondary market)",
            rule_category="Liquidity Risk",
            rule_type="illiquid_asset_limit",
            description=paragraph,
            metric_type="nav_percentage",
            maximum_value=f"{pct.group(1)}%" if pct else None,
            units="% of portfolio",
            source_page=page_num,
            source_paragraph=paragraph,
        )

    for page_num, paragraph, groups in _find_groups(pages, _LIQUIDITY_ANNUAL):
        pct = groups[0] if groups else None
        _add(
            f"liq|annual|{page_num}|{pct}",
            pattern_id="template.liquidity_annual",
            rule_name="Liquidity limit (> annual redemption period)",
            rule_category="Liquidity Risk",
            rule_type="liquidity_limit",
            description=paragraph,
            metric_type="nav_percentage",
            maximum_value=f"{pct}%" if pct else None,
            units="% of portfolio",
            source_page=page_num,
            source_paragraph=paragraph,
        )

    for page_num, paragraph, groups in _find_groups(pages, _LIQUIDITY_LOCKUP):
        pct = groups[0] if groups else None
        _add(
            f"liq|lockup|{page_num}|{pct}",
            pattern_id="template.liquidity_lockup",
            rule_name="Liquidity limit (> three-year lock-up)",
            rule_category="Liquidity Risk",
            rule_type="liquidity_limit",
            description=paragraph,
            metric_type="nav_percentage",
            maximum_value=f"{pct}%" if pct else None,
            units="% of portfolio",
            source_page=page_num,
            source_paragraph=paragraph,
        )

    for page_num, paragraph, groups in _find_groups(pages, _ISSUER_FUND_ASSETS):
        pct = groups[0] if groups else None
        _add(
            f"issuer|fund|{page_num}|{pct}",
            pattern_id="template.issuer_fund_assets",
            rule_name="Maximum issuer concentration (fund assets)",
            rule_category="Concentration Limit",
            rule_type="issuer_concentration",
            description=paragraph,
            metric_type="issuer_concentration",
            maximum_value=f"{pct}%" if pct else None,
            units="% of fund assets per issuer",
            source_page=page_num,
            source_paragraph=paragraph,
        )

    for page_num, paragraph, groups in _find_groups(pages, _OWNERSHIP_LIMIT):
        pct = groups[0] if groups else None
        _add(
            f"ownership|{page_num}|{pct}",
            pattern_id="template.ownership_limit",
            rule_name="Maximum ownership of outstanding capital stock",
            rule_category="Concentration Limit",
            rule_type="ownership_limit",
            description=paragraph,
            metric_type="ownership_percentage",
            maximum_value=f"{pct}%" if pct else None,
            units="% of outstanding capital stock",
            source_page=page_num,
            source_paragraph=paragraph,
        )

    for page_num, paragraph, groups in _find_groups(pages, _CORPORATE_ISSUER_LIMIT):
        pct = groups[0] if groups else None
        _add(
            f"corporate|{page_num}|{pct}",
            pattern_id="template.corporate_issuer_limit",
            rule_name="Maximum corporate issuer exposure",
            rule_category="Concentration Limit",
            rule_type="corporate_issuer_limit",
            description=paragraph,
            metric_type="issuer_concentration",
            maximum_value=f"{pct}%" if pct else None,
            units="% of fund assets per corporate issuer",
            source_page=page_num,
            source_paragraph=paragraph,
        )

    for page_num, paragraph in _find_on_page(pages, _CONCENTRATION_LIMIT):
        pct = re.search(r"(\d+(?:\.\d+)?%)", paragraph)
        _add(
            f"org|{page_num}|{pct.group(1) if pct else ''}",
            pattern_id="template.concentration_org",
            rule_name="Concentration limit per organization",
            rule_category="Concentration Limit",
            rule_type="issuer_concentration",
            description=paragraph,
            metric_type="issuer_concentration",
            maximum_value=pct.group(1) if pct else None,
            units="% per organization",
            source_page=page_num,
            source_paragraph=paragraph,
        )

    for page_num, paragraph in _find_on_page(pages, _CP_RATING):
        _add(
            f"cp|{page_num}",
            pattern_id="template.cp_rating_floor",
            rule_name="Minimum commercial paper rating",
            rule_category="Credit Risk",
            rule_type="credit_rating_limit",
            description=paragraph,
            metric_type="minimum_rating",
            minimum_value="P-1 / A-1",
            source_page=page_num,
            source_paragraph=paragraph,
        )

    for page_num, paragraph in _find_on_page(pages, _WATCHLIST_BENCHMARK):
        _add(
            f"watch|bench|{page_num}",
            pattern_id="template.watchlist_benchmark",
            rule_name="Watch list: below benchmark for three quarters",
            rule_category="Operational Rule",
            rule_type="performance_watchlist_rule",
            description=paragraph,
            metric_type="manager_performance",
            monitoring_frequency="quarterly",
            source_page=page_num,
            source_paragraph=paragraph,
        )

    for page_num, paragraph in _find_on_page(pages, _WATCHLIST_PEER):
        _add(
            f"watch|peer|{page_num}",
            pattern_id="template.watchlist_peer",
            rule_name="Watch list: bottom third peer group for three quarters",
            rule_category="Operational Rule",
            rule_type="performance_watchlist_rule",
            description=paragraph,
            metric_type="manager_performance",
            monitoring_frequency="quarterly",
            source_page=page_num,
            source_paragraph=paragraph,
        )

    return rules
