# System Flow & Audit Events

This document describes the end-to-end flow of Homebrief and the audit events that support traceability and reproducibility.

---

## System Flow

### End-to-end pipeline

```text
1. User uploads Guideline PDF (optional if using approved library)
2. System extracts text and tables from PDF
3. Parsers produce candidate rules
4. Rules are normalized, classified, and deduplicated
5. Human approves candidates → Rule Library (approved_rules.json)
6. Knowledge Graph is updated (rule ↔ fields ↔ source)
7. User uploads Holdings CSV
8. Compliance Engine maps asset classes and evaluates rules
9. Results are generated (PASS / FAIL / WARNING / SKIP / INFO)
10. Reports are exported (JSON, Excel, Audit HTML)
```

### Detailed flow (web UI)

| Step | Action | Output artifact |
|------|--------|-----------------|
| 1 | Upload guideline PDF to `/` or `/library` | `data/uploads/{session_id}/` |
| 2 | `extract_rules()` runs parsers | `output/extractions/{session_id}/rules.json` |
| 3 | Gap analysis + evaluability tagging | `gap_analysis` in rules payload |
| 4 | User approves rules on Library page | `data/knowledge/approved_rules.json` |
| 5 | `_sync_knowledge_graph()` on approve | `data/knowledge/knowledge_graph.json` |
| 6 | Upload holdings CSV | Parsed positions + NAV summary |
| 7 | `evaluate_holdings()` | `validation.json` with per-rule outcomes |
| 8 | Dashboard renders compliance table | Why? modal, contributors, source pages |
| 9 | Download JSON / Excel / Audit Report | Client or server export |

### Rule source modes

| Mode | Guideline PDF | Rules used |
|------|---------------|------------|
| `extracted` | Required | Rules from uploaded PDF only |
| `library` | Not required | Full `approved_rules.json` |
| `library_file` | Not required | Approved rules filtered by `source_document` |

### CLI equivalent

```bash
# Extract only
python3 run.py extract sample_docs/sample_fund_guidelines.pdf

# Evaluate holdings against library rules (Firm A)
python3 run.py evaluate --holdings sample_docs/sample_holdings.csv \
  --firm A -g sample_docs/sample_fund_guidelines.pdf

# Approve rule into library
python3 run.py approve rules.json --index 0 --document my_guideline.pdf
```

---

## Audit Events

Audit events describe **what happened** in the pipeline. Each event should be attributable to a session, timestamp, and input file where applicable.

| Event | When it fires | Description | Typical artifact |
|-------|---------------|-------------|------------------|
| `PDF_UPLOADED` | User submits guideline PDF | Guideline document stored for extraction | `data/uploads/{session}/document.pdf` |
| `RULE_EXTRACTED` | `extract_rules()` completes | Candidate rules parsed from PDF | `rules.json`, `parser_id`, `source_page` per rule |
| `RULE_NORMALIZED` | Dedupe + quality filter | Duplicate/weak candidates removed | `rejected` list in extraction payload |
| `RULE_CLASSIFIED` | Library matcher runs | Rule type and evaluability assigned | `evaluation_status`, `library_match` |
| `RULE_APPROVED` | Human approves on Library page | Rule persisted to approved library | `approved_rules.json` entry |
| `GRAPH_UPDATED` | Rule approved or imported | Knowledge graph node/edge added | `knowledge_graph.json` |
| `HOLDINGS_UPLOADED` | User submits CSV | Positions loaded and NAV computed | `holdings.json` summary |
| `CONFIG_LOADED` | Firm A/B YAML applied | Reporting and aggregation conventions set | `configs/firm_a.yaml` or `firm_b.yaml` |
| `CONFIG_SWITCHED` | Different firm config selected | Non-IG, GRE, cash/liquid rules change behavior | Evaluator uses new `FirmConfig` |
| `EVALUATION_RUN` | `evaluate_holdings()` completes | Compliance check against rule set | `validation.json` |
| `REPORT_EXPORTED` | User downloads JSON/Excel/Audit | Machine-readable audit trail exported | `compliance_validation.xlsx`, audit HTML |

### Per-rule trace fields (evaluation audit)

Every evaluated rule in `validation.json` carries:

| Field | Purpose |
|-------|---------|
| `contributing_positions` | Which holdings were counted |
| `mapping` | Asset-class ontology match tier (`exact_match`, etc.) |
| `computed_value_raw` | Numeric actual before formatting |
| `minimum_value` / `maximum_value` / `target_value` | Parsed limits |
| `source_document` / `source_page` / `source_paragraph` | PDF citation |
| `duration_breakdown` / `dv01_breakdown` | Formula transparency |

### Per-rule trace fields (extraction audit)

Every extracted rule includes:

| Field | Purpose |
|-------|---------|
| `parser_id` | Which parser captured the rule |
| `pattern_id` | Regex or table pattern used |
| `source_page` | Page number in source PDF |
| `source_paragraph` | Verbatim excerpt |
| `evaluation_status` | `EVALUATABLE` / `PARTIAL` / `DESCRIPTIVE_ONLY` |

---

## Reproducibility checklist

To reproduce a compliance result:

1. Use the same **holdings CSV** (`sample_docs/sample_holdings.csv`).
2. Use the same **rule source** (`library_file` + `sample_fund_guidelines.pdf`).
3. Use the same **firm config** (`configs/firm_a.yaml` or `firm_b.yaml`).
4. Compare `validation.json` — all numeric results are deterministic (no LLM, no randomness).

---

## Out of scope (not audited as compliance outcomes)

| Item | Status | Reason |
|------|--------|--------|
| Daily NAV Report format | `INFO` | Reporting requirement, not a holdings limit |
| Tracking error / VaR / ES | `SKIP` | Requires external benchmark or risk system data |
| Subjective policy language | `DESCRIPTIVE_ONLY` | No numeric limit extractable |
