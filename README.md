# Homebrief — Compliance Rule Extraction & Holdings Check

A deterministic engine that:

1. **Extracts rules** from investment guideline PDFs (regex, tables, rule library — no LLM)
2. **Evaluates holdings** CSV against those rules (PASS / FAIL / WARNING / SKIP)
3. **Provides an audit trail** — every result traces back to positions, asset-class mapping, and source pages

---

## Quick start

```bash
pip install -r requirements.txt
python3 web.py
```

Open **http://localhost:8000**

### Demo with sample data

1. Upload **guideline**: `sample_docs/sample_fund_guidelines.pdf`
2. Upload **holdings**: `sample_docs/sample_holdings.csv`
3. Rule source: **Library — by document** → select `sample_fund_guidelines.pdf`
4. Click **Extract & Check**

The dashboard shows compliance per rule. Click **Why?** for position breakdown, source page, and knowledge graph path.

---

## Workflow

```text
PDF guideline
    ↓  (parsers: tabular, IPS, prose, OCR tables)
Candidate rules + gap analysis
    ↓  (human approve → rule library)
Approved rules
    +
Holdings CSV
    ↓  (ontology mapping + firm config)
Compliance results (PASS / FAIL / WARNING / INFO / SKIP)
```

---

## CLI

### Extract rules from PDF

```bash
python3 run.py extract sample_docs/sample_fund_guidelines.pdf
python3 run.py extract UNJSPF-IPS-2023.pdf -o output/rules.json
python3 run.py extract guideline.pdf --scope all   # include reporting / operational rules
```

### Evaluate holdings (Firm A / Firm B)

```bash
# Firm A — percent output, GRE per issuer, Non-IG without fallen angels
python3 run.py evaluate \
  --holdings sample_docs/sample_holdings.csv \
  --guideline sample_docs/sample_fund_guidelines.pdf \
  --firm A

# Firm B — basis points, GRE parent aggregation, Non-IG includes fallen angels
python3 run.py evaluate \
  --holdings sample_docs/sample_holdings.csv \
  --config configs/firm_b.yaml \
  -g sample_docs/sample_fund_guidelines.pdf

# Save JSON / Excel output
python3 run.py evaluate --holdings sample_docs/sample_holdings.csv --firm A \
  -g sample_docs/sample_fund_guidelines.pdf -o output/validation.json
```

### Rule library

```bash
python3 run.py library stats
python3 run.py library list
python3 run.py approve rules.json --index 0 --document my_guideline.pdf
```

---

## Holdings CSV format

Required columns:

| Column | Example |
|--------|---------|
| `instrument_id` | SGS-01 |
| `instrument_name` | SGS 2.5% 2030 |
| `asset_class` | Singapore Government Securities |
| `market_value_sgd` | 20000000 |

Optional columns (for extended evaluation):

| Column | Used for |
|--------|----------|
| `modified_duration` | Modified duration, Portfolio DV01 |
| `issuer_name`, `issuer_type`, `parent_issuer` | Issuer / GRE concentration |
| `credit_rating`, `downgraded_from` | Non-IG / fallen angels (Firm B) |

---

## Firm config (no engine code changes)

Firm A vs Firm B differences are driven by YAML in `configs/`:

| Setting | Firm A | Firm B |
|---------|--------|--------|
| Output format | `9.0%` | `900 bps` |
| Non-IG fallen angels | excluded | included |
| GRE aggregation | per issuer | per parent |
| Cash allocation | cash bucket only (4%) | same |
| Liquid assets | SGS + MAS Bills + Cash | same |

```yaml
# configs/firm_a.yaml
aggregate_non_ig:
  include_fallen_angels: false
issuer_concentration:
  gre_aggregation: issuer
liquidity:
  cash_and_cash_equivalents:
    include_mas_bills: false
```

---

## What gets evaluated?

| Rule type | Example | Holdings data required |
|-----------|---------|----------------------|
| Allocation limit | High Yield ≤ 15% | `asset_class`, `market_value_sgd` |
| Issuer concentration | GRE ≤ 12% | `issuer_name`, `parent_issuer` |
| Aggregate Non-IG | max 20% | rating + asset class |
| Modified duration | 2.0–6.5 years | `modified_duration` |
| Portfolio DV01 | max SGD 85,000/bp | `modified_duration` × `market_value_sgd` |
| Liquid assets minimum | SGS + MAS + Cash ≥ 25% | asset class buckets |
| Tracking error / VaR | — | **SKIP** (needs external data) |
| Reporting (Daily NAV) | — | **INFO** (not a holdings limit) |

Asset-class mapping uses an ontology with priority: **exact → alias → category → parent**. When an exact match exists, sibling classes are not expanded into the calculation.

---

## Web UI

| Page | Purpose |
|------|---------|
| `/` | Upload guideline + holdings, run extract & compliance check |
| `/library` | Import PDF/JSON, approve rules into the knowledge base |

Compliance dashboard features:

- **Matched holdings** per rule (e.g. HY-01 5%, HY-02 4%)
- **Why?** — calculation breakdown, source page, paragraph citation, graph path
- **Download JSON / Excel** — full audit trail in files, not on screen

---

## Project structure

```text
src/extraction/
  engine.py              # extraction pipeline
  parsers/               # tabular, UNJSPF IPS, prose, etc.
  evaluation/            # holdings evaluator, ontology, firm config
  ingestion/             # PDF tables, holdings CSV
  library/               # rule library loader
src/web/                 # FastAPI + dashboard
configs/                 # firm_a.yaml, firm_b.yaml
data/knowledge/          # rule_library, approved_rules, patterns
sample_docs/             # sample PDF + CSV for demo
```

---

## Knowledge base

| File | Contents |
|------|----------|
| `data/knowledge/rule_library.json` | Rule-type ontology, keywords, examples |
| `data/knowledge/approved_rules.json` | Human-validated rules |
| `data/knowledge/pattern_registry.json` | Regex patterns for prose parser |
| `data/knowledge/knowledge_graph.json` | Rule ↔ field relationships |

Add new knowledge via the web **Library** page or `python3 run.py approve` — without changing parser code.

---

## Output & provenance

Every extracted rule includes:

- `source_page`, `source_paragraph` — citation from the PDF
- `parser_id`, `pattern_id` — which parser captured it
- `evaluation_status` — EVALUATABLE / PARTIAL / DESCRIPTIVE_ONLY

Every compliance result includes:

- `contributing_positions` — which positions were counted
- `mapping` — ontology tier (`exact_match`, etc.)
- `duration_breakdown` / `dv01_breakdown` — transparent formulas for audit

---

## Technical notes

- **OCR**: image-based tables in PDFs (e.g. UNJSPF SAA) use `pdfplumber` + `pytesseract` when Tesseract is installed.
- **No LLM** — all extraction and evaluation is deterministic.
- **Optional**: `.env` file for environment configuration (see `src/env_loader.py`).
