"""VergeDocs Scan Relay — Zero-Dependency Asyncio Local SMTP Listener.

Accepts local LAN SMTP submissions from office copiers and MFPs (Ricoh,
Konica Minolta, Brother, HP, Xerox, Canon, Kyocera), enforces IP/CIDR allowlist
and optional local AUTH PLAIN/LOGIN, parses MIME email + PDF/TIFF scan
attachments strictly in memory (zero disk retention), and hands them off to
Microsoft Graph OAuth 2.0 delivery.

Copyright (c) 2026 VergeDocs. All rights reserved.
"""

from __future__ import annotations

import asyncio
import base64
import collections
import datetime as _dt
import email.policy
import email.utils
import hmac
import inspect
import ipaddress
import mimetypes
import re
import threading
import time
from dataclasses import dataclass, field
from email.parser import BytesParser
from typing import Any, Awaitable, Callable, Optional, Union

from graph_sender import GraphSenderError, GraphSendResult, RelayMessage, ScanAttachment
from license_gate import LicenseGate


_MAIL_FROM_RE = re.compile(r"^MAIL\s+FROM\s*:\s*(.*)$", re.IGNORECASE)
_RCPT_TO_RE = re.compile(r"^RCPT\s+TO\s*:\s*(.*)$", re.IGNORECASE)

_DEFAULT_EXT_MAP = {
    "application/pdf": ".pdf",
    "image/tiff": ".tiff",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/bmp": ".bmp",
    "image/gif": ".gif",
}


DEFAULT_MAX_MESSAGE_BYTES = 150 * 1024 * 1024  # 150 MB Graph UploadSession ceiling


@dataclass
class SmtpConfig:
    host: str = "127.0.0.1"
    port: int = 2525
    hostname: str = "vergedocs-scan-relay.local"
    allowed_ips: list[str] = field(default_factory=lambda: ["127.0.0.1", "::1"])
    auth_username: str = ""
    auth_password: str = ""
    max_message_bytes: int = DEFAULT_MAX_MESSAGE_BYTES
    command_timeout_seconds: float = 60.0

    @property
    def auth_required(self) -> bool:
        return bool(self.auth_username.strip() and self.auth_password)


class IpAllowlist:
    """Thread-safe IPv4/IPv6 + CIDR allowlist for office copiers and MFPs."""

    def __init__(self, entries: list[str]) -> None:
        self._lock = threading.Lock()
        self._raw_entries: list[str] = []
        self._networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
        self.set_entries(entries)

    @staticmethod
    def parse_entries(
        entries: list[str],
    ) -> tuple[list[str], list[ipaddress.IPv4Network | ipaddress.IPv6Network]]:
        cleaned: list[str] = []
        networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
        for item in entries:
            entry = (item or "").strip()
            if not entry:
                continue
            net = ipaddress.ip_network(entry, strict=False)
            cleaned.append(entry)
            networks.append(net)
        return cleaned, networks

    def set_entries(self, entries: list[str]) -> list[str]:
        cleaned, networks = self.parse_entries(entries)
        with self._lock:
            self._raw_entries = cleaned
            self._networks = networks
        return list(cleaned)

    def entries(self) -> list[str]:
        with self._lock:
            return list(self._raw_entries)

    def is_allowed(self, peer_ip: str) -> bool:
        try:
            addr = ipaddress.ip_address((peer_ip or "").strip())
            if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
                addr = addr.ipv4_mapped
        except ValueError:
            return False

        with self._lock:
            networks = list(self._networks)
        return any(addr in net for net in networks)


@dataclass(frozen=True)
class ZeroPiiEvent:
    """Strictly zero-PII delivery log entry (no emails, subjects, filenames, or scan data)."""

    timestamp_utc: str
    copier_ip: str
    status: str  # "delivered", "failed", "rejected_ip", "rejected_auth", "rejected_license", "rejected_size"
    attachment_count: int
    payload_kb: float
    detail: str


class RelayStats:
    """Thread-safe zero-PII operational telemetry for the local admin dashboard."""

    def __init__(self, max_events: int = 50) -> None:
        self._lock = threading.Lock()
        self._started_monotonic = time.monotonic()
        self._started_utc = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.total_accepted = 0
        self.total_delivered = 0
        self.total_failed = 0
        self.total_rejected_ip = 0
        self.total_rejected_auth = 0
        self.total_rejected_license = 0
        self.total_rejected_size = 0
        self.total_attachments = 0
        self.total_bytes_relayed = 0
        self.active_connections = 0
        self._events: collections.deque[ZeroPiiEvent] = collections.deque(maxlen=max_events)

    def connection_opened(self) -> None:
        with self._lock:
            self.active_connections += 1

    def connection_closed(self) -> None:
        with self._lock:
            self.active_connections = max(0, self.active_connections - 1)

    def _append_event(
        self,
        copier_ip: str,
        status: str,
        attachment_count: int,
        payload_bytes: int,
        detail: str,
    ) -> None:
        ts = _dt.datetime.now(_dt.timezone.utc).strftime("%H:%M:%S UTC")
        self._events.appendleft(
            ZeroPiiEvent(
                timestamp_utc=ts,
                copier_ip=copier_ip or "unknown",
                status=status,
                attachment_count=attachment_count,
                payload_kb=round(payload_bytes / 1024.0, 1),
                detail=detail[:160],
            )
        )

    def record_rejected_ip(self, copier_ip: str) -> None:
        with self._lock:
            self.total_rejected_ip += 1
            self._append_event(copier_ip, "rejected_ip", 0, 0, "Client IP not in allowlist")

    def record_rejected_auth(self, copier_ip: str) -> None:
        with self._lock:
            self.total_rejected_auth += 1
            self._append_event(copier_ip, "rejected_auth", 0, 0, "SMTP AUTH failed")

    def record_rejected_size(self, copier_ip: str, payload_bytes: int) -> None:
        with self._lock:
            self.total_rejected_size += 1
            self._append_event(
                copier_ip,
                "rejected_size",
                0,
                payload_bytes,
                "Message exceeded configured max_message_bytes",
            )

    def record_rejected_license(self, copier_ip: str, detail: str) -> None:
        with self._lock:
            self.total_rejected_license += 1
            self._append_event(copier_ip, "rejected_license", 0, 0, detail)

    def record_delivered(
        self,
        copier_ip: str,
        attachment_count: int,
        payload_bytes: int,
        upload_mode: str = "inline",
    ) -> None:
        with self._lock:
            self.total_accepted += 1
            self.total_delivered += 1
            self.total_attachments += attachment_count
            self.total_bytes_relayed += payload_bytes
            self._append_event(
                copier_ip,
                "delivered",
                attachment_count,
                payload_bytes,
                f"Relayed via Microsoft Graph ({upload_mode})",
            )

    def record_failed(
        self,
        copier_ip: str,
        attachment_count: int,
        payload_bytes: int,
        error_code: str,
    ) -> None:
        with self._lock:
            self.total_accepted += 1
            self.total_failed += 1
            self._append_event(copier_ip, "failed", attachment_count, payload_bytes, error_code)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            uptime_seconds = int(max(0.0, time.monotonic() - self._started_monotonic))
            return {
                "started_utc": self._started_utc,
                "uptime_seconds": uptime_seconds,
                "active_connections": self.active_connections,
                "total_accepted": self.total_accepted,
                "total_delivered": self.total_delivered,
                "total_failed": self.total_failed,
                "total_rejected_ip": self.total_rejected_ip,
                "total_rejected_auth": self.total_rejected_auth,
                "total_rejected_license": self.total_rejected_license,
                "total_rejected_size": self.total_rejected_size,
                "total_attachments": self.total_attachments,
                "total_bytes_relayed": self.total_bytes_relayed,
                "recent_events": [
                    {
                        "timestamp_utc": ev.timestamp_utc,
                        "copier_ip": ev.copier_ip,
                        "status": ev.status,
                        "attachment_count": ev.attachment_count,
                        "payload_kb": ev.payload_kb,
                        "detail": ev.detail,
                    }
                    for ev in self._events
                ],
            }


def _extract_smtp_address(arg: str) -> str:
    """Parse `<user@example.com> SIZE=1234` or `user@example.com` from MAIL/RCPT."""
    raw = (arg or "").strip()
    if raw.startswith("<"):
        close_idx = raw.find(">")
        if close_idx != -1:
            return raw[1:close_idx].strip()
    token = raw.split()[0] if raw else ""
    return token.strip("<>").strip()


def _safe_filename(name: Optional[str], content_type: str, index: int) -> str:
    if name:
        cleaned = re.sub(r'[\\/:*?"<>|\r\n]+', "_", name.strip()).strip(".")
        if cleaned:
            return cleaned
    ext = _DEFAULT_EXT_MAP.get(content_type.lower())
    if not ext:
        ext = mimetypes.guess_extension(content_type.lower()) or ".bin"
    return f"scan-{index}{ext}"


def parse_mime_message(
    raw_bytes: bytes,
    mail_from: str,
    rcpt_to: list[str],
) -> RelayMessage:
    """Parse raw RFC 5322 / MIME scan message strictly in memory (zero disk I/O)."""
    msg = BytesParser(policy=email.policy.default).parsebytes(raw_bytes)
    subject = str(msg.get("Subject", "") or "").strip() or "Scanned Document"

    cc_addrs = [
        addr for _, addr in email.utils.getaddresses(msg.get_all("Cc", [])) if addr
    ]
    reply_to_addrs = [
        addr for _, addr in email.utils.getaddresses(msg.get_all("Reply-To", [])) if addr
    ]

    text_parts: list[str] = []
    html_parts: list[str] = []
    attachments: list[ScanAttachment] = []
    attachment_idx = 0

    for part in msg.walk():
        if part.is_multipart():
            continue

        content_type = (part.get_content_type() or "application/octet-stream").lower()
        disposition = (part.get_content_disposition() or "").lower()
        filename = part.get_filename()

        is_attachment = (
            disposition == "attachment"
            or bool(filename)
            or content_type not in ("text/plain", "text/html")
        )

        if is_attachment:
            payload = part.get_payload(decode=True)
            if payload is None:
                raw_payload = part.get_payload()
                if isinstance(raw_payload, str):
                    payload = raw_payload.encode("utf-8", errors="replace")
                elif isinstance(raw_payload, bytes):
                    payload = raw_payload
                else:
                    payload = b""
            attachment_idx += 1
            attachments.append(
                ScanAttachment(
                    filename=_safe_filename(filename, content_type, attachment_idx),
                    content_type=content_type,
                    data=payload,
                )
            )
            continue

        charset = part.get_content_charset() or "utf-8"
        raw_payload = part.get_payload(decode=True)
        if raw_payload is None:
            content_str = str(part.get_payload() or "")
        else:
            content_str = raw_payload.decode(charset, errors="replace")

        if content_type == "text/html":
            html_parts.append(content_str)
        else:
            text_parts.append(content_str)

    return RelayMessage(
        mail_from=mail_from,
        rcpt_to=list(rcpt_to),
        subject=subject,
        body_text="\n".join(p for p in text_parts if p).strip(),
        body_html="\n".join(p for p in html_parts if p).strip(),
        cc=cc_addrs,
        reply_to=reply_to_addrs,
        attachments=attachments,
    )


MessageHandler = Callable[
    [RelayMessage, str],
    Union[GraphSendResult, Awaitable[GraphSendResult]],
]


class SmtpRelayServer:
    """Asyncio local SMTP server tailored for office copiers & scanners."""

    def __init__(
        self,
        config: SmtpConfig,
        on_message: MessageHandler,
        *,
        license_gate: Optional[LicenseGate] = None,
        stats: Optional[RelayStats] = None,
        dlq: Any = None,
    ) -> None:
        self._lock = threading.Lock()
        self._config = config
        self._on_message = on_message
        self.license_gate = license_gate or LicenseGate()
        self.stats = stats or RelayStats()
        self.dlq = dlq
        self.allowlist = IpAllowlist(config.allowed_ips)
        self._server: Optional[asyncio.AbstractServer] = None
        self._bound_port: int = config.port

    @property
    def config(self) -> SmtpConfig:
        with self._lock:
            return self._config

    @property
    def bound_port(self) -> int:
        return self._bound_port

    def update_allowlist_and_auth(
        self,
        allowed_ips: list[str],
        auth_username: Optional[str] = None,
        auth_password: Optional[str] = None,
        max_message_bytes: Optional[int] = None,
    ) -> list[str]:
        cleaned = self.allowlist.set_entries(allowed_ips)
        if max_message_bytes is not None:
            if isinstance(max_message_bytes, bool) or not isinstance(max_message_bytes, int) or max_message_bytes < 1024:
                raise ValueError("max_message_bytes must be an integer >= 1024 bytes.")
        with self._lock:
            self._config.allowed_ips = cleaned
            if auth_username is not None:
                self._config.auth_username = auth_username.strip()
            if auth_password is not None:
                self._config.auth_password = auth_password
            if max_message_bytes is not None:
                self._config.max_message_bytes = max_message_bytes
        return cleaned

    def _verify_auth_credentials(self, username: str, password: str) -> bool:
        cfg = self.config
        if not cfg.auth_required:
            return True
        user_ok = hmac.compare_digest(username.encode("utf-8"), cfg.auth_username.encode("utf-8"))
        pass_ok = hmac.compare_digest(password.encode("utf-8"), cfg.auth_password.encode("utf-8"))
        return user_ok and pass_ok

    async def start(self) -> None:
        cfg = self.config
        self._server = await asyncio.start_server(
            self._handle_client,
            host=cfg.host,
            port=cfg.port,
        )
        sockets = self._server.sockets or []
        if sockets:
            self._bound_port = int(sockets[0].getsockname()[1])

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    async def serve_forever(self) -> None:
        if self._server is None:
            await self.start()
        assert self._server is not None
        async with self._server:
            await self._server.serve_forever()

    @staticmethod
    async def _send_line(writer: asyncio.StreamWriter, line: str) -> None:
        writer.write((line + "\r\n").encode("ascii", errors="replace"))
        await writer.drain()

    async def _read_line(self, reader: asyncio.StreamReader, timeout: float) -> Optional[bytes]:
        try:
            data = await asyncio.wait_for(reader.readline(), timeout=timeout)
        except asyncio.TimeoutError:
            return None
        if not data:
            return None
        return data

    async def _handle_auth(
        self,
        arg: str,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        peer_ip: str,
        timeout: float,
    ) -> bool:
        parts = arg.strip().split(None, 1)
        if not parts:
            await self._send_line(writer, "501 5.5.4 AUTH mechanism required")
            return False

        mechanism = parts[0].upper()
        initial = parts[1].strip() if len(parts) > 1 else ""

        if mechanism == "PLAIN":
            if not initial:
                await self._send_line(writer, "334 ")
                resp_raw = await self._read_line(reader, timeout)
                if resp_raw is None:
                    return False
                initial = resp_raw.decode("ascii", errors="replace").strip()
            try:
                decoded = base64.b64decode(initial)
                fields = decoded.split(b"\x00")
                if len(fields) != 3:
                    raise ValueError("Expected authzid\\0authcid\\0passwd")
                username = fields[1].decode("utf-8")
                password = fields[2].decode("utf-8")
            except Exception:
                self.stats.record_rejected_auth(peer_ip)
                await self._send_line(writer, "501 5.5.2 Invalid AUTH PLAIN payload")
                return False

            if self._verify_auth_credentials(username, password):
                await self._send_line(writer, "235 2.7.0 Authentication successful")
                return True
            self.stats.record_rejected_auth(peer_ip)
            await self._send_line(writer, "535 5.7.8 Authentication credentials invalid")
            return False

        if mechanism == "LOGIN":
            if initial:
                user_b64 = initial
            else:
                await self._send_line(writer, "334 VXNlcm5hbWU6")
                user_raw = await self._read_line(reader, timeout)
                if user_raw is None:
                    return False
                user_b64 = user_raw.decode("ascii", errors="replace").strip()

            await self._send_line(writer, "334 UGFzc3dvcmQ6")
            pass_raw = await self._read_line(reader, timeout)
            if pass_raw is None:
                return False
            pass_b64 = pass_raw.decode("ascii", errors="replace").strip()

            try:
                username = base64.b64decode(user_b64).decode("utf-8")
                password = base64.b64decode(pass_b64).decode("utf-8")
            except Exception:
                self.stats.record_rejected_auth(peer_ip)
                await self._send_line(writer, "501 5.5.2 Invalid AUTH LOGIN base64")
                return False

            if self._verify_auth_credentials(username, password):
                await self._send_line(writer, "235 2.7.0 Authentication successful")
                return True
            self.stats.record_rejected_auth(peer_ip)
            await self._send_line(writer, "535 5.7.8 Authentication credentials invalid")
            return False

        await self._send_line(writer, "504 5.5.4 Unrecognized authentication mechanism")
        return False

    async def _read_data_payload(
        self,
        reader: asyncio.StreamReader,
        max_bytes: int,
        timeout: float,
    ) -> tuple[Optional[bytes], bool, int]:
        """Read dot-terminated SMTP DATA stream purely in memory.

        Returns `(raw_bytes_or_None, exceeded_limit, total_bytes_seen)`.
        """
        buf = bytearray()
        exceeded = False
        total_seen = 0

        while True:
            line = await self._read_line(reader, timeout)
            if line is None:
                return None, False, total_seen
            if line in (b".\r\n", b".\n"):
                break
            # RFC 5321 section 4.5.2 dot-unstuffing
            if line.startswith(b".."):
                line = line[1:]
            total_seen += len(line)
            if not exceeded:
                if total_seen > max_bytes:
                    exceeded = True
                    buf.clear()
                else:
                    buf.extend(line)

        if exceeded:
            return None, True, total_seen
        return bytes(buf), False, total_seen

    async def _dispatch_message(
        self,
        raw_bytes: bytes,
        mail_from: str,
        rcpt_to: list[str],
        peer_ip: str,
    ) -> tuple[int, str]:
        """Validate license gate, parse MIME in memory, and relay via Graph."""
        license_check = self.license_gate.check_and_record_scan(peer_ip)
        if not license_check.allowed:
            self.stats.record_rejected_license(peer_ip, license_check.reason)
            return 550, f"550 5.7.1 {license_check.reason}"

        parsed = parse_mime_message(raw_bytes, mail_from, rcpt_to)
        payload_size = len(raw_bytes)
        att_count = len(parsed.attachments)

        try:
            maybe_result = self._on_message(parsed, peer_ip)
            if inspect.isawaitable(maybe_result):
                result = await maybe_result
            else:
                result = maybe_result
        except GraphSenderError as exc:
            status = exc.status_code
            if status == 403 and "Mail.ReadWrite" in str(exc):
                short_code = "Graph 403 (Grant RBAC Mail.ReadWrite for >3 MB scans)"
            else:
                short_code = f"Graph error (HTTP {status})" if status else "Graph relay error"
            self.stats.record_failed(peer_ip, att_count, payload_size, short_code)
            if self.dlq is not None:
                self.dlq.enqueue(parsed, peer_ip, str(exc), payload_bytes=payload_size)
            if status in (0, 429, 500, 502, 503, 504):
                return 451, f"451 4.4.1 Temporary Microsoft 365 relay error: {exc}"
            return 554, f"554 5.7.0 Microsoft 365 relay failed: {exc}"
        except Exception as exc:
            self.stats.record_failed(peer_ip, att_count, payload_size, "Internal relay error")
            if self.dlq is not None:
                self.dlq.enqueue(parsed, peer_ip, f"Internal relay error: {exc}", payload_bytes=payload_size)
            return 451, f"451 4.3.0 Internal relay failure: {exc}"

        if not result.ok:
            err_detail = f"Graph rejected (HTTP {result.status_code})"
            self.stats.record_failed(
                peer_ip,
                att_count,
                payload_size,
                err_detail,
            )
            if self.dlq is not None:
                self.dlq.enqueue(parsed, peer_ip, result.error or err_detail, payload_bytes=payload_size)
            return 554, f"554 5.7.0 {result.error or 'Graph delivery failed'}"

        self.stats.record_delivered(
            peer_ip,
            att_count,
            payload_size,
            upload_mode=result.upload_mode,
        )
        return 250, "250 2.0.0 OK Scan relayed via VergeDocs Scan Relay"

    async def _handle_client(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        peer = writer.get_extra_info("peername")
        peer_ip = str(peer[0]) if isinstance(peer, tuple) and peer else "unknown"
        self.stats.connection_opened()

        try:
            cfg = self.config
            if not self.allowlist.is_allowed(peer_ip):
                self.stats.record_rejected_ip(peer_ip)
                await self._send_line(writer, "550 5.7.1 Client IP not authorized")
                return

            await self._send_line(writer, f"220 {cfg.hostname} VergeDocs Scan Relay Ready")

            helo_seen = False
            authenticated = not cfg.auth_required
            mail_from: Optional[str] = None
            rcpt_to: list[str] = []

            while True:
                cfg = self.config
                raw_line = await self._read_line(reader, cfg.command_timeout_seconds)
                if raw_line is None:
                    break

                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line:
                    await self._send_line(writer, "500 5.5.2 Empty command")
                    continue

                verb = line.split(None, 1)[0].upper()
                arg = line.split(None, 1)[1] if " " in line else ""

                if verb == "EHLO":
                    helo_seen = True
                    mail_from = None
                    rcpt_to = []
                    extensions = [
                        f"250-{cfg.hostname}",
                        f"250-SIZE {cfg.max_message_bytes}",
                        "250-8BITMIME",
                        "250-SMTPUTF8",
                    ]
                    if cfg.auth_required:
                        extensions.append("250-AUTH PLAIN LOGIN")
                    # Last EHLO line uses space instead of hyphen
                    extensions[-1] = extensions[-1].replace("250-", "250 ", 1)
                    for ext_line in extensions:
                        await self._send_line(writer, ext_line)

                elif verb == "HELO":
                    helo_seen = True
                    mail_from = None
                    rcpt_to = []
                    await self._send_line(writer, f"250 {cfg.hostname}")

                elif verb == "AUTH":
                    if not helo_seen:
                        await self._send_line(writer, "503 5.5.1 Send EHLO first")
                        continue
                    ok = await self._handle_auth(
                        arg,
                        reader,
                        writer,
                        peer_ip,
                        cfg.command_timeout_seconds,
                    )
                    if ok:
                        authenticated = True

                elif verb == "MAIL":
                    if cfg.auth_required and not authenticated:
                        await self._send_line(writer, "530 5.7.0 Authentication required")
                        continue
                    match = _MAIL_FROM_RE.match(line)
                    if not match:
                        await self._send_line(writer, "501 5.5.4 Syntax: MAIL FROM:<address>")
                        continue
                    mail_from = _extract_smtp_address(match.group(1))
                    rcpt_to = []
                    await self._send_line(writer, "250 2.1.0 OK")

                elif verb == "RCPT":
                    if mail_from is None:
                        await self._send_line(writer, "503 5.5.1 Need MAIL command")
                        continue
                    match = _RCPT_TO_RE.match(line)
                    if not match:
                        await self._send_line(writer, "501 5.5.4 Syntax: RCPT TO:<address>")
                        continue
                    addr = _extract_smtp_address(match.group(1))
                    if not addr or "@" not in addr:
                        await self._send_line(writer, "501 5.1.3 Invalid recipient address")
                        continue
                    rcpt_to.append(addr)
                    await self._send_line(writer, "250 2.1.5 OK")

                elif verb == "DATA":
                    if mail_from is None or not rcpt_to:
                        await self._send_line(writer, "503 5.5.1 Need MAIL and RCPT commands")
                        continue
                    await self._send_line(writer, "354 End data with <CR><LF>.<CR><LF>")
                    raw_msg, exceeded, total_seen = await self._read_data_payload(
                        reader,
                        cfg.max_message_bytes,
                        cfg.command_timeout_seconds,
                    )
                    if exceeded:
                        self.stats.record_rejected_size(peer_ip, total_seen)
                        await self._send_line(
                            writer,
                            "552 5.3.4 Message size exceeds fixed maximum message size",
                        )
                    elif raw_msg is None:
                        break
                    else:
                        _, reply_line = await self._dispatch_message(
                            raw_msg,
                            mail_from,
                            rcpt_to,
                            peer_ip,
                        )
                        await self._send_line(writer, reply_line)

                    mail_from = None
                    rcpt_to = []

                elif verb == "RSET":
                    mail_from = None
                    rcpt_to = []
                    await self._send_line(writer, "250 2.0.0 OK")

                elif verb == "NOOP":
                    await self._send_line(writer, "250 2.0.0 OK")

                elif verb == "VRFY":
                    await self._send_line(writer, "252 2.5.2 Cannot VRFY user, will accept message")

                elif verb == "QUIT":
                    await self._send_line(writer, f"221 2.0.0 {cfg.hostname} closing connection")
                    break

                else:
                    await self._send_line(writer, "502 5.5.1 Command not implemented")

        except (ConnectionResetError, BrokenPipeError):
            pass
        finally:
            self.stats.connection_closed()
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass
