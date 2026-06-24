function $(id) {
  return document.getElementById(id);
}

/** Reliable file refs — input.files can clear while the label still shows a name. */
const selectedFiles = { document: null, holdings: null };

function assignInputFile(input, file) {
  if (!input) return;
  const dt = new DataTransfer();
  if (file) dt.items.add(file);
  input.files = dt.files;
}

function setSelectedFile(kind, file, input, nameEl) {
  selectedFiles[kind] = file || null;
  assignInputFile(input, file || null);
  if (nameEl) nameEl.textContent = file?.name || "";
}

function getSelectedFile(kind, input) {
  const stored = selectedFiles[kind];
  const fromInput = input?.files?.[0] || null;
  if (stored && fromInput && stored.name === fromInput.name && stored.size === fromInput.size) {
    return stored;
  }
  if (fromInput) {
    selectedFiles[kind] = fromInput;
    return fromInput;
  }
  return stored;
}

function hasSelectedFile(kind, input) {
  return Boolean(getSelectedFile(kind, input));
}

function setText(id, value) {
  const el = $(id);
  if (el) el.textContent = value ?? "";
}

function initDropZone(zoneId, inputId, nameId, onChange) {
  const zone = $(zoneId);
  const input = $(inputId);
  const nameEl = $(nameId);
  if (!zone || !input || !nameEl) return;

  zone.addEventListener("click", () => input.click());
  zone.addEventListener("dragover", (e) => {
    e.preventDefault();
    zone.classList.add("dragover");
  });
  zone.addEventListener("dragleave", () => zone.classList.remove("dragover"));
  zone.addEventListener("drop", (e) => {
    e.preventDefault();
    zone.classList.remove("dragover");
    const file = e.dataTransfer.files?.[0];
    if (!file) return;
    setSelectedFile(inputId === "document" ? "document" : "holdings", file, input, nameEl);
    if (onChange) onChange();
  });
  input.addEventListener("change", () => {
    const file = input.files?.[0] || null;
    setSelectedFile(inputId === "document" ? "document" : "holdings", file, input, nameEl);
    if (onChange) onChange();
  });
}

function showAlert(msg, type = "error") {
  const el = $(type === "warn" ? "warning" : "alert");
  if (!el) return;
  el.textContent = msg;
  el.classList.remove("hidden");
}

function hideAlerts() {
  $("alert")?.classList.add("hidden");
  $("warning")?.classList.add("hidden");
}

function formatNav(value) {
  return new Intl.NumberFormat("en-SG", {
    style: "currency",
    currency: "SGD",
    maximumFractionDigits: 0,
  }).format(value ?? 0);
}

function escapeHtml(text) {
  return String(text ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

function updateRuleSourceUI() {
  const fileInput = $("document");
  const holdingsInput = $("holdings");
  const ruleSource = $("rule-source");
  const extractedOpt = ruleSource?.querySelector('option[value="extracted"]');
  const documentFile = getSelectedFile("document", fileInput);
  const isCsvDoc = documentFile?.name.toLowerCase().endsWith(".csv");
  const hasHoldings = hasSelectedFile("holdings", holdingsInput) || isCsvDoc;
  const mode = ruleSource?.value || "extracted";

  $("rule-source-group")?.classList.remove("hidden");

  if (extractedOpt) {
    extractedOpt.disabled = isCsvDoc && !hasSelectedFile("document", fileInput);
    if (isCsvDoc && mode === "extracted") {
      ruleSource.value = "library";
    }
  }

  $("library-doc-group")?.classList.toggle("hidden", mode !== "library_file");
  $("guideline-group")?.classList.toggle("optional", mode === "library" || mode === "library_file");

  const hints = {
    extracted: "Upload guideline PDF + holdings CSV. Rules come from the PDF.",
    library: "Upload holdings CSV only. Rules from the full approved library.",
    library_file: "Upload holdings CSV + pick one library document. No guideline PDF needed.",
  };
  setText("rule-source-hint", hints[mode] || "");
}

function updateFormMode() {
  const fileInput = $("document");
  if (!fileInput) return;

  const documentFile = getSelectedFile("document", fileInput);
  const name = documentFile?.name || "";
  const isCsv = name.toLowerCase().endsWith(".csv");
  const hasHoldings = hasSelectedFile("holdings", $("holdings")) || isCsv;

  $("scope-group")?.classList.toggle("hidden", isCsv);
  $("holdings-group")?.classList.toggle("hidden", isCsv);

  if (isCsv) {
    setText("submit-btn", "Check Holdings");
  } else if (hasHoldings && ($("rule-source")?.value === "library" || $("rule-source")?.value === "library_file")) {
    setText("submit-btn", "Check Holdings");
  } else if (hasHoldings) {
    setText("submit-btn", "Extract & Check");
  } else {
    setText("submit-btn", "Extract Rules");
  }

  setText(
    "loading-text",
    isCsv ? "Checking holdings against selected rules…" : "Running deterministic parser…"
  );
  updateRuleSourceUI();
}

async function loadLibraryDocuments() {
  const select = $("library-document");
  if (!select) return;
  try {
    const res = await fetch("/api/library/documents");
    const data = await res.json();
    const docs = data.documents || [];
    select.innerHTML = '<option value="">— select approved document —</option>';
    for (const doc of docs) {
      const opt = document.createElement("option");
      opt.value = doc.document;
      opt.textContent = `${doc.document} (${doc.rule_count} rules)`;
      select.appendChild(opt);
    }
  } catch {
    /* library list optional on load failure */
  }
}

function renderHoldingsTable(summary) {
  const wrap = $("holdings-table-wrap");
  if (!wrap) return;

  const rows = summary?.by_asset_class || [];
  if (!rows.length) {
    wrap.classList.add("hidden");
    wrap.innerHTML = "";
    return;
  }

  const body = rows
    .map(
      (row) =>
        `<tr>
          <td>${escapeHtml(row.name)}</td>
          <td class="num">${formatNav(row.market_value_sgd)}</td>
          <td class="num">${row.weight_pct}%</td>
        </tr>`
    )
    .join("");

  wrap.innerHTML = `
    <h3>Allocation by asset class</h3>
    <table class="data-table">
      <thead>
        <tr><th>Asset Class</th><th>Market Value</th><th>Weight</th></tr>
      </thead>
      <tbody>${body}</tbody>
    </table>
  `;
  wrap.classList.remove("hidden");
}

function statusClass(status) {
  if (status === "FAIL" || status === "BREACH") return "status-breach";
  if (status === "WARNING" || status === "AT LIMIT") return "status-warn";
  if (status === "PASS" || status === "OK") return "status-ok";
  if (status === "SKIP" || status === "INFO") return "status-muted";
  return "";
}

/** Indexed rows for Why? modal — populated by renderValidationTable. */
let _traceRows = [];
let _lastValidation = null;
let _lastReportMeta = {};

function parseMetricRaw(row) {
  if (row?.computed_value_raw != null) return Number(row.computed_value_raw);
  const text = String(row?.computed_value || "");
  const m = text.match(/-?[\d.]+/);
  return m ? Number(m[0]) : null;
}

function formatPct(value, suffix = "%") {
  if (value == null || Number.isNaN(value)) return "—";
  const rounded = Math.round(value * 100) / 100;
  return `${rounded}${suffix}`;
}

function limitFieldLabel(row) {
  const min = row.minimum_value;
  const max = row.maximum_value;
  if (min != null && max != null) return "Band";
  if (min != null && row.status === "FAIL" && parseMetricRaw(row) < min) return "Min";
  if (max != null) return "Limit";
  if (row.target_value != null) return "Target";
  return "Limit";
}

function buildScorecardHtml(row) {
  const actual = parseMetricRaw(row);
  const min = row.minimum_value;
  const max = row.maximum_value;
  const target = row.target_value;
  const status = row.status || "—";
  let variance = "";
  if (target != null && actual != null) {
    const diff = Math.round((actual - target) * 100) / 100;
    variance = diff > 0 ? `+${diff}%` : `${diff}%`;
  } else if (row.drift_pct != null) {
    variance = `+${row.drift_pct}%`;
  }

  const srcDoc = row.source_document || "guideline document";
  const srcPage = row.source_page != null ? `page ${row.source_page}` : "—";

  return `
    <div class="scorecard">
      <div class="scorecard-title">Rule: ${escapeHtml(row.rule_name || row.metric || "—")}</div>
      <dl class="scorecard-grid">
        <dt>Actual</dt><dd>${escapeHtml(row.computed_value || (actual != null ? formatPct(actual) : "—"))}</dd>
        <dt>Min</dt><dd>${min != null ? escapeHtml(formatPct(min)) : "—"}</dd>
        <dt>Target</dt><dd>${target != null ? escapeHtml(formatPct(target)) : "—"}</dd>
        <dt>Max</dt><dd>${max != null ? escapeHtml(formatPct(max)) : "—"}</dd>
        <dt>Status</dt><dd><span class="pill ${statusClass(status)}">${escapeHtml(status)}</span></dd>
        ${variance ? `<dt>Variance from target</dt><dd class="${actual > (target ?? 0) ? "breach-text" : ""}">${escapeHtml(variance)}</dd>` : ""}
        <dt>Source</dt><dd>${escapeHtml(srcDoc)} ${escapeHtml(String(srcPage))}</dd>
      </dl>
    </div>
  `;
}

function groupContributorsByClass(positions) {
  const groups = new Map();
  for (const p of positions) {
    const key = p.asset_class || "Other";
    const prev = groups.get(key) || { asset_class: key, weight_pct: 0, positions: [] };
    prev.weight_pct = Math.round((prev.weight_pct + (p.weight_pct || 0)) * 100) / 100;
    prev.positions.push(p);
    groups.set(key, prev);
  }
  return [...groups.values()].sort((a, b) => (b.weight_pct || 0) - (a.weight_pct || 0));
}

function positionContributorTag(pos) {
  if (pos.downgraded_from) return "fallen angel";
  return "";
}

function buildExplainBreachHtml(row) {
  const status = row.status;
  if (status !== "FAIL" && status !== "WARNING") return "";

  const actual = parseMetricRaw(row);
  const min = row.minimum_value;
  const max = row.maximum_value;
  const limitLabel = limitFieldLabel(row);
  const limitVal =
    status === "FAIL" && min != null && actual != null && actual < min
      ? min
      : max != null
        ? max
        : min;

  const positions = row.contributing_positions || [];
  const groups = groupContributorsByClass(positions);
  const reasonLines = [];

  if (groups.length) {
    for (let i = 0; i < groups.length; i += 1) {
      const g = groups[i];
      const label = g.asset_class;
      const wt = g.weight_pct != null ? formatPct(g.weight_pct) : "—";
      if (i > 0) reasonLines.push("+");
      reasonLines.push(`${label} (${wt})`);
    }
    if (actual != null) {
      reasonLines.push(`= ${formatPct(actual)}`);
    }
  } else if (row.reason) {
    reasonLines.push(row.reason);
  }

  let excess = "";
  if (actual != null && limitVal != null) {
    if (actual > limitVal) {
      excess = `Exceeded limit by ${formatPct(Math.round((actual - limitVal) * 100) / 100)}`;
    } else if (actual < limitVal && min != null && actual < min) {
      excess = `Below minimum by ${formatPct(Math.round((limitVal - actual) * 100) / 100)}`;
    } else if (row.drift_pct != null) {
      excess = `Drift from target: +${row.drift_pct}%`;
    }
  }

  return `
    <div class="explain-breach ${status === "WARNING" ? "explain-warn" : ""}">
      <h4>${status === "FAIL" ? "❌ Explain breach" : "⚠ Explain warning"}</h4>
      <div class="explain-lines">
        <div><strong>${escapeHtml(limitLabel)}:</strong> ${limitVal != null ? escapeHtml(formatPct(limitVal)) : escapeHtml(row.limit_display || "—")}</div>
        <div><strong>Actual:</strong> ${actual != null ? escapeHtml(formatPct(actual)) : escapeHtml(row.computed_value || "—")}</div>
        ${reasonLines.length ? `<div class="explain-reason"><strong>Reason:</strong><pre class="explain-pre">${escapeHtml(reasonLines.join("\n"))}</pre></div>` : ""}
        ${excess ? `<div class="explain-excess">${escapeHtml(excess)}</div>` : ""}
      </div>
    </div>
  `;
}

function buildContributorsHtml(row) {
  const positions = row.contributing_positions || [];
  if (!positions.length) return "";

  const isBreach = row.status === "FAIL" || row.status === "WARNING";
  const sorted = [...positions].sort((a, b) => (b.weight_pct || 0) - (a.weight_pct || 0));
  const actual = parseMetricRaw(row);

  const items = sorted
    .map((p) => {
      const id = p.instrument_id || p.instrument_name || "position";
      const wt = p.weight_pct != null ? formatPct(p.weight_pct) : "—";
      const tag = positionContributorTag(p);
      const marker = isBreach ? "🔴" : "○";
      const tagHtml = tag ? ` <span class="contributor-tag">${escapeHtml(tag)}</span>` : "";
      return `<li class="contributor-item ${isBreach ? "contributor-breach" : ""}">${marker} ${escapeHtml(id)} ${escapeHtml(wt)}${tagHtml}</li>`;
    })
    .join("");

  const headline = actual != null ? `${row.metric || row.rule_name || "Exposure"} = ${formatPct(actual)}` : row.rule_name;

  return `
    <div class="trace-section">
      <h4>Contributors</h4>
      <p class="contributor-headline">${escapeHtml(headline)}</p>
      <ul class="contributor-list">${items}</ul>
    </div>
  `;
}

function buildVisualGraphHtml(row) {
  const ruleName = row.rule_name || row.metric || "Rule";
  const positions = row.contributing_positions || [];
  const matched = row.mapping?.matched_holdings_classes || [];
  const srcDoc = row.source_document || "Source document";
  const srcPage = row.source_page != null ? `page ${row.source_page}` : "—";

  let assetNodes = matched.length
    ? matched.map((c) => `<div class="graph-node graph-asset">${escapeHtml(c)}</div>`).join('<div class="graph-edge"></div>')
    : "";

  let positionNodes = "";
  if (positions.length) {
    const top = positions.slice(0, 4);
    positionNodes = top
      .map((p) => `<div class="graph-node graph-position">${escapeHtml(formatPositionLabel(p))}</div>`)
      .join('<div class="graph-edge"></div>');
    if (positions.length > 4) {
      positionNodes += `<div class="graph-edge"></div><div class="graph-node graph-muted">+${positions.length - 4} more positions</div>`;
    }
  }

  const parts = [
    `<div class="graph-node graph-rule">${escapeHtml(ruleName)}</div>`,
    assetNodes ? '<div class="graph-edge"></div>' + assetNodes : "",
    positionNodes ? '<div class="graph-edge"></div>' + positionNodes : "",
    '<div class="graph-edge"></div>',
    `<div class="graph-node graph-source">${escapeHtml(srcDoc)}<br><span class="graph-muted">${escapeHtml(srcPage)}</span></div>`,
  ].filter(Boolean);

  return `
    <div class="trace-section">
      <h4>Knowledge graph path</h4>
      <div class="graph-flow">${parts.join("")}</div>
      <details class="graph-tree-details">
        <summary>Text tree</summary>
        <pre class="trace-tree">${escapeHtml(buildGraphTree(row))}</pre>
      </details>
    </div>
  `;
}

function computeDashboardInsights(validation) {
  const results = validation?.results || [];
  let largest = null;
  let largestVal = -Infinity;
  for (const r of results) {
    const v = parseMetricRaw(r);
    if (v == null || r.status === "SKIP") continue;
    if (v > largestVal) {
      largestVal = v;
      largest = r;
    }
  }

  const breaches = results.filter((r) => r.status === "FAIL");
  const warnings = results.filter((r) => r.status === "WARNING");
  let highestRisk = breaches[0];
  if (!highestRisk && warnings.length) {
    highestRisk = [...warnings].sort((a, b) => {
      const da = a.drift_pct ?? parseMetricRaw(a) ?? 0;
      const db = b.drift_pct ?? parseMetricRaw(b) ?? 0;
      return db - da;
    })[0];
  }

  const largestLabel = largest
    ? `${(largest.metric || largest.rule_name || "Rule").replace(/&amp;/g, "&")} ${formatPct(largestVal)}`
    : "—";
  const riskLabel = highestRisk
    ? (highestRisk.rule_name || highestRisk.metric || "—").replace(/&amp;/g, "&")
    : breaches.length || warnings.length
      ? "—"
      : "None";

  return { largestExposure: largestLabel, highestRisk: riskLabel };
}

function buildSummaryCardsHtml(validation, sourceLabel) {
  const summary = validation?.summary || {};
  const insights = computeDashboardInsights(validation);
  const evaluated = summary.evaluated ?? summary.rules_in_scope ?? 0;

  return `
    <div class="dashboard-cards">
      <div class="dash-card">
        <div class="dash-label">Rules Evaluated</div>
        <div class="dash-value">${evaluated}</div>
      </div>
      <div class="dash-card dash-pass">
        <div class="dash-label">PASS</div>
        <div class="dash-value">${summary.passed ?? 0}</div>
      </div>
      <div class="dash-card dash-warn">
        <div class="dash-label">WARNING</div>
        <div class="dash-value">${summary.warnings ?? 0}</div>
      </div>
      <div class="dash-card dash-fail">
        <div class="dash-label">FAIL</div>
        <div class="dash-value">${summary.breached ?? 0}</div>
      </div>
    </div>
    <div class="dash-insights">
      <span><strong>Largest Exposure:</strong> ${escapeHtml(insights.largestExposure)}</span>
      <span><strong>Highest Risk:</strong> ${escapeHtml(insights.highestRisk)}</span>
      <span class="muted">Source: ${escapeHtml(sourceLabel)}</span>
    </div>
  `;
}

function generateAuditReportHtml(validation, meta = {}) {
  const summary = validation?.summary || {};
  const results = validation?.results || [];
  const breaches = results.filter((r) => r.status === "FAIL");
  const warnings = results.filter((r) => r.status === "WARNING");
  const passed = results.filter((r) => r.status === "PASS");
  const insights = computeDashboardInsights(validation);
  const generated = new Date().toISOString();

  const rowHtml = (rows, kind) =>
    rows
      .map((r) => {
        const src = r.source_page != null ? `p.${r.source_page}` : "—";
        return `<tr>
          <td>${escapeHtml(r.rule_name || r.metric)}</td>
          <td>${escapeHtml(r.computed_value || "—")}</td>
          <td>${escapeHtml(r.limit_display || "—")}</td>
          <td>${escapeHtml(kind)}</td>
          <td>${escapeHtml(r.source_document || summary.source_document || "—")} ${escapeHtml(src)}</td>
        </tr>`;
      })
      .join("");

  return `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Compliance Audit Report</title>
<style>
  body { font-family: system-ui, sans-serif; margin: 2rem; color: #111; line-height: 1.5; }
  h1 { font-size: 1.4rem; margin-bottom: 0.25rem; }
  h2 { font-size: 1.05rem; margin-top: 1.5rem; border-bottom: 1px solid #ddd; padding-bottom: 0.25rem; }
  .meta { color: #555; font-size: 0.9rem; margin-bottom: 1.5rem; }
  .summary-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 1rem; margin: 1rem 0; }
  .card { border: 1px solid #ddd; border-radius: 6px; padding: 0.75rem; }
  .card strong { display: block; font-size: 1.25rem; }
  table { width: 100%; border-collapse: collapse; font-size: 0.85rem; margin-top: 0.5rem; }
  th, td { border: 1px solid #ddd; padding: 0.4rem 0.5rem; text-align: left; vertical-align: top; }
  th { background: #f5f5f5; }
  .fail { color: #b91c1c; }
  .warn { color: #b45309; }
  @media print { body { margin: 1rem; } }
</style>
</head>
<body>
  <h1>Compliance Audit Report</h1>
  <div class="meta">
    Generated: ${escapeHtml(generated)}<br>
    Document: ${escapeHtml(summary.source_document || meta.source_document || "—")}<br>
    Firm: ${escapeHtml(summary.firm_name || meta.firm_name || "default")}<br>
    Engine: deterministic rule evaluation (no LLM)
  </div>

  <h2>Executive Summary</h2>
  <div class="summary-grid">
    <div class="card">Evaluated<strong>${summary.evaluated ?? 0}</strong></div>
    <div class="card">PASS<strong>${summary.passed ?? 0}</strong></div>
    <div class="card">WARNING<strong>${summary.warnings ?? 0}</strong></div>
    <div class="card fail">FAIL<strong>${summary.breached ?? 0}</strong></div>
  </div>
  <p><strong>Largest exposure:</strong> ${escapeHtml(insights.largestExposure)}</p>
  <p><strong>Highest risk:</strong> ${escapeHtml(insights.highestRisk)}</p>
  <p><strong>Overall:</strong> ${summary.all_pass ? "All evaluated rules passed." : `${summary.breached ?? 0} breach(es), ${summary.warnings ?? 0} warning(s).`}</p>

  <h2 class="fail">Breaches (${breaches.length})</h2>
  <table>
    <thead><tr><th>Rule</th><th>Actual</th><th>Limit</th><th>Status</th><th>Evidence</th></tr></thead>
    <tbody>${rowHtml(breaches, "FAIL") || "<tr><td colspan='5'>None</td></tr>"}</tbody>
  </table>

  <h2 class="warn">Warnings (${warnings.length})</h2>
  <table>
    <thead><tr><th>Rule</th><th>Actual</th><th>Limit</th><th>Status</th><th>Evidence</th></tr></thead>
    <tbody>${rowHtml(warnings, "WARNING") || "<tr><td colspan='5'>None</td></tr>"}</tbody>
  </table>

  <h2>Evidence — All Evaluated Rules</h2>
  <table>
    <thead><tr><th>Rule</th><th>Actual</th><th>Limit</th><th>Status</th><th>Source Pages</th></tr></thead>
    <tbody>${rowHtml(results, "")}</tbody>
  </table>

  <h2>Passed (${passed.length})</h2>
  <table>
    <thead><tr><th>Rule</th><th>Actual</th><th>Limit</th><th>Status</th><th>Source</th></tr></thead>
    <tbody>${rowHtml(passed, "PASS") || "<tr><td colspan='5'>None</td></tr>"}</tbody>
  </table>
</body>
</html>`;
}

function downloadAuditReport() {
  if (!_lastValidation) return;
  const html = generateAuditReportHtml(_lastValidation, _lastReportMeta);
  const blob = new Blob([html], { type: "text/html;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "compliance_audit_report.html";
  a.click();
  URL.revokeObjectURL(url);
}

function showAuditButton(visible) {
  const btn = $("download-audit-btn");
  if (!btn) return;
  btn.classList.toggle("hidden", !visible);
}

function formatPositionLabel(pos) {
  const id = pos.instrument_id || pos.instrument_name || "position";
  const wt = pos.weight_pct != null ? `${pos.weight_pct}%` : "";
  return wt ? `${id} (${wt})` : id;
}

function renderMatchedHoldingsMini(row) {
  const positions = row.contributing_positions || [];
  const isBreach = row.status === "FAIL" || row.status === "WARNING";
  if (positions.length) {
    const items = positions
      .slice(0, 6)
      .map((p) => {
        const marker = isBreach ? "🔴 " : "";
        const tag = positionContributorTag(p);
        const tagHtml = tag ? ` <span class="contributor-tag">${escapeHtml(tag)}</span>` : "";
        return `<li class="${isBreach ? "contributor-breach" : ""}">${marker}${escapeHtml(formatPositionLabel(p))}${tagHtml}</li>`;
      })
      .join("");
    const more =
      positions.length > 6
        ? `<li class="tree-muted">+${positions.length - 6} more</li>`
        : "";
    return `<ul class="holdings-mini">${items}${more}</ul>`;
  }

  const matched = row.mapping?.matched_holdings_classes || [];
  if (matched.length) {
    return `<ul class="holdings-mini">${matched
      .map((c) => `<li>${escapeHtml(c)}</li>`)
      .join("")}</ul>`;
  }

  if (row.issuer) {
    return `<ul class="holdings-mini"><li>${escapeHtml(row.issuer)}</li></ul>`;
  }

  return `<span class="muted">—</span>`;
}

function buildDurationBlock(row) {
  const breakdown = row.duration_breakdown || [];
  const lines = ["Duration Calculation", ""];
  let total = 0;
  for (const item of breakdown) {
    const id = item.instrument_id || item.instrument_name || "position";
    const wt = item.weight_pct != null ? `${item.weight_pct}%` : "—";
    const dur = item.duration_years != null ? `${item.duration_years}` : "—";
    const contrib = item.duration_contribution_years ?? 0;
    total += contrib;
    lines.push(`${id}`);
    lines.push(`  weight = ${wt}`);
    lines.push(`  duration = ${dur} years`);
    lines.push(`  contribution = ${contrib.toFixed(4)} years`);
    lines.push("");
  }
  lines.push(`Portfolio Duration = ${row.computed_value || `${total.toFixed(2)} years`}`);
  if (row.calculation_method) {
    lines.push(`Method: ${row.calculation_method}`);
  }
  if (row.limit_display) {
    lines.push(`Limit = ${row.limit_display}`);
  }
  return lines.join("\n");
}

function buildDv01Block(row) {
  const breakdown = row.dv01_breakdown || [];
  const lines = ["DV01 Calculation", ""];
  let total = 0;
  for (const item of breakdown) {
    const id = item.instrument_id || item.instrument_name || "position";
    const mv = item.market_value_sgd != null ? `SGD ${Number(item.market_value_sgd).toLocaleString()}` : "—";
    const dur = item.duration_years != null ? `${item.duration_years}` : "—";
    const dv01 = item.dv01_sgd ?? 0;
    total += dv01;
    lines.push(`${id}`);
    lines.push(`  MV = ${mv}`);
    lines.push(`  duration = ${dur} years`);
    lines.push(`  DV01 = SGD ${Number(dv01).toLocaleString()}`);
    lines.push("");
  }
  lines.push(`Portfolio DV01 = ${row.computed_value || `SGD ${Math.round(total).toLocaleString()} / bp`}`);
  if (row.utilization_display) {
    lines.push(`Utilization = ${row.utilization_display}`);
  }
  if (row.calculation_method) {
    lines.push(`Method: ${row.calculation_method}`);
  }
  if (row.limit_display) {
    lines.push(`Limit = ${row.limit_display}`);
  }
  return lines.join("\n");
}

function buildComputedBlock(row) {
  if (row.dv01_breakdown?.length) {
    return buildDv01Block(row);
  }
  if (row.duration_breakdown?.length) {
    return buildDurationBlock(row);
  }
  const positions = row.contributing_positions || [];
  const lines = [];

  if (positions.length) {
    for (const p of positions) {
      const id = p.instrument_id || p.instrument_name || "position";
      const wt = p.weight_pct != null ? `${p.weight_pct}%` : "—";
      const ac = p.asset_class ? ` · ${p.asset_class}` : "";
      lines.push(`  ${id} = ${wt}${ac}`);
    }
    const raw = row.computed_value_raw ?? row.computed_value;
    if (raw != null) {
      lines.push("");
      lines.push(`Total = ${raw}${String(raw).includes("%") || String(raw).includes("years") ? "" : "%"}`);
    }
  } else if (row.computed_value) {
    lines.push(`  ${row.computed_value}`);
  } else if (row.reason) {
    lines.push(`  ${row.reason}`);
  }

  if (row.limit_display) {
    lines.push("");
    lines.push(`Limit = ${row.limit_display}`);
  }

  return lines.join("\n") || "No computed breakdown available.";
}

function buildGraphTree(row) {
  const ruleName = row.rule_name || row.metric || "Rule";
  const positions = row.contributing_positions || [];
  const mapping = row.mapping || {};
  const matched = mapping.matched_holdings_classes || [];
  const tier = mapping.selected_match_tier || mapping.overall_match_type;
  const lines = [`${ruleName}`];

  if (matched.length) {
    lines.push("│");
    for (let i = 0; i < matched.length; i += 1) {
      const cls = matched[i];
      const clsPositions = positions.filter((p) => p.asset_class === cls);
      const isLastClass = i === matched.length - 1;
      const branch = isLastClass ? "└──" : "├──";
      lines.push(`${branch} ${cls}${tier ? `  [${tier}]` : ""}`);
      for (let j = 0; j < clsPositions.length; j += 1) {
        const p = clsPositions[j];
        const isLastPos = j === clsPositions.length - 1;
        const prefix = isLastClass ? "    " : "│   ";
        const posBranch = isLastPos ? "└──" : "├──";
        lines.push(`${prefix}${posBranch} ${formatPositionLabel(p)}`);
      }
    }
  } else if (positions.length) {
    lines.push("│");
    for (let i = 0; i < positions.length; i += 1) {
      const p = positions[i];
      const isLast = i === positions.length - 1;
      lines.push(`${isLast ? "└──" : "├──"} ${formatPositionLabel(p)}`);
    }
  } else if (row.issuer) {
    lines.push(`│`);
    lines.push(`└── ${row.issuer} (issuer)`);
  }

  const srcDoc = row.source_document || "guideline document";
  const srcPage = row.source_page ? `page ${row.source_page}` : "page —";
  lines.push("│");
  lines.push(`└── Rule Source`);
  lines.push(`        ${srcDoc}`);
  lines.push(`        ${srcPage}`);

  return lines.join("\n");
}

function openTraceModal(index) {
  const row = _traceRows[index];
  if (!row) return;

  const modal = $("trace-modal");
  const title = $("trace-title");
  const body = $("trace-body");
  if (!modal || !title || !body) return;

  title.textContent = row.rule_name || row.metric || "Rule detail";

  const status = row.status || "—";
  const warningBlock =
    row.status === "WARNING" && row.warning_reason
      ? `<p class="warning-note" style="max-width:none;margin-bottom:0.75rem">${escapeHtml(row.warning_reason)}</p>`
      : "";

  const srcDoc = row.source_document || "—";
  const srcPage = row.source_page != null ? `page ${row.source_page}` : "—";
  const quote = row.source_paragraph || row.description || "";
  const explainBlock = buildExplainBreachHtml(row);
  const contributorsBlock = buildContributorsHtml(row);

  body.innerHTML = `
    ${buildScorecardHtml(row)}
    ${explainBlock}
    ${contributorsBlock}

    <div class="trace-section">
      <h4>Result</h4>
      <span class="pill ${statusClass(status)} trace-status">${escapeHtml(status)}</span>
      ${warningBlock}
    </div>

    <div class="trace-section">
      <h4>${row.dv01_breakdown?.length ? "DV01 calculation" : row.duration_breakdown?.length ? "Duration calculation" : "Computed breakdown"}</h4>
      <pre class="trace-computed">${escapeHtml(buildComputedBlock(row))}</pre>
    </div>

    ${
      row.mapping?.matched_holdings_classes?.length
        ? `<div class="trace-section">
      <h4>Matched holdings</h4>
      <div class="trace-meta">
        Tier: <strong>${escapeHtml(row.mapping.selected_match_tier || row.mapping.overall_match_type || "—")}</strong><br>
        Classes: ${escapeHtml((row.mapping.matched_holdings_classes || []).join(", "))}
      </div>
    </div>`
        : ""
    }

    ${buildVisualGraphHtml(row)}

    <div class="trace-section">
      <h4>Source citation</h4>
      <div class="trace-meta">
        <strong>Document:</strong> ${escapeHtml(srcDoc)}<br>
        <strong>Page:</strong> ${escapeHtml(String(srcPage))}
        ${row.monitoring_frequency ? `<br><strong>Frequency:</strong> ${escapeHtml(row.monitoring_frequency)}` : ""}
      </div>
      ${
        quote
          ? `<blockquote class="trace-quote" style="margin-top:0.75rem">${escapeHtml(quote)}</blockquote>`
          : ""
      }
    </div>
  `;

  modal.classList.remove("hidden");
  document.body.style.overflow = "hidden";
}

function closeTraceModal() {
  $("trace-modal")?.classList.add("hidden");
  document.body.style.overflow = "";
}

function renderValidationTable(validation) {
  const wrap = $("validation-table-wrap");
  if (!wrap) return;

  const results = validation?.results || [];
  const skipped = validation?.skipped || [];
  const summary = validation?.summary || {};
  if (!results.length && !skipped.length) {
    wrap.classList.add("hidden");
    wrap.innerHTML = "";
    _traceRows = [];
    _lastValidation = null;
    showAuditButton(false);
    return;
  }

  _traceRows = [...results, ...skipped];
  _lastValidation = validation;

  const sourceLabel =
    summary.rule_source === "extracted"
      ? "uploaded guideline"
      : summary.rule_source === "library_file"
        ? `library: ${summary.library_document || summary.source_document || "document"}`
        : summary.rule_source === "library"
          ? "full approved library"
          : summary.rule_source || "policy rules";

  const body = results
    .map((row, idx) => {
      const warningNote =
        row.status === "WARNING" && row.warning_reason
          ? `<span class="warning-note">${escapeHtml(row.warning_reason)}</span>`
          : "";
      const sourceHint =
        row.source_page != null
          ? `<span class="source-hint"><a href="#" data-trace="${idx}" data-trace-action="source">p.${row.source_page}</a></span>`
          : "";
      return `<tr>
        <td class="rule-cell">
          <span class="rule-name">${escapeHtml(row.rule_name || row.metric)}</span>
          ${sourceHint}
        </td>
        <td class="num">${escapeHtml(row.computed_value || "—")}</td>
        <td class="num">${escapeHtml(row.limit_display || "—")}</td>
        <td>${renderMatchedHoldingsMini(row)}</td>
        <td>
          <span class="pill ${statusClass(row.status)}">${escapeHtml(row.status)}</span>
          ${warningNote}
        </td>
        <td><button type="button" class="btn-why" data-trace="${idx}">Why?</button></td>
      </tr>`;
    })
    .join("");

  const skippedOffset = results.length;
  const skippedBody = skipped
    .map((row, i) => {
      const idx = skippedOffset + i;
      const status = row.status || "SKIP";
      const sourceHint =
        row.source_page != null
          ? `<span class="source-hint"><a href="#" data-trace="${idx}" data-trace-action="source">p.${row.source_page}</a></span>`
          : "";
      return `<tr class="skipped-row">
        <td class="rule-cell">
          <span class="rule-name">${escapeHtml(row.rule_name || "—")}</span>
          ${sourceHint}
        </td>
        <td class="muted" colspan="2">${escapeHtml(row.reason || "not evaluable from holdings")}</td>
        <td>${renderMatchedHoldingsMini(row)}</td>
        <td><span class="pill ${statusClass(status)}">${escapeHtml(status)}</span></td>
        <td><button type="button" class="btn-why" data-trace="${idx}">Why?</button></td>
      </tr>`;
    })
    .join("");

  wrap.innerHTML = `
    <h3>Compliance check <span class="pill">${escapeHtml(sourceLabel)}</span></h3>
    ${buildSummaryCardsHtml(validation, sourceLabel)}
    <table class="data-table compliance-table">
      <thead>
        <tr>
          <th>Rule</th>
          <th>Actual</th>
          <th>Limit</th>
          <th>Matched holdings</th>
          <th>Status</th>
          <th></th>
        </tr>
      </thead>
      <tbody>${body}${skippedBody}</tbody>
    </table>
  `;
  wrap.classList.remove("hidden");
  showAuditButton(true);
}

function setLink(id, href, download, label) {
  const el = $(id);
  if (!el || !href) return;
  el.href = href;
  if (download) el.download = download;
  if (label) el.textContent = label;
  el.classList.remove("hidden");
}

function hideLink(id) {
  $(id)?.classList.add("hidden");
}

function applyDownloadLinks(data) {
  if (data.validation_excel) {
    setLink("download-excel-link", data.validation_excel, "compliance_validation.xlsx", "Validation Excel");
    hideLink("download-validation-link");
  } else if (data.download_excel) {
    setLink("download-excel-link", data.download_excel, null, "Download Excel");
    hideLink("download-validation-link");
  } else {
    hideLink("download-excel-link");
    hideLink("download-validation-link");
  }

  if (data.download) {
    setLink("download-link", data.download, "rules.json");
  } else {
    hideLink("download-link");
  }

  if (data.holdings_download) {
    setLink("download-holdings-link", data.holdings_download, "portfolio_holdings.xlsx");
  } else {
    hideLink("download-holdings-link");
  }
}

function resetResults() {
  setText("results-title", "Results");
  setText("result-count", "");
  setText("meta-summary", "Processing…");
  _traceRows = [];

  const holdingsWrap = $("holdings-table-wrap");
  if (holdingsWrap) {
    holdingsWrap.classList.add("hidden");
    holdingsWrap.innerHTML = "";
  }
  const validationWrap = $("validation-table-wrap");
  if (validationWrap) {
    validationWrap.classList.add("hidden");
    validationWrap.innerHTML = "";
  }

  hideLink("download-excel-link");
  hideLink("download-link");
  hideLink("download-validation-link");
  hideLink("download-holdings-link");
  showAuditButton(false);
  _lastValidation = null;
  showResultsCard();
}

function showResultsCard() {
  $("results-card")?.classList.remove("hidden");
}

function showRulesResult(data) {
  const meta = data.meta || {};
  const gap = data.gap_analysis?.summary || {};
  const validation = data.validation;

  showResultsCard();

  setText("results-title", validation ? "Rules + Compliance Check" : "Extracted Rules");
  setText("result-count", String(data.rule_count ?? 0));

  let summary =
    `deterministic · evaluable=${gap.evaluable ?? meta.evaluable ?? 0} · ` +
    `partial=${gap.partial ?? meta.partial ?? 0} · ` +
    `not_evaluable=${gap.not_evaluable ?? meta.not_evaluable ?? 0} · ` +
    `library=${meta.library_matched ?? 0}`;

  if (data.position_count) {
    summary += ` · holdings=${data.position_count} positions`;
  }
  if (validation?.summary) {
    summary +=
      ` · check=${validation.summary.evaluated} evaluated, ` +
      `${validation.summary.breached} breached`;
  }

  setText("meta-summary", summary);

  if (meta.warnings?.length) {
    showAlert(meta.warnings.join(" "), "warn");
  }
  if (validation?.summary?.breached > 0) {
    showAlert(`${validation.summary.breached} rule breach(es) detected against holdings.`, "warn");
  }

  renderHoldingsTable(data.holdings?.summary ?? null);
  renderValidationTable(validation);

  _lastReportMeta = {
    source_document: validation?.summary?.source_document || meta.source_document,
    firm_name: validation?.summary?.firm_name,
  };

  applyDownloadLinks(data);
}

function showHoldingsResult(data) {
  const summary = data.summary || {};
  const meta = data.meta || {};
  const validation = data.validation;

  showResultsCard();

  setText("results-title", "Portfolio Compliance");
  setText("result-count", String(data.position_count ?? 0));

  let line =
    `csv · ${data.position_count} positions · NAV ${formatNav(summary.total_nav_sgd || meta.total_nav_sgd || 0)}`;
  if (validation?.summary) {
    line +=
      ` · library check: ${validation.summary.evaluated} evaluated, ` +
      `${validation.summary.passed} passed, ${validation.summary.breached} breached`;
  }
  setText("meta-summary", line);

  if (validation?.summary?.breached > 0) {
    showAlert(`${validation.summary.breached} rule breach(es) against library.`, "warn");
  }

  renderHoldingsTable(summary);
  renderValidationTable(validation);

  _lastReportMeta = {
    source_document: validation?.summary?.source_document,
    firm_name: validation?.summary?.firm_name,
  };

  if (data.download_excel && !data.validation_excel) {
    setLink("download-excel-link", data.download_excel, "portfolio_holdings.xlsx", "Download Excel");
  }
  applyDownloadLinks(data);
}

document.addEventListener("DOMContentLoaded", () => {
  initDropZone("drop-document", "document", "document-name", updateFormMode);
  initDropZone("drop-holdings", "holdings", "holdings-name", () => {
    updateFormMode();
    updateRuleSourceUI();
  });

  $("rule-source")?.addEventListener("change", updateRuleSourceUI);
  loadLibraryDocuments();
  updateRuleSourceUI();

  $("trace-close")?.addEventListener("click", closeTraceModal);
  $("download-audit-btn")?.addEventListener("click", downloadAuditReport);
  $("trace-modal")?.addEventListener("click", (e) => {
    if (e.target?.dataset?.closeTrace != null) closeTraceModal();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeTraceModal();
  });

  document.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-trace]");
    if (!btn) return;
    e.preventDefault();
    const idx = Number(btn.dataset.trace);
    if (!Number.isNaN(idx)) openTraceModal(idx);
  });

  $("upload-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    hideAlerts();

    const fileInput = $("document");
    const holdingsInput = $("holdings");
    const documentFile = getSelectedFile("document", fileInput);
    const holdingsFile = getSelectedFile("holdings", holdingsInput);
    const hasDocument = Boolean(documentFile);
    const hasHoldings = Boolean(holdingsFile);
    const ruleSource = $("rule-source")?.value || "extracted";
    const libraryDocument = $("library-document")?.value || "";

    if (ruleSource === "library_file" && !libraryDocument) {
      showAlert("Please select a library document.");
      return;
    }

    if (ruleSource === "extracted" && !hasDocument) {
      showAlert("Please upload a guideline PDF for extracted rules.");
      return;
    }

    if (ruleSource === "extracted" && hasDocument && documentFile.size === 0) {
      showAlert("The guideline file appears empty — please select it again.");
      return;
    }

    if ((ruleSource === "library" || ruleSource === "library_file") && !hasHoldings && !hasDocument) {
      showAlert("Please upload holdings CSV to run a library compliance check.");
      return;
    }

    if (!hasDocument && !hasHoldings) {
      showAlert("Please upload a guideline document or holdings CSV.");
      return;
    }

    const scope = $("scope")?.value || "portfolio";
    const loading = $("loading");
    const submitBtn = $("submit-btn");
    loading?.classList.remove("hidden");
    if (submitBtn) submitBtn.disabled = true;
    resetResults();

    const formData = new FormData();
    formData.append("scope", scope);
    formData.append("rule_source", ruleSource);
    formData.append("library_document", libraryDocument);

    if (hasDocument) {
      formData.append("document", documentFile, documentFile.name);
      if (hasHoldings) {
        formData.append("holdings", holdingsFile, holdingsFile.name);
      }
    } else {
      formData.append("document", holdingsFile, holdingsFile.name);
    }

    try {
      const res = await fetch("/api/extract", {
        method: "POST",
        body: formData,
        cache: "no-store",
      });
      const data = await res.json();
      if (!res.ok) {
        const detail = Array.isArray(data.detail)
          ? data.detail.map((d) => d.msg || d).join("; ")
          : data.detail;
        throw new Error(detail || "Request failed");
      }

      if (data.result_type === "holdings") {
        showHoldingsResult(data);
      } else {
        showRulesResult(data);
      }

      $("results-card")?.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (err) {
      showAlert(err.message || "Request failed");
    } finally {
      loading?.classList.add("hidden");
      if (submitBtn) submitBtn.disabled = false;
    }
  });
});
