"""Haystack v2 ``@component`` converter for VergeDocs.

Drop-in Haystack v2 pipeline component that extracts legacy enterprise files
into normalized Haystack Document dictionaries (or ``haystack.Document`` objects)
with deterministic provenance metadata:

  1. 100% local, zero-dependency extraction via the ``vergedocs`` Python package
     (13 native enterprise formats: .xer, .vsdx, IRS FIRE 1099, .ods/.odt/.odp,
     .rtf, .eml/.mbox, .docx, .xlsx, .csv/.tsv, .xps).
  2. Remote HTTP extraction via self-hosted **VergeDocs Airgap**
     (``http://localhost:8080``) or **VergeDocs Cloud API**
     (``https://api.vergedocs.com``) for all 19 formats including ``.mpp``,
     ``.pub``, ``.mdb``/``.accdb``, ``.wpd``, and ``.pst``.

Zero mandatory dependencies: if ``haystack-ai`` is installed, ``component``
uses ``haystack.component`` directly. Otherwise it provides a clean duck-typed
``@component`` / ``@component.output_types`` decorator and ``Document``
fallback.

Copyright (c) 2026 VergeDocs — https://vergedocs.com
"""

from __future__ import annotations

import hashlib
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from os import PathLike
from pathlib import Path
from typing import Any, Callable, Literal, Sequence

DEFAULT_CLOUD_API_URL = "https://api.vergedocs.com"

try:
    from haystack import Document as _HaystackDocument  # type: ignore[import-not-found]
    from haystack import component as _haystack_component  # type: ignore[import-not-found]

    HAS_HAYSTACK = True
except ImportError:  # pragma: no cover - exercised when haystack-ai is absent
    HAS_HAYSTACK = False

    @dataclass
    class _FallbackDocument:
        """Zero-dependency fallback matching haystack.Document."""

        content: str
        meta: dict[str, Any] = field(default_factory=dict)
        id: str | None = None

        def to_dict(self, flatten: bool = True) -> dict[str, Any]:
            if flatten:
                return {"id": self.id, "content": self.content, **self.meta}
            return {"id": self.id, "content": self.content, "meta": dict(self.meta)}

    def _output_types(**types: Any) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        def _decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
            setattr(fn, "__haystack_output_types__", types)
            return fn

        return _decorator

    def _component_decorator(cls: type[Any]) -> type[Any]:
        setattr(cls, "__haystack_component__", True)
        return cls

    _component_decorator.output_types = _output_types  # type: ignore[attr-defined]
    _haystack_component = _component_decorator
    _HaystackDocument = _FallbackDocument  # type: ignore[misc, assignment]


component = _haystack_component
Document = _HaystackDocument


class VergeDocsConverterError(RuntimeError):
    """Raised when local or remote VergeDocs conversion fails."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "extraction_error",
        status_code: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code
        self.details = details or {}


def _extract_via_http(
    data: bytes,
    filename: str,
    *,
    api_url: str,
    api_key: str | None = None,
    format_hint: str | None = None,
    chunk_size: int = 1500,
    unmask_tin: bool = False,
    timeout: float = 60.0,
) -> dict[str, Any]:
    """Send raw file bytes to VergeDocs Airgap or Cloud API ``POST /v1/extract``."""
    endpoint = f"{api_url.rstrip('/')}/v1/extract"

    headers: dict[str, str] = {
        "Content-Type": "application/octet-stream",
        "Content-Length": str(len(data)),
        "X-Filename": filename,
        "X-Chunk-Size": str(int(chunk_size)),
        "Accept": "application/json",
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    if format_hint:
        headers["X-Format"] = str(format_hint)
    if unmask_tin:
        headers["X-Unmask-Tin"] = "true"

    req = urllib.request.Request(endpoint, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw_body = resp.read().decode("utf-8")
            status = getattr(resp, "status", 200)
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        err_code = "api_error"
        err_msg = f"VergeDocs API returned HTTP {exc.code}."
        err_details: dict[str, Any] = {}
        try:
            parsed = json.loads(err_body)
            err_obj = parsed.get("error") if isinstance(parsed, dict) else None
            if isinstance(err_obj, dict):
                err_code = str(err_obj.get("code") or err_code)
                err_msg = str(err_obj.get("message") or err_msg)
                if isinstance(err_obj.get("details"), dict):
                    err_details = err_obj["details"]
        except json.JSONDecodeError:
            if err_body.strip():
                err_msg = f"{err_msg} {err_body.strip()}"
        raise VergeDocsConverterError(
            err_msg,
            code=err_code,
            status_code=exc.code,
            details=err_details,
        ) from exc
    except urllib.error.URLError as exc:
        raise VergeDocsConverterError(
            f"Failed to connect to VergeDocs endpoint ({endpoint}): {exc.reason}",
            code="network_error",
            status_code=502,
        ) from exc

    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise VergeDocsConverterError(
            f"Non-JSON response from VergeDocs endpoint (HTTP {status}).",
            code="invalid_response",
            status_code=status,
        ) from exc

    if not isinstance(payload, dict) or payload.get("status") == "error":
        err_obj = payload.get("error", {}) if isinstance(payload, dict) else {}
        raise VergeDocsConverterError(
            str(err_obj.get("message") or "VergeDocs API returned an error response."),
            code=str(err_obj.get("code") or "api_error"),
            status_code=status,
            details=err_obj.get("details") if isinstance(err_obj.get("details"), dict) else {},
        )

    return payload


def _extract_locally(
    data: bytes,
    filename: str,
    *,
    format_hint: str | None = None,
    chunk_size: int = 1500,
    unmask_tin: bool = False,
) -> dict[str, Any]:
    """Extract raw bytes offline using the zero-dependency ``vergedocs`` package."""
    try:
        from vergedocs import extract_document
    except ImportError as exc:
        raise VergeDocsConverterError(
            "Local conversion requires the `vergedocs` package (`pip install vergedocs`), "
            "or pass `api_url` to connect to VergeDocs Airgap / Cloud API.",
            code="missing_vergedocs_package",
        ) from exc

    return extract_document(
        data,
        filename=filename,
        format_hint=format_hint,
        chunk_size=chunk_size,
        unmask_tin=unmask_tin,
    )


def _normalize_meta_list(
    sources_count: int,
    meta: dict[str, Any] | list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    if meta is None:
        return [{} for _ in range(sources_count)]
    if isinstance(meta, dict):
        return [dict(meta) for _ in range(sources_count)]
    if isinstance(meta, list):
        if len(meta) != sources_count:
            raise ValueError(
                f"Length of meta list ({len(meta)}) must match length of sources ({sources_count})."
            )
        return [dict(item or {}) for item in meta]
    raise TypeError("meta must be a dict, a list of dicts, or None.")


@component
class VergeDocsConverter:
    """Haystack v2 ``@component`` converter emitting normalized Document dicts with provenance."""

    def __init__(
        self,
        *,
        mode: Literal["chunks", "single"] = "chunks",
        format_hint: str | None = None,
        chunk_size: int = 1500,
        unmask_tin: bool = False,
        api_url: str | None = None,
        api_key: str | None = None,
        timeout: float = 60.0,
        as_documents: bool = False,
    ) -> None:
        if mode not in ("chunks", "single"):
            raise ValueError(f"Unsupported mode '{mode}'. Expected 'chunks' or 'single'.")

        self.mode: Literal["chunks", "single"] = mode
        self.format_hint = format_hint
        self.chunk_size = max(200, min(32000, int(chunk_size)))
        self.unmask_tin = bool(unmask_tin)
        self.timeout = float(timeout)
        self.as_documents = bool(as_documents)

        resolved_url = os.environ.get("VERGEDOCS_URL", "") if api_url is None else api_url
        resolved_key = os.environ.get("VERGEDOCS_API_KEY", "") if api_key is None else api_key
        self.api_url: str | None = resolved_url.strip() or None
        self.api_key: str | None = resolved_key.strip() or None
        if self.api_key and not self.api_url:
            self.api_url = DEFAULT_CLOUD_API_URL

    def _read_source(self, source: Any) -> tuple[bytes, str, str, dict[str, Any]]:
        """Normalize file paths or Haystack ByteStream-like objects."""
        if isinstance(source, (str, PathLike)):
            path = Path(source)
            if not path.is_file():
                raise FileNotFoundError(f"File not found: {path}")
            return path.read_bytes(), path.name, str(path), {}

        if hasattr(source, "data"):
            data = bytes(getattr(source, "data"))
            bs_meta = dict(getattr(source, "meta", None) or {})
            source_path = str(bs_meta.get("file_path") or bs_meta.get("source") or bs_meta.get("filename") or "document.bin")
            filename = Path(source_path).name or "document.bin"
            return data, filename, source_path, bs_meta

        raise TypeError(f"Unsupported source type: {type(source).__name__}")

    def _build_normalized_docs(
        self,
        *,
        data: bytes,
        filename: str,
        source_path: str,
        source_meta: dict[str, Any],
        caller_meta: dict[str, Any],
        result: dict[str, Any],
        extraction_mode: str,
    ) -> list[Any]:
        file_sha256 = hashlib.sha256(data).hexdigest()
        extracted_at = datetime.now(timezone.utc).isoformat()
        tables = list(result.get("tables") or [])
        chunks = list(result.get("chunks") or [])
        doc_meta = dict(result.get("metadata") or {})
        fmt = str(result.get("format") or "")
        media_type = str(result.get("media_type") or "")
        engine = str(result.get("engine") or "")

        shared_meta: dict[str, Any] = {
            **source_meta,
            **caller_meta,
            "source": source_path,
            "file_path": source_path,
            "filename": filename,
            "format": fmt,
            "media_type": media_type,
            "engine": engine,
            "elapsed_ms": result.get("elapsed_ms", 0.0),
            "table_count": len(tables),
            "chunk_count": len(chunks),
            "document_metadata": doc_meta,
        }

        emitted: list[Any] = []
        if self.mode == "single" or not chunks:
            doc_id = f"{file_sha256[:16]}#full"
            provenance = {
                "source_path": source_path,
                "filename": filename,
                "sha256": file_sha256,
                "byte_size": len(data),
                "format": fmt,
                "engine": engine,
                "extraction_mode": extraction_mode,
                "extracted_at": extracted_at,
                "chunk_id": "full",
                "chunk_index": 0,
                "section": "Document",
            }
            meta = {**shared_meta, "provenance": provenance}
            content = str(result.get("markdown") or "")
            emitted.append(self._format_output(doc_id=doc_id, content=content, meta=meta))
            return emitted

        for idx, chunk in enumerate(chunks):
            chunk_text = str(chunk.get("text") or "")
            chunk_id = str(chunk.get("id") or f"chunk_{idx + 1:04d}")
            chunk_index = int(chunk.get("index", idx))
            section = str(chunk.get("section") or "Document")
            doc_id = f"{file_sha256[:16]}#{chunk_id}"
            provenance = {
                "source_path": source_path,
                "filename": filename,
                "sha256": file_sha256,
                "byte_size": len(data),
                "format": fmt,
                "engine": engine,
                "extraction_mode": extraction_mode,
                "extracted_at": extracted_at,
                "chunk_id": chunk_id,
                "chunk_index": chunk_index,
                "section": section,
            }
            meta = {
                **shared_meta,
                "chunk_id": chunk_id,
                "chunk_index": chunk_index,
                "section": section,
                "char_count": int(chunk.get("char_count", len(chunk_text))),
                "provenance": provenance,
            }
            emitted.append(self._format_output(doc_id=doc_id, content=chunk_text, meta=meta))

        return emitted

    def _format_output(self, *, doc_id: str, content: str, meta: dict[str, Any]) -> Any:
        if self.as_documents:
            return Document(id=doc_id, content=content, meta=meta)
        return {"id": doc_id, "content": content, "meta": meta}

    @component.output_types(documents=list[dict[str, Any]])
    def run(
        self,
        sources: Sequence[str | PathLike[str] | Any],
        meta: dict[str, Any] | list[dict[str, Any]] | None = None,
    ) -> dict[str, list[Any]]:
        """Convert ``sources`` into normalized Haystack Document dicts with provenance metadata."""
        source_list = list(sources)
        meta_list = _normalize_meta_list(len(source_list), meta)
        documents: list[Any] = []

        for source, caller_meta in zip(source_list, meta_list):
            data, filename, source_path, source_meta = self._read_source(source)
            if self.api_url:
                result = _extract_via_http(
                    data,
                    filename,
                    api_url=self.api_url,
                    api_key=self.api_key,
                    format_hint=self.format_hint,
                    chunk_size=self.chunk_size,
                    unmask_tin=self.unmask_tin,
                    timeout=self.timeout,
                )
                extraction_mode = "airgap_http"
            else:
                result = _extract_locally(
                    data,
                    filename,
                    format_hint=self.format_hint,
                    chunk_size=self.chunk_size,
                    unmask_tin=self.unmask_tin,
                )
                extraction_mode = "local"

            documents.extend(
                self._build_normalized_docs(
                    data=data,
                    filename=filename,
                    source_path=source_path,
                    source_meta=source_meta,
                    caller_meta=caller_meta,
                    result=result,
                    extraction_mode=extraction_mode,
                )
            )

        return {"documents": documents}


__all__ = [
    "DEFAULT_CLOUD_API_URL",
    "Document",
    "HAS_HAYSTACK",
    "VergeDocsConverter",
    "VergeDocsConverterError",
    "component",
]
