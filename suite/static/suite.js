/* VergeDocs Suite — Top-8 Commercial File Viewer Workbench Client
 * Zero-retention in-memory preview UI
 * Copyright (c) 2026 VergeDocs — https://vergedocs.com
 */

(() => {
  "use strict";

  const FALLBACK_SAMPLES = [
    {
      id: "construction-schedule",
      filename: "construction_schedule.xer",
      title: "Construction Schedule",
      badge: ".XER",
      format: "xer",
      format_group: "xer",
      category: "Primavera P6",
      description: "60-task WBS schedule with critical-path predecessor links.",
      byte_size: 13370,
      available: true,
    },
    {
      id: "network-architecture",
      filename: "network_architecture.vsdx",
      title: "Network Diagram",
      badge: ".VSDX",
      format: "vsdx",
      format_group: "vsdx",
      category: "Microsoft Visio",
      description: "Multi-page topology with shapes, nodes, and connector graph.",
      byte_size: 4028,
      available: true,
    },
    {
      id: "financial-ledger",
      filename: "financial_ledger.ods",
      title: "Financial Ledger",
      badge: ".ODS",
      format: "ods",
      format_group: "ods-xps",
      category: "OpenDocument",
      description: "3-sheet accounting ledger with summary and chart of accounts.",
      byte_size: 3954,
      available: true,
    },
    {
      id: "legal-brief",
      filename: "legal_brief.rtf",
      title: "Legal Brief",
      badge: ".RTF",
      format: "rtf",
      format_group: "wpd",
      category: "Rich Text",
      description: "Structured legal filing with sections and exhibit table.",
      byte_size: 5128,
      available: true,
    },
    {
      id: "irs-fire-1099",
      filename: "irs_fire_1099.txt",
      title: "IRS FIRE 1099",
      badge: "1099",
      format: "fire",
      format_group: "ods-xps",
      category: "IRS Pub. 1220",
      description: "750-byte fixed-width 1099 records with automatic TIN masking.",
      byte_size: 21808,
      available: true,
    },
    {
      id: "ediscovery-thread",
      filename: "ediscovery_thread.eml",
      title: "eDiscovery Thread",
      badge: ".EML",
      format: "eml",
      format_group: "pst-msg",
      category: "RFC 5322 Email",
      description: "Custodian email chain with SHA-256 attachment manifest.",
      byte_size: 5311,
      available: true,
    },
  ];

  const FALLBACK_FORMATS = {
    mpp: {
      name: "Microsoft Project",
      summary: "Gantt schedules, task hierarchies, durations, and dependencies.",
      mode: "adapter-optional",
      sample_id: null,
    },
    pub: {
      name: "Microsoft Publisher",
      summary: "Legacy desktop publishing brochures, newsletters, and layouts.",
      mode: "adapter-optional",
      sample_id: null,
    },
    vsdx: {
      name: "Microsoft Visio",
      summary: "Pages, nested shapes, text blocks, and directed connector edges.",
      mode: "native",
      sample_id: "network-architecture",
    },
    mdb: {
      name: "Microsoft Access",
      summary: "Relational Jet/ACE tables exported cleanly to structured rows.",
      mode: "adapter-optional",
      sample_id: null,
    },
    "pst-msg": {
      name: "Outlook & Email",
      summary: "Email headers, thread bodies, and SHA-256 attachment manifests.",
      mode: "native",
      sample_id: "ediscovery-thread",
    },
    xer: {
      name: "Primavera P6",
      summary: "WBS hierarchy, activity tables, float metrics, and predecessors.",
      mode: "native",
      sample_id: "construction-schedule",
    },
    wpd: {
      name: "WordPerfect & RTF",
      summary: "Legal filings, pleadings, and legacy word-processing documents.",
      mode: "native",
      sample_id: "legal-brief",
    },
    "ods-xps": {
      name: "OpenDoc, XPS & FIRE",
      summary: "OpenDocument workbooks, fixed-page XPS, and IRS FIRE 1099.",
      mode: "native",
      sample_id: "financial-ledger",
    },
  };

  const IS_INITIAL_STORE_MODE = document.documentElement.dataset.storeMode === "1";

  function getCsrfToken() {
    const meta = document.querySelector('meta[name="vergedocs-csrf"]');
    return meta ? meta.getAttribute("content") || "" : "";
  }

  const state = {
    samples: IS_INITIAL_STORE_MODE
      ? FALLBACK_SAMPLES.filter((s) => s.format !== "fire" && s.format !== "pub")
      : FALLBACK_SAMPLES.slice(),
    formatsById: { ...FALLBACK_FORMATS },
    selectedFormatId: "xer",
    activeTab: "rendered",
    activeTableIndex: 0,
    tableFilter: "",
    inspectorOpen: false,
    doc: null,
    toastTimer: null,
  };

  const els = {
    workbench: document.getElementById("workbench"),
    brandHome: document.getElementById("brand-home"),
    btnExportMd: document.getElementById("btn-export-md"),
    btnExportJson: document.getElementById("btn-export-json"),
    btnToggleInspector: document.getElementById("btn-toggle-inspector"),
    btnCloseInspector: document.getElementById("btn-close-inspector"),
    inspectorPanel: document.getElementById("inspector-panel"),
    inspectorBody: document.getElementById("inspector-body"),
    formatPills: document.getElementById("format-pills"),
    formatHintText: document.getElementById("format-hint-text"),
    formatHintDot: document.querySelector(".vd-hint-dot"),
    alertBanner: document.getElementById("alert-banner"),
    alertTitle: document.getElementById("alert-title"),
    alertMessage: document.getElementById("alert-message"),
    btnDismissAlert: document.getElementById("btn-dismiss-alert"),
    fileInput: document.getElementById("file-input"),
    dropzone: document.getElementById("dropzone"),
    btnChooseFile: document.getElementById("btn-choose-file"),
    emptyState: document.getElementById("empty-state"),
    samplesGrid: document.getElementById("samples-grid"),
    documentState: document.getElementById("document-state"),
    docFormatBadge: document.getElementById("doc-format-badge"),
    docFilename: document.getElementById("doc-filename"),
    docLatency: document.getElementById("doc-latency"),
    docBytes: document.getElementById("doc-bytes"),
    btnOpenAnother: document.getElementById("btn-open-another"),
    btnShowSamples: document.getElementById("btn-show-samples"),
    tabs: Array.from(document.querySelectorAll(".vd-tab")),
    panelRendered: document.getElementById("panel-rendered"),
    panelMarkdown: document.getElementById("panel-markdown"),
    panelJson: document.getElementById("panel-json"),
    renderedSummary: document.getElementById("rendered-summary"),
    renderedBody: document.getElementById("rendered-body"),
    markdownMeta: document.getElementById("markdown-meta"),
    markdownCode: document.getElementById("markdown-code"),
    jsonMeta: document.getElementById("json-meta"),
    jsonCode: document.getElementById("json-code"),
    btnCopyActive: document.getElementById("btn-copy-active"),
    toast: document.getElementById("toast"),
  };

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function formatBytes(bytes) {
    const num = Number(bytes) || 0;
    if (num < 1024) return `${num} B`;
    if (num < 1024 * 1024) return `${(num / 1024).toFixed(1)} KB`;
    return `${(num / (1024 * 1024)).toFixed(2)} MB`;
  }

  function formatLatency(ms) {
    const n = Number(ms);
    if (!Number.isFinite(n)) return "—";
    return n < 10 ? `${n.toFixed(2)} ms` : `${n.toFixed(1)} ms`;
  }

  function formatBadge(fmt) {
    const key = String(fmt || "doc").toLowerCase();
    if (key === "fire") return "1099";
    return `.${key.toUpperCase()}`;
  }

  function mapFormatToPillId(fmt) {
    const key = String(fmt || "").toLowerCase();
    if (key === "xer") return "xer";
    if (key === "vsdx") return "vsdx";
    if (key === "mpp") return "mpp";
    if (key === "pub") return "pub";
    if (key === "mdb" || key === "accdb") return "mdb";
    if (key === "pst" || key === "eml" || key === "mbox") return "pst-msg";
    if (key === "wpd" || key === "rtf") return "wpd";
    return "ods-xps";
  }

  function showToast(message) {
    if (state.toastTimer) clearTimeout(state.toastTimer);
    els.toast.textContent = message;
    els.toast.hidden = false;
    state.toastTimer = setTimeout(() => {
      els.toast.hidden = true;
    }, 2400);
  }

  function showAlert(title, message, tone = "error") {
    els.alertTitle.textContent = title;
    els.alertMessage.textContent = message;
    els.alertBanner.dataset.tone = tone;
    els.alertBanner.hidden = false;
  }

  function clearAlert() {
    els.alertBanner.hidden = true;
  }

  function setInspectorOpen(open) {
    state.inspectorOpen = Boolean(open);
    els.inspectorPanel.hidden = !state.inspectorOpen;
    els.workbench.dataset.inspector = state.inspectorOpen ? "open" : "closed";
    els.btnToggleInspector.setAttribute("aria-expanded", state.inspectorOpen ? "true" : "false");
  }

  function selectFormatPill(formatId) {
    state.selectedFormatId = formatId;
    const pills = els.formatPills.querySelectorAll(".vd-pill");
    pills.forEach((btn) => {
      const active = btn.dataset.formatId === formatId;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });

    const info = state.formatsById[formatId];
    if (info) {
      const modeLabel = info.mode === "native" ? "Native in-memory" : "Optional local adapter";
      els.formatHintText.textContent = `${info.name} (${modeLabel}) — ${info.summary}`;
      if (els.formatHintDot) {
        els.formatHintDot.classList.toggle("is-adapter", info.mode !== "native");
      }
    }
  }

  function renderSamplesGrid() {
    els.samplesGrid.textContent = "";
    state.samples.forEach((sample) => {
      const btn = el("button", "vd-sample-tile");
      btn.type = "button";
      btn.dataset.sampleId = sample.id;
      btn.disabled = !sample.available;

      const top = el("div", "vd-sample-top");
      top.appendChild(el("span", "vd-sample-badge", sample.badge));
      top.appendChild(el("span", "vd-sample-size", formatBytes(sample.byte_size)));

      btn.appendChild(top);
      btn.appendChild(el("span", "vd-sample-name", sample.title));
      btn.appendChild(el("span", "vd-sample-desc", sample.description));

      btn.addEventListener("click", () => loadSample(sample.id, btn));
      els.samplesGrid.appendChild(btn);
    });
  }

  function setActiveTab(tabName) {
    state.activeTab = tabName;
    els.tabs.forEach((btn) => {
      const active = btn.dataset.tab === tabName;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });

    els.panelRendered.hidden = tabName !== "rendered";
    els.panelMarkdown.hidden = tabName !== "markdown";
    els.panelJson.hidden = tabName !== "json";

    if (tabName === "markdown") {
      els.btnCopyActive.textContent = "Copy Markdown";
      els.btnCopyActive.hidden = !state.doc;
    } else if (tabName === "json") {
      els.btnCopyActive.textContent = "Copy JSON";
      els.btnCopyActive.hidden = !state.doc;
    } else {
      els.btnCopyActive.hidden = true;
    }
  }

  function buildSummaryMetrics(doc) {
    const metrics = [];
    const meta = doc.metadata || {};
    const tables = Array.isArray(doc.tables) ? doc.tables : [];
    const totalRows = tables.reduce((acc, tbl) => acc + (Array.isArray(tbl.rows) ? tbl.rows.length : 0), 0);

    metrics.push({ label: "Parse Time", value: formatLatency(doc.elapsed_ms) });
    if (tables.length > 0) {
      metrics.push({ label: "Tables", value: String(tables.length) });
      metrics.push({ label: "Extracted Rows", value: totalRows.toLocaleString() });
    }
    metrics.push({ label: "RAG Chunks", value: String((doc.chunks || []).length) });

    if (typeof meta.task_count === "number") {
      metrics.push({ label: "Activities", value: String(meta.task_count) });
    } else if (typeof meta.shape_count === "number") {
      metrics.push({ label: "Diagram Shapes", value: String(meta.shape_count) });
    } else if (typeof meta.payee_count === "number") {
      metrics.push({ label: "Payee Records", value: String(meta.payee_count) });
    } else if (typeof meta.attachment_count === "number") {
      metrics.push({ label: "Attachments", value: String(meta.attachment_count) });
    }
    return metrics.slice(0, 5);
  }

  function renderSafeMarkdownProse(markdownText) {
    const container = el("div", "vd-prose");
    const lines = String(markdownText || "").split(/\r?\n/);
    let currentList = null;
    let inTable = false;

    const flushList = () => {
      if (currentList) {
        container.appendChild(currentList);
        currentList = null;
      }
    };

    for (const rawLine of lines) {
      const line = rawLine.trim();
      if (!line) {
        flushList();
        inTable = false;
        continue;
      }
      // Skip Markdown tables inside prose outline because tables render in the structured grid
      if (line.startsWith("|") && line.endsWith("|")) {
        flushList();
        inTable = true;
        continue;
      }
      if (inTable && /^\|?[\s:-]+\|/.test(line)) {
        continue;
      }
      inTable = false;

      const headingMatch = line.match(/^(#{1,3})\s+(.*)$/);
      if (headingMatch) {
        flushList();
        const level = headingMatch[1].length;
        container.appendChild(el(`h${level}`, "", headingMatch[2]));
        continue;
      }

      if (line.startsWith("- ") || line.startsWith("* ")) {
        if (!currentList) currentList = el("ul");
        currentList.appendChild(el("li", "", line.slice(2).replace(/\*\*/g, "")));
        continue;
      }

      if (line.startsWith("> ")) {
        flushList();
        container.appendChild(el("blockquote", "", line.slice(2).replace(/\*\*/g, "")));
        continue;
      }

      flushList();
      container.appendChild(el("p", "", line.replace(/\*\*/g, "")));
    }
    flushList();
    return container;
  }

  function renderActiveTableSection(doc) {
    const tables = Array.isArray(doc.tables) ? doc.tables : [];
    if (!tables.length) return null;

    const wrapper = el("div", "vd-table-section");
    const activeIdx = Math.min(state.activeTableIndex, tables.length - 1);
    const activeTable = tables[activeIdx];

    const controls = el("div", "vd-table-controls");
    const tabsWrap = el("div", "vd-table-tabs");

    tables.forEach((tbl, idx) => {
      const rowCount = Array.isArray(tbl.rows) ? tbl.rows.length : 0;
      const tabBtn = el(
        "button",
        `vd-table-tab${idx === activeIdx ? " is-active" : ""}`,
        `${tbl.name || `Table ${idx + 1}`} (${rowCount})`
      );
      tabBtn.type = "button";
      tabBtn.addEventListener("click", () => {
        state.activeTableIndex = idx;
        state.tableFilter = "";
        renderDocumentView();
      });
      tabsWrap.appendChild(tabBtn);
    });

    const searchWrap = el("div", "vd-table-search-wrap");
    const searchInput = el("input", "vd-table-search");
    searchInput.type = "search";
    searchInput.placeholder = "Filter rows…";
    searchInput.value = state.tableFilter;
    searchInput.setAttribute("aria-label", "Filter table rows");

    const countLabel = el("span", "vd-table-count");

    searchWrap.appendChild(searchInput);
    searchWrap.appendChild(countLabel);

    controls.appendChild(tabsWrap);
    controls.appendChild(searchWrap);
    wrapper.appendChild(controls);

    const tableWrap = el("div", "vd-table-wrap");
    const tableEl = el("table", "vd-table");
    const thead = el("thead");
    const headRow = el("tr");
    const columns = Array.isArray(activeTable.columns) ? activeTable.columns : [];
    columns.forEach((col) => {
      headRow.appendChild(el("th", "", col));
    });
    thead.appendChild(headRow);
    tableEl.appendChild(thead);

    const tbody = el("tbody");
    tableEl.appendChild(tbody);
    tableWrap.appendChild(tableEl);
    wrapper.appendChild(tableWrap);

    const allRows = Array.isArray(activeTable.rows) ? activeTable.rows : [];
    const MAX_RENDERED_ROWS = 250;

    function paintRows(query) {
      tbody.textContent = "";
      const needle = query.trim().toLowerCase();
      const filtered = needle
        ? allRows.filter((r) => r.some((cell) => String(cell ?? "").toLowerCase().includes(needle)))
        : allRows;

      const visible = filtered.slice(0, MAX_RENDERED_ROWS);
      visible.forEach((row) => {
        const tr = el("tr");
        for (let i = 0; i < columns.length; i += 1) {
          tr.appendChild(el("td", "", row[i] ?? ""));
        }
        tbody.appendChild(tr);
      });

      if (filtered.length > MAX_RENDERED_ROWS) {
        countLabel.textContent = `Showing ${MAX_RENDERED_ROWS} of ${filtered.length} rows`;
      } else {
        countLabel.textContent = `${filtered.length} row${filtered.length === 1 ? "" : "s"}`;
      }
    }

    paintRows(state.tableFilter);
    searchInput.addEventListener("input", (event) => {
      state.tableFilter = event.target.value;
      paintRows(state.tableFilter);
    });

    return wrapper;
  }

  function renderInspector(doc) {
    els.inspectorBody.textContent = "";
    if (!doc) {
      els.inspectorBody.appendChild(
        el(
          "p",
          "vd-inspector-empty",
          "Open a local file or load an enterprise sample to inspect deterministic parser metadata and RAG chunks."
        )
      );
      return;
    }

    // Group 1: Runtime & Extraction
    const runtimeGroup = el("div", "vd-meta-group");
    runtimeGroup.appendChild(el("h3", "vd-meta-heading", "Extraction Runtime"));
    const runtimeList = el("dl", "vd-kv-list");
    const runtimePairs = [
      ["Format", `${String(doc.format || "").toUpperCase()} (${doc.media_type || "unknown"})`],
      ["Engine", doc.engine || "—"],
      ["Latency", formatLatency(doc.elapsed_ms)],
      ["Payload Size", formatBytes(doc.byte_size)],
      ["Retention", "Zero-retention (in-memory)"],
      ["Tables / Chunks", `${(doc.tables || []).length} tables · ${(doc.chunks || []).length} chunks`],
    ];
    runtimePairs.forEach(([k, v]) => {
      const row = el("div", "vd-kv-row");
      row.appendChild(el("dt", "", k));
      row.appendChild(el("dd", "", v));
      runtimeList.appendChild(row);
    });
    runtimeGroup.appendChild(runtimeList);
    els.inspectorBody.appendChild(runtimeGroup);

    // Group 2: Document Metadata
    const meta = doc.metadata || {};
    const metaEntries = Object.entries(meta);
    if (metaEntries.length) {
      const metaGroup = el("div", "vd-meta-group");
      metaGroup.appendChild(el("h3", "vd-meta-heading", "Document Metadata"));
      const metaList = el("dl", "vd-kv-list");
      metaEntries.forEach(([key, val]) => {
        const row = el("div", "vd-kv-row");
        row.appendChild(el("dt", "", key));
        const formatted =
          val && typeof val === "object" ? JSON.stringify(val) : String(val ?? "—");
        row.appendChild(el("dd", "", formatted));
        metaList.appendChild(row);
      });
      metaGroup.appendChild(metaList);
      els.inspectorBody.appendChild(metaGroup);
    }

    // Group 3: Progressive Disclosure RAG Chunks
    const chunks = Array.isArray(doc.chunks) ? doc.chunks : [];
    if (chunks.length) {
      const chunkGroup = el("div", "vd-meta-group");
      const details = el("details", "vd-disclosure");
      details.appendChild(el("summary", "", `RAG Chunks (${chunks.length})`));
      const chunkList = el("div", "vd-chunk-list");
      chunks.slice(0, 25).forEach((ch) => {
        const item = el("div", "vd-chunk-item");
        item.appendChild(el("div", "vd-chunk-id", `${ch.id} · ${ch.char_count} chars`));
        item.appendChild(el("div", "vd-chunk-sec", ch.section || "Document"));
        chunkList.appendChild(item);
      });
      const wrap = el("div", "vd-disclosure-body");
      wrap.appendChild(chunkList);
      details.appendChild(wrap);
      chunkGroup.appendChild(details);
      els.inspectorBody.appendChild(chunkGroup);
    }
  }

  function renderDocumentView() {
    const doc = state.doc;
    if (!doc) {
      els.emptyState.hidden = false;
      els.documentState.hidden = true;
      els.btnExportMd.disabled = true;
      els.btnExportJson.disabled = true;
      els.btnCopyActive.hidden = true;
      renderInspector(null);
      return;
    }

    els.emptyState.hidden = true;
    els.documentState.hidden = false;
    els.btnExportMd.disabled = false;
    els.btnExportJson.disabled = false;

    els.docFormatBadge.textContent = formatBadge(doc.format);
    els.docFilename.textContent = doc.filename || "document";
    els.docLatency.textContent = formatLatency(doc.elapsed_ms);
    els.docBytes.textContent = formatBytes(doc.byte_size);

    // Sync top format pill with loaded document
    selectFormatPill(mapFormatToPillId(doc.format));

    // Summary metrics strip
    els.renderedSummary.textContent = "";
    buildSummaryMetrics(doc).forEach((m) => {
      const chip = el("div", "vd-metric-chip");
      chip.appendChild(el("span", "vd-metric-label", m.label));
      chip.appendChild(el("span", "vd-metric-value", m.value));
      els.renderedSummary.appendChild(chip);
    });

    // Rendered body: narrative-first for prose docs, table-first for tabular docs
    els.renderedBody.textContent = "";
    const narrativeFirst = ["rtf", "eml", "mbox", "odt", "docx", "xps"].includes(
      String(doc.format || "").toLowerCase()
    );

    const tableSection = renderActiveTableSection(doc);

    if (narrativeFirst) {
      const proseWrap = el("div", "vd-outline-block vd-outline-block--primary");
      proseWrap.appendChild(renderSafeMarkdownProse(doc.markdown));
      els.renderedBody.appendChild(proseWrap);
      if (tableSection) {
        els.renderedBody.appendChild(tableSection);
      }
    } else {
      if (tableSection) {
        els.renderedBody.appendChild(tableSection);
      }
      const outlineWrap = el("div", "vd-outline-block");
      const details = el("details", "vd-disclosure");
      details.open = !tableSection;
      details.appendChild(el("summary", "", "View Document Outline"));
      const body = el("div", "vd-disclosure-body");
      body.appendChild(renderSafeMarkdownProse(doc.markdown));
      details.appendChild(body);
      outlineWrap.appendChild(details);
      els.renderedBody.appendChild(outlineWrap);
    }

    // RAG Markdown tab
    const mdText = doc.markdown || "";
    els.markdownMeta.textContent = "";
    els.markdownMeta.appendChild(
      el("span", "", `${mdText.length.toLocaleString()} characters · ${(doc.chunks || []).length} RAG chunks`)
    );
    els.markdownMeta.appendChild(el("span", "", `Engine: ${doc.engine || "native"}`));
    els.markdownCode.textContent = mdText;

    // Structured JSON tab
    const jsonPayload = {
      filename: doc.filename,
      format: doc.format,
      media_type: doc.media_type,
      engine: doc.engine,
      elapsed_ms: doc.elapsed_ms,
      zero_retention: doc.zero_retention,
      metadata: doc.metadata,
      tables: doc.tables,
      chunks: doc.chunks,
    };
    const jsonText = JSON.stringify(jsonPayload, null, 2);
    els.jsonMeta.textContent = "";
    els.jsonMeta.appendChild(el("span", "", `${formatBytes(jsonText.length)} formatted JSON`));
    els.jsonMeta.appendChild(el("span", "", "Deterministic schema v1"));
    els.jsonCode.textContent = jsonText;

    renderInspector(doc);
    setActiveTab(state.activeTab);
  }

  function applyPreviewResponse(payload) {
    clearAlert();
    state.doc = payload;
    state.activeTableIndex = 0;
    state.tableFilter = "";
    state.activeTab = "rendered";
    renderDocumentView();
  }

  async function loadSample(sampleId, triggerBtn) {
    clearAlert();
    if (triggerBtn) triggerBtn.classList.add("is-loading");
    try {
      const resp = await fetch(`/api/samples/${encodeURIComponent(sampleId)}`, {
        method: "GET",
        headers: { Accept: "application/json" },
      });
      const data = await resp.json();
      if (!resp.ok || data.status !== "ok") {
        const err = data.error || {};
        showAlert("Sample preview unavailable", err.message || "Could not parse sample fixture.");
        return;
      }
      applyPreviewResponse(data);
      showToast(`Loaded ${data.filename} in ${formatLatency(data.elapsed_ms)}`);
    } catch {
      showAlert("Local server unreachable", "Verify VergeDocs Suite is running on this host.");
    } finally {
      if (triggerBtn) triggerBtn.classList.remove("is-loading");
    }
  }

  async function previewUploadedFile(file) {
    if (!file) return;
    clearAlert();
    const form = new FormData();
    form.append("file", file, file.name);

    try {
      const resp = await fetch("/api/preview", {
        method: "POST",
        headers: { "X-VergeDocs-CSRF": getCsrfToken() },
        body: form,
      });
      const data = await resp.json();
      if (!resp.ok || data.status !== "ok") {
        const err = data.error || {};
        const tone =
          err.code === "adapter_unavailable" || err.code === "format_excluded_in_store_edition"
            ? "info"
            : "error";
        const heading =
          err.code === "adapter_unavailable"
            ? "Optional local adapter required"
            : err.code === "format_excluded_in_store_edition"
              ? "Dedicated VergeDocs app required"
              : err.code === "unsupported_format"
                ? "Unsupported file format"
                : "Could not parse file";
        const detailHint = err.details && err.details.install_hint ? ` ${err.details.install_hint}` : "";
        showAlert(heading, `${err.message || "Preview failed."}${detailHint}`, tone);
        return;
      }
      applyPreviewResponse(data);
      showToast(`Parsed ${data.filename} in ${formatLatency(data.elapsed_ms)}`);
    } catch {
      showAlert("Upload failed", "Could not reach local /api/preview endpoint.");
    }
  }

  function downloadText(content, filename, mimeType) {
    const blob = new Blob([content], { type: mimeType });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function fileStem(name) {
    const clean = String(name || "vergedocs-export");
    const idx = clean.lastIndexOf(".");
    return idx > 0 ? clean.slice(0, idx) : clean;
  }

  function applyStoreModeUi() {
    document.documentElement.classList.add("vd-store-mode");
    document.documentElement.dataset.storeMode = "1";
    document.title = "VergeDocs Studio — Offline Multi-Format Document Workbench";
    const accentEl = document.getElementById("brand-accent");
    if (accentEl) accentEl.textContent = "Studio";
    const planPill = document.getElementById("plan-pill");
    if (planPill) planPill.hidden = true;
    const upgradeCta = document.getElementById("upgrade-cta");
    if (upgradeCta) upgradeCta.hidden = true;
    const railLabel = document.getElementById("rail-label");
    if (railLabel) railLabel.textContent = "7 Formats";

    // Policy 10.1.1 zero-overlap guard: hide .pub and IRS 1099 references inside VergeDocs Studio
    const pubPill = els.formatPills.querySelector('[data-format-id="pub"]');
    if (pubPill) pubPill.hidden = true;
    const dropSub = document.getElementById("drop-subtitle");
    if (dropSub) {
      dropSub.textContent =
        "Deterministic in-memory extraction for .xer, .vsdx, .ods, .odt, .odp, .rtf, .eml, .msg, .xps, .mpp, .mdb, and .wpd — zero cloud upload, zero retention.";
    }
    if (els.fileInput) {
      els.fileInput.setAttribute(
        "accept",
        ".xer,.vsdx,.ods,.odt,.odp,.rtf,.eml,.msg,.mbox,.xps,.oxps,.docx,.xlsx,.csv,.tsv,.mpp,.mdb,.accdb,.pst,.wpd"
      );
    }
  }

  async function tryAutoloadFile() {
    try {
      const resp = await fetch("/api/autoload", {
        method: "GET",
        headers: {
          Accept: "application/json",
          "X-VergeDocs-CSRF": getCsrfToken(),
        },
      });
      const data = await resp.json().catch(() => null);
      if (!resp.ok) {
        const err = data && data.error ? data.error : {};
        if (err.code === "format_excluded_in_store_edition") {
          showAlert(
            "Dedicated VergeDocs app required",
            err.message || "This format is handled by a dedicated VergeDocs app on Microsoft Store.",
            "info"
          );
        }
        return;
      }
      if (data && data.status === "ok") {
        applyPreviewResponse(data);
        showToast(`Opened ${data.filename} in ${formatLatency(data.elapsed_ms)}`);
      }
    } catch {
      // Ignore autoload errors gracefully
    }
  }

  async function hydrateFromApi() {
    try {
      const [healthResp, samplesResp, formatsResp] = await Promise.all([
        fetch("/api/health"),
        fetch("/api/samples"),
        fetch("/api/formats"),
      ]);
      let shouldAutoload = new URLSearchParams(window.location.search).get("autoload") === "1";
      if (healthResp.ok) {
        const hData = await healthResp.json();
        if (hData.msix_packaged) {
          applyStoreModeUi();
        }
        if (hData.autoload_available) {
          shouldAutoload = true;
        }
      }
      if (samplesResp.ok) {
        const sData = await samplesResp.json();
        if (Array.isArray(sData.samples) && sData.samples.length) {
          state.samples = sData.samples;
          renderSamplesGrid();
        }
      }
      if (formatsResp.ok) {
        const fData = await formatsResp.json();
        if (Array.isArray(fData.top8_formats)) {
          fData.top8_formats.forEach((grp) => {
            state.formatsById[grp.id] = grp;
          });
          selectFormatPill(state.selectedFormatId);
        }
      }
      if (shouldAutoload) {
        await tryAutoloadFile();
      }
    } catch {
      // Fall back gracefully to bundled static metadata
    }
  }

  function wireEvents() {
    els.brandHome.addEventListener("click", (e) => {
      e.preventDefault();
      state.doc = null;
      clearAlert();
      renderDocumentView();
    });

    els.btnDismissAlert.addEventListener("click", clearAlert);

    els.btnToggleInspector.addEventListener("click", () => {
      setInspectorOpen(!state.inspectorOpen);
    });

    els.btnCloseInspector.addEventListener("click", () => {
      setInspectorOpen(false);
    });

    els.formatPills.addEventListener("click", (event) => {
      const pill = event.target.closest(".vd-pill");
      if (!pill) return;
      selectFormatPill(pill.dataset.formatId);
    });

    els.btnChooseFile.addEventListener("click", () => els.fileInput.click());
    els.btnOpenAnother.addEventListener("click", () => els.fileInput.click());

    els.btnShowSamples.addEventListener("click", () => {
      state.doc = null;
      clearAlert();
      renderDocumentView();
    });

    els.fileInput.addEventListener("change", () => {
      const file = els.fileInput.files && els.fileInput.files[0];
      if (file) {
        previewUploadedFile(file);
        els.fileInput.value = "";
      }
    });

    // Drag-and-drop on dropzone and active canvas
    const dropTargets = [els.dropzone, els.documentState];
    dropTargets.forEach((zone) => {
      ["dragenter", "dragover"].forEach((evt) => {
        zone.addEventListener(evt, (e) => {
          e.preventDefault();
          e.stopPropagation();
          els.dropzone.classList.add("is-dragover");
        });
      });
      ["dragleave", "drop"].forEach((evt) => {
        zone.addEventListener(evt, (e) => {
          e.preventDefault();
          e.stopPropagation();
          els.dropzone.classList.remove("is-dragover");
        });
      });
      zone.addEventListener("drop", (e) => {
        const files = e.dataTransfer && e.dataTransfer.files;
        if (files && files[0]) {
          previewUploadedFile(files[0]);
        }
      });
    });

    els.tabs.forEach((btn) => {
      btn.addEventListener("click", () => setActiveTab(btn.dataset.tab));
    });

    els.btnExportMd.addEventListener("click", () => {
      if (!state.doc) return;
      downloadText(
        state.doc.markdown || "",
        `${fileStem(state.doc.filename)}.md`,
        "text/markdown; charset=utf-8"
      );
      showToast("Exported Markdown");
    });

    els.btnExportJson.addEventListener("click", () => {
      if (!state.doc) return;
      const text = els.jsonCode.textContent || JSON.stringify(state.doc, null, 2);
      downloadText(
        text,
        `${fileStem(state.doc.filename)}.json`,
        "application/json; charset=utf-8"
      );
      showToast("Exported JSON");
    });

    els.btnCopyActive.addEventListener("click", async () => {
      if (!state.doc) return;
      const text =
        state.activeTab === "markdown"
          ? state.doc.markdown || ""
          : els.jsonCode.textContent || "";
      try {
        await navigator.clipboard.writeText(text);
        showToast(state.activeTab === "markdown" ? "Copied Markdown" : "Copied JSON");
      } catch {
        showToast("Clipboard permission unavailable");
      }
    });
  }

  // Boot
  renderSamplesGrid();
  selectFormatPill("xer");
  setInspectorOpen(false);
  wireEvents();
  hydrateFromApi();
})();
