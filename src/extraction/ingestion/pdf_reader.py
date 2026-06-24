"""Extract text from investment guideline documents."""

from __future__ import annotations

from pathlib import Path

from pypdf import PdfReader


def read_pdf_pages(path: Path) -> list[tuple[int, str]]:
    reader = PdfReader(str(path))
    return [
        (page_num, (page.extract_text() or "").strip())
        for page_num, page in enumerate(reader.pages, start=1)
    ]


def read_document_pages(path: Path) -> list[tuple[int, str]]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return read_pdf_pages(path)
    return [(1, path.read_text(encoding="utf-8"))]
