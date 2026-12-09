/**
 * Comprehensive node:test suite for the `vergedocs` npm package:
 *   - Built-in zero-dependency JS extractors (.xer, .csv, IRS FIRE 1099)
 *   - VergeDocs Airgap HTTP client integration (VERGEDOCS_URL)
 *   - CLI (`bin/vergedocs.js extract`, `formats`, `--json`, `--markdown`, `--out`)
 *   - Stdio JSON-RPC 2.0 MCP Server (`initialize`, `tools/list`, `tools/call`)
 */

import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import fs from "node:fs/promises";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { extractFile, listFormats, VergeDocsError } from "../src/client.js";
import { extractNativeJs } from "../src/extractors.js";
import { handleJsonRpcMessage } from "../src/mcp.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PKG_ROOT = path.resolve(__dirname, "..");
const BIN_CLI = path.join(PKG_ROOT, "bin", "vergedocs.js");
const BIN_MCP = path.join(PKG_ROOT, "bin", "vergedocs-mcp.js");
const CORPUS_DIR =
  process.env.VERGEDOCS_CORPUS_DIR || path.resolve(PKG_ROOT, "..", "..", "benchmarks", "corpus");

function runNodeScript(scriptPath, args = [], { stdin = "", env = {} } = {}) {
  return new Promise((resolve, reject) => {
    const child = spawn(process.execPath, [scriptPath, ...args], {
      env: { ...process.env, ...env },
      stdio: ["pipe", "pipe", "pipe"],
      windowsHide: true,
    });
    let stdout = "";
    let stderr = "";
    child.stdout.on("data", (d) => {
      stdout += d.toString("utf8");
    });
    child.stderr.on("data", (d) => {
      stderr += d.toString("utf8");
    });
    child.on("error", reject);
    child.on("close", (code) => {
      resolve({ code, stdout, stderr });
    });
    if (stdin) {
      child.stdin.write(stdin, "utf8");
    }
    child.stdin.end();
  });
}

test("native JS extractors parse real Primavera P6 .xer and IRS FIRE 1099 fixtures + CSV", async () => {
  const xerPath = path.join(CORPUS_DIR, "construction_schedule.xer");
  const xerRes = await extractFile(xerPath, { backend: "auto", url: "", apiKey: "" });
  assert.equal(xerRes.format, "xer");
  assert.equal(xerRes.engine, "vergedocs-js-xer");
  assert.equal(xerRes.metadata.project_count, 1);
  assert.equal(xerRes.metadata.wbs_count, 8);
  assert.equal(xerRes.metadata.task_count, 60);
  assert.equal(xerRes.metadata.predecessor_count, 65);
  assert.match(xerRes.markdown, /# Primavera P6 Schedule \(XER\)/);
  assert.ok(xerRes.chunks.length >= 1);

  const firePath = path.join(CORPUS_DIR, "irs_fire_1099.txt");
  const fireRes = await extractFile(firePath, { backend: "auto", url: "", apiKey: "" });
  assert.equal(fireRes.format, "fire");
  assert.equal(fireRes.engine, "vergedocs-js-fire");
  assert.equal(fireRes.metadata.payer_count, 1);
  assert.equal(fireRes.metadata.payee_count, 25);
  assert.equal(fireRes.metadata.validation.tin_masked, true);
  assert.deepEqual(fireRes.metadata.validation.length_warnings, []);
  assert.match(fireRes.markdown, /02108/);

  const csvRes = extractNativeJs(Buffer.from('id,vendor,amount\n1,"Acme, Inc.",1200.50\n2,Northwind,800.00\n'), {
    filename: "ledger.csv",
  });
  assert.equal(csvRes.format, "csv");
  assert.equal(csvRes.metadata.row_count, 2);
  assert.deepEqual(csvRes.tables[0].rows[0], ["1", "Acme, Inc.", "1200.50"]);
});

test("SDK reports helpful enterprise error for .mpp without Airgap/Cloud configured", async () => {
  const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), "vd-node-test-"));
  const mppPath = path.join(tmpDir, "schedule.mpp");
  await fs.writeFile(mppPath, Buffer.from("synthetic-mpp"));
  try {
    await assert.rejects(
      () => extractFile(mppPath, { url: "", apiKey: "" }),
      (err) => {
        assert.ok(err instanceof VergeDocsError);
        assert.equal(err.code, "enterprise_format_required");
        assert.match(err.message, /vergedocs\.com\/airgap/);
        return true;
      }
    );
  } finally {
    await fs.rm(tmpDir, { recursive: true, force: true });
  }
});

test("SDK seamlessly connects to VergeDocs Airgap HTTP server via VERGEDOCS_URL", async () => {
  const server = http.createServer((req, res) => {
    if (req.method === "GET" && req.url === "/v1/formats") {
      res.writeHead(200, { "Content-Type": "application/json" });
      res.end(
        JSON.stringify({
          status: "ok",
          formats: [{ format: "mpp", extension: ".mpp", name: "Microsoft Project Schedule (MPP)", mode: "adapter", available: true }],
        })
      );
      return;
    }
    if (req.method === "POST" && req.url === "/v1/extract") {
      const chunks = [];
      req.on("data", (c) => chunks.push(c));
      req.on("end", () => {
        const body = Buffer.concat(chunks);
        res.writeHead(200, { "Content-Type": "application/json" });
        res.end(
          JSON.stringify({
            status: "ok",
            format: "mpp",
            engine: "vergedocs-airgap-mock",
            metadata: { received_bytes: body.length, filename_header: req.headers["x-filename"] },
            tables: [],
            markdown: "# Mock Airgap MPP Result",
            chunks: [{ id: "chunk_0001", index: 0, section: "Mock Airgap MPP Result", text: "# Mock Airgap MPP Result", char_count: 24 }],
          })
        );
      });
      return;
    }
    res.writeHead(404);
    res.end();
  });

  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const { port } = server.address();
  const baseUrl = `http://127.0.0.1:${port}`;
  const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), "vd-node-airgap-"));
  const mppPath = path.join(tmpDir, "baseline.mpp");
  await fs.writeFile(mppPath, Buffer.from("mock-mpp-bytes"));

  try {
    const formats = await listFormats({ url: baseUrl });
    assert.equal(formats.source, "airgap");
    assert.equal(formats.formats[0].format, "mpp");

    const extracted = await extractFile(mppPath, { url: baseUrl });
    assert.equal(extracted.format, "mpp");
    assert.equal(extracted.metadata.received_bytes, 14);
    assert.equal(extracted.metadata.filename_header, "baseline.mpp");
    assert.equal(extracted.markdown, "# Mock Airgap MPP Result");
  } finally {
    await fs.rm(tmpDir, { recursive: true, force: true });
    await new Promise((resolve) => server.close(resolve));
  }
});

test("CLI extract and formats commands work end-to-end", async () => {
  const xerPath = path.join(CORPUS_DIR, "construction_schedule.xer");
  const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), "vd-node-cli-"));
  const outJson = path.join(tmpDir, "out.json");

  try {
    const fmtRun = await runNodeScript(BIN_CLI, ["formats", "--json"]);
    assert.equal(fmtRun.code, 0, fmtRun.stderr);
    const fmtPayload = JSON.parse(fmtRun.stdout);
    assert.equal(fmtPayload.native_js_count, 3);
    assert.equal(fmtPayload.enterprise_count, 6);

    const mdRun = await runNodeScript(BIN_CLI, ["extract", xerPath, "--markdown"]);
    assert.equal(mdRun.code, 0, mdRun.stderr);
    assert.match(mdRun.stdout, /# Primavera P6 Schedule \(XER\)/);

    const jsonRun = await runNodeScript(BIN_CLI, ["extract", xerPath, "--json", "--out", outJson]);
    assert.equal(jsonRun.code, 0, jsonRun.stderr);
    const parsed = JSON.parse(await fs.readFile(outJson, "utf8"));
    assert.equal(parsed.format, "xer");
    assert.equal(parsed.metadata.task_count, 60);
  } finally {
    await fs.rm(tmpDir, { recursive: true, force: true });
  }
});

test("MCP JSON-RPC 2.0 handler & stdio server (initialize, tools/list, tools/call)", async () => {
  // Unit check for notification & unknown method
  assert.equal(await handleJsonRpcMessage({ jsonrpc: "2.0", method: "notifications/initialized" }), null);
  const errResp = await handleJsonRpcMessage({ jsonrpc: "2.0", id: 77, method: "does/not/exist" });
  assert.equal(errResp.error.code, -32601);

  // End-to-end stdio subprocess test via `bin/vergedocs.js mcp`
  const xerPath = path.join(CORPUS_DIR, "construction_schedule.xer");
  const firePath = path.join(CORPUS_DIR, "irs_fire_1099.txt");

  const rpcRequests = [
    { jsonrpc: "2.0", id: 1, method: "initialize", params: { protocolVersion: "2024-11-05", capabilities: {} } },
    { jsonrpc: "2.0", method: "notifications/initialized" },
    { jsonrpc: "2.0", id: 2, method: "tools/list", params: {} },
    { jsonrpc: "2.0", id: 3, method: "tools/call", params: { name: "list_formats", arguments: {} } },
    {
      jsonrpc: "2.0",
      id: 4,
      method: "tools/call",
      params: { name: "extract_document", arguments: { path: xerPath, output_format: "json" } },
    },
    {
      jsonrpc: "2.0",
      id: 5,
      method: "tools/call",
      params: { name: "extract_document", arguments: { path: firePath, output_format: "markdown" } },
    },
  ];
  const stdinPayload = `${rpcRequests.map((r) => JSON.stringify(r)).join("\n")}\n`;

  const mcpRun = await runNodeScript(BIN_CLI, ["mcp"], { stdin: stdinPayload });
  assert.equal(mcpRun.code, 0, mcpRun.stderr);

  const responses = mcpRun.stdout
    .split(/\r?\n/)
    .filter((l) => l.trim().length > 0)
    .map((l) => JSON.parse(l));
  assert.equal(responses.length, 5);

  const byId = new Map(responses.map((r) => [r.id, r]));
  assert.equal(byId.get(1).result.serverInfo.name, "vergedocs");
  assert.equal(byId.get(1).result.protocolVersion, "2024-11-05");

  const toolNames = new Set(byId.get(2).result.tools.map((t) => t.name));
  assert.deepEqual(toolNames, new Set(["extract_document", "list_formats"]));

  const fmtCatalog = JSON.parse(byId.get(3).result.content[0].text);
  assert.equal(fmtCatalog.native_js_count, 3);

  const xerExtracted = JSON.parse(byId.get(4).result.content[0].text);
  assert.equal(byId.get(4).result.isError, false);
  assert.equal(xerExtracted.format, "xer");
  assert.equal(xerExtracted.metadata.task_count, 60);

  const fireMd = byId.get(5).result.content[0].text;
  assert.equal(byId.get(5).result.isError, false);
  assert.match(fireMd, /# IRS FIRE 1099 Filing Extract/);

  // Also verify dedicated `bin/vergedocs-mcp.js` entrypoint responds to initialize
  const binMcpRun = await runNodeScript(BIN_MCP, [], {
    stdin: `${JSON.stringify({ jsonrpc: "2.0", id: 1, method: "initialize", params: { protocolVersion: "2024-11-05" } })}\n`,
  });
  assert.equal(binMcpRun.code, 0, binMcpRun.stderr);
  const initOnly = JSON.parse(binMcpRun.stdout.trim());
  assert.equal(initOnly.result.serverInfo.name, "vergedocs");
});
