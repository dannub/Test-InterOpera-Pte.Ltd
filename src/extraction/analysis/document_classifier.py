"""Classify uploaded documents from text content only — never from filename."""

from __future__ import annotations

import re
from typing import Any

DocumentType = str

_INVESTMENT_POLICY_MARKERS: list[tuple[str, str]] = [
    (r"investment policy statement", "investment policy statement"),
    (r"strategic asset allocation", "strategic asset allocation"),
    (r"investment guideline", "investment guideline"),
    (r"portfolio mandate", "portfolio mandate"),
    (r"target allocation", "target allocation"),
    (r"allocation limit", "allocation limit"),
    (r"shall not exceed", "shall not exceed"),
    (r"concentration limit", "concentration limit"),
    (r"prohibited industr", "prohibited industries"),
    (r"credit rating policy", "credit rating policy"),
    (r"investment parameters", "investment parameters"),
]

_TREASURY_MARKERS = [
    (r"treasury policy", "treasury policy"),
    (r"cash management policy", "cash management policy"),
    (r"short[- ]term investment", "short-term investment"),
]

_INVOICE_MARKERS = [
    (r"\binvoice\b", "invoice"),
    (r"\bbill to\b", "bill to"),
    (r"\bamount due\b", "amount due"),
    (r"\bpurchase order\b", "purchase order"),
    (r"\bqty\b.*\bunit price\b", "quantity and unit price"),
    (r"\bsubtotal\b", "subtotal"),
    (r"\bvat\b|\bgst\b", "tax line"),
]

_FINANCIAL_STATEMENT_MARKERS = [
    (r"balance sheet", "balance sheet"),
    (r"statement of comprehensive income", "statement of comprehensive income"),
    (r"cash flow statement", "cash flow statement"),
    (r"notes to the financial statements", "notes to the financial statements"),
]

_ANNUAL_REPORT_MARKERS = [
    (r"annual report", "annual report"),
    (r"letter to shareholders", "letter to shareholders"),
    (r"management discussion and analysis", "management discussion and analysis"),
]

_CONTRACT_MARKERS = [
    (r"\bagreement\b", "agreement"),
    (r"\bwhereas\b", "whereas"),
    (r"\bparty of the first part\b", "party of the first part"),
    (r"\bterms and conditions\b", "terms and conditions"),
]

_OPERATIONAL_MARKERS = [
    (r"operating procedure", "operating procedure"),
    (r"standard operating procedure", "standard operating procedure"),
    (r"workflow", "workflow"),
]

_ENFORCEABLE_MARKERS = re.compile(
    r"minimum|maximum|shall not|must not|may not|prohibited|restricted|"
    r"target allocation|allocation range|concentration limit|credit rating|"
    r"remediat|rebalanc|within \d+ days|per cent|percent|%",
    re.IGNORECASE,
)


def _snippet(text: str, match: re.Match[str], width: int = 120) -> str:
    start = max(0, match.start() - 20)
    end = min(len(text), match.end() + width)
    snippet = re.sub(r"\s+", " ", text[start:end]).strip()
    return snippet[:200]


def _score_markers(text: str, markers: list[tuple[str, str]]) -> tuple[int, list[str]]:
    evidence: list[str] = []
    score = 0
    for pattern, label in markers:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            score += 1
            evidence.append(f"{label}: «{_snippet(text, match)}»")
    return score, evidence


def classify_document(pages: list[tuple[int, str]]) -> dict[str, Any]:
    """
    Determine document type from page text only.
    Filename and upload metadata are intentionally ignored.
    """
    text = "\n".join(page_text for _, page_text in pages)
    normalized = re.sub(r"\s+", " ", text.lower())

    scores: dict[str, tuple[int, list[str]]] = {
        "investment_policy": _score_markers(text, _INVESTMENT_POLICY_MARKERS),
        "treasury_policy": _score_markers(text, _TREASURY_MARKERS),
        "invoice": _score_markers(text, _INVOICE_MARKERS),
        "purchase_order": _score_markers(text, [(r"\bpurchase order\b", "purchase order")]),
        "financial_statement": _score_markers(text, _FINANCIAL_STATEMENT_MARKERS),
        "annual_report": _score_markers(text, _ANNUAL_REPORT_MARKERS),
        "contract": _score_markers(text, _CONTRACT_MARKERS),
        "operational_procedure": _score_markers(text, _OPERATIONAL_MARKERS),
    }

    # Investment guideline as alias
    ig_score, ig_ev = _score_markers(
        text,
        [(r"investment guideline", "investment guideline"), (r"fund guideline", "fund guideline")],
    )
    if ig_score:
        prev = scores["investment_policy"]
        scores["investment_policy"] = (prev[0] + ig_score, prev[1] + ig_ev)

    best_type = "unknown"
    best_score = 0
    best_evidence: list[str] = []

    for doc_type, (score, evidence) in scores.items():
        if score > best_score:
            best_score = score
            best_type = doc_type
            best_evidence = evidence

    if best_type == "purchase_order" and scores["invoice"][0] >= scores["purchase_order"][0]:
        best_type = "invoice"

    has_enforceable = bool(_ENFORCEABLE_MARKERS.search(text))
    enforceable_evidence: list[str] = []
    if has_enforceable:
        match = _ENFORCEABLE_MARKERS.search(text)
        if match:
            enforceable_evidence.append(f"enforceable marker: «{_snippet(text, match)}»")

    policy_like = best_type in {
        "investment_policy",
        "treasury_policy",
        "portfolio_mandate",
        "regulatory_document",
    } or best_type == "investment_policy"

    return {
        "document_type": best_type if best_score > 0 else "unknown",
        "confidence": min(1.0, round(best_score / 4, 2)) if best_score else 0.0,
        "evidence": best_evidence[:6],
        "has_enforceable_constraints": has_enforceable,
        "enforceable_evidence": enforceable_evidence[:3],
        "is_policy_document": policy_like and best_score > 0,
        "page_count": len(pages),
        "char_count": len(text),
    }


def zero_rules_payload(analysis: dict[str, Any]) -> dict[str, Any]:
    """Structured response when no rules are extracted."""
    doc_type = analysis.get("document_type", "unknown")
    if not analysis.get("has_enforceable_constraints"):
        reason = "No enforceable policy constraints found in document content"
    elif analysis.get("is_policy_document"):
        reason = (
            f"Document content indicates {doc_type.replace('_', ' ')} with enforceable "
            "language, but no rules were parsed — table text may be missing or format unsupported"
        )
    else:
        reason = (
            f"Document classified as {doc_type.replace('_', ' ')} — "
            "no investment compliance rules extracted from content"
        )
    return {
        "document_type": doc_type,
        "rules_found": 0,
        "reason": reason,
        "evidence": analysis.get("evidence", []),
    }
