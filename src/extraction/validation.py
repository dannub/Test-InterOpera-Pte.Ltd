"""Validation layer — candidate rules await human approval."""

from __future__ import annotations

from typing import Any

VALIDATION_STATUSES = frozenset({"CANDIDATE", "APPROVED", "REJECTED"})


def mark_candidates(rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    marked: list[dict[str, Any]] = []
    for rule in rules:
        out = dict(rule)
        if out.get("validation_status") not in VALIDATION_STATUSES:
            out["validation_status"] = "CANDIDATE"
        marked.append(out)
    return marked


def mark_approved(rule: dict[str, Any]) -> dict[str, Any]:
    out = dict(rule)
    out["validation_status"] = "APPROVED"
    return out
