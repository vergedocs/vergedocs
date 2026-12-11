"""VergeDocs Scan Relay — Configuration Loader, Multi-Tenant Routing & Secret-Expiry Checker.

Handles:
- JSON configuration loading/saving (`relay.json`) with environment variable overrides
- Configurable SMTP message size ceiling (default 150 MB matching Microsoft Graph upload sessions)
- Multi-tenant sender-domain routing (`graph.tenant_routes`) so one MSP host serves multiple M365 tenants
- 30-day Microsoft Entra ID client-secret expiration evaluation across default & routed tenants

Copyright (c) 2026 VergeDocs. All rights reserved.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from graph_sender import (
    DEFAULT_INLINE_LIMIT_BYTES,
    DEFAULT_MAX_ATTACHMENT_BYTES,
    DEFAULT_SECRET_EXPIRY_WARN_DAYS,
    GraphConfig,
    TenantRoute,
    normalize_domain,
)
from smtp_relay import DEFAULT_MAX_MESSAGE_BYTES, SmtpConfig


def _clean_config_value(raw: Any) -> str:
    """Treat empty strings and `<PLACEHOLDER>` template markers as unset so env vars win."""
    val = str(raw or "").strip()
    if len(val) >= 2 and val.startswith("<") and val.endswith(">"):
        return ""
    return val


def parse_expiry_datetime(raw: str) -> Optional[_dt.datetime]:
    """Parse an ISO-8601 date (`YYYY-MM-DD`) or UTC timestamp into a timezone-aware UTC datetime."""
    cleaned = (raw or "").strip()
    if not cleaned:
        return None
    if len(cleaned) == 10 and cleaned[4] == "-" and cleaned[7] == "-":
        try:
            d = _dt.date.fromisoformat(cleaned)
            return _dt.datetime(d.year, d.month, d.day, 23, 59, 59, tzinfo=_dt.timezone.utc)
        except ValueError:
            return None
    iso_candidate = cleaned[:-1] + "+00:00" if cleaned.endswith("Z") else cleaned
    try:
        dt = _dt.datetime.fromisoformat(iso_candidate)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_dt.timezone.utc)
    return dt.astimezone(_dt.timezone.utc)


def check_secret_expiry(
    secret_expires_at: str,
    *,
    warn_days: int = DEFAULT_SECRET_EXPIRY_WARN_DAYS,
    now: Optional[_dt.datetime] = None,
    scope: str = "default",
) -> dict[str, Any]:
    """Evaluate a single Entra client-secret expiration timestamp against the warning window."""
    raw = (secret_expires_at or "").strip()
    threshold = max(1, int(warn_days))
    if not raw:
        return {
            "scope": scope,
            "status": "untracked",
            "configured": False,
            "expires_at": "",
            "days_remaining": None,
            "warning": False,
            "expired": False,
            "message": f"Entra client secret expiration date not set for '{scope}'.",
        }

    exp_dt = parse_expiry_datetime(raw)
    if exp_dt is None:
        return {
            "scope": scope,
            "status": "invalid",
            "configured": True,
            "expires_at": raw,
            "days_remaining": None,
            "warning": True,
            "expired": False,
            "message": f"Invalid secret_expires_at date '{raw}' for '{scope}' (use YYYY-MM-DD or ISO-8601).",
        }

    now_utc = now.astimezone(_dt.timezone.utc) if now is not None else _dt.datetime.now(_dt.timezone.utc)
    if len(raw) == 10 and raw[4] == "-" and raw[7] == "-":
        days_remaining = (exp_dt.date() - now_utc.date()).days
    else:
        delta_seconds = (exp_dt - now_utc).total_seconds()
        days_remaining = int(delta_seconds // 86400) if delta_seconds < 0 else int(delta_seconds // 86400)

    exp_label = raw if len(raw) == 10 else exp_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    if days_remaining < 0:
        return {
            "scope": scope,
            "status": "expired",
            "configured": True,
            "expires_at": exp_label,
            "days_remaining": days_remaining,
            "warning": True,
            "expired": True,
            "message": (
                f"Entra client secret for '{scope}' EXPIRED {abs(days_remaining)} day(s) ago ({exp_label}). "
                "Rotate immediately in Microsoft Entra ID to restore scans."
            ),
        }

    if days_remaining <= threshold:
        return {
            "scope": scope,
            "status": "expiring_soon",
            "configured": True,
            "expires_at": exp_label,
            "days_remaining": days_remaining,
            "warning": True,
            "expired": False,
            "message": (
                f"Entra client secret for '{scope}' expires in {days_remaining} day(s) ({exp_label}). "
                "Rotate before expiration to prevent copier outages."
            ),
        }

    return {
        "scope": scope,
        "status": "ok",
        "configured": True,
        "expires_at": exp_label,
        "days_remaining": days_remaining,
        "warning": False,
        "expired": False,
        "message": (
            f"Entra client secret for '{scope}' is valid ({days_remaining} day(s) remaining, expires {exp_label})."
        ),
    }


def evaluate_secret_expiries(
    graph_cfg: GraphConfig,
    *,
    now: Optional[_dt.datetime] = None,
) -> dict[str, Any]:
    """Evaluate client-secret expiration across the default tenant and all multi-tenant routes."""
    warn_days = max(1, int(getattr(graph_cfg, "secret_expiry_warn_days", DEFAULT_SECRET_EXPIRY_WARN_DAYS)))
    items: list[dict[str, Any]] = []

    if graph_cfg.is_default_configured() or graph_cfg.secret_expires_at.strip() or not graph_cfg.tenant_routes:
        items.append(
            check_secret_expiry(
                graph_cfg.secret_expires_at,
                warn_days=warn_days,
                now=now,
                scope="default",
            )
        )

    for domain in sorted(graph_cfg.tenant_routes.keys()):
        route = graph_cfg.tenant_routes[domain]
        scope_name = route.sender_domain or normalize_domain(domain)
        items.append(
            check_secret_expiry(
                route.secret_expires_at,
                warn_days=warn_days,
                now=now,
                scope=scope_name,
            )
        )

    alerts = [item for item in items if item["warning"]]
    any_expired = any(item["expired"] for item in items)
    any_invalid = any(item["status"] == "invalid" for item in items)
    any_expiring = any(item["status"] == "expiring_soon" for item in items)
    any_ok = any(item["status"] == "ok" for item in items)

    if any_expired:
        overall = "expired"
    elif any_expiring:
        overall = "expiring_soon"
    elif any_invalid:
        overall = "invalid"
    elif any_ok:
        overall = "ok"
    else:
        overall = "untracked"

    if alerts:
        summary = " ".join(item["message"] for item in alerts)
    elif any_ok:
        summary = f"All tracked Entra client secrets are valid (>{warn_days} days remaining)."
    else:
        summary = "No Entra client-secret expiration dates configured yet."

    return {
        "status": overall,
        "warn_days": warn_days,
        "warning": bool(alerts),
        "expired": any_expired,
        "alert_count": len(alerts),
        "alerts": alerts,
        "tenants": items,
        "message": summary,
    }


def _parse_tenant_routes(raw_routes: Any) -> dict[str, TenantRoute]:
    routes: dict[str, TenantRoute] = {}
    if isinstance(raw_routes, dict):
        items = raw_routes.items()
    elif isinstance(raw_routes, list):
        items = [
            (str(entry.get("sender_domain", "")), entry)
            for entry in raw_routes
            if isinstance(entry, dict)
        ]
    else:
        return routes

    for raw_domain, entry in items:
        if not isinstance(entry, dict):
            continue
        domain = normalize_domain(str(entry.get("sender_domain") or raw_domain))
        if not domain or "." not in domain:
            continue
        save_sent_raw = entry.get("save_to_sent_items", None)
        save_sent = None if save_sent_raw is None else bool(save_sent_raw)
        routes[domain] = TenantRoute(
            sender_domain=domain,
            tenant_id=_clean_config_value(entry.get("tenant_id")),
            client_id=_clean_config_value(entry.get("client_id")),
            client_secret=_clean_config_value(entry.get("client_secret")),
            default_sender=_clean_config_value(entry.get("default_sender")),
            force_default_sender=bool(entry.get("force_default_sender", False)),
            save_to_sent_items=save_sent,
            secret_expires_at=_clean_config_value(entry.get("secret_expires_at")),
            label=_clean_config_value(entry.get("label")),
        )
    return routes


@dataclass
class RelayAppConfig:
    smtp: SmtpConfig = field(default_factory=SmtpConfig)
    graph: GraphConfig = field(default_factory=GraphConfig)
    admin_host: str = "127.0.0.1"
    admin_port: int = 8090
    admin_enabled: bool = True
    license_key: str = ""
    dlq_path: str = ""

    def to_dict(self) -> dict[str, Any]:
        routes_dict = {
            domain: {
                "sender_domain": route.sender_domain or domain,
                "tenant_id": route.tenant_id,
                "client_id": route.client_id,
                "client_secret": route.client_secret,
                "default_sender": route.default_sender,
                "force_default_sender": route.force_default_sender,
                "save_to_sent_items": route.save_to_sent_items,
                "secret_expires_at": route.secret_expires_at,
                "label": route.label,
            }
            for domain, route in sorted(self.graph.tenant_routes.items())
        }
        return {
            "smtp": {
                "host": self.smtp.host,
                "port": self.smtp.port,
                "hostname": self.smtp.hostname,
                "allowed_ips": list(self.smtp.allowed_ips),
                "auth_username": self.smtp.auth_username,
                "auth_password": self.smtp.auth_password,
                "max_message_bytes": self.smtp.max_message_bytes,
                "command_timeout_seconds": self.smtp.command_timeout_seconds,
            },
            "graph": {
                "tenant_id": self.graph.tenant_id,
                "client_id": self.graph.client_id,
                "client_secret": self.graph.client_secret,
                "default_sender": self.graph.default_sender,
                "force_default_sender": self.graph.force_default_sender,
                "save_to_sent_items": self.graph.save_to_sent_items,
                "timeout_seconds": self.graph.timeout_seconds,
                "max_retries": self.graph.max_retries,
                "base_backoff_seconds": self.graph.base_backoff_seconds,
                "inline_attachment_limit_bytes": self.graph.inline_attachment_limit_bytes,
                "max_attachment_bytes": self.graph.max_attachment_bytes,
                "secret_expires_at": self.graph.secret_expires_at,
                "secret_expiry_warn_days": self.graph.secret_expiry_warn_days,
                "alert_webhook_url": self.graph.alert_webhook_url,
                "tenant_routes": routes_dict,
            },
            "admin": {
                "enabled": self.admin_enabled,
                "host": self.admin_host,
                "port": self.admin_port,
            },
            "license_key": self.license_key,
            "dlq_path": self.dlq_path,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RelayAppConfig":
        smtp_d = data.get("smtp", {}) if isinstance(data.get("smtp"), dict) else {}
        graph_d = data.get("graph", {}) if isinstance(data.get("graph"), dict) else {}
        admin_d = data.get("admin", {}) if isinstance(data.get("admin"), dict) else {}

        allowed_raw = smtp_d.get("allowed_ips", ["127.0.0.1", "::1"])
        allowed_ips = [str(x) for x in allowed_raw] if isinstance(allowed_raw, list) else ["127.0.0.1", "::1"]

        env_max_bytes = os.environ.get("VERGEDOCS_MAX_MESSAGE_BYTES", "").strip()
        raw_max_bytes = smtp_d.get("max_message_bytes")
        if raw_max_bytes is not None:
            max_message_bytes = int(raw_max_bytes)
        elif env_max_bytes:
            max_message_bytes = int(env_max_bytes)
        else:
            max_message_bytes = DEFAULT_MAX_MESSAGE_BYTES

        smtp_cfg = SmtpConfig(
            host=str(smtp_d.get("host", "127.0.0.1")),
            port=int(smtp_d.get("port", 2525)),
            hostname=str(smtp_d.get("hostname", "vergedocs-scan-relay.local")),
            allowed_ips=allowed_ips,
            auth_username=str(smtp_d.get("auth_username", "")),
            auth_password=str(smtp_d.get("auth_password", "")),
            max_message_bytes=max_message_bytes,
            command_timeout_seconds=float(smtp_d.get("command_timeout_seconds", 60.0)),
        )

        tenant_routes = _parse_tenant_routes(
            graph_d.get("tenant_routes", data.get("tenant_routes", {}))
        )

        secret_expires_at = (
            _clean_config_value(graph_d.get("secret_expires_at"))
            or _clean_config_value(data.get("secret_expires_at"))
            or os.environ.get("VERGEDOCS_SECRET_EXPIRES_AT", "").strip()
        )
        alert_webhook_url = (
            _clean_config_value(graph_d.get("alert_webhook_url"))
            or _clean_config_value(data.get("alert_webhook_url"))
            or os.environ.get("VERGEDOCS_ALERT_WEBHOOK_URL", "").strip()
        )

        graph_cfg = GraphConfig(
            tenant_id=_clean_config_value(graph_d.get("tenant_id")) or os.environ.get("VERGEDOCS_TENANT_ID", "").strip(),
            client_id=_clean_config_value(graph_d.get("client_id")) or os.environ.get("VERGEDOCS_CLIENT_ID", "").strip(),
            client_secret=_clean_config_value(graph_d.get("client_secret"))
            or os.environ.get("VERGEDOCS_CLIENT_SECRET", "").strip(),
            default_sender=_clean_config_value(graph_d.get("default_sender"))
            or os.environ.get("VERGEDOCS_DEFAULT_SENDER", "").strip(),
            force_default_sender=bool(graph_d.get("force_default_sender", False)),
            save_to_sent_items=bool(graph_d.get("save_to_sent_items", False)),
            timeout_seconds=float(graph_d.get("timeout_seconds", 30.0)),
            max_retries=int(graph_d.get("max_retries", 3)),
            base_backoff_seconds=float(graph_d.get("base_backoff_seconds", 0.5)),
            inline_attachment_limit_bytes=int(
                graph_d.get("inline_attachment_limit_bytes", DEFAULT_INLINE_LIMIT_BYTES)
            ),
            max_attachment_bytes=int(
                graph_d.get("max_attachment_bytes", DEFAULT_MAX_ATTACHMENT_BYTES)
            ),
            secret_expires_at=secret_expires_at,
            secret_expiry_warn_days=int(
                graph_d.get("secret_expiry_warn_days", DEFAULT_SECRET_EXPIRY_WARN_DAYS)
            ),
            alert_webhook_url=alert_webhook_url,
            tenant_routes=tenant_routes,
        )

        license_key = (
            _clean_config_value(data.get("license_key"))
            or os.environ.get("VERGEDOCS_LICENSE_KEY", "").strip()
        )

        return cls(
            smtp=smtp_cfg,
            graph=graph_cfg,
            admin_host=str(admin_d.get("host", "127.0.0.1")),
            admin_port=int(admin_d.get("port", 8090)),
            admin_enabled=bool(admin_d.get("enabled", True)),
            license_key=license_key,
            dlq_path=(
                _clean_config_value(data.get("dlq_path"))
                or os.environ.get("VERGEDOCS_DLQ_PATH", "").strip()
            ),
        )


def load_config(path: Optional[str | Path]) -> RelayAppConfig:
    if path is None:
        return RelayAppConfig.from_dict({})
    cfg_path = Path(path)
    if not cfg_path.exists():
        return RelayAppConfig.from_dict({})
    raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Configuration file {cfg_path} must contain a JSON object.")
    return RelayAppConfig.from_dict(raw)


def save_config(path: str | Path, config: RelayAppConfig) -> None:
    cfg_path = Path(path)
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    rendered = json.dumps(config.to_dict(), indent=2) + "\n"
    cfg_path.write_text(rendered, encoding="utf-8")
