"""Export extracted compliance rules to Excel (.xlsx)."""

from __future__ import annotations

import io
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

_RULE_COLUMNS: list[tuple[str, str]] = [
    ("rule_name", "Rule Name"),
    ("rule_type", "Rule Type"),
    ("rule_category", "Category"),
    ("evaluation_status", "Eval Status"),
    ("validation_status", "Validation"),
    ("minimum_value", "Min"),
    ("target_value", "Target"),
    ("maximum_value", "Max"),
    ("units", "Units"),
    ("metric_type", "Metric"),
    ("required_fields", "Required Fields"),
    ("calculation_method", "Calculation"),
    ("source_page", "Page"),
    ("source_paragraph", "Source Text"),
    ("parser_id", "Parser"),
    ("library_match", "Library Match"),
    ("gap_notes", "Gap Notes"),
]


def _cell_value(rule: dict[str, Any], key: str) -> str:
    val = rule.get(key)
    if val is None:
        return ""
    if isinstance(val, list):
        return "; ".join(str(v) for v in val)
    return str(val)


def rules_to_workbook(result: dict[str, Any]) -> Workbook:
    """Build an openpyxl workbook from extraction result."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Holdings Rules"

    header_fill = PatternFill("solid", fgColor="1E3A5F")
    header_font = Font(bold=True, color="FFFFFF")

    for col, (_, label) in enumerate(_RULE_COLUMNS, start=1):
        cell = ws.cell(row=1, column=col, value=label)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    rules = result.get("rules") or []
    for row_idx, rule in enumerate(rules, start=2):
        for col_idx, (key, _) in enumerate(_RULE_COLUMNS, start=1):
            cell = ws.cell(row=row_idx, column=col_idx, value=_cell_value(rule, key))
            if key == "source_paragraph":
                cell.alignment = Alignment(wrap_text=True, vertical="top")

    for col_idx, (key, _) in enumerate(_RULE_COLUMNS, start=1):
        letter = get_column_letter(col_idx)
        if key == "source_paragraph":
            ws.column_dimensions[letter].width = 48
        elif key in ("rule_name", "calculation_method"):
            ws.column_dimensions[letter].width = 28
        elif key == "required_fields":
            ws.column_dimensions[letter].width = 22
        else:
            ws.column_dimensions[letter].width = 14

    ws.freeze_panes = "A2"

    meta = result.get("meta") or {}
    gap = (result.get("gap_analysis") or {}).get("summary") or {}
    summary = wb.create_sheet("Summary")
    summary_rows = [
        ("Document", meta.get("document", "")),
        ("Scope", meta.get("scope", "")),
        ("Total Rules", meta.get("total_rules", len(rules))),
        ("Evaluable", gap.get("evaluable", meta.get("evaluable", ""))),
        ("Partial", gap.get("partial", meta.get("partial", ""))),
        ("Not Evaluable", gap.get("not_evaluable", meta.get("not_evaluable", ""))),
        ("Library Matched", meta.get("library_matched", "")),
        ("Rejected", meta.get("rejected_count", "")),
    ]
    for row, (label, value) in enumerate(summary_rows, start=1):
        summary.cell(row=row, column=1, value=label).font = Font(bold=True)
        summary.cell(row=row, column=2, value=value)
    summary.column_dimensions["A"].width = 18
    summary.column_dimensions["B"].width = 40

    warnings = meta.get("warnings") or []
    if warnings:
        summary.cell(row=len(summary_rows) + 2, column=1, value="Warnings").font = Font(bold=True)
        for i, w in enumerate(warnings, start=len(summary_rows) + 3):
            summary.cell(row=i, column=1, value=w)

    return wb


def rules_to_excel_bytes(result: dict[str, Any]) -> bytes:
    """Serialize extraction result to .xlsx bytes."""
    wb = rules_to_workbook(result)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


_HOLDINGS_COLUMNS: list[tuple[str, str]] = [
    ("instrument_id", "Instrument ID"),
    ("instrument_name", "Instrument Name"),
    ("asset_class", "Asset Class"),
    ("issuer_name", "Issuer"),
    ("issuer_type", "Issuer Type"),
    ("parent_issuer", "Parent Issuer"),
    ("credit_rating", "Credit Rating"),
    ("downgraded_from", "Downgraded From"),
    ("market_value_sgd", "Market Value (SGD)"),
    ("weight_pct", "Weight %"),
    ("modified_duration", "Modified Duration"),
]


def holdings_to_workbook(data: dict[str, Any]) -> Workbook:
    """Build workbook from imported holdings CSV."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Positions"

    header_fill = PatternFill("solid", fgColor="1E3A5F")
    header_font = Font(bold=True, color="FFFFFF")

    for col, (_, label) in enumerate(_HOLDINGS_COLUMNS, start=1):
        cell = ws.cell(row=1, column=col, value=label)
        cell.fill = header_fill
        cell.font = header_font

    positions = data.get("positions") or []
    for row_idx, pos in enumerate(positions, start=2):
        for col_idx, (key, _) in enumerate(_HOLDINGS_COLUMNS, start=1):
            ws.cell(row=row_idx, column=col_idx, value=_cell_value(pos, key))

    for col_idx, (key, _) in enumerate(_HOLDINGS_COLUMNS, start=1):
        letter = get_column_letter(col_idx)
        ws.column_dimensions[letter].width = 22 if key == "instrument_name" else 16

    ws.freeze_panes = "A2"

    summary = wb.create_sheet("Allocation")
    summary.cell(row=1, column=1, value="Asset Class").font = Font(bold=True)
    summary.cell(row=1, column=2, value="Market Value (SGD)").font = Font(bold=True)
    summary.cell(row=1, column=3, value="Weight %").font = Font(bold=True)
    for row_idx, row in enumerate(data.get("summary", {}).get("by_asset_class", []), start=2):
        summary.cell(row=row_idx, column=1, value=row.get("name", ""))
        summary.cell(row=row_idx, column=2, value=row.get("market_value_sgd", ""))
        summary.cell(row=row_idx, column=3, value=row.get("weight_pct", ""))

    meta = data.get("meta") or {}
    info = wb.create_sheet("Summary")
    info_rows = [
        ("Source", meta.get("document", "")),
        ("Positions", meta.get("position_count", len(positions))),
        ("Total NAV (SGD)", meta.get("total_nav_sgd", "")),
    ]
    for row, (label, value) in enumerate(info_rows, start=1):
        info.cell(row=row, column=1, value=label).font = Font(bold=True)
        info.cell(row=row, column=2, value=value)

    return wb


def holdings_to_excel_bytes(data: dict[str, Any]) -> bytes:
    """Serialize holdings import result to .xlsx bytes."""
    wb = holdings_to_workbook(data)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


_VALIDATION_COLUMNS: list[tuple[str, str]] = [
    ("rule_name", "Rule"),
    ("metric", "Metric"),
    ("computed_value", "Actual"),
    ("limit_display", "Limit"),
    ("status", "Status"),
    ("pass", "Pass"),
    ("rule_type", "Type"),
    ("source_document", "Source"),
]


def validation_to_workbook(validation: dict[str, Any]) -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = "Compliance Check"

    header_fill = PatternFill("solid", fgColor="1E3A5F")
    header_font = Font(bold=True, color="FFFFFF")
    for col, (_, label) in enumerate(_VALIDATION_COLUMNS, start=1):
        cell = ws.cell(row=1, column=col, value=label)
        cell.fill = header_fill
        cell.font = header_font

    for row_idx, item in enumerate(validation.get("results", []), start=2):
        for col_idx, (key, _) in enumerate(_VALIDATION_COLUMNS, start=1):
            value = item.get(key)
            if key == "pass":
                value = "YES" if value else "NO"
            ws.cell(row=row_idx, column=col_idx, value="" if value is None else value)

    ws.freeze_panes = "A2"
    for col_idx in range(1, len(_VALIDATION_COLUMNS) + 1):
        ws.column_dimensions[get_column_letter(col_idx)].width = 18

    summary = validation.get("summary", {})
    info = wb.create_sheet("Summary")
    rows = [
        ("Rules in scope", summary.get("rules_in_scope", summary.get("rules_in_library", ""))),
        ("Rule source", summary.get("rule_source", "")),
        ("Evaluated", summary.get("evaluated", "")),
        ("Passed", summary.get("passed", "")),
        ("Breached", summary.get("breached", "")),
        ("Skipped", summary.get("skipped", "")),
        ("All pass", "YES" if summary.get("all_pass") else "NO"),
    ]
    for row, (label, value) in enumerate(rows, start=1):
        info.cell(row=row, column=1, value=label).font = Font(bold=True)
        info.cell(row=row, column=2, value=value)
    return wb


def validation_to_excel_bytes(validation: dict[str, Any]) -> bytes:
    wb = validation_to_workbook(validation)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
