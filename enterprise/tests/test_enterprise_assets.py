"""Automated Validation Suite for VergeDocs Enterprise & Deploy Assets (Wave 1C).

Validates:
  1. Production Helm chart (Chart.yaml, values.yaml, rendered templates, NetworkPolicy egress: [],
     restricted securityContext dropping ALL, /v1/health probes, /metrics ServiceMonitor)
  2. Terraform air-gapped AWS EKS and Azure AKS modules (balanced HCL syntax, zero IGW/NAT,
     private endpoints, KMS encryption, outbound_type = "none", zero leaked credentials)
  3. CycloneDX 1.5 SBOM generator & committed vergedocs-airgap-sbom.cdx.json
  4. Offline airgap scripts & clean-room billing VPS provisioner (LF line endings, bash shebang,
     set -euo pipefail, balanced syntax, required hardening/provisioning controls)
  5. Completed SIG Lite & CAIQ v4 security questionnaires
  6. Strict zero-leak clean-room OpSec across enterprise/ and deploy/

© 2026 VergeDocs — https://vergedocs.com
"""

from __future__ import annotations

import json
import pathlib
import re
import shutil
import subprocess
import sys
from typing import Any

import pytest
import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
ENTERPRISE_DIR = REPO_ROOT / "enterprise"
DEPLOY_DIR = REPO_ROOT / "deploy"
HELM_DIR = ENTERPRISE_DIR / "helm" / "vergedocs-airgap"
AWS_TF_DIR = ENTERPRISE_DIR / "terraform" / "aws-eks"
AZURE_TF_DIR = ENTERPRISE_DIR / "terraform" / "azure-aks"
SBOM_DIR = ENTERPRISE_DIR / "sbom"
OFFLINE_DIR = ENTERPRISE_DIR / "offline"
SECURITY_DIR = ENTERPRISE_DIR / "security"


# ---------------------------------------------------------------------------
# Lightweight Helm Template Renderer (For Environments Without Helm CLI)
# ---------------------------------------------------------------------------


def _resolve_dotted(ctx: dict[str, Any], path: str) -> Any:
    cur: Any = ctx
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def _eval_expr(expr: str, ctx: dict[str, Any], helpers: dict[str, str]) -> Any:
    expr = expr.strip()
    if expr.startswith("include "):
        m = re.match(r'^include\s+"([^"]+)"\s+(?:\.|\$)', expr)
        if m:
            name = m.group(1)
            return helpers.get(name, "vergedocs-airgap")
    if expr.startswith("default "):
        # Handle: default .Release.Namespace .Values.serviceMonitor.namespace
        m = re.match(r"^default\s+(\S+)\s+(\S+)$", expr)
        if m:
            dflt = _eval_expr(m.group(1), ctx, helpers)
            val = _eval_expr(m.group(2), ctx, helpers)
            return val if val else dflt
    if expr.startswith("."):
        return _resolve_dotted(ctx, expr[1:])
    if (expr.startswith('"') and expr.endswith('"')) or (expr.startswith("'") and expr.endswith("'")):
        return expr[1:-1]
    return expr


def _render_helm_template(template_text: str, values: dict[str, Any]) -> str:
    """Render our deterministic Helm templates using values.yaml defaults."""
    ctx: dict[str, Any] = {
        "Values": values,
        "Chart": {"Name": "vergedocs-airgap", "Version": "1.0.0", "AppVersion": "1.0.0"},
        "Release": {"Name": "vergedocs-airgap", "Namespace": "vergedocs-airgap", "Service": "Helm"},
    }
    helpers = {
        "vergedocs-airgap.name": "vergedocs-airgap",
        "vergedocs-airgap.fullname": "vergedocs-airgap",
        "vergedocs-airgap.chart": "vergedocs-airgap-1.0.0",
        "vergedocs-airgap.labels": (
            "helm.sh/chart: vergedocs-airgap-1.0.0\n"
            "app.kubernetes.io/name: vergedocs-airgap\n"
            "app.kubernetes.io/instance: vergedocs-airgap\n"
            "app.kubernetes.io/component: extraction-engine\n"
            'app.kubernetes.io/version: "1.0.0"\n'
            "app.kubernetes.io/managed-by: Helm\n"
            "app.kubernetes.io/part-of: vergedocs-airgap"
        ),
        "vergedocs-airgap.selectorLabels": (
            "app.kubernetes.io/name: vergedocs-airgap\n"
            "app.kubernetes.io/instance: vergedocs-airgap\n"
            "app.kubernetes.io/component: extraction-engine"
        ),
        "vergedocs-airgap.serviceAccountName": "vergedocs-airgap",
        "vergedocs-airgap.secretName": "vergedocs-airgap-license",
        "vergedocs-airgap.image": f"{values['image']['repository']}:{values['image']['tag']}",
    }

    lines = template_text.splitlines()
    out_lines: list[str] = []
    block_stack: list[tuple[str, bool, list[dict[str, Any]]]] = []
    # Stack entries: (kind, active, range_items)
    # kind in {"if", "with", "range"}

    def is_active() -> bool:
        return all(entry[1] for entry in block_stack)

    def eval_cond(cond: str) -> bool:
        cond = cond.strip()
        if cond.startswith("not "):
            return not eval_cond(cond[4:])
        val = _eval_expr(cond, ctx, helpers)
        return bool(val)

    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # Pure control directive lines
        m_ctrl = re.match(r"^\{\{-?\s*(if|else if|else|with|range|end)\b(.*?)-?\}\}$", stripped)
        if m_ctrl:
            kw, arg = m_ctrl.group(1), m_ctrl.group(2).strip()
            if kw == "if":
                block_stack.append(("if", eval_cond(arg), []))
            elif kw == "else":
                kind, prev, items = block_stack.pop()
                block_stack.append((kind, not prev, items))
            elif kw == "with":
                val = _eval_expr(arg, ctx, helpers)
                block_stack.append(("with", bool(val), []))
            elif kw == "range":
                items = _eval_expr(arg, ctx, helpers)
                if isinstance(items, list) and items:
                    block_stack.append(("range", True, items))
                    # Capture body up to matching {{- end }}
                    body_lines: list[str] = []
                    depth = 1
                    j = i + 1
                    while j < len(lines) and depth > 0:
                        st = lines[j].strip()
                        if re.match(r"^\{\{-?\s*(if|with|range)\b", st):
                            depth += 1
                        elif re.match(r"^\{\{-?\s*end\s*-?\}\}$", st):
                            depth -= 1
                            if depth == 0:
                                break
                        body_lines.append(lines[j])
                        j += 1
                    if is_active():
                        for item in items:
                            item_ctx = dict(ctx)
                            item_ctx.update(item if isinstance(item, dict) else {})
                            for bl in body_lines:
                                rendered = _substitute_inline(bl, item_ctx, helpers)
                                if rendered is not None:
                                    out_lines.append(rendered)
                    block_stack.pop()
                    i = j + 1
                    continue
                else:
                    block_stack.append(("range", False, []))
            elif kw == "end":
                if block_stack:
                    block_stack.pop()
            i += 1
            continue

        if is_active():
            rendered = _substitute_inline(line, ctx, helpers)
            if rendered is not None:
                out_lines.append(rendered)
        i += 1

    return "\n".join(out_lines) + "\n"


def _substitute_inline(line: str, ctx: dict[str, Any], helpers: dict[str, str]) -> str | None:
    pattern = re.compile(r"\{\{-?\s*(.*?)\s*-?\}\}")
    matches = list(pattern.finditer(line))
    if not matches:
        return line

    result = line
    for m in reversed(matches):
        expr = m.group(1).strip()
        indent_prefix = line[: m.start()]
        if "| nindent " in expr:
            lhs, rhs = expr.split("| nindent ", 1)
            n = int(rhs.strip())
            lhs = lhs.strip()
            if lhs.startswith("toYaml "):
                val = _eval_expr(lhs[7:].strip(), ctx, helpers)
                if not val:
                    return None
                dumped = yaml.safe_dump(val, sort_keys=False).rstrip("\n")
            else:
                dumped = str(_eval_expr(lhs, ctx, helpers) or "")
            pad = " " * n
            replacement = "\n" + "\n".join(pad + ln if ln else "" for ln in dumped.splitlines())
            # Strip leading spaces on the line before {{ since nindent adds its own newline+indent
            if indent_prefix.strip() == "":
                result = replacement + result[m.end() :]
                continue
        elif "| quote" in expr:
            lhs = expr.split("| quote", 1)[0].strip()
            val = _eval_expr(lhs, ctx, helpers)
            replacement = json.dumps(str(val if val is not None else ""))
        else:
            val = _eval_expr(expr, ctx, helpers)
            if isinstance(val, bool):
                replacement = "true" if val else "false"
            elif val is None:
                replacement = ""
            else:
                replacement = str(val)
        result = result[: m.start()] + replacement + result[m.end() :]
    return result


# ---------------------------------------------------------------------------
# 1. Helm Chart Tests
# ---------------------------------------------------------------------------


def test_helm_chart_required_files_exist() -> None:
    required = [
        "Chart.yaml",
        "values.yaml",
        "README.md",
        "templates/_helpers.tpl",
        "templates/serviceaccount.yaml",
        "templates/deployment.yaml",
        "templates/service.yaml",
        "templates/networkpolicy.yaml",
        "templates/hpa.yaml",
        "templates/servicemonitor.yaml",
        "templates/secret.yaml",
    ]
    for rel in required:
        p = HELM_DIR / rel
        assert p.is_file(), f"Missing Helm chart file: {p}"
        assert p.stat().st_size > 0, f"Empty Helm chart file: {p}"


def test_helm_chart_and_values_yaml_parse() -> None:
    chart = yaml.safe_load((HELM_DIR / "Chart.yaml").read_text(encoding="utf-8"))
    assert chart["apiVersion"] == "v2"
    assert chart["name"] == "vergedocs-airgap"
    assert chart["version"] == "1.0.0"
    assert chart["appVersion"] == "1.0.0"

    values = yaml.safe_load((HELM_DIR / "values.yaml").read_text(encoding="utf-8"))
    assert values["securityContext"]["runAsNonRoot"] is True
    assert values["securityContext"]["readOnlyRootFilesystem"] is True
    assert values["securityContext"]["allowPrivilegeEscalation"] is False
    assert values["securityContext"]["capabilities"]["drop"] == ["ALL"]
    assert values["serviceMonitor"]["path"] == "/metrics"


def test_helm_templates_render_and_validate_security_posture() -> None:
    values = yaml.safe_load((HELM_DIR / "values.yaml").read_text(encoding="utf-8"))

    rendered_docs: dict[str, list[dict[str, Any]]] = {}
    for tmpl_path in sorted((HELM_DIR / "templates").glob("*.yaml")):
        raw = tmpl_path.read_text(encoding="utf-8")
        rendered = _render_helm_template(raw, values)
        docs = [d for d in yaml.safe_load_all(rendered) if d is not None]
        assert docs, f"Template rendered zero YAML documents: {tmpl_path.name}"
        rendered_docs[tmpl_path.name] = docs

    # Deployment checks
    dep = rendered_docs["deployment.yaml"][0]
    assert dep["kind"] == "Deployment"
    pod_spec = dep["spec"]["template"]["spec"]
    assert pod_spec["automountServiceAccountToken"] is False
    assert pod_spec["hostNetwork"] is False
    assert pod_spec["hostPID"] is False
    assert pod_spec["hostIPC"] is False
    assert pod_spec["securityContext"]["runAsNonRoot"] is True

    container = pod_spec["containers"][0]
    sc = container["securityContext"]
    assert sc["runAsNonRoot"] is True
    assert sc["readOnlyRootFilesystem"] is True
    assert sc["allowPrivilegeEscalation"] is False
    assert sc["privileged"] is False
    assert sc["capabilities"]["drop"] == ["ALL"]

    for probe_name in ("startupProbe", "readinessProbe", "livenessProbe"):
        assert container[probe_name]["httpGet"]["path"] == "/v1/health"

    # NetworkPolicy strict zero-egress checks
    netpol = rendered_docs["networkpolicy.yaml"][0]
    assert netpol["kind"] == "NetworkPolicy"
    assert netpol["spec"]["policyTypes"] == ["Ingress", "Egress"]
    assert netpol["spec"]["egress"] == []

    # Service checks
    svc = rendered_docs["service.yaml"][0]
    assert svc["kind"] == "Service"
    assert svc["spec"]["type"] == "ClusterIP"
    assert svc["spec"]["ports"][0]["port"] == 8080

    # HPA checks
    hpa = rendered_docs["hpa.yaml"][0]
    assert hpa["kind"] == "HorizontalPodAutoscaler"
    assert hpa["spec"]["minReplicas"] >= 2
    assert hpa["spec"]["scaleTargetRef"]["kind"] == "Deployment"

    # ServiceMonitor checks
    sm = rendered_docs["servicemonitor.yaml"][0]
    assert sm["kind"] == "ServiceMonitor"
    assert sm["spec"]["endpoints"][0]["path"] == "/metrics"

    # Secret checks
    sec = rendered_docs["secret.yaml"][0]
    assert sec["kind"] == "Secret"
    assert "VERGEDOCS_LICENSE_KEY" in sec["stringData"]
    assert "VERGEDOCS_PUBLIC_KEY" in sec["stringData"]

    # If Helm CLI is installed in CI, validate full `helm lint` + `helm template` too
    helm_bin = shutil.which("helm")
    if helm_bin:
        lint = subprocess.run([helm_bin, "lint", str(HELM_DIR)], capture_output=True, text=True, check=False)
        assert lint.returncode == 0, lint.stdout + lint.stderr
        tmpl = subprocess.run([helm_bin, "template", "vergedocs-airgap", str(HELM_DIR)], capture_output=True, text=True, check=False)
        assert tmpl.returncode == 0, tmpl.stderr
        helm_docs = [d for d in yaml.safe_load_all(tmpl.stdout) if d is not None]
        kinds = {d["kind"] for d in helm_docs}
        assert {"Deployment", "Service", "NetworkPolicy", "HorizontalPodAutoscaler", "ServiceMonitor", "Secret"} <= kinds


def test_standalone_k8s_manifest_parses_cleanly() -> None:
    manifest = ENTERPRISE_DIR / "k8s" / "vergedocs-airgap-deployment.yaml"
    docs = [d for d in yaml.safe_load_all(manifest.read_text(encoding="utf-8")) if d is not None]
    by_kind = {d["kind"]: d for d in docs}
    assert by_kind["NetworkPolicy"]["spec"]["egress"] == []


# ---------------------------------------------------------------------------
# 2. Terraform Air-Gapped Modules Tests
# ---------------------------------------------------------------------------


def _assert_balanced_hcl(tf_path: pathlib.Path) -> str:
    text = tf_path.read_text(encoding="utf-8")
    assert text.strip(), f"Empty Terraform file: {tf_path}"

    stack: list[str] = []
    pairs = {"{": "}", "[": "]", "(": ")"}
    closers = set(pairs.values())
    in_string = False
    escape = False
    i = 0
    n = len(text)

    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""

        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            i += 1
            continue

        # Line comments (# or //)
        if ch == "#" or (ch == "/" and nxt == "/"):
            nl = text.find("\n", i)
            i = n if nl == -1 else nl + 1
            continue
        # Block comments /* ... */
        if ch == "/" and nxt == "*":
            end_c = text.find("*/", i + 2)
            assert end_c != -1, f"Unclosed block comment in {tf_path}"
            i = end_c + 2
            continue
        if ch == '"':
            in_string = True
            i += 1
            continue
        if ch in pairs:
            stack.append(pairs[ch])
        elif ch in closers:
            assert stack and stack[-1] == ch, f"Unbalanced delimiter {ch!r} in {tf_path}"
            stack.pop()
        i += 1

    assert not in_string, f"Unclosed string literal in {tf_path}"
    assert not stack, f"Unclosed delimiters {stack} in {tf_path}"
    return text


CREDENTIAL_PATTERNS = [
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bASIA[0-9A-Z]{16}\b"),
    re.compile(r"\bsk_(?:live|test)_[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bwhsec_[A-Za-z0-9]{16,}\b"),
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"),
]


@pytest.mark.parametrize("module_dir", [AWS_TF_DIR, AZURE_TF_DIR])
def test_terraform_modules_syntax_and_zero_credentials(module_dir: pathlib.Path) -> None:
    for fname in ("main.tf", "variables.tf", "outputs.tf", "README.md"):
        assert (module_dir / fname).is_file(), f"Missing {fname} in {module_dir}"

    for tf_file in sorted(module_dir.glob("*.tf")):
        text = _assert_balanced_hcl(tf_file)
        for rx in CREDENTIAL_PATTERNS:
            assert not rx.search(text), f"Potential leaked credential in {tf_file}: {rx.pattern}"


def test_aws_eks_terraform_airgap_controls() -> None:
    main_tf = (AWS_TF_DIR / "main.tf").read_text(encoding="utf-8")
    non_comment_lines = [
        ln for ln in main_tf.splitlines() if not ln.lstrip().startswith("#")
    ]
    non_comment_hcl = "\n".join(non_comment_lines)
    assert "aws_internet_gateway" not in non_comment_hcl
    assert "aws_nat_gateway" not in non_comment_hcl
    assert "0.0.0.0/0" not in non_comment_hcl
    assert "map_public_ip_on_launch = false" in main_tf
    assert "endpoint_public_access  = false" in main_tf
    assert "endpoint_private_access = true" in main_tf
    assert 'resources = ["secrets"]' in main_tf
    assert "enable_key_rotation     = true" in main_tf
    assert "aws_vpc_endpoint" in main_tf


def test_azure_aks_terraform_airgap_controls() -> None:
    main_tf = (AZURE_TF_DIR / "main.tf").read_text(encoding="utf-8")
    assert 'outbound_type     = "none"' in main_tf
    assert "private_cluster_enabled   = true" in main_tf
    assert "default_outbound_access_enabled = false" in main_tf
    assert "DenyInternetOutbound" in main_tf
    assert 'destination_address_prefix = "Internet"' in main_tf


# ---------------------------------------------------------------------------
# 3. CycloneDX 1.5 SBOM Tests
# ---------------------------------------------------------------------------


def test_cyclonedx_sbom_generator_and_artifact(tmp_path: pathlib.Path) -> None:
    sbom_path = SBOM_DIR / "vergedocs-airgap-sbom.cdx.json"
    gen_script = SBOM_DIR / "generate_sbom.py"
    assert gen_script.is_file()
    assert sbom_path.is_file()

    # Run generator into temp path and verify parity & schema
    tmp_out = tmp_path / "sbom.cdx.json"
    proc = subprocess.run(
        [sys.executable, str(gen_script), "--out", str(tmp_out)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr

    committed = json.loads(sbom_path.read_text(encoding="utf-8"))
    generated = json.loads(tmp_out.read_text(encoding="utf-8"))
    assert committed == generated, "Committed SBOM is stale; re-run generate_sbom.py"

    assert committed["bomFormat"] == "CycloneDX"
    assert committed["specVersion"] == "1.5"
    assert re.match(r"^urn:uuid:[0-9a-f-]{36}$", committed["serialNumber"])
    assert committed["metadata"]["component"]["name"] == "vergedocs-airgap"

    comps = committed["components"]
    assert len(comps) >= 20
    names = {c["name"] for c in comps}
    assert "vergedocs-airgap/server.py" in names
    assert "vergedocs-airgap/extractors.py" in names
    assert "vergedocs-airgap/license_manager.py" in names
    assert "cryptography" in names
    assert "python-stdlib:http.server" in names
    assert "libreoffice-writer" in names

    server_comp = next(c for c in comps if c["name"] == "vergedocs-airgap/server.py")
    assert server_comp["hashes"][0]["alg"] == "SHA-256"
    assert re.match(r"^[0-9a-f]{64}$", server_comp["hashes"][0]["content"])


# ---------------------------------------------------------------------------
# 4. Shell Scripts & Clean-Room Billing VPS Provisioner Tests
# ---------------------------------------------------------------------------


def _assert_valid_bash_script(path: pathlib.Path) -> str:
    raw = path.read_bytes()
    assert b"\r\n" not in raw, f"CRLF line endings found in {path}; must be LF"
    text = raw.decode("utf-8")
    assert text.startswith("#!/usr/bin/env bash\n"), f"Missing bash shebang in {path}"
    assert "set -euo pipefail" in text, f"Missing strict mode in {path}"

    # Check single/double quote parity outside heredocs and comments
    lines = text.splitlines()
    heredoc_delim: str | None = None
    for idx, line in enumerate(lines, start=1):
        if heredoc_delim is not None:
            if line.strip() == heredoc_delim:
                heredoc_delim = None
            continue
        hd = re.search(r"<<-?\s*'?([A-Za-z_][A-Za-z0-9_]*)'?", line)
        if hd and not line.lstrip().startswith("#"):
            heredoc_delim = hd.group(1)
            continue
        stripped = line.lstrip()
        if stripped.startswith("#"):
            continue
        # Count unescaped double quotes when not inside single quotes
        in_sq = False
        in_dq = False
        esc = False
        for ch in line:
            if esc:
                esc = False
                continue
            if ch == "\\" and not in_sq:
                esc = True
                continue
            if ch == "'" and not in_dq:
                in_sq = not in_sq
            elif ch == '"' and not in_sq:
                in_dq = not in_dq
        assert not in_sq, f"Unclosed single quote at {path}:{idx}"
        assert not in_dq, f"Unclosed double quote at {path}:{idx}"
    assert heredoc_delim is None, f"Unclosed heredoc {heredoc_delim!r} in {path}"
    return text


def test_offline_install_and_verify_scripts() -> None:
    install_sh = _assert_valid_bash_script(OFFLINE_DIR / "install-airgap.sh")
    assert "sha256sum -c" in install_sh
    assert "docker load -i" in install_sh
    for flag in (
        "--network none",
        "--read-only",
        "--cap-drop ALL",
        "--security-opt no-new-privileges:true",
        "--tmpfs /tmp:rw,noexec,nosuid,nodev",
    ):
        assert flag in install_sh, f"Missing hardening flag {flag!r} in install-airgap.sh"

    verify_sh = _assert_valid_bash_script(OFFLINE_DIR / "verify-airgap-egress.sh")
    assert "/v1/health" in verify_sh
    assert "/v1/extract" in verify_sh
    assert "getaddrinfo" in verify_sh
    assert "create_connection" in verify_sh
    assert "NetworkMode" in verify_sh


def test_provision_billing_vps_script() -> None:
    prov_sh = _assert_valid_bash_script(DEPLOY_DIR / "provision-billing-vps.sh")
    for expected in (
        "docker-ce",
        "docker-compose-plugin",
        "caddy",
        "/etc/caddy/Caddyfile",
        "ufw default deny incoming",
        "ufw allow 22/tcp",
        "ufw allow 80/tcp",
        "ufw allow 443/tcp",
        "fail2ban",
        "sqlite3",
        "openssl enc -aes-256-cbc",
        "/etc/cron.d/vergedocs-billing-backup",
        "/healthz",
        "VERGEDOCS_BILLING_ENV=production",
        "VERGEDOCS_BILLING_HOST=0.0.0.0",
        "VERGEDOCS_BILLING_PORT=8088",
        "VERGEDOCS_FULFILLMENTS_DB=/data/fulfillments.db",
        "VERGEDOCS_LEGAL_ENTITY=VergeDocs",
        "VERGEDOCS_SIGNING_KEY_PEM_FILE=/secrets/ed25519_private.pem",
        "VERGEDOCS_ADMIN_TOKEN=REPLACE_WITH_ADMIN_TOKEN",
        "STRIPE_SECRET_KEY=REPLACE_WITH_STRIPE_SECRET_KEY",
        "STRIPE_WEBHOOK_SECRET=REPLACE_WITH_STRIPE_WHSEC",
        "STRIPE_TOLERANCE_SECONDS=300",
        "GUMROAD_SELLER_ID=REPLACE_WITH_GUMROAD_SELLER_ID",
        "GUMROAD_WEBHOOK_SECRET=REPLACE_WITH_GUMROAD_SECRET",
        "VERGEDOCS_MAIL_PROVIDER=resend",
        "RESEND_API_KEY=REPLACE_WITH_RESEND_API_KEY",
        "VERGEDOCS_MAIL_FROM=VergeDocs Billing <billing@vergedocs.com>",
        "VERGEDOCS_MAIL_REPLY_TO=support@vergedocs.com",
        "VERGEDOCS_ALLOW_DRY_RUN=0",
        "VERGEDOCS_ALLOW_UNVERIFIED_SIGNING_KEY=0",
        "VERGEDOCS_DEBUG_RETURN_TOKEN=0",
        "VERGEDOCS_ALLOW_GUMROAD_TEST=0",
        "ensure_env_var()",
    ):
        assert expected in prov_sh, f"Missing expected provisioning step {expected!r}"
    # Canonical signing key env var must be emitted in fresh .env instead of legacy alias
    assert "VERGEDOCS_SIGNING_PRIVATE_KEY_FILE=" not in prov_sh
    # Ensure zero real secret prefixes are committed in provisioner template
    for forbidden_secret in ("sk_live_", "whsec_", "re_"):
        assert f"={forbidden_secret}" not in prov_sh, f"Unexpected secret prefix {forbidden_secret!r}"


# ---------------------------------------------------------------------------
# 5. Security Questionnaires Tests
# ---------------------------------------------------------------------------


def test_security_questionnaires_exist_and_are_honest() -> None:
    sig_lite = (SECURITY_DIR / "SIG-LITE-COMPLETED.md").read_text(encoding="utf-8")
    caiq_v4 = (SECURITY_DIR / "CAIQ-V4-COMPLETED.md").read_text(encoding="utf-8")

    for doc in (sig_lite, caiq_v4):
        assert "Ed25519" in doc
        assert "egress: []" in doc or "zero-egress" in doc.lower()
        assert "SOC 2 Type II" in doc
        assert "does **not**" in doc or "does not currently hold" in doc
        assert "BytesIO" in doc


# ---------------------------------------------------------------------------
# 6. Strict Clean-Room OpSec Scan Across enterprise/ and deploy/
# ---------------------------------------------------------------------------


# Construct patterns without embedding literal forbidden strings in source files.
OPSEC_FORBIDDEN_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "personal_identity",
        re.compile(
            rf"\b{''.join(['ty', 'ler'])}\b|{''.join(['ty', 'ler'])}[-_.]?{''.join(['le', 'duc'])}|{''.join(['ty', 'ler'])}@",
            re.I,
        ),
    ),
    ("legacy_brand_ts", re.compile(rf"{''.join(['tau', 'rus'])}\s*{''.join(['sil', 'ver'])}", re.I)),
    ("legacy_brand_sp", re.compile("".join(["still", "point"]), re.I)),
    ("legacy_brand_ef", re.compile("".join(["ever", "format"]), re.I)),
    ("legacy_brand_ld", re.compile(rf"{''.join(['le', 'duc'])}(?:systems)?", re.I)),
    (
        "legacy_vps_ip",
        re.compile(
            rf"{re.escape('.'.join(['49', '12', '253', '235']))}|{'-'.join(['49', '12', '253', '235'])}"
        ),
    ),
    ("legacy_domain_np", re.compile(re.escape(".".join(["north", "pine", "ops"])), re.I)),
    (
        "local_user_path",
        re.compile(
            r"(?:[A-Za-z]:(?:\\{1,2}|/)Users(?:\\{1,2}|/)|(?<![A-Za-z0-9._/-])/Users/|(?<![A-Za-z0-9._/-])/home/)[A-Za-z0-9._-]+",
            re.I,
        ),
    ),
]


def test_zero_opsec_leaks_across_enterprise_and_deploy() -> None:
    skip_dirs = {"__pycache__", ".pytest_cache"}
    findings: list[str] = []

    for root_dir in (ENTERPRISE_DIR, DEPLOY_DIR):
        assert root_dir.is_dir(), f"Missing directory: {root_dir}"
        for path in sorted(root_dir.rglob("*")):
            if not path.is_file():
                continue
            if any(part in skip_dirs for part in path.parts):
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for rule_name, rx in OPSEC_FORBIDDEN_PATTERNS:
                m = rx.search(text)
                if m:
                    findings.append(f"{rule_name} @ {path.relative_to(REPO_ROOT)}: {m.group(0)!r}")

    assert not findings, "Clean-room OpSec leaks detected:\n" + "\n".join(findings)
