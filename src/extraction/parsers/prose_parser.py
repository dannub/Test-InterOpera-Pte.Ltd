"""Generic prose patterns loaded from pattern_registry.json."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from src.extraction.parsers.base import make_candidate

ROOT = Path(__file__).resolve().parent.parent.parent.parent
REGISTRY_PATH = ROOT / "data" / "knowledge" / "pattern_registry.json"
CUSTOM_REGISTRY_PATH = ROOT / "data" / "knowledge" / "custom_patterns.json"

PARSER_ID = "prose_parser"


def _load_patterns() -> list[dict[str, Any]]:
    patterns: list[dict[str, Any]] = []
    for path in (REGISTRY_PATH, CUSTOM_REGISTRY_PATH):
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        patterns.extend(data.get("patterns", []))
    return sorted(
        [p for p in patterns if p.get("enabled", True)],
        key=lambda p: p.get("priority", 100),
    )


def _group_value(match: re.Match[str], group_num: int | None) -> str | None:
    if not group_num:
        return None
    try:
        return match.group(group_num).strip()
    except IndexError:
        return None


def parse_prose_rules(pages: list[tuple[int, str]]) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []
    seen: set[str] = set()

    for spec in _load_patterns():
        pattern_id = spec["id"]
        try:
            compiled = re.compile(spec["regex"], re.IGNORECASE | re.MULTILINE)
        except re.error:
            continue

        min_g = spec.get("minimum_value_group")
        max_g = spec.get("maximum_value_group")

        for page_num, text in pages:
            for match in compiled.finditer(text):
                paragraph = match.group(1).strip() if match.lastindex else match.group(0).strip()
                dedupe = f"{pattern_id}|{page_num}|{paragraph[:80]}"
                if dedupe in seen:
                    continue
                seen.add(dedupe)

                min_val = _group_value(match, min_g)
                max_val = _group_value(match, max_g)
                if min_val and min_val.replace(".", "").isdigit() and "percent" in paragraph.lower():
                    min_val = f"{min_val}%"
                if max_val and max_val.replace(".", "").isdigit() and "percent" in paragraph.lower():
                    max_val = f"{max_val}%"

                rules.append(
                    make_candidate(
                        parser_id=PARSER_ID,
                        pattern_id=pattern_id,
                        rule_name=spec.get("rule_name", "Compliance limit"),
                        description=paragraph,
                        minimum_value=min_val,
                        maximum_value=max_val,
                        units="% of portfolio" if (min_val or max_val) and "%" in str(min_val or max_val) else None,
                        source_page=page_num,
                        source_paragraph=paragraph,
                        rule_type=spec.get("rule_type_hint"),
                    )
                )

    return rules
