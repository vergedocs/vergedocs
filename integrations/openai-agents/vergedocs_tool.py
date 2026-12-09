"""OpenAI Agents SDK ``@function_tool``-compatible wrapper for VergeDocs.

Provides a zero-dependency tool definition (`vergedocs_extract`), strict JSON
schema (`VERGEDOCS_PARAMS_SCHEMA`), and synchronous/async execution wrappers for
the OpenAI Agents SDK (``openai-agents``):

  1. 100% local, zero-dependency extraction via the ``vergedocs`` Python package
     (13 native enterprise formats: .xer, .vsdx, IRS FIRE 1099, .ods/.odt/.odp,
     .rtf, .eml/.mbox, .docx, .xlsx, .csv/.tsv, .xps).
  2. Remote HTTP extraction via self-hosted **VergeDocs Airgap**
     (``http://localhost:8080``) or **VergeDocs Cloud API**
     (``https://api.vergedocs.com``) for all 19 formats including ``.mpp``,
     ``.pub``, ``.mdb``/``.accdb``, ``.wpd``, and ``.pst``.

Zero mandatory dependencies: when ``openai-agents`` (``agents``) is installed,
``function_tool`` delegates directly to ``agents.function_tool``. Otherwise it
emits a duck-typed ``FunctionTool`` matching ``name``, ``description``,
``params_json_schema``, ``strict_json_schema``, and ``on_invoke_tool(ctx, args)``.

Copyright (c) 2026 VergeDocs — https://vergedocs.com
"""

from __future__ import annotations

import asyncio
import inspect
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable

DEFAULT_CLOUD_API_URL = "https://api.vergedocs.com"

VERGEDOCS_PARAMS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "file_path": {
            "type": "string",
            "description": "Path to the local document file to extract (e.g. ./construction_schedule.xer).",
        },
        "format_hint": {
            "type": ["string", "null"],
            "description": "Optional format hint when filename extension is ambiguous (e.g. 'xer', 'vsdx', 'fire', 'ods', 'mpp').",
        },
        "chunk_size": {
            "type": "integer",
            "minimum": 200,
            "maximum": 32000,
            "description": "Target character size for deterministic section-aware RAG chunks.",
        },
        "unmask_tin": {
            "type": "boolean",
            "description": "Disable default TIN masking for IRS Pub. 1220 FIRE 1099 files.",
        },
        "max_chunks": {
            "type": ["integer", "null"],
            "minimum": 1,
            "description": "Optional cap on returned chunks to keep agent context compact.",
        },
    },
    "required": ["file_path", "format_hint", "chunk_size", "unmask_tin", "max_chunks"],
    "additionalProperties": False,
}

try:
    from agents import FunctionTool as _SDKFunctionTool  # type: ignore[import-not-found]
    from agents import function_tool as _sdk_function_tool  # type: ignore[import-not-found]

    HAS_OPENAI_AGENTS = True
except ImportError:  # pragma: no cover - exercised when openai-agents is absent
    HAS_OPENAI_AGENTS = False

    @dataclass
    class _SDKFunctionTool:  # type: ignore[no-redef]
        """Zero-dependency fallback matching OpenAI Agents SDK ``FunctionTool``."""

        name: str
        description: str
        params_json_schema: dict[str, Any]
        on_invoke_tool: Callable[[Any, str], Awaitable[str]]
        strict_json_schema: bool = True
        _callable: Callable[..., Any] | None = None

        def run_sync(self, **kwargs: Any) -> dict[str, Any]:
            if self._callable is None:
                raise RuntimeError("No synchronous target bound to FunctionTool.")
            result = self._callable(**kwargs)
            if inspect.isawaitable(result):
                return asyncio.run(result)
            return result

        async def run_async(self, **kwargs: Any) -> dict[str, Any]:
            if self._callable is None:
                raise RuntimeError("No target bound to FunctionTool.")
            result = self._callable(**kwargs)
            if inspect.isawaitable(result):
                return await result
            return await asyncio.to_thread(lambda: result)

        def __call__(self, *args: Any, **kwargs: Any) -> Any:
            if self._callable is None:
                raise RuntimeError("No target bound to FunctionTool.")
            return self._callable(*args, **kwargs)

    def _sdk_function_tool(
        func: Callable[..., Any] | None = None,
        *,
        name_override: str | None = None,
        description_override: str | None = None,
        strict_mode: bool = True,
    ) -> Any:
        def _wrap(fn: Callable[..., Any]) -> _SDKFunctionTool:
            tool_name = name_override or fn.__name__
            tool_desc = description_override or (inspect.getdoc(fn) or "")

            async def _on_invoke(_ctx: Any, input_json: str) -> str:
                parsed = json.loads(input_json) if input_json.strip() else {}
                if not isinstance(parsed, dict):
                    raise ValueError("Tool arguments JSON must decode to an object.")
                if inspect.iscoroutinefunction(fn):
                    res = await fn(**parsed)
                else:
                    res = await asyncio.to_thread(fn, **parsed)
                return res if isinstance(res, str) else json.dumps(res, ensure_ascii=False)

            return _SDKFunctionTool(
                name=tool_name,
                description=tool_desc,
                params_json_schema=dict(VERGEDOCS_PARAMS_SCHEMA),
                on_invoke_tool=_on_invoke,
                strict_json_schema=bool(strict_mode),
                _callable=fn,
            )

        if func is not None:
            return _wrap(func)
        return _wrap


FunctionTool = _SDKFunctionTool
function_tool = _sdk_function_tool


class VergeDocsAgentToolError(RuntimeError):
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
        raise VergeDocsAgentToolError(
            err_msg,
            code=err_code,
            status_code=exc.code,
            details=err_details,
        ) from exc
    except urllib.error.URLError as exc:
        raise VergeDocsAgentToolError(
            f"Failed to connect to VergeDocs endpoint ({endpoint}): {exc.reason}",
            code="network_error",
            status_code=502,
        ) from exc

    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise VergeDocsAgentToolError(
            f"Non-JSON response from VergeDocs endpoint (HTTP {status}).",
            code="invalid_response",
            status_code=status,
        ) from exc

    if not isinstance(payload, dict) or payload.get("status") == "error":
        err_obj = payload.get("error", {}) if isinstance(payload, dict) else {}
        raise VergeDocsAgentToolError(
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
        raise VergeDocsAgentToolError(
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


def extract_document_sync(
    file_path: str,
    format_hint: str | None = None,
    chunk_size: int = 1500,
    unmask_tin: bool = False,
    max_chunks: int | None = None,
    *,
    api_url: str | None = None,
    api_key: str | None = None,
    timeout: float = 60.0,
) -> dict[str, Any]:
    """Synchronously extract structured Markdown, tables, metadata, and RAG chunks."""
    if not str(file_path or "").strip():
        raise VergeDocsAgentToolError("file_path must be a non-empty string.", code="missing_file_path")

    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"File not found: {path}")

    resolved_url = os.environ.get("VERGEDOCS_URL", "") if api_url is None else api_url
    resolved_key = os.environ.get("VERGEDOCS_API_KEY", "") if api_key is None else api_key
    cleaned_url = resolved_url.strip() or None
    cleaned_key = resolved_key.strip() or None
    if cleaned_key and not cleaned_url:
        cleaned_url = DEFAULT_CLOUD_API_URL

    eff_chunk_size = max(200, min(32000, int(chunk_size)))

    if cleaned_url:
        raw = _extract_via_http(
            path,
            api_url=cleaned_url,
            api_key=cleaned_key,
            format_hint=format_hint,
            chunk_size=eff_chunk_size,
            unmask_tin=bool(unmask_tin),
            timeout=float(timeout),
        )
    else:
        raw = _extract_locally(
            path,
            format_hint=format_hint,
            chunk_size=eff_chunk_size,
            unmask_tin=bool(unmask_tin),
        )

    all_chunks = list(raw.get("chunks") or [])
    if isinstance(max_chunks, int) and max_chunks > 0:
        chunks = all_chunks[:max_chunks]
    else:
        chunks = all_chunks
    tables = list(raw.get("tables") or [])

    return {
        "ok": True,
        "file_path": str(path),
        "filename": path.name,
        "format": raw.get("format", ""),
        "media_type": raw.get("media_type", ""),
        "engine": raw.get("engine", ""),
        "elapsed_ms": raw.get("elapsed_ms", 0.0),
        "metadata": dict(raw.get("metadata") or {}),
        "markdown": str(raw.get("markdown") or ""),
        "table_count": len(tables),
        "tables": tables,
        "chunk_count": len(all_chunks),
        "returned_chunks": len(chunks),
        "chunks": chunks,
    }


async def extract_document_async(
    file_path: str,
    format_hint: str | None = None,
    chunk_size: int = 1500,
    unmask_tin: bool = False,
    max_chunks: int | None = None,
    *,
    api_url: str | None = None,
    api_key: str | None = None,
    timeout: float = 60.0,
) -> dict[str, Any]:
    """Asynchronously extract structured Markdown, tables, metadata, and RAG chunks."""
    return await asyncio.to_thread(
        extract_document_sync,
        file_path,
        format_hint=format_hint,
        chunk_size=chunk_size,
        unmask_tin=unmask_tin,
        max_chunks=max_chunks,
        api_url=api_url,
        api_key=api_key,
        timeout=timeout,
    )


def create_vergedocs_agent_tool(
    *,
    api_url: str | None = None,
    api_key: str | None = None,
    chunk_size: int = 1500,
    unmask_tin: bool = False,
    max_chunks: int | None = None,
    timeout: float = 60.0,
    name: str = "vergedocs_extract",
) -> FunctionTool:
    """Create a preconfigured ``@function_tool`` for the OpenAI Agents SDK."""

    @function_tool(
        name_override=name,
        description_override=(
            "Deterministically extract structured Markdown, typed tables, metadata, and "
            "section-aware RAG chunks from legacy enterprise documents (.xer, .vsdx, "
            "IRS FIRE 1099, .ods/.odt/.odp, .rtf, .eml/.mbox, .xps, .csv, plus .mpp, "
            ".pub, .mdb/.accdb, .wpd, .pst via VergeDocs Airgap or Cloud API)."
        ),
        strict_mode=True,
    )
    async def _tool(
        file_path: str,
        format_hint: str | None = None,
        chunk_size_override: int | None = None,
        unmask_tin_override: bool | None = None,
        max_chunks_override: int | None = None,
    ) -> dict[str, Any]:
        return await extract_document_async(
            file_path=file_path,
            format_hint=format_hint,
            chunk_size=chunk_size if chunk_size_override is None else chunk_size_override,
            unmask_tin=unmask_tin if unmask_tin_override is None else unmask_tin_override,
            max_chunks=max_chunks if max_chunks_override is None else max_chunks_override,
            api_url=api_url,
            api_key=api_key,
            timeout=timeout,
        )

    return _tool


@function_tool(
    name_override="vergedocs_extract",
    description_override=(
        "Deterministically extract structured Markdown, typed tables, metadata, and "
        "section-aware RAG chunks from legacy enterprise documents (.xer, .vsdx, "
        "IRS FIRE 1099, .ods/.odt/.odp, .rtf, .eml/.mbox, .xps, .csv, plus .mpp, "
        ".pub, .mdb/.accdb, .wpd, .pst via VergeDocs Airgap or Cloud API)."
    ),
    strict_mode=True,
)
def vergedocs_extract(
    file_path: str,
    format_hint: str | None = None,
    chunk_size: int = 1500,
    unmask_tin: bool = False,
    max_chunks: int | None = None,
) -> dict[str, Any]:
    """Default zero-config ``@function_tool`` for OpenAI Agents SDK."""
    return extract_document_sync(
        file_path=file_path,
        format_hint=format_hint,
        chunk_size=chunk_size,
        unmask_tin=unmask_tin,
        max_chunks=max_chunks,
    )


__all__ = [
    "DEFAULT_CLOUD_API_URL",
    "FunctionTool",
    "HAS_OPENAI_AGENTS",
    "VERGEDOCS_PARAMS_SCHEMA",
    "VergeDocsAgentToolError",
    "create_vergedocs_agent_tool",
    "extract_document_async",
    "extract_document_sync",
    "function_tool",
    "vergedocs_extract",
]
