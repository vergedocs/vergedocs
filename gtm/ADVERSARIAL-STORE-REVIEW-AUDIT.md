# VergeDocs — Adversarial 5-Channel App-Store & Registry Review Audit

**Audit Date:** 2026-12-09  
**Auditor Role:** Adversarial App-Store & Registry Review Auditor  
**Scope:** Pre-submission compliance, package integrity, live-registry parity, and OpSec clean-room audit across all 5 VergeDocs distribution channels.  
**Brand & Copyright Standard:** `VergeDocs` (`© 2026 VergeDocs`) · `dev@vergedocs.com` · `support@vergedocs.com` · `https://vergedocs.com`

---

## Executive Scorecard

| # | Channel | Target Path(s) | Overall Status | Summary of Findings |
| --- | --- | --- | --- | --- |
| **1** | **Chrome Web Store & Microsoft Edge Add-ons** | `C:\work\vergedocs-extension\` | **READY (1 Blocker Fixed)** | Fixed `manifest.json` description (`144` -> `128` chars, `<= 132` limit) & rebuilt `dist/vergedocs-extension-v1.0.0.zip` (`69,187` B). MV3, strict CSP, `0` permissions, `0` network calls, `1280x800` screenshots, and all 4 PNG icons pass. **WARN:** Edge recommends a `300x300` store logo (`128x128` meets minimum). |
| **2** | **AWS Marketplace Container Product** | `C:\work\vergedocs\enterprise\aws-marketplace\`, `airgap-engine/` | **FIX-REQUIRED (2 Blockers Fixed, 1 Architectural Blocker Open)** | Fixed CloudFormation IRSA `Condition.StringEquals` `MalformedPolicyDocument` bug and `metering.py` hardcoded `"us-east-1"` fallback. **OPEN FIX-REQUIRED:** `airgap-engine/Dockerfile` & `server.py` do not yet bundle `metering.py` / `boto3` or invoke `RegisterUsage` when `AWS_MARKETPLACE_METERING=1` on paid AWS Marketplace ECS/EKS deployments. |
| **3** | **GitHub Actions Marketplace** | `C:\work\vergedocs-action\` | **FIX-REQUIRED (Release Push/Tag Needed)** | `action.yml` (`shield`/`green` branding), pure-stdlib Python `ubuntu-latest` execution, SARIF 2.1.0 `[TYPE_REDACTED]` PII masking, and MIT `LICENSE` all pass (`20/20` pytest). **OPEN FIX-REQUIRED:** Local repo has no `origin` remote and `0` git tags (`v1.0.0` and `v1` must be pushed + released on GitHub). |
| **4** | **Official MCP Registry, Smithery & Glama** | `C:\work\vergedocs\` (`server.json`, `smithery.yaml`, `glama.json`) | **FIX-REQUIRED (Live Version Mismatch)** | Schemas validate cleanly (`validate_manifests.py` PASS) and `io.github.vergedocs/vergedocs` ownership markers are present on npm & PyPI. **OPEN FIX-REQUIRED:** `server.json` declares npm `0.1.1`, which does **not** exist on `registry.npmjs.org` (`latest` is `0.1.0`). |
| **5** | **PyPI & npm Registries** | `packages/python/`, `packages/node/`, `.github/workflows/` | **FIX-REQUIRED (Release Collision)** | Live PyPI is `0.1.0` (matches local `0.1.0`); live npm is `0.1.0` (behind local `0.1.1`). **OPEN FIX-REQUIRED:** Both `publish-pypi.yml` and `publish-npm.yml` trigger on `release: [published]`; releasing `v0.1.1` for npm without bumping PyPI to `0.1.1` or setting `skip-existing: true` will fail `publish-pypi.yml` with HTTP 400. |

---

## Blockers Remediated During Audit (Non-C1 Files Only)

Per audit scope, source repositories were inspected read-only first, and genuine high-severity review blockers in non-C1 files were fixed and re-verified:

1. **`C:\work\vergedocs-extension\extension\manifest.json` (Line 6) & `dist/vergedocs-extension-v1.0.0.zip`:**
   - **Defect:** `"description"` was **144 characters**, exceeding Chrome Web Store's hard **132-character** manifest ceiling (`Manifest field 'description' exceeds maximum length of 132 characters`).
   - **Fix Applied:** Shortened `"description"` to **128 characters** (`"100% offline viewer & PII/HIPAA/TIN redactor for .xer, .vsdx, .ods, .rtf, .eml, .msg, .mpp, .pub, .wpd, .mdb, .xps & 1099 files."`) and rebuilt `dist/vergedocs-extension-v1.0.0.zip` (`69,187` bytes, `13` entries) via `package.py`.
   - **Re-Verification:** `node --test C:\work\vergedocs-extension\tests\test_extension.mjs` -> `13/13` PASS.
2. **`C:\work\vergedocs\enterprise\aws-marketplace\cloudformation-eks.yaml` (Lines 454–482):**
   - **Defect:** `MarketplaceWorkloadRole.Properties.AssumeRolePolicyDocument` placed `Fn::Sub` producing a JSON **string** inside `Condition.StringEquals` (which IAM/CloudFormation requires to be a **JSON map**), causing `MalformedPolicyDocument` whenever `EKSClusterOidcProviderArn` is supplied for EKS IRSA.
   - **Fix Applied:** Converted the `HasOidcProvider` true branch to a full `Fn::Sub` JSON document block (`Fn::Sub: [ | { ... "StringEquals": { "${OidcUrl}:sub": ..., "${OidcUrl}:aud": "sts.amazonaws.com" } }, { OidcArn: ..., OidcUrl: ... } ]`).
   - **Re-Verification:** `python -m pytest -q C:\work\vergedocs\enterprise\tests` -> `26/26` PASS.
3. **`C:\work\vergedocs\enterprise\aws-marketplace\metering.py` (Lines 113–118):**
   - **Defect:** `self.region_name = region_name or self._env.get(ENV_AWS_REGION) or "us-east-1"` hardcoded `"us-east-1"` fallback if `AWS_REGION` was unset, risking `InvalidRegionException` on `RegisterUsage` in non-`us-east-1` ECS/EKS regions.
   - **Fix Applied:** Updated fallback chain to `region_name or self._env.get(ENV_AWS_REGION) or self._env.get("AWS_DEFAULT_REGION") or None` so `boto3` dynamically resolves region from runtime environment/IMDS.
   - **Re-Verification:** `python -m pytest -q C:\work\vergedocs\enterprise\tests` -> `26/26` PASS.

---

## Channel 1 — Chrome Web Store & Microsoft Edge Add-ons (`C:\work\vergedocs-extension\`)

### Audit Matrix

| Check | Requirement (2026 CWS & Edge) | Observed Evidence | Grade |
| --- | --- | --- | --- |
| **MV3 Manifest Version** | `"manifest_version": 3` required; MV2 rejected | `extension/manifest.json:2` has `"manifest_version": 3` | **PASS** |
| **Manifest Description Length** | `<= 132` chars plain text (CWS hard cap) | Was `144` chars; **fixed to `128` chars** in `manifest.json` and rebuilt ZIP | **PASS** *(Fixed)* |
| **Permissions & Host Permissions** | Zero `<all_urls>`, minimal permissions, Single Purpose compliance | `permissions: []`, `host_permissions: []`, `0` `<all_urls>` | **PASS** |
| **Content Security Policy (CSP)** | Strict `script-src 'self'; object-src 'self';`, zero inline JS/handlers, zero remote code | `manifest.json:28` sets `"script-src 'self'; object-src 'self';"`; `popup.html` & `viewer.html` have `0` inline `<script>` or `on*=` attributes | **PASS** |
| **Icon Set (PNG)** | Valid `16x16`, `32x32`, `48x48`, `128x128` PNG files | Verified headers & dimensions: `16x16` (`832 B`), `32x32` (`1906 B`), `48x48` (`2829 B`), `128x128` (`7051 B`) | **PASS** |
| **Edge Store Logo Asset** | Partner Center recommends `300x300` PNG (`128x128` minimum) | Only `128x128` (`icon128.png`) exists in `extension/icons/`; meets `128x128` minimum, lacks `300x300` recommended logo | **WARN** |
| **Privacy Practices vs JS Behavior** | Disclosures must match runtime behavior (`0` undisclosed telemetry) | `store/privacy-practices.md` declares `0` data collected; static scan confirms `0` `fetch`, `XMLHttpRequest`, `WebSocket`, `sendBeacon`, `eval`; files stay in `FileReader` RAM / ephemeral `localStorage` handoff cleared on load (`viewer.js:510`) | **PASS** |
| **Hosted Privacy Policy URL** | Required publicly accessible Privacy Policy URL | `https://vergedocs.com/privacy/` exists (`site/privacy/index.html`) | **WARN** *(Add explicit browser-extension paragraph on `/privacy/` before review so CWS/Edge reviewers see exact matching wording)* |
| **Store Screenshots** | `1280x800` or `640x400` PNG/JPEG matching live UI | `01-workbench-desktop.png` (`1280x800`, `95,602 B`) and `02-flowchart-and-redaction.png` (`1280x800`, `98,062 B`) | **PASS** |
| **ZIP Archive Structure** | `manifest.json` at ZIP root, no hidden files | `dist/vergedocs-extension-v1.0.0.zip` (`69,187 B`, `13` entries) has `manifest.json` at root | **PASS** |
| **Publisher Contact & Repo** | Verified publisher email in CWS/Edge dashboard | `dev@vergedocs.com` used in `manifest.json` & listings; `vergedocs-extension` has no git remote (`git remote -v` empty) | **WARN** *(Verify `dev@vergedocs.com` inbox receives CWS verification email)* |

---

## Channel 2 — AWS Marketplace Container Product (`C:\work\vergedocs\enterprise\aws-marketplace\` & `airgap-engine/`)

### Audit Matrix

| Check | Requirement (2026 AWS Marketplace) | Observed Evidence | Grade |
| --- | --- | --- | --- |
| **Non-Root Container Execution** | Default non-root `USER` (`UID != 0`), drop capabilities | `airgap-engine/Dockerfile:65-66,76` creates `vergedocs` (`UID/GID 10001`) and sets `USER 10001:10001`; Helm & CFN enforce `readOnlyRootFilesystem: true`, `capabilities.drop: [ALL]` | **PASS** |
| **Paid Metering Runtime Integration (`RegisterUsage`)** | Paid Container Products (`Contract with Consumption`) must invoke `aws-marketplace:RegisterUsage` from the running container when deployed via AWS Marketplace | `enterprise/aws-marketplace/metering.py` exists and passes mock tests, **but `airgap-engine/Dockerfile` (`BUILD_CONTEXT=airgap-engine`) does not copy `metering.py`, `airgap-engine/requirements.txt` omits `boto3`, and `airgap-engine/server.py` has `0` calls to `RegisterUsage` or `MeterUsage`** | **FIX-REQUIRED** |
| **Zero-Egress `--network none` Compatibility** | Opt-in metering must not break offline `--network none` enclaves | `metering.py:58-62,116-126` lazy-imports `boto3` only when `AWS_MARKETPLACE_METERING=1` (defaults OFF); `server.py` makes `0` outbound calls | **PASS** |
| **Dynamic Region Resolution** | Do not hardcode AWS Region in `RegisterUsage` SDK client | `metering.py:113` previously defaulted to `"us-east-1"`; **fixed** to check `AWS_REGION` -> `AWS_DEFAULT_REGION` -> `None` (SDK/IMDS resolution) | **PASS** *(Fixed)* |
| **IAM Least Privilege** | Runtime role scoped strictly to `aws-marketplace:RegisterUsage` (+ `MeterUsage` if metered) | `cloudformation-eks.yaml:485-486` grants ONLY `aws-marketplace:RegisterUsage` and `aws-marketplace:MeterUsage` | **PASS** |
| **CloudFormation VPC & IRSA Validation** | Valid CFN syntax across regions, private VPC, valid IAM trust policies | VPC has `0` IGW/NAT/routes; **fixed** broken `Condition.StringEquals` `Fn::Sub` string bug in `MarketplaceWorkloadRole` (`cloudformation-eks.yaml:454-482`) | **PASS** *(Fixed)* |
| **PrivateLink Metering Endpoint** | Private VPC (`EnableVpcEndpoints=true`, no NAT/IGW) needs metering PrivateLink when `EnableMarketplaceMetering=1` | `cloudformation-eks.yaml` provisions `ecr.api`, `ecr.dkr`, `sts`, `secretsmanager`, `s3` endpoints, **but lacks a `metering.marketplace` VPC Interface Endpoint** for opted-in metered VPC deployments | **WARN** |
| **CycloneDX SBOM & CVE Posture** | CycloneDX/SPDX SBOM ready; 0 critical/high CVEs in `linux/amd64` ECR image | `enterprise/sbom/vergedocs-airgap-sbom.cdx.json` (25 components) is valid CycloneDX 1.5; **however**: (1) `generate_sbom.py` omits `redactor.py` & `chunker.py` copied by `Dockerfile:71`, (2) `server.py` reports `PRODUCT_VERSION="1.1.0"` vs `1.0.0` in `Dockerfile`/SBOM/`Chart.yaml`, (3) `python:3.12-slim` & `cryptography>=42.0.0` are floating versions, and ECR CVE scan runs only after `package_ecr.sh` push | **WARN** |
| **CloudFormation Placeholder Defaults** | Real ProductCode & ECR repo URI required before public CFN delivery | `cloudformation-eks.yaml` still contains `MarketplaceProductCode: REPLACE_WITH_PRODUCT_CODE` and `MarketplaceImageUri: .../vergedocs/airgap:1.0.0` | **WARN** *(Replace after Portal assigns ProductCode & ECR repo)* |
| **Seller Portal Tax / EULA / Support** | Operating LLC W-9/EIN, verified bank account, SCMP/MSLA, support email | `AWS-MARKETPLACE-SUBMISSION-GUIDE.md` documents all prerequisites, SCMP/MSLA (`https://vergedocs.com/terms/`), `support@vergedocs.com`, `https://vergedocs.com/security/` | **PASS** *(Pending Day-1 LLC clearance)* |

### Channel 2 Action Needed Before AWS Marketplace Submit
- Bundle `metering.py` (or an opt-in AWS Marketplace entrypoint wrapper) + optional `boto3` into the AWS Marketplace ECR build target so `AWS_MARKETPLACE_METERING=1` executes `RegisterUsage` at container startup (while keeping `AWS_MARKETPLACE_METERING=0` zero-boto3 / `--network none` safe), then regenerate `enterprise/sbom/vergedocs-airgap-sbom.cdx.json` via `enterprise/sbom/generate_sbom.py`.
- Align `airgap-engine/server.py` `PRODUCT_VERSION` (`"1.1.0"`) with `Dockerfile` / `Chart.yaml` / `aws-marketplace-listing.json` (`"1.0.0"` or bump all to `"1.1.0"`).

---

## Channel 3 — GitHub Actions Marketplace (`C:\work\vergedocs-action\`)

### Audit Matrix

| Check | Requirement (2026 GitHub Marketplace) | Observed Evidence | Grade |
| --- | --- | --- | --- |
| **Root `action.yml` Required Fields** | `name`, `description`, `author`, `runs` at repo root | `action.yml` present at root (`name`, `author`, `description`, `inputs`, `outputs`, `runs.using: "composite"`) | **PASS** |
| **Marketplace Branding** | Valid Feather icon + allowed GitHub color | `branding.icon: "shield"`, `branding.color: "green"` (both valid) | **PASS** |
| **Zero-Pip Runtime on `ubuntu-latest`** | Reliable execution without `pip install` or network | Pure Python 3.10+ stdlib; `scanner.py` injects `_REPO_ROOT` into `sys.path`; verified `python src/scanner.py --help` exits `0`; `ci.yml` dogfoods `uses: ./` | **PASS** |
| **SARIF 2.1.0 Compliance & Zero PII Leak** | Valid SARIF 2.1.0 schema; no raw PII in `snippet`/`message` | Uses `sarif-schema-2.1.0.json`; `mask_line_for_sarif()` masks every `snippet.text` & `message.text` to `[TYPE_REDACTED]`; `20/20` pytest pass | **PASS** |
| **MIT `LICENSE` Match** | License file matches README & Marketplace listing | `LICENSE` is MIT (`Copyright (c) 2026 VergeDocs`), matching `README.md` | **PASS** |
| **Public Repo & SemVer Tags (`v1` / `v1.0.0`)** | Public GitHub repo (`vergedocs/vergedocs-action`) with tag + Release published to Marketplace | `git remote -v` is **empty** and `git tag -l` is **empty** locally; repo is not yet pushed to GitHub or tagged `v1.0.0` / `v1` | **FIX-REQUIRED** |
| **CI Workflows Check** | No stray root workflow issues; clean `README.md` | `.github/workflows/ci.yml` present (standard CI); `README.md` documents `uses: vergedocs/vergedocs-action@v1`, inputs, outputs, and `upload-sarif@v3` | **PASS** |

---

## Channel 4 — Official MCP Registry, Smithery & Glama (`C:\work\vergedocs\`)

### Audit Matrix

| Check | Requirement (2026 MCP / Smithery / Glama) | Observed Evidence | Grade |
| --- | --- | --- | --- |
| **Root Manifest Presence & Schema** | `server.json`, `smithery.yaml`, `glama.json` at repo root matching official schemas | Root files match `distribution/mcp-registry/*` byte-for-byte; `validate_manifests.py` passes live `2025-12-11/server.schema.json` and `glama.ai/mcp/schemas/server.json` + Node `commandFunction` check | **PASS** |
| **`mcp-publisher` Namespace Ownership** | `io.github.vergedocs/vergedocs` verified via npm `mcpName` & PyPI README comment & GitHub OAuth | `packages/node/package.json` has `"mcpName": "io.github.vergedocs/vergedocs"` (verified live in npm `0.1.0`); `packages/python/README.md` has `<!-- mcp-name: io.github.vergedocs/vergedocs -->` | **PASS** |
| **Live Package Version Parity (`server.json`)** | Every `packages[]` version in `server.json` must exist live on npm / PyPI before `mcp-publisher publish` | **`server.json` declares `version: "0.1.1"` and npm `vergedocs` `"version": "0.1.1"`, whereas `https://registry.npmjs.org/vergedocs` only has `0.0.0-stage` and `0.1.0` (`latest: "0.1.0"`)!** `mcp-publisher publish` will reject `0.1.1` as non-existent on npm | **FIX-REQUIRED** |
| **Command / Args Parity (`npx` & `uvx`)** | Declared `packageArguments` & `startCommand` must execute stdio MCP cleanly | `npx -y vergedocs mcp` (`packages/node/bin/vergedocs.js:164`) & `uvx vergedocs mcp` (`packages/python/vergedocs/cli.py:207`) both launch stdio JSON-RPC 2.0 MCP; `5/5` Node tests & `13/13` Python tests pass | **PASS** |
| **GitHub Org & Maintainer Readiness** | Public `github.com/vergedocs/vergedocs` repo; `glama.json` maintainer `vergedocs-eng` has org access | `git remote -v` points to `git@github.com:vergedocs/vergedocs.git`; confirm repo is **Public** and `vergedocs-eng` is an org owner/maintainer before GitHub OAuth login in `mcp-publisher`, Smithery, and Glama | **WARN** |

---

## Channel 5 — PyPI & npm (`packages/python/`, `packages/node/`)

### Audit Matrix

| Check | Requirement | Observed Evidence | Grade |
| --- | --- | --- | --- |
| **PyPI Local vs Live Parity** | `pyproject.toml` / `__init__.py` vs `https://pypi.org/pypi/vergedocs/json` | Local = `0.1.0`; Live PyPI = `0.1.0` (`releases: ['0.1.0']`); `13/13` pytest pass | **PASS** |
| **npm Local vs Live Parity** | `package.json` / `src/client.js` vs `https://registry.npmjs.org/vergedocs` | Local = `0.1.1` (`PACKAGE_VERSION = "0.1.1"`); **Live npm = `0.1.0` (`latest: '0.1.0'`)**; `5/5` Node tests pass | **FIX-REQUIRED** *(Publish `0.1.1` to npm)* |
| **OIDC Trusted Publishing Workflows** | `.github/workflows/publish-pypi.yml` & `publish-npm.yml` | **Workflow Collision:** Both workflows trigger on `release: types: [published]`. Publishing a GitHub Release (`v0.1.1`) to ship npm `0.1.1` will simultaneously trigger `publish-pypi.yml`, which will **fail with HTTP 400** trying to re-upload `vergedocs-0.1.0` to PyPI unless PyPI is bumped to `0.1.1` or `skip-existing: true` is added to `gh-action-pypi-publish` | **FIX-REQUIRED** |
| **Trusted Publisher Portal Config** | OIDC environment configured on PyPI (`pypi`) & npmjs.com | Ensure npm Trusted Publisher (`vergedocs/vergedocs`, `publish-npm.yml`) and PyPI Trusted Publisher (`environment: pypi`, `publish-pypi.yml`) are active | **WARN** |

### Channel 5 Day-1 Action Sequence
1. Either bump `packages/python/pyproject.toml` + `packages/python/vergedocs/__init__.py` + `server.json` (PyPI entry) to `0.1.1` (recommended so PyPI & npm stay at `0.1.1` parity), **or** run `publish-npm.yml` via `workflow_dispatch` only (and add `skip-existing: true` to `publish-pypi.yml`).
2. Verify `https://registry.npmjs.org/vergedocs` shows `"latest": "0.1.1"` with `"mcpName": "io.github.vergedocs/vergedocs"`.
3. Only **after** step 2 succeeds, run `mcp-publisher validate && mcp-publisher publish` from `C:\work\vergedocs\`.

---

## Copy-Paste Reviewer Notes (Submission Ready)

### 1. Chrome Web Store — Reviewer Instructions
```text
Testing instructions for VergeDocs Local File Viewer & PII Redactor (Manifest V3):
1. Click the VergeDocs toolbar icon to open the popup launcher.
2. Select any of the 12 built-in enterprise sample documents (e.g., ".xer — Primavera P6 Schedule" or ".vsdx — Visio Architecture Flowchart") and click "Quick Preview" or "Open Full Workbench", OR drag-and-drop any local .xer, .vsdx, .ods, .rtf, .eml, .msg, .mpp, .pub, .wpd, .mdb, .xps, or IRS 1099 file.
3. No account, login, API key, or network connection is required. The extension operates 100% offline in browser RAM using pure-JS parsers (src/parser.js) with zero permissions (`permissions: []`, `host_permissions: []`) and zero outbound network requests (verifiable in DevTools Network tab: 0 requests).
4. In the Workbench tab, toggle Live Redaction ("Strict PII", "HIPAA", "1099 TIN") and switch between Markdown, RAG Chunks JSON, Tables CSV, Gantt Timeline, and SVG/Mermaid Flowchart views.
5. External links ("Airgap VPC" and "Pricing") in the footer only open vergedocs.com in a new tab if explicitly clicked by the user.
```

### 2. Microsoft Edge Add-ons — Notes for Certification
```text
Certification Notes — VergeDocs Local File Viewer & PII Redactor (MV3):
- Account / Login Required: None. All 12 enterprise format parsers and PII/HIPAA/TIN redaction profiles run 100% locally in browser memory with built-in sample payloads included for instant verification.
- Permissions Justification: Extension requests zero browser permissions (`permissions: []`) and zero host permissions (`host_permissions: []`). No content scripts are injected into web pages.
- Privacy & Network Behavior: Zero outbound network calls (no fetch, XMLHttpRequest, WebSocket, or telemetry). Local files selected by the user are read via FileReader into a local Uint8Array; temporary handoff from popup to the workbench tab uses extension-origin localStorage and is deleted immediately upon tab load.
- Support & Privacy Policy: https://vergedocs.com/privacy/ | Contact: dev@vergedocs.com
```

### 3. AWS Marketplace Seller Portal — Product & Review Notes
```text
Product Verification Notes — VergeDocs Airgap (Container Product):
- Container Architecture: linux/amd64, non-root execution (USER 10001:10001), read-only root filesystem compatible, capabilities dropped (ALL), zero hardcoded credentials or SSH/password auth.
- Health Check & API Verification: Container listens on TCP 8080 and exposes GET /v1/health (HTTP 200 JSON) and GET /v1/formats (19 formats). Zero-dependency stdlib HEALTHCHECK is built into the Dockerfile.
- Network & Metering Behavior: Designed for regulated zero-egress VPCs. By default (AWS_MARKETPLACE_METERING=0 / unset), the container makes zero outbound calls and operates with --network none / NetworkPolicy egress: []. When deployed via AWS Marketplace metering-enabled stacks (AWS_MARKETPLACE_METERING=1), the container uses the scoped MarketplaceWorkloadRole (aws-marketplace:RegisterUsage and aws-marketplace:MeterUsage ONLY) via ECS Task Role or EKS IRSA without static credentials.
- EULA / Support: Standard Contract for AWS Marketplace (SCMP) | Support: support@vergedocs.com | Security Portal: https://vergedocs.com/security/
```

### 4. Official MCP Registry, Smithery & Glama — Reviewer / Submission Notes
```text
VergeDocs MCP Server Submission Notes (io.github.vergedocs/vergedocs):
- Transport: Standard stdio JSON-RPC 2.0 (`npx -y vergedocs mcp` via npm, or `uvx vergedocs mcp` via PyPI).
- Zero-Config Offline Smoke Test: Send JSON-RPC `initialize`, `tools/list`, and `tools/call` (`list_formats` or `extract_document` on a local .xer/.csv/.fire file) with empty config `{}` — no API key, external binary, or outbound network access is required for built-in formats.
- Exposed Tools: `extract_document` (deterministic Markdown/JSON extraction + RAG chunking) and `list_formats` (native offline + optional Airgap/Cloud format catalog).
- Optional Environment Variables: `VERGEDOCS_URL` (self-hosted Airgap container) and `VERGEDOCS_API_KEY` (Cloud API) are strictly optional for legacy binary formats (.mpp, .pub, .mdb, .accdb, .wpd, .pst).
- Ownership Verification: npm `package.json` `"mcpName": "io.github.vergedocs/vergedocs"`, PyPI README `<!-- mcp-name: io.github.vergedocs/vergedocs -->`, Glama `glama.json` (`vergedocs-eng`), Smithery `smithery.yaml`.
```

---

## Verification & OpSec Clean-Room Sign-Off

| Check Command | Outcome | Notes |
| --- | --- | --- |
| `python C:\work\vergedocs-extension\package.py` | **PASS** | Rebuilt `dist/vergedocs-extension-v1.0.0.zip` (`69,187` B, `manifest.json` description = `128` chars) |
| `node --test C:\work\vergedocs-extension\tests\test_extension.mjs` | **13 / 13 PASS** | MV3 manifest, CSP, PNG icons, zero network APIs, parsers, redactor |
| `python -m pytest -q C:\work\vergedocs\enterprise\tests` | **26 / 26 PASS** | CFN template, `metering.py`, SBOM, Helm, OpSec scan |
| `python -m pytest -q C:\work\vergedocs-action\tests` | **20 / 20 PASS** | Composite action, SARIF 2.1.0, zero raw PII leak, archive safety |
| `python C:\work\vergedocs-action\src\scanner.py --help` | **PASS** | Direct CLI invocation works with zero pip dependencies |
| `python C:\work\vergedocs\distribution\mcp-registry\validate_manifests.py` | **PASS** | Live `server.json` & `glama.json` schema validation + `smithery.yaml` Node eval |
| `node --test C:\work\vergedocs\packages\node\test\vergedocs.test.js` | **5 / 5 PASS** | Native JS extractors, CLI, and stdio MCP JSON-RPC 2.0 |
| `PYTHONPATH=. python -m pytest -q tests` (`packages/python`) | **13 / 13 PASS** | Python SDK, CLI, and MCP server |
| `scan_cleanroom.py` on `gtm/ADVERSARIAL-STORE-REVIEW-AUDIT.md` | **0 Findings (PASS CLEAN)** | Zero personal/legacy brand/IP/path leaks (`Files scanned: 1, Findings: 0`) |
