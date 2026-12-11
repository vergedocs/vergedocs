"""VergeDocs Billing Email Dispatcher — Zero-Dependency License Delivery.

Supports:
  - SMTP (STARTTLS on port 587 or SSL on port 465 for Proton Bridge, Fastmail, Postmark SMTP)
  - Resend HTTPS API (https://api.resend.com/emails via urllib.request)
  - Postmark HTTPS API (https://api.postmarkapp.com/email via urllib.request)
  - Dry-run / in-memory mock transport for deterministic automated tests

Copyright (c) 2026 VergeDocs — https://vergedocs.com — billing@vergedocs.com
"""

from __future__ import annotations

import html
import json
import os
import smtplib
import ssl
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from email.message import EmailMessage
from typing import Any, Callable

from catalog import (
    BILLING_EMAIL,
    BRAND_NAME,
    SITE_URL,
    SUPPORT_EMAIL,
    SkuSpec,
    format_copyright_line,
    get_legal_entity,
)
from license_issuer import IssuedLicense

DEFAULT_FROM_HEADER = f"{BRAND_NAME} Billing <{BILLING_EMAIL}>"
DRY_RUN_PROVIDERS: frozenset[str] = frozenset({"dry_run", "mock", "memory"})


class MailDeliveryError(Exception):
    """Raised when sending a license delivery email fails."""


@dataclass(frozen=True)
class EmailPayload:
    """Rendered transactional license delivery email."""

    to_email: str
    from_header: str
    reply_to: str
    subject: str
    text_body: str
    html_body: str
    sku: str
    license_id: str


@dataclass(frozen=True)
class DeliveryResult:
    """Result returned by an email transport."""

    ok: bool
    provider: str
    message_id: str = ""
    detail: str = ""
    simulated: bool = False

    @property
    def delivery_status(self) -> str:
        """Canonical delivery status: 'sent', 'simulated', or 'failed'."""
        if not self.ok:
            return "failed"
        return "simulated" if self.simulated else "sent"


@dataclass(frozen=True)
class MailerConfig:
    """Runtime configuration for VergeDocs outbound email delivery."""

    provider: str = "dry_run"  # "smtp" | "resend" | "postmark" | "dry_run"
    from_header: str = DEFAULT_FROM_HEADER
    reply_to: str = SUPPORT_EMAIL
    # SMTP settings
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_use_ssl: bool = False
    smtp_use_starttls: bool = True
    # HTTPS API settings (Resend / Postmark)
    api_key: str = ""
    api_endpoint: str = ""
    timeout_seconds: float = 15.0
    legal_entity: str = BRAND_NAME

    @property
    def is_dry_run(self) -> bool:
        return self.provider.strip().lower() in DRY_RUN_PROVIDERS

    @classmethod
    def from_env(cls) -> "MailerConfig":
        provider = os.environ.get("VERGEDOCS_MAIL_PROVIDER", "").strip().lower()
        if not provider:
            if os.environ.get("RESEND_API_KEY"):
                provider = "resend"
            elif os.environ.get("POSTMARK_SERVER_TOKEN"):
                provider = "postmark"
            elif os.environ.get("SMTP_HOST"):
                provider = "smtp"
            else:
                provider = "dry_run"

        api_key = ""
        if provider == "resend":
            api_key = os.environ.get("RESEND_API_KEY", "").strip()
        elif provider == "postmark":
            api_key = os.environ.get("POSTMARK_SERVER_TOKEN", "").strip()

        smtp_port_raw = os.environ.get("SMTP_PORT", "587").strip()
        smtp_port = int(smtp_port_raw) if smtp_port_raw.isdigit() else 587
        use_ssl = os.environ.get("SMTP_USE_SSL", "").strip().lower() in {"1", "true", "yes"}
        use_starttls = os.environ.get("SMTP_USE_STARTTLS", "1").strip().lower() not in {
            "0",
            "false",
            "no",
        }

        return cls(
            provider=provider,
            from_header=os.environ.get("VERGEDOCS_MAIL_FROM", DEFAULT_FROM_HEADER).strip()
            or DEFAULT_FROM_HEADER,
            reply_to=os.environ.get("VERGEDOCS_MAIL_REPLY_TO", SUPPORT_EMAIL).strip()
            or SUPPORT_EMAIL,
            smtp_host=os.environ.get("SMTP_HOST", "").strip(),
            smtp_port=smtp_port,
            smtp_username=os.environ.get("SMTP_USERNAME", "").strip(),
            smtp_password=os.environ.get("SMTP_PASSWORD", "").strip(),
            smtp_use_ssl=use_ssl,
            smtp_use_starttls=use_starttls,
            api_key=api_key,
            api_endpoint=os.environ.get("VERGEDOCS_MAIL_API_ENDPOINT", "").strip(),
            timeout_seconds=float(os.environ.get("VERGEDOCS_MAIL_TIMEOUT", "15")),
            legal_entity=get_legal_entity(),
        )


def render_license_email(
    spec: SkuSpec,
    issued: IssuedLicense,
    *,
    to_email: str,
    from_header: str = DEFAULT_FROM_HEADER,
    reply_to: str = SUPPORT_EMAIL,
    legal_entity: str | None = None,
) -> EmailPayload:
    """Render clean plain-text and HTML license delivery emails."""
    resolved_entity = get_legal_entity(legal_entity)
    copyright_line = format_copyright_line(resolved_entity)
    activation_cmd = (
        spec.activation_cli.replace("<LICENSE_KEY>", issued.token)
        if spec.activation_cli
        else issued.token
    )
    expiry_line = issued.expires_at if issued.expires_at else "Perpetual (no expiration)"
    subject = f"Your {spec.name} License Key ({issued.license_id})"

    text_lines = [
        f"Thank you for purchasing {spec.name}.",
        "",
        "Your offline Ed25519 cryptographic license key is ready immediately — no phone-home required.",
        "",
        "ORDER & LICENSE DETAILS",
        f"  Product:       {spec.name}",
        f"  License ID:    {issued.license_id}",
        f"  Licensed To:   {issued.holder}",
        f"  Seller:        {resolved_entity}",
        f"  Tier:          {spec.tier}",
        f"  Issued At:     {issued.issued_at}",
        f"  Valid Until:   {expiry_line}",
        "",
        "OFFLINE ED25519 LICENSE KEY",
        issued.token,
        "",
        "QUICK ACTIVATION COMMAND",
        f"  {activation_cmd}",
        "",
        "DOWNLOAD & DOCUMENTATION",
        f"  {spec.download_url}",
        "",
        f"Need help or a formal W-9 / invoice copy? Reply directly to {SUPPORT_EMAIL}.",
        "",
        f"{copyright_line} · {SITE_URL}",
    ]
    text_body = "\n".join(text_lines)

    esc_name = html.escape(spec.name)
    esc_lic_id = html.escape(issued.license_id)
    esc_holder = html.escape(issued.holder)
    esc_entity = html.escape(resolved_entity)
    esc_tier = html.escape(spec.tier)
    esc_issued = html.escape(issued.issued_at)
    esc_expiry = html.escape(expiry_line)
    esc_token = html.escape(issued.token)
    esc_cmd = html.escape(activation_cmd)
    esc_download = html.escape(spec.download_url)
    esc_support = html.escape(SUPPORT_EMAIL)
    esc_copyright = html.escape(copyright_line)
    esc_site = html.escape(SITE_URL)

    html_body = f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>{html.escape(subject)}</title></head>
<body style="margin:0;padding:24px;background:#F6F8F7;color:#11201A;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;line-height:1.55;">
  <div style="max-width:640px;margin:0 auto;background:#FFFFFF;border:1px solid #DCE4E0;border-radius:10px;overflow:hidden;">
    <div style="background:#132A21;color:#FFFFFF;padding:22px 28px;">
      <div style="font-size:12px;letter-spacing:0.08em;text-transform:uppercase;color:#9AC4B0;margin-bottom:4px;">VergeDocs Offline License Delivery</div>
      <h1 style="margin:0;font-size:20px;font-weight:600;">{esc_name}</h1>
    </div>
    <div style="padding:26px 28px;">
      <p style="margin:0 0 16px;">Thank you for your purchase. Your offline Ed25519 license key verifies locally with zero phone-home or cloud transmission.</p>
      <table style="width:100%;border-collapse:collapse;margin:0 0 20px;font-size:14px;">
        <tr><td style="padding:6px 0;color:#4B5E56;width:140px;">License ID</td><td style="padding:6px 0;font-weight:600;">{esc_lic_id}</td></tr>
        <tr><td style="padding:6px 0;color:#4B5E56;">Licensed To</td><td style="padding:6px 0;">{esc_holder}</td></tr>
        <tr><td style="padding:6px 0;color:#4B5E56;">Seller</td><td style="padding:6px 0;">{esc_entity}</td></tr>
        <tr><td style="padding:6px 0;color:#4B5E56;">Tier</td><td style="padding:6px 0;">{esc_tier}</td></tr>
        <tr><td style="padding:6px 0;color:#4B5E56;">Issued</td><td style="padding:6px 0;">{esc_issued}</td></tr>
        <tr><td style="padding:6px 0;color:#4B5E56;">Valid Until</td><td style="padding:6px 0;">{esc_expiry}</td></tr>
      </table>

      <div style="font-size:12px;font-weight:600;text-transform:uppercase;letter-spacing:0.06em;color:#2E5A44;margin-bottom:6px;">Offline Ed25519 License Key</div>
      <pre style="margin:0 0 20px;padding:14px;background:#F3F6F4;border:1px solid #D3DDD8;border-radius:6px;font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:12px;white-space:pre-wrap;word-break:break-all;">{esc_token}</pre>

      <div style="font-size:12px;font-weight:600;text-transform:uppercase;letter-spacing:0.06em;color:#2E5A44;margin-bottom:6px;">Quick Activation</div>
      <pre style="margin:0 0 22px;padding:12px 14px;background:#132A21;color:#E6F2EC;border-radius:6px;font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:12px;white-space:pre-wrap;word-break:break-all;">{esc_cmd}</pre>

      <p style="margin:0 0 20px;">
        <a href="{esc_download}" style="display:inline-block;padding:11px 18px;background:#2E5A44;color:#FFFFFF;text-decoration:none;border-radius:6px;font-weight:600;font-size:14px;">Download &amp; Setup Guide</a>
      </p>
      <p style="margin:0;font-size:13px;color:#4B5E56;">Questions or invoice copies? Contact <a href="mailto:{esc_support}" style="color:#2E5A44;">{esc_support}</a>.</p>
    </div>
    <div style="padding:14px 28px;background:#F6F8F7;border-top:1px solid #DCE4E0;font-size:12px;color:#5D7068;">
      {esc_copyright} &middot; <a href="{esc_site}" style="color:#5D7068;text-decoration:none;">vergedocs.com</a>
    </div>
  </div>
</body>
</html>
"""

    return EmailPayload(
        to_email=to_email.strip(),
        from_header=from_header,
        reply_to=reply_to,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
        sku=spec.sku,
        license_id=issued.license_id,
    )


class LicenseMailer:
    """Zero-dependency license email dispatcher supporting SMTP, Resend, Postmark & dry-run."""

    def __init__(
        self,
        config: MailerConfig | None = None,
        *,
        transport: Callable[[EmailPayload], DeliveryResult] | None = None,
        capture_sent: bool | None = None,
    ) -> None:
        self._config = config or MailerConfig()
        self._transport = transport
        if capture_sent is not None:
            self._capture_sent = bool(capture_sent)
        else:
            # Capture sent messages in memory ONLY for dry_run/mock/memory or custom test transports;
            # never retain plaintext license keys in unbounded RAM for production SMTP/Resend/Postmark!
            self._capture_sent = (
                self._transport is not None
                or self._config.provider.lower() in ("dry_run", "mock", "memory")
            )
        self.sent_messages: list[EmailPayload] = []

    def _record_sent(self, payload: EmailPayload) -> None:
        if self._capture_sent:
            self.sent_messages.append(payload)

    @property
    def provider(self) -> str:
        return "custom" if self._transport is not None else self._config.provider

    @property
    def is_dry_run(self) -> bool:
        """Return True when this mailer simulates delivery in memory rather than sending real email."""
        return self._transport is None and self._config.is_dry_run

    def send_license(
        self,
        spec: SkuSpec,
        issued: IssuedLicense,
        *,
        to_email: str,
    ) -> DeliveryResult:
        """Render and dispatch the license delivery email."""
        payload = render_license_email(
            spec,
            issued,
            to_email=to_email,
            from_header=self._config.from_header,
            reply_to=self._config.reply_to,
            legal_entity=self._config.legal_entity,
        )
        return self.send_payload(payload)

    def send_payload(self, payload: EmailPayload) -> DeliveryResult:
        if self._transport is not None:
            result = self._transport(payload)
            self._record_sent(payload)
            return result

        provider = self._config.provider.lower()
        if provider in DRY_RUN_PROVIDERS:
            self._record_sent(payload)
            return DeliveryResult(
                ok=True,
                provider="dry_run",
                message_id=f"dryrun-{payload.license_id}",
                detail="Captured in memory (dry-run mode — no real email transmitted).",
                simulated=True,
            )
        if provider == "smtp":
            return self._send_smtp(payload)
        if provider == "resend":
            return self._send_resend(payload)
        if provider == "postmark":
            return self._send_postmark(payload)
        raise MailDeliveryError(f"Unsupported mail provider: {provider!r}")

    def _send_smtp(self, payload: EmailPayload) -> DeliveryResult:
        cfg = self._config
        if not cfg.smtp_host:
            raise MailDeliveryError("SMTP_HOST is required for SMTP mail delivery.")

        msg = EmailMessage()
        msg["From"] = payload.from_header
        msg["To"] = payload.to_email
        msg["Reply-To"] = payload.reply_to
        msg["Subject"] = payload.subject
        msg["X-VergeDocs-License-ID"] = payload.license_id
        msg.set_content(payload.text_body)
        msg.add_alternative(payload.html_body, subtype="html")

        try:
            if cfg.smtp_use_ssl:
                context = ssl.create_default_context()
                with smtplib.SMTP_SSL(
                    cfg.smtp_host, cfg.smtp_port, timeout=cfg.timeout_seconds, context=context
                ) as smtp:
                    if cfg.smtp_username:
                        smtp.login(cfg.smtp_username, cfg.smtp_password)
                    smtp.send_message(msg)
            else:
                with smtplib.SMTP(
                    cfg.smtp_host, cfg.smtp_port, timeout=cfg.timeout_seconds
                ) as smtp:
                    smtp.ehlo()
                    if cfg.smtp_use_starttls:
                        smtp.starttls(context=ssl.create_default_context())
                        smtp.ehlo()
                    if cfg.smtp_username:
                        smtp.login(cfg.smtp_username, cfg.smtp_password)
                    smtp.send_message(msg)
        except Exception as exc:
            raise MailDeliveryError(f"SMTP delivery failed: {exc}") from exc

        self._record_sent(payload)
        return DeliveryResult(
            ok=True,
            provider="smtp",
            message_id=f"smtp-{payload.license_id}",
            detail=f"Delivered via {cfg.smtp_host}:{cfg.smtp_port}",
        )

    def _send_resend(self, payload: EmailPayload) -> DeliveryResult:
        cfg = self._config
        if not cfg.api_key:
            raise MailDeliveryError("RESEND_API_KEY is required for Resend delivery.")

        url = cfg.api_endpoint or "https://api.resend.com/emails"
        body = json.dumps(
            {
                "from": payload.from_header,
                "to": [payload.to_email],
                "reply_to": payload.reply_to,
                "subject": payload.subject,
                "text": payload.text_body,
                "html": payload.html_body,
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {cfg.api_key}",
                "Content-Type": "application/json",
                "User-Agent": "VergeDocs-Billing/1.0",
            },
        )
        data = self._perform_json_request(req, provider="resend")
        self._record_sent(payload)
        return DeliveryResult(
            ok=True,
            provider="resend",
            message_id=str(data.get("id", f"resend-{payload.license_id}")),
            detail="Delivered via Resend API",
        )

    def _send_postmark(self, payload: EmailPayload) -> DeliveryResult:
        cfg = self._config
        if not cfg.api_key:
            raise MailDeliveryError("POSTMARK_SERVER_TOKEN is required for Postmark delivery.")

        url = cfg.api_endpoint or "https://api.postmarkapp.com/email"
        body = json.dumps(
            {
                "From": payload.from_header,
                "To": payload.to_email,
                "ReplyTo": payload.reply_to,
                "Subject": payload.subject,
                "TextBody": payload.text_body,
                "HtmlBody": payload.html_body,
                "MessageStream": "outbound",
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={
                "X-Postmark-Server-Token": cfg.api_key,
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "VergeDocs-Billing/1.0",
            },
        )
        data = self._perform_json_request(req, provider="postmark")
        self._record_sent(payload)
        return DeliveryResult(
            ok=True,
            provider="postmark",
            message_id=str(data.get("MessageID", f"postmark-{payload.license_id}")),
            detail="Delivered via Postmark API",
        )

    def _perform_json_request(
        self, req: urllib.request.Request, *, provider: str
    ) -> dict[str, Any]:
        parsed = urllib.parse.urlparse(req.full_url)
        if parsed.scheme.lower() != "https" or not parsed.netloc:
            raise MailDeliveryError(
                f"{provider} refused non-HTTPS endpoint scheme: {parsed.scheme!r}"
            )
        opener = urllib.request.OpenerDirector()
        for handler in (
            urllib.request.HTTPSHandler(),
            urllib.request.HTTPDefaultErrorHandler(),
            urllib.request.HTTPErrorProcessor(),
            urllib.request.UnknownHandler(),
        ):
            opener.add_handler(handler)
        try:
            with opener.open(req, timeout=self._config.timeout_seconds) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")[:300]
            raise MailDeliveryError(
                f"{provider} HTTP {exc.code}: {err_body}"
            ) from exc
        except Exception as exc:
            raise MailDeliveryError(f"{provider} request failed: {exc}") from exc


def validate_mailer_for_environment(
    mailer: Any,
    *,
    environment: str = "production",
    allow_dry_run: bool = False,
) -> None:
    """Fail fast if a dry-run mailer is active in production or without explicit opt-in."""
    env_norm = (environment or "production").strip().lower()
    if not getattr(mailer, "is_dry_run", False):
        return
    if env_norm == "production":
        raise MailDeliveryError(
            "FATAL: Refusing to start billing server in production with dry-run mail transport. "
            "Configure RESEND_API_KEY, POSTMARK_SERVER_TOKEN, or SMTP_HOST."
        )
    if not allow_dry_run:
        raise MailDeliveryError(
            f"FATAL: Refusing to start billing server with dry-run mail transport in {env_norm!r} "
            "without VERGEDOCS_ALLOW_DRY_RUN=1."
        )
