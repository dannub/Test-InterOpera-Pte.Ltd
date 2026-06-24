let pdfSession = null;

function initDropZone(zoneId, inputId, nameId) {
  const zone = document.getElementById(zoneId);
  const input = document.getElementById(inputId);
  const nameEl = document.getElementById(nameId);

  zone.addEventListener("click", () => input.click());
  zone.addEventListener("dragover", (e) => {
    e.preventDefault();
    zone.classList.add("dragover");
  });
  zone.addEventListener("dragleave", () => zone.classList.remove("dragover"));
  zone.addEventListener("drop", (e) => {
    e.preventDefault();
    zone.classList.remove("dragover");
    if (e.dataTransfer.files.length) {
      input.files = e.dataTransfer.files;
      nameEl.textContent = e.dataTransfer.files[0].name;
    }
  });
  input.addEventListener("change", () => {
    nameEl.textContent = input.files[0]?.name || "";
  });
}

function showMsg(id, msg, ok = false) {
  const err = document.getElementById(id === "pdf" ? "pdf-alert" : "json-alert");
  const suc = document.getElementById(id === "pdf" ? "pdf-success" : "json-success");
  err.classList.add("hidden");
  suc.classList.add("hidden");
  const el = ok ? suc : err;
  el.textContent = msg;
  el.classList.remove("hidden");
}

async function loadStats() {
  const res = await fetch("/api/library/stats");
  const s = await res.json();
  document.getElementById("stat-types").textContent = `${s.rule_types} rule types`;
  document.getElementById("stat-examples").textContent = `${s.library_examples} examples`;
  document.getElementById("stat-approved").textContent = `${s.approved_rules} approved`;
  document.getElementById("stat-graph").textContent = `${s.graph_nodes} graph nodes`;
}

function limitText(rule) {
  const min = rule.minimum_value;
  const max = rule.maximum_value;
  if (min && max) return `${min} – ${max}`;
  return max || min || "—";
}

function renderPdfRules(data) {
  pdfSession = data;
  const tbody = document.getElementById("pdf-rules-body");
  tbody.innerHTML = "";

  data.rules.forEach((rule, i) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><input type="checkbox" class="rule-check" data-index="${i}" checked></td>
      <td>
        <strong>${escapeHtml(rule.rule_name || "—")}</strong>
        <div class="muted small">${escapeHtml((rule.source_paragraph || "").slice(0, 120))}</div>
      </td>
      <td><code>${escapeHtml(rule.rule_type || rule.library_match || "?")}</code></td>
      <td>${escapeHtml(limitText(rule))}</td>
      <td><span class="pill">${escapeHtml(rule.validation_status || "CANDIDATE")}</span></td>
    `;
    tbody.appendChild(tr);
  });

  document.getElementById("pdf-rule-count").textContent = data.rule_count;
  document.getElementById("pdf-rules-card").classList.remove("hidden");
  document.getElementById("pdf-actions").style.display = "flex";
}

function escapeHtml(s) {
  const d = document.createElement("div");
  d.textContent = s;
  return d.innerHTML;
}

function selectedIndices() {
  return [...document.querySelectorAll(".rule-check:checked")].map((el) =>
    parseInt(el.dataset.index, 10)
  );
}

async function loadBrowseDocuments() {
  const select = document.getElementById("browse-document");
  if (!select) return;
  try {
    const res = await fetch("/api/library/documents");
    const data = await res.json();
    for (const doc of data.documents || []) {
      const opt = document.createElement("option");
      opt.value = doc.document || "";
      opt.textContent = `${doc.document} (${doc.rule_count} rules)`;
      select.appendChild(opt);
    }
  } catch {
    /* ignore */
  }
}

async function loadBrowseRules() {
  const tbody = document.getElementById("browse-rules-body");
  if (!tbody) return;
  const doc = document.getElementById("browse-document")?.value || "";
  const url = doc ? `/api/library/rules?document=${encodeURIComponent(doc)}` : "/api/library/rules";
  tbody.innerHTML = `<tr><td colspan="5" class="muted">Loading…</td></tr>`;
  try {
    const res = await fetch(url);
    const data = await res.json();
    if (!data.rules?.length) {
      tbody.innerHTML = `<tr><td colspan="5" class="muted">No approved rules found.</td></tr>`;
      return;
    }
    tbody.innerHTML = data.rules
      .map(
        (r) => `<tr>
        <td><strong>${escapeHtml(r.rule_name || "—")}</strong></td>
        <td><code>${escapeHtml(r.rule_type || r.rule_category || "—")}</code></td>
        <td>${r.source_page != null ? escapeHtml(String(r.source_page)) : "—"}</td>
        <td>${escapeHtml(r.source_document || "—")}</td>
        <td><span class="pill">${escapeHtml(r.evaluability || r.evaluation_status || "—")}</span></td>
      </tr>`
      )
      .join("");
  } catch {
    tbody.innerHTML = `<tr><td colspan="5" class="muted">Failed to load rules.</td></tr>`;
  }
}

document.addEventListener("DOMContentLoaded", () => {
  loadStats();
  loadBrowseDocuments().then(loadBrowseRules);
  document.getElementById("browse-document")?.addEventListener("change", loadBrowseRules);
  initDropZone("drop-pdf", "pdf-file", "pdf-name");
  initDropZone("drop-json", "json-file", "json-name");

  document.querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.add("hidden"));
      tab.classList.add("active");
      document.getElementById(`panel-${tab.dataset.tab}`).classList.remove("hidden");
    });
  });

  document.getElementById("check-all").addEventListener("change", (e) => {
    document.querySelectorAll(".rule-check").forEach((cb) => {
      cb.checked = e.target.checked;
    });
  });

  document.getElementById("select-all").addEventListener("click", () => {
    document.querySelectorAll(".rule-check").forEach((cb) => {
      cb.checked = true;
    });
    document.getElementById("check-all").checked = true;
  });

  document.getElementById("pdf-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const file = document.getElementById("pdf-file").files[0];
    if (!file) {
      showMsg("pdf", "Select a PDF first.");
      return;
    }

    const loading = document.getElementById("pdf-loading");
    const btn = document.getElementById("pdf-btn");
    loading.classList.remove("hidden");
    btn.disabled = true;

    const fd = new FormData();
    fd.append("document", file);
    fd.append("scope", document.getElementById("pdf-scope").value);

    try {
      const res = await fetch("/api/library/extract-pdf", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Extract failed");
      renderPdfRules(data);
      showMsg("pdf", `Extracted ${data.rule_count} candidate rules. Select and save.`, true);
    } catch (err) {
      showMsg("pdf", err.message);
    } finally {
      loading.classList.add("hidden");
      btn.disabled = false;
    }
  });

  document.getElementById("save-patterns").addEventListener("click", async () => {
    if (!pdfSession) return;
    const indices = selectedIndices();
    if (!indices.length) {
      showMsg("pdf", "Select at least one rule.");
      return;
    }

    const btn = document.getElementById("save-patterns");
    btn.disabled = true;

    try {
      const res = await fetch("/api/library/approve", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: pdfSession.session_id,
          indices,
          source_document: pdfSession.source_document,
          approved_by: "web-review",
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Save failed");

      const errNote = data.errors?.length ? ` (${data.errors.length} skipped)` : "";
      showMsg("pdf", `Saved ${data.approved} pattern(s) to rule library${errNote}.`, true);
      loadStats();
    } catch (err) {
      showMsg("pdf", err.message);
    } finally {
      btn.disabled = false;
    }
  });

  document.getElementById("json-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const file = document.getElementById("json-file").files[0];
    if (!file) {
      showMsg("json", "Select a JSON file.");
      return;
    }

    const loading = document.getElementById("json-loading");
    const btn = document.getElementById("json-btn");
    loading.classList.remove("hidden");
    btn.disabled = true;

    const fd = new FormData();
    fd.append("file", file);
    fd.append("approve", document.getElementById("json-approve").checked ? "true" : "false");
    fd.append("source_document", document.getElementById("json-source").value || file.name);

    try {
      const res = await fetch("/api/library/import-json", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Import failed");

      const msg = document.getElementById("json-approve").checked
        ? `Approved ${data.approved} rule(s), skipped ${data.skipped}.`
        : `Added ${data.examples_added} example(s), skipped ${data.skipped}.`;
      showMsg("json", msg, true);
      loadStats();
    } catch (err) {
      showMsg("json", err.message);
    } finally {
      loading.classList.add("hidden");
      btn.disabled = false;
    }
  });
});
