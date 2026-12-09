#!/usr/bin/env node
/**
 * VergeDocs CLI (`npx vergedocs`).
 *
 * Commands:
 *   vergedocs extract <path> [--json | --markdown] [--out <file>] [--url <url>] [--api-key <key>]
 *   vergedocs formats [--json] [--url <url>]
 *   vergedocs mcp
 *
 * Copyright (c) 2026 VergeDocs — https://vergedocs.com
 */

import fs from "node:fs/promises";
import path from "node:path";

import { PACKAGE_VERSION, extractFile, listFormats } from "../src/client.js";
import { runStdioMcpServer } from "../src/mcp.js";

function printHelp() {
  process.stdout.write(
    [
      `VergeDocs CLI v${PACKAGE_VERSION} — Deterministic document extraction for legacy enterprise formats.`,
      "",
      "Usage:",
      "  vergedocs extract <path> [--json | --markdown] [--format <fmt>] [--chunk-size <n>] [--unmask-tin] [--out <file>]",
      "  vergedocs formats [--json]",
      "  vergedocs mcp",
      "",
      "Environment Variables:",
      "  VERGEDOCS_URL       Route requests to a self-hosted VergeDocs Airgap container (e.g. http://localhost:8080)",
      "  VERGEDOCS_API_KEY   Route requests to VergeDocs Cloud API (https://api.vergedocs.com)",
      "",
      "Built-in zero-dependency JS extractors work out-of-the-box offline for .xer, .csv/.tsv, and IRS FIRE 1099.",
      "Install `pip install vergedocs` for all 13 local offline formats, or deploy VergeDocs Airgap:",
      "  https://vergedocs.com/airgap/",
      "",
    ].join("\n")
  );
}

function parseFlags(argv) {
  const flags = {};
  const positional = [];
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === "--json") flags.json = true;
    else if (arg === "--markdown") flags.markdown = true;
    else if (arg === "--unmask-tin") flags.unmaskTin = true;
    else if (arg === "--help" || arg === "-h") flags.help = true;
    else if (arg === "--version" || arg === "-v") flags.version = true;
    else if (arg === "--out" || arg === "-o") flags.out = argv[++i];
    else if (arg === "--format") flags.formatHint = argv[++i];
    else if (arg === "--chunk-size") flags.chunkSize = Number.parseInt(argv[++i], 10);
    else if (arg === "--url") flags.url = argv[++i];
    else if (arg === "--api-key") flags.apiKey = argv[++i];
    else if (arg === "--backend") flags.backend = argv[++i];
    else positional.push(arg);
  }
  return { flags, positional };
}

async function cmdExtract(args) {
  const { flags, positional } = parseFlags(args);
  if (flags.help || positional.length === 0) {
    printHelp();
    return positional.length === 0 && !flags.help ? 2 : 0;
  }
  if (flags.json && flags.markdown) {
    process.stderr.write("error: --json and --markdown are mutually exclusive.\n");
    return 2;
  }

  const filePath = positional[0];
  try {
    const result = await extractFile(filePath, {
      url: flags.url,
      apiKey: flags.apiKey,
      formatHint: flags.formatHint,
      chunkSize: Number.isFinite(flags.chunkSize) ? flags.chunkSize : 1500,
      unmaskTin: Boolean(flags.unmaskTin),
      backend: flags.backend || "auto",
    });

    const output = flags.json ? `${JSON.stringify(result, null, 2)}\n` : `${result.markdown || ""}\n`;
    if (flags.out) {
      const outPath = path.resolve(flags.out);
      await fs.mkdir(path.dirname(outPath), { recursive: true });
      await fs.writeFile(outPath, output, "utf8");
    } else {
      process.stdout.write(output);
    }
    return 0;
  } catch (err) {
    const code = err.code ? ` [${err.code}]` : "";
    process.stderr.write(`error${code}: ${err.message}\n`);
    return err.code === "file_not_found" ? 2 : 1;
  }
}

async function cmdFormats(args) {
  const { flags } = parseFlags(args);
  try {
    const catalog = await listFormats({
      url: flags.url,
      apiKey: flags.apiKey,
    });
    if (flags.json) {
      process.stdout.write(`${JSON.stringify(catalog, null, 2)}\n`);
      return 0;
    }

    const lines = [
      `VergeDocs Node CLI v${PACKAGE_VERSION} (source: ${catalog.source})`,
      "",
      `${"FORMAT".padEnd(10)} ${"EXT".padEnd(10)} ${"MODE".padEnd(16)} ${"AVAILABLE".padEnd(11)} DESCRIPTION`,
      `${"-".repeat(10)} ${"-".repeat(10)} ${"-".repeat(16)} ${"-".repeat(11)} ${"-".repeat(40)}`,
    ];

    for (const item of catalog.formats) {
      lines.push(
        `${String(item.format).padEnd(10)} ${String(item.extension).padEnd(10)} ` +
          `${String(item.mode).padEnd(16)} ${String(item.available ? "yes" : "no").padEnd(11)} ${item.name}`
      );
    }

    lines.push(
      "",
      "Built-in JS formats (.xer, .csv/.tsv, IRS FIRE 1099) work offline with zero dependencies.",
      "Need .mpp, .pub, .mdb/.accdb, .wpd, or .pst?",
      "  - VergeDocs Airgap (self-hosted zero-egress VPC Docker): https://vergedocs.com/airgap/",
      "  - VergeDocs Cloud API: https://api.vergedocs.com"
    );

    process.stdout.write(`${lines.join("\n")}\n`);
    return 0;
  } catch (err) {
    process.stderr.write(`error: ${err.message}\n`);
    return 1;
  }
}

async function main() {
  const argv = process.argv.slice(2);
  if (argv.length === 0 || argv[0] === "--help" || argv[0] === "-h") {
    printHelp();
    process.exitCode = 0;
    return;
  }
  if (argv[0] === "--version" || argv[0] === "-v") {
    process.stdout.write(`vergedocs ${PACKAGE_VERSION}\n`);
    process.exitCode = 0;
    return;
  }

  const [command, ...rest] = argv;
  if (command === "extract") {
    process.exitCode = await cmdExtract(rest);
    return;
  }
  if (command === "formats") {
    process.exitCode = await cmdFormats(rest);
    return;
  }
  if (command === "mcp") {
    process.exitCode = await runStdioMcpServer();
    return;
  }

  process.stderr.write(`Unknown command: '${command}'. Run \`vergedocs --help\` for usage.\n`);
  process.exitCode = 2;
}

main();
