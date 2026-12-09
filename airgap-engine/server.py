#!/usr/bin/env python3
"""VergeDocs Airgap — Zero-Egress Self-Hosted HTTP Extraction Server.

Built on Python's stdlib ThreadingHTTPServer for minimal attack surface,
zero external web framework bloat, and 100% offline air-gapped operation.

Endpoints:
    GET  /v1/health   — Health, airgap posture, license status, format count
    GET  /v1/formats  — Supported native & adapter format catalog
    POST /v1/extract  — Deterministic RAG-ready document extraction

Security guarantees:
    - Zero outbound network calls
    - Zero retention (in-memory processing; ephemeral adapter sandboxes wiped)
    - Zero filename / payload logging

Copyright (c) 2026 VergeDocs — https://vergedocs.com
"""

from __future__ import annotations

import json
import os
import re
import signal
import sys
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from extractors import (
    ADAPTER_FORMATS,
    NATIVE_FORMATS,
    ExtractionError,
    extract_document,
    list_supported_formats,
)
from license_manager import (
    DEFAULT_LICENSED_MAX_BYTES,
    LicenseError,
    LicenseManager,
)

PRODUCT_NAME = "VergeDocs Airgap"
PRODUCT_VERSION = "1.0.0"
VENDOR_NAME = "VergeDocs"
SUPPORT_EMAIL = "support@vergedocs.com"


# ---------------------------------------------------------------------------
# Binary-Safe Multipart Form Parser (Python 3.11+ / 3.12 / 3.13 compatible)
# ---------------------------------------------------------------------------


def parse_multipart_form(content_type: str, body: bytes) -> tuple[bytes | None, str | None, dict[str, str]]:
    """Parse multipart/form-data safely preserving arbitrary binary file bytes.

    Returns (file_bytes, filename, form_fields).
    """
    m = re.search(r'boundary=(?:"([^"]+)"|([^\s;]+))', content_type, re.IGNORECASE)
    if not m:
        raise ExtractionError("bad_multipart", "Missing multipart boundary in Content-Type header.", status_code=400)

    boundary_str = m.group(1) or m.group(2)
    delimiter = b"--" + boundary_str.encode("latin-1")

    parts = body.split(delimiter)
    file_bytes: bytes | None = None
    filename: str | None = None
    fields: dict[str, str] = {}

    for part in parts[1:]:
        if part.startswith(b"--"):
            break  # Closing boundary --
        if part.startswith(b"\r\n"):
            part = part[2:]
        elif part.startswith(b"\n"):
            part = part[1:]

        # Trim trailing CRLF/LF belonging to the next boundary line
        if part.endswith(b"\r\n"):
            part = part[:-2]
        elif part.endswith(b"\n"):
            part = part[:-1]

        header_end = part.find(b"\r\n\r\n")
        sep_len = 4
        if header_end == -1:
            header_end = part.find(b"\n\n")
            sep_len = 2
        if header_end == -1:
            continue

        raw_headers = part[:header_end].decode("latin-1", errors="replace")
        payload = part[header_end + sep_len :]

        disp_line = ""
        for hline in raw_headers.splitlines():
            if hline.lower().startswith("content-disposition:"):
                disp_line = hline.split(":", 1)[1].strip()
                break
        if not disp_line:
            continue

        name_m = re.search(r'\bname="([^"]*)"', disp_line, re.IGNORECASE)
        field_name = name_m.group(1) if name_m else ""

        fname_m = re.search(r'\bfilename="([^"]*)"', disp_line, re.IGNORECASE)
        fname_ext_m = re.search(r"\bfilename\*=UTF-8''([^\s;]+)", disp_line, re.IGNORECASE)
        part_filename: str | None = None
        if fname_ext_m:
            part_filename = unquote(fname_ext_m.group(1))
        elif fname_m:
            part_filename = fname_m.group(1)

        if part_filename is not None or field_name == "file":
            if file_bytes is None:
                file_bytes = payload
                filename = part_filename
        elif field_name:
            fields[field_name] = payload.decode("utf-8", errors="replace").strip()

    return file_bytes, filename, fields


def _parse_bool(val: str | None, default: bool = False) -> bool:
    if val is None or not val.strip():
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


# ---------------------------------------------------------------------------
# HTTP Server Implementation
# ---------------------------------------------------------------------------


class VergeDocsAirgapServer(ThreadingHTTPServer):
    """Multi-threaded HTTP server carrying offline license & concurrency state."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        *,
        license_manager: LicenseManager | None = None,
        max_bytes: int | None = None,
        quiet_logs: bool = False,
    ) -> None:
        self.license_manager = license_manager or LicenseManager()
        self.max_bytes = (
            max_bytes
            if max_bytes is not None
            else int(os.environ.get("VERGEDOCS_MAX_BYTES", str(DEFAULT_LICENSED_MAX_BYTES)))
        )
        self.quiet_logs = quiet_logs
        self._concurrency_lock = threading.Lock()
        self._worker_semaphores: dict[int, threading.Semaphore] = {}
        super().__init__(server_address, VergeDocsRequestHandler)

    def get_worker_semaphore(self, max_cores: int) -> threading.Semaphore:
        cap = max(1, min(os.cpu_count() or 1, max_cores))
        with self._concurrency_lock:
            sem = self._worker_semaphores.get(cap)
            if sem is None:
                sem = threading.Semaphore(cap)
                self._worker_semaphores[cap] = sem
            return sem


class VergeDocsRequestHandler(BaseHTTPRequestHandler):
    """Zero-retention, zero-filename-logging HTTP API request handler."""

    server: VergeDocsAirgapServer
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Suppress default stdlib logging (which logs raw paths/query strings/IPs).
        return

    def _audit_log(self, method: str, clean_path: str, status: int, elapsed_ms: float) -> None:
        if self.server.quiet_logs:
            return
        # Strictly zero filenames, zero query params, zero payload metadata.
        sys.stderr.write(
            f"[vergedocs-airgap] method={method} path={clean_path} status={status} elapsed_ms={elapsed_ms:.2f}\n"
        )
        sys.stderr.flush()

    def _send_json(
        self,
        status: int,
        payload: dict[str, Any],
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-VergeDocs-Airgap", "true")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _send_error_json(
        self,
        status: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        err: dict[str, Any] = {"code": code, "message": message}
        if details:
            err["details"] = details
        self._send_json(status, {"status": "error", "error": err}, extra_headers=extra_headers)

    def do_GET(self) -> None:  # noqa: N802
        t0 = time.perf_counter()
        parsed = urlparse(self.path)
        clean_path = parsed.path.rstrip("/") or "/"

        if clean_path == "/v1/health":
            lic_status = self.server.license_manager.health_status()
            payload = {
                "status": "ok",
                "product": PRODUCT_NAME,
                "version": PRODUCT_VERSION,
                "vendor": VENDOR_NAME,
                "support": SUPPORT_EMAIL,
                "airgap": True,
                "outbound_egress": "disabled",
                "zero_retention": True,
                "license": lic_status,
                "formats_count": len(NATIVE_FORMATS) + len(ADAPTER_FORMATS),
                "available_formats_count": len(NATIVE_FORMATS) + len(ADAPTER_FORMATS),
                "native_formats_count": len(NATIVE_FORMATS),
                "adapter_formats_count": len(ADAPTER_FORMATS),
            }
            self._send_json(HTTPStatus.OK, payload)
            self._audit_log("GET", clean_path, HTTPStatus.OK, (time.perf_counter() - t0) * 1000.0)
            return

        if clean_path == "/v1/formats":
            catalog = list_supported_formats()
            payload = {
                "status": "ok",
                "product": PRODUCT_NAME,
                "vendor": VENDOR_NAME,
                "formats_count": len(catalog),
                "formats": catalog,
            }
            self._send_json(HTTPStatus.OK, payload)
            self._audit_log("GET", clean_path, HTTPStatus.OK, (time.perf_counter() - t0) * 1000.0)
            return

        self._send_error_json(HTTPStatus.NOT_FOUND, "not_found", "Unknown endpoint.")
        self._audit_log("GET", clean_path, HTTPStatus.NOT_FOUND, (time.perf_counter() - t0) * 1000.0)

    def do_POST(self) -> None:  # noqa: N802
        t0 = time.perf_counter()
        parsed = urlparse(self.path)
        clean_path = parsed.path.rstrip("/") or "/"

        if clean_path != "/v1/extract":
            self._send_error_json(HTTPStatus.NOT_FOUND, "not_found", "Unknown endpoint.")
            self._audit_log("POST", clean_path, HTTPStatus.NOT_FOUND, (time.perf_counter() - t0) * 1000.0)
            return

        # 1. Offline license / eval authorization
        try:
            claims, retry_after = self.server.license_manager.authorize_request()
        except LicenseError as exc:
            self._send_error_json(HTTPStatus.FORBIDDEN, exc.code, exc.message)
            self._audit_log("POST", clean_path, HTTPStatus.FORBIDDEN, (time.perf_counter() - t0) * 1000.0)
            return

        if retry_after > 0:
            self._send_error_json(
                HTTPStatus.TOO_MANY_REQUESTS,
                "eval_rate_limited",
                "Local evaluation rate limit exceeded. Activate an offline Ed25519 license for unlimited air-gapped throughput.",
                details={"rate_limit_rpm": claims.rate_limit_rpm, "retry_after_seconds": retry_after},
                extra_headers={"Retry-After": str(retry_after)},
            )
            self._audit_log("POST", clean_path, HTTPStatus.TOO_MANY_REQUESTS, (time.perf_counter() - t0) * 1000.0)
            return

        # 2. Enforce content length limits
        max_allowed = min(self.server.max_bytes, claims.max_file_bytes)
        raw_len = self.headers.get("Content-Length")
        if raw_len is None:
            self._send_error_json(HTTPStatus.LENGTH_REQUIRED, "length_required", "Content-Length header is required.")
            self._audit_log("POST", clean_path, HTTPStatus.LENGTH_REQUIRED, (time.perf_counter() - t0) * 1000.0)
            return
        try:
            content_length = int(raw_len)
        except ValueError:
            self._send_error_json(HTTPStatus.BAD_REQUEST, "invalid_content_length", "Invalid Content-Length header.")
            self._audit_log("POST", clean_path, HTTPStatus.BAD_REQUEST, (time.perf_counter() - t0) * 1000.0)
            return

        if content_length <= 0:
            self._send_error_json(HTTPStatus.BAD_REQUEST, "empty_payload", "Request body is empty.")
            self._audit_log("POST", clean_path, HTTPStatus.BAD_REQUEST, (time.perf_counter() - t0) * 1000.0)
            return
        if content_length > max_allowed:
            self._send_error_json(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                "payload_too_large",
                f"Payload exceeds maximum allowed size of {max_allowed} bytes.",
                details={"max_bytes": max_allowed},
            )
            self._audit_log(
                "POST", clean_path, HTTPStatus.REQUEST_ENTITY_TOO_LARGE, (time.perf_counter() - t0) * 1000.0
            )
            return

        body = self.rfile.read(content_length)
        query = parse_qs(parsed.query, keep_blank_values=False)

        content_type = self.headers.get("Content-Type", "")
        filename: str | None = self.headers.get("X-Filename") or (query.get("filename", [None])[0])
        format_hint: str | None = self.headers.get("X-Format") or (query.get("format", [None])[0])
        unmask_tin = _parse_bool(self.headers.get("X-Unmask-Tin") or query.get("unmask_tin", [None])[0], False)
        chunk_size_str = self.headers.get("X-Chunk-Size") or query.get("chunk_size", [None])[0]

        file_bytes: bytes | None = body
        try:
            if content_type.lower().startswith("multipart/form-data"):
                file_bytes, mp_filename, fields = parse_multipart_form(content_type, body)
                if mp_filename:
                    filename = mp_filename
                if "format" in fields and not format_hint:
                    format_hint = fields["format"]
                if "unmask_tin" in fields:
                    unmask_tin = _parse_bool(fields["unmask_tin"], unmask_tin)
                if "chunk_size" in fields:
                    chunk_size_str = fields["chunk_size"]

            if not file_bytes:
                raise ExtractionError("missing_file", "No file data found in request.", status_code=400)

            chunk_size = 1500
            if chunk_size_str:
                try:
                    chunk_size = max(200, min(32000, int(chunk_size_str)))
                except ValueError as exc:
                    raise ExtractionError("invalid_chunk_size", "chunk_size must be an integer.", status_code=400) from exc

            # 3. Execute deterministic extraction under licensed core concurrency cap
            sem = self.server.get_worker_semaphore(claims.max_cores)
            with sem:
                result = extract_document(
                    file_bytes,
                    filename=filename,
                    format_hint=format_hint,
                    chunk_size=chunk_size,
                    unmask_tin=unmask_tin,
                    watermark=claims.watermarked,
                )

            response_payload = {
                "status": "ok",
                "mode": claims.mode,
                **result,
            }
            self._send_json(HTTPStatus.OK, response_payload)
            self._audit_log("POST", clean_path, HTTPStatus.OK, (time.perf_counter() - t0) * 1000.0)
        except ExtractionError as exc:
            self._send_error_json(exc.status_code, exc.code, exc.message, details=exc.details)
            self._audit_log("POST", clean_path, exc.status_code, (time.perf_counter() - t0) * 1000.0)
        except Exception:
            self._send_error_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                "internal_error",
                "Unexpected extraction error.",
            )
            self._audit_log(
                "POST", clean_path, HTTPStatus.INTERNAL_SERVER_ERROR, (time.perf_counter() - t0) * 1000.0
            )


def create_server(
    host: str = "0.0.0.0",
    port: int = 8080,
    *,
    license_manager: LicenseManager | None = None,
    max_bytes: int | None = None,
    quiet_logs: bool = False,
) -> VergeDocsAirgapServer:
    """Create a configured VergeDocsAirgapServer instance."""
    return VergeDocsAirgapServer(
        (host, port),
        license_manager=license_manager,
        max_bytes=max_bytes,
        quiet_logs=quiet_logs,
    )


def main() -> int:
    host = os.environ.get("VERGEDOCS_HOST", "0.0.0.0")
    port = int(os.environ.get("VERGEDOCS_PORT", "8080"))
    server = create_server(host=host, port=port)

    def _handle_shutdown(_signum: int, _frame: Any) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _handle_shutdown)
        except (ValueError, OSError):
            pass

    lic = server.license_manager.health_status()
    sys.stderr.write(
        f"[vergedocs-airgap] starting product=\"{PRODUCT_NAME}\" version={PRODUCT_VERSION} "
        f"listen={host}:{port} airgap=true license_mode={lic.get('mode')} license_valid={lic.get('valid')}\n"
    )
    sys.stderr.flush()

    try:
        server.serve_forever()
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
