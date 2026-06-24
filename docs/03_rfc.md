# RFC — Design Decisions

**Status:** Accepted  
**Project:** Homebrief — Deterministic Compliance Rule Extraction & Holdings Evaluation

---

## Problem

Investment compliance checks are often performed manually:

- Rules live in **PDF guideline documents**, not structured databases.
- Analysts must **map holdings labels** to policy asset classes by hand.
- **Traceability is weak** — it is hard to show *why* a breach occurred or which PDF paragraph authorized the limit.
- Different firms use **different conventions** (basis points vs percent, GRE parent vs issuer, fallen-angel treatment).
- Rules requiring **external data** (benchmark, VaR model) cannot be checked from holdings alone.

---

## Proposed Solution

```text
PDF → Rule Extraction → Rule Library → Knowledge Graph
                                              ↓
Holdings CSV → Ontology Mapping → Compliance Engine → JSON / Excel / Dashboard
```

A single pipeline that:

1. Extracts structured rules from guidelines deterministically.
2. Accumulates human-validated rules in a reusable library.
3. Evaluates holdings with full position-level audit trails.
4. Externalizes firm-specific behavior to YAML configuration.

---

## Design Decisions

### 1. Why no LLM?

**Decision:** Use regex, table parsers, and a rule library — no large language model.

**Rationale:**

- Compliance requires **reproducible** results; LLM outputs vary run-to-run.
- Auditors need **parser_id**, **pattern_id**, and **source_page** — not probabilistic paraphrases.
- Assignment scope favors **demonstrable engineering**, not API dependency.

**Trade-off:** Novel document layouts may need new parsers or patterns; coverage grows via library accumulation, not model fine-tuning.

---

### 2. Why a Knowledge Graph?

**Decision:** Maintain `knowledge_graph.json` linking approved rules → rule types → required fields.

**Rationale:**

Enables traceability from:

```text
Compliance result → Rule → Asset class → Position → Source PDF page
```

The dashboard **Why?** modal and audit export surface this path. Graph nodes are appended on rule approval (`_sync_knowledge_graph` in `rule_library.py`), preserving provenance as the library grows.

**Trade-off:** Graph is lightweight (JSON nodes/edges), not a graph database. Sufficient for assignment scale; Neo4j not required.

---

### 3. Why JSON (and Excel) output?

**Decision:** Primary machine-readable output is `validation.json`; Excel for analyst review.

**Rationale:**

- **Machine-readable** — supports integration, regression tests, reconciliation tables.
- **Audit-friendly** — `contributing_positions`, `mapping`, `source_paragraph` preserved in full.
- **Human-friendly** — Excel export for compliance officers who work in spreadsheets.

Audit HTML report added for printable executive summary (breaches, warnings, evidence).

---

### 4. Why Firm A / Firm B configuration?

**Decision:** Firm-specific behavior lives in `configs/firm_a.yaml` and `configs/firm_b.yaml`.

**Rationale:**

Different firms may use different conventions:

| Behavior | Firm A | Firm B |
|----------|--------|--------|
| Percent display | `9.0%` | `900 bps` |
| Non-IG fallen angels | excluded | included (COR-05) |
| GRE concentration | per issuer (7% PASS) | per parent (13% FAIL) |

**No source-code changes** are required to switch firms — only config load via `--firm A|B` or YAML path.

---

### 5. Why asset-class ontology with exact-match priority?

**Decision:** `asset_class_ontology.py` resolves holdings labels with tiered matching; **exact match excludes siblings**.

**Rationale:**

Without this, a "High Yield Bonds ≤ 15%" rule incorrectly aggregated ~96% of fixed income. Exact-match exclusivity ensures only HY positions (9%) are counted.

**Trade-off:** Holdings labels must be reasonably aligned with guideline terminology; aliases in ontology reduce friction.

---

### 6. Why separate Cash vs Liquid Assets?

**Decision:** Cash & CCE and Liquid Assets are distinct evaluation paths driven by `firm_config.liquidity`.

**Rationale:**

Sample guideline defines:

- **Cash & CCE** — minimum 5% floor (cash bucket only → 4% FAIL).
- **Liquid assets** — SGS + MAS Bills + Cash ≥ 25% (47% PASS).

MAS Bills must not be double-counted in cash when `include_mas_bills: false`.

---

### 7. Why table-first extraction?

**Decision:** `engine.py` runs `parse_table_rules_from_document` before prose parsers.

**Rationale:**

Meridian and IPS documents encode allocation bands in tables. Table extraction yields higher precision than prose regex alone. OCR fallback (`pdf_tables.py`) handles image-based SAA tables (UNJSPF).

---

### 8. Why human approval into library?

**Decision:** Extracted rules are **candidates**; production evaluation uses `approved_rules.json`.

**Rationale:**

- Mirrors real compliance workflow: **human validates** extracted limits before trusting them.
- Supports **knowledge accumulation** — approve once, evaluate many portfolios.
- Web Library page and `run.py approve` provide the validation gate.

---

## Limitations

| Limitation | Behavior |
|------------|----------|
| External benchmark data | Tracking error rules → `SKIP` |
| Portfolio VaR / ES | Requires risk system inputs → `SKIP` |
| Subjective policy language | No numeric limit → `DESCRIPTIVE_ONLY` / `INFO` |
| Novel PDF layouts | May need new parser or manual JSON import |
| OCR quality | Depends on Tesseract installation and scan quality |
| Single currency | Holdings assumed SGD (`market_value_sgd`) |

Rules that cannot be evaluated are **explicitly skipped** with a reason string — never silently passed.

---

## Alternatives considered

| Alternative | Why not chosen |
|-------------|----------------|
| LLM extraction | Non-deterministic; weak audit trail |
| Hard-coded firm logic in evaluator | Violates config externalization requirement |
| Evaluate directly from PDF each run | Slow; no library reuse; no human validation gate |
| Full graph DB (Neo4j) | Over-engineered for assignment scope |
| Expand all fixed income for HY rules | Incorrect numerics; rejected after testing |

---

## Success criteria

| Criterion | How verified |
|-----------|--------------|
| Reproducible extraction | Same PDF → same rule count and limits |
| Correct HY allocation | 9% not 96% (exact-match ontology) |
| Cash vs liquid split | Cash 4% FAIL; Liquid 47% PASS |
| Firm B Non-IG | 21% FAIL with fallen angel contributor |
| Traceability | Why? modal shows positions + source page |
| Config switch | Firm A/B without code change |

See `docs/reconciliation.md` for figure-by-figure comparison against expected results.

---

## Future work (out of current scope)

- Structured audit event log (append-only `audit.jsonl` per session)
- PDF audit report generation server-side
- Additional guideline templates (beyond Meridian / UNJSPF)
- Multi-currency NAV normalization
