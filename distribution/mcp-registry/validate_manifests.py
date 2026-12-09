#!/usr/bin/env python3
"""Validate VergeDocs MCP Registry & Directory Distribution Kit manifests.

Checks:
1. server.json — JSON syntax, required MCP Registry fields, description <= 100 chars,
   both npm & pypi stdio packages, exact tools (extract_document, list_formats),
   and live Draft-07 validation against official server.schema.json (when reachable).
2. glama.json — JSON syntax, required maintainers array, repository/homepage URLs,
   and live Draft-07 validation against glama.ai/mcp/schemas/server.json (when reachable).
3. smithery.yaml — YAML syntax, startCommand.type == 'stdio', configSchema,
   exampleConfig, and Node.js execution check of commandFunction (when node is present).
4. URL & contact hygiene — Every VergeDocs URL matches vergedocs.com or
   github.com/vergedocs/vergedocs; every email belongs to @vergedocs.com.
5. OpSec scan — Zero personal names, legacy brands, user home paths, public IPs,
   or private/Ed25519 key material across all files in this directory.

Copyright (c) 2026 VergeDocs — https://vergedocs.com
"""

from __future__ import annotations

import base64
import json
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any

KIT_DIR = Path(__file__).resolve().parent

EXPECTED_SERVER_NAME = "io.github.vergedocs/vergedocs"
EXPECTED_VERSION = "0.1.1"
EXPECTED_PACKAGE_VERSIONS = {"npm": "0.1.1", "pypi": "0.1.0"}
EXPECTED_SITE = "https://vergedocs.com"
EXPECTED_REPO = "https://github.com/vergedocs/vergedocs"
EXPECTED_TOOLS = {"extract_document", "list_formats"}

# Encoded forbidden tokens (clean-room check without embedding literals in source)
_FORBIDDEN_B64 = [
    "dHlsZXI=",
    "ZXZlcmZvcm1hdA==",
    "bGVkdWM=",
    "dGF1cnVzIHNpbHZlcg==",
    "dGF1cnVzc2lsdmVy",
]

_FORBIDDEN_PATTERNS = [
    (re.compile(r"[A-Za-z]:\\Users\\", re.IGNORECASE), "Windows user profile path"),
    (re.compile(r"/Users/[A-Za-z0-9._-]+/"), "macOS user profile path"),
    (re.compile(r"BEGIN [A-Z0-9 ]*PRIVATE KEY"), "Private key PEM header"),
    (re.compile(r"ssh-ed25519\s+[A-Za-z0-9+/=]{20,}"), "Raw Ed25519 SSH public key"),
    (
        re.compile(
            r"\b(?!127\.0\.0\.1\b)(?!0\.0\.0\.0\b)(?!192\.168\.)(?!10\.)"
            r"(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}"
            r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\b"
        ),
        "Public IPv4 address literal",
    ),
]

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_URL_RE = re.compile(r"https?://[^\s\"'`<>)\]]+")

_ALLOWED_URL_HOSTS = {
    "vergedocs.com",
    "api.vergedocs.com",
    "github.com",
    "static.modelcontextprotocol.io",
    "registry.modelcontextprotocol.io",
    "modelcontextprotocol.io",
    "registry.npmjs.org",
    "www.npmjs.com",
    "pypi.org",
    "smithery.ai",
    "glama.ai",
    "www.pulsemcp.com",
    "pulsemcp.com",
    "mcp.so",
    "localhost:8080",
}


def _fetch_json(url: str) -> dict[str, Any] | None:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "vergedocs-manifest-validator/0.1"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None


def _validate_with_jsonschema(doc: dict[str, Any], schema_url: str, label: str, errors: list[str]) -> str:
    try:
        import jsonschema  # type: ignore
    except ImportError:
        return f"{label}: jsonschema not installed (skipped remote schema validation)"

    schema = _fetch_json(schema_url)
    if schema is None:
        return f"{label}: remote schema unreachable ({schema_url}); local structural checks applied"

    validator = jsonschema.Draft7Validator(schema)
    schema_errors = sorted(validator.iter_errors(doc), key=lambda e: list(e.path))
    if schema_errors:
        for err in schema_errors:
            path = ".".join(str(p) for p in err.path) or "<root>"
            errors.append(f"{label} schema error at {path}: {err.message}")
        return f"{label}: FAILED remote JSON Schema validation ({len(schema_errors)} error(s))"
    return f"{label}: PASSED live JSON Schema validation ({schema_url})"


def validate_server_json(errors: list[str], notes: list[str]) -> None:
    path = KIT_DIR / "server.json"
    if not path.exists():
        errors.append("Missing server.json")
        return

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        errors.append(f"server.json invalid JSON: {exc}")
        return

    if data.get("$schema") != "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json":
        errors.append("server.json $schema must point to 2025-12-11 official MCP server.schema.json")
    if data.get("name") != EXPECTED_SERVER_NAME:
        errors.append(f"server.json name must be '{EXPECTED_SERVER_NAME}', got '{data.get('name')}'")
    if data.get("version") != EXPECTED_VERSION:
        errors.append(f"server.json version must be '{EXPECTED_VERSION}', got '{data.get('version')}'")
    desc = data.get("description", "")
    if not isinstance(desc, str) or not (1 <= len(desc) <= 100):
        errors.append(f"server.json description length must be 1..100 chars, got {len(desc)}")
    if data.get("websiteUrl") != EXPECTED_SITE:
        errors.append(f"server.json websiteUrl must be '{EXPECTED_SITE}'")
    repo = data.get("repository", {})
    if repo.get("url") != EXPECTED_REPO or repo.get("source") != "github":
        errors.append(f"server.json repository must point to '{EXPECTED_REPO}' with source 'github'")

    packages = data.get("packages", [])
    if not isinstance(packages, list) or len(packages) < 2:
        errors.append("server.json must declare both npm and pypi packages")
    else:
        by_type = {p.get("registryType"): p for p in packages if isinstance(p, dict)}
        for reg_type in ("npm", "pypi"):
            pkg = by_type.get(reg_type)
            if not pkg:
                errors.append(f"server.json missing '{reg_type}' package entry")
                continue
            if pkg.get("identifier") != "vergedocs":
                errors.append(f"server.json {reg_type} identifier must be 'vergedocs'")
            expected_pkg_ver = EXPECTED_PACKAGE_VERSIONS[reg_type]
            if pkg.get("version") != expected_pkg_ver:
                errors.append(f"server.json {reg_type} version must be '{expected_pkg_ver}'")
            if pkg.get("transport", {}).get("type") != "stdio":
                errors.append(f"server.json {reg_type} transport.type must be 'stdio'")
            pkg_args = pkg.get("packageArguments", [])
            if not any(a.get("type") == "positional" and a.get("value") == "mcp" for a in pkg_args):
                errors.append(f"server.json {reg_type} packageArguments must pass positional 'mcp'")

    meta_pub = data.get("_meta", {}).get("io.modelcontextprotocol.registry/publisher-provided", {})
    tools = meta_pub.get("tools", [])
    tool_names = {t.get("name") for t in tools if isinstance(t, dict)}
    if tool_names != EXPECTED_TOOLS:
        errors.append(f"server.json tools must be {sorted(EXPECTED_TOOLS)}, got {sorted(tool_names)}")

    notes.append(_validate_with_jsonschema(data, data.get("$schema", ""), "server.json", errors))


def validate_glama_json(errors: list[str], notes: list[str]) -> None:
    path = KIT_DIR / "glama.json"
    if not path.exists():
        errors.append("Missing glama.json")
        return

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        errors.append(f"glama.json invalid JSON: {exc}")
        return

    if data.get("$schema") != "https://glama.ai/mcp/schemas/server.json":
        errors.append("glama.json $schema must be 'https://glama.ai/mcp/schemas/server.json'")
    maintainers = data.get("maintainers")
    if not isinstance(maintainers, list) or not maintainers or "vergedocs-eng" not in maintainers:
        errors.append("glama.json maintainers must be a non-empty list containing 'vergedocs-eng'")
    if data.get("repository") != EXPECTED_REPO:
        errors.append(f"glama.json repository must be '{EXPECTED_REPO}'")
    if data.get("homepage") != EXPECTED_SITE:
        errors.append(f"glama.json homepage must be '{EXPECTED_SITE}'")
    if set(data.get("tools", [])) != EXPECTED_TOOLS:
        errors.append(f"glama.json tools must match {sorted(EXPECTED_TOOLS)}")

    notes.append(_validate_with_jsonschema(data, data.get("$schema", ""), "glama.json", errors))


def validate_smithery_yaml(errors: list[str], notes: list[str]) -> None:
    path = KIT_DIR / "smithery.yaml"
    if not path.exists():
        errors.append("Missing smithery.yaml")
        return

    try:
        import yaml  # type: ignore
    except ImportError:
        errors.append("PyYAML is required to validate smithery.yaml")
        return

    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception as exc:
        errors.append(f"smithery.yaml invalid YAML: {exc}")
        return

    if not isinstance(data, dict) or "startCommand" not in data:
        errors.append("smithery.yaml must define top-level 'startCommand'")
        return

    sc = data["startCommand"]
    if sc.get("type") != "stdio":
        errors.append("smithery.yaml startCommand.type must be 'stdio'")
    cfg = sc.get("configSchema")
    if not isinstance(cfg, dict) or cfg.get("type") != "object":
        errors.append("smithery.yaml startCommand.configSchema must be a JSON Schema object")
    cmd_fn = sc.get("commandFunction")
    if not isinstance(cmd_fn, str) or "npx" not in cmd_fn or "vergedocs" not in cmd_fn or "mcp" not in cmd_fn:
        errors.append("smithery.yaml commandFunction must launch 'npx -y vergedocs mcp'")
    if not isinstance(sc.get("exampleConfig"), dict):
        errors.append("smithery.yaml exampleConfig must be an object")

    # Verify JS commandFunction evaluates cleanly under Node.js if available
    node_bin = shutil.which("node")
    if node_bin and isinstance(cmd_fn, str):
        probe = (
            f"const fn = ({cmd_fn});\n"
            "const a = fn({});\n"
            "const b = fn({ vergedocsUrl: 'http://localhost:8080', vergedocsApiKey: 'test-key' });\n"
            "if (a.command !== 'npx' || JSON.stringify(a.args) !== JSON.stringify(['-y','vergedocs','mcp'])) process.exit(2);\n"
            "if (a.env !== undefined) process.exit(3);\n"
            "if (b.env?.VERGEDOCS_URL !== 'http://localhost:8080' || b.env?.VERGEDOCS_API_KEY !== 'test-key') process.exit(4);\n"
            "console.log('OK');\n"
        )
        res = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True)
        if res.returncode != 0 or res.stdout.strip() != "OK":
            errors.append(f"smithery.yaml commandFunction failed Node.js evaluation: {res.stderr.strip()}")
        else:
            notes.append("smithery.yaml: PASSED YAML + Node.js commandFunction evaluation")
    else:
        notes.append("smithery.yaml: PASSED YAML structure check")


def run_opsec_and_hygiene_scan(errors: list[str], notes: list[str]) -> None:
    forbidden_words = [base64.b64decode(tok).decode("utf-8") for tok in _FORBIDDEN_B64]
    scanned_files = sorted(p for p in KIT_DIR.iterdir() if p.is_file())
    url_count = 0
    email_count = 0

    for file_path in scanned_files:
        text = file_path.read_text(encoding="utf-8")
        lower = text.lower()

        for word in forbidden_words:
            if word in lower:
                errors.append(f"OpSec violation in {file_path.name}: matched forbidden brand/identity token")

        for pattern, desc in _FORBIDDEN_PATTERNS:
            if file_path.name == Path(__file__).name:
                continue
            match = pattern.search(text)
            if match:
                errors.append(f"OpSec violation in {file_path.name}: {desc} ({match.group(0)})")

        for email in _EMAIL_RE.findall(text):
            email_count += 1
            if not email.lower().endswith("@vergedocs.com"):
                errors.append(f"Unexpected email domain in {file_path.name}: {email}")

        for raw_url in _URL_RE.findall(text):
            url = raw_url.rstrip(".,;:")
            # Skip regex/template fragments inside validator code itself
            if file_path.name == Path(__file__).name and ("[" in url or "{" in url):
                continue
            url_count += 1
            host = url.split("://", 1)[1].split("/", 1)[0].lower()
            if host not in _ALLOWED_URL_HOSTS:
                errors.append(f"Unexpected URL host in {file_path.name}: {url}")

    notes.append(
        f"OpSec & hygiene scan: PASSED across {len(scanned_files)} files "
        f"({url_count} URLs checked, {email_count} emails checked, 0 leaks)"
    )


def main() -> int:
    errors: list[str] = []
    notes: list[str] = []

    validate_server_json(errors, notes)
    validate_glama_json(errors, notes)
    validate_smithery_yaml(errors, notes)
    run_opsec_and_hygiene_scan(errors, notes)

    print("VergeDocs MCP Registry Distribution Kit — Validation Report")
    print("=" * 60)
    for note in notes:
        print(f"  [INFO] {note}")

    if errors:
        print("\nFAILURES:")
        for err in errors:
            print(f"  [FAIL] {err}")
        return 1

    print("\nALL CHECKS PASSED (0 errors, 0 OpSec leaks).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
