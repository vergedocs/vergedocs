"""VergeDocs 1099 Converter — Localhost Desktop UI (127.0.0.1, Zero SSN Cloud Uploads).

Zero-dependency local web desktop interface built on Python's stdlib
`http.server.ThreadingHTTPServer` bound strictly to `127.0.0.1` (plus optional
native Tkinter dialog launcher via `--tk`). Processes IRS Pub. 1220 FIRE files
100% in memory with zero external network calls and zero temporary files.

Visual palette:
    Deep Sovereign Pine  #081B14
    Deep Cypress         #103226
    Forest Steel         #2E5A44
    Emerald Signal       #34D399
    Brushed Silver       #D4DCE0
    Mineral White        #F6F8F7

Copyright (c) 2026 VergeDocs (https://vergedocs.com/tools/1099-converter/)
"""

from __future__ import annotations

import argparse
import base64
import hmac
import html
import json
import secrets
import sys
import threading
import urllib.parse
import webbrowser
import xml.etree.ElementTree as ET
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from fire_parser import (
    CORRECTED_QUARANTINE_FILENAME,
    FORM_BOX_DEFINITIONS,
    FORM_PRIMARY_WITHHOLDING_CODES,
    FireParseResult,
    format_currency,
    is_corrected_payee,
    mask_tin,
    parse_fire_text,
    render_corrected_quarantine_csv,
    render_iris_csv,
)
from iris_exchange import (
    IRIS_PORTAL_DEFAULT_MAX_PER_FILE,
    IRIS_PORTAL_MAX_PER_FILE,
    VERGEDOCS_XML_SCHEMA_PROFILE,
    IrisExchangeError,
    _build_fire_records_from_groups,
    package_iris_batches_zip,
    render_iris_portal_batches,
    render_iris_xml,
    safe_parse_xml,
)
from license_gate import (
    LicenseError,
    LicenseStatus,
    clear_saved_license,
    default_license_file_path,
    get_windows_store_runtime_error,
    is_msix_packaged,
    resolve_license_status,
    save_license_key,
)
from preflight import (
    DEFAULT_TARGET_TAX_YEAR,
    render_preflight_markdown,
    run_preflight_checks,
)

LOCALHOST = "127.0.0.1"
MAX_REQUEST_BYTES = 50 * 1024 * 1024  # 50 MiB local safety cap
PRODUCT_NAME = "VergeDocs 1099 Converter"
PRODUCT_VERSION = "1.0.0"

def _build_csp_header(script_nonce: str | None = None) -> str:
    """Build strict Content-Security-Policy with per-request script nonce and frame-ancestors 'none'."""
    script_src = f"'nonce-{script_nonce}'" if script_nonce else "'none'"
    return (
        "default-src 'none'; "
        "style-src 'unsafe-inline'; "
        f"script-src {script_src}; "
        "img-src 'self' data:; "
        "connect-src 'self'; "
        "base-uri 'none'; "
        "form-action 'self'; "
        "frame-ancestors 'none'"
    )


CSP_HEADER = _build_csp_header(None)

UI_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="vergedocs-csrf" content="__CSRF_TOKEN__">
  <title>VergeDocs 1099 Converter — Local IRS FIRE to IRIS</title>
  <style>
    :root {
      --pine: #081B14;
      --cypress: #103226;
      --steel: #2E5A44;
      --emerald: #34D399;
      --silver: #D4DCE0;
      --mineral: #F6F8F7;
      --white: #FFFFFF;
      --ink: #0F231C;
      --muted: #4C635A;
      --danger: #B91C1C;
      --danger-bg: #FEF2F2;
      --warn: #92400E;
      --warn-bg: #FFFBEB;
      --radius: 12px;
      --font-sans: "Segoe UI", -apple-system, BlinkMacSystemFont, "Helvetica Neue", Arial, sans-serif;
      --font-mono: "Cascadia Code", "Consolas", "SFMono-Regular", Menlo, monospace;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: var(--font-sans);
      background: var(--mineral);
      color: var(--ink);
      line-height: 1.5;
      -webkit-font-smoothing: antialiased;
    }
    .topbar {
      background: var(--pine);
      color: var(--mineral);
      border-bottom: 1px solid var(--steel);
      padding: 16px 28px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      flex-wrap: wrap;
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 12px;
      font-weight: 700;
      font-size: 17px;
      letter-spacing: -0.01em;
    }
    .brand-sub {
      color: var(--silver);
      font-weight: 400;
      font-size: 13px;
      margin-left: 6px;
    }
    .status-row {
      display: flex;
      align-items: center;
      gap: 10px;
      flex-wrap: wrap;
    }
    .pill {
      display: inline-flex;
      align-items: center;
      gap: 7px;
      padding: 6px 12px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 600;
      background: var(--cypress);
      border: 1px solid var(--steel);
      color: var(--silver);
    }
    .pill-dot {
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: var(--emerald);
      display: inline-block;
    }
    .pill-btn {
      cursor: pointer;
      color: var(--mineral);
      transition: border-color 0.15s ease, background 0.15s ease;
    }
    .pill-btn:hover {
      border-color: var(--emerald);
      background: #143D2F;
    }
    .wrap {
      max-width: 1120px;
      margin: 0 auto;
      padding: 28px 24px 56px;
    }
    .license-drawer {
      background: var(--cypress);
      color: var(--mineral);
      border: 1px solid var(--steel);
      border-radius: var(--radius);
      padding: 18px 20px;
      margin-bottom: 22px;
      display: none;
    }
    .license-drawer.open { display: block; }
    .license-drawer h3 {
      margin: 0 0 6px;
      font-size: 15px;
      color: var(--white);
    }
    .license-drawer p {
      margin: 0 0 12px;
      font-size: 13px;
      color: var(--silver);
    }
    .license-input-row {
      display: flex;
      gap: 10px;
      flex-wrap: wrap;
    }
    .license-input {
      flex: 1;
      min-width: 260px;
      padding: 10px 12px;
      border-radius: 8px;
      border: 1px solid var(--steel);
      background: var(--pine);
      color: var(--mineral);
      font-family: var(--font-mono);
      font-size: 12.5px;
    }
    .license-msg {
      margin-top: 10px;
      font-size: 12.5px;
      color: var(--emerald);
    }
    .license-msg.err { color: #FCA5A5; }
    .card {
      background: var(--white);
      border: 1px solid var(--silver);
      border-radius: var(--radius);
      padding: 24px;
      margin-bottom: 20px;
    }
    .dropzone {
      border: 2px dashed var(--steel);
      border-radius: var(--radius);
      background: var(--mineral);
      padding: 36px 24px;
      text-align: center;
      cursor: pointer;
      transition: border-color 0.15s ease, background 0.15s ease;
    }
    .dropzone.dragover {
      border-color: var(--emerald);
      background: #ECFDF5;
    }
    .dropzone h2 {
      margin: 0 0 6px;
      font-size: 19px;
      color: var(--pine);
    }
    .dropzone p {
      margin: 0 0 16px;
      font-size: 14px;
      color: var(--muted);
    }
    .btn {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 8px;
      padding: 10px 18px;
      border-radius: 8px;
      font-size: 14px;
      font-weight: 600;
      cursor: pointer;
      border: 1px solid transparent;
      transition: background 0.15s ease, border-color 0.15s ease;
    }
    .btn-primary {
      background: var(--pine);
      color: var(--mineral);
      border-color: var(--pine);
    }
    .btn-primary:hover { background: var(--cypress); }
    .btn-emerald {
      background: var(--emerald);
      color: var(--pine);
      border-color: var(--emerald);
    }
    .btn-emerald:hover { background: #2AC58C; }
    .btn-outline {
      background: var(--white);
      color: var(--pine);
      border-color: var(--steel);
    }
    .btn-outline:hover { background: var(--mineral); }
    .btn:disabled { opacity: 0.45; cursor: not-allowed; }
    .hidden { display: none !important; }
    .metrics {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
      gap: 14px;
      margin-bottom: 20px;
    }
    .metric {
      background: var(--pine);
      color: var(--mineral);
      border: 1px solid var(--steel);
      border-radius: 10px;
      padding: 14px 16px;
    }
    .metric-label {
      font-size: 11.5px;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--silver);
      margin-bottom: 4px;
    }
    .metric-val {
      font-size: 20px;
      font-weight: 700;
      font-family: var(--font-mono);
    }
    .metric-val.pass { color: var(--emerald); }
    .metric-val.fail { color: #FCA5A5; }
    .metric-sub {
      font-size: 12px;
      color: var(--silver);
      margin-top: 3px;
    }
    .action-bar {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 14px;
      flex-wrap: wrap;
      margin-bottom: 18px;
    }
    .btn-group {
      display: flex;
      gap: 10px;
      flex-wrap: wrap;
    }
    .banner {
      border-radius: 10px;
      padding: 14px 16px;
      font-size: 13.5px;
      margin-bottom: 18px;
      border: 1px solid;
    }
    .banner-preview {
      background: #F0FDF4;
      border-color: var(--steel);
      color: var(--pine);
    }
    .banner-error {
      background: var(--danger-bg);
      border-color: #FCA5A5;
      color: var(--danger);
    }
    .section-title {
      margin: 0 0 12px;
      font-size: 15px;
      font-weight: 700;
      color: var(--pine);
    }
    .table-wrap {
      overflow-x: auto;
      border: 1px solid var(--silver);
      border-radius: 10px;
    }
    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 13px;
    }
    th {
      background: var(--mineral);
      color: var(--pine);
      text-align: left;
      padding: 10px 12px;
      border-bottom: 1px solid var(--silver);
      white-space: nowrap;
      font-weight: 600;
    }
    td {
      padding: 9px 12px;
      border-bottom: 1px solid #E8EEEC;
      white-space: nowrap;
    }
    tr:last-child td { border-bottom: none; }
    .mono { font-family: var(--font-mono); }
    .num { text-align: right; font-family: var(--font-mono); }
    .badge-pass {
      display: inline-block;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 11.5px;
      font-weight: 700;
      background: #DCFCE7;
      color: #166534;
    }
    .badge-fail {
      display: inline-block;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 11.5px;
      font-weight: 700;
      background: #FEE2E2;
      color: #991B1B;
    }
    .issue-list {
      margin: 0;
      padding-left: 18px;
      font-size: 13px;
    }
    .issue-list li { margin-bottom: 5px; }
    footer {
      margin-top: 32px;
      text-align: center;
      font-size: 12.5px;
      color: var(--muted);
    }
  </style>
</head>
<body>
  <header class="topbar">
    <div class="brand">
      <svg width="26" height="26" viewBox="0 0 28 28" fill="none" aria-hidden="true">
        <path d="M4 6L14 23L24 6H19.4L14 15.6L8.6 6H4Z" fill="#D4DCE0"/>
        <polygon points="14,3 17.5,9 10.5,9" fill="#34D399"/>
      </svg>
      <span>VergeDocs 1099 Converter</span>
      <span class="brand-sub">IRS FIRE Pub. 1220 &rarr; IRIS CSV</span>
    </div>
    <div class="status-row">
      <span class="pill"><span class="pill-dot"></span>100% Localhost (127.0.0.1) &middot; 0 SSNs Uploaded</span>
      __MSIX_STORE_PILL_HTML__
      __LICENSE_TOGGLE_BTN_HTML__
    </div>
  </header>

  <main class="wrap">
    __STORE_DIAGNOSTIC_BANNER_HTML__
    __LICENSE_DRAWER_HTML__

    <section class="card">
      <div id="dropzone" class="dropzone" tabindex="0" role="button" aria-label="Select 750-byte IRS FIRE file">
        <h2>Select a 750-Byte IRS FIRE File</h2>
        <p>Drop a Publication 1220 <code>.txt</code>, <code>.fire</code>, <code>.1099</code>, or <code>.dat</code> file here or choose from your workstation. Supports 1099-NEC, 1099-MISC, 1099-INT, 1099-DIV, 1099-R, 1099-K, and 1099-B with Tax Year 2026 IRIS pre-flight, official 54-col IRIS CSV, 100-row portal batching, &amp; VergeDocs Exchange XML.</p>
        <input id="fileInput" type="file" accept=".txt,.fire,.1099,.dat,text/plain" class="hidden">
        <div class="btn-group" style="justify-content:center;">
          <button type="button" id="browseBtn" class="btn btn-primary">Choose FIRE File</button>
          <button type="button" id="loadSampleBtn" class="btn btn-outline">Load Built-In Sample FIRE File</button>
        </div>
      </div>
    </section>

    <section id="resultsArea" class="hidden">
      <div class="metrics" id="metricsGrid"></div>

      <div id="previewBanner" class="banner banner-preview hidden"></div>
      <div id="errorBanner" class="banner banner-error hidden"></div>

      <div class="card">
        <div class="action-bar">
          <div>
            <h3 class="section-title" style="margin-bottom:2px;" id="fileTitle">Conversion Ready</h3>
            <div style="font-size:13px;color:var(--muted);" id="fileSubtitle"></div>
          </div>
          <div class="btn-group">
            <button type="button" id="downloadCsvBtn" class="btn btn-primary">Download IRIS CSV</button>
            <button type="button" id="exportBatchesBtn" class="btn btn-emerald">Export 100-Row IRIS Portal Batches</button>
            <button type="button" id="exportXmlBtn" class="btn btn-outline">Export VergeDocs Exchange XML</button>
            <button type="button" id="runPreflightBtn" class="btn btn-outline">Run IRS Pre-Flight Check</button>
          </div>
        </div>

        <div id="batchBanner" class="banner banner-preview hidden"></div>
        <div id="xmlPanel" class="hidden" style="margin-bottom:20px;padding:14px 16px;border:1px solid var(--silver);border-radius:10px;background:var(--mineral);">
          <div style="font-size:13.5px;margin-bottom:8px;" id="xmlSummary"></div>
          <pre id="xmlPreview" style="margin:0;max-height:220px;overflow:auto;padding:12px;border-radius:8px;background:var(--pine);color:var(--silver);font-family:var(--font-mono);font-size:12px;"></pre>
        </div>

        <div id="preflightPanel" class="hidden" style="margin-bottom:22px;padding:16px 18px;border:1px solid var(--silver);border-radius:10px;background:var(--mineral);">
          <div class="action-bar" style="margin-bottom:10px;">
            <div>
              <h4 class="section-title" style="margin-bottom:2px;" id="preflightHeading">IRS IRIS Pre-Flight Check (Tax Year 2026)</h4>
              <div style="font-size:12.5px;color:var(--muted);" id="preflightSummary"></div>
            </div>
            <div class="btn-group">
              <button type="button" id="downloadPreflightMdBtn" class="btn btn-outline">Download Pre-Flight (.md)</button>
              <button type="button" id="downloadPreflightJsonBtn" class="btn btn-outline">Download Pre-Flight (.json)</button>
            </div>
          </div>
          <div id="preflightIssues"></div>
        </div>

        <div class="action-bar" style="margin-bottom:10px;">
          <h4 class="section-title" style="margin:0;">Payer Control Tie-Out (Sum of B-Records vs. C-Record)</h4>
          <button type="button" id="downloadJsonBtn" class="btn btn-outline" style="padding:6px 12px;font-size:12.5px;">Download Tie-Out Report (.json)</button>
        </div>
        <div class="table-wrap" style="margin-bottom:22px;">
          <table>
            <thead>
              <tr>
                <th>Form</th>
                <th>Payer</th>
                <th>Payees (B / C)</th>
                <th>Box</th>
                <th class="num">Sum of B-Records</th>
                <th class="num">C-Record Control</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody id="tieOutBody"></tbody>
          </table>
        </div>

        <h4 class="section-title" id="payeeTableHeading">Exported Payees</h4>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Form</th>
                <th>Recipient Name</th>
                <th>TIN</th>
                <th>City / State</th>
                <th>ZIP (Text)</th>
                <th>Account #</th>
                <th class="num" id="primaryColHeader">Primary Box</th>
                <th class="num" id="withholdingColHeader">Fed Tax Withheld</th>
              </tr>
            </thead>
            <tbody id="payeeBody"></tbody>
          </table>
        </div>
      </div>
    </section>

    <footer>
      __FOOTER_LINE__<br>
      Independent local file-conversion utility — not affiliated with or endorsed by the IRS.
    </footer>
  </main>

  <script nonce="__SCRIPT_NONCE__">
    (function () {
      const CSRF_TOKEN = "__CSRF_TOKEN__";
      let currentLicenseKey = "";
      let isMsixStore = __IS_MSIX_STORE__;
      let currentFileName = "";
      let currentFileText = "";
      let lastResponse = null;
      let lastPreflight = null;
      let activeRequestId = 0;

      function setExportButtonsEnabled(enabled) {
        downloadCsvBtn.disabled = !enabled;
        exportBatchesBtn.disabled = !enabled;
        exportXmlBtn.disabled = !enabled;
        runPreflightBtn.disabled = !enabled;
        downloadJsonBtn.disabled = !enabled;
      }

      function resetForNewSelection(nextName) {
        activeRequestId += 1;
        currentFileName = nextName || "";
        currentFileText = "";
        lastResponse = null;
        lastPreflight = null;
        setExportButtonsEnabled(false);
        batchBanner.classList.add("hidden");
        xmlPanel.classList.add("hidden");
        preflightPanel.classList.add("hidden");
        errorBanner.classList.add("hidden");
        return activeRequestId;
      }

      function apiHeaders(includeJson) {
        const h = { "X-VergeDocs-CSRF": CSRF_TOKEN };
        if (includeJson) h["Content-Type"] = "application/json";
        return h;
      }

      const dropzone = document.getElementById("dropzone");
      const fileInput = document.getElementById("fileInput");
      const browseBtn = document.getElementById("browseBtn");
      const loadSampleBtn = document.getElementById("loadSampleBtn");
      const msixStorePill = document.getElementById("msixStorePill");
      const storeDiagnosticBanner = document.getElementById("storeDiagnosticBanner");
      const licenseToggleBtn = document.getElementById("licenseToggleBtn");
      const licenseDrawer = document.getElementById("licenseDrawer");
      const licenseInput = document.getElementById("licenseInput");
      const verifyLicenseBtn = document.getElementById("verifyLicenseBtn");
      const clearLicenseBtn = document.getElementById("clearLicenseBtn");
      const licenseMessage = document.getElementById("licenseMessage");
      const resultsArea = document.getElementById("resultsArea");
      const metricsGrid = document.getElementById("metricsGrid");
      const previewBanner = document.getElementById("previewBanner");
      const errorBanner = document.getElementById("errorBanner");
      const batchBanner = document.getElementById("batchBanner");
      const xmlPanel = document.getElementById("xmlPanel");
      const xmlSummary = document.getElementById("xmlSummary");
      const xmlPreview = document.getElementById("xmlPreview");
      const preflightPanel = document.getElementById("preflightPanel");
      const preflightHeading = document.getElementById("preflightHeading");
      const preflightSummary = document.getElementById("preflightSummary");
      const preflightIssues = document.getElementById("preflightIssues");
      const fileTitle = document.getElementById("fileTitle");
      const fileSubtitle = document.getElementById("fileSubtitle");
      const tieOutBody = document.getElementById("tieOutBody");
      const payeeBody = document.getElementById("payeeBody");
      const payeeTableHeading = document.getElementById("payeeTableHeading");
      const primaryColHeader = document.getElementById("primaryColHeader");
      const withholdingColHeader = document.getElementById("withholdingColHeader");
      const downloadCsvBtn = document.getElementById("downloadCsvBtn");
      const exportBatchesBtn = document.getElementById("exportBatchesBtn");
      const exportXmlBtn = document.getElementById("exportXmlBtn");
      const runPreflightBtn = document.getElementById("runPreflightBtn");
      const downloadPreflightMdBtn = document.getElementById("downloadPreflightMdBtn");
      const downloadPreflightJsonBtn = document.getElementById("downloadPreflightJsonBtn");
      const downloadJsonBtn = document.getElementById("downloadJsonBtn");

      function esc(val) {
        return String(val == null ? "" : val)
          .replace(/&/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;")
          .replace(/"/g, "&quot;");
      }

      function applyLicenseUi(status, storeRuntimeError) {
        if (status && status.licensed && status.msix_store) {
          isMsixStore = true;
          if (msixStorePill) {
            msixStorePill.classList.remove("hidden");
            msixStorePill.innerHTML = '<span class="pill-dot"></span>Microsoft Store Edition &middot; Unlimited';
          }
          if (storeDiagnosticBanner) {
            storeDiagnosticBanner.classList.add("hidden");
            storeDiagnosticBanner.innerHTML = "";
          }
          if (licenseToggleBtn) licenseToggleBtn.classList.add("hidden");
          if (licenseDrawer) {
            licenseDrawer.classList.remove("open");
            licenseDrawer.classList.add("hidden");
          }
          previewBanner.classList.add("hidden");
          return;
        }
        if (isMsixStore) {
          storeRuntimeError = storeRuntimeError || "No active, non-trial Store license was verified.";
          if (msixStorePill) {
            msixStorePill.classList.remove("hidden");
            msixStorePill.innerHTML = '<span class="pill-dot"></span>Microsoft Store &middot; Verification Unavailable';
          }
          if (storeDiagnosticBanner) {
            storeDiagnosticBanner.classList.remove("hidden");
            storeDiagnosticBanner.innerHTML =
              "<strong>Microsoft Store License Verification Error:</strong> " +
              esc(storeRuntimeError) +
              " Your Microsoft Store entitlement could not be verified on this installation, so export is temporarily limited to Free Preview. " +
              "Please repair or reinstall from Microsoft Store Library, or contact <strong>support@vergedocs.com</strong> for assistance.";
          }
          return;
        }
        if (!licenseToggleBtn) return;
        if (status && status.licensed) {
          const tierLabel = status.tier === "firm" ? "Practice/Firm" : "Standard";
          licenseToggleBtn.textContent = "Licensed: " + tierLabel + " (" + status.org + ")";
        } else {
          licenseToggleBtn.textContent = "__DEFAULT_LICENSE_LABEL__";
        }
      }

      if (licenseToggleBtn && licenseDrawer) {
        licenseToggleBtn.addEventListener("click", () => {
          if (!isMsixStore) licenseDrawer.classList.toggle("open");
        });
      }

      browseBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        fileInput.click();
      });

      loadSampleBtn.addEventListener("click", async (e) => {
        e.stopPropagation();
        const reqId = resetForNewSelection("vergedocs_sample_ty2026_1099_nec.txt");
        try {
          const resp = await fetch("/api/sample", {
            method: "GET",
            headers: apiHeaders(false)
          });
          const data = await resp.json();
          if (reqId !== activeRequestId) return;
          if (!resp.ok || !data.content) {
            resultsArea.classList.remove("hidden");
            errorBanner.classList.remove("hidden");
            errorBanner.innerHTML = "<strong>Error:</strong> " + esc(data.error || "Could not load sample FIRE file.");
            return;
          }
          currentFileName = data.filename || "vergedocs_sample_ty2026_1099_nec.txt";
          currentFileText = data.content;
          await runConvert(reqId, currentFileName, currentFileText);
        } catch (err) {
          if (reqId !== activeRequestId) return;
          resultsArea.classList.remove("hidden");
          errorBanner.classList.remove("hidden");
          errorBanner.innerHTML = "<strong>Error:</strong> Local server error loading built-in sample.";
        }
      });

      dropzone.addEventListener("click", () => fileInput.click());
      dropzone.addEventListener("dragover", (e) => {
        e.preventDefault();
        dropzone.classList.add("dragover");
      });
      dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
      dropzone.addEventListener("drop", (e) => {
        e.preventDefault();
        dropzone.classList.remove("dragover");
        if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
          handleFile(e.dataTransfer.files[0]);
        }
      });

      fileInput.addEventListener("change", () => {
        if (fileInput.files && fileInput.files.length > 0) {
          handleFile(fileInput.files[0]);
        }
      });

      if (verifyLicenseBtn && licenseInput && licenseMessage) {
        verifyLicenseBtn.addEventListener("click", async () => {
          const key = licenseInput.value.trim();
          licenseMessage.className = "license-msg";
          if (!key) {
            licenseMessage.className = "license-msg err";
            licenseMessage.textContent = "Paste a vd_1099_v1 license key first.";
            return;
          }
          try {
            const resp = await fetch("/api/license/verify", {
              method: "POST",
              headers: apiHeaders(true),
              body: JSON.stringify({ license_key: key })
            });
            const data = await resp.json();
            if (!resp.ok || !data.valid) {
              licenseMessage.className = "license-msg err";
              licenseMessage.textContent = data.error || "License verification failed.";
              return;
            }
            currentLicenseKey = key;
            applyLicenseUi(data.status);
            licenseMessage.textContent = "Verified offline (Ed25519) & saved locally: " + data.status.org + " — unlimited unmasked exports enabled.";
            if (currentFileText) {
              await runConvert();
            }
          } catch (err) {
            licenseMessage.className = "license-msg err";
            licenseMessage.textContent = "Local server error verifying license.";
          }
        });
      }

      if (clearLicenseBtn && licenseInput && licenseMessage) {
        clearLicenseBtn.addEventListener("click", async () => {
          currentLicenseKey = "";
          licenseInput.value = "";
          try {
            await fetch("/api/license/clear", {
              method: "POST",
              headers: apiHeaders(true),
              body: JSON.stringify({})
            });
          } catch (err) { /* ignore */ }
          applyLicenseUi({ licensed: false, msix_store: false });
          licenseMessage.className = "license-msg";
          licenseMessage.textContent = "Switched to Free Preview mode (first 3 payees, masked TINs).";
          if (currentFileText) {
            await runConvert();
          }
        });
      }

      function handleFile(file) {
        const reqId = resetForNewSelection(file.name);
        const boundName = file.name;
        const reader = new FileReader();
        reader.onload = async () => {
          if (reqId !== activeRequestId) return;
          const text = reader.result || "";
          currentFileName = boundName;
          currentFileText = text;
          await runConvert(reqId, boundName, text);
        };
        reader.onerror = () => {
          if (reqId !== activeRequestId) return;
          lastResponse = null;
          setExportButtonsEnabled(false);
          resultsArea.classList.remove("hidden");
          errorBanner.classList.remove("hidden");
          errorBanner.innerHTML = "<strong>Error:</strong> Failed reading selected local file.";
        };
        reader.readAsText(file, "ISO-8859-1");
      }

      async function runConvert(existingReqId, explicitName, explicitText) {
        const reqId = existingReqId || (++activeRequestId);
        const boundName = explicitName !== undefined ? explicitName : currentFileName;
        const boundText = explicitText !== undefined ? explicitText : currentFileText;
        lastResponse = null;
        lastPreflight = null;
        setExportButtonsEnabled(false);
        xmlPanel.classList.add("hidden");
        const resp = await fetch("/api/convert", {
          method: "POST",
          headers: apiHeaders(true),
          body: JSON.stringify({
            filename: boundName,
            content: boundText,
            license_key: currentLicenseKey || null
          })
        });
        const data = await resp.json();
        if (reqId !== activeRequestId) return;
        if (!resp.ok) {
          lastResponse = null;
          setExportButtonsEnabled(false);
          resultsArea.classList.remove("hidden");
          errorBanner.classList.remove("hidden");
          errorBanner.innerHTML = "<strong>Error:</strong> " + esc(data.error || "Conversion failed.");
          return;
        }
        data._boundFileName = boundName;
        data._boundFileText = boundText;
        data._reqId = reqId;
        lastResponse = data;
        setExportButtonsEnabled(true);
        if (data.license) applyLicenseUi(data.license);
        renderResults(data);
      }

      function renderResults(data) {
        resultsArea.classList.remove("hidden");
        const rep = data.report;
        const rc = rep.record_counts || {};
        const exp = rep.export || {};
        const amtCols = data.amount_columns || {
          primary_label: "Primary Box",
          withholding_label: "Box 4 Fed Withheld",
          primary_total_cents: 0,
          withholding_total_cents: 0
        };

        function fmtUSD(cents) {
          const sign = cents < 0 ? "-$" : "$";
          const abs = Math.abs(cents);
          return sign + Math.floor(abs / 100).toLocaleString("en-US") + "." + String(abs % 100).padStart(2, "0");
        }

        primaryColHeader.textContent = amtCols.primary_label;
        withholdingColHeader.textContent = amtCols.withholding_label;

        metricsGrid.innerHTML = [
          `<div class="metric"><div class="metric-label">Control Tie-Out</div><div class="metric-val ${rep.tie_out_passed ? "pass" : "fail"}">${rep.tie_out_passed ? "PASS" : "FAIL"}</div><div class="metric-sub">${rep.errors.length} error(s), ${rep.warnings.length} warning(s)</div></div>`,
          `<div class="metric"><div class="metric-label">Records Parsed</div><div class="metric-val">${rc.total || 0}</div><div class="metric-sub">T:${rc.T||0} A:${rc.A||0} B:${rc.B||0} C:${rc.C||0} K:${rc.K||0} F:${rc.F||0}</div></div>`,
          `<div class="metric"><div class="metric-label">${esc(amtCols.primary_label)} Total</div><div class="metric-val">${fmtUSD(amtCols.primary_total_cents || 0)}</div><div class="metric-sub">Sum of B-records (cents exact)</div></div>`,
          `<div class="metric"><div class="metric-label">${esc(amtCols.withholding_label)}</div><div class="metric-val">${fmtUSD(amtCols.withholding_total_cents || 0)}</div><div class="metric-sub">Exporting ${exp.payees_exported} of ${exp.payees_in_file} payees</div></div>`
        ].join("");

        if (exp.mode === "preview") {
          previewBanner.classList.remove("hidden");
          previewBanner.innerHTML =
            "<strong>Free Preview Mode:</strong> Full-file reconciliation verified all " +
            esc(exp.payees_in_file) +
            " payee(s) locally. CSV export is capped at the first <strong>" +
            esc(exp.payees_exported) +
            " payees</strong> with <strong>masked TINs</strong>." +
            (isMsixStore ? "" : " Click the License button above to unlock unlimited unmasked IRIS CSV export.__WEB_PRICING_SUFFIX__");
        } else {
          previewBanner.classList.add("hidden");
        }

        if (rep.errors && rep.errors.length > 0) {
          errorBanner.classList.remove("hidden");
          const items = rep.errors.map((e) => `<li>Line ${esc(e.line)} [${esc(e.code)}]: ${esc(e.message)}</li>`).join("");
          errorBanner.innerHTML = "<strong>Validation Issues Found:</strong><ul class='issue-list'>" + items + "</ul>";
        } else {
          errorBanner.classList.add("hidden");
        }

        fileTitle.textContent = rep.source_file;
        fileSubtitle.textContent =
          (exp.mode === "licensed" ? "Licensed Export (Unmasked TINs)" : "Free Preview Export (Masked TINs, Max 3 Payees)") +
          " · Leading zeros preserved on TINs, ZIPs, and Account Numbers";

        const tieRows = [];
        (rep.payers || []).forEach((p) => {
          Object.values(p.box_tie_outs || {}).forEach((b) => {
            tieRows.push(
              `<tr>` +
              `<td class="mono">${esc(p.form_type)}</td>` +
              `<td>${esc(p.payer_name)}</td>` +
              `<td class="mono">${esc(p.b_record_count)} / ${esc(p.c_record_payee_count)}</td>` +
              `<td>${esc(b.box_label)}</td>` +
              `<td class="num">${esc(b.computed_formatted)}</td>` +
              `<td class="num">${esc(b.control_total_formatted)}</td>` +
              `<td><span class="${b.passed ? "badge-pass" : "badge-fail"}">${b.passed ? "PASS" : "MISMATCH"}</span></td>` +
              `</tr>`
            );
          });
        });
        tieOutBody.innerHTML = tieRows.join("") || `<tr><td colspan="7">No payer records found.</td></tr>`;

        const previewRows = data.preview_rows || [];
        payeeTableHeading.textContent =
          "Exported Payees (" + exp.payees_exported + " of " + exp.payees_in_file +
          (exp.tins_masked ? " — TINs Masked" : " — Full Unmasked") + ")";

        payeeBody.innerHTML = previewRows.map((r) =>
          `<tr>` +
          `<td class="mono">${esc(r.form_type)}</td>` +
          `<td>${esc(r.recipient_name)}</td>` +
          `<td class="mono">${esc(r.recipient_tin)}</td>` +
          `<td>${esc(r.city)}, ${esc(r.state)}</td>` +
          `<td class="mono">${esc(r.zip_code)}</td>` +
          `<td class="mono">${esc(r.account_number)}</td>` +
          `<td class="num">${esc(r.primary_amount != null ? r.primary_amount : r.box_1)}</td>` +
          `<td class="num">${esc(r.withholding_amount != null ? r.withholding_amount : r.box_4)}</td>` +
          `</tr>`
        ).join("") || `<tr><td colspan="8">No payee rows parsed.</td></tr>`;
      }

      function triggerDownload(filename, text, mime) {
        const blob = new Blob([text], { type: mime });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);
      }

      function triggerBinaryDownload(filename, b64, mime) {
        const bin = atob(b64);
        const bytes = new Uint8Array(bin.length);
        for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
        const blob = new Blob([bytes], { type: mime });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);
      }

      downloadCsvBtn.addEventListener("click", () => {
        if (!lastResponse || lastResponse._reqId !== activeRequestId) return;
        const stem = (lastResponse._boundFileName || "irs_fire_1099").replace(/\.[^.]+$/, "");
        triggerDownload(stem + "_iris.csv", lastResponse.csv, "text/csv;charset=utf-8");
      });

      exportBatchesBtn.addEventListener("click", async () => {
        if (!lastResponse || lastResponse._reqId !== activeRequestId) return;
        const reqId = activeRequestId;
        const boundName = lastResponse._boundFileName || currentFileName;
        const boundText = lastResponse._boundFileText || currentFileText;
        const resp = await fetch("/api/iris-batches", {
          method: "POST",
          headers: apiHeaders(true),
          body: JSON.stringify({
            filename: boundName,
            content: boundText,
            license_key: currentLicenseKey || null
          })
        });
        const data = await resp.json();
        if (reqId !== activeRequestId) return;
        if (!resp.ok) {
          batchBanner.classList.remove("hidden");
          batchBanner.innerHTML = "<strong>Batch Export Error:</strong> " + esc(data.error || "Failed.");
          return;
        }
        const m = data.manifest || {};
        batchBanner.classList.remove("hidden");
        const qNote = m.quarantined_corrected_count
          ? " · Quarantined <strong>" + esc(m.quarantined_corrected_count) + " Corrected (G/C)</strong> return(s) to <code>" + esc(m.quarantined_corrected_file) + "</code>."
          : "";
        batchBanner.innerHTML =
          "<strong>100-Row IRIS Portal Batches Ready:</strong> Generated <strong>" +
          esc(m.total_batches) + " CSV file(s)</strong> (" + esc(m.total_returns) +
          " returns, max " + esc(m.iris_portal_limit_per_file) +
          "/file) + <code>batch_manifest.json</code>" + qNote;
        const stem = (boundName || "irs_fire_1099").replace(/\.[^.]+$/, "");
        triggerBinaryDownload(stem + "_iris_portal_batches.zip", data.zip_base64, "application/zip");
      });

      exportXmlBtn.addEventListener("click", async () => {
        if (!lastResponse || lastResponse._reqId !== activeRequestId) return;
        const reqId = activeRequestId;
        const boundName = lastResponse._boundFileName || currentFileName;
        const boundText = lastResponse._boundFileText || currentFileText;
        const resp = await fetch("/api/export-xml", {
          method: "POST",
          headers: apiHeaders(true),
          body: JSON.stringify({
            filename: boundName,
            content: boundText,
            license_key: currentLicenseKey || null
          })
        });
        const data = await resp.json();
        if (reqId !== activeRequestId) return;
        if (!resp.ok) {
          errorBanner.classList.remove("hidden");
          errorBanner.innerHTML = "<strong>XML Export Error:</strong> " + esc(data.error || "Failed.");
          return;
        }
        const vs = data.validation_summary || {};
        xmlPanel.classList.remove("hidden");
        xmlSummary.innerHTML =
          "<strong>VergeDocs Exchange XML Exported:</strong> " +
          `<span class="${data.well_formed ? "badge-pass" : "badge-fail"}">${data.well_formed ? "WELL-FORMED XML" : "INVALID"}</span> ` +
          esc(vs.return_count) + " return(s) across " + esc(vs.payer_count) + " payer(s) (" +
          esc((vs.form_types || []).join(", ")) + ") · " + esc(data.schema_note || "");
        const lines = String(data.xml || "").split("\n");
        xmlPreview.textContent = lines.slice(0, 35).join("\n") + (lines.length > 35 ? "\n... (" + lines.length + " total lines)" : "");
        const stem = (boundName || "irs_fire_1099").replace(/\.[^.]+$/, "");
        triggerDownload(stem + "_vergedocs_exchange.xml", data.xml, "application/xml;charset=utf-8");
      });

      runPreflightBtn.addEventListener("click", async () => {
        if (!lastResponse || lastResponse._reqId !== activeRequestId) return;
        const reqId = activeRequestId;
        const boundName = lastResponse._boundFileName || currentFileName;
        const boundText = lastResponse._boundFileText || currentFileText;
        const resp = await fetch("/api/preflight", {
          method: "POST",
          headers: apiHeaders(true),
          body: JSON.stringify({
            filename: boundName,
            content: boundText,
            license_key: currentLicenseKey || null
          })
        });
        const data = await resp.json();
        if (reqId !== activeRequestId) return;
        if (!resp.ok) {
          errorBanner.classList.remove("hidden");
          errorBanner.innerHTML = "<strong>Pre-Flight Error:</strong> " + esc(data.error || "Failed.");
          return;
        }
        data._boundFileName = boundName;
        data._reqId = reqId;
        lastPreflight = data;
        const pf = data.preflight || {};
        preflightPanel.classList.remove("hidden");
        preflightHeading.innerHTML =
          "IRS IRIS Pre-Flight Check (Tax Year " + esc(pf.target_tax_year) + ") &nbsp; " +
          `<span class="${pf.ready_to_file ? "badge-pass" : "badge-fail"}">${pf.ready_to_file ? "READY TO FILE" : "ACTION REQUIRED"}</span>`;
        preflightSummary.textContent =
          pf.error_count + " error(s), " + pf.warning_count + " warning(s) · Total Box Amount: " +
          pf.total_box_amount_formatted + " · " + pf.irs_portal_batches_required + " IRIS Portal batch(es) required";

        const chunks = [];
        if (pf.errors && pf.errors.length > 0) {
          const items = pf.errors.map((e) => `<li><strong>Line ${esc(e.line)} [${esc(e.code)}]:</strong> ${esc(e.message)}</li>`).join("");
          chunks.push(`<div class="banner banner-error" style="margin-bottom:10px;"><strong>Blocking Rejections:</strong><ul class="issue-list">${items}</ul></div>`);
        } else {
          chunks.push(`<div class="banner banner-preview" style="margin-bottom:10px;"><strong>All IRS Pre-Flight Checks Passed:</strong> Zero TIN, state, address, amount, or Tax Year ${esc(pf.target_tax_year)} blockers detected.</div>`);
        }
        if (pf.warnings && pf.warnings.length > 0) {
          const witems = pf.warnings.map((w) => `<li><strong>Line ${esc(w.line)} [${esc(w.code)}]:</strong> ${esc(w.message)}</li>`).join("");
          chunks.push(`<div style="padding:10px 14px;border-radius:8px;background:var(--warn-bg);color:var(--warn);font-size:13px;"><strong>Warnings:</strong><ul class="issue-list">${witems}</ul></div>`);
        }
        preflightIssues.innerHTML = chunks.join("");
      });

      downloadPreflightMdBtn.addEventListener("click", () => {
        if (!lastPreflight || lastPreflight._reqId !== activeRequestId) return;
        const stem = (lastPreflight._boundFileName || "irs_fire_1099").replace(/\.[^.]+$/, "");
        triggerDownload(stem + "_preflight.md", lastPreflight.markdown, "text/markdown;charset=utf-8");
      });

      downloadPreflightJsonBtn.addEventListener("click", () => {
        if (!lastPreflight || lastPreflight._reqId !== activeRequestId) return;
        const stem = (lastPreflight._boundFileName || "irs_fire_1099").replace(/\.[^.]+$/, "");
        triggerDownload(
          stem + "_preflight.json",
          JSON.stringify(lastPreflight.preflight, null, 2) + "\n",
          "application/json;charset=utf-8"
        );
      });

      downloadJsonBtn.addEventListener("click", () => {
        if (!lastResponse || lastResponse._reqId !== activeRequestId) return;
        const stem = (lastResponse._boundFileName || "irs_fire_1099").replace(/\.[^.]+$/, "");
        triggerDownload(
          stem + "_reconciliation.json",
          JSON.stringify(lastResponse.report, null, 2) + "\n",
          "application/json;charset=utf-8"
        );
      });

      // Bootstrap initial license status (persisted key or Microsoft Store MSIX) & preloaded file if provided
      (async function bootstrap() {
        try {
          const resp = await fetch("/api/bootstrap", {
            method: "GET",
            headers: apiHeaders(false)
          });
          if (!resp.ok) throw new Error("License status unavailable");
          const boot = await resp.json();
          if (!lastResponse) applyLicenseUi(boot.license, boot.store_runtime_error || null);
          if (boot.initial_file && boot.initial_file.content) {
            currentFileName = boot.initial_file.filename || "fire_input.txt";
            currentFileText = boot.initial_file.content;
            await runConvert();
          }
        } catch (err) {
          if (isMsixStore && !lastResponse) applyLicenseUi(null, "License status unavailable.");
        }
      })();
    })();
  </script>
</body>
</html>
"""


_ALLOWED_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
CSRF_HEADER_NAME = "X-VergeDocs-CSRF"
BUILTIN_SAMPLE_FILENAME = "vergedocs_sample_ty2026_1099_nec.txt"


def build_builtin_sample_fire() -> str:
    """Build a valid, self-contained multi-payee Tax Year 2026 Pub. 1220 FIRE sample file offline.

    Zero external files required — lets desktop & Microsoft Store reviewers verify
    parsing, control tie-out, pre-flight validation, CSV/XML export, and 100-row batching immediately.
    """
    payees = [
        {
            "tax_year": "2026",
            "corrected": " ",
            "name_control": "NORT",
            "tin_type": "1",
            "payee_tin": "234567891",
            "account_number": "VEND-2026-001",
            "payee_name": "NORTHSTAR CIVIL SURVEY LLC",
            "payee_name_2": "ATTN ACCOUNTS RECEIVABLE",
            "payee_address": "410 CONGRESS ST STE 400",
            "payee_city": "BOSTON",
            "payee_state": "MA",
            "payee_zip": "02108",
            "amounts_cents": {"1": 4850000, "4": 0},
        },
        {
            "tax_year": "2026",
            "corrected": " ",
            "name_control": "CONT",
            "tin_type": "2",
            "payee_tin": "234567892",
            "account_number": "CONT-2026-002",
            "payee_name": "CONTRACTOR ONE",
            "payee_name_2": "",
            "payee_address": "84 FEDERAL ST",
            "payee_city": "HOBOKEN",
            "payee_state": "NJ",
            "payee_zip": "07030",
            "amounts_cents": {"1": 1940050, "4": 465612},
        },
        {
            "tax_year": "2026",
            "corrected": " ",
            "name_control": "CONT",
            "tin_type": "2",
            "payee_tin": "234567893",
            "account_number": "CONT-2026-003",
            "payee_name": "CONTRACTOR TWO",
            "payee_name_2": "",
            "payee_address": "19 STATE ST",
            "payee_city": "HARTFORD",
            "payee_state": "CT",
            "payee_zip": "06103",
            "amounts_cents": {"1": 1485000, "4": 0},
        },
        {
            "tax_year": "2026",
            "corrected": " ",
            "name_control": "PINE",
            "tin_type": "1",
            "payee_tin": "345678901",
            "account_number": "VEND-2026-004",
            "payee_name": "PINECREST GEOTECH SERVICES INC",
            "payee_name_2": "",
            "payee_address": "88 COMMERCIAL ST",
            "payee_city": "PORTLAND",
            "payee_state": "ME",
            "payee_zip": "04101",
            "amounts_cents": {"1": 2745000, "4": 0},
        },
        {
            "tax_year": "2026",
            "corrected": " ",
            "name_control": "CONT",
            "tin_type": "2",
            "payee_tin": "234567894",
            "account_number": "CONT-2026-005",
            "payee_name": "CONTRACTOR THREE",
            "payee_name_2": "",
            "payee_address": "300 ELM ST",
            "payee_city": "MANCHESTER",
            "payee_state": "NH",
            "payee_zip": "03101",
            "amounts_cents": {"1": 1890000, "4": 120000},
        },
    ]
    return _build_fire_records_from_groups(
        tax_year="2026",
        transmitter_tin="123456781",
        tcc="00001",
        transmitter_name="MERIDIAN INDUSTRIAL HOLDINGS INC",
        company_name="MERIDIAN INDUSTRIAL HOLDINGS INC",
        company_address="100 SUMMER ST STE 1200",
        company_city="BOSTON",
        company_state="MA",
        company_zip="02116",
        test_file=False,
        groups=[
            {
                "tax_year": "2026",
                "form_type": "1099-NEC",
                "payer_tin": "123456780",
                "payer_name_control": "MERI",
                "payer_name": "MERIDIAN INDUSTRIAL HOLDINGS INC",
                "payer_name_2": "",
                "payer_address": "100 SUMMER ST STE 1200",
                "payer_city": "BOSTON",
                "payer_state": "MA",
                "payer_zip": "02116",
                "payer_phone": "6175550199",
                "payees": payees,
            }
        ],
    )


def _is_allowed_host_header(host_header: str | None, expected_port: int | None = None) -> bool:
    """Block DNS rebinding by requiring a valid loopback Host header matching the bound port."""
    if not host_header or not host_header.strip():
        return False
    raw = host_header.strip().lower()
    if raw.startswith("["):
        end = raw.find("]")
        if end == -1:
            return False
        hostname = raw[1:end]
        rest = raw[end + 1 :]
        if not rest:
            port = 80
        elif rest.startswith(":") and rest[1:].isdigit():
            port = int(rest[1:])
        else:
            return False
    else:
        if ":" in raw:
            hostname, port_str = raw.rsplit(":", 1)
            if not port_str.isdigit():
                return False
            port = int(port_str)
        else:
            hostname = raw
            port = 80

    if hostname not in _ALLOWED_LOCAL_HOSTS:
        return False
    if expected_port is not None and port != expected_port:
        return False
    return True


def _is_allowed_origin_header(origin_header: str | None, expected_port: int) -> bool:
    """Allow absent Origin (non-browser/CLI) or same-origin localhost http://127.0.0.1:<port>."""
    if not origin_header or not origin_header.strip():
        return True
    raw = origin_header.strip()
    if raw.lower() == "null":
        return False
    try:
        parsed = urllib.parse.urlparse(raw)
        port = parsed.port if parsed.port is not None else 80
    except ValueError:
        return False
    if parsed.scheme != "http":
        return False
    if (parsed.hostname or "").lower() not in _ALLOWED_LOCAL_HOSTS:
        return False
    return port == expected_port


_LICENSE_TOGGLE_BTN_HTML = (
    '<button type="button" id="licenseToggleBtn" class="pill pill-btn">'
    "License: Free Preview (3 Payees)</button>"
)

_LICENSE_DRAWER_HTML = (
    '<section id="licenseDrawer" class="license-drawer" aria-label="Offline License Key">\n'
    "      <h3>Offline Ed25519 License Activation</h3>\n"
    "      <p>Paste your <code>vd_1099_v1.&lt;payload&gt;.&lt;sig&gt;</code> key to unlock unlimited payees "
    "and unmasked 9-digit TINs. Verified 100% locally — zero network calls.</p>\n"
    '      <div class="license-input-row">\n'
    '        <input id="licenseInput" class="license-input" type="text" placeholder="vd_1099_v1.eyJ..." '
    'autocomplete="off" spellcheck="false">\n'
    '        <button type="button" id="verifyLicenseBtn" class="btn btn-emerald">Verify Offline Key</button>\n'
    '        <button type="button" id="clearLicenseBtn" class="btn btn-outline">Use Free Preview</button>\n'
    "      </div>\n"
    '      <div id="licenseMessage" class="license-msg"></div>\n'
    "    </section>"
)


def _store_diagnostic(status: LicenseStatus) -> str | None:
    if status.licensed and status.msix_store:
        return None
    return get_windows_store_runtime_error() or "No active, non-trial Store license was verified."


def _render_ui_html(
    *,
    msix_store: bool,
    csrf_token: str = "",
    script_nonce: str = "",
    store_runtime_error: str | None = None,
    store_verified: bool = False,
) -> str:
    """Render UI HTML, stripping external web-purchase/license chrome server-side in Microsoft Store mode (Policy 10.8)."""
    if msix_store:
        if not store_verified or store_runtime_error:
            store_runtime_error = store_runtime_error or "No active, non-trial Store license was verified."
            msix_pill_html = (
                '<span id="msixStorePill" class="pill">'
                '<span class="pill-dot"></span>Microsoft Store &middot; Verification Unavailable</span>'
            )
            escaped_err = html.escape(store_runtime_error, quote=True)
            store_diag_html = (
                '<div id="storeDiagnosticBanner" class="banner banner-error" role="alert">'
                "<strong>Microsoft Store License Verification Error:</strong> "
                f"{escaped_err} "
                "Your Microsoft Store entitlement could not be verified on this installation, so export is "
                "temporarily limited to Free Preview. Please repair or reinstall from Microsoft Store Library, "
                "or contact <strong>support@vergedocs.com</strong> for assistance."
                "</div>"
            )
        else:
            msix_pill_html = (
                '<span id="msixStorePill" class="pill">'
                '<span class="pill-dot"></span>Microsoft Store Edition &middot; Unlimited</span>'
            )
            store_diag_html = '<div id="storeDiagnosticBanner" class="banner banner-error hidden" role="alert"></div>'
        license_btn_html = ""
        license_drawer_html = ""
        footer_line = "&copy; 2026 VergeDocs &middot; support@vergedocs.com"
        pricing_suffix = ""
        default_license_label = ""
        is_msix_js = "true"
    else:
        msix_pill_html = (
            '<span id="msixStorePill" class="pill hidden">'
            '<span class="pill-dot"></span>Microsoft Store Edition &middot; Unlimited</span>'
        )
        store_diag_html = '<div id="storeDiagnosticBanner" class="banner banner-error hidden" role="alert"></div>'
        license_btn_html = _LICENSE_TOGGLE_BTN_HTML
        license_drawer_html = _LICENSE_DRAWER_HTML
        footer_line = (
            "&copy; 2026 VergeDocs &middot; vergedocs.com/tools/1099-converter/ &middot; support@vergedocs.com"
        )
        pricing_suffix = " ($49 Standard / $149 Practice)"
        default_license_label = "License: Free Preview (3 Payees)"
        is_msix_js = "false"

    return (
        UI_HTML.replace("__MSIX_STORE_PILL_HTML__", msix_pill_html)
        .replace("__STORE_DIAGNOSTIC_BANNER_HTML__", store_diag_html)
        .replace("__LICENSE_TOGGLE_BTN_HTML__", license_btn_html)
        .replace("__LICENSE_DRAWER_HTML__", license_drawer_html)
        .replace("__FOOTER_LINE__", footer_line)
        .replace("__WEB_PRICING_SUFFIX__", pricing_suffix)
        .replace("__DEFAULT_LICENSE_LABEL__", default_license_label)
        .replace("__IS_MSIX_STORE__", is_msix_js)
        .replace("__CSRF_TOKEN__", csrf_token)
        .replace("__SCRIPT_NONCE__", script_nonce)
    )


def _compute_amount_columns(result: FireParseResult) -> dict[str, Any]:
    """Compute dynamic primary & federal withholding column labels and exact cent totals per form type."""
    form_types: list[str] = []
    for grp in result.payer_groups:
        if grp.payer.form_type not in form_types:
            form_types.append(grp.payer.form_type)

    if len(form_types) == 1:
        ft = form_types[0]
        p_code, w_code = FORM_PRIMARY_WITHHOLDING_CODES.get(ft, ("1", "4"))
        defs = FORM_BOX_DEFINITIONS.get(ft, {})
        primary_label = defs.get(p_code, (f"Box {p_code}", f"Box {p_code}"))[1]
        withholding_label = defs.get(w_code, ("Box 4 (Federal Tax Withheld)", "Box 4 (Fed Tax Withheld)"))[1]
    else:
        primary_label = "Primary Box"
        withholding_label = "Fed Tax Withheld"

    primary_total = 0
    withholding_total = 0
    for grp in result.payer_groups:
        p_code, w_code = FORM_PRIMARY_WITHHOLDING_CODES.get(grp.payer.form_type, ("1", "4"))
        for payee in grp.payees:
            primary_total += payee.amounts_cents.get(p_code, 0)
            withholding_total += payee.amounts_cents.get(w_code, 0)

    return {
        "primary_label": primary_label,
        "withholding_label": withholding_label,
        "primary_total_cents": primary_total,
        "withholding_total_cents": withholding_total,
    }


def _build_preview_rows(
    result: FireParseResult,
    status: LicenseStatus,
    *,
    table_cap: int = 250,
) -> list[dict[str, str]]:
    """Build lightweight table rows respecting license cap, TIN masking, and form-specific amount slots."""
    rows: list[dict[str, str]] = []
    limit = status.max_payees if status.max_payees is not None else table_cap
    for payer, payee in result.all_payees:
        if len(rows) >= limit:
            break
        tin_val = mask_tin(payee.payee_tin, payee.tin_type) if status.mask_tins else payee.payee_tin
        p_code, w_code = FORM_PRIMARY_WITHHOLDING_CODES.get(payer.form_type, ("1", "4"))
        defs = FORM_BOX_DEFINITIONS.get(payer.form_type, {})
        p_label = defs.get(p_code, (f"Box {p_code}", f"Box {p_code}"))[1]
        w_label = defs.get(w_code, ("Box 4", "Box 4"))[1]
        p_formatted = format_currency(payee.amounts_cents.get(p_code, 0))
        w_formatted = format_currency(payee.amounts_cents.get(w_code, 0))
        rows.append(
            {
                "form_type": payer.form_type,
                "recipient_name": payee.payee_name_1,
                "recipient_tin": tin_val,
                "city": payee.payee_city,
                "state": payee.payee_state,
                "zip_code": payee.payee_zip,
                "account_number": payee.account_number,
                "primary_code": p_code,
                "primary_label": p_label,
                "primary_amount": p_formatted,
                "withholding_code": w_code,
                "withholding_label": w_label,
                "withholding_amount": w_formatted,
                "box_1": p_formatted,
                "box_4": w_formatted,
            }
        )
    return rows


def create_server(
    *,
    port: int = 0,
    public_key: bytes | str | None = None,
    license_file_path: str | Path | None = None,
    persist_license: bool | None = None,
    initial_file: str | Path | None = None,
) -> ThreadingHTTPServer:
    """Create the localhost-only HTTP server strictly bound to 127.0.0.1."""
    should_persist = (public_key is None or license_file_path is not None) if persist_license is None else persist_license
    resolved_lic_path = Path(license_file_path) if license_file_path is not None else None
    preloaded_path = Path(initial_file) if initial_file is not None else None
    session_csrf_token = secrets.token_urlsafe(32)

    def _effective_license_status(explicit_token: str | None = None) -> LicenseStatus:
        if explicit_token and explicit_token.strip():
            return resolve_license_status(token=explicit_token, public_key=public_key)
        if resolved_lic_path is not None and resolved_lic_path.is_file():
            return resolve_license_status(license_file=resolved_lic_path, public_key=public_key)
        if public_key is not None and not should_persist:
            # Isolated test server with custom keypair: check MSIX store mode, else default to preview
            # unless an explicit token was passed, so user's LOCALAPPDATA key does not interfere.
            if is_msix_packaged():
                return resolve_license_status(public_key=public_key)
            return resolve_license_status(force_preview=True)
        return resolve_license_status(public_key=public_key)

    class LocalConverterHandler(BaseHTTPRequestHandler):
        server_version = f"VergeDocs1099/{PRODUCT_VERSION}"

        def log_message(self, format: str, *args: Any) -> None:
            # Suppress default stderr request logs so no filenames or PII leak to consoles.
            return

        def _send_security_headers(self, *, script_nonce: str | None = None) -> None:
            self.send_header("Content-Security-Policy", _build_csp_header(script_nonce))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Cache-Control", "no-store")

        def _send_json(self, status_code: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self._send_security_headers()
            self.end_headers()
            self.wfile.write(body)

        def _validate_request_origin(self, *, require_origin_check: bool) -> bool:
            bound_port = int(self.server.server_address[1])
            if not _is_allowed_host_header(self.headers.get("Host"), expected_port=bound_port):
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Forbidden or missing Host header."})
                return False
            if require_origin_check:
                if not _is_allowed_origin_header(self.headers.get("Origin"), bound_port):
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": "Forbidden Origin header."})
                    return False
            return True

        def _drain_small_request_body(self) -> None:
            """Drain small unread POST bodies before closing on 4xx to avoid TCP RST on Windows."""
            try:
                length = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                return
            if 0 < length <= 65536:
                try:
                    self.rfile.read(length)
                except OSError:
                    pass

        def _validate_csrf_token(self) -> bool:
            supplied = (self.headers.get(CSRF_HEADER_NAME) or "").strip()
            if not supplied or not hmac.compare_digest(supplied, session_csrf_token):
                self._drain_small_request_body()
                self._send_json(
                    HTTPStatus.FORBIDDEN,
                    {"error": f"Missing or invalid {CSRF_HEADER_NAME} header."},
                )
                return False
            return True

        def _validate_json_content_type(self) -> bool:
            ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if ctype != "application/json":
                self._drain_small_request_body()
                self._send_json(
                    HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                    {"error": "Content-Type must be application/json."},
                )
                return False
            return True

        def _read_json_body(self) -> dict[str, Any]:
            length_hdr = self.headers.get("Content-Length", "0")
            try:
                length = int(length_hdr)
            except ValueError as exc:
                raise ValueError("Invalid Content-Length header.") from exc
            if length < 0 or length > MAX_REQUEST_BYTES:
                raise ValueError("Request body exceeds local size limit.")
            raw = self.rfile.read(length) if length > 0 else b"{}"
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("JSON body must be an object.")
            return data

        def do_GET(self) -> None:
            if not self._validate_request_origin(require_origin_check=True):
                return

            req_path = urllib.parse.urlparse(self.path).path

            if req_path in ("/", "/index.html"):
                msix = is_msix_packaged()
                store_runtime_error: str | None = None
                store_verified = False
                if msix:
                    try:
                        current_status = _effective_license_status()
                    except LicenseError:
                        current_status = resolve_license_status(force_preview=True)
                    store_runtime_error = _store_diagnostic(current_status)
                    store_verified = current_status.licensed and current_status.msix_store
                script_nonce = secrets.token_urlsafe(16)
                body = _render_ui_html(
                    msix_store=msix,
                    csrf_token=session_csrf_token,
                    script_nonce=script_nonce,
                    store_runtime_error=store_runtime_error,
                    store_verified=store_verified,
                ).encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self._send_security_headers(script_nonce=script_nonce)
                self.end_headers()
                self.wfile.write(body)
                return

            if req_path == "/api/health":
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "status": "ok",
                        "product": PRODUCT_NAME,
                        "version": PRODUCT_VERSION,
                        "bind": LOCALHOST,
                        "offline": True,
                        "msix_store": is_msix_packaged(),
                    },
                )
                return

            if req_path == "/api/sample":
                if not self._validate_csrf_token():
                    return
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "filename": BUILTIN_SAMPLE_FILENAME,
                        "content": build_builtin_sample_fire(),
                    },
                )
                return

            if req_path == "/api/bootstrap":
                if not self._validate_csrf_token():
                    return
                try:
                    status = _effective_license_status()
                except LicenseError:
                    status = resolve_license_status(force_preview=True)
                initial_payload: dict[str, str] | None = None
                if preloaded_path is not None and preloaded_path.is_file():
                    try:
                        initial_payload = {
                            "filename": preloaded_path.name,
                            "content": preloaded_path.read_bytes().decode("latin-1"),
                        }
                    except OSError:
                        initial_payload = None
                store_runtime_error = _store_diagnostic(status) if is_msix_packaged() else None
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "license": status.to_dict(),
                        "msix_store": status.msix_store,
                        "store_runtime_error": store_runtime_error,
                        "initial_file": initial_payload,
                    },
                )
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found."})

        def do_POST(self) -> None:
            if not self._validate_request_origin(require_origin_check=True):
                return
            if not self._validate_csrf_token():
                return
            if not self._validate_json_content_type():
                return

            try:
                body = self._read_json_body()
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return

            req_path = urllib.parse.urlparse(self.path).path

            if req_path in ("/api/license", "/api/license/verify"):
                key = body.get("license_key")
                if not isinstance(key, str) or not key.strip():
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"valid": False, "error": "License key is required."},
                    )
                    return
                try:
                    status = resolve_license_status(token=key, public_key=public_key)
                except LicenseError as exc:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"valid": False, "code": exc.code, "error": exc.message},
                    )
                    return
                saved_to: str | None = None
                if should_persist and not status.msix_store:
                    target = resolved_lic_path if resolved_lic_path is not None else default_license_file_path()
                    saved_to = str(save_license_key(key, target))
                self._send_json(
                    HTTPStatus.OK,
                    {"valid": True, "status": status.to_dict(), "persisted": bool(saved_to)},
                )
                return

            if req_path == "/api/license/clear":
                if should_persist:
                    clear_saved_license(resolved_lic_path)
                status = resolve_license_status(force_preview=True)
                self._send_json(HTTPStatus.OK, {"ok": True, "status": status.to_dict()})
                return

            if req_path == "/api/convert":
                content = body.get("content")
                filename = str(body.get("filename") or "fire_input.txt")
                license_key = body.get("license_key")

                if not isinstance(content, str):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Missing 'content' string."})
                    return

                try:
                    status = _effective_license_status(
                        license_key if isinstance(license_key, str) and license_key.strip() else None
                    )
                except LicenseError as exc:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": exc.message, "code": exc.code},
                    )
                    return

                parsed = parse_fire_text(content, source_name=Path(filename).name)
                req_csv_fmt = str(body.get("csv_format") or "iris").strip().lower()
                if req_csv_fmt not in {"iris", "diagnostic", "legacy"}:
                    req_csv_fmt = "iris"
                distinct_forms = list(dict.fromkeys(g.payer.form_type for g in parsed.payer_groups if g.payer.form_type))
                if req_csv_fmt == "iris" and len(distinct_forms) > 1:
                    if not status.licensed:
                        req_csv_fmt = "diagnostic"
                    else:
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {
                                "error": (
                                    f"Mixed form types ({', '.join(distinct_forms)}) cannot be exported as a single "
                                    f"IRS IRIS Portal CSV. Use 100-Row IRIS Portal Batch ZIP export to generate "
                                    f"separate official per-form CSVs."
                                ),
                                "code": "mixed_forms_require_batches",
                                "form_types": distinct_forms,
                            },
                        )
                        return
                try:
                    csv_text, exported_count = render_iris_csv(
                        parsed,
                        max_payees=status.max_payees,
                        mask_tins=status.mask_tins,
                        csv_format=req_csv_fmt,
                        exclude_corrected=True,
                    )
                except ValueError as exc:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": str(exc), "code": "invalid_export_request"},
                    )
                    return
                q_csv, q_count = render_corrected_quarantine_csv(parsed, mask_tins=status.mask_tins)
                report = parsed.to_reconciliation_dict(
                    mask_tins=status.mask_tins,
                    export_mode=status.mode,
                    license_tier=status.tier,
                    payees_exported=exported_count,
                )
                preview_rows = _build_preview_rows(parsed, status)
                amount_columns = _compute_amount_columns(parsed)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "license": status.to_dict(),
                        "report": report,
                        "csv": csv_text,
                        "quarantined_corrected_count": q_count,
                        "quarantined_corrected_filename": CORRECTED_QUARANTINE_FILENAME if q_count > 0 else None,
                        "quarantined_corrected_csv": q_csv if q_count > 0 else "",
                        "preview_rows": preview_rows,
                        "amount_columns": amount_columns,
                    },
                )
                return

            if req_path == "/api/preflight":
                content = body.get("content")
                filename = str(body.get("filename") or "fire_input.txt")
                license_key = body.get("license_key")
                target_tax_year = str(body.get("target_tax_year") or DEFAULT_TARGET_TAX_YEAR).strip()

                if not isinstance(content, str):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Missing 'content' string."})
                    return

                try:
                    status = _effective_license_status(
                        license_key if isinstance(license_key, str) and license_key.strip() else None
                    )
                except LicenseError as exc:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": exc.message, "code": exc.code},
                    )
                    return

                parsed = parse_fire_text(content, source_name=Path(filename).name)
                pf = run_preflight_checks(
                    parsed,
                    target_tax_year=target_tax_year,
                    mask_tins=status.mask_tins,
                )
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "license": status.to_dict(),
                        "preflight": pf.to_dict(),
                        "markdown": render_preflight_markdown(pf),
                    },
                )
                return

            if req_path == "/api/iris-batches":
                content = body.get("content")
                filename = str(body.get("filename") or "fire_input.txt")
                license_key = body.get("license_key")
                target_tax_year = str(body.get("target_tax_year") or DEFAULT_TARGET_TAX_YEAR).strip()
                raw_max = body.get("max_per_file", IRIS_PORTAL_DEFAULT_MAX_PER_FILE)
                try:
                    max_per_file = int(raw_max)
                    if max_per_file <= 0 or max_per_file > IRIS_PORTAL_MAX_PER_FILE:
                        raise ValueError(f"max_per_file must be between 1 and {IRIS_PORTAL_MAX_PER_FILE}.")
                except (TypeError, ValueError):
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": f"Invalid max_per_file value (must be 1-{IRIS_PORTAL_MAX_PER_FILE})."},
                    )
                    return

                if not isinstance(content, str):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Missing 'content' string."})
                    return

                try:
                    status = _effective_license_status(
                        license_key if isinstance(license_key, str) and license_key.strip() else None
                    )
                except LicenseError as exc:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": exc.message, "code": exc.code},
                    )
                    return

                parsed = parse_fire_text(content, source_name=Path(filename).name)
                # Build IRIS batches strictly ONCE and package the rendered files directly into ZIP.
                csv_files, manifest = render_iris_portal_batches(
                    parsed,
                    max_per_file=max_per_file,
                    mask_tins=status.mask_tins,
                    max_payees=status.max_payees,
                    target_tax_year=target_tax_year,
                )
                zip_bytes = package_iris_batches_zip(csv_files, manifest)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "license": status.to_dict(),
                        "manifest": manifest,
                        "files": csv_files,
                        "zip_base64": base64.b64encode(zip_bytes).decode("ascii"),
                    },
                )
                return

            if req_path == "/api/export-xml":
                content = body.get("content")
                filename = str(body.get("filename") or "fire_input.txt")
                license_key = body.get("license_key")

                if not isinstance(content, str):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Missing 'content' string."})
                    return

                try:
                    status = _effective_license_status(
                        license_key if isinstance(license_key, str) and license_key.strip() else None
                    )
                except LicenseError as exc:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": exc.message, "code": exc.code},
                    )
                    return

                parsed = parse_fire_text(content, source_name=Path(filename).name)
                xml_text, exported_count = render_iris_xml(
                    parsed,
                    max_payees=status.max_payees,
                    mask_tins=status.mask_tins,
                )
                well_formed = True
                try:
                    safe_parse_xml(xml_text)
                except IrisExchangeError:
                    well_formed = False

                form_types = sorted({g.payer.form_type for g in parsed.payer_groups})
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "license": status.to_dict(),
                        "xml": xml_text,
                        "exported_payees": exported_count,
                        "well_formed": well_formed,
                        "schema_profile": VERGEDOCS_XML_SCHEMA_PROFILE,
                        "a2a_xsd_validated": False,
                        "schema_note": (
                            "Structured VergeDocs IRIS Exchange XML (Pub. 5718-aligned naming; "
                            "well-formed XML verified locally, not IRS A2A XSD-validated)."
                        ),
                        "validation_summary": {
                            "well_formed": well_formed,
                            "form_types": form_types,
                            "payer_count": len(parsed.payer_groups),
                            "return_count": exported_count,
                            "tins_masked": status.mask_tins,
                            "byte_length": len(xml_text.encode("utf-8")),
                        },
                    },
                )
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found."})

    httpd = ThreadingHTTPServer((LOCALHOST, port), LocalConverterHandler)
    httpd.csrf_token = session_csrf_token  # type: ignore[attr-defined]
    return httpd


def launch_tk_launcher(url: str, server: ThreadingHTTPServer) -> None:
    """Native Tkinter desktop control/status window keeping the 127.0.0.1 server alive with Quit."""
    import tkinter as tk

    root = tk.Tk()
    root.title(PRODUCT_NAME)
    root.configure(bg="#081B14")
    root.geometry("480x220")
    root.resizable(False, False)

    tk.Label(
        root,
        text="VergeDocs 1099 Converter",
        font=("Segoe UI", 14, "bold"),
        fg="#F6F8F7",
        bg="#081B14",
    ).pack(pady=(22, 4))
    tk.Label(
        root,
        text="100% Localhost (127.0.0.1) · Zero SSN Cloud Uploads",
        font=("Segoe UI", 10),
        fg="#34D399",
        bg="#081B14",
    ).pack(pady=(0, 14))
    tk.Label(
        root,
        text=f"Local Workspace: {url}",
        font=("Consolas", 10),
        fg="#D4DCE0",
        bg="#103226",
        padx=12,
        pady=6,
    ).pack(pady=(0, 16))

    btn_frame = tk.Frame(root, bg="#081B14")
    btn_frame.pack()
    tk.Button(
        btn_frame,
        text="Open in Browser",
        command=lambda: webbrowser.open(url),
        bg="#34D399",
        fg="#081B14",
        font=("Segoe UI", 10, "bold"),
        relief="flat",
        padx=14,
        pady=6,
    ).pack(side="left", padx=6)

    def _shutdown() -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()
        root.destroy()

    tk.Button(
        btn_frame,
        text="Quit VergeDocs 1099",
        command=_shutdown,
        bg="#2E5A44",
        fg="#F6F8F7",
        font=("Segoe UI", 10),
        relief="flat",
        padx=14,
        pady=6,
    ).pack(side="left", padx=6)

    root.protocol("WM_DELETE_WINDOW", _shutdown)
    root.mainloop()


def run_gui(
    *,
    port: int = 0,
    open_browser: bool = True,
    use_tk: bool = False,
    initial_file: str | Path | None = None,
) -> int:
    """Start the 127.0.0.1 desktop UI server and wait until interrupted."""
    server = create_server(port=port, initial_file=initial_file)
    actual_port = server.server_address[1]
    url = f"http://{LOCALHOST}:{actual_port}/"

    print(f"{PRODUCT_NAME} v{PRODUCT_VERSION}")
    print(f"Local UI running at: {url} (bound strictly to 127.0.0.1 — zero cloud uploads)")

    if open_browser:
        threading.Timer(0.25, lambda: webbrowser.open(url)).start()

    if use_tk:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            launch_tk_launcher(url, server)
        finally:
            server.shutdown()
            server.server_close()
        return 0

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down local server.")
    finally:
        server.server_close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="vergedocs-1099-gui",
        description="Launch the local 127.0.0.1 VergeDocs 1099 Converter desktop UI.",
    )
    parser.add_argument("file", nargs="?", default=None, help="Optional FIRE file (.txt/.fire/.1099) to pre-load.")
    parser.add_argument("--port", type=int, default=0, help="Local TCP port on 127.0.0.1 (0 = auto).")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open the web browser.")
    parser.add_argument("--tk", action="store_true", help="Show the Tkinter desktop controller window.")
    args = parser.parse_args(argv)
    init_path = Path(args.file) if args.file else None
    return run_gui(port=args.port, open_browser=not args.no_browser, use_tk=args.tk, initial_file=init_path)


if __name__ == "__main__":
    sys.exit(main())
