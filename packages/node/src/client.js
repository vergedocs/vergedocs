/**
 * VergeDocs Node.js / ESM Client SDK.
 *
 * Seamlessly routes extraction to:
 *   1. Self-hosted VergeDocs Airgap container (VERGEDOCS_URL=http://localhost:8080)
 *   2. VergeDocs Cloud API (https://api.vergedocs.com + VERGEDOCS_API_KEY)
 *   3. Built-in zero-dependency native JS extractors (.xer, .csv/.tsv, IRS FIRE 1099)
 *   4. Local Python `vergedocs` CLI (`python -m vergedocs.cli`) when installed
 *
 * Copyright (c) 2026 VergeDocs — https://vergedocs.com
 */

import { execFile } from "node:child_process";
import fs from "node:fs/promises";
import path from "node:path";
import { promisify } from "node:util";

import {
  ENTERPRISE_FORMATS,
  JS_NATIVE_FORMATS,
  PYTHON_LOCAL_FORMATS,
  VergeDocsError,
  detectFormat,
  extractNativeJs,
} from "./extractors.js";

const execFileAsync = promisify(execFile);

export const PACKAGE_VERSION = "0.1.1";
export const DEFAULT_CLOUD_URL = "https://api.vergedocs.com";

function normalizeBaseUrl(rawUrl) {
  return String(rawUrl || "").trim().replace(/\/+$/, "");
}

async function findPythonVergeDocs() {
  const candidates = [];
  if (process.env.VERGEDOCS_PYTHON) {
    candidates.push([process.env.VERGEDOCS_PYTHON, ["-m", "vergedocs.cli"]]);
  }
  candidates.push(
    ["python3", ["-m", "vergedocs.cli"]],
    ["python", ["-m", "vergedocs.cli"]]
  );

  for (const [bin, baseArgs] of candidates) {
    try {
      const { stdout } = await execFileAsync(bin, [...baseArgs, "--version"], {
        timeout: 4000,
        windowsHide: true,
      });
      if (stdout && stdout.toLowerCase().includes("vergedocs")) {
        return { bin, baseArgs };
      }
    } catch {
      // Candidate unavailable; try next
    }
  }
  return null;
}

async function extractViaHttp(filePath, data, { baseUrl, apiKey, formatHint, chunkSize, unmaskTin }) {
  const endpoint = `${normalizeBaseUrl(baseUrl)}/v1/extract`;
  const headers = {
    "Content-Type": "application/octet-stream",
    "X-Filename": path.basename(filePath),
    Accept: "application/json",
  };
  if (apiKey) {
    headers.Authorization = `Bearer ${apiKey}`;
  }
  if (formatHint) {
    headers["X-Format"] = String(formatHint);
  }
  if (chunkSize) {
    headers["X-Chunk-Size"] = String(chunkSize);
  }
  if (unmaskTin) {
    headers["X-Unmask-Tin"] = "true";
  }

  let response;
  try {
    response = await fetch(endpoint, {
      method: "POST",
      headers,
      body: data,
    });
  } catch (err) {
    throw new VergeDocsError(
      "network_error",
      `Failed to connect to VergeDocs endpoint (${endpoint}): ${err.message}`,
      502
    );
  }

  const text = await response.text();
  let payload;
  try {
    payload = JSON.parse(text);
  } catch {
    throw new VergeDocsError(
      "invalid_response",
      `Non-JSON response from VergeDocs endpoint (${response.status}).`,
      response.status || 502
    );
  }

  if (!response.ok || payload.status === "error") {
    const errObj = payload.error || {};
    throw new VergeDocsError(
      errObj.code || "api_error",
      errObj.message || `VergeDocs API returned HTTP ${response.status}.`,
      response.status,
      errObj.details || {}
    );
  }

  return payload;
}

async function extractViaPython(filePath, { formatHint, chunkSize, unmaskTin }) {
  const py = await findPythonVergeDocs();
  if (!py) {
    return null;
  }

  const args = [...py.baseArgs, "extract", filePath, "--json"];
  if (formatHint) {
    args.push("--format", String(formatHint));
  }
  if (chunkSize) {
    args.push("--chunk-size", String(chunkSize));
  }
  if (unmaskTin) {
    args.push("--unmask-tin");
  }

  try {
    const { stdout } = await execFileAsync(py.bin, args, {
      timeout: 60000,
      maxBuffer: 64 * 1024 * 1024,
      windowsHide: true,
    });
    return JSON.parse(stdout);
  } catch (err) {
    const stderr = (err.stderr || "").toString().trim();
    throw new VergeDocsError(
      "python_cli_error",
      stderr || `Local Python vergedocs extraction failed: ${err.message}`,
      500
    );
  }
}

/**
 * Extract a local document into structured RAG-ready JSON, tables, chunks, and Markdown.
 *
 * @param {string} filePath
 * @param {object} [options]
 * @param {string} [options.url] - VergeDocs Airgap or custom server URL (overrides VERGEDOCS_URL)
 * @param {string} [options.apiKey] - VergeDocs Cloud API key (overrides VERGEDOCS_API_KEY)
 * @param {string} [options.formatHint] - Explicit format hint (e.g. "xer", "csv", "fire")
 * @param {number} [options.chunkSize=1500] - Target RAG chunk size in characters
 * @param {boolean} [options.unmaskTin=false] - Disable default TIN masking for IRS FIRE 1099 files
 * @param {"auto"|"js"|"python"|"http"} [options.backend="auto"] - Force a specific execution backend
 */
export async function extractFile(filePath, options = {}) {
  const resolvedPath = path.resolve(String(filePath));
  let data;
  try {
    data = await fs.readFile(resolvedPath);
  } catch (err) {
    if (err && err.code === "ENOENT") {
      throw new VergeDocsError("file_not_found", `File not found: ${filePath}`, 404);
    }
    throw new VergeDocsError("read_error", `Unable to read file '${filePath}': ${err.message}`, 400);
  }

  const airgapUrl = options.url ?? process.env.VERGEDOCS_URL ?? "";
  const apiKey = options.apiKey ?? process.env.VERGEDOCS_API_KEY ?? "";
  const cloudUrl = options.cloudUrl ?? process.env.VERGEDOCS_CLOUD_URL ?? DEFAULT_CLOUD_URL;
  const backend = options.backend || "auto";
  const formatHint = options.formatHint || null;
  const chunkSize = options.chunkSize ?? 1500;
  const unmaskTin = Boolean(options.unmaskTin);

  // 1. Explicit Airgap server URL or Cloud API key
  if (backend === "http" || (backend === "auto" && (airgapUrl || apiKey))) {
    const targetUrl = airgapUrl || cloudUrl;
    return extractViaHttp(resolvedPath, data, {
      baseUrl: targetUrl,
      apiKey: apiKey || null,
      formatHint,
      chunkSize,
      unmaskTin,
    });
  }

  // 2. Forced local Python CLI
  if (backend === "python") {
    const pyRes = await extractViaPython(resolvedPath, { formatHint, chunkSize, unmaskTin });
    if (!pyRes) {
      throw new VergeDocsError(
        "python_cli_not_found",
        "Python `vergedocs` package not found on PATH. Install via `pip install vergedocs`.",
        501
      );
    }
    return pyRes;
  }

  const fmt = detectFormat(data, path.basename(resolvedPath), formatHint);

  // 3. Built-in zero-dependency native JS extractors (.xer, .csv/.tsv, IRS FIRE 1099)
  if (fmt in JS_NATIVE_FORMATS) {
    return extractNativeJs(data, {
      filename: path.basename(resolvedPath),
      formatHint: fmt,
      chunkSize,
      unmaskTin,
    });
  }

  // 4. Local Python CLI bridge for the other 10 open-core formats when installed
  if (backend === "auto" && fmt in PYTHON_LOCAL_FORMATS) {
    const pyRes = await extractViaPython(resolvedPath, { formatHint: fmt, chunkSize, unmaskTin });
    if (pyRes) {
      return pyRes;
    }
    throw new VergeDocsError(
      "python_cli_recommended",
      `Format '.${fmt}' (${PYTHON_LOCAL_FORMATS[fmt].name}) requires either ` +
        "`pip install vergedocs` for 100% local offline extraction, " +
        "VERGEDOCS_URL pointing to VergeDocs Airgap (https://vergedocs.com/airgap/), " +
        "or VERGEDOCS_API_KEY for VergeDocs Cloud API (https://api.vergedocs.com).",
      501,
      { format: fmt, install_hint: "pip install vergedocs" }
    );
  }

  // 5. Enterprise binary formats (.mpp, .pub, .mdb, .accdb, .wpd, .pst)
  if (fmt in ENTERPRISE_FORMATS) {
    const spec = ENTERPRISE_FORMATS[fmt];
    throw new VergeDocsError(
      "enterprise_format_required",
      `Format '.${fmt}' (${spec.name}) is available via VergeDocs Cloud API (set VERGEDOCS_API_KEY) ` +
        `or self-hosted VergeDocs Airgap VPC Docker (set VERGEDOCS_URL=http://localhost:8080; see https://vergedocs.com/airgap/).`,
      501,
      {
        format: fmt,
        cloud_api: DEFAULT_CLOUD_URL,
        airgap_url: "https://vergedocs.com/airgap/",
        docker_image: "vergedocs/airgap",
      }
    );
  }

  throw new VergeDocsError(
    "unsupported_format",
    `Unsupported document format: '${fmt}'. Run \`vergedocs formats\` to see supported formats.`,
    415,
    { format: fmt }
  );
}

/**
 * List supported formats across built-in JS, local Python CLI, and Cloud/Airgap servers.
 */
export async function listFormats(options = {}) {
  const airgapUrl = options.url ?? process.env.VERGEDOCS_URL ?? "";
  const apiKey = options.apiKey ?? process.env.VERGEDOCS_API_KEY ?? "";
  const cloudUrl = options.cloudUrl ?? process.env.VERGEDOCS_CLOUD_URL ?? DEFAULT_CLOUD_URL;

  if (options.remote !== false && (airgapUrl || apiKey)) {
    const targetUrl = `${normalizeBaseUrl(airgapUrl || cloudUrl)}/v1/formats`;
    const headers = { Accept: "application/json" };
    if (apiKey) headers.Authorization = `Bearer ${apiKey}`;
    const res = await fetch(targetUrl, { method: "GET", headers });
    if (!res.ok) {
      throw new VergeDocsError(
        "api_error",
        `Failed to fetch format catalog from ${targetUrl} (HTTP ${res.status}).`,
        res.status
      );
    }
    const payload = await res.json();
    return {
      source: airgapUrl ? "airgap" : "cloud",
      endpoint: targetUrl,
      version: PACKAGE_VERSION,
      formats: payload.formats || [],
    };
  }

  const hasPython = options.checkPython === false ? false : Boolean(await findPythonVergeDocs());
  const formats = [];

  for (const spec of Object.values(JS_NATIVE_FORMATS)) {
    formats.push({
      ...spec,
      mode: "native_js",
      available: true,
    });
  }

  for (const spec of Object.values(PYTHON_LOCAL_FORMATS)) {
    formats.push({
      ...spec,
      mode: "local_python",
      engine: "vergedocs-python-cli",
      available: hasPython,
      install_hint: hasPython ? undefined : "pip install vergedocs",
    });
  }

  for (const spec of Object.values(ENTERPRISE_FORMATS)) {
    formats.push({
      ...spec,
      mode: "enterprise",
      engine: "vergedocs-airgap",
      available: false,
      availability: "VergeDocs Cloud API / VergeDocs Airgap",
      upgrade_url: "https://vergedocs.com/airgap/",
    });
  }

  formats.sort((a, b) => a.format.localeCompare(b.format));

  return {
    source: "local",
    version: PACKAGE_VERSION,
    native_js_count: Object.keys(JS_NATIVE_FORMATS).length,
    python_cli_detected: hasPython,
    enterprise_count: Object.keys(ENTERPRISE_FORMATS).length,
    formats,
    airgap_url: "https://vergedocs.com/airgap/",
    cloud_api_url: DEFAULT_CLOUD_URL,
  };
}

export { VergeDocsError, JS_NATIVE_FORMATS, PYTHON_LOCAL_FORMATS, ENTERPRISE_FORMATS };
