"""Filter document pages to compliance-relevant sections (deterministic)."""

from __future__ import annotations

import re

_COMPLIANCE_MARKERS = re.compile(
    r"appendix\s+2\.|asset allocation|mandate|portfolio diversification|"
    r"constraints|credit quality|duration|liquidity|concentration|"
    r"allocation limit|investment policy",
    re.I,
)

_SKIP_MARKERS = re.compile(
    r"table of contents|definitions|roles and responsibilities|"
    r"actuarial|mortality|discount rate|funding policy|governance",
    re.I,
)


def page_is_compliance_relevant(text: str) -> bool:
    if _SKIP_MARKERS.search(text) and not _COMPLIANCE_MARKERS.search(text):
        return False
    return bool(_COMPLIANCE_MARKERS.search(text) or re.search(r"\d+(?:\.\d+)?%", text))


def filter_compliance_pages(pages: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """Return pages likely containing portfolio compliance rules."""
    relevant = [(n, t) for n, t in pages if page_is_compliance_relevant(t)]
    return relevant if relevant else pages
