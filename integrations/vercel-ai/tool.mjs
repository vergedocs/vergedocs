/**
 * VergeDocs Tool Definition for Vercel AI SDK (`generateText` / `streamText`).
 *
 * Clean-room, zero-dependency ESM module wrapping `packages/node/src/client.js`.
 * Extracts deterministic RAG-ready Markdown, typed tables, metadata, and
 * section-aware chunks from legacy enterprise documents (.xer, .vsdx, IRS FIRE
 * 1099, .ods/.odt/.odp, .rtf, .eml/.mbox, .docx, .xlsx, .csv/.tsv, .xps, plus
 * .mpp/.pub/.mdb/.accdb/.wpd/.pst via VergeDocs Airgap or Cloud API).
 *
 * Copyright (c) 2026 VergeDocs — https://vergedocs.com
 */

import { VergeDocsError, extractFile } from "../../packages/node/src/client.js";

/**
 * JSON Schema describing the arguments accepted by `vergeDocsExtractTool.execute`.
 */
export const vergeDocsExtractParameters = {
  type: "object",
  properties: {
    filePath: {
      type: "string",
      description: "Path to the local document file to extract (e.g. ./construction_schedule.xer).",
    },
    format: {
      type: "string",
      description:
        "Optional format hint when filename extension is missing or ambiguous (e.g. 'xer', 'vsdx', 'fire', 'csv', 'ods', 'mpp').",
    },
    chunkSize: {
      type: "integer",
      minimum: 200,
      maximum: 32000,
      description: "Optional target size in characters for deterministic section-aware RAG chunks (default: 1500).",
    },
    unmaskTin: {
      type: "boolean",
      description: "Disable default TIN masking for IRS Pub. 1220 FIRE 1099 files (default: false).",
    },
    maxChunks: {
      type: "integer",
      minimum: 1,
      description: "Optional cap on the number of chunks returned in the tool payload to conserve LLM context.",
    },
  },
  required: ["filePath"],
  additionalProperties: false,
};

/**
 * Create a configured Vercel AI SDK-compatible tool definition for VergeDocs.
 *
 * @param {object} [defaultOptions]
 * @param {string} [defaultOptions.url] - VergeDocs Airgap server URL (e.g. "http://localhost:8080")
 * @param {string} [defaultOptions.apiKey] - VergeDocs Cloud API key
 * @param {"auto"|"js"|"python"|"http"} [defaultOptions.backend="auto"] - Extraction backend mode
 * @param {number} [defaultOptions.chunkSize=1500] - Default chunk size in characters
 * @param {number} [defaultOptions.maxChunks] - Optional default cap on returned chunks
 */
export function createVergeDocsExtractTool(defaultOptions = {}) {
  return {
    description:
      "Deterministically extract structured Markdown, typed tables, metadata, and section-aware RAG chunks " +
      "from legacy enterprise documents including Primavera P6 (.xer), Microsoft Visio (.vsdx), " +
      "IRS FIRE 1099 (.txt/.fire), OpenDocument (.ods/.odt/.odp), RTF, EML/MBOX, XPS, CSV, " +
      "and enterprise formats (.mpp, .pub, .mdb, .accdb, .wpd, .pst) via VergeDocs Airgap or Cloud API.",
    parameters: vergeDocsExtractParameters,
    async execute({ filePath, format, chunkSize, unmaskTin, maxChunks } = {}) {
      if (!filePath || typeof filePath !== "string" || !filePath.trim()) {
        throw new VergeDocsError(
          "missing_file_path",
          "The 'filePath' parameter must be a non-empty string.",
          400
        );
      }

      const resolvedChunkSize = chunkSize ?? defaultOptions.chunkSize ?? 1500;
      const result = await extractFile(filePath, {
        url: defaultOptions.url,
        apiKey: defaultOptions.apiKey,
        cloudUrl: defaultOptions.cloudUrl,
        backend: defaultOptions.backend ?? "auto",
        formatHint: format || undefined,
        chunkSize: resolvedChunkSize,
        unmaskTin: Boolean(unmaskTin),
      });

      const allChunks = Array.isArray(result.chunks) ? result.chunks : [];
      const chunkLimit = maxChunks ?? defaultOptions.maxChunks;
      const chunks =
        typeof chunkLimit === "number" && chunkLimit > 0
          ? allChunks.slice(0, chunkLimit)
          : allChunks;
      const tables = Array.isArray(result.tables) ? result.tables : [];

      return {
        ok: true,
        filePath,
        format: result.format,
        mediaType: result.media_type,
        engine: result.engine,
        elapsedMs: result.elapsed_ms,
        metadata: result.metadata || {},
        markdown: result.markdown || "",
        tableCount: tables.length,
        tables,
        chunkCount: allChunks.length,
        returnedChunks: chunks.length,
        chunks,
      };
    },
  };
}

/**
 * Default zero-config Vercel AI SDK tool definition.
 */
export const vergeDocsExtractTool = createVergeDocsExtractTool();

export default vergeDocsExtractTool;
