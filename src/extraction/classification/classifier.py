"""Ontology classifier — deterministic rule_type matching."""

from __future__ import annotations

from src.extraction.library.rule_library import classify_rules_from_library, enrich_from_library

__all__ = ["classify_rules", "enrich_rule"]


def classify_rules(rules: list[dict]) -> list[dict]:
    return classify_rules_from_library(rules)


def enrich_rule(rule: dict) -> dict:
    return enrich_from_library(rule)
