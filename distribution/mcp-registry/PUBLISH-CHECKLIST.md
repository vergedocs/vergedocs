# VergeDocs — 5-Minute MCP Registry & Directory Publish Checklist

Run this clean-room sequence in order the instant `vergedocs` `0.1.0` is ready to publish. Every step uses clean VergeDocs identities (`vergedocs` org, `vergedocs-eng` GitHub account, `dev@vergedocs.com`) with **zero legacy keys or external references**.

---

## Pre-Flight (30 seconds)

### 1. Verify Package Ownership Markers (Required by Official MCP Registry)

Before uploading to npm and PyPI, confirm both packages carry the matching MCP Registry ownership proof for `io.github.vergedocs/vergedocs`:

- **npm (`packages/node/package.json`):** ensure top-level field is present:
  ```json
  "mcpName": "io.github.vergedocs/vergedocs"
  ```
- **PyPI (`packages/python/README.md`):** ensure the following line (or HTML comment) is present in the published README:
  ```markdown
  <!-- mcp-name: io.github.vergedocs/vergedocs -->
  ```
- **GitHub repo root (`https://github.com/vergedocs/vergedocs`):** copy `server.json`, `smithery.yaml`, and `glama.json` from `distribution/mcp-registry/` to the repository root and push to `main`.

### 2. Run Manifest & OpSec Validator

```bash
python distribution/mcp-registry/validate_manifests.py
```

Confirm `0` schema errors and `0` OpSec leaks before proceeding.

---

## Step 1 — Publish PyPI Package (`vergedocs==0.1.0`) (~60 seconds)

```bash
cd packages/python
python -m build
twine check dist/*
twine upload dist/*
```

Verify live on PyPI:
```bash
pip index versions vergedocs
# Quick smoke test in an isolated environment:
uvx vergedocs --version
```

---

## Step 2 — Publish npm Package (`vergedocs@0.1.0`) (~45 seconds)

```bash
cd packages/node
npm test
npm pack --dry-run
npm publish --access public
```

Verify live on npm:
```bash
npx -y vergedocs --version
```

---

## Step 3 — Publish to Official MCP Registry (`mcp-publisher`) (~60 seconds)

Authenticate using **clean GitHub Organization OAuth** under `vergedocs-eng` (member/owner of `github.com/vergedocs`). Do **not** import or reuse any existing/legacy Ed25519 signing keys.

### Install `mcp-publisher` (if not installed)

```bash
# macOS / Linux (Homebrew)
brew install mcp-publisher

# Or Go / prebuilt release binary from https://github.com/modelcontextprotocol/registry/releases
```

### Authenticate, Validate & Publish

```bash
# From the repository root containing server.json
mcp-publisher login github
# -> Complete OAuth browser flow signed into GitHub as `vergedocs-eng` (vergedocs org)

# Optional: inspect or bootstrap schema defaults (keep our validated server.json!)
# mcp-publisher init

# Validate server.json against the live MCP Registry schema
mcp-publisher validate

# Publish io.github.vergedocs/vergedocs v0.1.0
mcp-publisher publish
```

Verify live in the Official MCP Registry:
```bash
curl -s "https://registry.modelcontextprotocol.io/v0/servers?search=vergedocs"
```

---

## Step 4 — Publish to Smithery (~45 seconds)

1. Confirm `smithery.yaml` is committed at the root of `https://github.com/vergedocs/vergedocs`.
2. Sign in to `https://smithery.ai` via GitHub (`vergedocs-eng`).
3. Click **Add Server** -> select `vergedocs/vergedocs`.
4. Smithery detects `smithery.yaml` (`startCommand.type: stdio`, `npx -y vergedocs mcp`, `exampleConfig: {}`).
5. Trigger build/inspection and verify `extract_document` and `list_formats` appear in the tool list.

---

## Step 5 — Claim & Index on Glama (~30 seconds)

1. Confirm `glama.json` (`"maintainers": ["vergedocs-eng"]`) is committed at the root of `https://github.com/vergedocs/vergedocs`.
2. Sign in to `https://glama.ai/mcp/servers` via GitHub (`vergedocs-eng`).
3. Submit `https://github.com/vergedocs/vergedocs` and click **Claim Ownership** (verified automatically via `glama.json`).

---

## Step 6 — Directory Submissions & Awesome-List PRs (~60 seconds)

Use the exact copy-paste blocks in `AWESOME-PR-SNIPPETS.md`:

1. **PulseMCP:** Submit at `https://www.pulsemcp.com/submit` (or verify auto-ingestion from Official MCP Registry).
2. **MCP.so:** Submit at `https://mcp.so/submit` using the exact table fields and client JSON snippet.
3. **`punkpeye/awesome-mcp-servers`:** Open PR under `vergedocs-eng` adding the `🐍 📇 🏠` bullet.
4. **`awesome-rag` / `awesome-llm`:** Open PRs under `vergedocs-eng` using the concise parser bullets.

---

## Post-Publish Verification Checklist

- [ ] `https://pypi.org/project/vergedocs/` shows `0.1.0` with MIT license and `https://vergedocs.com` links
- [ ] `https://www.npmjs.com/package/vergedocs` shows `0.1.0` with `"mcpName": "io.github.vergedocs/vergedocs"`
- [ ] `https://registry.modelcontextprotocol.io/v0/servers?search=vergedocs` returns `io.github.vergedocs/vergedocs`
- [ ] Smithery listing loads `extract_document` and `list_formats` cleanly with `{}` config
- [ ] Glama listing shows verified maintainer `vergedocs-eng`
- [ ] PulseMCP & MCP.so submissions confirmed
- [ ] `awesome-mcp-servers` and `awesome-rag` PRs open under `vergedocs-eng`

---

*© 2026 VergeDocs · `dev@vergedocs.com` · `support@vergedocs.com`*
