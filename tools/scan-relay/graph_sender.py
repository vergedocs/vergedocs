"""VergeDocs Scan Relay — Microsoft 365 Graph / OAuth 2.0 Mail Sender.

Zero-external-dependency Microsoft Graph client using OAuth 2.0 Client
Credentials (`Mail.Send` + RBAC-scoped `Mail.ReadWrite` application permissions).
Eliminates Exchange Online SMTP Basic Auth (`535 5.7.139`) and Direct Send
(`550 5.7.68`) failures for office copiers and MFPs.

Features:
- OAuth 2.0 per-tenant token caching with expiry skew & 401 automatic refresh
- Multi-tenant sender-domain routing (one MSP host serving multiple M365 tenants)
- Fast inline `/v1.0/users/{sender}/sendMail` for scans up to 3 MB
- Automatic Graph draft + chunked `createUploadSession` for large scans (up to 150 MB)
- Actionable 403 `ErrorAccessDenied` remediation guidance for `>3 MB` upload sessions
- Optional HTTPS webhook alert dispatcher for 30-day Entra client-secret expiration
- Retry with exponential backoff + `Retry-After` handling
- Injectable HTTP transport, clock, and sleep hooks for 100% offline unit tests
- Zero disk retention & zero PII logging

Copyright (c) 2026 VergeDocs. All rights reserved.
"""

from __future__ import annotations

import base64
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Optional


GRAPH_BASE_URL = "https://graph.microsoft.com/v1.0"
TOKEN_URL_TEMPLATE = "https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/token"
GRAPH_SCOPE = "https://graph.microsoft.com/.default"

# Microsoft Graph inline attachment request ceiling is ~3 MB;
# upload session chunks must be multiples of 320 KiB (327,680 bytes).
DEFAULT_INLINE_LIMIT_BYTES = 3 * 1024 * 1024
DEFAULT_UPLOAD_CHUNK_BYTES = 320 * 1024 * 10  # 3.2 MiB (exact multiple of 320 KiB)
DEFAULT_MAX_ATTACHMENT_BYTES = 150 * 1024 * 1024  # 150 MB Graph ceiling
DEFAULT_SECRET_EXPIRY_WARN_DAYS = 30
TOKEN_EXPIRY_SKEW_SECONDS = 60.0

MAIL_READWRITE_403_HINT = (
    "Grant RBAC-scoped Mail.ReadWrite alongside Mail.Send to the single scanner mailbox "
    "(Microsoft Graph strictly requires Mail.ReadWrite for >3 MB upload-session drafts; "
    "see ENTRA-SETUP-GUIDE.md Steps 2-3)."
)

EXCHANGE_MAX_SEND_SIZE_HINT = (
    "Exchange Online defaults to 35 MB MaxSendSize. Run "
    "'Set-Mailbox -Identity <scanner-mailbox> -MaxSendSize 150MB' in Exchange Online PowerShell."
)

RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


def normalize_domain(raw: str) -> str:
    """Normalize a sender domain key to lowercase without leading '@' or whitespace."""
    cleaned = (raw or "").strip().lower()
    if "@" in cleaned:
        cleaned = cleaned.rsplit("@", 1)[1].strip()
    return cleaned.lstrip("@").strip(".")


def extract_email_domain(addr: str) -> str:
    """Extract lowercase domain from an SMTP email address (returns '' if invalid)."""
    cleaned = _clean_email(addr)
    if "@" not in cleaned:
        return ""
    return normalize_domain(cleaned.rsplit("@", 1)[1])


class GraphSenderError(RuntimeError):
    """Raised when Microsoft 365 OAuth 2.0 or Graph API delivery fails."""

    def __init__(self, message: str, *, status_code: int = 0) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class ScanAttachment:
    filename: str
    content_type: str
    data: bytes


@dataclass
class RelayMessage:
    mail_from: str
    rcpt_to: list[str]
    subject: str = "Scanned Document"
    body_text: str = ""
    body_html: str = ""
    cc: list[str] = field(default_factory=list)
    reply_to: list[str] = field(default_factory=list)
    attachments: list[ScanAttachment] = field(default_factory=list)


@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: dict[str, str]
    body: bytes


HttpTransport = Callable[
    [str, str, dict[str, str], Optional[bytes], float],
    HttpResponse,
]


@dataclass
class TenantRoute:
    """Per-sender-domain Microsoft 365 tenant route for MSP multi-tenant relaying."""

    sender_domain: str = ""
    tenant_id: str = ""
    client_id: str = ""
    client_secret: str = ""
    default_sender: str = ""
    force_default_sender: bool = False
    save_to_sent_items: Optional[bool] = None
    secret_expires_at: str = ""
    label: str = ""

    def __post_init__(self) -> None:
        self.sender_domain = normalize_domain(self.sender_domain)

    def is_configured(self) -> bool:
        return bool(
            self.sender_domain
            and self.tenant_id.strip()
            and self.client_id.strip()
            and self.client_secret.strip()
        )


@dataclass
class GraphConfig:
    tenant_id: str = ""
    client_id: str = ""
    client_secret: str = ""
    default_sender: str = ""
    force_default_sender: bool = False
    save_to_sent_items: bool = False
    timeout_seconds: float = 30.0
    max_retries: int = 3
    base_backoff_seconds: float = 0.5
    inline_attachment_limit_bytes: int = DEFAULT_INLINE_LIMIT_BYTES
    upload_chunk_bytes: int = DEFAULT_UPLOAD_CHUNK_BYTES
    max_attachment_bytes: int = DEFAULT_MAX_ATTACHMENT_BYTES
    secret_expires_at: str = ""
    secret_expiry_warn_days: int = DEFAULT_SECRET_EXPIRY_WARN_DAYS
    alert_webhook_url: str = ""
    tenant_routes: dict[str, TenantRoute] = field(default_factory=dict)

    def is_default_configured(self) -> bool:
        return bool(
            self.tenant_id.strip()
            and self.client_id.strip()
            and self.client_secret.strip()
        )

    def is_configured(self) -> bool:
        if self.is_default_configured():
            return True
        return any(route.is_configured() for route in self.tenant_routes.values())


@dataclass(frozen=True)
class GraphSendResult:
    ok: bool
    status_code: int
    sender: str
    recipient_count: int
    attachment_count: int
    upload_mode: str  # "inline" or "upload_session"
    message_id: str = ""
    error: str = ""
    tenant_domain: str = ""


def default_urllib_transport(
    method: str,
    url: str,
    headers: dict[str, str],
    body: Optional[bytes],
    timeout: float,
) -> HttpResponse:
    """Zero-dependency HTTPS-only transport backed by Python stdlib urllib."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        raise GraphSenderError(f"Refusing non-HTTPS Graph transport URL scheme: {parsed.scheme!r}")
    req = urllib.request.Request(url=url, data=body, headers=headers, method=method)
    opener = urllib.request.OpenerDirector()
    for handler in (
        urllib.request.HTTPSHandler(),
        urllib.request.HTTPDefaultErrorHandler(),
        urllib.request.HTTPErrorProcessor(),
        urllib.request.UnknownHandler(),
    ):
        opener.add_handler(handler)
    try:
        with opener.open(req, timeout=timeout) as resp:
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            return HttpResponse(
                status=int(resp.status),
                headers=resp_headers,
                body=resp.read(),
            )
    except urllib.error.HTTPError as exc:
        resp_headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
        try:
            err_body = exc.read()
        except Exception:
            err_body = b""
        return HttpResponse(
            status=int(exc.code),
            headers=resp_headers,
            body=err_body,
        )


def _clean_email(addr: str) -> str:
    cleaned = (addr or "").strip()
    if cleaned.startswith("<") and cleaned.endswith(">"):
        cleaned = cleaned[1:-1].strip()
    return cleaned


def _dedupe_emails(addresses: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for raw in addresses:
        addr = _clean_email(raw)
        if not addr or "@" not in addr:
            continue
        key = addr.lower()
        if key not in seen:
            seen.add(key)
            result.append(addr)
    return result


def _recipient_list(addresses: list[str]) -> list[dict[str, Any]]:
    return [{"emailAddress": {"address": addr}} for addr in addresses]


def build_graph_message_object(
    message: RelayMessage,
    *,
    include_attachments: bool = True,
) -> dict[str, Any]:
    """Build the Microsoft Graph `message` JSON object for `/sendMail` or `/messages`."""
    envelope_rcpts = _dedupe_emails(message.rcpt_to)
    cc_candidates = {addr.lower() for addr in _dedupe_emails(message.cc)}

    to_list: list[str] = []
    cc_list: list[str] = []
    for addr in envelope_rcpts:
        if addr.lower() in cc_candidates:
            cc_list.append(addr)
        else:
            to_list.append(addr)

    if not to_list and cc_list:
        to_list = cc_list
        cc_list = []

    if message.body_html:
        body_payload = {"contentType": "HTML", "content": message.body_html}
    else:
        body_payload = {
            "contentType": "Text",
            "content": message.body_text or "Scanned document attached.",
        }

    msg_obj: dict[str, Any] = {
        "subject": message.subject or "Scanned Document",
        "body": body_payload,
        "toRecipients": _recipient_list(to_list),
    }
    if cc_list:
        msg_obj["ccRecipients"] = _recipient_list(cc_list)

    reply_to_list = _dedupe_emails(message.reply_to)
    if reply_to_list:
        msg_obj["replyTo"] = _recipient_list(reply_to_list)

    if include_attachments and message.attachments:
        msg_obj["attachments"] = [
            {
                "@odata.type": "#microsoft.graph.fileAttachment",
                "name": att.filename,
                "contentType": att.content_type or "application/octet-stream",
                "contentBytes": base64.b64encode(att.data).decode("ascii"),
            }
            for att in message.attachments
        ]

    return msg_obj


def build_sendmail_payload(
    message: RelayMessage,
    *,
    save_to_sent_items: bool = False,
) -> dict[str, Any]:
    """Build the complete JSON body for `POST /v1.0/users/{sender}/sendMail`."""
    return {
        "message": build_graph_message_object(message, include_attachments=True),
        "saveToSentItems": bool(save_to_sent_items),
    }


def _extract_graph_error(body: bytes, status: int) -> str:
    try:
        data = json.loads(body.decode("utf-8", errors="replace"))
        if isinstance(data, dict):
            if "error" in data and isinstance(data["error"], dict):
                code = data["error"].get("code", "")
                msg = data["error"].get("message", "")
                if code or msg:
                    return f"HTTP {status} ({code}): {msg}".strip()
            if "error_description" in data:
                return f"HTTP {status}: {data['error_description']}"
            if "error" in data:
                return f"HTTP {status}: {data['error']}"
    except Exception:
        pass
    return f"HTTP {status}"


def _format_upload_session_error(stage: str, resp: HttpResponse) -> str:
    """Format upload-session Graph errors with crisp, actionable admin remediation."""
    base = f"{stage}: {_extract_graph_error(resp.body, resp.status)}"
    if resp.status == 403:
        return f"{base}. {MAIL_READWRITE_403_HINT}"
    if resp.status == 413 or "ErrorMessageSizeExceeded" in base:
        return f"{base}. {EXCHANGE_MAX_SEND_SIZE_HINT}"
    return base


def _format_sendmail_error(resp: HttpResponse) -> str:
    base = f"Graph sendMail failed: {_extract_graph_error(resp.body, resp.status)}"
    if resp.status == 413 or "ErrorMessageSizeExceeded" in base:
        return f"{base}. {EXCHANGE_MAX_SEND_SIZE_HINT}"
    return base


def dispatch_expiry_webhook(
    webhook_url: str,
    evaluation: dict[str, Any],
    *,
    transport: Optional[HttpTransport] = None,
    timeout_seconds: float = 10.0,
) -> dict[str, Any]:
    """Send a zero-PII Entra client-secret expiration alert to an HTTPS webhook (Teams/Slack/PSA)."""
    url = (webhook_url or "").strip()
    if not url:
        return {"ok": False, "sent": False, "reason": "No alert_webhook_url configured."}
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        return {
            "ok": False,
            "sent": False,
            "reason": "alert_webhook_url must use https://.",
        }
    if not evaluation.get("warning"):
        return {"ok": True, "sent": False, "reason": "No expiring or expired secrets to alert on."}

    alerts = evaluation.get("alerts") or []
    summary_lines = [str(item.get("message", "")) for item in alerts if isinstance(item, dict)]
    text = (
        f"[VergeDocs Scan Relay] Entra client-secret expiry alert ({evaluation.get('status', 'warning')}): "
        + " | ".join(summary_lines)
    )
    payload = {
        "event": "entra_secret_expiry_warning",
        "source": "vergedocs-scan-relay",
        "status": evaluation.get("status", "warning"),
        "text": text,
        "alerts": [
            {
                "scope": item.get("scope", "default"),
                "status": item.get("status", "warning"),
                "expires_at": item.get("expires_at", ""),
                "days_remaining": item.get("days_remaining"),
                "message": item.get("message", ""),
            }
            for item in alerts
            if isinstance(item, dict)
        ],
    }
    sender_transport = transport or default_urllib_transport
    try:
        resp = sender_transport(
            "POST",
            url,
            {"Content-Type": "application/json", "Accept": "application/json"},
            json.dumps(payload).encode("utf-8"),
            timeout_seconds,
        )
    except Exception as exc:
        return {"ok": False, "sent": False, "reason": f"Webhook delivery error: {exc}"}

    if 200 <= resp.status < 300:
        return {"ok": True, "sent": True, "status_code": resp.status, "reason": "Alert webhook delivered."}
    return {
        "ok": False,
        "sent": False,
        "status_code": resp.status,
        "reason": f"Webhook returned HTTP {resp.status}.",
    }


def _parse_retry_after(headers: dict[str, str], default_delay: float) -> float:
    raw = headers.get("retry-after", "").strip()
    if raw:
        try:
            val = float(raw)
            if val >= 0:
                return min(val, 60.0)
        except ValueError:
            pass
    return default_delay


class GraphMailSender:
    """Thread-safe Microsoft 365 OAuth 2.0 + Microsoft Graph mail sender.

    Supports both single-tenant default credentials and MSP multi-tenant
    sender-domain routing (`GraphConfig.tenant_routes`) with isolated
    per-tenant OAuth 2.0 token caches.
    """

    def __init__(
        self,
        config: GraphConfig,
        *,
        transport: Optional[HttpTransport] = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._lock = threading.Lock()
        self._config = config
        self._transport: HttpTransport = transport or default_urllib_transport
        self._clock = clock
        self._sleep = sleep
        self._token_cache: dict[tuple[str, str], tuple[str, float]] = {}

    @property
    def config(self) -> GraphConfig:
        with self._lock:
            return self._config

    def update_config(self, config: GraphConfig) -> None:
        """Update credentials/settings live and invalidate all cached OAuth tokens."""
        with self._lock:
            self._config = config
            self._token_cache.clear()

    def invalidate_token(self, tenant_id: Optional[str] = None, client_id: Optional[str] = None) -> None:
        with self._lock:
            if tenant_id is None and client_id is None:
                self._token_cache.clear()
                return
            key = ((tenant_id or "").strip(), (client_id or "").strip())
            self._token_cache.pop(key, None)

    def resolve_tenant(self, mail_from: str) -> tuple[str, GraphConfig]:
        """Resolve effective tenant GraphConfig from sender domain (multi-tenant MSP routing).

        Returns `(matched_domain_or_"default", effective_graph_config)`.
        """
        cfg = self.config
        sender_domain = extract_email_domain(mail_from)
        if sender_domain and cfg.tenant_routes:
            matched: Optional[TenantRoute] = cfg.tenant_routes.get(sender_domain)
            if matched is None:
                for raw_key, candidate in cfg.tenant_routes.items():
                    if normalize_domain(raw_key) == sender_domain or candidate.sender_domain == sender_domain:
                        matched = candidate
                        break
            if matched is not None:
                scoped = GraphConfig(
                    tenant_id=matched.tenant_id.strip(),
                    client_id=matched.client_id.strip(),
                    client_secret=matched.client_secret.strip(),
                    default_sender=matched.default_sender.strip(),
                    force_default_sender=bool(matched.force_default_sender),
                    save_to_sent_items=(
                        cfg.save_to_sent_items
                        if matched.save_to_sent_items is None
                        else bool(matched.save_to_sent_items)
                    ),
                    timeout_seconds=cfg.timeout_seconds,
                    max_retries=cfg.max_retries,
                    base_backoff_seconds=cfg.base_backoff_seconds,
                    inline_attachment_limit_bytes=cfg.inline_attachment_limit_bytes,
                    upload_chunk_bytes=cfg.upload_chunk_bytes,
                    max_attachment_bytes=cfg.max_attachment_bytes,
                    secret_expires_at=matched.secret_expires_at,
                    secret_expiry_warn_days=cfg.secret_expiry_warn_days,
                    alert_webhook_url=cfg.alert_webhook_url,
                )
                return sender_domain, scoped
        return "default", cfg

    def resolve_sender(self, mail_from: str, *, tenant_config: Optional[GraphConfig] = None) -> str:
        """Determine which Microsoft 365 mailbox UPN to send as."""
        cfg = tenant_config or self.config
        if cfg.force_default_sender and cfg.default_sender.strip():
            return _clean_email(cfg.default_sender)
        candidate = _clean_email(mail_from)
        if candidate and "@" in candidate and "." in candidate.split("@", 1)[1]:
            return candidate
        if cfg.default_sender.strip():
            return _clean_email(cfg.default_sender)
        raise GraphSenderError(
            "No valid Microsoft 365 sender UPN available (configure default_sender or valid MAIL FROM)."
        )

    def _request_with_retry(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        body: Optional[bytes],
    ) -> HttpResponse:
        cfg = self.config
        max_attempts = max(1, int(cfg.max_retries) + 1)
        last_exc: Optional[Exception] = None

        for attempt in range(max_attempts):
            try:
                resp = self._transport(method, url, headers, body, cfg.timeout_seconds)
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_exc = exc
                if attempt + 1 >= max_attempts:
                    raise GraphSenderError(f"Network error contacting Microsoft 365: {exc}") from exc
                delay = cfg.base_backoff_seconds * (2**attempt)
                self._sleep(delay)
                continue

            if resp.status in RETRYABLE_STATUS_CODES and attempt + 1 < max_attempts:
                delay = _parse_retry_after(
                    resp.headers,
                    cfg.base_backoff_seconds * (2**attempt),
                )
                self._sleep(delay)
                continue

            return resp

        raise GraphSenderError(f"Request failed after retries: {last_exc}")

    def get_access_token(
        self,
        *,
        force_refresh: bool = False,
        tenant_config: Optional[GraphConfig] = None,
    ) -> str:
        """Acquire or return a cached OAuth 2.0 Client Credentials token for a tenant."""
        cfg = tenant_config or self.config
        cache_key = (cfg.tenant_id.strip(), cfg.client_id.strip())
        with self._lock:
            now = self._clock()
            cached = self._token_cache.get(cache_key)
            if (
                not force_refresh
                and cached is not None
                and now < (cached[1] - TOKEN_EXPIRY_SKEW_SECONDS)
            ):
                return cached[0]

        if not cfg.is_default_configured():
            raise GraphSenderError(
                "Microsoft 365 Entra credentials are incomplete (tenant_id, client_id, client_secret required)."
            )

        token_url = TOKEN_URL_TEMPLATE.format(
            tenant_id=urllib.parse.quote(cfg.tenant_id.strip(), safe="")
        )
        form_bytes = urllib.parse.urlencode(
            {
                "grant_type": "client_credentials",
                "client_id": cfg.client_id.strip(),
                "client_secret": cfg.client_secret.strip(),
                "scope": GRAPH_SCOPE,
            }
        ).encode("utf-8")

        resp = self._request_with_retry(
            "POST",
            token_url,
            {
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
            },
            form_bytes,
        )

        if resp.status != 200:
            raise GraphSenderError(
                f"OAuth 2.0 token request failed: {_extract_graph_error(resp.body, resp.status)}",
                status_code=resp.status,
            )

        try:
            payload = json.loads(resp.body.decode("utf-8"))
        except Exception as exc:
            raise GraphSenderError("OAuth 2.0 token response was not valid JSON.") from exc

        access_token = str(payload.get("access_token", "")).strip()
        if not access_token:
            raise GraphSenderError("OAuth 2.0 token response did not include access_token.")

        expires_in = float(payload.get("expires_in", 3600))
        with self._lock:
            self._token_cache[cache_key] = (access_token, self._clock() + max(expires_in, 60.0))
        return access_token

    def test_connection(self, *, sender_domain: str = "") -> dict[str, Any]:
        """Verify Entra ID OAuth 2.0 credentials without sending an email."""
        tenant_cfg: Optional[GraphConfig] = None
        scope = "default"
        if sender_domain.strip():
            norm = normalize_domain(sender_domain)
            matched_domain, resolved = self.resolve_tenant(f"probe@{norm}")
            if matched_domain != norm:
                return {
                    "ok": False,
                    "status_code": 0,
                    "message": f"No multi-tenant route configured for sender domain '{norm}'.",
                }
            tenant_cfg = resolved
            scope = norm
        try:
            self.get_access_token(force_refresh=True, tenant_config=tenant_cfg)
            return {
                "ok": True,
                "tenant_scope": scope,
                "message": (
                    f"Microsoft Entra ID OAuth 2.0 token acquired successfully ({scope})."
                    if scope != "default"
                    else "Microsoft Entra ID OAuth 2.0 token acquired successfully."
                ),
            }
        except GraphSenderError as exc:
            return {
                "ok": False,
                "tenant_scope": scope,
                "status_code": exc.status_code,
                "message": str(exc),
            }

    def _graph_json_request(
        self,
        method: str,
        path: str,
        payload: Optional[dict[str, Any]],
        *,
        tenant_config: Optional[GraphConfig] = None,
    ) -> HttpResponse:
        cfg = tenant_config or self.config
        url = f"{GRAPH_BASE_URL}{path}"
        body = json.dumps(payload).encode("utf-8") if payload is not None else b""

        for auth_attempt in range(2):
            token = self.get_access_token(
                force_refresh=(auth_attempt == 1),
                tenant_config=cfg,
            )
            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            }
            resp = self._request_with_retry(method, url, headers, body)
            if resp.status == 401 and auth_attempt == 0:
                self.invalidate_token(cfg.tenant_id, cfg.client_id)
                continue
            return resp
        return resp  # pragma: no cover

    def _send_via_upload_session(
        self,
        sender: str,
        message: RelayMessage,
        recipient_count: int,
        *,
        tenant_config: Optional[GraphConfig] = None,
        tenant_domain: str = "default",
    ) -> GraphSendResult:
        """Create draft message, stream non-empty attachments via Graph UploadSession, and send.

        Notes:
        - Microsoft Graph strictly requires RBAC-scoped `Mail.ReadWrite` alongside `Mail.Send`
          for draft creation (`POST /messages`) and `createUploadSession` (>3 MB scans up to 150 MB).
        - Zero-byte attachments are attached inline on the draft message because Microsoft Graph's
          `createUploadSession` requires `size >= 1` and cannot accept an empty `Content-Range`.
        - Microsoft Graph's draft `/messages/{id}/send` endpoint does not expose a `saveToSentItems`
          toggle (unlike `/sendMail`), so Exchange Online retains large upload-session messages in
          Sent Items regardless of `GraphConfig.save_to_sent_items`.
        """
        cfg = tenant_config or self.config
        sender_enc = urllib.parse.quote(sender, safe="")

        zero_byte_atts = [att for att in message.attachments if len(att.data) == 0]
        non_empty_atts = [att for att in message.attachments if len(att.data) > 0]

        draft_obj = build_graph_message_object(message, include_attachments=False)
        if zero_byte_atts:
            draft_obj["attachments"] = [
                {
                    "@odata.type": "#microsoft.graph.fileAttachment",
                    "name": att.filename,
                    "contentType": att.content_type or "application/octet-stream",
                    "contentBytes": "",
                }
                for att in zero_byte_atts
            ]
        create_resp = self._graph_json_request(
            "POST",
            f"/users/{sender_enc}/messages",
            draft_obj,
            tenant_config=cfg,
        )
        if create_resp.status not in (200, 201):
            raise GraphSenderError(
                _format_upload_session_error("Graph draft creation failed", create_resp),
                status_code=create_resp.status,
            )

        draft_data = json.loads(create_resp.body.decode("utf-8"))
        message_id = str(draft_data.get("id", "")).strip()
        if not message_id:
            raise GraphSenderError("Graph draft creation response missing message id.")

        msg_id_enc = urllib.parse.quote(message_id, safe="")
        chunk_size = max(320 * 1024, int(cfg.upload_chunk_bytes))

        for att in non_empty_atts:
            total_len = len(att.data)
            if total_len > cfg.max_attachment_bytes:
                raise GraphSenderError(
                    f"Attachment '{att.filename}' exceeds Graph maximum size ({cfg.max_attachment_bytes} bytes)."
                )
            session_payload = {
                "AttachmentItem": {
                    "attachmentType": "file",
                    "name": att.filename,
                    "size": total_len,
                    "contentType": att.content_type or "application/octet-stream",
                }
            }
            sess_resp = self._graph_json_request(
                "POST",
                f"/users/{sender_enc}/messages/{msg_id_enc}/attachments/createUploadSession",
                session_payload,
                tenant_config=cfg,
            )
            if sess_resp.status not in (200, 201):
                raise GraphSenderError(
                    _format_upload_session_error("Graph createUploadSession failed", sess_resp),
                    status_code=sess_resp.status,
                )
            sess_data = json.loads(sess_resp.body.decode("utf-8"))
            upload_url = str(sess_data.get("uploadUrl", "")).strip()
            if not upload_url:
                raise GraphSenderError("Graph createUploadSession response missing uploadUrl.")

            offset = 0
            while offset < total_len:
                end = min(offset + chunk_size, total_len)
                chunk = att.data[offset:end]
                put_headers = {
                    "Content-Type": "application/octet-stream",
                    "Content-Length": str(len(chunk)),
                    "Content-Range": f"bytes {offset}-{end - 1}/{total_len}",
                }
                put_resp = self._request_with_retry("PUT", upload_url, put_headers, chunk)
                if put_resp.status not in (200, 201, 202):
                    raise GraphSenderError(
                        _format_upload_session_error("Graph attachment chunk upload failed", put_resp),
                        status_code=put_resp.status,
                    )
                offset = end

        send_resp = self._graph_json_request(
            "POST",
            f"/users/{sender_enc}/messages/{msg_id_enc}/send",
            None,
            tenant_config=cfg,
        )
        if send_resp.status not in (200, 202, 204):
            raise GraphSenderError(
                _format_upload_session_error("Graph draft send failed", send_resp),
                status_code=send_resp.status,
            )

        return GraphSendResult(
            ok=True,
            status_code=send_resp.status,
            sender=sender,
            recipient_count=recipient_count,
            attachment_count=len(message.attachments),
            upload_mode="upload_session",
            message_id=message_id,
            tenant_domain=tenant_domain,
        )

    def send_mail(self, message: RelayMessage) -> GraphSendResult:
        """Relay a parsed scan message through Microsoft 365 Graph API."""
        recipients = _dedupe_emails(message.rcpt_to)
        if not recipients:
            raise GraphSenderError("Message has no valid recipients.")

        tenant_domain, cfg = self.resolve_tenant(message.mail_from)
        sender = self.resolve_sender(message.mail_from, tenant_config=cfg)
        total_attachment_bytes = sum(len(att.data) for att in message.attachments)

        if message.attachments and total_attachment_bytes > cfg.inline_attachment_limit_bytes:
            return self._send_via_upload_session(
                sender,
                message,
                len(recipients),
                tenant_config=cfg,
                tenant_domain=tenant_domain,
            )

        sender_enc = urllib.parse.quote(sender, safe="")
        payload = build_sendmail_payload(
            message,
            save_to_sent_items=cfg.save_to_sent_items,
        )
        resp = self._graph_json_request(
            "POST",
            f"/users/{sender_enc}/sendMail",
            payload,
            tenant_config=cfg,
        )
        if resp.status not in (200, 202, 204):
            raise GraphSenderError(
                _format_sendmail_error(resp),
                status_code=resp.status,
            )

        return GraphSendResult(
            ok=True,
            status_code=resp.status,
            sender=sender,
            recipient_count=len(recipients),
            attachment_count=len(message.attachments),
            upload_mode="inline",
            tenant_domain=tenant_domain,
        )
