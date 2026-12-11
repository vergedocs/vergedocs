"""VergeDocs Scan Relay — Command-Line Interface & Runtime Orchestrator.

Usage:
    vergedocs-scan-relay init-config --output relay.json
    vergedocs-scan-relay serve --config relay.json
    vergedocs-scan-relay verify-license --key vd_relay_v1.<payload>.<sig>
    vergedocs-scan-relay test-graph --config relay.json

Copyright (c) 2026 VergeDocs. All rights reserved.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import signal
import sys
from pathlib import Path
from typing import Any, Optional, Sequence

from admin_ui import APP_VERSION, AdminServer
from config import (
    RelayAppConfig,
    _clean_config_value,
    evaluate_secret_expiries,
    load_config,
    save_config,
)
from copier_templates import SUPPORTED_VENDORS, generate_copier_template
from dlq import DeadLetterQueue
from graph_sender import (
    GraphConfig,
    GraphMailSender,
    RelayMessage,
    dispatch_expiry_webhook,
)
from license_gate import LicenseGate, verify_license_key
from smtp_relay import RelayStats, SmtpConfig, SmtpRelayServer


async def _run_serve(config: RelayAppConfig, config_path: Optional[Path]) -> int:
    stats = RelayStats()
    license_gate = LicenseGate(config.license_key)
    graph_sender = GraphMailSender(config.graph)
    dlq = DeadLetterQueue(config.dlq_path or None)

    async def _handle_scan(message: RelayMessage, _copier_ip: str):
        return await asyncio.to_thread(graph_sender.send_mail, message)

    relay = SmtpRelayServer(
        config.smtp,
        _handle_scan,
        license_gate=license_gate,
        stats=stats,
        dlq=dlq,
    )

    def _persist_if_configured() -> None:
        if config_path is None:
            return
        config.smtp = relay.config
        config.graph = graph_sender.config
        save_config(config_path, config)

    def _update_license_value(new_key: str) -> None:
        config.license_key = new_key

    admin: Optional[AdminServer] = None
    if config.admin_enabled:
        admin = AdminServer(
            relay,
            graph_sender,
            host=config.admin_host,
            port=config.admin_port,
            dlq=dlq,
            on_config_saved=_persist_if_configured,
            on_license_updated=_update_license_value,
        )
        admin.start()

    await relay.start()

    lic = license_gate.status_dict()
    expiry_eval = evaluate_secret_expiries(config.graph)
    max_mb = round(config.smtp.max_message_bytes / (1024 * 1024), 1)
    print(f"VergeDocs Scan Relay v{APP_VERSION}")
    print(f"  SMTP Listener : {config.smtp.host}:{relay.bound_port} (max {max_mb} MB)")
    if admin is not None:
        print(f"  Admin Console : http://{admin.host}:{admin.bound_port}/")
    if config.graph.tenant_routes:
        print(f"  Multi-Tenant  : {len(config.graph.tenant_routes)} sender-domain route(s) active")
    print(f"  License Mode  : {lic['tier_label']} ({lic['mode']}, zero phone-home)")
    print("  Privacy       : Zero disk retention • Zero PII logging")
    if expiry_eval.get("warning"):
        print(f"  WARNING       : {expiry_eval['message']}", file=sys.stderr)
        if config.graph.alert_webhook_url:
            await asyncio.to_thread(
                dispatch_expiry_webhook,
                config.graph.alert_webhook_url,
                expiry_eval,
            )
    print("Press Ctrl+C to stop.")

    stop_event = asyncio.Event()

    def _request_stop() -> None:
        stop_event.set()

    loop = asyncio.get_running_loop()
    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                loop.add_signal_handler(sig, _request_stop)
            except NotImplementedError:
                # Windows event loops handle Ctrl+C via KeyboardInterrupt.
                pass

    try:
        await stop_event.wait()
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        await relay.stop()
        if admin is not None:
            admin.stop()
    return 0


def _cmd_init_config(args: argparse.Namespace) -> int:
    out_path = Path(args.output)
    if out_path.exists() and not args.force:
        print(f"Refusing to overwrite existing {out_path} (pass --force to overwrite).", file=sys.stderr)
        return 1
    cfg = RelayAppConfig()
    cfg.smtp.allowed_ips = ["127.0.0.1", "192.168.1.0/24"]
    cfg.graph.default_sender = "scans@yourdomain.com"
    save_config(out_path, cfg)
    print(f"Wrote starter VergeDocs Scan Relay config to {out_path}")
    return 0


def _cmd_verify_license(args: argparse.Namespace) -> int:
    key = (args.key or "").strip()
    if not key and args.config:
        cfg = load_config(args.config)
        key = cfg.license_key
    kwargs: dict[str, Any] = {}
    if args.public_key:
        kwargs["public_key"] = args.public_key
    info = verify_license_key(key, **kwargs)
    print(
        json.dumps(
            {
                "valid": info.valid,
                "mode": info.mode,
                "tier_code": info.tier.code,
                "tier_label": info.tier.label,
                "price_usd": info.tier.price_usd,
                "max_copiers": info.tier.max_copiers,
                "license_id": info.license_id,
                "customer": info.customer,
                "issued_at": info.issued_at,
                "expires_at": info.expires_at,
                "reason": info.reason,
            },
            indent=2,
        )
    )
    return 0 if info.valid else 2


def _cmd_test_graph(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    sender = GraphMailSender(cfg.graph)
    result = sender.test_connection()
    print(json.dumps(result, indent=2))
    return 0 if result.get("ok") else 1


def _cmd_copier_template(args: argparse.Namespace) -> int:
    tpl = generate_copier_template(
        args.vendor,
        relay_host=args.relay_host,
        smtp_port=args.smtp_port,
        sender_address=args.sender,
        auth_enabled=bool(args.auth_user),
        auth_username=args.auth_user or "",
    )
    if args.json:
        print(json.dumps(tpl, indent=2))
    else:
        print(tpl["text_template"])
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    cfg_path = Path(args.config) if args.config else None
    cfg = load_config(cfg_path)
    if args.smtp_host:
        cfg.smtp.host = args.smtp_host
    if args.smtp_port is not None:
        cfg.smtp.port = int(args.smtp_port)
    if args.admin_host:
        cfg.admin_host = args.admin_host
    if args.admin_port is not None:
        cfg.admin_port = int(args.admin_port)
    if args.no_admin:
        cfg.admin_enabled = False
    if getattr(args, "dlq_path", None):
        cfg.dlq_path = str(args.dlq_path).strip()
    try:
        return asyncio.run(_run_serve(cfg, cfg_path))
    except KeyboardInterrupt:
        return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vergedocs-scan-relay",
        description="VergeDocs Scan Relay — Local on-premises SMTP-to-Microsoft-365 Graph copier relay.",
    )
    parser.add_argument("--version", action="version", version=f"VergeDocs Scan Relay {APP_VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_serve = sub.add_parser("serve", help="Run the local SMTP relay and Admin UI dashboard.")
    p_serve.add_argument("--config", default="relay.json", help="Path to relay JSON config file.")
    p_serve.add_argument("--smtp-host", default=None, help="Override SMTP listen host (e.g. 0.0.0.0).")
    p_serve.add_argument("--smtp-port", type=int, default=None, help="Override SMTP listen port (default 2525).")
    p_serve.add_argument("--admin-host", default=None, help="Override Admin UI host (default 127.0.0.1).")
    p_serve.add_argument("--admin-port", type=int, default=None, help="Override Admin UI port (default 8090).")
    p_serve.add_argument("--no-admin", action="store_true", help="Disable the local HTTP Admin UI.")
    p_serve.add_argument("--dlq-path", default=None, help="Optional local JSON file path to persist failed scans (DLQ).")
    p_serve.set_defaults(func=_cmd_serve)

    p_init = sub.add_parser("init-config", help="Generate a starter relay.json configuration file.")
    p_init.add_argument("--output", default="relay.json", help="Output path for starter config.")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing config file.")
    p_init.set_defaults(func=_cmd_init_config)

    p_lic = sub.add_parser("verify-license", help="Offline-verify an Ed25519 license key.")
    p_lic.add_argument("--key", default="", help="License token (vd_relay_v1.<payload>.<sig>).")
    p_lic.add_argument("--config", default=None, help="Optional relay.json path to read license_key from.")
    p_lic.add_argument("--public-key", default=None, help="Optional base64url Ed25519 public key override.")
    p_lic.set_defaults(func=_cmd_verify_license)

    p_graph = sub.add_parser("test-graph", help="Verify Microsoft 365 Entra OAuth 2.0 credentials.")
    p_graph.add_argument("--config", default="relay.json", help="Path to relay JSON config file.")
    p_graph.set_defaults(func=_cmd_test_graph)

    p_tpl = sub.add_parser("copier-template", help="Generate LAN SMTP setup instructions for an office copier/MFP.")
    p_tpl.add_argument("vendor", choices=list(SUPPORTED_VENDORS), help="Copier/MFP brand.")
    p_tpl.add_argument("--relay-host", default="192.168.1.50", help="LAN IP of host running Scan Relay.")
    p_tpl.add_argument("--smtp-port", type=int, default=2525, help="Scan Relay SMTP port (default 2525).")
    p_tpl.add_argument("--sender", default="scans@yourdomain.com", help="Microsoft 365 default sender address.")
    p_tpl.add_argument("--auth-user", default="", help="Optional local SMTP AUTH username.")
    p_tpl.add_argument("--json", action="store_true", help="Output template as JSON.")
    p_tpl.set_defaults(func=_cmd_copier_template)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
