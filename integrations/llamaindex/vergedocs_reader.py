"""LlamaIndex-compatible document reader for VergeDocs.

Drop-in reader compatible with ``llama_index.core.readers.base.BaseReader`` and
``SimpleDirectoryReader(file_extractor={...})``. Supports:

  1. 100% local, zero-dependency extraction via the ``vergedocs`` Python package
     (13 native enterprise formats: .xer, .vsdx, IRS FIRE 1099, .ods/.odt/.odp,
     .rtf, .eml/.mbox, .docx, .xlsx, .csv/.tsv, .xps).
  2. Remote HTTP extraction via self-hosted **VergeDocs Airgap**
     (``http://localhost:8080``) or **VergeDocs Cloud API**
     (``https://api.vergedocs.com``) for all 19 formats including ``.mpp``,
     ``.pub``, ``.mdb``/``.accdb``, ``.wpd``, and ``.pst``.
  3. Chunk-per-Document mode (``mode="chunks"``) or single-Document mode
     (``mode="single"``).

Zero mandatory dependencies: if ``llama_index.core`` is installed,
``VergeDocsReader`` subclasses ``BaseReader`` and returns native LlamaIndex
``Document`` objects. Otherwise it returns a duck-typed
``@dataclass Document(text, metadata, doc_id)`` with ``id_`` and ``get_content()``.

Copyright (c) 2026 VergeDocs — https://vergedocs.com
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from os import PathLike
from pathlib import Path
from typing import Any, Iterable, Literal

DEFAULT_CLOUD_API_URL = "https://api.vergedocs.com"

try:
    from llama_index.core.readers.base import BaseReader as _BaseReader
    from llama_index.core.schema import Document as _LlamaDocument

    HAS_LLAMAINDEX = True
except ImportError:  # pragma: no cover - exercised when llama_index.core is absent
    HAS_LLAMAINDEX = False

    class _BaseReader:  # type: ignore[no-redef]
        """Minimal duck-typed fallback matching llama_index.core.readers.base.BaseReader."""

        def load_data(self, *args: Any, **kwargs: Any) -> list[Any]:
            raise NotImplementedError

        def lazy_load_data(self, *args: Any, **kwargs: Any) -> Iterable[Any]:
            return iter(self.load_data(*args, **kwargs))

    @dataclass
    class _FallbackDocument:
        """Zero-dependency fallback matching llama_index.core.schema.Document."""

        text: str
        metadata: dict[str, Any] = field(default_factory=dict)
        doc_id: str | None = None

        @property
        def id_(self) -> str | None:
            return self.doc_id

        @id_.setter
        def id_(self, value: str | None) -> None:
            self.doc_id = value

        def get_content(self) -> str:
            return self.text

    _LlamaDocument = _FallbackDocument  # type: ignore[misc, assignment]

Document = _LlamaDocument


class VergeDocsReaderError(RuntimeError):
    """Raised when local or remote VergeDocs extraction fails."""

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


def _make_document(*, text: str, metadata: dict[str, Any], doc_id: str) -> Document:
    if HAS_LLAMAINDEX:
        return Document(text=text, metadata=metadata, id_=doc_id)
    return Document(text=text, metadata=metadata, doc_id=doc_id)


def _extract_via_http(
    file_path: Path,
    *,
    api_url: str,
    api_key: str | None = None,
    format_hint: str | None = None,
    chunk_size: int = 1500,
    unmask_tin: bool = False,
    timeout: float = 60.0,
) -> dict[str, Any]:
    """Send raw file bytes to VergeDocs Airgap or Cloud API ``POST /v1/extract``."""
    data = file_path.read_bytes()
    endpoint = f"{api_url.rstrip('/')}/v1/extract"

    headers: dict[str, str] = {
        "Content-Type": "application/octet-stream",
        "Content-Length": str(len(data)),
        "X-Filename": file_path.name,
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
        raise VergeDocsReaderError(
            err_msg,
            code=err_code,
            status_code=exc.code,
            details=err_details,
        ) from exc
    except urllib.error.URLError as exc:
        raise VergeDocsReaderError(
            f"Failed to connect to VergeDocs endpoint ({endpoint}): {exc.reason}",
            code="network_error",
            status_code=502,
        ) from exc

    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise VergeDocsReaderError(
            f"Non-JSON response from VergeDocs endpoint (HTTP {status}).",
            code="invalid_response",
            status_code=status,
        ) from exc

    if not isinstance(payload, dict) or payload.get("status") == "error":
        err_obj = payload.get("error", {}) if isinstance(payload, dict) else {}
        raise VergeDocsReaderError(
            str(err_obj.get("message") or "VergeDocs API returned an error response."),
            code=str(err_obj.get("code") or "api_error"),
            status_code=status,
            details=err_obj.get("details") if isinstance(err_obj.get("details"), dict) else {},
        )

    return payload


def _extract_locally(
    file_path: Path,
    *,
    format_hint: str | None = None,
    chunk_size: int = 1500,
    unmask_tin: bool = False,
) -> dict[str, Any]:
    """Extract a local file offline using the zero-dependency ``vergedocs`` package."""
    try:
        from vergedocs import extract_file
    except ImportError as exc:
        raise VergeDocsReaderError(
            "Local extraction requires the `vergedocs` package (`pip install vergedocs`), "
            "or pass `api_url` to connect to VergeDocs Airgap / Cloud API.",
            code="missing_vergedocs_package",
        ) from exc

    return extract_file(
        file_path,
        format_hint=format_hint,
        chunk_size=chunk_size,
        unmask_tin=unmask_tin,
    )


class VergeDocsReader(_BaseReader):
    """LlamaIndex ``BaseReader`` for legacy enterprise documents powered by VergeDocs.

    Example:
        >>> from vergedocs_reader import VergeDocsReader
        >>> reader = VergeDocsReader()
        >>> docs = reader.load_data("network_architecture.vsdx")

    Single-document mode:
        >>> reader = VergeDocsReader(mode="single")
        >>> docs = reader.load_data("construction_schedule.xer")
    """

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
    ) -> None:
        if mode not in ("chunks", "single"):
            raise ValueError(f"Unsupported mode '{mode}'. Expected 'chunks' or 'single'.")

        self.mode = mode
        self.format_hint = format_hint
        self.chunk_size = max(200, int(chunk_size))
        self.unmask_tin = bool(unmask_tin)
        self.timeout = float(timeout)

        resolved_url = os.environ.get("VERGEDOCS_URL", "") if api_url is None else api_url
        resolved_key = os.environ.get("VERGEDOCS_API_KEY", "") if api_key is None else api_key
        self.api_url: str | None = resolved_url.strip() or None
        self.api_key: str | None = resolved_key.strip() or None
        if self.api_key and not self.api_url:
            self.api_url = DEFAULT_CLOUD_API_URL

    def _extract(
        self,
        file_path: Path,
        *,
        format_hint: str | None,
        chunk_size: int,
        unmask_tin: bool,
    ) -> dict[str, Any]:
        if not file_path.is_file():
            raise FileNotFoundError(f"File not found: {file_path}")

        if self.api_url:
            return _extract_via_http(
                file_path,
                api_url=self.api_url,
                api_key=self.api_key,
                format_hint=format_hint,
                chunk_size=chunk_size,
                unmask_tin=unmask_tin,
                timeout=self.timeout,
            )

        return _extract_locally(
            file_path,
            format_hint=format_hint,
            chunk_size=chunk_size,
            unmask_tin=unmask_tin,
        )

    def lazy_load_data(
        self,
        file: str | PathLike[str],
        extra_info: dict[str, Any] | None = None,
        *,
        mode: Literal["chunks", "single"] | None = None,
        format_hint: str | None = None,
        chunk_size: int | None = None,
        unmask_tin: bool | None = None,
    ) -> Iterable[Document]:
        """Lazily extract a file and yield LlamaIndex ``Document`` objects."""
        effective_mode = mode or self.mode
        if effective_mode not in ("chunks", "single"):
            raise ValueError(f"Unsupported mode '{effective_mode}'. Expected 'chunks' or 'single'.")

        file_path = Path(file)
        effective_format = self.format_hint if format_hint is None else format_hint
        effective_chunk_size = self.chunk_size if chunk_size is None else max(200, int(chunk_size))
        effective_unmask = self.unmask_tin if unmask_tin is None else bool(unmask_tin)

        result = self._extract(
            file_path,
            format_hint=effective_format,
            chunk_size=effective_chunk_size,
            unmask_tin=effective_unmask,
        )

        tables = result.get("tables") or []
        chunks = result.get("chunks") or []
        doc_meta = dict(result.get("metadata") or {})

        base_metadata: dict[str, Any] = {
            "source": str(file_path),
            "filename": file_path.name,
            "format": result.get("format", ""),
            "media_type": result.get("media_type", ""),
            "engine": result.get("engine", ""),
            "elapsed_ms": result.get("elapsed_ms", 0.0),
            "table_count": len(tables),
            "chunk_count": len(chunks),
            "document_metadata": doc_meta,
        }
        if extra_info:
            base_metadata.update(extra_info)

        if effective_mode == "single" or not chunks:
            yield _make_document(
                text=str(result.get("markdown") or ""),
                metadata=base_metadata,
                doc_id=file_path.name,
            )
            return

        for idx, chunk in enumerate(chunks):
            chunk_text = str(chunk.get("text") or "")
            chunk_id = str(chunk.get("id") or f"chunk_{idx + 1:04d}")
            chunk_meta = {
                **base_metadata,
                "chunk_id": chunk_id,
                "chunk_index": chunk.get("index", idx),
                "section": chunk.get("section", "Document"),
                "char_count": chunk.get("char_count", len(chunk_text)),
            }
            yield _make_document(
                text=chunk_text,
                metadata=chunk_meta,
                doc_id=f"{file_path.name}#{chunk_id}",
            )

    def load_data(
        self,
        file: str | PathLike[str],
        extra_info: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> list[Document]:
        """Extract ``file`` and return a list of LlamaIndex ``Document`` objects."""
        return list(self.lazy_load_data(file, extra_info=extra_info, **kwargs))


__all__ = [
    "DEFAULT_CLOUD_API_URL",
    "Document",
    "HAS_LLAMAINDEX",
    "VergeDocsReader",
    "VergeDocsReaderError",
]
