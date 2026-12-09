/**
 * node:test suite for the VergeDocs Vercel AI SDK Tool (`vercel-ai/tool.mjs`).
 *
 * Tests:
 *   - Tool schema shape (`description`, `parameters` JSON Schema, `execute`)
 *   - Native JS extraction against real benchmark corpus fixtures (.xer, IRS FIRE 1099)
 *   - Remote Airgap HTTP mode against a local mock /v1/extract server (.vsdx)
 *   - `maxChunks` cap, `unmaskTin`, and clean error handling on invalid inputs
 */

import assert from "node:assert/strict";
import http from "node:http";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  createVergeDocsExtractTool,
  vergeDocsExtractParameters,
  vergeDocsExtractTool,
} from "../vercel-ai/tool.mjs";
import { VergeDocsError } from "../../packages/node/src/client.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "..", "..");
const CORPUS_DIR = path.join(REPO_ROOT, "benchmarks", "corpus");

const FIXTURE_XER = path.join(CORPUS_DIR, "construction_schedule.xer");
const FIXTURE_VSDX = path.join(CORPUS_DIR, "network_architecture.vsdx");
const FIXTURE_FIRE = path.join(CORPUS_DIR, "irs_fire_1099.txt");

test("vergeDocsExtractTool exposes valid Vercel AI SDK tool contract", () => {
  assert.equal(typeof vergeDocsExtractTool.description, "string");
  assert.ok(vergeDocsExtractTool.description.length > 30);
  assert.deepEqual(vergeDocsExtractTool.parameters, vergeDocsExtractParameters);
  assert.equal(vergeDocsExtractTool.parameters.type, "object");
  assert.deepEqual(vergeDocsExtractTool.parameters.required, ["filePath"]);
  assert.ok(vergeDocsExtractTool.parameters.properties.filePath);
  assert.ok(vergeDocsExtractTool.parameters.properties.format);
  assert.equal(typeof vergeDocsExtractTool.execute, "function");
});

test("execute extracts real Primavera P6 .xer fixture offline via Node client", async () => {
  const tool = createVergeDocsExtractTool({ url: "", apiKey: "", backend: "auto" });
  const res = await tool.execute({ filePath: FIXTURE_XER, format: "xer" });

  assert.equal(res.ok, true);
  assert.equal(res.format, "xer");
  assert.equal(res.engine, "vergedocs-js-xer");
  assert.equal(res.metadata.project_count, 1);
  assert.equal(res.metadata.wbs_count, 8);
  assert.equal(res.metadata.task_count, 60);
  assert.equal(res.metadata.predecessor_count, 65);
  assert.match(res.markdown, /# Primavera P6 Schedule \(XER\)/);
  assert.ok(res.tableCount >= 1);
  assert.ok(res.chunkCount >= 1);
  assert.equal(res.returnedChunks, res.chunkCount);
});

test("execute extracts real IRS FIRE 1099 fixture with default TIN masking and maxChunks cap", async () => {
  const tool = createVergeDocsExtractTool({ url: "", apiKey: "", backend: "auto" });
  const res = await tool.execute({ filePath: FIXTURE_FIRE, maxChunks: 2 });

  assert.equal(res.ok, true);
  assert.equal(res.format, "fire");
  assert.equal(res.metadata.payer_count, 1);
  assert.equal(res.metadata.payee_count, 25);
  assert.equal(res.metadata.validation.tin_masked, true);
  assert.match(res.markdown, /02108/);
  assert.ok(res.returnedChunks <= 2);
  assert.equal(res.chunks.length, res.returnedChunks);

  const unmasked = await tool.execute({ filePath: FIXTURE_FIRE, unmaskTin: true });
  assert.equal(unmasked.metadata.validation.tin_masked, false);
});

test("createVergeDocsExtractTool routes .vsdx cleanly through Airgap HTTP endpoint", async () => {
  let received = null;

  const server = http.createServer((req, res) => {
    const chunks = [];
    req.on("data", (d) => chunks.push(d));
    req.on("end", () => {
      const body = Buffer.concat(chunks);
      received = {
        method: req.method,
        url: req.url,
        filename: req.headers["x-filename"],
        format: req.headers["x-format"],
        chunkSize: req.headers["x-chunk-size"],
        authorization: req.headers.authorization,
        bytes: body.length,
      };
      const payload = {
        status: "ok",
        mode: "airgap",
        format: "vsdx",
        media_type: "application/vnd.ms-visio.drawing.main+xml",
        engine: "vergedocs-native-vsdx",
        elapsed_ms: 1.59,
        metadata: { page_count: 2, shape_count: 38, connector_count: 20 },
        tables: [{ name: "connectors", columns: ["From", "To"], rows: [["Edge FW", "Core Switch"]] }],
        markdown: "# Network Architecture\n\n- Edge FW -> Core Switch\n",
        chunks: [
          {
            id: "chunk_0001",
            index: 0,
            section: "Network Architecture",
            text: "# Network Architecture\n\n- Edge FW -> Core Switch",
            char_count: 48,
          },
        ],
      };
      res.writeHead(200, { "Content-Type": "application/json" });
      res.end(JSON.stringify(payload));
    });
  });

  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const { port } = server.address();

  try {
    const airgapTool = createVergeDocsExtractTool({
      url: `http://127.0.0.1:${port}`,
      apiKey: "vd_airgap_token",
    });
    const res = await airgapTool.execute({
      filePath: FIXTURE_VSDX,
      format: "vsdx",
      chunkSize: 1200,
    });

    assert.equal(res.ok, true);
    assert.equal(res.format, "vsdx");
    assert.equal(res.metadata.connector_count, 20);
    assert.equal(res.chunkCount, 1);
    assert.equal(received.method, "POST");
    assert.equal(received.url, "/v1/extract");
    assert.equal(received.filename, "network_architecture.vsdx");
    assert.equal(received.format, "vsdx");
    assert.equal(received.chunkSize, "1200");
    assert.equal(received.authorization, "Bearer vd_airgap_token");
    assert.ok(received.bytes > 1000);
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
});

test("execute rejects empty filePath or missing file with VergeDocsError", async () => {
  const tool = createVergeDocsExtractTool({ url: "", apiKey: "" });

  await assert.rejects(
    () => tool.execute({ filePath: "" }),
    (err) => {
      assert.ok(err instanceof VergeDocsError);
      assert.equal(err.code, "missing_file_path");
      return true;
    }
  );

  await assert.rejects(
    () => tool.execute({ filePath: path.join(CORPUS_DIR, "does_not_exist.xer") }),
    (err) => {
      assert.ok(err instanceof VergeDocsError);
      assert.equal(err.code, "file_not_found");
      return true;
    }
  );
});
