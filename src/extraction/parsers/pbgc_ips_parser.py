"""PBGC Investment Policy Statement (April 2019 style) — table + prose limits."""

from __future__ import annotations

import re
from typing import Any

from src.extraction.parsers.base import make_candidate

PARSER_ID = "pbgc_ips_parser"

_WORD_TO_NUM = {
    "five": 5,
    "seven": 7,
    "ten": 10,
    "twenty": 20,
}

_SUB_ASSET_RANGE = re.compile(
    r"^(.+?)\s+(\d+(?:\.\d+)?%)\s+to\s+(\d+(?:\.\d+)?%)\s*$",
    re.MULTILINE | re.IGNORECASE,
)

_STRATEGIC_BAND = re.compile(
    r"Return-Seeking and Liability-Hedging Asset Range:.*?\+\/-\s*(\d+(?:\.\d+)?)%",
    re.IGNORECASE | re.DOTALL,
)

_FUNDED_100_ROW = re.compile(
    r"^100\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)",
    re.MULTILINE,
)

_REBALANCING = re.compile(
    r"(PBGC may rebalance the investment portfolio quarterly[^.]{0,220}\.)",
    re.IGNORECASE | re.DOTALL,
)

_LIQUIDITY = re.compile(
    r"(PBGC must have sufficient low-risk, liquid assets[^.]{0,220}for at least one year[^.]*\.)",
    re.IGNORECASE | re.DOTALL,
)

_OWNERSHIP = re.compile(
    r"(Ownership Limit: PBGC will limit its holding[^.]{0,260}\.)",
    re.IGNORECASE | re.DOTALL,
)

_SECURITY = re.compile(
    r"(Security Exposure Limit: No single investment security[^.]{0,260}\.)",
    re.IGNORECASE | re.DOTALL,
)

_PRODUCT = re.compile(
    r"(Product Concentration Limit:[^.]{0,260}\.)",
    re.IGNORECASE | re.DOTALL,
)

_FIRM = re.compile(
    r"(Firm Concentration Limit:[^.]{0,260}\.)",
    re.IGNORECASE | re.DOTALL,
)

_INTL_EQUITY = re.compile(
    r"(International equity may be held only in broadly diversified\s+portfolios\.?)",
    re.IGNORECASE,
)

_LEVERAGE = re.compile(
    r"(Leverage: Utilizing any form of leverage[^.]{0,220}\.)",
    re.IGNORECASE | re.DOTALL,
)

_SPECULATION = re.compile(
    r"(Speculations?: Engaging in investment strategies[^.]{0,220}\.)",
    re.IGNORECASE | re.DOTALL,
)

_FUNDED_RATIO_ROW = re.compile(
    r"^([\d.]+(?:\s+and below)?)\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s*$",
    re.MULTILINE,
)

_GEO_CONCENTRATION = re.compile(
    r"(Geographic Concentration Limit:[^.]{0,260}\.)",
    re.IGNORECASE | re.DOTALL,
)

_RESTRICTED_INVESTMENTS = re.compile(
    r"(Restricted Investments: The PBGC and its investment managers shall take\s+reasonable steps[^.]{0,260}\.)",
    re.IGNORECASE | re.DOTALL,
)

_MONTHLY_REPORTING = re.compile(
    r"(PBGC staff shall report monthly on sub-asset class allocations[^.]*\.)",
    re.IGNORECASE | re.DOTALL,
)

_BELOW_IG_BONDS = re.compile(
    r"(Bonds rated below investment grade shall be of prudent credit quality[^.]*\.)",
    re.IGNORECASE | re.DOTALL,
)

_REVOLVING_TREASURIES = re.compile(
    r"(Revolving Fund assets and\s+multiemployer premium revenues shall be invested in U\.S\. Treasuries[^.]*\.)",
    re.IGNORECASE | re.DOTALL,
)

_DOMESTIC_EQUITY_MAJORITY = re.compile(
    r"(the majority of the PBGC equity allocation shall be invested\s+in domestic equities[^.]*\.)",
    re.IGNORECASE | re.DOTALL,
)

_OWNERSHIP_REMEDIATION = re.compile(
    r"((?:it )?should liquidate, or cause to liquidate, as soon as prudently feasible[^.]*\.)",
    re.IGNORECASE | re.DOTALL,
)

_PERFORMANCE_REPORTING = re.compile(
    r"(Monthly and quarterly investment reports will be prepared by PBGC[^.]*\.)",
    re.IGNORECASE | re.DOTALL,
)

_RISK_REPORTING = re.compile(
    r"(PBGC staff will report to the Board no less than annually on its Program to measure[^.]*\.)",
    re.IGNORECASE | re.DOTALL,
)

_BOARD_SEAT_PROHIBITED = re.compile(
    r"(Board Representation: Accepting a seat on any company['\u2019]?s board of directors[^.]{0,220}\.)",
    re.IGNORECASE | re.DOTALL,
)

_OUTSIZED_POSITIONS = re.compile(
    r"(PBGC staff is prohibited\s+from holding outsized sub-asset class positions[^.]*\.)",
    re.IGNORECASE | re.DOTALL,
)

_UNAPPROVED_SUB_ASSET = re.compile(
    r"(PBGC staff shall not invest in other sub-asset classes not specifically mentioned above\s+unless granted permission by the Board[^.]*\.)",
    re.IGNORECASE | re.DOTALL,
)

_SKIP_SUB_ASSET = frozenset(
    {
        "ranges",
        "sub-asset class:",
        "return-seeking assets:",
        "liability-hedging assets:",
        "private equity and private real estate (from terminated plans)",
    }
)


def _is_pbgc_ips(pages: list[tuple[int, str]]) -> bool:
    sample = "\n".join(text for _, text in pages[:4])
    if "PENSION BENEFIT GUARANTY CORPORATION" in sample:
        return True
    return "PBGC" in sample and "INVESTMENT POLICY STATEMENT" in sample


def _pct(value: float) -> str:
    return f"{value:g}%"


def _word_percent(text: str, word: str) -> str | None:
    pattern = rf"\b{word}\s+percent\b"
    if re.search(pattern, text, re.IGNORECASE):
        num = _WORD_TO_NUM.get(word.lower())
        if num is not None:
            return f"{num}%"
    return None


def _extract_percent(text: str, *words: str) -> str | None:
    match = re.search(r"(\d+(?:\.\d+)?)\s*percent", text, re.IGNORECASE)
    if match:
        return f"{match.group(1)}%"
    for word in words:
        pct = _word_percent(text, word)
        if pct:
            return pct
    return None


def _clean_sub_asset_name(name: str) -> str:
    return re.sub(r"\s+", " ", name.strip(" :"))


def _valid_sub_asset(name: str) -> bool:
    lower = name.lower().strip()
    if lower in _SKIP_SUB_ASSET or len(lower) < 4:
        return False
    if "no range" in lower:
        return False
    return True


def parse_pbgc_ips_rules(pages: list[tuple[int, str]]) -> list[dict[str, Any]]:
    if not _is_pbgc_ips(pages):
        return []

    rules: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _add(key: str, **kwargs: Any) -> None:
        if key in seen:
            return
        seen.add(key)
        rules.append(
            make_candidate(
                parser_id=PARSER_ID,
                pattern_id=kwargs.pop("pattern_id"),
                **kwargs,
            )
        )

    full_text = "\n".join(text for _, text in pages)

    band_match = _STRATEGIC_BAND.search(full_text)
    band_pct = float(band_match.group(1)) if band_match else 5.0
    funded_match = _FUNDED_100_ROW.search(full_text)
    return_target = float(funded_match.group(1)) if funded_match else None
    hedge_target = float(funded_match.group(2)) if funded_match else None
    band_page = next((pn for pn, text in pages if band_match and band_match.group(0) in text), pages[0][0])

    if band_match and return_target is not None:
        min_v = _pct(return_target - band_pct)
        mid_v = _pct(return_target)
        max_v = _pct(return_target + band_pct)
        paragraph = (
            f"Return-Seeking assets target {mid_v} at 100% funded ratio; "
            f"+/- {band_pct:g}% band. {band_match.group(0).strip()}"
        )
        _add(
            "strategic|return-seeking",
            pattern_id="pbgc.return_seeking_band",
            rule_name="Return-Seeking assets strategic allocation band",
            rule_category="Allocation Limit",
            rule_type="allocation_band",
            description=paragraph,
            metric_type="nav_percentage",
            minimum_value=min_v,
            target_value=mid_v,
            maximum_value=max_v,
            units="% of portfolio",
            source_page=band_page,
            source_paragraph=paragraph,
        )

    if band_match and hedge_target is not None:
        min_v = _pct(hedge_target - band_pct)
        mid_v = _pct(hedge_target)
        max_v = _pct(hedge_target + band_pct)
        paragraph = (
            f"Liability-Hedging assets target {mid_v} at 100% funded ratio; "
            f"+/- {band_pct:g}% band. {band_match.group(0).strip()}"
        )
        _add(
            "strategic|liability-hedging",
            pattern_id="pbgc.liability_hedging_band",
            rule_name="Liability-Hedging assets strategic allocation band",
            rule_category="Allocation Limit",
            rule_type="allocation_band",
            description=paragraph,
            metric_type="nav_percentage",
            minimum_value=min_v,
            target_value=mid_v,
            maximum_value=max_v,
            units="% of portfolio",
            source_page=band_page,
            source_paragraph=paragraph,
        )

    table_page = next((pn for pn, text in pages if "Table 1" in text), band_page)
    for match in _FUNDED_RATIO_ROW.finditer(full_text):
        funded = match.group(1).strip()
        return_tgt = match.group(2).strip()
        hedge_tgt = match.group(3).strip()
        hedge_ratio = match.group(4).strip()
        paragraph = match.group(0).strip()
        _add(
            f"table1|return|{funded}",
            pattern_id="pbgc.table1_return_seeking",
            rule_name=f"Return-Seeking target at {funded}% funded ratio",
            rule_category="Allocation Limit",
            rule_type="target_allocation",
            asset_class="Return-Seeking Assets",
            description=(
                f"Table 1: at funded ratio {funded}, Return-Seeking target {return_tgt}%, "
                f"Liability-Hedging {hedge_tgt}%, LDI hedge ratio {hedge_ratio}%"
            ),
            metric_type="nav_percentage",
            target_value=f"{return_tgt}%",
            units="% of portfolio",
            source_page=table_page,
            source_paragraph=paragraph,
        )
        _add(
            f"table1|hedge|{funded}",
            pattern_id="pbgc.table1_liability_hedging",
            rule_name=f"Liability-Hedging target at {funded}% funded ratio",
            rule_category="Allocation Limit",
            rule_type="target_allocation",
            asset_class="Liability-Hedging Assets",
            description=(
                f"Table 1: at funded ratio {funded}, Liability-Hedging target {hedge_tgt}%"
            ),
            metric_type="nav_percentage",
            target_value=f"{hedge_tgt}%",
            units="% of portfolio",
            source_page=table_page,
            source_paragraph=paragraph,
        )

    for page_num, text in pages:
        for match in _SUB_ASSET_RANGE.finditer(text):
            name = _clean_sub_asset_name(match.group(1))
            if not _valid_sub_asset(name):
                continue
            min_v = match.group(2).strip()
            max_v = match.group(3).strip()
            paragraph = match.group(0).strip()
            asset = _clean_sub_asset_name(name)
            _add(
                f"sub|{name}|{min_v}|{max_v}",
                pattern_id="pbgc.sub_asset_range",
                rule_name=f"{name} allocation limit",
                rule_category="Allocation Limit",
                rule_type="allocation_limit",
                asset_class=asset,
                description=f"{name}: {min_v} to {max_v}",
                metric_type="nav_percentage",
                minimum_value=min_v,
                maximum_value=max_v,
                units="% of portfolio",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for pattern, pattern_id, rule_name, rule_type, category, metric, extra in (
            (
                _REBALANCING,
                "pbgc.rebalancing",
                "Quarterly portfolio rebalancing",
                "rebalancing_rule",
                "Operational Rule",
                "rebalancing_frequency",
                {"monitoring_frequency": "quarterly"},
            ),
            (
                _LIQUIDITY,
                "pbgc.liquidity",
                "Minimum one-year liquidity requirement",
                "liquidity_limit",
                "Liquidity Risk",
                "nav_percentage",
                {"minimum_value": "1 year liquid assets"},
            ),
        ):
            for match in pattern.finditer(text):
                paragraph = match.group(1).strip()
                _add(
                    f"{pattern_id}|{page_num}",
                    pattern_id=pattern_id,
                    rule_name=rule_name,
                    rule_category=category,
                    rule_type=rule_type,
                    description=paragraph,
                    metric_type=metric,
                    source_page=page_num,
                    source_paragraph=paragraph,
                    **extra,
                )

        for match in _OWNERSHIP.finditer(text):
            paragraph = match.group(1).strip()
            max_v = _extract_percent(paragraph, "five") or "5%"
            _add(
                f"ownership|{page_num}",
                pattern_id="pbgc.ownership_limit",
                rule_name="Ownership limit (outstanding securities)",
                rule_category="Concentration Limit",
                rule_type="ownership_limit",
                description=paragraph,
                metric_type="ownership_percentage",
                maximum_value=max_v,
                units="% of outstanding securities class",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _SECURITY.finditer(text):
            paragraph = match.group(1).strip()
            max_v = _extract_percent(paragraph, "seven") or "7%"
            _add(
                f"security|{page_num}",
                pattern_id="pbgc.security_exposure",
                rule_name="Single security exposure limit",
                rule_category="Concentration Limit",
                rule_type="position_concentration",
                description=paragraph,
                metric_type="nav_percentage",
                maximum_value=max_v,
                units="% of Trust Fund assets",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _PRODUCT.finditer(text):
            paragraph = match.group(1).strip()
            max_v = _extract_percent(paragraph, "ten") or "10%"
            _add(
                f"product|{page_num}",
                pattern_id="pbgc.product_concentration",
                rule_name="Product concentration limit",
                rule_category="Concentration Limit",
                rule_type="position_concentration",
                description=paragraph,
                metric_type="nav_percentage",
                maximum_value=max_v,
                units="% of Trust Fund assets",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _FIRM.finditer(text):
            paragraph = match.group(1).strip()
            max_v = _extract_percent(paragraph, "twenty") or "20%"
            _add(
                f"firm|{page_num}",
                pattern_id="pbgc.firm_concentration",
                rule_name="Firm discretionary authority concentration limit",
                rule_category="Concentration Limit",
                rule_type="issuer_concentration",
                description=paragraph,
                metric_type="nav_percentage",
                maximum_value=max_v,
                units="% of Trust Fund assets per firm",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _INTL_EQUITY.finditer(text):
            paragraph = match.group(1).strip()
            _add(
                f"intl|{page_num}",
                pattern_id="pbgc.intl_equity_diversification",
                rule_name="International equity diversification requirement",
                rule_category="Operational Rule",
                rule_type="regulatory_eligibility",
                description=paragraph,
                metric_type="investment_eligibility",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _LEVERAGE.finditer(text):
            paragraph = match.group(1).strip()
            _add(
                f"leverage|{page_num}",
                pattern_id="pbgc.prohibited_leverage",
                rule_name="Leverage prohibited",
                rule_category="Operational Rule",
                rule_type="prohibited_activity",
                description=paragraph,
                metric_type="prohibited_activity",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        for match in _SPECULATION.finditer(text):
            paragraph = match.group(1).strip()
            _add(
                f"spec|{page_num}",
                pattern_id="pbgc.prohibited_speculation",
                rule_name="Speculation prohibited",
                rule_category="Operational Rule",
                rule_type="prohibited_activity",
                description=paragraph,
                metric_type="prohibited_activity",
                source_page=page_num,
                source_paragraph=paragraph,
            )

        prose_specs: list[tuple[Any, str, str, str, str, str, dict[str, Any]]] = [
            (
                _GEO_CONCENTRATION,
                "pbgc.geographic_concentration",
                "Geographic concentration limit",
                "regulatory_eligibility",
                "Concentration Limit",
                "investment_eligibility",
                {},
            ),
            (
                _RESTRICTED_INVESTMENTS,
                "pbgc.restricted_investments",
                "Restricted investments (contingent liabilities)",
                "prohibited_activity",
                "Operational Rule",
                "investment_eligibility",
                {},
            ),
            (
                _MONTHLY_REPORTING,
                "pbgc.monthly_sub_asset_reporting",
                "Monthly sub-asset class allocation reporting",
                "reporting_requirement",
                "Reporting Requirement",
                "reporting_frequency",
                {"monitoring_frequency": "monthly", "frequency": "monthly"},
            ),
            (
                _BELOW_IG_BONDS,
                "pbgc.below_ig_credit_quality",
                "Below investment grade bond credit quality requirement",
                "credit_rating_limit",
                "Credit Risk",
                "minimum_rating",
                {"rating": "investment grade", "minimum_value": "investment grade"},
            ),
            (
                _REVOLVING_TREASURIES,
                "pbgc.revolving_fund_treasuries",
                "Revolving Fund US Treasury investment requirement",
                "approved_investments",
                "Operational Rule",
                "investment_eligibility",
                {"asset_class": "Revolving Fund"},
            ),
            (
                _DOMESTIC_EQUITY_MAJORITY,
                "pbgc.domestic_equity_majority",
                "Domestic equity majority requirement",
                "regulatory_eligibility",
                "Allocation Limit",
                "investment_eligibility",
                {"asset_class": "Domestic Equities"},
            ),
            (
                _OWNERSHIP_REMEDIATION,
                "pbgc.ownership_remediation",
                "Ownership limit remediation (liquidate excess)",
                "remediation_requirement",
                "Operational Rule",
                "remediation_action",
                {"breach_action": "liquidate as soon as prudently feasible"},
            ),
            (
                _PERFORMANCE_REPORTING,
                "pbgc.performance_reporting",
                "Investment performance reporting frequency",
                "reporting_requirement",
                "Reporting Requirement",
                "reporting_frequency",
                {"monitoring_frequency": "monthly and quarterly", "frequency": "monthly and quarterly"},
            ),
            (
                _RISK_REPORTING,
                "pbgc.risk_reporting",
                "Investment risk reporting to Board",
                "reporting_requirement",
                "Reporting Requirement",
                "reporting_frequency",
                {"monitoring_frequency": "annually", "frequency": "annually"},
            ),
            (
                _BOARD_SEAT_PROHIBITED,
                "pbgc.board_seat_prohibited",
                "Board seat representation prohibited",
                "prohibited_activity",
                "Operational Rule",
                "prohibited_activity",
                {},
            ),
            (
                _OUTSIZED_POSITIONS,
                "pbgc.outsized_positions_prohibited",
                "Outsized sub-asset class positions prohibited",
                "prohibited_activity",
                "Operational Rule",
                "prohibited_activity",
                {},
            ),
            (
                _UNAPPROVED_SUB_ASSET,
                "pbgc.unapproved_sub_asset_prohibited",
                "Unapproved sub-asset class investment prohibited",
                "approval_requirement",
                "Operational Rule",
                "approval_requirement",
                {},
            ),
        ]
        for pattern, pattern_id, rule_name, rule_type, category, metric, extra in prose_specs:
            for match in pattern.finditer(text):
                paragraph = match.group(1).strip()
                _add(
                    f"{pattern_id}|{page_num}",
                    pattern_id=pattern_id,
                    rule_name=rule_name,
                    rule_category=category,
                    rule_type=rule_type,
                    description=paragraph,
                    metric_type=metric,
                    source_page=page_num,
                    source_paragraph=paragraph,
                    **extra,
                )

    return rules
