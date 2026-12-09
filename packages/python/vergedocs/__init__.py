"""VergeDocs — Deterministic, Zero-Dependency Document Extraction SDK, CLI & MCP Server.

Extract structured RAG-ready Markdown, tables, metadata, and deterministic chunks
100% locally offline with zero external runtime dependencies.

Copyright (c) 2026 VergeDocs — https://vergedocs.com
"""

from __future__ import annotations

from vergedocs.extractors import (
    ENTERPRISE_FORMATS,
    FORMAT_ALIASES,
    NATIVE_FORMATS,
    EnterpriseFormatError,
    ExtractionError,
    UnsupportedFormatError,
    build_chunks,
    detect_format,
    extract_csv,
    extract_document,
    extract_docx,
    extract_eml,
    extract_file,
    extract_fire,
    extract_mbox,
    extract_odp,
    extract_ods,
    extract_odt,
    extract_rtf,
    extract_vsdx,
    extract_xer,
    extract_xlsx,
    extract_xps,
    list_formats,
    list_supported_formats,
)

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "ENTERPRISE_FORMATS",
    "FORMAT_ALIASES",
    "NATIVE_FORMATS",
    "EnterpriseFormatError",
    "ExtractionError",
    "UnsupportedFormatError",
    "build_chunks",
    "detect_format",
    "extract_csv",
    "extract_document",
    "extract_docx",
    "extract_eml",
    "extract_file",
    "extract_fire",
    "extract_mbox",
    "extract_odp",
    "extract_ods",
    "extract_odt",
    "extract_rtf",
    "extract_vsdx",
    "extract_xer",
    "extract_xlsx",
    "extract_xps",
    "list_formats",
    "list_supported_formats",
]
