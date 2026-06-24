"""Parser base types and rule builders."""

from __future__ import annotations

from typing import Any, Protocol

from src.extraction.schema import RULE_FIELDS

PROVENANCE_FIELDS = ("parser_id", "pattern_id", "match_method")


def blank_rule() -> dict[str, Any]:
    return {field: None for field in RULE_FIELDS}


def make_candidate(
    *,
    parser_id: str,
    pattern_id: str,
    match_method: str = "regex",
    **fields: Any,
) -> dict[str, Any]:
    """Build a raw candidate rule with full provenance."""
    rule = blank_rule()
    rule.update(fields)
    rule["parser_id"] = parser_id
    rule["pattern_id"] = pattern_id
    rule["match_method"] = match_method
    return rule


class RuleParser(Protocol):
    parser_id: str

    def parse(self, pages: list[tuple[int, str]]) -> list[dict[str, Any]]: ...
