"""AutoGen-compatible tool function & JSON schema for VergeDocs.

Provides a clean, zero-dependency tool function (`vergedocs_extract`),
OpenAI/AutoGen JSON tool schema (`VERGEDOCS_TOOL_SCHEMA`), and registration
helpers for multi-agent document extraction in AutoGen v0.2 and v0.4+:

  1. 100% local, zero-dependency extraction via the ``vergedocs`` Python package
     (13 native enterprise formats: .xer, .vsdx, IRS FIRE 1099, .ods/.odt/.odp,
     .rtf, .eml/.mbox, .docx, .xlsx, .csv/.tsv, .xps).
  2. Remote HTTP extraction via self-hosted **VergeDocs Airgap**
     (``http://localhost:8080``) or **VergeDocs Cloud API**
     (``https://api.vergedocs.com``) for all 19 formats including ``.mpp``,
     ``.pub``, ``.mdb``/``.accdb``, ``.wpd``, and ``.pst``.

Copyright (c) 2026 VergeDocs — https://vergedocs.com
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Annotated, Any, Callable

DEFAULT_CLOUD_API_URL = "https://api.vergedocs.com"

try:
    import autogen  # type: ignore[import-not-found]  # noqa: F401

    HAS_AUTOGEN = True
except ImportError:  # pragma: no cover - exercised when autogen is absent
    try:
        import autogen_core  # type: ignore[import-not-found]  # noqa: F401

        HAS_AUTOGEN = True
    except ImportError:
        HAS_AUTOGEN = False


VERGEDOCS_PARAMETERS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "file_path": {
            "type": "string",
            "description": "Path to the local document file to extract (e.g. ./construction_schedule.xer).",
        },
        "format_hint": {
            "type": "string",
            "description": "Optional format hint when extension is ambiguous (e.g. 'xer', 'vsdx', 'fire', 'ods', 'mpp').",
        },
        "chunk_size": {
            "type": "integer",
            "minimum": 200,
            "maximum": 32000,
            "description": "Target character size for deterministic section-aware RAG chunks (default: 1500).",
        },
        "unmask_tin": {
            "type": "boolean",
            "description": "Disable default TIN masking for IRS Pub. 1220 FIRE 1099 files (default: false).",
        },
        "max_chunks": {
            "type": "integer",
            "minimum": 1,
            "description": "Optional cap on returned chunks to keep multi-agent context compact.",
        },
    },
    "required": ["file_path"],
    "additionalProperties": False,
}

VERGEDOCS_TOOL_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "vergedocs_extract",
        "description": (
            "Deterministically extract structured Markdown, typed tables, metadata, and "
            "section-aware RAG chunks from legacy enterprise documents (.xer, .vsdx, "
            "IRS FIRE 1099, .ods/.odt/.odp, .rtf, .eml/.mbox, .xps, .csv, plus .mpp, "
            ".pub, .mdb/.accdb, .wpd, .pst via VergeDocs Airgap or Cloud API)."
        ),
        "parameters": VERGEDOCS_PARAMETERS_SCHEMA,
    },
}


class VergeDocsFunctionError(RuntimeError):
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
        raise VergeDocsFunctionError(
            err_msg,
            code=err_code,
            status_code=exc.code,
            details=err_details,
        ) from exc
    except urllib.error.URLError as exc:
        raise VergeDocsFunctionError(
            f"Failed to connect to VergeDocs endpoint ({endpoint}): {exc.reason}",
            code="network_error",
            status_code=502,
        ) from exc

    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise VergeDocsFunctionError(
            f"Non-JSON response from VergeDocs endpoint (HTTP {status}).",
            code="invalid_response",
            status_code=status,
        ) from exc

    if not isinstance(payload, dict) or payload.get("status") == "error":
        err_obj = payload.get("error", {}) if isinstance(payload, dict) else {}
        raise VergeDocsFunctionError(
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
        raise VergeDocsFunctionError(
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


def vergedocs_extract(
    file_path: Annotated[str, "Path to the local document file to extract."],
    format_hint: Annotated[str | None, "Optional format hint (xer, vsdx, fire, ods, mpp)."] = None,
    chunk_size: Annotated[int, "Target RAG chunk size in characters (200-32000)."] = 1500,
    unmask_tin: Annotated[bool, "Disable default TIN masking for IRS FIRE 1099 files."] = False,
    max_chunks: Annotated[int | None, "Optional cap on number of returned chunks."] = None,
    *,
    api_url: str | None = None,
    api_key: str | None = None,
    timeout: float = 60.0,
) -> dict[str, Any]:
    """Extract deterministic Markdown, typed tables, metadata, and RAG chunks from a file."""
    if not str(file_path or "").strip():
        raise VergeDocsFunctionError("file_path must be a non-empty string.", code="missing_file_path")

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


def create_vergedocs_function(
    *,
    api_url: str | None = None,
    api_key: str | None = None,
    chunk_size: int = 1500,
    unmask_tin: bool = False,
    max_chunks: int | None = None,
    timeout: float = 60.0,
) -> Callable[..., dict[str, Any]]:
    """Build a preconfigured ``vergedocs_extract`` callable for AutoGen agents."""

    def _bound_extract(
        file_path: Annotated[str, "Path to the local document file to extract."],
        format_hint: Annotated[str | None, "Optional format hint (xer, vsdx, fire, ods, mpp)."] = None,
        chunk_size_override: Annotated[int | None, "Optional chunk size override (200-32000)."] = None,
        unmask_tin_override: Annotated[bool | None, "Optional TIN unmasking override."] = None,
        max_chunks_override: Annotated[int | None, "Optional cap on returned chunks."] = None,
    ) -> dict[str, Any]:
        return vergedocs_extract(
            file_path=file_path,
            format_hint=format_hint,
            chunk_size=chunk_size if chunk_size_override is None else chunk_size_override,
            unmask_tin=unmask_tin if unmask_tin_override is None else unmask_tin_override,
            max_chunks=max_chunks if max_chunks_override is None else max_chunks_override,
            api_url=api_url,
            api_key=api_key,
            timeout=timeout,
        )

    _bound_extract.__name__ = "vergedocs_extract"
    _bound_extract.__doc__ = vergedocs_extract.__doc__
    return _bound_extract


def register_vergedocs_tool(
    caller: Any,
    executor: Any | None = None,
    *,
    func: Callable[..., dict[str, Any]] | None = None,
    name: str = "vergedocs_extract",
    description: str | None = None,
) -> Callable[..., dict[str, Any]]:
    """Register ``vergedocs_extract`` on AutoGen v0.2 ``ConversableAgent`` pairs.

    Works with any AutoGen agent exposing ``register_for_llm`` /
    ``register_for_execution`` (or ``autogen.register_function``).
    """
    target_fn = func or vergedocs_extract
    desc = description or VERGEDOCS_TOOL_SCHEMA["function"]["description"]

    registered = target_fn
    if hasattr(caller, "register_for_llm"):
        registered = caller.register_for_llm(name=name, description=desc)(target_fn)
    if executor is not None and hasattr(executor, "register_for_execution"):
        executor.register_for_execution(name=name)(registered)
    return registered


__all__ = [
    "DEFAULT_CLOUD_API_URL",
    "HAS_AUTOGEN",
    "VERGEDOCS_PARAMETERS_SCHEMA",
    "VERGEDOCS_TOOL_SCHEMA",
    "VergeDocsFunctionError",
    "create_vergedocs_function",
    "register_vergedocs_tool",
    "vergedocs_extract",
]
