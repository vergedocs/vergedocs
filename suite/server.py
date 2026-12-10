#!/usr/bin/env python3
"""VergeDocs Suite — Local Zero-Retention Top-8 Commercial File Viewer Workbench.

Clean-room local HTTP server (default 127.0.0.1:8085) serving the VergeDocs Suite
web workbench and exposing deterministic, in-memory document preview endpoints
backed by the VergeDocs extraction engine.

Endpoints:
    GET  /                       — VergeDocs Suite workbench UI
    GET  /static/<asset>         — Static frontend assets
    GET  /api/health             — Local server health & zero-retention status
    GET  /api/formats            — Top-8 commercial formats & live engine availability
    GET  /api/samples            — Built-in synthetic enterprise sample catalog
    GET  /api/samples/<id>       — Preview a built-in enterprise sample in memory
    POST /api/preview            — Preview an uploaded file (multipart/binary) or sample

Security & Privacy guarantees:
    - Local loopback binding by default (127.0.0.1:8085)
    - Zero retention: native parsers run strictly in memory with no disk persistence
    - Zero filename or document payload logging

Copyright (c) 2026 VergeDocs — https://vergedocs.com — support@vergedocs.com
"""

from __future__ import annotations

import argparse
import hmac
import json
import mimetypes
import os
import re
import secrets
import signal
import sys
import threading
import time
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

SUITE_DIR = Path(__file__).resolve().parent
_FROZEN_ROOT = Path(getattr(sys, "_MEIPASS", SUITE_DIR))
if getattr(sys, "frozen", False):
    STATIC_DIR = _FROZEN_ROOT / "static"
    REPO_ROOT = _FROZEN_ROOT
    AIRGAP_ENGINE_DIR = _FROZEN_ROOT / "airgap-engine"
    DEFAULT_CORPUS_DIR = _FROZEN_ROOT / "benchmarks" / "corpus"
else:
    STATIC_DIR = SUITE_DIR / "static"
    REPO_ROOT = SUITE_DIR.parent
    AIRGAP_ENGINE_DIR = REPO_ROOT / "airgap-engine"
    DEFAULT_CORPUS_DIR = REPO_ROOT / "benchmarks" / "corpus"

if str(SUITE_DIR) not in sys.path:
    sys.path.insert(0, str(SUITE_DIR))
if AIRGAP_ENGINE_DIR.is_dir() and str(AIRGAP_ENGINE_DIR) not in sys.path:
    sys.path.append(str(AIRGAP_ENGINE_DIR))

from batch_export import (  # noqa: E402
    SUPPORTED_EXPORT_FORMATS,
    export_directory,
    get_19_format_registry_summary,
)
from extractors import (  # noqa: E402
    ADAPTER_FORMATS,
    NATIVE_FORMATS,
    ExtractionError,
    detect_format,
    extract_document,
    list_supported_formats,
)
from license_gate import (  # noqa: E402
    SuiteLicenseError,
    SuiteLicenseGate,
    is_msix_packaged,
    verify_license,
)

PRODUCT_NAME = "VergeDocs Suite"
PRODUCT_VERSION = "1.0.0"
SUPPORT_EMAIL = "support@vergedocs.com"
WEBSITE_URL = "https://vergedocs.com"
DEFAULT_MAX_BYTES = 25 * 1024 * 1024  # 25 MiB in-memory safety ceiling

# Curated built-in synthetic enterprise samples from benchmarks/corpus
SAMPLE_SPECS: list[dict[str, str]] = [
    {
        "id": "construction-schedule",
        "filename": "construction_schedule.xer",
        "title": "Construction Schedule",
        "badge": ".XER",
        "format": "xer",
        "format_group": "xer",
        "category": "Primavera P6",
        "description": "60-task WBS schedule with critical-path predecessor links.",
    },
    {
        "id": "network-architecture",
        "filename": "network_architecture.vsdx",
        "title": "Network Diagram",
        "badge": ".VSDX",
        "format": "vsdx",
        "format_group": "vsdx",
        "category": "Microsoft Visio",
        "description": "Multi-page topology with shapes, nodes, and connector graph.",
    },
    {
        "id": "financial-ledger",
        "filename": "financial_ledger.ods",
        "title": "Financial Ledger",
        "badge": ".ODS",
        "format": "ods",
        "format_group": "ods-xps",
        "category": "OpenDocument",
        "description": "3-sheet accounting ledger with summary and chart of accounts.",
    },
    {
        "id": "legal-brief",
        "filename": "legal_brief.rtf",
        "title": "Legal Brief",
        "badge": ".RTF",
        "format": "rtf",
        "format_group": "wpd",
        "category": "Rich Text",
        "description": "Structured legal filing with sections and exhibit table.",
    },
    {
        "id": "irs-fire-1099",
        "filename": "irs_fire_1099.txt",
        "title": "IRS FIRE 1099",
        "badge": "1099",
        "format": "fire",
        "format_group": "ods-xps",
        "category": "IRS Pub. 1220",
        "description": "750-byte fixed-width 1099 records with automatic TIN masking.",
    },
    {
        "id": "ediscovery-thread",
        "filename": "ediscovery_thread.eml",
        "title": "eDiscovery Thread",
        "badge": ".EML",
        "format": "eml",
        "format_group": "pst-msg",
        "category": "RFC 5322 Email",
        "description": "Custodian email chain with SHA-256 attachment manifest.",
    },
]

SAMPLE_BY_ID: dict[str, dict[str, str]] = {item["id"]: item for item in SAMPLE_SPECS}
SAMPLE_BY_FILENAME: dict[str, dict[str, str]] = {item["filename"]: item for item in SAMPLE_SPECS}

# Top-8 Commercial Formats featured in VergeDocs Suite
TOP8_FORMAT_GROUPS: list[dict[str, Any]] = [
    {
        "id": "mpp",
        "label": ".mpp",
        "name": "Microsoft Project",
        "extensions": [".mpp"],
        "engine_keys": ["mpp"],
        "summary": "Gantt schedules, task hierarchies, durations, and dependencies.",
        "sample_id": None,
    },
    {
        "id": "pub",
        "label": ".pub",
        "name": "Microsoft Publisher",
        "extensions": [".pub"],
        "engine_keys": ["pub"],
        "summary": "Legacy desktop publishing brochures, newsletters, and layouts.",
        "sample_id": None,
    },
    {
        "id": "vsdx",
        "label": ".vsdx",
        "name": "Microsoft Visio",
        "extensions": [".vsdx"],
        "engine_keys": ["vsdx"],
        "summary": "Pages, nested shapes, text blocks, and directed connector edges.",
        "sample_id": "network-architecture",
    },
    {
        "id": "mdb",
        "label": ".mdb",
        "name": "Microsoft Access",
        "extensions": [".mdb", ".accdb"],
        "engine_keys": ["mdb", "accdb"],
        "summary": "Relational Jet/ACE tables exported cleanly to structured rows.",
        "sample_id": None,
    },
    {
        "id": "pst-msg",
        "label": ".pst / .msg",
        "name": "Outlook & Email",
        "extensions": [".pst", ".msg", ".eml", ".mbox"],
        "engine_keys": ["eml", "mbox", "pst"],
        "summary": "Email headers, thread bodies, and SHA-256 attachment manifests.",
        "sample_id": "ediscovery-thread",
    },
    {
        "id": "xer",
        "label": ".xer",
        "name": "Primavera P6",
        "extensions": [".xer"],
        "engine_keys": ["xer"],
        "summary": "WBS hierarchy, activity tables, float metrics, and predecessors.",
        "sample_id": "construction-schedule",
    },
    {
        "id": "wpd",
        "label": ".wpd",
        "name": "WordPerfect & RTF",
        "extensions": [".wpd", ".rtf"],
        "engine_keys": ["wpd", "rtf"],
        "summary": "Legal filings, pleadings, and legacy word-processing documents.",
        "sample_id": "legal-brief",
    },
    {
        "id": "ods-xps",
        "label": ".ods / .xps",
        "name": "OpenDoc, XPS & FIRE",
        "extensions": [".ods", ".odt", ".odp", ".xps", ".oxps", ".txt"],
        "engine_keys": ["ods", "odt", "odp", "xps", "fire"],
        "summary": "OpenDocument workbooks, fixed-page XPS, and IRS FIRE 1099.",
        "sample_id": "financial-ledger",
    },
]

STATIC_MIME_OVERRIDES: dict[str, str] = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".json": "application/json; charset=utf-8",
    ".ico": "image/x-icon",
}


# ---------------------------------------------------------------------------
# Binary-Safe Multipart Form Parser (Zero External Dependencies)
# ---------------------------------------------------------------------------


def parse_multipart_form(content_type: str, body: bytes) -> tuple[bytes | None, str | None, dict[str, str]]:
    """Parse multipart/form-data preserving arbitrary binary file bytes."""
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
            break
        if part.startswith(b"\r\n"):
            part = part[2:]
        elif part.startswith(b"\n"):
            part = part[1:]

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


def _parse_bool(val: Any, default: bool = False) -> bool:
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    text = str(val).strip().lower()
    if not text:
        return default
    return text in {"1", "true", "yes", "on"}


def _sanitize_display_name(raw_name: str | None) -> str:
    """Keep only a clean display basename; strip any client directory segments."""
    if not raw_name:
        return "document"
    cleaned = raw_name.replace("\\", "/").rsplit("/", 1)[-1].strip()
    cleaned = re.sub(r"[\x00-\x1f\x7f]", "", cleaned)
    return cleaned[:180] or "document"


def build_samples_catalog(
    corpus_dir: Path,
    *,
    msix_packaged: bool | None = None,
) -> list[dict[str, Any]]:
    """Build catalog metadata for the bundled synthetic enterprise corpus."""
    is_store = is_msix_packaged() if msix_packaged is None else bool(msix_packaged)
    items: list[dict[str, Any]] = []
    for spec in SAMPLE_SPECS:
        # Policy 10.1.1 zero-overlap guard: hide IRS 1099 & .pub inside VergeDocs Studio MSIX
        if is_store and spec["format"] in {"fire", "pub"}:
            continue
        path = corpus_dir / spec["filename"]
        available = path.is_file()
        byte_size = path.stat().st_size if available else 0
        items.append(
            {
                **spec,
                "byte_size": byte_size,
                "available": available,
            }
        )
    return items


def build_top8_formats(*, msix_packaged: bool | None = None) -> list[dict[str, Any]]:
    """Merge curated commercial format groups with live engine/adapter availability."""
    is_store = is_msix_packaged() if msix_packaged is None else bool(msix_packaged)
    live = {item["format"]: item for item in list_supported_formats()}
    groups: list[dict[str, Any]] = []
    for grp in TOP8_FORMAT_GROUPS:
        # Policy 10.1.1 zero-overlap guard: exclude .pub from VergeDocs Studio MSIX
        if is_store and grp["id"] == "pub":
            continue
        engine_keys = [k for k in grp["engine_keys"] if not (is_store and k in {"pub", "fire"})]
        extensions = [ext for ext in grp["extensions"] if not (is_store and ext in {".pub", ".txt"})]
        name = "OpenDocument & XPS" if (is_store and grp["id"] == "ods-xps") else grp["name"]
        summary = (
            "OpenDocument spreadsheets, text, presentations, and fixed-page XPS."
            if (is_store and grp["id"] == "ods-xps")
            else grp["summary"]
        )
        engines = [live[k] for k in engine_keys if k in live]
        native_ready = any(e["mode"] == "native" and e["available"] for e in engines)
        any_ready = any(e["available"] for e in engines)
        mode = "native" if native_ready else ("adapter" if any_ready else "adapter-optional")
        groups.append(
            {
                "id": grp["id"],
                "label": grp["label"],
                "name": name,
                "extensions": extensions,
                "summary": summary,
                "sample_id": grp["sample_id"],
                "mode": mode,
                "available": any_ready,
                "engines": [
                    {
                        "format": e["format"],
                        "mode": e["mode"],
                        "available": e["available"],
                        "required_binary": e.get("required_binary"),
                        "install_hint": e.get("install_hint"),
                    }
                    for e in engines
                ],
            }
        )
    return groups


STORE_EXCLUDED_FORMATS: frozenset[str] = frozenset({"pub", "fire"})


def _detect_store_excluded_format(
    file_bytes: bytes,
    *,
    filename: str | None = None,
    format_hint: str | None = None,
) -> str | None:
    """Return excluded format key ('pub' or 'fire') when payload targets a Store-excluded format."""
    hint = (format_hint or "").strip().lower().lstrip(".")
    if hint in STORE_EXCLUDED_FORMATS:
        return hint
    if hint == "1099":
        return "fire"

    if filename:
        ext = Path(filename).suffix.lower().lstrip(".")
        if ext in STORE_EXCLUDED_FORMATS:
            return ext
        if ext == "1099":
            return "fire"

    try:
        detected = detect_format(file_bytes, filename=filename, format_hint=format_hint)
    except ExtractionError:
        return None
    if detected in STORE_EXCLUDED_FORMATS:
        return detected
    return None


def resolve_sample(
    sample_ref: str,
    corpus_dir: Path,
    *,
    msix_packaged: bool | None = None,
) -> tuple[dict[str, str], bytes]:
    """Load an allowlisted synthetic enterprise sample strictly into memory."""
    is_store = is_msix_packaged() if msix_packaged is None else bool(msix_packaged)
    key = sample_ref.strip()
    spec = SAMPLE_BY_ID.get(key) or SAMPLE_BY_FILENAME.get(key)
    if spec is None or (is_store and spec["format"] in STORE_EXCLUDED_FORMATS):
        raise ExtractionError(
            "sample_not_found",
            f"Unknown enterprise sample '{key}'. Call GET /api/samples for available samples.",
            status_code=404,
        )
    sample_path = (corpus_dir / spec["filename"]).resolve()
    corpus_root = corpus_dir.resolve()
    if corpus_root not in sample_path.parents or not sample_path.is_file():
        raise ExtractionError(
            "sample_unavailable",
            f"Sample fixture '{spec['filename']}' is not present in the local corpus directory.",
            status_code=404,
        )
    return spec, sample_path.read_bytes()


def render_workbench_html(raw_html: str, *, csrf_token: str, msix: bool) -> str:
    """Inject per-session CSRF token and server-side Store-mode markup (zero FOUC)."""
    meta_tag = f'<meta name="vergedocs-csrf" content="{csrf_token}" />'
    if "<!-- __VERGEDOCS_CSRF_META__ -->" in raw_html:
        html_out = raw_html.replace("<!-- __VERGEDOCS_CSRF_META__ -->", meta_tag, 1)
    else:
        html_out = raw_html.replace("</head>", f"  {meta_tag}\n</head>", 1)

    if not msix:
        return html_out.replace('<html lang="en">', '<html lang="en" data-store-mode="0">', 1)

    # Server-side Policy 10.1.1 & 10.8 rendering (zero FOUC of pricing, .pub, Airgap, or IRS 1099)
    html_out = html_out.replace(
        '<html lang="en">',
        '<html lang="en" class="vd-store-mode" data-store-mode="1">',
        1,
    )
    html_out = re.sub(
        r"<title>.*?</title>",
        "<title>VergeDocs Studio — Offline Multi-Format Document Workbench</title>",
        html_out,
        count=1,
        flags=re.DOTALL,
    )
    html_out = html_out.replace(
        '<span class="vd-brand-accent" id="brand-accent">Suite</span>',
        '<span class="vd-brand-accent" id="brand-accent">Studio</span>',
        1,
    )
    html_out = re.sub(
        r'<span class="vd-plan-pill" id="plan-pill"[^>]*>.*?</span>',
        '<span class="vd-plan-pill" id="plan-pill" hidden></span>',
        html_out,
        count=1,
        flags=re.DOTALL,
    )
    html_out = html_out.replace(
        '<span class="vd-rail-label" id="rail-label">All Formats</span>',
        '<span class="vd-rail-label" id="rail-label">7 Formats</span>',
        1,
    )
    html_out = re.sub(
        r'\s*<button[^>]*data-format-id="pub"[^>]*>.*?</button>',
        "",
        html_out,
        count=1,
        flags=re.DOTALL,
    )
    html_out = re.sub(
        r'<p class="vd-drop-subtitle" id="drop-subtitle">.*?</p>',
        (
            '<p class="vd-drop-subtitle" id="drop-subtitle">'
            "Deterministic in-memory extraction for <strong>.xer</strong>, <strong>.vsdx</strong>, "
            "<strong>.ods</strong>, <strong>.odt</strong>, <strong>.odp</strong>, <strong>.rtf</strong>, "
            "<strong>.eml</strong>, <strong>.msg</strong>, <strong>.xps</strong>, <strong>.mpp</strong>, "
            "<strong>.mdb</strong>, and <strong>.wpd</strong> — zero cloud upload, zero retention."
            "</p>"
        ),
        html_out,
        count=1,
        flags=re.DOTALL,
    )
    html_out = re.sub(
        r'accept="[^"]*"',
        'accept=".xer,.vsdx,.ods,.odt,.odp,.rtf,.eml,.msg,.mbox,.xps,.oxps,.docx,.xlsx,.csv,.tsv,.mpp,.mdb,.accdb,.pst,.wpd"',
        html_out,
        count=1,
    )
    html_out = re.sub(
        r'<div class="vd-upgrade-cta" id="upgrade-cta">.*?</div>',
        '<div class="vd-upgrade-cta" id="upgrade-cta" hidden></div>',
        html_out,
        count=1,
        flags=re.DOTALL,
    )
    return html_out


# ---------------------------------------------------------------------------
# HTTP Server Implementation
# ---------------------------------------------------------------------------


class VergeDocsSuiteServer(ThreadingHTTPServer):
    """Multi-threaded local workbench server for VergeDocs Suite."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        *,
        static_dir: Path | None = None,
        corpus_dir: Path | None = None,
        max_bytes: int | None = None,
        quiet_logs: bool = False,
        public_key: bytes | str | None = None,
        use_stored_license: bool = True,
        store_path: Path | None = None,
        autoload_file: Path | None = None,
    ) -> None:
        self.static_dir = (static_dir or STATIC_DIR).resolve()
        self.corpus_dir = (corpus_dir or DEFAULT_CORPUS_DIR).resolve()
        self.max_bytes = (
            max_bytes
            if max_bytes is not None
            else int(os.environ.get("VERGEDOCS_SUITE_MAX_BYTES", str(DEFAULT_MAX_BYTES)))
        )
        self.quiet_logs = quiet_logs
        self.autoload_file = Path(autoload_file).resolve() if autoload_file is not None else None
        self.csrf_token = secrets.token_urlsafe(32)
        self.license_gate = SuiteLicenseGate(
            public_key=public_key,
            store_path=store_path,
            use_stored_license=use_stored_license,
        )
        super().__init__(server_address, VergeDocsSuiteHandler)

    def allowed_hosts(self) -> set[str]:
        bind_host, bound_port = self.server_address[0], int(self.server_address[1])
        hosts = {
            f"127.0.0.1:{bound_port}",
            f"localhost:{bound_port}",
            f"[::1]:{bound_port}",
        }
        if bound_port == 80:
            hosts.update({"127.0.0.1", "localhost", "[::1]"})
        bh = str(bind_host or "").strip().lower()
        if bh and bh not in {"0.0.0.0", "::", "127.0.0.1", "localhost", "::1"}:
            hosts.add(f"{bh}:{bound_port}")
        return hosts

    def allowed_origins(self) -> set[str]:
        return {f"http://{h}" for h in self.allowed_hosts()}


class VergeDocsSuiteHandler(BaseHTTPRequestHandler):
    """Zero-retention HTTP handler for VergeDocs Suite UI & /api/* routes."""

    server: VergeDocsSuiteServer
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Suppress default stdlib request logs so filenames/query strings are never written.
        return

    def _audit_log(self, method: str, clean_path: str, status: int, elapsed_ms: float) -> None:
        if self.server.quiet_logs:
            return
        sys.stderr.write(
            f"[vergedocs-suite] method={method} path={clean_path} status={status} elapsed_ms={elapsed_ms:.2f}\n"
        )
        sys.stderr.flush()

    def _send_bytes(
        self,
        status: int,
        content_type: str,
        body: bytes,
        *,
        cache_control: str = "no-store",
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache_control)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'",
        )
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-VergeDocs-Zero-Retention", "true")
        self.end_headers()
        self.wfile.write(body)

    def _validate_host_and_origin(self) -> bool:
        raw_host = (self.headers.get("Host") or "").strip().lower()
        if not raw_host or raw_host not in self.server.allowed_hosts():
            self._send_error_json(HTTPStatus.FORBIDDEN, "forbidden_host", "Forbidden Host header.")
            return False
        raw_origin = self.headers.get("Origin")
        if raw_origin is not None:
            norm_origin = raw_origin.strip().lower()
            if norm_origin == "null" or norm_origin not in self.server.allowed_origins():
                self._send_error_json(HTTPStatus.FORBIDDEN, "forbidden_origin", "Forbidden Origin header.")
                return False
        return True

    def _validate_csrf(self) -> bool:
        supplied = (self.headers.get("X-VergeDocs-CSRF") or "").strip()
        if not supplied or not hmac.compare_digest(supplied, self.server.csrf_token):
            self._send_error_json(
                HTTPStatus.FORBIDDEN,
                "invalid_csrf_token",
                "Missing or invalid X-VergeDocs-CSRF header.",
            )
            return False
        return True

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self._send_bytes(status, "application/json; charset=utf-8", body, cache_control="no-store")

    def _send_error_json(
        self,
        status: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        err: dict[str, Any] = {"code": code, "message": message}
        if details:
            err["details"] = details
        self._send_json(status, {"status": "error", "error": err})

    def _serve_static_file(self, rel_path: str, clean_path: str, t0: float) -> None:
        normalized = rel_path.lstrip("/")
        if not normalized or ".." in Path(normalized).parts:
            self._send_error_json(HTTPStatus.NOT_FOUND, "not_found", "Static asset not found.")
            self._audit_log("GET", clean_path, HTTPStatus.NOT_FOUND, (time.perf_counter() - t0) * 1000.0)
            return

        target = (self.server.static_dir / normalized).resolve()
        if self.server.static_dir not in target.parents or not target.is_file():
            self._send_error_json(HTTPStatus.NOT_FOUND, "not_found", "Static asset not found.")
            self._audit_log("GET", clean_path, HTTPStatus.NOT_FOUND, (time.perf_counter() - t0) * 1000.0)
            return

        ext = target.suffix.lower()
        ctype = STATIC_MIME_OVERRIDES.get(ext) or mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        cache_hdr = "no-cache" if ext in {".html", ".js", ".css"} else "public, max-age=3600"
        self._send_bytes(HTTPStatus.OK, ctype, target.read_bytes(), cache_control=cache_hdr)
        self._audit_log("GET", clean_path, HTTPStatus.OK, (time.perf_counter() - t0) * 1000.0)

    def _run_preview(
        self,
        file_bytes: bytes,
        *,
        filename: str | None = None,
        format_hint: str | None = None,
        chunk_size: int = 1500,
        unmask_tin: bool = False,
        sample_meta: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        msix = is_msix_packaged()
        product_name = "VergeDocs Studio" if msix else PRODUCT_NAME

        if msix:
            excluded_fmt = _detect_store_excluded_format(
                file_bytes,
                filename=filename,
                format_hint=format_hint,
            )
            if excluded_fmt is not None:
                if excluded_fmt == "pub":
                    dedicated_app = "VergeDocs Publisher Rescue"
                    msg = (
                        "Microsoft Publisher (.pub) files are not processed in VergeDocs Studio (Microsoft Store Edition). "
                        "Use the dedicated VergeDocs Publisher Rescue app on Microsoft Store."
                    )
                else:
                    dedicated_app = "VergeDocs 1099 IRIS Converter"
                    msg = (
                        "IRS Pub. 1220 FIRE 1099 files (.fire, .1099, or FIRE-formatted .txt) are not processed in "
                        "VergeDocs Studio (Microsoft Store Edition). Use the dedicated VergeDocs 1099 IRIS Converter app on Microsoft Store."
                    )
                raise ExtractionError(
                    "format_excluded_in_store_edition",
                    msg,
                    status_code=400,
                    details={
                        "format": excluded_fmt,
                        "dedicated_app": dedicated_app,
                        "product": product_name,
                    },
                )

        result = extract_document(
            file_bytes,
            filename=filename,
            format_hint=format_hint,
            chunk_size=chunk_size,
            unmask_tin=unmask_tin,
            watermark=False,
        )
        display_name = _sanitize_display_name(filename or (sample_meta["filename"] if sample_meta else None))
        payload: dict[str, Any] = {
            "status": "ok",
            "product": product_name,
            "zero_retention": True,
            "filename": display_name,
            "byte_size": len(file_bytes),
            **result,
        }
        if sample_meta:
            payload["sample"] = {
                "id": sample_meta["id"],
                "title": sample_meta["title"],
                "badge": sample_meta["badge"],
                "category": sample_meta["category"],
            }
        return payload

    def do_GET(self) -> None:  # noqa: N802
        t0 = time.perf_counter()
        if not self._validate_host_and_origin():
            return
        parsed = urlparse(self.path)
        clean_path = parsed.path.rstrip("/") or "/"

        if clean_path == "/":
            target = (self.server.static_dir / "index.html").resolve()
            if self.server.static_dir not in target.parents or not target.is_file():
                self._send_error_json(HTTPStatus.NOT_FOUND, "not_found", "Workbench UI not found.")
                return
            msix = is_msix_packaged()
            rendered = render_workbench_html(
                target.read_text(encoding="utf-8"),
                csrf_token=self.server.csrf_token,
                msix=msix,
            )
            self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", rendered.encode("utf-8"), cache_control="no-store")
            self._audit_log("GET", clean_path, HTTPStatus.OK, (time.perf_counter() - t0) * 1000.0)
            return

        if clean_path in {"/favicon.ico", "/favicon.svg"}:
            self._serve_static_file("vergedocs-mark.svg", clean_path, t0)
            return

        if clean_path.startswith("/static/"):
            rel = clean_path[len("/static/") :]
            self._serve_static_file(rel, clean_path, t0)
            return

        if clean_path in {"/suite.css", "/suite.js", "/vergedocs-mark.svg"}:
            self._serve_static_file(clean_path.lstrip("/"), clean_path, t0)
            return

        if clean_path == "/api/health":
            msix = is_msix_packaged()
            samples = build_samples_catalog(self.server.corpus_dir, msix_packaged=msix)
            excluded = STORE_EXCLUDED_FORMATS if msix else frozenset()
            native_count = sum(1 for k in NATIVE_FORMATS if k not in excluded)
            adapter_count = sum(1 for k in ADAPTER_FORMATS if k not in excluded)
            payload: dict[str, Any] = {
                "status": "ok",
                "product": "VergeDocs Studio" if msix else PRODUCT_NAME,
                "version": PRODUCT_VERSION,
                "support": SUPPORT_EMAIL,
                "website": WEBSITE_URL,
                "zero_retention": True,
                "msix_packaged": msix,
                "autoload_available": bool(self.server.autoload_file and self.server.autoload_file.is_file()),
                "formats_count": native_count + adapter_count,
                "native_formats_count": native_count,
                "samples_count": sum(1 for s in samples if s["available"]),
            }
            if not msix:
                payload["plans"] = {"solo": "$29 one-time", "team_5_seat": "$79 one-time"}
            self._send_json(HTTPStatus.OK, payload)
            self._audit_log("GET", clean_path, HTTPStatus.OK, (time.perf_counter() - t0) * 1000.0)
            return

        if clean_path == "/api/autoload":
            if not self._validate_csrf():
                self._audit_log("GET", clean_path, HTTPStatus.FORBIDDEN, (time.perf_counter() - t0) * 1000.0)
                return
            target_file = self.server.autoload_file
            if target_file is None or not target_file.is_file():
                self._send_error_json(HTTPStatus.NOT_FOUND, "no_autoload_file", "No file queued for autoload.")
                self._audit_log("GET", clean_path, HTTPStatus.NOT_FOUND, (time.perf_counter() - t0) * 1000.0)
                return
            try:
                file_bytes = target_file.read_bytes()
                if len(file_bytes) > self.server.max_bytes:
                    raise ExtractionError(
                        "payload_too_large",
                        f"File exceeds the {self.server.max_bytes // (1024 * 1024)} MB in-memory preview limit.",
                        status_code=413,
                    )
                payload = self._run_preview(file_bytes, filename=target_file.name)
                self._send_json(HTTPStatus.OK, payload)
                self._audit_log("GET", clean_path, HTTPStatus.OK, (time.perf_counter() - t0) * 1000.0)
            except ExtractionError as exc:
                self._send_error_json(exc.status_code, exc.code, exc.message, details=exc.details)
                self._audit_log("GET", clean_path, exc.status_code, (time.perf_counter() - t0) * 1000.0)
            except Exception:
                self._send_error_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    "internal_error",
                    "Unexpected autoload preview error.",
                )
                self._audit_log("GET", clean_path, HTTPStatus.INTERNAL_SERVER_ERROR, (time.perf_counter() - t0) * 1000.0)
            return

        if clean_path == "/api/formats":
            msix = is_msix_packaged()
            product_name = "VergeDocs Studio" if msix else PRODUCT_NAME
            excluded = STORE_EXCLUDED_FORMATS if msix else None
            engine_fmts = [
                e for e in list_supported_formats() if not (msix and str(e.get("format", "")).lower() in STORE_EXCLUDED_FORMATS)
            ]
            payload = {
                "status": "ok",
                "product": product_name,
                "msix_packaged": msix,
                "top8_formats": build_top8_formats(msix_packaged=msix),
                "engine_formats": engine_fmts,
                "registry_summary": get_19_format_registry_summary(exclude_formats=excluded, product=product_name),
            }
            self._send_json(HTTPStatus.OK, payload)
            self._audit_log("GET", clean_path, HTTPStatus.OK, (time.perf_counter() - t0) * 1000.0)
            return

        if clean_path == "/api/registry":
            msix = is_msix_packaged()
            product_name = "VergeDocs Studio" if msix else PRODUCT_NAME
            excluded = STORE_EXCLUDED_FORMATS if msix else None
            payload = {
                "status": "ok",
                **get_19_format_registry_summary(exclude_formats=excluded, product=product_name),
            }
            self._send_json(HTTPStatus.OK, payload)
            self._audit_log("GET", clean_path, HTTPStatus.OK, (time.perf_counter() - t0) * 1000.0)
            return

        if clean_path == "/api/license":
            try:
                claims = self.server.license_gate.get_claims()
                self._send_json(HTTPStatus.OK, {"status": "ok", "valid": True, "license": claims.to_dict()})
                self._audit_log("GET", clean_path, HTTPStatus.OK, (time.perf_counter() - t0) * 1000.0)
            except SuiteLicenseError as exc:
                self._send_error_json(HTTPStatus.BAD_REQUEST, exc.code, exc.message)
                self._audit_log("GET", clean_path, HTTPStatus.BAD_REQUEST, (time.perf_counter() - t0) * 1000.0)
            return

        if clean_path == "/api/samples":
            msix = is_msix_packaged()
            samples = build_samples_catalog(self.server.corpus_dir, msix_packaged=msix)
            payload = {
                "status": "ok",
                "product": "VergeDocs Studio" if msix else PRODUCT_NAME,
                "msix_packaged": msix,
                "zero_retention": True,
                "samples_count": len(samples),
                "samples": samples,
            }
            self._send_json(HTTPStatus.OK, payload)
            self._audit_log("GET", clean_path, HTTPStatus.OK, (time.perf_counter() - t0) * 1000.0)
            return

        if clean_path.startswith("/api/samples/"):
            msix = is_msix_packaged()
            sample_id = unquote(clean_path[len("/api/samples/") :]).strip()
            query = parse_qs(parsed.query, keep_blank_values=False)
            unmask_tin = _parse_bool(query.get("unmask_tin", [None])[0], False)
            chunk_size_str = query.get("chunk_size", [None])[0]
            try:
                chunk_size = 1500
                if chunk_size_str:
                    chunk_size = max(200, min(32000, int(chunk_size_str)))
                spec, data = resolve_sample(sample_id, self.server.corpus_dir, msix_packaged=msix)
                payload = self._run_preview(
                    data,
                    filename=spec["filename"],
                    format_hint=spec["format"],
                    chunk_size=chunk_size,
                    unmask_tin=unmask_tin,
                    sample_meta=spec,
                )
                self._send_json(HTTPStatus.OK, payload)
                self._audit_log("GET", "/api/samples/:id", HTTPStatus.OK, (time.perf_counter() - t0) * 1000.0)
            except ValueError:
                self._send_error_json(HTTPStatus.BAD_REQUEST, "invalid_chunk_size", "chunk_size must be an integer.")
                self._audit_log("GET", "/api/samples/:id", HTTPStatus.BAD_REQUEST, (time.perf_counter() - t0) * 1000.0)
            except ExtractionError as exc:
                self._send_error_json(exc.status_code, exc.code, exc.message, details=exc.details)
                self._audit_log("GET", "/api/samples/:id", exc.status_code, (time.perf_counter() - t0) * 1000.0)
            except Exception:
                self._send_error_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    "internal_error",
                    "Unexpected preview error.",
                )
                self._audit_log(
                    "GET", "/api/samples/:id", HTTPStatus.INTERNAL_SERVER_ERROR, (time.perf_counter() - t0) * 1000.0
                )
            return

        self._send_error_json(HTTPStatus.NOT_FOUND, "not_found", "Unknown endpoint.")
        self._audit_log("GET", clean_path, HTTPStatus.NOT_FOUND, (time.perf_counter() - t0) * 1000.0)

    def do_POST(self) -> None:  # noqa: N802
        t0 = time.perf_counter()
        if not self._validate_host_and_origin():
            return
        if not self._validate_csrf():
            return
        parsed = urlparse(self.path)
        clean_path = parsed.path.rstrip("/") or "/"

        if clean_path == "/api/license":
            raw_len = self.headers.get("Content-Length", "0")
            try:
                length = int(raw_len)
            except ValueError:
                self._send_error_json(HTTPStatus.BAD_REQUEST, "invalid_content_length", "Invalid Content-Length header.")
                return
            if length <= 0 or length > 64 * 1024:
                self._send_error_json(HTTPStatus.BAD_REQUEST, "invalid_payload", "Invalid license request size.")
                return
            try:
                req = json.loads(self.rfile.read(length).decode("utf-8"))
                token = str(req.get("license_key", "")).strip() if isinstance(req, dict) else ""
                persist = _parse_bool(req.get("persist") if isinstance(req, dict) else False, False)
                claims = self.server.license_gate.activate_token(token, persist=persist)
                self._send_json(HTTPStatus.OK, {"status": "ok", "valid": True, "license": claims.to_dict()})
                self._audit_log("POST", clean_path, HTTPStatus.OK, (time.perf_counter() - t0) * 1000.0)
            except SuiteLicenseError as exc:
                self._send_error_json(HTTPStatus.BAD_REQUEST, exc.code, exc.message)
                self._audit_log("POST", clean_path, HTTPStatus.BAD_REQUEST, (time.perf_counter() - t0) * 1000.0)
            except Exception:
                self._send_error_json(HTTPStatus.BAD_REQUEST, "invalid_json", "Invalid JSON license payload.")
                self._audit_log("POST", clean_path, HTTPStatus.BAD_REQUEST, (time.perf_counter() - t0) * 1000.0)
            return

        if clean_path != "/api/preview":
            self._send_error_json(HTTPStatus.NOT_FOUND, "not_found", "Unknown endpoint.")
            self._audit_log("POST", clean_path, HTTPStatus.NOT_FOUND, (time.perf_counter() - t0) * 1000.0)
            return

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

        if content_length > self.server.max_bytes:
            self._send_error_json(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                "payload_too_large",
                f"File exceeds the {self.server.max_bytes // (1024 * 1024)} MB in-memory preview limit.",
                details={"max_bytes": self.server.max_bytes},
            )
            self._audit_log(
                "POST", clean_path, HTTPStatus.REQUEST_ENTITY_TOO_LARGE, (time.perf_counter() - t0) * 1000.0
            )
            return

        body = self.rfile.read(content_length)
        query = parse_qs(parsed.query, keep_blank_values=False)

        content_type = self.headers.get("Content-Type", "")
        filename: str | None = self.headers.get("X-Filename") or query.get("filename", [None])[0]
        format_hint: str | None = self.headers.get("X-Format") or query.get("format", [None])[0]
        unmask_tin = _parse_bool(self.headers.get("X-Unmask-Tin") or query.get("unmask_tin", [None])[0], False)
        chunk_size_str: Any = self.headers.get("X-Chunk-Size") or query.get("chunk_size", [None])[0]

        file_bytes: bytes | None = body
        sample_meta: dict[str, str] | None = None

        try:
            ctype_lower = content_type.lower()
            if ctype_lower.startswith("multipart/form-data"):
                file_bytes, mp_filename, fields = parse_multipart_form(content_type, body)
                if mp_filename:
                    filename = mp_filename
                if "format" in fields and not format_hint:
                    format_hint = fields["format"]
                if "unmask_tin" in fields:
                    unmask_tin = _parse_bool(fields["unmask_tin"], unmask_tin)
                if "chunk_size" in fields:
                    chunk_size_str = fields["chunk_size"]
            elif ctype_lower.startswith("application/json"):
                try:
                    req_json = json.loads(body.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise ExtractionError("invalid_json", "Request body is not valid JSON.", status_code=400) from exc
                if not isinstance(req_json, dict) or not req_json.get("sample"):
                    raise ExtractionError(
                        "missing_sample",
                        "JSON preview requests must specify a 'sample' identifier.",
                        status_code=400,
                    )
                sample_meta, file_bytes = resolve_sample(
                    str(req_json["sample"]),
                    self.server.corpus_dir,
                    msix_packaged=is_msix_packaged(),
                )
                filename = sample_meta["filename"]
                format_hint = sample_meta["format"]
                if "unmask_tin" in req_json:
                    unmask_tin = _parse_bool(req_json["unmask_tin"], unmask_tin)
                if "chunk_size" in req_json:
                    chunk_size_str = req_json["chunk_size"]

            if not file_bytes:
                raise ExtractionError("missing_file", "No file bytes were received in the request.", status_code=400)

            chunk_size = 1500
            if chunk_size_str is not None and str(chunk_size_str).strip():
                try:
                    chunk_size = max(200, min(32000, int(chunk_size_str)))
                except (ValueError, TypeError) as exc:
                    raise ExtractionError("invalid_chunk_size", "chunk_size must be an integer.", status_code=400) from exc

            payload = self._run_preview(
                file_bytes,
                filename=filename,
                format_hint=format_hint,
                chunk_size=chunk_size,
                unmask_tin=unmask_tin,
                sample_meta=sample_meta,
            )
            self._send_json(HTTPStatus.OK, payload)
            self._audit_log("POST", clean_path, HTTPStatus.OK, (time.perf_counter() - t0) * 1000.0)
        except ExtractionError as exc:
            self._send_error_json(exc.status_code, exc.code, exc.message, details=exc.details)
            self._audit_log("POST", clean_path, exc.status_code, (time.perf_counter() - t0) * 1000.0)
        except Exception:
            self._send_error_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                "internal_error",
                "Unexpected preview extraction error.",
            )
            self._audit_log(
                "POST", clean_path, HTTPStatus.INTERNAL_SERVER_ERROR, (time.perf_counter() - t0) * 1000.0
            )


def create_server(
    host: str = "127.0.0.1",
    port: int = 8085,
    *,
    static_dir: Path | None = None,
    corpus_dir: Path | None = None,
    max_bytes: int | None = None,
    quiet_logs: bool = False,
    public_key: bytes | str | None = None,
    use_stored_license: bool = True,
    store_path: Path | None = None,
    autoload_file: Path | None = None,
) -> VergeDocsSuiteServer:
    """Create a configured VergeDocsSuiteServer instance."""
    return VergeDocsSuiteServer(
        (host, port),
        static_dir=static_dir,
        corpus_dir=corpus_dir,
        max_bytes=max_bytes,
        quiet_logs=quiet_logs,
        public_key=public_key,
        use_stored_license=use_stored_license,
        store_path=store_path,
        autoload_file=autoload_file,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vergedocs-suite",
        description="VergeDocs Suite — Zero-retention local commercial document viewer & batch exporter.",
        epilog="© 2026 VergeDocs · https://vergedocs.com · support@vergedocs.com",
    )
    parser.add_argument("--version", action="version", version=f"{PRODUCT_NAME} {PRODUCT_VERSION}")
    sub = parser.add_subparsers(dest="command")

    p_serve = sub.add_parser("serve", help="Start the local VergeDocs Suite web workbench (default).")
    p_serve.add_argument("--host", default=os.environ.get("VERGEDOCS_SUITE_HOST", "127.0.0.1"))
    p_serve.add_argument("--port", type=int, default=int(os.environ.get("VERGEDOCS_SUITE_PORT", "8085")))

    p_formats = sub.add_parser("formats", help="Print the 19-format extraction registry summary as JSON.")
    p_formats.add_argument("--json", action="store_true", default=True, help="Output JSON (default).")

    p_batch = sub.add_parser("batch-export", help="Batch-extract a directory to Markdown, CSV, JSON, and HTML.")
    p_batch.add_argument("input_dir", type=Path, help="Input directory of documents.")
    p_batch.add_argument("output_dir", type=Path, help="Output directory for exported artifacts.")
    p_batch.add_argument(
        "--formats",
        default=",".join(SUPPORTED_EXPORT_FORMATS),
        help="Comma-separated export formats (md,csv,json,html).",
    )
    p_batch.add_argument("--license", default=None, help="Optional offline Ed25519 license key or file.")
    p_batch.add_argument("--public-key", default=None, help="Optional Ed25519 public key override.")
    p_batch.add_argument("--json", action="store_true", help="Print batch summary as JSON.")

    p_lic = sub.add_parser("verify-license", help="Offline-verify a VergeDocs Suite Ed25519 license key.")
    p_lic.add_argument("--key", required=True, help="License token (vd_suite_v1.<payload>.<sig>).")
    p_lic.add_argument("--public-key", default=None, help="Optional Ed25519 public key override.")

    return parser


def _normalize_dash_flag_values(raw_argv: list[str]) -> list[str]:
    """Rewrite `--key/-flag` pairs to `--key=-flag` so base64url values starting with '-' work."""
    out: list[str] = []
    value_flags = {"--key", "--public-key", "--license"}
    i = 0
    while i < len(raw_argv):
        tok = raw_argv[i]
        if tok in value_flags and i + 1 < len(raw_argv):
            out.append(f"{tok}={raw_argv[i + 1]}")
            i += 2
            continue
        out.append(tok)
        i += 1
    return out


def _launch_desktop_workbench(
    *,
    host: str = "127.0.0.1",
    port: int = 0,
    autoload_file: Path | None = None,
    open_browser: bool = True,
    prefer_gui_window: bool = False,
) -> int:
    """Start local workbench on an ephemeral free port and open the UI in the default browser."""
    server = create_server(
        host=host,
        port=port,
        quiet_logs=(sys.stderr is None),
        autoload_file=autoload_file,
    )
    bound_port = int(server.server_address[1])
    base_url = f"http://{host}:{bound_port}/"
    launch_url = f"{base_url}?autoload=1" if autoload_file is not None else base_url

    def _handle_shutdown(_signum: int, _frame: Any) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _handle_shutdown)
        except (ValueError, OSError):
            pass

    if sys.stderr is not None:
        sys.stderr.write(
            f"[vergedocs-suite] starting product=\"{PRODUCT_NAME}\" version={PRODUCT_VERSION} "
            f"url={launch_url} zero_retention=true\n"
        )
        sys.stderr.flush()

    no_browser = os.environ.get("VERGEDOCS_NO_BROWSER", "").strip().lower() in {"1", "true", "yes"}
    if open_browser and not no_browser:
        threading.Timer(0.25, lambda: webbrowser.open(launch_url)).start()

    auto_exit_ms_raw = os.environ.get("VERGEDOCS_AUTO_EXIT_MS", "").strip()
    auto_exit_ms = int(auto_exit_ms_raw) if auto_exit_ms_raw.isdigit() else 0

    if prefer_gui_window or sys.stdout is None:
        try:
            from gui_launcher import run_status_window

            return run_status_window(
                server,
                launch_url=launch_url,
                autoload_file=autoload_file,
                auto_exit_ms=auto_exit_ms,
            )
        except Exception:
            pass

    if auto_exit_ms > 0:
        threading.Timer(auto_exit_ms / 1000.0, server.shutdown).start()

    try:
        server.serve_forever()
    finally:
        server.server_close()
    return 0


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)

    # Zero-arg desktop launch OR single file-path double-click association launch (zero rc=2 crashes)
    if not raw_argv:
        return _launch_desktop_workbench(host="127.0.0.1", port=0, autoload_file=None, open_browser=True)

    known_commands = {"serve", "formats", "batch-export", "verify-license"}
    if len(raw_argv) == 1 and not raw_argv[0].startswith("-") and raw_argv[0] not in known_commands:
        candidate = Path(raw_argv[0])
        if candidate.is_file():
            return _launch_desktop_workbench(
                host="127.0.0.1",
                port=0,
                autoload_file=candidate.resolve(),
                open_browser=True,
            )

    parser = build_parser()
    norm_argv = _normalize_dash_flag_values(raw_argv)
    args = parser.parse_args(norm_argv)

    if args.command == "formats":
        print(json.dumps(get_19_format_registry_summary(), indent=2))
        return 0

    if args.command == "verify-license":
        try:
            claims = verify_license(args.key, public_key=args.public_key)
            print(json.dumps({"valid": True, "license": claims.to_dict()}, indent=2))
            return 0
        except SuiteLicenseError as exc:
            print(json.dumps({"valid": False, "code": exc.code, "error": exc.message}, indent=2))
            return 2

    if args.command == "batch-export":
        gate = SuiteLicenseGate(
            license_token=args.license,
            public_key=args.public_key,
            use_stored_license=True,
        )
        try:
            gate.get_claims()
        except SuiteLicenseError as exc:
            print(json.dumps({"error_code": exc.code, "error": exc.message}, indent=2), file=sys.stderr)
            return 2
        fmts = [f.strip() for f in str(args.formats).split(",") if f.strip()]
        res = export_directory(args.input_dir, args.output_dir, formats=fmts, license_gate=gate)
        if args.json:
            print(json.dumps(res.to_dict(), indent=2))
        else:
            print(f"Exported {res.exported_count}/{res.total_discovered} file(s) to {res.output_dir}")
        return 0 if res.error_count == 0 else 1

    host = getattr(args, "host", os.environ.get("VERGEDOCS_SUITE_HOST", "127.0.0.1"))
    port = int(getattr(args, "port", int(os.environ.get("VERGEDOCS_SUITE_PORT", "8085"))))
    return _launch_desktop_workbench(host=host, port=port, autoload_file=None, open_browser=False)


if __name__ == "__main__":
    raise SystemExit(main())
