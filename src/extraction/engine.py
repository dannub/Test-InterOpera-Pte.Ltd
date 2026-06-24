"""Deterministic compliance rule extraction engine — no LLM, no ML."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from src.extraction.analysis.document_classifier import classify_document, zero_rules_payload
from src.extraction.analysis.extraction_validator import validate_extraction_result
from src.extraction.analysis.gap_analysis import analyze_gaps
from src.extraction.analysis.normalizer import dedupe_rules
from src.extraction.analysis.portfolio_filter import filter_portfolio_rules
from src.extraction.analysis.quality_filter import filter_rule_quality
from src.extraction.classification.classifier import classify_rules
from src.extraction.ingestion.pdf_reader import read_document_pages
from src.extraction.ingestion.section_detector import filter_compliance_pages
from src.extraction.library.rule_library import library_stats
from src.extraction.parsers import ALL_PARSERS, run_all_parsers
from src.extraction.parsers.table_rule_extractor import parse_table_rules_from_document
from src.extraction.schema import attach_metadata, validate_extraction
from src.extraction.validation import mark_candidates

Scope = Literal["portfolio", "all"]


def _collect_candidates(
    pages: list[tuple[int, str]],
    document_path: Path,
    *,
    table_focused: bool = False,
) -> list[dict]:
    """Table-first extraction, then specialized and universal parsers."""
    table_rules = parse_table_rules_from_document(document_path, pages)
    prose_rules = run_all_parsers(pages) if not table_focused else []
    if table_focused:
        # Re-run only table + UNJSPF/PBGC specialized parsers on suspicious IPS docs.
        from src.extraction.parsers.pbgc_ips_parser import parse_pbgc_ips_rules
        from src.extraction.parsers.unjspf_ips_parser import parse_unjspf_ips_rules

        prose_rules = [
            *parse_unjspf_ips_rules(pages),
            *parse_pbgc_ips_rules(pages),
        ]
    return dedupe_rules([*table_rules, *prose_rules])


def _process_candidates(
    pages: list[tuple[int, str]],
    document_path: Path,
    *,
    apply_library: bool,
    table_focused: bool = False,
) -> tuple[list[dict], list[dict]]:
    """Parse, dedupe, classify, and quality-filter — returns (kept, rejected)."""
    candidates = _collect_candidates(pages, document_path, table_focused=table_focused)

    rules: list[dict] = []
    for raw in candidates:
        rules.append(
            attach_metadata(
                raw,
                extraction_method="deterministic",
                confidence=1.0,
            )
        )

    if apply_library:
        rules = classify_rules(rules)

    return filter_rule_quality(rules)


def extract_rules(
    document_path: Path,
    *,
    scope: Scope = "portfolio",
    apply_library: bool = False,
    filter_sections: bool = False,
    **_ignored,
) -> dict:
    """
    Extract compliance rules from an investment guideline document.

    Fully deterministic: regex, pattern registry, rule library, universal fallback.
    No LLM. No machine learning. No inferred numeric values.

    Extension points (no source code changes):
    - data/knowledge/pattern_registry.json — add regex patterns
    - /library — approve rules; auto-matched on future documents
    """
    pages = read_document_pages(document_path)
    if not any(text.strip() for _, text in pages):
        raise ValueError("Document contains no extractable text")

    if filter_sections:
        pages = filter_compliance_pages(pages)

    document_analysis = classify_document(pages)

    rules, rejected = _process_candidates(
        pages,
        document_path,
        apply_library=apply_library,
    )
    extraction_validation = validate_extraction_result(
        rules,
        pages,
        document_type=document_analysis.get("document_type"),
    )

    if extraction_validation.get("suspicious"):
        retry_rules, retry_rejected = _process_candidates(
            pages,
            document_path,
            apply_library=apply_library,
            table_focused=True,
        )
        if len(retry_rules) > len(rules):
            rules, rejected = retry_rules, retry_rejected
            extraction_validation = validate_extraction_result(
                rules,
                pages,
                document_type=document_analysis.get("document_type"),
            )
            extraction_validation["table_focused_retry"] = True

    rules = mark_candidates(rules)
    library_matched = sum(1 for r in rules if r.get("library_match"))

    all_candidates = list(rules)
    holdings_evaluable, excluded = filter_portfolio_rules(all_candidates)

    if scope == "portfolio" and holdings_evaluable:
        display_rules = holdings_evaluable
    elif scope == "portfolio" and all_candidates:
        warnings: list[str] = [
            "Portfolio scope requested but no holdings-evaluable rules matched; "
            "returning all extracted candidates."
        ]
        display_rules = all_candidates
        scope = "all"
    else:
        display_rules = all_candidates

    rules = display_rules
    raw_count = len(all_candidates)
    warnings_list: list[str] = list(locals().get("warnings") or [])

    if extraction_validation.get("suspicious"):
        warnings_list.extend(extraction_validation.get("suspicious_reasons") or [])

    unjspf_check = extraction_validation.get("unjspf_check")
    if unjspf_check and unjspf_check.get("extraction_failed"):
        warnings_list.append(
            "UNJSPF IPS extraction failed required-rule checklist: "
            + "; ".join(unjspf_check.get("missing_required") or [])
        )

    if not all_candidates:
        zero = zero_rules_payload(document_analysis)
        warnings_list.append(zero["reason"])

    gap_analysis = analyze_gaps(all_candidates)
    summary = gap_analysis["summary"]

    holdings_evaluable_count = len(holdings_evaluable)
    schema_evaluable = summary.get("evaluable", 0)
    evaluability_diagnostic: dict[str, Any] | None = None
    if holdings_evaluable_count > 0 and schema_evaluable == 0:
        evaluability_diagnostic = {
            "holdings_evaluable_count": holdings_evaluable_count,
            "schema_evaluable": schema_evaluable,
            "schema_partial": summary.get("partial", 0),
            "root_causes": [
                "Rules lack required_fields/calculation_method for strict schema evaluability",
                "Holdings evaluation uses rule_type + limits + asset-class ontology instead",
                "Verify asset_class_ontology mappings if validation still skips allocation rules",
            ],
        }

    if excluded and scope == "all":
        warnings_list.append(
            f"Note: {len(excluded)} rules are non-portfolio (included in all_candidates)."
        )
    elif excluded and scope == "portfolio":
        warnings_list.append(
            f"{len(holdings_evaluable)} holdings-evaluable of {len(all_candidates)} total candidates."
        )

    parser_counts: dict[str, int] = {}
    for r in all_candidates:
        pid = r.get("parser_id") or "unknown"
        parser_counts[pid] = parser_counts.get(pid, 0) + 1

    stats = library_stats()
    result = validate_extraction({"rules": all_candidates, "gap_analysis": gap_analysis})
    result["holdings_evaluable_rules"] = holdings_evaluable
    result["document_analysis"] = document_analysis
    result["validation_summary"] = extraction_validation.get("summary")
    result["extraction_validation"] = extraction_validation
    if not all_candidates:
        result["zero_rules"] = zero_rules_payload(document_analysis)
    result["meta"] = {
        "document_type": document_analysis.get("document_type"),
        "document_evidence": document_analysis.get("evidence", []),
        "has_enforceable_constraints": document_analysis.get("has_enforceable_constraints"),
        "mode": "deterministic",
        "engine": "table-first + specialized parsers + universal fallback + pattern_registry",
        "document": document_path.name,
        "scope": scope,
        "total_rules": len(all_candidates),
        "holdings_evaluable_count": len(holdings_evaluable),
        "parser_candidates": raw_count,
        "library_matched": library_matched,
        "candidates_pending_validation": sum(
            1 for r in rules if r.get("validation_status") == "CANDIDATE"
        ),
        "evaluable": summary["evaluable"],
        "partial": summary["partial"],
        "not_evaluable": summary["not_evaluable"],
        "excluded_count": len(excluded),
        "excluded_sample": excluded[:10],
        "rejected_count": len(rejected),
        "rejected_sample": [
            {
                "rule_name": r.get("rule_name"),
                "rejection_reason": r.get("rejection_reason"),
                "source_page": r.get("source_page"),
            }
            for r in rejected[:15]
        ],
        "parser_breakdown": parser_counts,
        "parsers_available": [name for name, _ in ALL_PARSERS],
        "library_stats": stats,
        "warnings": warnings_list,
        "validation_summary": extraction_validation.get("summary"),
        "extraction_suspicious": extraction_validation.get("suspicious", False),
        "unjspf_extraction_status": (
            unjspf_check.get("status") if unjspf_check else None
        ),
        "evaluability_diagnostic": evaluability_diagnostic,
    }
    return result
