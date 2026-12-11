#!/usr/bin/env python3
"""VergeDocs Airgap — Zero-Egress Self-Hosted HTTP Extraction Server.

Built on Python's stdlib ThreadingHTTPServer for minimal attack surface,
zero external web framework bloat, and 100% offline air-gapped operation.

Endpoints:
    GET  /v1/health         — Health, airgap posture, license status, format count
    GET  /v1/formats        — Supported native & adapter format catalog
    GET  /metrics           — Prometheus text exposition metrics
    POST /v1/extract        — Deterministic RAG-ready extraction (+ redact & chunking)
    POST /v1/jobs           — Async batch extraction (ZIP archive or JSON files payload)
    GET  /v1/jobs/{job_id}  — Batch job status & per-file extraction results

Security guarantees:
    - Zero outbound network calls
    - Zero retention (in-memory processing; ephemeral adapter sandboxes wiped)
    - Zero filename / payload / PII logging (structured JSON audit logs only)
    - Strict zip-bomb, path-traversal, and payload-size guards

Copyright (c) 2026 VergeDocs — https://vergedocs.com
"""

from __future__ import annotations

import base64
import importlib.util
import io
import json
import os
import re
import signal
import sys
import threading
import time
import uuid
import zipfile
import zlib
from collections import OrderedDict
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Mapping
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
from redactor import VALID_PROFILES, validate_profile

PRODUCT_NAME = "VergeDocs Airgap"
PRODUCT_VERSION = "1.1.0"
VENDOR_NAME = "VergeDocs"
SUPPORT_EMAIL = "support@vergedocs.com"

DEFAULT_MAX_ZIP_ENTRIES = 200
DEFAULT_MAX_ZIP_UNCOMPRESSED_BYTES = 100 * 1024 * 1024  # 100 MiB
DEFAULT_MAX_ZIP_COMPRESSION_RATIO = 100.0
DEFAULT_MAX_JOBS_RETAINED = 512

_JOB_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_PROM_BUCKETS_MS = (1.0, 5.0, 10.0, 25.0, 50.0, 100.0, 250.0, 500.0, 1000.0, 5000.0)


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


def _parse_int_opt(
    raw: Any,
    name: str,
    *,
    min_val: int,
    max_val: int,
) -> int | None:
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    if isinstance(raw, bool):
        raise ExtractionError("invalid_chunk_params", f"{name} must be an integer.", status_code=400)
    try:
        val = int(raw)
    except (TypeError, ValueError) as exc:
        raise ExtractionError("invalid_chunk_params", f"{name} must be an integer.", status_code=400) from exc
    if val < min_val or val > max_val:
        raise ExtractionError(
            "invalid_chunk_params",
            f"{name} must be between {min_val} and {max_val}.",
            status_code=400,
        )
    return val


def _validate_safe_archive_path(raw_name: str) -> str:
    """Validate an archive entry or job filename against path traversal & control chars."""
    if not raw_name or "\x00" in raw_name:
        raise ExtractionError("path_traversal_detected", "Invalid or null-byte entry path.", status_code=400)
    norm = raw_name.replace("\\", "/")
    if norm.startswith("/") or re.match(r"^[A-Za-z]:", norm):
        raise ExtractionError("path_traversal_detected", "Absolute paths are forbidden in batch archives.", status_code=400)
    parts = [p for p in norm.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts) or ".." in norm.split("/"):
        raise ExtractionError("path_traversal_detected", "Path traversal ('..') is forbidden in batch archives.", status_code=400)
    if not parts:
        raise ExtractionError("path_traversal_detected", "Empty entry path in batch archive.", status_code=400)
    return "/".join(parts)


def unpack_zip_batch_safely(
    zip_bytes: bytes,
    *,
    max_entries: int = DEFAULT_MAX_ZIP_ENTRIES,
    max_uncompressed_bytes: int = DEFAULT_MAX_ZIP_UNCOMPRESSED_BYTES,
    max_compression_ratio: float = DEFAULT_MAX_ZIP_COMPRESSION_RATIO,
) -> list[tuple[str, bytes]]:
    """Safely unpack a multi-file ZIP archive in memory with strict zip-bomb & traversal guards."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes), "r")
    except zipfile.BadZipFile as exc:
        raise ExtractionError("invalid_archive", "Invalid ZIP batch archive.", status_code=400) from exc

    files: list[tuple[str, bytes]] = []
    cumulative_bytes = 0
    with zf:
        infos = zf.infolist()
        if len(infos) > max_entries:
            raise ExtractionError(
                "zip_too_many_entries",
                f"Batch ZIP exceeds maximum allowed entries ({max_entries}).",
                status_code=422,
            )

        for info in infos:
            safe_name = _validate_safe_archive_path(info.filename)
            if info.is_dir():
                continue

            if info.file_size > max_uncompressed_bytes:
                raise ExtractionError(
                    "zip_bomb_detected",
                    "ZIP entry declared uncompressed size exceeds limit.",
                    status_code=413,
                )

            if info.file_size > 65536 and info.compress_size > 0:
                ratio = info.file_size / float(info.compress_size)
                if ratio > max_compression_ratio:
                    raise ExtractionError(
                        "zip_bomb_detected",
                        "ZIP entry exceeds safe compression ratio.",
                        status_code=422,
                    )

            # Stream-read with hard byte cap so spoofed ZIP headers cannot bypass guards
            entry_buf = bytearray()
            try:
                with zf.open(info, "r") as member:
                    while True:
                        chunk = member.read(65536)
                        if not chunk:
                            break
                        entry_buf.extend(chunk)
                        if cumulative_bytes + len(entry_buf) > max_uncompressed_bytes:
                            raise ExtractionError(
                                "zip_bomb_detected",
                                f"Batch ZIP total uncompressed size exceeds {max_uncompressed_bytes} bytes.",
                                status_code=413,
                            )
                        if len(entry_buf) > 65536 and info.compress_size > 0:
                            actual_ratio = len(entry_buf) / float(info.compress_size)
                            if actual_ratio > max_compression_ratio:
                                raise ExtractionError(
                                    "zip_bomb_detected",
                                    "ZIP entry actual decompressed ratio exceeds safe limit.",
                                    status_code=422,
                                )
            except ExtractionError:
                raise
            except (zipfile.BadZipFile, zlib.error, RuntimeError, EOFError) as exc:
                raise ExtractionError(
                    "invalid_archive",
                    "Corrupted or encrypted ZIP batch entry.",
                    status_code=422,
                ) from exc

            cumulative_bytes += len(entry_buf)
            files.append((safe_name, bytes(entry_buf)))

    if not files:
        raise ExtractionError("empty_batch", "Batch ZIP archive contains no extractable files.", status_code=400)
    return files


# ---------------------------------------------------------------------------
# Prometheus Metrics & In-Memory Batch Job Store
# ---------------------------------------------------------------------------


class MetricsRegistry:
    """Thread-safe Prometheus text exposition metrics collector."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.requests_total: dict[tuple[str, str, str], int] = {}
        self.errors_total: dict[tuple[str, str], int] = {}
        self.bytes_processed_total: int = 0
        self.jobs_active: int = 0
        self.jobs_completed_total: int = 0
        self.redactions_total: dict[str, int] = {}
        self.duration_buckets: dict[float, int] = {b: 0 for b in _PROM_BUCKETS_MS}
        self.duration_inf_count: int = 0
        self.duration_sum_ms: float = 0.0

    def observe_request(self, method: str, route: str, status: int, elapsed_ms: float, *, error_code: str = "") -> None:
        with self._lock:
            key = (method, route, str(status))
            self.requests_total[key] = self.requests_total.get(key, 0) + 1
            if status >= 400 and error_code:
                ekey = (error_code, str(status))
                self.errors_total[ekey] = self.errors_total.get(ekey, 0) + 1
            self.duration_sum_ms += elapsed_ms
            self.duration_inf_count += 1
            for b in _PROM_BUCKETS_MS:
                if elapsed_ms <= b:
                    self.duration_buckets[b] += 1

    def record_extraction(self, byte_count: int, redaction_audit: dict[str, Any] | None = None) -> None:
        with self._lock:
            self.bytes_processed_total += max(0, int(byte_count))
            if redaction_audit:
                by_type = redaction_audit.get("by_type") or {}
                for rtype, cnt in by_type.items():
                    self.redactions_total[str(rtype)] = self.redactions_total.get(str(rtype), 0) + int(cnt)

    def job_started(self) -> None:
        with self._lock:
            self.jobs_active += 1

    def job_finished(self) -> None:
        with self._lock:
            self.jobs_active = max(0, self.jobs_active - 1)
            self.jobs_completed_total += 1

    def render_prometheus(self) -> str:
        lines: list[str] = []
        with self._lock:
            lines.append("# HELP vergedocs_airgap_requests_total Total HTTP requests processed.")
            lines.append("# TYPE vergedocs_airgap_requests_total counter")
            for (method, route, status), val in sorted(self.requests_total.items()):
                lines.append(
                    f'vergedocs_airgap_requests_total{{method="{method}",path="{route}",status="{status}"}} {val}'
                )

            lines.append("# HELP vergedocs_airgap_errors_total Total error responses emitted.")
            lines.append("# TYPE vergedocs_airgap_errors_total counter")
            for (code, status), val in sorted(self.errors_total.items()):
                lines.append(
                    f'vergedocs_airgap_errors_total{{code="{code}",status="{status}"}} {val}'
                )

            lines.append("# HELP vergedocs_airgap_bytes_processed_total Total document bytes processed.")
            lines.append("# TYPE vergedocs_airgap_bytes_processed_total counter")
            lines.append(f"vergedocs_airgap_bytes_processed_total {self.bytes_processed_total}")

            lines.append("# HELP vergedocs_airgap_jobs_active Currently running async batch jobs.")
            lines.append("# TYPE vergedocs_airgap_jobs_active gauge")
            lines.append(f"vergedocs_airgap_jobs_active {self.jobs_active}")

            lines.append("# HELP vergedocs_airgap_jobs_completed_total Total completed async batch jobs.")
            lines.append("# TYPE vergedocs_airgap_jobs_completed_total counter")
            lines.append(f"vergedocs_airgap_jobs_completed_total {self.jobs_completed_total}")

            lines.append("# HELP vergedocs_airgap_redactions_total Total redactions applied by entity type.")
            lines.append("# TYPE vergedocs_airgap_redactions_total counter")
            for rtype, val in sorted(self.redactions_total.items()):
                lines.append(f'vergedocs_airgap_redactions_total{{type="{rtype}"}} {val}')

            lines.append("# HELP vergedocs_airgap_request_duration_ms Request latency histogram in milliseconds.")
            lines.append("# TYPE vergedocs_airgap_request_duration_ms histogram")
            for b in _PROM_BUCKETS_MS:
                lines.append(
                    f'vergedocs_airgap_request_duration_ms_bucket{{le="{b:g}"}} {self.duration_buckets[b]}'
                )
            lines.append(f'vergedocs_airgap_request_duration_ms_bucket{{le="+Inf"}} {self.duration_inf_count}')
            lines.append(f"vergedocs_airgap_request_duration_ms_sum {self.duration_sum_ms:.3f}")
            lines.append(f"vergedocs_airgap_request_duration_ms_count {self.duration_inf_count}")

        return "\n".join(lines) + "\n"


class InMemoryJobStore:
    """Bounded in-memory zero-disk-retention store for async batch extraction jobs."""

    def __init__(self, max_jobs: int = DEFAULT_MAX_JOBS_RETAINED) -> None:
        self._max_jobs = max(16, int(max_jobs))
        self._lock = threading.Lock()
        self._jobs: OrderedDict[str, dict[str, Any]] = OrderedDict()

    def create(self, file_count: int) -> str:
        job_id = uuid.uuid4().hex
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self._lock:
            while len(self._jobs) >= self._max_jobs:
                self._jobs.popitem(last=False)
            self._jobs[job_id] = {
                "job_id": job_id,
                "job_status": "queued",
                "file_count": file_count,
                "completed_count": 0,
                "failed_count": 0,
                "created_at": now,
                "completed_at": None,
                "results": [],
            }
        return job_id

    def mark_running(self, job_id: str) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is not None:
                job["job_status"] = "running"

    def finish(self, job_id: str, results: list[dict[str, Any]], completed_count: int, failed_count: int) -> None:
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            if failed_count == 0:
                status = "completed"
            elif completed_count == 0:
                status = "failed"
            else:
                status = "partial"
            job["job_status"] = status
            job["completed_count"] = completed_count
            job["failed_count"] = failed_count
            job["completed_at"] = now
            job["results"] = results

    def get(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            return {
                **job,
                "results": list(job["results"]),
            }


# ---------------------------------------------------------------------------
# HTTP Server Implementation
# ---------------------------------------------------------------------------


class VergeDocsAirgapServer(ThreadingHTTPServer):
    """Multi-threaded HTTP server carrying offline license, metrics, jobs & concurrency state."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        *,
        license_manager: LicenseManager | None = None,
        max_bytes: int | None = None,
        quiet_logs: bool = False,
        max_zip_entries: int = DEFAULT_MAX_ZIP_ENTRIES,
        max_zip_uncompressed_bytes: int = DEFAULT_MAX_ZIP_UNCOMPRESSED_BYTES,
        max_zip_compression_ratio: float = DEFAULT_MAX_ZIP_COMPRESSION_RATIO,
    ) -> None:
        self.license_manager = license_manager or LicenseManager()
        self.max_bytes = (
            max_bytes
            if max_bytes is not None
            else int(os.environ.get("VERGEDOCS_MAX_BYTES", str(DEFAULT_LICENSED_MAX_BYTES)))
        )
        self.quiet_logs = quiet_logs
        self.max_zip_entries = max_zip_entries
        self.max_zip_uncompressed_bytes = max_zip_uncompressed_bytes
        self.max_zip_compression_ratio = max_zip_compression_ratio
        self.metrics = MetricsRegistry()
        self.jobs = InMemoryJobStore()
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

    def _audit_log(
        self,
        method: str,
        route: str,
        status: int,
        elapsed_ms: float,
        *,
        error_code: str = "",
        bytes_processed: int = 0,
        redactions: int = 0,
    ) -> None:
        self.server.metrics.observe_request(method, route, status, elapsed_ms, error_code=error_code)
        if self.server.quiet_logs:
            return
        # Structured JSON audit log with zero filenames, zero query params, zero document text, zero PII.
        record = {
            "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "level": "WARN" if status >= 400 else "INFO",
            "event": "http_audit",
            "service": "vergedocs-airgap",
            "method": method,
            "path": route,
            "status": int(status),
            "elapsed_ms": round(elapsed_ms, 2),
            "bytes_processed": bytes_processed,
            "redactions": redactions,
            "msg": f"method={method} path={route} status={int(status)} elapsed_ms={elapsed_ms:.2f}",
        }
        if error_code:
            record["error_code"] = error_code
        sys.stderr.write(json.dumps(record, separators=(",", ":")) + "\n")
        sys.stderr.flush()

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        content_type: str,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-VergeDocs-Airgap", "true")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(
        self,
        status: int,
        payload: dict[str, Any],
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self._send_bytes(status, body, "application/json; charset=utf-8", extra_headers=extra_headers)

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

    def _authorize_and_read_body(self, route: str, t0: float) -> tuple[Any, bytes] | None:
        try:
            claims, retry_after = self.server.license_manager.authorize_request()
        except LicenseError as exc:
            self._send_error_json(HTTPStatus.FORBIDDEN, exc.code, exc.message)
            self._audit_log("POST", route, HTTPStatus.FORBIDDEN, (time.perf_counter() - t0) * 1000.0, error_code=exc.code)
            return None

        if retry_after > 0:
            self._send_error_json(
                HTTPStatus.TOO_MANY_REQUESTS,
                "eval_rate_limited",
                "Local evaluation rate limit exceeded. Activate an offline Ed25519 license for unlimited air-gapped throughput.",
                details={"rate_limit_rpm": claims.rate_limit_rpm, "retry_after_seconds": retry_after},
                extra_headers={"Retry-After": str(retry_after)},
            )
            self._audit_log(
                "POST",
                route,
                HTTPStatus.TOO_MANY_REQUESTS,
                (time.perf_counter() - t0) * 1000.0,
                error_code="eval_rate_limited",
            )
            return None

        max_allowed = min(self.server.max_bytes, claims.max_file_bytes)
        raw_len = self.headers.get("Content-Length")
        if raw_len is None:
            self._send_error_json(HTTPStatus.LENGTH_REQUIRED, "length_required", "Content-Length header is required.")
            self._audit_log(
                "POST", route, HTTPStatus.LENGTH_REQUIRED, (time.perf_counter() - t0) * 1000.0, error_code="length_required"
            )
            return None
        try:
            content_length = int(raw_len)
        except ValueError:
            self._send_error_json(HTTPStatus.BAD_REQUEST, "invalid_content_length", "Invalid Content-Length header.")
            self._audit_log(
                "POST", route, HTTPStatus.BAD_REQUEST, (time.perf_counter() - t0) * 1000.0, error_code="invalid_content_length"
            )
            return None

        if content_length <= 0:
            self._send_error_json(HTTPStatus.BAD_REQUEST, "empty_payload", "Request body is empty.")
            self._audit_log(
                "POST", route, HTTPStatus.BAD_REQUEST, (time.perf_counter() - t0) * 1000.0, error_code="empty_payload"
            )
            return None
        if content_length > max_allowed:
            self.close_connection = True
            self._send_error_json(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                "payload_too_large",
                f"Payload exceeds maximum allowed size of {max_allowed} bytes.",
                details={"max_bytes": max_allowed},
                extra_headers={"Connection": "close"},
            )
            self._audit_log(
                "POST",
                route,
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                (time.perf_counter() - t0) * 1000.0,
                error_code="payload_too_large",
            )
            return None

        body = self.rfile.read(content_length)
        return claims, body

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
                "redact_profiles": list(VALID_PROFILES),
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

        if clean_path == "/metrics":
            prom_text = self.server.metrics.render_prometheus().encode("utf-8")
            self._send_bytes(HTTPStatus.OK, prom_text, "text/plain; version=0.0.4; charset=utf-8")
            self._audit_log("GET", "/metrics", HTTPStatus.OK, (time.perf_counter() - t0) * 1000.0)
            return

        if clean_path.startswith("/v1/jobs/"):
            job_id = clean_path[len("/v1/jobs/") :]
            if not _JOB_ID_RE.match(job_id):
                self._send_error_json(HTTPStatus.BAD_REQUEST, "invalid_job_id", "Invalid job identifier.")
                self._audit_log(
                    "GET", "/v1/jobs/{job_id}", HTTPStatus.BAD_REQUEST, (time.perf_counter() - t0) * 1000.0, error_code="invalid_job_id"
                )
                return
            job = self.server.jobs.get(job_id)
            if job is None:
                self._send_error_json(HTTPStatus.NOT_FOUND, "job_not_found", "Batch job not found.")
                self._audit_log(
                    "GET", "/v1/jobs/{job_id}", HTTPStatus.NOT_FOUND, (time.perf_counter() - t0) * 1000.0, error_code="job_not_found"
                )
                return
            self._send_json(HTTPStatus.OK, {"status": "ok", **job})
            self._audit_log("GET", "/v1/jobs/{job_id}", HTTPStatus.OK, (time.perf_counter() - t0) * 1000.0)
            return

        self._send_error_json(HTTPStatus.NOT_FOUND, "not_found", "Unknown endpoint.")
        self._audit_log("GET", "/unknown", HTTPStatus.NOT_FOUND, (time.perf_counter() - t0) * 1000.0, error_code="not_found")

    def do_POST(self) -> None:  # noqa: N802
        t0 = time.perf_counter()
        parsed = urlparse(self.path)
        clean_path = parsed.path.rstrip("/") or "/"

        if clean_path == "/v1/extract":
            self._handle_post_extract(parsed, t0)
            return

        if clean_path == "/v1/jobs":
            self._handle_post_jobs(parsed, t0)
            return

        self._send_error_json(HTTPStatus.NOT_FOUND, "not_found", "Unknown endpoint.")
        self._audit_log("POST", "/unknown", HTTPStatus.NOT_FOUND, (time.perf_counter() - t0) * 1000.0, error_code="not_found")

    def _resolve_extraction_options(
        self,
        query: dict[str, list[str]],
        fields: dict[str, str],
    ) -> tuple[str, int, int | None, int, bool]:
        redact_raw = (
            fields.get("redact")
            or self.headers.get("X-Redact")
            or query.get("redact", [None])[0]
        )
        try:
            redact_profile = validate_profile(redact_raw)
        except ValueError as exc:
            raise ExtractionError("invalid_redact_profile", str(exc), status_code=400) from exc

        chunk_size_str = (
            fields.get("chunk_size")
            or self.headers.get("X-Chunk-Size")
            or query.get("chunk_size", [None])[0]
        )
        chunk_size = _parse_int_opt(chunk_size_str, "chunk_size", min_val=200, max_val=32000) or 1500

        max_tok_raw = (
            fields.get("chunk_max_tokens")
            or self.headers.get("X-Chunk-Max-Tokens")
            or query.get("chunk_max_tokens", [None])[0]
        )
        chunk_max_tokens = _parse_int_opt(max_tok_raw, "chunk_max_tokens", min_val=32, max_val=32000)

        overlap_raw = (
            fields.get("chunk_overlap_tokens")
            or self.headers.get("X-Chunk-Overlap-Tokens")
            or query.get("chunk_overlap_tokens", [None])[0]
        )
        chunk_overlap_tokens = _parse_int_opt(overlap_raw, "chunk_overlap_tokens", min_val=0, max_val=16000) or 0
        if chunk_max_tokens is not None and chunk_overlap_tokens >= chunk_max_tokens:
            raise ExtractionError(
                "invalid_chunk_params",
                "chunk_overlap_tokens must be strictly less than chunk_max_tokens.",
                status_code=400,
            )

        unmask_raw = (
            fields.get("unmask_tin")
            or self.headers.get("X-Unmask-Tin")
            or query.get("unmask_tin", [None])[0]
        )
        unmask_tin = _parse_bool(unmask_raw, False)
        return redact_profile, chunk_size, chunk_max_tokens, chunk_overlap_tokens, unmask_tin

    def _handle_post_extract(self, parsed: Any, t0: float) -> None:
        auth_res = self._authorize_and_read_body("/v1/extract", t0)
        if auth_res is None:
            return
        claims, body = auth_res

        query = parse_qs(parsed.query, keep_blank_values=False)
        content_type = self.headers.get("Content-Type", "")
        filename: str | None = self.headers.get("X-Filename") or query.get("filename", [None])[0]
        format_hint: str | None = self.headers.get("X-Format") or query.get("format", [None])[0]

        file_bytes: bytes | None = body
        fields: dict[str, str] = {}
        try:
            if content_type.lower().startswith("multipart/form-data"):
                file_bytes, mp_filename, fields = parse_multipart_form(content_type, body)
                if mp_filename:
                    filename = mp_filename
                if "format" in fields and not format_hint:
                    format_hint = fields["format"]

            if not file_bytes:
                raise ExtractionError("missing_file", "No file data found in request.", status_code=400)

            redact_profile, chunk_size, chunk_max_tokens, chunk_overlap_tokens, unmask_tin = (
                self._resolve_extraction_options(query, fields)
            )

            sem = self.server.get_worker_semaphore(claims.max_cores)
            with sem:
                result = extract_document(
                    file_bytes,
                    filename=filename,
                    format_hint=format_hint,
                    chunk_size=chunk_size,
                    chunk_max_tokens=chunk_max_tokens,
                    chunk_overlap_tokens=chunk_overlap_tokens,
                    redact=redact_profile,
                    unmask_tin=unmask_tin,
                    watermark=claims.watermarked,
                )

            redaction_audit = result.get("redaction")
            self.server.metrics.record_extraction(len(file_bytes), redaction_audit)
            redaction_count = int((redaction_audit or {}).get("total_redactions", 0))

            response_payload = {
                "status": "ok",
                "mode": claims.mode,
                **result,
            }
            self._send_json(HTTPStatus.OK, response_payload)
            self._audit_log(
                "POST",
                "/v1/extract",
                HTTPStatus.OK,
                (time.perf_counter() - t0) * 1000.0,
                bytes_processed=len(file_bytes),
                redactions=redaction_count,
            )
        except ExtractionError as exc:
            self._send_error_json(exc.status_code, exc.code, exc.message, details=exc.details)
            self._audit_log(
                "POST",
                "/v1/extract",
                exc.status_code,
                (time.perf_counter() - t0) * 1000.0,
                error_code=exc.code,
            )
        except Exception:
            self._send_error_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                "internal_error",
                "Unexpected extraction error.",
            )
            self._audit_log(
                "POST",
                "/v1/extract",
                HTTPStatus.INTERNAL_SERVER_ERROR,
                (time.perf_counter() - t0) * 1000.0,
                error_code="internal_error",
            )

    def _handle_post_jobs(self, parsed: Any, t0: float) -> None:
        auth_res = self._authorize_and_read_body("/v1/jobs", t0)
        if auth_res is None:
            return
        claims, body = auth_res

        query = parse_qs(parsed.query, keep_blank_values=False)
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        raw_content_type = self.headers.get("Content-Type", "")

        try:
            fields: dict[str, str] = {}
            batch_items: list[tuple[str, bytes, str | None]] = []  # (safe_filename, bytes, format_hint)

            if content_type == "application/json":
                try:
                    payload = json.loads(body.decode("utf-8"))
                except Exception as exc:
                    raise ExtractionError("invalid_json", "Request body must be valid JSON.", status_code=400) from exc
                if not isinstance(payload, dict) or not isinstance(payload.get("files"), list):
                    raise ExtractionError(
                        "invalid_job_payload",
                        "JSON batch payload must be an object with a 'files' list.",
                        status_code=422,
                    )
                if len(payload["files"]) == 0:
                    raise ExtractionError("empty_batch", "Batch 'files' list must not be empty.", status_code=400)
                if len(payload["files"]) > self.server.max_zip_entries:
                    raise ExtractionError(
                        "batch_too_many_files",
                        f"Batch exceeds maximum file count ({self.server.max_zip_entries}).",
                        status_code=422,
                    )
                for key in ("redact", "chunk_size", "chunk_max_tokens", "chunk_overlap_tokens", "unmask_tin"):
                    if key in payload and payload[key] is not None:
                        fields[key] = str(payload[key])

                for item in payload["files"]:
                    if not isinstance(item, dict):
                        raise ExtractionError("invalid_job_payload", "Each batch entry must be an object.", status_code=422)
                    raw_fname = str(item.get("filename") or "")
                    safe_fname = _validate_safe_archive_path(raw_fname)
                    fmt_hint = str(item["format"]) if item.get("format") else None
                    if "content_base64" in item and isinstance(item["content_base64"], str):
                        try:
                            raw_bytes = base64.b64decode(item["content_base64"], validate=True)
                        except Exception as exc:
                            raise ExtractionError(
                                "invalid_base64",
                                "Invalid base64 encoding in batch file entry.",
                                status_code=400,
                            ) from exc
                    elif "content_text" in item and isinstance(item["content_text"], str):
                        raw_bytes = item["content_text"].encode("utf-8")
                    else:
                        raise ExtractionError(
                            "invalid_job_payload",
                            "Batch entry must include 'content_base64' or 'content_text'.",
                            status_code=422,
                        )
                    batch_items.append((safe_fname, raw_bytes, fmt_hint))

            elif content_type in ("application/zip", "application/x-zip-compressed") or (
                content_type in ("", "application/octet-stream") and body.startswith(b"PK\x03\x04")
            ):
                unpacked = unpack_zip_batch_safely(
                    body,
                    max_entries=self.server.max_zip_entries,
                    max_uncompressed_bytes=self.server.max_zip_uncompressed_bytes,
                    max_compression_ratio=self.server.max_zip_compression_ratio,
                )
                batch_items = [(fname, fbytes, None) for fname, fbytes in unpacked]

            elif content_type == "multipart/form-data":
                mp_bytes, _mp_fname, fields = parse_multipart_form(raw_content_type, body)
                if not mp_bytes:
                    raise ExtractionError("missing_file", "No ZIP archive found in multipart request.", status_code=400)
                unpacked = unpack_zip_batch_safely(
                    mp_bytes,
                    max_entries=self.server.max_zip_entries,
                    max_uncompressed_bytes=self.server.max_zip_uncompressed_bytes,
                    max_compression_ratio=self.server.max_zip_compression_ratio,
                )
                batch_items = [(fname, fbytes, None) for fname, fbytes in unpacked]

            else:
                raise ExtractionError(
                    "unsupported_media_type",
                    "POST /v1/jobs requires application/zip, multipart/form-data, or application/json.",
                    status_code=415,
                )

            redact_profile, chunk_size, chunk_max_tokens, chunk_overlap_tokens, unmask_tin = (
                self._resolve_extraction_options(query, fields)
            )

            job_id = self.server.jobs.create(len(batch_items))
            self.server.metrics.job_started()

            def _run_job() -> None:
                self.server.jobs.mark_running(job_id)
                results: list[dict[str, Any]] = []
                ok_count = 0
                err_count = 0
                try:
                    sem = self.server.get_worker_semaphore(claims.max_cores)
                    for fname, fbytes, fhint in batch_items:
                        try:
                            with sem:
                                res = extract_document(
                                    fbytes,
                                    filename=fname,
                                    format_hint=fhint,
                                    chunk_size=chunk_size,
                                    chunk_max_tokens=chunk_max_tokens,
                                    chunk_overlap_tokens=chunk_overlap_tokens,
                                    redact=redact_profile,
                                    unmask_tin=unmask_tin,
                                    watermark=claims.watermarked,
                                )
                            self.server.metrics.record_extraction(len(fbytes), res.get("redaction"))
                            ok_count += 1
                            results.append({"filename": fname, "status": "ok", **res})
                        except ExtractionError as exc:
                            err_count += 1
                            results.append(
                                {
                                    "filename": fname,
                                    "status": "error",
                                    "error": {"code": exc.code, "message": exc.message},
                                }
                            )
                        except Exception:
                            err_count += 1
                            results.append(
                                {
                                    "filename": fname,
                                    "status": "error",
                                    "error": {"code": "internal_error", "message": "Unexpected extraction error."},
                                }
                            )
                finally:
                    self.server.jobs.finish(job_id, results, ok_count, err_count)
                    self.server.metrics.job_finished()

            worker = threading.Thread(target=_run_job, daemon=True)
            worker.start()

            self._send_json(
                HTTPStatus.ACCEPTED,
                {
                    "status": "ok",
                    "job_id": job_id,
                    "job_status": "queued",
                    "file_count": len(batch_items),
                    "poll_url": f"/v1/jobs/{job_id}",
                },
            )
            self._audit_log(
                "POST",
                "/v1/jobs",
                HTTPStatus.ACCEPTED,
                (time.perf_counter() - t0) * 1000.0,
                bytes_processed=len(body),
            )
        except ExtractionError as exc:
            self._send_error_json(exc.status_code, exc.code, exc.message, details=exc.details)
            self._audit_log(
                "POST",
                "/v1/jobs",
                exc.status_code,
                (time.perf_counter() - t0) * 1000.0,
                error_code=exc.code,
            )
        except Exception:
            self._send_error_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                "internal_error",
                "Unexpected batch job error.",
            )
            self._audit_log(
                "POST",
                "/v1/jobs",
                HTTPStatus.INTERNAL_SERVER_ERROR,
                (time.perf_counter() - t0) * 1000.0,
                error_code="internal_error",
            )


def _maybe_register_aws_marketplace(
    environ: Mapping[str, str] | None = None,
    *,
    client: Any = None,
) -> dict[str, Any]:
    """Optionally invoke AWS Marketplace RegisterUsage when explicitly enabled.

    Zero-egress default: when ``AWS_MARKETPLACE_METERING`` is unset or anything
    other than ``"1"``, returns immediately with zero imports and zero outbound
    network calls.
    """
    env = os.environ if environ is None else environ
    if str(env.get("AWS_MARKETPLACE_METERING", "")).strip() != "1":
        return {"status": "disabled", "enabled": False}

    try:
        metering_mod: Any = None
        if importlib.util.find_spec("metering") is not None:
            import metering as metering_mod  # type: ignore[import-not-found,no-redef]
        else:
            repo_metering = (
                Path(__file__).resolve().parent.parent
                / "enterprise"
                / "aws-marketplace"
                / "metering.py"
            )
            if repo_metering.is_file():
                spec = importlib.util.spec_from_file_location(
                    "vergedocs_aws_marketplace_metering", repo_metering
                )
                if spec is not None and spec.loader is not None:
                    metering_mod = importlib.util.module_from_spec(spec)
                    sys.modules[spec.name] = metering_mod
                    spec.loader.exec_module(metering_mod)

        if metering_mod is None:
            return {
                "status": "unavailable",
                "enabled": True,
                "error": "AWS Marketplace metering module is not bundled.",
            }

        mp_client = metering_mod.MarketplaceMeteringClient(client=client, environ=env)
        return mp_client.register_usage().to_dict()
    except Exception as exc:
        return {
            "status": "error",
            "enabled": True,
            "error": str(exc),
        }


def create_server(
    host: str = "127.0.0.1",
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
    host = os.environ.get("VERGEDOCS_HOST", "127.0.0.1")
    port = int(os.environ.get("VERGEDOCS_PORT", "8080"))
    server = create_server(host=host, port=port)

    def _handle_shutdown(_signum: int, _frame: Any) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _handle_shutdown)
        except (ValueError, OSError):
            pass

    metering_result = _maybe_register_aws_marketplace()
    if metering_result.get("status") != "disabled":
        sys.stderr.write(
            json.dumps(
                {
                    "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "level": "INFO" if metering_result.get("status") == "registered" else "WARN",
                    "event": "aws_marketplace_register",
                    "status": metering_result.get("status"),
                    "enabled": True,
                },
                separators=(",", ":"),
            )
            + "\n"
        )
        sys.stderr.flush()

    lic = server.license_manager.health_status()
    sys.stderr.write(
        json.dumps(
            {
                "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "level": "INFO",
                "event": "server_start",
                "product": PRODUCT_NAME,
                "version": PRODUCT_VERSION,
                "listen": f"{host}:{port}",
                "airgap": True,
                "license_mode": lic.get("mode"),
                "license_valid": lic.get("valid"),
            },
            separators=(",", ":"),
        )
        + "\n"
    )
    sys.stderr.flush()

    try:
        server.serve_forever()
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
