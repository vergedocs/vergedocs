#!/usr/bin/env node
/**
 * VergeDocs Dedicated Stdio MCP Server Entrypoint (`vergedocs-mcp`).
 *
 * Copyright (c) 2026 VergeDocs — https://vergedocs.com
 */

import { runStdioMcpServer } from "../src/mcp.js";

runStdioMcpServer().then((code) => {
  process.exitCode = code;
});
