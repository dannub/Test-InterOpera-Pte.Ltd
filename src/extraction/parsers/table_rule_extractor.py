"""Table-first rule extraction — allocation bands, credit rows, limits from tabular data."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from src.extraction.ingestion.pdf_tables import extract_pdf_tables
from src.extraction.parsers.base import make_candidate

PARSER_ID = "table_rule_extractor"

_CREDIT_ROW = re.compile(
    r"(?:minimum|min\.?)\s+(?:rating|credit)[^.]{0,80}?(B-/?B3|investment\s+grade|BBB)",
    re.IGNORECASE,
)

_RESTRICTED_ROW = re.compile(
    r"\b(prohibited|restricted|shall not invest|may not invest)\b",
    re.IGNORECASE,
)


def _evidence(
    *,
    source_page: int,
    source_text: str,
    extraction_reason: str,
) -> dict[str, Any]:
    return {
        "source_page": source_page,
        "source_text": source_text[:500],
        "source_paragraph": source_text[:500],
        "extraction_reason": extraction_reason,
    }


def _allocation_rule(
    row: dict[str, str],
    *,
    page: int,
    caption: str | None,
    table_index: int,
) -> dict[str, Any]:
    asset = row["asset_class"]
    source_text = row.get("source_text") or (
        f"{asset} {row.get('minimum') or ''} {row.get('target') or ''} {row.get('maximum') or ''}".strip()
    )
    reason = (
        f"Table-first scan: row contains min/target/max allocation columns"
        f" ({caption or f'table on page {page}'})"
    )
    min_v = row.get("minimum")
    max_v = row.get("maximum")
    tgt = row.get("target")
    desc_parts = [f"{asset}:"]
    if min_v:
        desc_parts.append(f"minimum {min_v}")
    if tgt:
        desc_parts.append(f"target {tgt}")
    if max_v:
        desc_parts.append(f"maximum {max_v}")
    return make_candidate(
        parser_id=PARSER_ID,
        pattern_id="table.allocation_band",
        match_method="table_scan",
        rule_name=f"{asset} strategic allocation band",
        rule_category="Allocation Limit",
        rule_type="allocation_band",
        asset_class=asset,
        description=", ".join(desc_parts),
        metric_type="nav_percentage",
        minimum_value=min_v,
        target_value=tgt,
        maximum_value=max_v,
        units="% of portfolio",
        monitoring_frequency="monthly",
        breach_action="rebalance to SAA ranges",
        **_evidence(
            source_page=page,
            source_text=source_text,
            extraction_reason=reason,
        ),
    )


def parse_table_rules_from_document(
    document_path: Path,
    pages: list[tuple[int, str]] | None = None,
) -> list[dict[str, Any]]:
    """Scan all PDF tables before prose parsers; evaluate keyword rows as candidate rules."""
    rules: list[dict[str, Any]] = []
    seen: set[str] = set()

    tables = extract_pdf_tables(document_path)
    for table_index, table in enumerate(tables):
        page = int(table["page"])
        caption = table.get("caption")
        for row in table.get("allocation_rows") or []:
            key = f"{row['asset_class']}|{row['minimum']}|{row['target']}|{row['maximum']}"
            if key in seen:
                continue
            seen.add(key)
            candidate = _allocation_rule(
                row,
                page=page,
                caption=caption,
                table_index=table_index,
            )
            rules.append(candidate)

    if pages:
        rules.extend(_parse_inline_table_references(pages, seen))

    return rules


def _parse_inline_table_references(
    pages: list[tuple[int, str]],
    seen: set[str],
) -> list[dict[str, Any]]:
    """Catch min/target/max rows embedded in page text (non-OCR)."""
    rules: list[dict[str, Any]] = []
    row_re = re.compile(
        r"^(.{3,60}?)\s+(\d+(?:\.\d+)?%)\s+(\d+(?:\.\d+)?%)\s+(\d+(?:\.\d+)?%)\s*$",
        re.MULTILINE,
    )
    for page_num, text in pages:
        for match in row_re.finditer(text):
            asset = match.group(1).strip()
            if asset.lower().startswith("asset class"):
                continue
            row = {
                "asset_class": asset,
                "minimum": match.group(2),
                "target": match.group(3),
                "maximum": match.group(4),
                "source_text": match.group(0).strip(),
            }
            key = f"{row['asset_class']}|{row['minimum']}|{row['target']}|{row['maximum']}"
            if key in seen:
                continue
            seen.add(key)
            rules.append(
                _allocation_rule(
                    row,
                    page=page_num,
                    caption=None,
                    table_index=-1,
                )
            )
    return rules
