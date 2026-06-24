"""Backward-compatible re-export."""

from src.extraction.parsers.tabular_parser import parse_tabular_rules as parse_rules

__all__ = ["parse_rules"]
