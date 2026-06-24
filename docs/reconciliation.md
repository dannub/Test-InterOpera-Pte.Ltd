# Reconciliation — Sample Holdings vs Expected Results

This table documents that Homebrief produces results consistent with the Meridian sample answer key, using:

- **Holdings:** `sample_docs/sample_holdings.csv`
- **Guideline:** `sample_docs/sample_fund_guidelines.pdf`
- **Rules:** `library_file` → approved rules for that document

Regenerate with:

```bash
python3 run.py evaluate --holdings sample_docs/sample_holdings.csv \
  --firm A -g sample_docs/sample_fund_guidelines.pdf -o output/reconciliation_firm_a.json

python3 run.py evaluate --holdings sample_docs/sample_holdings.csv \
  --firm B -g sample_docs/sample_fund_guidelines.pdf -o output/reconciliation_firm_b.json
```

---

## Firm A (`configs/firm_a.yaml`)

| Figure / Rule | Expected | Actual | Status |
|---------------|----------|--------|--------|
| High Yield Bonds | 9% (≤ 15%) | 9.0% | PASS |
| Singapore Government Securities | 35% (20–60%) | 35.0% | PASS |
| MAS Bills | 8% (≤ 15%) | 8.0% | PASS |
| Structured Credit | 6% (≤ 10%) | 6.0% | PASS |
| Aggregate Non-IG | 15% (≤ 20%) | 15.0% | PASS |
| GRE issuer concentration | 7% (≤ 12%) | 7.0% | PASS |
| Single issuer concentration | 8% (at limit) | 8.0% | WARNING |
| Modified Duration | 3.88 years (2.0–6.5) | 3.88 years | PASS |
| Portfolio DV01 | SGD 38,790/bp (≤ 85,000) | SGD 38,790 / bp | PASS |
| Liquid assets (normal) | ≥ 25% | 47.0% | PASS |
| Liquid assets (stress) | ≥ 35% | 47.0% | PASS |
| Cash & Cash Equivalents | ≥ 5% min | 4.0% | **FAIL** |

### Notes — Firm A

- **Cash FAIL** is correct: only the cash bucket is counted (MAS Bills excluded per config).
- **Non-IG 15%** = HY (9%) + Structured Credit (6%); fallen angels excluded.
- **Modified duration** uses NAV-weighted denominator: Σ(MV × duration) / total NAV.
- **DV01** computed from holdings `modified_duration` × `market_value_sgd`.

---

## Firm B (`configs/firm_b.yaml`)

Output formatted in **basis points** (bps). Same underlying numerics, different display.

| Figure / Rule | Expected | Actual | Status |
|---------------|----------|--------|--------|
| High Yield Bonds | 900 bps (≤ 1500 bps) | 900 bps | PASS |
| Aggregate Non-IG | 2100 bps (≤ 2000 bps) | 2100 bps | **FAIL** |
| GRE issuer concentration | 1300 bps (≤ 1200 bps) | 1300 bps | **FAIL** |
| Single issuer concentration | 800 bps (at limit) | 800 bps | WARNING |
| Modified Duration | 3.88 years | 3.88 years | PASS |
| Portfolio DV01 | SGD 38,790/bp | SGD 38,790 / bp | PASS |
| Liquid assets (normal) | ≥ 25% | 4700 bps (47%) | PASS |
| Cash & Cash Equivalents | ≥ 5% min | 400 bps (4%) | **FAIL** |

### Notes — Firm B

- **Non-IG 21% FAIL** = HY (9%) + Structured Credit (6%) + Fallen Angel COR-05 (6%).
- **GRE 13% FAIL** — aggregation uses `parent_issuer` (Firm B convention).
- **Cash 4% FAIL** — same cash-bucket logic as Firm A.

---

## Non-evaluable rules (expected SKIP / INFO)

| Rule | Status | Reason |
|------|--------|--------|
| Tracking error | SKIP | Requires benchmark returns |
| Value-at-Risk | SKIP | Requires portfolio VaR input |
| Expected Shortfall | SKIP | Requires ES model data |
| Daily NAV Report | INFO | Reporting requirement, not holdings limit |

---

## Traceability spot-check

For **Aggregate Non-IG (Firm B FAIL)**, `validation.json` includes:

```text
Contributors:
  HY-01  5%
  HY-02  4%
  SC-01  6%
  COR-05 6%  (fallen angel — downgraded_from: BBB-)
Total: 21%  →  Exceeded limit by 1%
```

Source citation: guideline PDF page with non-IG limit definition.

---

## Last verified

Run date: 2026-06-20  
Engine: deterministic (`holdings_evaluator.py` + `asset_class_ontology.py`)  
No LLM used in extraction or evaluation.
