"""Backward-compatible re-export."""

from src.extraction.ingestion.pdf_reader import read_document_pages, read_pdf, read_pdf_pages

__all__ = ["read_document_pages", "read_pdf", "read_pdf_pages"]
