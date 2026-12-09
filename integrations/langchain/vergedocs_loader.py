"""LangChain-compatible document loader for VergeDocs.

Drop-in loader supporting both:
  1. 100% local, zero-dependency extraction via the ``vergedocs`` Python package
     (13 native enterprise formats: .xer, .vsdx, IRS FIRE 1099, .ods/.odt/.odp,
     .rtf, .eml/.mbox, .docx, .xlsx, .csv/.tsv, .xps).
  2. Remote HTTP extraction via self-hosted **VergeDocs Airgap**
     (``http://localhost:8080``) or **VergeDocs Cloud API**
     (``https://api.vergedocs.com``) for all 19 formats including ``.mpp``,
     ``.pub``, ``.mdb``/``.accdb``, ``.wpd``, and ``.pst``.

Zero mandatory dependencies: if ``langchain_core`` is installed, ``VergeDocsLoader``
subclasses ``langchain_core.document_loaders.BaseLoader`` and yields native
``langchain_core.documents.Document`` instances. Otherwise it yields a duck-typed
``@dataclass Document(page_content, metadata)`` with an identical interface.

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
from typing import Any, Iterator, Literal, Sequence

DEFAULT_CLOUD_API_URL = "https://api.vergedocs.com"

try:
    from langchain_core.document_loaders import BaseLoader as _BaseLoader
    from langchain_core.documents import Document as _LangChainDocument

    HAS_LANGCHAIN = True
except ImportError:  # pragma: no cover - exercised when langchain_core is absent
    HAS_LANGCHAIN = False

    class _BaseLoader:  # type: ignore[no-redef]
        """Minimal duck-typed fallback matching langchain_core.document_loaders.BaseLoader."""

        def lazy_load(self) -> Iterator[Any]:
            raise NotImplementedError

        def load(self) -> list[Any]:
            return list(self.lazy_load())

    @dataclass
    class _FallbackDocument:
        """Zero-dependency fallback matching langchain_core.documents.Document."""

        page_content: str
        metadata: dict[str, Any] = field(default_factory=dict)

    _LangChainDocument = _FallbackDocument  # type: ignore[misc, assignment]

Document = _LangChainDocument


class VergeDocsLoaderError(RuntimeError):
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
        raise VergeDocsLoaderError(
            err_msg,
            code=err_code,
            status_code=exc.code,
            details=err_details,
        ) from exc
    except urllib.error.URLError as exc:
        raise VergeDocsLoaderError(
            f"Failed to connect to VergeDocs endpoint ({endpoint}): {exc.reason}",
            code="network_error",
            status_code=502,
        ) from exc

    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise VergeDocsLoaderError(
            f"Non-JSON response from VergeDocs endpoint (HTTP {status}).",
            code="invalid_response",
            status_code=status,
        ) from exc

    if not isinstance(payload, dict) or payload.get("status") == "error":
        err_obj = payload.get("error", {}) if isinstance(payload, dict) else {}
        raise VergeDocsLoaderError(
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
        raise VergeDocsLoaderError(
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


class VergeDocsLoader(_BaseLoader):
    """Load legacy enterprise documents into LangChain ``Document`` objects via VergeDocs.

    Example:
        >>> from vergedocs_loader import VergeDocsLoader
        >>> loader = VergeDocsLoader("construction_schedule.xer")
        >>> docs = loader.load()

    Remote Airgap / Cloud API example:
        >>> loader = VergeDocsLoader(
        ...     "schedule.mpp",
        ...     api_url="http://localhost:8080",
        ... )
        >>> docs = loader.load()
    """

    def __init__(
        self,
        file_path: str | PathLike[str] | Sequence[str | PathLike[str]],
        *,
        mode: Literal["chunks", "single"] = "chunks",
        format_hint: str | None = None,
        chunk_size: int = 1500,
        unmask_tin: bool = False,
        api_url: str | None = None,
        api_key: str | None = None,
        timeout: float = 60.0,
        extra_metadata: dict[str, Any] | None = None,
    ) -> None:
        if mode not in ("chunks", "single"):
            raise ValueError(f"Unsupported mode '{mode}'. Expected 'chunks' or 'single'.")

        if isinstance(file_path, (str, PathLike)):
            self.file_paths: list[Path] = [Path(file_path)]
        else:
            paths = [Path(p) for p in file_path]
            if not paths:
                raise ValueError("file_path sequence cannot be empty.")
            self.file_paths = paths

        self.mode = mode
        self.format_hint = format_hint
        self.chunk_size = max(200, int(chunk_size))
        self.unmask_tin = bool(unmask_tin)
        self.timeout = float(timeout)
        self.extra_metadata = dict(extra_metadata) if extra_metadata else {}

        # Explicit empty string disables env fallback so callers can force local mode.
        resolved_url = os.environ.get("VERGEDOCS_URL", "") if api_url is None else api_url
        resolved_key = os.environ.get("VERGEDOCS_API_KEY", "") if api_key is None else api_key
        self.api_url: str | None = resolved_url.strip() or None
        self.api_key: str | None = resolved_key.strip() or None
        if self.api_key and not self.api_url:
            self.api_url = DEFAULT_CLOUD_API_URL

    def _extract_one(self, path: Path) -> dict[str, Any]:
        if not path.is_file():
            raise FileNotFoundError(f"File not found: {path}")

        if self.api_url:
            return _extract_via_http(
                path,
                api_url=self.api_url,
                api_key=self.api_key,
                format_hint=self.format_hint,
                chunk_size=self.chunk_size,
                unmask_tin=self.unmask_tin,
                timeout=self.timeout,
            )

        return _extract_locally(
            path,
            format_hint=self.format_hint,
            chunk_size=self.chunk_size,
            unmask_tin=self.unmask_tin,
        )

    def _build_documents(self, path: Path, result: dict[str, Any]) -> Iterator[Document]:
        tables = result.get("tables") or []
        chunks = result.get("chunks") or []
        doc_meta = dict(result.get("metadata") or {})

        base_metadata: dict[str, Any] = {
            "source": str(path),
            "filename": path.name,
            "format": result.get("format", ""),
            "media_type": result.get("media_type", ""),
            "engine": result.get("engine", ""),
            "elapsed_ms": result.get("elapsed_ms", 0.0),
            "table_count": len(tables),
            "chunk_count": len(chunks),
            "document_metadata": doc_meta,
            **self.extra_metadata,
        }

        if self.mode == "single" or not chunks:
            yield Document(
                page_content=str(result.get("markdown") or ""),
                metadata=base_metadata,
            )
            return

        for idx, chunk in enumerate(chunks):
            chunk_text = str(chunk.get("text") or "")
            chunk_meta = {
                **base_metadata,
                "chunk_id": chunk.get("id", f"chunk_{idx + 1:04d}"),
                "chunk_index": chunk.get("index", idx),
                "section": chunk.get("section", "Document"),
                "char_count": chunk.get("char_count", len(chunk_text)),
            }
            yield Document(page_content=chunk_text, metadata=chunk_meta)

    def lazy_load(self) -> Iterator[Document]:
        """Lazily extract and yield LangChain ``Document`` objects."""
        for path in self.file_paths:
            result = self._extract_one(path)
            yield from self._build_documents(path, result)

    def load(self) -> list[Document]:
        """Extract all configured files and return a list of ``Document`` objects."""
        return list(self.lazy_load())


__all__ = [
    "DEFAULT_CLOUD_API_URL",
    "Document",
    "HAS_LANGCHAIN",
    "VergeDocsLoader",
    "VergeDocsLoaderError",
]
