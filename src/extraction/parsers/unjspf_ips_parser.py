"""UNJSPF Investment Policy Statement (2023 style) — table-first + prose constraints."""

from __future__ import annotations

import re
from typing import Any

from src.extraction.parsers.base import make_candidate

PARSER_ID = "unjspf_ips_parser"

_WS = r"[\s\n]+"

_SAA_BREACH = re.compile(
    rf"(Each asset class of the portfolio must stay within specified limits[^.]{{0,320}}\.)",
    re.IGNORECASE | re.DOTALL,
)

_CASH_REMEDIATION = re.compile(
    rf"(Total Cash stay temporarily above the limits, but it needs to be\s+remediated in within (\d+) days\.)",
    re.IGNORECASE | re.DOTALL,
)

_CREDIT_FLOOR = re.compile(
    rf"(The minimum rating accepted for any{_WS}rated eligible security is (B-/B3)[^.]{{0,200}}\.)",
    re.IGNORECASE | re.DOTALL,
)

_TOBACCO_FOSSIL_RESTRICTED = re.compile(
    rf"(Investments in companies that derive any revenue from the production of{_WS}tobacco[^.]{{0,500}}restricted\.)",
    re.IGNORECASE | re.DOTALL,
)

_WEAPONS_PROHIBITED = re.compile(
    rf"(The Fund is prohibited from investing in securities{_WS}of companies that derive any revenue from the production of military weapons[^.]{{0,800}}\.)",
    re.IGNORECASE | re.DOTALL,
)

_WEAPONS_COMPONENT = re.compile(
    rf"(derive more than (\d+){_WS}per cent of their revenue from the{_WS}production of customized components[^.]{{0,200}}\.)",
    re.IGNORECASE | re.DOTALL,
)

_QUARTERLY_REBALANCE = re.compile(
    rf"((?:The )?benchmark is rebalanced at the end of each quarter[^.]{{0,200}}\.)",
    re.IGNORECASE | re.DOTALL,
)

_MONTHLY_IIC = re.compile(
    rf"(On a monthly basis, during OIM IIC[^.]{{0,260}}\.)",
    re.IGNORECASE | re.DOTALL,
)

_WEEKLY_RISK = re.compile(
    rf"(Actual risk in various portfolios will be monitored[^.]{{0,200}}reported{_WS}weekly[^.]*\.)",
    re.IGNORECASE | re.DOTALL,
)

_TRACKING_ERROR = re.compile(
    rf"(The maximum allowable tracking error[^.]{{0,220}}approved by the Risk Committee\.)",
    re.IGNORECASE | re.DOTALL,
)

_GEO_DEVELOPING = re.compile(
    rf"(a larger proportion of the{_WS}investment of the resources of the Fund is made in developing countries[^.]*\.)",
    re.IGNORECASE | re.DOTALL,
)

_ESG_INDEX_RESTRICTIONS = re.compile(
    rf"(adjusted for restrictions on investing in tobacco, controversial weapons, thermal{_WS}coal and fossil fuel companies[^.]*\.)",
    re.IGNORECASE | re.DOTALL,
)

_SEC_LENDING_TREASURY = re.compile(
    rf"(the securities{_WS}lending program scope has been limited to US Treasury[^.]*\.)",
    re.IGNORECASE | re.DOTALL,
)

_DERIVATIVES_HEDGING = re.compile(
    rf"(OIM may use exchange-traded futures, swaps[^.]{{0,220}}for the purpose of risk management and{_WS}hedging[^.]*\.)",
    re.IGNORECASE | re.DOTALL,
)

_CONCENTRATION_MANUAL = re.compile(
    rf"(The Fund applies concentration limits for both internally and externally{_WS}managed assets which are specified in the OIM Risk Manual\.)",
    re.IGNORECASE | re.DOTALL,
)

_ALM_FREQUENCY = re.compile(
    rf"(A full ALM study is performed every four years[^.]{{0,200}}\.)",
    re.IGNORECASE | re.DOTALL,
)

_COMPLIANCE_MONITORING = re.compile(
    rf"(Automated monitoring of{_WS}these limits is conducted daily by the Compliance team[^.]{{0,260}}\.)",
    re.IGNORECASE | re.DOTALL,
)


def _evidence(
    paragraph: str,
    page_num: int,
    reason: str,
) -> dict[str, Any]:
    text = paragraph.strip()
    return {
        "source_page": page_num,
        "source_text": text[:500],
        "source_paragraph": text[:500],
        "extraction_reason": reason,
    }


def _is_unjspf_ips(pages: list[tuple[int, str]]) -> bool:
    sample = "\n".join(text for _, text in pages[:6])
    return (
        "UNJSPF" in sample
        or "United Nations Joint Staff Pension Fund" in sample
        or (
            "Investment Policy Statement" in sample
            and "Office of Investment Management" in sample
        )
    )


def parse_unjspf_ips_rules(pages: list[tuple[int, str]]) -> list[dict[str, Any]]:
    if not _is_unjspf_ips(pages):
        return []

    rules: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _add(key: str, *, reason: str, paragraph: str, page_num: int, **kwargs: Any) -> None:
        if key in seen:
            return
        seen.add(key)
        rules.append(
            make_candidate(
                parser_id=PARSER_ID,
                pattern_id=kwargs.pop("pattern_id"),
                **_evidence(paragraph, page_num, reason),
                **kwargs,
            )
        )

    for page_num, text in pages:
        for match in _SAA_BREACH.finditer(text):
            paragraph = match.group(1).strip()
            _add(
                f"saa|{page_num}",
                pattern_id="unjspf.saa_breach_rebalance",
                reason="Governance prose: asset classes must stay within SAA limits (Table 1)",
                paragraph=paragraph,
                page_num=page_num,
                rule_name="Strategic asset allocation range compliance",
                rule_category="Allocation Limit",
                rule_type="allocation_band",
                description=paragraph,
                metric_type="nav_percentage",
                monitoring_frequency="monthly",
                frequency="monthly",
                breach_action="rebalance to SAA ranges",
            )

        for match in _CASH_REMEDIATION.finditer(text):
            paragraph = match.group(1).strip()
            days = int(match.group(2))
            _add(
                f"cash|{page_num}",
                pattern_id="unjspf.cash_remediation",
                reason="Remediation prose: Total Cash above-limit must be remediated within stated days",
                paragraph=paragraph,
                page_num=page_num,
                rule_name="Total Cash above-limit remediation",
                rule_category="Liquidity Risk",
                rule_type="remediation_requirement",
                asset_class="Total Cash",
                description=paragraph,
                metric_type="nav_percentage",
                remediation_days=days,
                breach_action=f"remediate within {days} days",
            )

        for match in _CREDIT_FLOOR.finditer(text):
            paragraph = match.group(1).strip()
            floor = match.group(2).strip()
            _add(
                f"credit|{page_num}",
                pattern_id="unjspf.credit_floor",
                reason="Credit rule: minimum accepted rating for eligible securities",
                paragraph=paragraph,
                page_num=page_num,
                rule_name="Minimum eligible security credit rating",
                rule_category="Credit Risk",
                rule_type="credit_rating_limit",
                description=paragraph,
                metric_type="minimum_rating",
                minimum_value=floor,
                rating=floor,
                monitoring_frequency="daily",
                frequency="daily",
            )

        for match in _WEAPONS_PROHIBITED.finditer(text):
            paragraph = match.group(1).strip()
            _add(
                f"weapons|{page_num}",
                pattern_id="unjspf.weapons_prohibited",
                reason="Restricted investment: prohibition on military weapons revenue",
                paragraph=paragraph,
                page_num=page_num,
                rule_name="Military weapons investment prohibition",
                rule_category="Operational Rule",
                rule_type="prohibited_industry",
                description=paragraph,
                metric_type="prohibited_activity",
                industry="military weapons; WMD",
            )

        for match in _WEAPONS_COMPONENT.finditer(text):
            paragraph = match.group(1).strip()
            pct = match.group(2)
            _add(
                f"weapons_comp|{page_num}",
                pattern_id="unjspf.weapons_component_limit",
                reason="Restricted investment: customized military components revenue threshold",
                paragraph=paragraph,
                page_num=page_num,
                rule_name="Military weapons component revenue limit",
                rule_category="Operational Rule",
                rule_type="prohibited_industry",
                description=paragraph,
                metric_type="prohibited_activity",
                maximum_value=f"{pct}%",
                industry="military weapons components",
            )

        for match in _TOBACCO_FOSSIL_RESTRICTED.finditer(text):
            paragraph = match.group(1).strip()
            _add(
                f"tobacco|{page_num}",
                pattern_id="unjspf.tobacco_restricted",
                reason="Restricted investment: tobacco production revenue",
                paragraph=paragraph,
                page_num=page_num,
                rule_name="Tobacco investment restriction",
                rule_category="Operational Rule",
                rule_type="prohibited_industry",
                description=paragraph,
                metric_type="prohibited_activity",
                industry="tobacco",
            )
            _add(
                f"fossil|{page_num}",
                pattern_id="unjspf.fossil_restricted",
                reason="Restricted investment: fossil fuels and thermal coal (same policy paragraph)",
                paragraph=paragraph,
                page_num=page_num,
                rule_name="Fossil fuel investment restriction",
                rule_category="Operational Rule",
                rule_type="prohibited_industry",
                description=paragraph,
                metric_type="prohibited_activity",
                industry="fossil fuels; thermal coal",
            )

        prose_specs: list[tuple[Any, str, str, str, str, str, str, dict[str, Any]]] = [
            (
                _QUARTERLY_REBALANCE,
                "unjspf.quarterly_benchmark_rebalance",
                "Quarterly policy benchmark rebalancing",
                "Governance prose: quarterly benchmark rebalancing to SAA weights",
                "rebalancing_rule",
                "Operational Rule",
                "rebalancing_frequency",
                {"monitoring_frequency": "quarterly", "frequency": "quarterly"},
            ),
            (
                _MONTHLY_IIC,
                "unjspf.monthly_iic_review",
                "Monthly asset class weight review (IIC)",
                "Governance prose: monthly IIC review of asset class weights",
                "reporting_requirement",
                "Reporting Requirement",
                "reporting_frequency",
                {"monitoring_frequency": "monthly", "frequency": "monthly"},
            ),
            (
                _WEEKLY_RISK,
                "unjspf.weekly_risk_reporting",
                "Weekly portfolio risk reporting",
                "Governance prose: weekly portfolio risk monitoring and reporting",
                "reporting_requirement",
                "Reporting Requirement",
                "reporting_frequency",
                {"monitoring_frequency": "weekly", "frequency": "weekly"},
            ),
            (
                _TRACKING_ERROR,
                "unjspf.tracking_error_limit",
                "Maximum allowable tracking error",
                "Market risk prose: maximum tracking error approved by Risk Committee",
                "tracking_error_limit",
                "Market Risk",
                "tracking_error",
                {"monitoring_frequency": "annually", "frequency": "annually"},
            ),
            (
                _GEO_DEVELOPING,
                "unjspf.geo_developing_countries",
                "Developing countries investment proportion requirement",
                "Policy prose: developing countries investment proportion",
                "regulatory_eligibility",
                "Operational Rule",
                "investment_eligibility",
                {},
            ),
            (
                _ESG_INDEX_RESTRICTIONS,
                "unjspf.esg_index_restrictions",
                "ESG benchmark industry restrictions",
                "Restricted investment: ESG index exclusions (tobacco, weapons, coal, fossil)",
                "prohibited_industry",
                "Operational Rule",
                "prohibited_activity",
                {"industry": "tobacco; controversial weapons; thermal coal; fossil fuels"},
            ),
            (
                _SEC_LENDING_TREASURY,
                "unjspf.sec_lending_treasury_only",
                "Securities lending limited to US Treasury",
                "Eligibility prose: securities lending limited to US Treasury",
                "regulatory_eligibility",
                "Operational Rule",
                "investment_eligibility",
                {"asset_class": "US Treasury"},
            ),
            (
                _DERIVATIVES_HEDGING,
                "unjspf.derivatives_hedging_only",
                "Derivatives for risk management and hedging only",
                "Eligibility prose: derivatives for hedging only",
                "regulatory_eligibility",
                "Operational Rule",
                "investment_eligibility",
                {},
            ),
            (
                _CONCENTRATION_MANUAL,
                "unjspf.concentration_manual_ref",
                "Concentration limits (OIM Risk Manual)",
                "Concentration prose: limits specified in OIM Risk Manual",
                "issuer_concentration",
                "Concentration Limit",
                "issuer_concentration",
                {},
            ),
            (
                _ALM_FREQUENCY,
                "unjspf.alm_quadrennial",
                "Quadrennial ALM study requirement",
                "Governance prose: ALM study every four years",
                "governance_requirement",
                "Operational Rule",
                "policy_review",
                {"frequency": "every four years"},
            ),
            (
                _COMPLIANCE_MONITORING,
                "unjspf.daily_compliance_monitoring",
                "Daily credit limit compliance monitoring",
                "Governance prose: daily automated compliance monitoring",
                "monitoring_metric",
                "Reporting Requirement",
                "reporting_frequency",
                {"monitoring_frequency": "daily", "frequency": "daily"},
            ),
        ]

        for pattern, pattern_id, rule_name, reason, rule_type, category, metric, extra in prose_specs:
            for match in pattern.finditer(text):
                paragraph = match.group(1).strip()
                _add(
                    f"{pattern_id}|{page_num}",
                    pattern_id=pattern_id,
                    reason=reason,
                    paragraph=paragraph,
                    page_num=page_num,
                    rule_name=rule_name,
                    rule_category=category,
                    rule_type=rule_type,
                    description=paragraph,
                    metric_type=metric,
                    **extra,
                )

    return rules
