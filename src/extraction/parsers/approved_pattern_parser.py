"""Match approved historical rules against new documents — no code changes needed."""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any

from src.extraction.library.rule_library import load_approved_rules
from src.extraction.parsers.base import make_candidate

PARSER_ID = "approved_pattern_parser"

_MIN_PARA_LEN = 24
_MIN_MATCH_RATIO = 0.72


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower().strip())


def _find_paragraph_in_page(needle: str, page_text: str) -> str | None:
    """Return the best matching span from page_text for needle."""
    needle_norm = _normalize(needle)
    if len(needle_norm) < _MIN_PARA_LEN:
        return None

    page_norm = _normalize(page_text)
    if needle_norm in page_norm:
        return needle.strip()

    # Sliding window for near-matches (PDF line breaks differ)
    words = needle_norm.split()
    if len(words) < 4:
        return None
    anchor = " ".join(words[:6])
    if anchor in page_norm:
        return needle.strip()

    for window in (needle_norm, needle_norm[:120], needle_norm[:80]):
        if len(window) < _MIN_PARA_LEN:
            continue
        ratio = SequenceMatcher(None, window, page_norm).ratio()
        if ratio >= _MIN_MATCH_RATIO:
            return needle.strip()

    return None


def parse_approved_patterns(pages: list[tuple[int, str]]) -> list[dict[str, Any]]:
    """Re-find historically approved rule text in new documents."""
    approved = load_approved_rules()
    if not approved:
        return []

    rules: list[dict[str, Any]] = []
    seen: set[str] = set()

    for rec in approved:
        para = (rec.get("source_paragraph") or rec.get("description") or "").strip()
        if len(para) < _MIN_PARA_LEN:
            continue

        rule_type = rec.get("rule_type")
        key_base = f"{rule_type}|{_normalize(para)[:80]}"

        for page_num, text in pages:
            matched = _find_paragraph_in_page(para, text)
            if not matched:
                continue
            key = f"{key_base}|{page_num}"
            if key in seen:
                continue
            seen.add(key)

            rules.append(
                make_candidate(
                    parser_id=PARSER_ID,
                    pattern_id="approved.historical_match",
                    match_method="library",
                    rule_name=rec.get("rule_name") or "Approved rule match",
                    rule_category=rec.get("rule_category"),
                    rule_type=rule_type,
                    description=matched,
                    metric_type=rec.get("metric_type"),
                    minimum_value=rec.get("minimum_value"),
                    maximum_value=rec.get("maximum_value"),
                    target_value=rec.get("target_value"),
                    units=rec.get("units"),
                    source_page=page_num,
                    source_paragraph=matched,
                )
            )
            break

    return rules
