# Architecture

Homebrief is a **deterministic** compliance engine: PDF guidelines and holdings CSV go in; structured rules and PASS/FAIL outcomes come out. No LLM is used at any stage.

---

## High-level diagram

```text
Guideline PDF                          Holdings CSV
      │                                      │
      ▼                                      ▼
 PDF Extractor                        Holdings Loader
 (pdf_reader, pdf_tables)             (holdings_loader)
      │                                      │
      ▼                                      │
 Rule Parsers ──────────────────────────────┤
 (tabular, IPS, prose, OCR)                 │
      │                                      │
      ▼                                      ▼
 Normalizer / Classifier              Asset-Class Ontology
 (dedupe, gap analysis)               (exact → alias → category)
      │                                      │
      ▼                                      │
 Rule Library ◄── human approve ─────────────┤
 (approved_rules.json)                       │
      │                                      │
      ▼                                      ▼
 Knowledge Graph                    Compliance Engine
 (knowledge_graph.json)             (holdings_evaluator)
      │                                      │
      └──────────────┬───────────────────────┘
                     ▼
            Result Generator
         (validation JSON, Excel)
                     │
                     ▼
         Dashboard / CLI / Export
```

### Mermaid view

```mermaid
flowchart TB
    PDF[Guideline PDF]
    CSV[Holdings CSV]
    PE[PDF Extractor]
    RL[Holdings Loader]
    RP[Rule Parsers]
    NORM[Normalizer + Classifier]
    LIB[Rule Library]
    KG[Knowledge Graph]
    ONT[Asset-Class Ontology]
    ENG[Compliance Engine]
    OUT[Results + Export]
    UI[Web Dashboard / CLI]

    PDF --> PE --> RP --> NORM --> LIB
    LIB --> KG
    CSV --> RL --> ONT --> ENG
    LIB --> ENG
    ENG --> OUT --> UI
    KG -.-> UI
```

---

## Components

### PDF Extractor

**Location:** `src/extraction/ingestion/`

| Module | Role |
|--------|------|
| `pdf_reader.py` | Extracts text per page from PDF |
| `pdf_tables.py` | Table extraction via `pdfplumber`; OCR fallback for image tables |
| `section_detector.py` | Filters pages to compliance-relevant sections |

Reads guideline PDFs and produces `(page_number, text)` tuples for downstream parsers.

---

### Rule Parsers

**Location:** `src/extraction/parsers/`

| Parser | Use case |
|--------|----------|
| `table_rule_extractor.py` | Allocation bands from PDF tables (Meridian sample) |
| `unjspf_ips_parser.py` | UNJSPF IPS SAA bands, OCR tables |
| `tabular_parser.py` | Generic tabular limits |
| `prose_parser.py` | Regex patterns from `pattern_registry.json` |
| `pbgc_ips_parser.py` | PBGC IPS specialized patterns |

**Orchestration:** `src/extraction/engine.py` — table-first extraction, then specialized parsers, then deduplication and quality filter.

---

### Normalizer & Classifier

**Location:** `src/extraction/analysis/`, `src/extraction/classification/`

| Module | Role |
|--------|------|
| `normalizer.py` | Deduplicate rules by name/limit fingerprint |
| `quality_filter.py` | Drop low-quality or duplicate candidates |
| `gap_analysis.py` | Summarize evaluable vs non-evaluable rules |
| `classifier.py` | Match rules to `rule_library.json` ontology |

Output: candidate rules tagged with `evaluation_status` and `library_match`.

---

### Rule Library

**Location:** `src/extraction/library/rule_library.py`, `data/knowledge/`

| File | Contents |
|------|----------|
| `rule_library.json` | Rule-type definitions, keywords, required fields |
| `approved_rules.json` | Human-validated rules ready for evaluation |
| `pattern_registry.json` | Regex patterns for prose extraction |

Rules enter the library via web **Library** page (`POST /api/library/approve`) or CLI `run.py approve`.

---

### Knowledge Graph

**Location:** `data/knowledge/knowledge_graph.json`, synced in `rule_library.py`

Stores relationships:

```text
approved_rule ──instance_of──► rule_type
rule_type ──requires──► required_field
```

The dashboard renders a **trace path** per rule:

```text
Rule → Asset Class → Position → Source Page
```

Graph is updated when rules are approved — not rebuilt on every evaluation.

---

### Asset-Class Ontology

**Location:** `src/extraction/evaluation/asset_class_ontology.py`

Maps holdings `asset_class` labels to canonical categories used by rules.

**Match priority (highest wins):**

1. `exact_match` — label matches rule asset class exactly
2. `alias_match` — known synonym
3. `category_match` — parent category
4. `parent_match` — broader bucket

When an exact match exists, sibling classes are **not** expanded into the calculation (prevents HY rule from absorbing all fixed income).

---

### Compliance Engine

**Location:** `src/extraction/evaluation/holdings_evaluator.py`

Evaluates holdings against rules. Supported evaluation types:

| Type | Example |
|------|---------|
| Allocation limit | High Yield ≤ 15% |
| Issuer concentration | Single issuer ≤ 8% |
| GRE concentration | Government-related entity ≤ 12% |
| Aggregate Non-IG | HY + Structured Credit + fallen angels |
| Modified duration | Σ(MV × duration) / NAV |
| Portfolio DV01 | Σ(MV × duration × 0.0001) |
| Liquid assets minimum | SGS + MAS Bills + Cash |
| Cash & CCE floor | Cash bucket only (excludes MAS Bills by default) |
| Target allocation drift | WARNING when near band edge |

Returns per-rule: `status`, `computed_value`, `contributing_positions`, `mapping`, source citation.

---

### Firm Configuration

**Location:** `src/extraction/evaluation/firm_config.py`, `configs/`

Externalizes firm-specific conventions without code changes:

| Setting | Firm A | Firm B |
|---------|--------|--------|
| Output format | `9.0%` | `900 bps` |
| Non-IG fallen angels | excluded | included |
| GRE aggregation | per issuer | per `parent_issuer` |
| Cash vs liquid split | config-driven | config-driven |

---

### Result Generator & Export

**Location:** `src/extraction/export/excel_export.py`, `src/web/app.py`

| Output | Format |
|--------|--------|
| Rules extraction | `rules.json`, Excel |
| Compliance validation | `validation.json`, Excel |
| Audit report | HTML (printable to PDF) |
| Holdings summary | Excel |

Session outputs stored under `output/extractions/{session_id}/`.

---

### Web Dashboard

**Location:** `src/web/`

| Route | Purpose |
|-------|---------|
| `/` | Upload + extract + evaluate |
| `/library` | Browse approved rules, import PDF/JSON, approve |
| `/api/extract` | Extraction API |
| `/api/library/rules` | Approved rules list |

Frontend (`app.js`): compliance table, summary cards, **Why?** scorecard, Explain Breach, audit export.

---

### CLI

**Location:** `run.py`, `web.py`

```bash
python3 run.py extract <pdf>
python3 run.py evaluate --holdings <csv> --firm A|B
python3 run.py library stats|list
python3 web.py   # starts FastAPI on :8000
```

---

## Data directories

```text
data/uploads/          # Per-session uploaded files
data/knowledge/        # Rule library, approved rules, graph, patterns
output/extractions/    # rules.json, validation.json per session
configs/               # firm_a.yaml, firm_b.yaml
sample_docs/           # Demo PDF + CSV
```

---

## Design constraints

| Constraint | Implementation |
|------------|----------------|
| Deterministic | Regex, tables, ontology — no LLM |
| Traceable | Every result links to positions + PDF page |
| Configurable | Firm YAML drives aggregation and formatting |
| Extensible | New rules via library approve, not parser forks |
