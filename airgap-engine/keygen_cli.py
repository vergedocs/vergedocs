#!/usr/bin/env python3
"""VergeDocs Airgap — Offline Ed25519 License Keygen & Verification CLI.

Usage:
    python keygen_cli.py keygen --out-dir ./keys
    python keygen_cli.py issue --private-key ./keys/private.pem --org "Acme Corp" --tier enterprise --max-cores 32 --days 365
    python keygen_cli.py verify --public-key ./keys/public.pem --token <token-or-file>
    python keygen_cli.py inspect --token <token-or-file>

100% offline. Copyright (c) 2026 VergeDocs — https://vergedocs.com.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from license_manager import (
    CRYPTO_BACKEND,
    LicenseError,
    decode_unverified_payload,
    export_public_key_b64url,
    generate_keypair,
    issue_license,
    verify_license,
)


def _read_token_arg(value: str) -> str:
    candidate = Path(value)
    if candidate.is_file():
        return candidate.read_text(encoding="utf-8").strip()
    return value.strip()


def _cmd_keygen(args: argparse.Namespace) -> int:
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    priv_path = out_dir / "private.pem"
    pub_path = out_dir / "public.pem"

    if not args.force and (priv_path.exists() or pub_path.exists()):
        print("Error: key files already exist. Pass --force to overwrite.", file=sys.stderr)
        return 2

    priv_pem, pub_pem = generate_keypair()
    priv_path.write_bytes(priv_pem)
    pub_path.write_bytes(pub_pem)

    try:
        os.chmod(priv_path, 0o600)
    except OSError:
        pass

    result = {
        "status": "ok",
        "algorithm": CRYPTO_BACKEND,
        "private_key_path": str(priv_path),
        "public_key_path": str(pub_path),
        "public_key_b64url": export_public_key_b64url(pub_pem),
    }
    print(json.dumps(result, indent=2))
    return 0


def _cmd_issue(args: argparse.Namespace) -> int:
    priv_path = Path(args.private_key)
    if not priv_path.is_file():
        print(f"Error: private key file not found: {priv_path}", file=sys.stderr)
        return 2

    token = issue_license(
        priv_path.read_bytes(),
        org=args.org,
        tier=args.tier,
        max_cores=args.max_cores,
        days_valid=args.days,
        airgap_only=True,
    )
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(token + "\n", encoding="utf-8")
        print(json.dumps({"status": "ok", "written_to": str(out_path), "token": token}, indent=2))
    else:
        print(token)
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    pub_input: bytes | str = args.public_key
    pub_path = Path(args.public_key)
    if pub_path.is_file():
        pub_input = pub_path.read_bytes()

    token = _read_token_arg(args.token)
    try:
        claims = verify_license(token, pub_input)
    except LicenseError as exc:
        print(json.dumps({"valid": False, "error_code": exc.code, "error": exc.message}, indent=2))
        return 1

    print(json.dumps(claims.to_public_dict(), indent=2))
    return 0


def _cmd_inspect(args: argparse.Namespace) -> int:
    token = _read_token_arg(args.token)
    try:
        payload = decode_unverified_payload(token)
    except LicenseError as exc:
        print(json.dumps({"error_code": exc.code, "error": exc.message}, indent=2), file=sys.stderr)
        return 1

    print(json.dumps({"verified": False, "payload": payload}, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="keygen_cli.py",
        description="VergeDocs Airgap — Offline Ed25519 License Management CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_gen = sub.add_parser("keygen", help="Generate a new offline Ed25519 signing keypair")
    p_gen.add_argument("--out-dir", required=True, help="Directory to write private.pem and public.pem")
    p_gen.add_argument("--force", action="store_true", help="Overwrite existing key files")
    p_gen.set_defaults(func=_cmd_keygen)

    p_issue = sub.add_parser("issue", help="Sign a new offline VergeDocs Airgap license token")
    p_issue.add_argument("--private-key", required=True, help="Path to Ed25519 private.pem")
    p_issue.add_argument("--org", required=True, help="Licensed organization name")
    p_issue.add_argument("--tier", default="enterprise", help="License tier (team, enterprise, sovereign)")
    p_issue.add_argument("--max-cores", type=int, default=16, help="Maximum licensed CPU cores")
    p_issue.add_argument("--days", type=int, default=365, help="Validity duration in days")
    p_issue.add_argument("--out", help="Optional output file path for the signed token")
    p_issue.set_defaults(func=_cmd_issue)

    p_verify = sub.add_parser("verify", help="Verify a license token 100% offline")
    p_verify.add_argument("--public-key", required=True, help="Path to public.pem or raw base64url public key")
    p_verify.add_argument("--token", required=True, help="License token string or path to license file")
    p_verify.set_defaults(func=_cmd_verify)

    p_inspect = sub.add_parser("inspect", help="Inspect unverified payload of a license token")
    p_inspect.add_argument("--token", required=True, help="License token string or path to license file")
    p_inspect.set_defaults(func=_cmd_inspect)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
