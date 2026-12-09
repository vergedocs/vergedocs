"""Automated Validation Suite for VergeDocs Airgap AWS Marketplace Packaging.

Validates:
  1. Optional AWS Marketplace metering/entitlement module (metering.py):
     - Strictly gated behind AWS_MARKETPLACE_METERING=1 (0 outbound calls & no boto3 import when unset)
     - RegisterUsage & MeterUsage verified via injected mock boto3 client
     - ProductCode + UsageDimension validation and non-crashing error handling
  2. CloudFormation EKS/ECS template (cloudformation-eks.yaml):
     - Clean yaml.safe_load parsing, private-only VPC/subnets, zero IGW/NAT/0.0.0.0/0
     - KMS CMK + KMS-encrypted secrets, IAM role strictly scoped to RegisterUsage + MeterUsage ONLY
     - Kubernetes & ECS deployment hints
  3. AWS Marketplace listing metadata (aws-marketplace-listing.json)
  4. ECR packaging bash script (package_ecr.sh): LF line endings, strict bash syntax & required steps
  5. Operator submission guide (AWS-MARKETPLACE-SUBMISSION-GUIDE.md)
  6. Strict clean-room OpSec across enterprise/aws-marketplace/

© 2026 VergeDocs — https://vergedocs.com/airgap/
"""

from __future__ import annotations

import builtins
import importlib.util
import json
import pathlib
import re
import sys
from datetime import datetime, timezone
from typing import Any
from unittest.mock import MagicMock

import pytest
import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
ENTERPRISE_DIR = REPO_ROOT / "enterprise"
AWS_MP_DIR = ENTERPRISE_DIR / "aws-marketplace"


def _load_metering_module() -> Any:
    mod_path = AWS_MP_DIR / "metering.py"
    spec = importlib.util.spec_from_file_location("vergedocs_aws_mp_metering", mod_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _assert_valid_bash_script(path: pathlib.Path) -> str:
    raw = path.read_bytes()
    assert b"\r\n" not in raw, f"CRLF line endings found in {path}; must be LF"
    text = raw.decode("utf-8")
    assert text.startswith("#!/usr/bin/env bash\n"), f"Missing bash shebang in {path}"
    assert "set -euo pipefail" in text, f"Missing strict mode in {path}"

    heredoc_delim: str | None = None
    for idx, line in enumerate(text.splitlines(), start=1):
        if heredoc_delim is not None:
            if line.strip() == heredoc_delim:
                heredoc_delim = None
            continue
        hd = re.search(r"<<-?\s*'?([A-Za-z_][A-Za-z0-9_]*)'?", line)
        if hd and not line.lstrip().startswith("#"):
            heredoc_delim = hd.group(1)
            continue
        if line.lstrip().startswith("#"):
            continue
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


# ---------------------------------------------------------------------------
# 1. Metering Module Tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("flag_value", [None, "", "0", "false", "true", "yes"])
def test_metering_disabled_makes_zero_outbound_calls(
    monkeypatch: pytest.MonkeyPatch, flag_value: str | None
) -> None:
    metering = _load_metering_module()

    real_import = builtins.__import__

    def guarded_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "boto3" or name.startswith("boto3."):
            raise AssertionError("boto3 must never be imported when AWS_MARKETPLACE_METERING != '1'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded_import)

    env: dict[str, str] = {}
    if flag_value is not None:
        env["AWS_MARKETPLACE_METERING"] = flag_value

    mock_client = MagicMock()
    client = metering.MarketplaceMeteringClient(
        product_code="prod-vergedocs-airgap",
        usage_dimension="airgap_core_annual",
        client=mock_client,
        environ=env,
    )
    assert client.enabled is False

    reg = client.register_usage()
    assert reg.status == "disabled"
    assert reg.enabled is False

    metered = client.meter_usage(quantity=1)
    assert metered.status == "disabled"
    assert metered.enabled is False

    # Even with missing ProductCode/UsageDimension, safe_meter_extraction never crashes when disabled
    safe = metering.safe_meter_extraction(environ=env, client=mock_client)
    assert safe.status == "disabled"
    assert safe.enabled is False

    mock_client.register_usage.assert_not_called()
    mock_client.meter_usage.assert_not_called()


def test_metering_enabled_register_and_meter_with_mock_client() -> None:
    metering = _load_metering_module()
    mock_client = MagicMock()
    mock_client.register_usage.return_value = {"Signature": "sig-abc123"}
    mock_client.meter_usage.return_value = {"MeteringRecordId": "rec-xyz789"}

    env = {
        "AWS_MARKETPLACE_METERING": "1",
        "AWS_MARKETPLACE_PRODUCT_CODE": "vdairgap123456",
        "AWS_MARKETPLACE_USAGE_DIMENSION": "airgap_core_annual",
        "AWS_MARKETPLACE_PUBLIC_KEY_VERSION": "2",
    }
    client = metering.MarketplaceMeteringClient(client=mock_client, environ=env)
    assert client.enabled is True

    reg = client.register_usage(nonce="nonce-001")
    assert reg.status == "registered"
    assert reg.enabled is True
    assert reg.product_code == "vdairgap123456"
    assert reg.public_key_version == 2
    assert reg.metering_record_id == "sig-abc123"
    mock_client.register_usage.assert_called_once_with(
        ProductCode="vdairgap123456",
        PublicKeyVersion=2,
        Nonce="nonce-001",
    )

    fixed_ts = datetime(2026, 12, 9, 18, 0, 0, tzinfo=timezone.utc)
    metered = client.meter_usage(
        usage_dimension="airgap_regulated_annual",
        quantity=3,
        timestamp=fixed_ts,
    )
    assert metered.status == "metered"
    assert metered.enabled is True
    assert metered.product_code == "vdairgap123456"
    assert metered.usage_dimension == "airgap_regulated_annual"
    assert metered.quantity == 3
    assert metered.metering_record_id == "rec-xyz789"
    mock_client.meter_usage.assert_called_once_with(
        ProductCode="vdairgap123456",
        Timestamp=fixed_ts,
        UsageDimension="airgap_regulated_annual",
        UsageQuantity=3,
    )


def test_metering_validation_and_safe_error_handling(monkeypatch: pytest.MonkeyPatch) -> None:
    metering = _load_metering_module()
    env = {"AWS_MARKETPLACE_METERING": "1"}

    # Validation errors on bad ProductCode / UsageDimension
    with pytest.raises(metering.MeteringValidationError):
        metering.validate_product_code("")
    with pytest.raises(metering.MeteringValidationError):
        metering.validate_product_code("bad code with spaces!")
    with pytest.raises(metering.MeteringValidationError):
        metering.validate_usage_dimension("unsupported_dimension")

    # Client SDK exceptions do not crash register_usage or meter_usage
    failing_client = MagicMock()
    failing_client.register_usage.side_effect = RuntimeError("Marketplace endpoint unreachable")
    failing_client.meter_usage.side_effect = RuntimeError("ThrottlingException")

    client = metering.MarketplaceMeteringClient(
        product_code="vdairgap123456",
        usage_dimension="airgap_core_annual",
        client=failing_client,
        environ=env,
    )
    reg_err = client.register_usage()
    assert reg_err.status == "error"
    assert reg_err.enabled is True
    assert "unreachable" in (reg_err.error or "")

    meter_err = client.meter_usage(quantity=1)
    assert meter_err.status == "error"
    assert meter_err.enabled is True
    assert "ThrottlingException" in (meter_err.error or "")

    # safe_meter_extraction catches even validation failures without crashing extraction
    safe_invalid = metering.safe_meter_extraction(
        product_code="",
        usage_dimension="bad_dim",
        environ=env,
    )
    assert safe_invalid.status == "error"
    assert safe_invalid.enabled is True

    # Missing boto3 inside opt-in path is also handled safely
    real_import = builtins.__import__

    def no_boto3(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "boto3" or name.startswith("boto3."):
            raise ImportError("No module named 'boto3'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_boto3)
    no_sdk_client = metering.MarketplaceMeteringClient(
        product_code="vdairgap123456",
        usage_dimension="airgap_core_annual",
        environ=env,
    )
    missing_sdk_res = no_sdk_client.meter_usage()
    assert missing_sdk_res.status == "error"
    assert "boto3" in (missing_sdk_res.error or "")


# ---------------------------------------------------------------------------
# 2. AWS Marketplace Listing JSON Tests
# ---------------------------------------------------------------------------


def test_aws_marketplace_listing_metadata() -> None:
    listing_path = AWS_MP_DIR / "aws-marketplace-listing.json"
    assert listing_path.is_file()
    data = json.loads(listing_path.read_text(encoding="utf-8"))

    assert data["product_title"] == "VergeDocs Airgap"
    assert data["product_code_placeholder"]
    assert data["architecture"] == "x86_64/linux"
    assert data["supported_formats_count"] == 19
    assert len(data["supported_formats"]) == 19
    assert data["support_email"] == "support@vergedocs.com"
    assert data["copyright"] == "© 2026 VergeDocs"
    assert data["security_highlights"]["trust_center_url"] == "https://vergedocs.com/security/"

    dims = data["pricing_dimensions"]
    assert set(dims.keys()) == {"airgap_core_annual", "airgap_regulated_annual"}
    assert dims["airgap_core_annual"]["annual_price_usd"] == 12000
    assert dims["airgap_core_annual"]["price_display"] == "$12000/yr"
    assert dims["airgap_regulated_annual"]["annual_price_usd"] == 25000
    assert dims["airgap_regulated_annual"]["price_display"] == "$25000/yr"

    assert data["container_delivery"]["ecr_registry"] == "709825985650.dkr.ecr.us-east-1.amazonaws.com"


# ---------------------------------------------------------------------------
# 3. CloudFormation EKS/ECS Template Tests
# ---------------------------------------------------------------------------


def test_cloudformation_eks_template_valid_and_airgapped() -> None:
    cfn_path = AWS_MP_DIR / "cloudformation-eks.yaml"
    assert cfn_path.is_file()
    raw_text = cfn_path.read_text(encoding="utf-8")

    # Must parse cleanly via standard yaml.safe_load
    tpl = yaml.safe_load(raw_text)
    assert isinstance(tpl, dict)
    assert tpl["AWSTemplateFormatVersion"] == "2010-09-09"

    # Parameters checks
    params = tpl["Parameters"]
    assert "709825985650.dkr.ecr.us-east-1.amazonaws.com" in params["MarketplaceImageUri"]["Default"]
    assert params["EnableMarketplaceMetering"]["Default"] == "0"
    assert set(params["UsageDimension"]["AllowedValues"]) == {
        "airgap_core_annual",
        "airgap_regulated_annual",
    }

    resources = tpl["Resources"]
    resource_types = {res["Type"] for res in resources.values()}
    assert "AWS::EC2::InternetGateway" not in resource_types
    assert "AWS::EC2::NatGateway" not in resource_types
    assert "AWS::EC2::Route" not in resource_types
    assert "0.0.0.0/0" not in raw_text

    # Private-only subnets
    for subnet_name in ("PrivateSubnet1", "PrivateSubnet2"):
        assert resources[subnet_name]["Type"] == "AWS::EC2::Subnet"
        assert resources[subnet_name]["Properties"]["MapPublicIpOnLaunch"] is False

    # Conditional PrivateLink endpoint for AWS Marketplace Metering when opted-in
    conditions = tpl["Conditions"]
    assert "CreateVpcEndpoints" in conditions
    assert "CreateMarketplaceMeteringVpcEndpoint" in conditions
    metering_cond = conditions["CreateMarketplaceMeteringVpcEndpoint"]["Fn::And"]
    assert {"Condition": "CreateVpcEndpoints"} in metering_cond
    assert {"Fn::Equals": [{"Ref": "EnableMarketplaceMetering"}, "1"]} in metering_cond

    metering_vpce = resources["MarketplaceMeteringVpcEndpoint"]
    assert metering_vpce["Type"] == "AWS::EC2::VPCEndpoint"
    assert metering_vpce["Condition"] == "CreateMarketplaceMeteringVpcEndpoint"
    assert metering_vpce["Properties"]["ServiceName"] == {
        "Fn::Sub": "com.amazonaws.${AWS::Region}.metering.marketplace"
    }
    assert metering_vpce["Properties"]["VpcEndpointType"] == "Interface"
    assert metering_vpce["Properties"]["PrivateDnsEnabled"] is True
    assert metering_vpce["Properties"]["SubnetIds"] == [
        {"Ref": "PrivateSubnet1"},
        {"Ref": "PrivateSubnet2"},
    ]
    assert metering_vpce["Properties"]["SecurityGroupIds"] == [
        {"Ref": "VpcEndpointSecurityGroup"},
    ]

    # KMS Key + KMS-encrypted Secrets Manager Secret
    kms_key = resources["AirgapKmsKey"]
    assert kms_key["Type"] == "AWS::KMS::Key"
    assert kms_key["Properties"]["EnableKeyRotation"] is True

    secret = resources["AirgapLicenseSecret"]
    assert secret["Type"] == "AWS::SecretsManager::Secret"
    assert secret["Properties"]["KmsKeyId"] == {"Ref": "AirgapKmsKey"}

    # Scoped IAM role: ONLY aws-marketplace:RegisterUsage and aws-marketplace:MeterUsage
    mp_role = resources["MarketplaceWorkloadRole"]
    assert mp_role["Type"] == "AWS::IAM::Role"
    allowed_actions: set[str] = set()
    for policy in mp_role["Properties"]["Policies"]:
        for stmt in policy["PolicyDocument"]["Statement"]:
            assert stmt["Effect"] == "Allow"
            actions = stmt["Action"] if isinstance(stmt["Action"], list) else [stmt["Action"]]
            allowed_actions.update(actions)
    assert allowed_actions == {
        "aws-marketplace:RegisterUsage",
        "aws-marketplace:MeterUsage",
    }

    # Kubernetes and ECS deployment hints present
    hints = tpl["Metadata"]["VergeDocsDeploymentHints"]
    assert "KubernetesEKS" in hints
    assert "AmazonECS" in hints
    assert hints["AmazonECS"]["AssignPublicIp"] == "DISABLED"
    assert "KubernetesDeploymentHint" in tpl["Outputs"]
    assert "EcsTaskDefinitionHint" in tpl["Outputs"]


# ---------------------------------------------------------------------------
# 4. ECR Packaging Script & Submission Guide Tests
# ---------------------------------------------------------------------------


def test_package_ecr_script_lf_and_commands() -> None:
    script_path = AWS_MP_DIR / "package_ecr.sh"
    text = _assert_valid_bash_script(script_path)

    for expected in (
        "vergedocs/airgap",
        "linux/amd64",
        "generate_sbom.py",
        "709825985650.dkr.ecr.us-east-1.amazonaws.com",
        "<repo>",
        "aws ecr get-login-password",
        "docker login --username AWS --password-stdin",
        "docker build",
        "docker tag",
        "docker push",
    ):
        assert expected in text, f"Missing expected content {expected!r} in package_ecr.sh"


def test_submission_guide_checklist_exists_and_uses_safe_entity_phrasing() -> None:
    guide_path = AWS_MP_DIR / "AWS-MARKETPLACE-SUBMISSION-GUIDE.md"
    assert guide_path.is_file()
    text = guide_path.read_text(encoding="utf-8")

    for expected in (
        "Operating LLC tax profile",
        "airgap_core_annual",
        "airgap_regulated_annual",
        "package_ecr.sh",
        "cloudformation-eks.yaml",
        "aws-marketplace-listing.json",
        "support@vergedocs.com",
        "https://vergedocs.com/security/",
        "© 2026 VergeDocs",
    ):
        assert expected in text, f"Missing expected item {expected!r} in submission guide"


# ---------------------------------------------------------------------------
# 5. Strict Clean-Room OpSec Scan Across enterprise/aws-marketplace/
# ---------------------------------------------------------------------------


# Construct patterns dynamically without embedding literal forbidden strings in source files.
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


def test_zero_opsec_leaks_in_aws_marketplace_dir() -> None:
    skip_dirs = {"__pycache__", ".pytest_cache"}
    findings: list[str] = []

    assert AWS_MP_DIR.is_dir()
    files = [
        p
        for p in sorted(AWS_MP_DIR.rglob("*"))
        if p.is_file() and not any(part in skip_dirs for part in p.parts)
    ]
    assert len(files) >= 5
    for path in files:
        text = path.read_text(encoding="utf-8", errors="ignore")
        for rule_name, rx in OPSEC_FORBIDDEN_PATTERNS:
            m = rx.search(text)
            if m:
                findings.append(f"{rule_name} @ {path.relative_to(REPO_ROOT)}: {m.group(0)!r}")

    assert not findings, "Clean-room OpSec leaks detected:\n" + "\n".join(findings)
