"""Extract tabular content from PDFs — pdfplumber first, OCR fallback for image tables."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

import pdfplumber

logger = logging.getLogger(__name__)

_TABLE_KEYWORDS = re.compile(
    r"\b(minimum|target|maximum|limit|allocation|rating|band|saa)\b",
    re.IGNORECASE,
)

_ALLOCATION_ROW = re.compile(
    r"^(.+?)\s+(\d+(?:\.\d+)?%)\s+(\d+(?:\.\d+)?%)\s+(\d+(?:\.\d+)?%)\s*$",
    re.IGNORECASE,
)

_TARGET_ONLY_ROW = re.compile(
    r"^(.+?)\s+(\d+(?:\.\d+)?%)\s*$",
    re.IGNORECASE,
)

_TABLE_CAPTION = re.compile(
    r"table\s+\d+\s*:\s*(.+)",
    re.IGNORECASE,
)


def _ocr_page_text(page_image: Any) -> str:
    try:
        import pytesseract
    except ImportError:
        logger.debug("pytesseract not installed; skipping OCR table extraction")
        return ""

    try:
        return pytesseract.image_to_string(page_image.original)
    except Exception as exc:
        logger.debug("OCR failed: %s", exc)
        return ""


def _normalize_row(line: str) -> str:
    return re.sub(r"\s+", " ", line.strip())


def _parse_allocation_rows(text: str) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for raw in text.splitlines():
        line = _normalize_row(raw)
        if not line:
            continue
        match = _ALLOCATION_ROW.match(line)
        if match:
            asset = match.group(1).strip(" |")
            if len(asset) < 3 or asset.lower().startswith("asset class"):
                continue
            rows.append(
                {
                    "asset_class": asset,
                    "minimum": match.group(2),
                    "target": match.group(3),
                    "maximum": match.group(4),
                    "source_text": line,
                }
            )
            continue
        if _TABLE_KEYWORDS.search(line):
            target_match = _TARGET_ONLY_ROW.match(line)
            if target_match:
                asset = target_match.group(1).strip(" |")
                if len(asset) >= 3 and not asset.lower().startswith("asset class"):
                    rows.append(
                        {
                            "asset_class": asset,
                            "minimum": None,
                            "target": target_match.group(2),
                            "maximum": None,
                            "source_text": line,
                        }
                    )
    return rows


def extract_pdf_tables(path: Path) -> list[dict[str, Any]]:
    """
    Return structured table rows from a PDF.

    Each entry: page, caption, cells (if pdfplumber), allocation_rows, raw_text.
    """
    results: list[dict[str, Any]] = []
    if not path.exists() or path.suffix.lower() != ".pdf":
        return results

    try:
        with pdfplumber.open(str(path)) as doc:
            for page_num, page in enumerate(doc.pages, start=1):
                caption = None
                page_text = page.extract_text() or ""
                cap_match = _TABLE_CAPTION.search(page_text)
                if cap_match:
                    caption = cap_match.group(0).strip()

                plumber_tables = page.extract_tables() or []
                allocation_rows: list[dict[str, str]] = []
                raw_parts: list[str] = []

                for table in plumber_tables:
                    for row in table:
                        if not row:
                            continue
                        cells = [str(c or "").strip() for c in row]
                        if not any(cells):
                            continue
                        line = " | ".join(c for c in cells if c)
                        raw_parts.append(line)
                        row_text = " ".join(cells)
                        if _TABLE_KEYWORDS.search(row_text):
                            match = _ALLOCATION_ROW.match(_normalize_row(row_text.replace("|", " ")))
                            if match:
                                allocation_rows.append(
                                    {
                                        "asset_class": match.group(1).strip(),
                                        "minimum": match.group(2),
                                        "target": match.group(3),
                                        "maximum": match.group(4),
                                        "source_text": line,
                                    }
                                )

                if not allocation_rows and (caption or "Table 1" in page_text or "Table 2" in page_text):
                    try:
                        ocr_text = _ocr_page_text(page.to_image(resolution=200))
                    except Exception as exc:
                        logger.debug("page image OCR skipped on page %s: %s", page_num, exc)
                        ocr_text = ""
                    if ocr_text:
                        raw_parts.append(ocr_text)
                        allocation_rows.extend(_parse_allocation_rows(ocr_text))

                if allocation_rows or plumber_tables or raw_parts:
                    results.append(
                        {
                            "page": page_num,
                            "caption": caption,
                            "allocation_rows": allocation_rows,
                            "plumber_tables": plumber_tables,
                            "raw_text": "\n".join(raw_parts),
                        }
                    )
    except Exception as exc:
        logger.warning("pdf table extraction failed for %s: %s", path, exc)

    return results
