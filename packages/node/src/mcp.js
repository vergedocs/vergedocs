/**
 * VergeDocs Zero-Dependency Node.js Stdio JSON-RPC 2.0 MCP Server.
 *
 * Exposes `extract_document` and `list_formats` for Claude Desktop, Cursor,
 * Windsurf, and LangChain via `npx -y vergedocs mcp` or `vergedocs-mcp`.
 *
 * Copyright (c) 2026 VergeDocs — https://vergedocs.com
 */

import { PACKAGE_VERSION, extractFile, listFormats } from "./client.js";

const SERVER_NAME = "vergedocs";
const DEFAULT_PROTOCOL_VERSION = "2024-11-05";
const SUPPORTED_PROTOCOL_VERSIONS = new Set(["2024-11-05", "2025-03-26", "2025-06-18"]);

export const MCP_TOOLS = [
  {
    name: "extract_document",
    description:
      "Extract structured RAG-ready Markdown, tables, metadata, and chunks from a local document. " +
      "Works out-of-the-box offline for .xer, .csv/.tsv, and IRS FIRE 1099; automatically bridges to " +
      "local Python `vergedocs` (all 13 formats), VergeDocs Airgap (VERGEDOCS_URL), or VergeDocs Cloud API (VERGEDOCS_API_KEY).",
    inputSchema: {
      type: "object",
      properties: {
        path: {
          type: "string",
          description: "Local filesystem path to the document to extract.",
        },
        output_format: {
          type: "string",
          enum: ["markdown", "json"],
          default: "markdown",
          description: "Return clean RAG-ready Markdown ('markdown') or full structured JSON ('json').",
        },
        format_hint: {
          type: "string",
          description: "Optional explicit format override (e.g. 'xer', 'csv', 'fire', 'vsdx').",
        },
        chunk_size: {
          type: "integer",
          minimum: 200,
          maximum: 32000,
          default: 1500,
          description: "Target chunk size in characters for deterministic RAG chunks.",
        },
        unmask_tin: {
          type: "boolean",
          default: false,
          description: "When true, disable default TIN masking for IRS FIRE 1099 files.",
        },
      },
      required: ["path"],
      additionalProperties: false,
    },
  },
  {
    name: "list_formats",
    description:
      "List supported document formats across built-in native JS extractors, local Python CLI, " +
      "and VergeDocs Cloud API / VergeDocs Airgap enterprise binary formats (.mpp, .pub, .mdb, .accdb, .wpd, .pst).",
    inputSchema: {
      type: "object",
      properties: {},
      additionalProperties: false,
    },
  },
];

function jsonrpcResult(id, result) {
  return { jsonrpc: "2.0", id, result };
}

function jsonrpcError(id, code, message, data) {
  const error = { code, message };
  if (data !== undefined) error.data = data;
  return { jsonrpc: "2.0", id, error };
}

async function handleToolCall(params) {
  const name = params.name;
  const args = params.arguments ?? {};
  if (typeof args !== "object" || args === null || Array.isArray(args)) {
    return {
      content: [{ type: "text", text: "Invalid arguments: expected JSON object." }],
      isError: true,
    };
  }

  if (name === "list_formats") {
    try {
      const catalog = await listFormats();
      return {
        content: [{ type: "text", text: JSON.stringify(catalog, null, 2) }],
        isError: false,
      };
    } catch (err) {
      return {
        content: [{ type: "text", text: `[${err.code || "error"}] ${err.message}` }],
        isError: true,
      };
    }
  }

  if (name === "extract_document") {
    if (typeof args.path !== "string" || !args.path.trim()) {
      return {
        content: [{ type: "text", text: "Missing required string parameter: 'path'." }],
        isError: true,
      };
    }
    const outputFormat = String(args.output_format || "markdown").toLowerCase();
    if (outputFormat !== "markdown" && outputFormat !== "json") {
      return {
        content: [{ type: "text", text: `Invalid output_format '${outputFormat}'. Expected 'markdown' or 'json'.` }],
        isError: true,
      };
    }

    try {
      const result = await extractFile(args.path, {
        formatHint: args.format_hint || null,
        chunkSize: args.chunk_size ?? 1500,
        unmaskTin: Boolean(args.unmask_tin),
      });
      const text = outputFormat === "json" ? JSON.stringify(result, null, 2) : result.markdown || "";
      return {
        content: [{ type: "text", text }],
        isError: false,
      };
    } catch (err) {
      return {
        content: [{ type: "text", text: `[${err.code || "error"}] ${err.message}` }],
        isError: true,
      };
    }
  }

  return {
    content: [{ type: "text", text: `Unknown tool: '${name}'.` }],
    isError: true,
  };
}

export async function handleJsonRpcMessage(message) {
  if (typeof message !== "object" || message === null || message.jsonrpc !== "2.0") {
    return jsonrpcError(null, -32600, "Invalid Request: expected JSON-RPC 2.0 object.");
  }

  const { method, params = {} } = message;
  const hasId = Object.prototype.hasOwnProperty.call(message, "id");
  const id = message.id;

  if (typeof method !== "string") {
    return jsonrpcError(hasId ? id : null, -32600, "Invalid Request: missing 'method'.");
  }

  if (!hasId || method.startsWith("notifications/")) {
    return null;
  }

  if (method === "initialize") {
    const clientVersion = params && typeof params.protocolVersion === "string" ? params.protocolVersion : null;
    const protocolVersion =
      clientVersion && SUPPORTED_PROTOCOL_VERSIONS.has(clientVersion) ? clientVersion : DEFAULT_PROTOCOL_VERSION;
    return jsonrpcResult(id, {
      protocolVersion,
      capabilities: {
        tools: { listChanged: false },
      },
      serverInfo: {
        name: SERVER_NAME,
        version: PACKAGE_VERSION,
      },
    });
  }

  if (method === "ping") {
    return jsonrpcResult(id, {});
  }

  if (method === "tools/list") {
    return jsonrpcResult(id, { tools: MCP_TOOLS });
  }

  if (method === "tools/call") {
    if (typeof params !== "object" || params === null || Array.isArray(params)) {
      return jsonrpcError(id, -32602, "Invalid params: expected object.");
    }
    if (params.name !== "extract_document" && params.name !== "list_formats") {
      return jsonrpcError(id, -32602, `Unknown tool: '${params.name}'.`);
    }
    const toolResult = await handleToolCall(params);
    return jsonrpcResult(id, toolResult);
  }

  return jsonrpcError(id, -32601, `Method not found: '${method}'.`);
}

function writeMessage(stdout, payload, framing = "ndjson") {
  const encoded = Buffer.from(JSON.stringify(payload), "utf8");
  if (framing === "lsp") {
    stdout.write(`Content-Length: ${encoded.length}\r\n\r\n`);
    stdout.write(encoded);
  } else {
    stdout.write(`${encoded.toString("utf8")}\n`);
  }
}

export function runStdioMcpServer(stdin = process.stdin, stdout = process.stdout) {
  return new Promise((resolve) => {
    let buffer = Buffer.alloc(0);
    let processing = Promise.resolve();

    const enqueue = (rawText, framing) => {
      processing = processing.then(async () => {
        let msg;
        try {
          msg = JSON.parse(rawText);
        } catch (err) {
          writeMessage(stdout, jsonrpcError(null, -32700, `Parse error: ${err.message}`), framing);
          return;
        }
        const response = await handleJsonRpcMessage(msg);
        if (response !== null) {
          writeMessage(stdout, response, framing);
        }
      });
    };

    const drainBuffer = () => {
      while (buffer.length > 0) {
        // Trim leading blank newlines
        let start = 0;
        while (start < buffer.length && (buffer[start] === 0x0a || buffer[start] === 0x0d)) {
          start += 1;
        }
        if (start > 0) {
          buffer = buffer.subarray(start);
        }
        if (buffer.length === 0) break;

        // Check for optional Content-Length header framing
        const preview = buffer.subarray(0, Math.min(32, buffer.length)).toString("ascii").toLowerCase();
        if (preview.startsWith("content-length:")) {
          const sepIdx = buffer.indexOf("\r\n\r\n");
          const altSepIdx = sepIdx === -1 ? buffer.indexOf("\n\n") : sepIdx;
          const sepLen = sepIdx !== -1 ? 4 : 2;
          if (altSepIdx === -1) break;

          const headersText = buffer.subarray(0, altSepIdx).toString("ascii");
          const match = /content-length:\s*(\d+)/i.exec(headersText);
          if (!match) {
            buffer = buffer.subarray(altSepIdx + sepLen);
            writeMessage(stdout, jsonrpcError(null, -32700, "Invalid Content-Length header."), "lsp");
            continue;
          }
          const contentLength = Number.parseInt(match[1], 10);
          const bodyStart = altSepIdx + sepLen;
          if (buffer.length < bodyStart + contentLength) break;

          const bodyText = buffer.subarray(bodyStart, bodyStart + contentLength).toString("utf8");
          buffer = buffer.subarray(bodyStart + contentLength);
          enqueue(bodyText, "lsp");
          continue;
        }

        // Standard MCP newline-delimited JSON
        const nlIdx = buffer.indexOf(0x0a);
        if (nlIdx === -1) break;
        const line = buffer.subarray(0, nlIdx).toString("utf8").trim();
        buffer = buffer.subarray(nlIdx + 1);
        if (line) {
          enqueue(line, "ndjson");
        }
      }
    };

    stdin.on("data", (chunk) => {
      const bufChunk = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk, "utf8");
      buffer = Buffer.concat([buffer, bufChunk]);
      drainBuffer();
    });

    stdin.on("end", () => {
      const leftover = buffer.toString("utf8").trim();
      if (leftover && !leftover.toLowerCase().startsWith("content-length:")) {
        enqueue(leftover, "ndjson");
      }
      processing.then(() => resolve(0));
    });

    stdin.on("error", () => {
      processing.then(() => resolve(1));
    });
  });
}
