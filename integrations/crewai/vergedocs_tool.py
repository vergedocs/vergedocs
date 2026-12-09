"""CrewAI-compatible document extraction tool for VergeDocs.

Drop-in CrewAI tool supporting:
  1. 100% local, zero-dependency extraction via the ``vergedocs`` Python package
     or ``vergedocs`` CLI (13 native enterprise formats: .xer, .vsdx,
     IRS FIRE 1099, .ods/.odt/.odp, .rtf, .eml/.mbox, .docx, .xlsx, .csv/.tsv,
     .xps).
  2. Remote HTTP extraction via self-hosted **VergeDocs Airgap**
     (``http://localhost:8080``) or **VergeDocs Cloud API**
     (``https://api.vergedocs.com``) for all 19 formats including ``.mpp``,
     ``.pub``, ``.mdb``/``.accdb``, ``.wpd``, and ``.pst``.

Zero mandatory dependencies: if ``crewai`` is installed, ``VergeDocsExtractTool``
subclasses ``crewai.tools.BaseTool``. Otherwise it provides a clean duck-typed
``BaseTool`` + callable wrapper with identical ``name``, ``description``,
``args_schema``, ``run()``, and ``_run()`` interfaces.

Copyright (c) 2026 VergeDocs — https://vergedocs.com
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from os import PathLike
from pathlib import Path
from typing import Any, Literal

DEFAULT_CLOUD_API_URL = "https://api.vergedocs.com"

try:
    from crewai.tools import BaseTool as _CrewBaseTool  # type: ignore[import-not-found]
    from pydantic import BaseModel as _PydanticBaseModel  # type: ignore[import-not-found]
    from pydantic import Field as _PydanticField  # type: ignore[import-not-found]

    HAS_CREWAI = True
except ImportError:  # pragma: no cover - exercised when crewai is absent
    HAS_CREWAI = False

    class _PydanticBaseModel:  # type: ignore[no-redef]
        """Minimal zero-dependency schema fallback when pydantic/crewai are absent."""

        def __init__(self, **kwargs: Any) -> None:
            for k, v in kwargs.items():
                setattr(self, k, v)

        @classmethod
        def model_json_schema(cls) -> dict[str, Any]:
            return dict(VERGEDOCS_INPUT_SCHEMA)

    def _PydanticField(default: Any = ..., **_kwargs: Any) -> Any:  # type: ignore[no-redef]
        return default

    class _CrewBaseTool:  # type: ignore[no-redef]
        """Minimal duck-typed fallback matching crewai.tools.BaseTool."""

        name: str = ""
        description: str = ""
        args_schema: type[Any] | None = None

        def __init__(self, **kwargs: Any) -> None:
            for k, v in kwargs.items():
                setattr(self, k, v)

        def _run(self, *args: Any, **kwargs: Any) -> Any:
            raise NotImplementedError

        def run(self, *args: Any, **kwargs: Any) -> Any:
            return self._run(*args, **kwargs)

        def __call__(self, *args: Any, **kwargs: Any) -> Any:
            return self.run(*args, **kwargs)


VERGEDOCS_INPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "title": "VergeDocsExtractInput",
    "properties": {
        "file_path": {
            "type": "string",
            "description": "Path to the local document file to extract (e.g. ./construction_schedule.xer).",
        },
        "format_hint": {
            "type": ["string", "null"],
            "default": None,
            "description": "Optional format hint (e.g. 'xer', 'vsdx', 'fire', 'ods', 'mpp').",
        },
        "chunk_size": {
            "type": "integer",
            "default": 1500,
            "minimum": 200,
            "maximum": 32000,
            "description": "Target character size for deterministic section-aware RAG chunks.",
        },
        "unmask_tin": {
            "type": "boolean",
            "default": False,
            "description": "Disable default TIN masking for IRS Pub. 1220 FIRE 1099 files.",
        },
        "max_chunks": {
            "type": ["integer", "null"],
            "default": None,
            "minimum": 1,
            "description": "Optional cap on returned chunks in JSON output mode.",
        },
        "output_format": {
            "type": "string",
            "enum": ["markdown", "json"],
            "default": "markdown",
            "description": "Return clean Markdown text or full structured JSON.",
        },
    },
    "required": ["file_path"],
    "additionalProperties": False,
}


class VergeDocsToolError(RuntimeError):
    """Raised when local, CLI, or remote VergeDocs extraction fails."""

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


class VergeDocsExtractInput(_PydanticBaseModel):
    """Input schema for CrewAI ``VergeDocsExtractTool``."""

    file_path: str = _PydanticField(
        ...,
        description="Path to the local document file to extract (e.g. ./construction_schedule.xer).",
    )
    format_hint: str | None = _PydanticField(
        default=None,
        description="Optional format hint (e.g. 'xer', 'vsdx', 'fire', 'ods', 'mpp').",
    )
    chunk_size: int = _PydanticField(
        default=1500,
        description="Target character size for deterministic section-aware RAG chunks (200-32000).",
    )
    unmask_tin: bool = _PydanticField(
        default=False,
        description="Disable default TIN masking for IRS Pub. 1220 FIRE 1099 files.",
    )
    max_chunks: int | None = _PydanticField(
        default=None,
        description="Optional cap on returned chunks in JSON output mode.",
    )
    output_format: str = _PydanticField(
        default="markdown",
        description="Output format: 'markdown' (default) or 'json'.",
    )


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
        raise VergeDocsToolError(
            err_msg,
            code=err_code,
            status_code=exc.code,
            details=err_details,
        ) from exc
    except urllib.error.URLError as exc:
        raise VergeDocsToolError(
            f"Failed to connect to VergeDocs endpoint ({endpoint}): {exc.reason}",
            code="network_error",
            status_code=502,
        ) from exc

    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise VergeDocsToolError(
            f"Non-JSON response from VergeDocs endpoint (HTTP {status}).",
            code="invalid_response",
            status_code=status,
        ) from exc

    if not isinstance(payload, dict) or payload.get("status") == "error":
        err_obj = payload.get("error", {}) if isinstance(payload, dict) else {}
        raise VergeDocsToolError(
            str(err_obj.get("message") or "VergeDocs API returned an error response."),
            code=str(err_obj.get("code") or "api_error"),
            status_code=status,
            details=err_obj.get("details") if isinstance(err_obj.get("details"), dict) else {},
        )

    return payload


def _extract_via_cli(
    file_path: Path,
    *,
    format_hint: str | None = None,
    chunk_size: int = 1500,
    unmask_tin: bool = False,
    cli_executable: str | None = None,
    timeout: float = 60.0,
) -> dict[str, Any]:
    """Invoke offline ``vergedocs extract --json`` CLI subprocess."""
    import importlib.util

    exe = cli_executable or shutil.which("vergedocs")
    env = os.environ.copy()
    if exe:
        cmd = [exe]
    else:
        cmd = [sys.executable, "-m", "vergedocs.cli"]
        spec = importlib.util.find_spec("vergedocs")
        if spec and spec.origin:
            pkg_parent = str(Path(spec.origin).resolve().parents[1])
            existing_pp = env.get("PYTHONPATH", "")
            parts = [p for p in existing_pp.split(os.pathsep) if p]
            if pkg_parent not in parts:
                env["PYTHONPATH"] = os.pathsep.join([pkg_parent, *parts])

    cmd.extend(["extract", str(file_path), "--json", "--chunk-size", str(int(chunk_size))])
    if format_hint:
        cmd.extend(["--format", str(format_hint)])
    if unmask_tin:
        cmd.append("--unmask-tin")

    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=timeout,
        check=False,
    )
    if proc.returncode != 0:
        err_text = (proc.stderr or proc.stdout or "").strip()
        raise VergeDocsToolError(
            err_text or f"VergeDocs CLI exited with code {proc.returncode}.",
            code="cli_error",
        )
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise VergeDocsToolError(
            "VergeDocs CLI produced non-JSON output.",
            code="invalid_cli_output",
        ) from exc

    if not isinstance(payload, dict):
        raise VergeDocsToolError("VergeDocs CLI output must be a JSON object.", code="invalid_cli_output")
    return payload


def _extract_locally(
    file_path: Path,
    *,
    format_hint: str | None = None,
    chunk_size: int = 1500,
    unmask_tin: bool = False,
    prefer_cli: bool = False,
    cli_executable: str | None = None,
    timeout: float = 60.0,
) -> dict[str, Any]:
    """Extract locally via ``vergedocs`` Python package, falling back to CLI."""
    if not prefer_cli:
        try:
            from vergedocs import extract_file

            return extract_file(
                file_path,
                format_hint=format_hint,
                chunk_size=chunk_size,
                unmask_tin=unmask_tin,
            )
        except ImportError:
            pass

    return _extract_via_cli(
        file_path,
        format_hint=format_hint,
        chunk_size=chunk_size,
        unmask_tin=unmask_tin,
        cli_executable=cli_executable,
        timeout=timeout,
    )


@dataclass
class VergeDocsToolConfig:
    """Configuration options for ``VergeDocsExtractTool``."""

    api_url: str | None = None
    api_key: str | None = None
    chunk_size: int = 1500
    unmask_tin: bool = False
    max_chunks: int | None = None
    output_format: Literal["markdown", "json"] = "markdown"
    prefer_cli: bool = False
    cli_executable: str | None = None
    timeout: float = 60.0


class VergeDocsExtractTool(_CrewBaseTool):
    """CrewAI ``BaseTool`` for deterministic enterprise document extraction via VergeDocs."""

    name: str = "vergedocs_extract"
    description: str = (
        "Deterministically extract structured Markdown, typed tables, metadata, and "
        "section-aware RAG chunks from legacy enterprise documents including Primavera P6 "
        "(.xer), Microsoft Visio (.vsdx), IRS FIRE 1099 (.txt/.fire), OpenDocument "
        "(.ods/.odt/.odp), RTF, EML/MBOX, XPS, CSV, and enterprise formats (.mpp, .pub, "
        ".mdb, .accdb, .wpd, .pst) via VergeDocs Airgap or Cloud API."
    )
    args_schema: type[Any] = VergeDocsExtractInput

    def __init__(
        self,
        *,
        api_url: str | None = None,
        api_key: str | None = None,
        chunk_size: int = 1500,
        unmask_tin: bool = False,
        max_chunks: int | None = None,
        output_format: Literal["markdown", "json"] = "markdown",
        prefer_cli: bool = False,
        cli_executable: str | None = None,
        timeout: float = 60.0,
        **kwargs: Any,
    ) -> None:
        if output_format not in ("markdown", "json"):
            raise ValueError(f"Unsupported output_format '{output_format}'. Expected 'markdown' or 'json'.")

        super().__init__(**kwargs)
        resolved_url = os.environ.get("VERGEDOCS_URL", "") if api_url is None else api_url
        resolved_key = os.environ.get("VERGEDOCS_API_KEY", "") if api_key is None else api_key
        cleaned_url = resolved_url.strip() or None
        cleaned_key = resolved_key.strip() or None
        if cleaned_key and not cleaned_url:
            cleaned_url = DEFAULT_CLOUD_API_URL

        self.api_url: str | None = cleaned_url
        self.api_key: str | None = cleaned_key
        self.chunk_size: int = max(200, min(32000, int(chunk_size)))
        self.unmask_tin: bool = bool(unmask_tin)
        self.max_chunks: int | None = max_chunks
        self.output_format: Literal["markdown", "json"] = output_format
        self.prefer_cli: bool = bool(prefer_cli)
        self.cli_executable: str | None = cli_executable
        self.timeout: float = float(timeout)

    def extract_dict(
        self,
        file_path: str | PathLike[str],
        *,
        format_hint: str | None = None,
        chunk_size: int | None = None,
        unmask_tin: bool | None = None,
        max_chunks: int | None = None,
    ) -> dict[str, Any]:
        """Extract ``file_path`` and return a normalized dictionary payload."""
        if not str(file_path).strip():
            raise VergeDocsToolError("file_path must be a non-empty path.", code="missing_file_path")

        path = Path(file_path)
        if not path.is_file():
            raise FileNotFoundError(f"File not found: {path}")

        eff_chunk_size = self.chunk_size if chunk_size is None else max(200, min(32000, int(chunk_size)))
        eff_unmask = self.unmask_tin if unmask_tin is None else bool(unmask_tin)
        eff_max_chunks = self.max_chunks if max_chunks is None else max_chunks

        if self.api_url:
            raw = _extract_via_http(
                path,
                api_url=self.api_url,
                api_key=self.api_key,
                format_hint=format_hint,
                chunk_size=eff_chunk_size,
                unmask_tin=eff_unmask,
                timeout=self.timeout,
            )
        else:
            raw = _extract_locally(
                path,
                format_hint=format_hint,
                chunk_size=eff_chunk_size,
                unmask_tin=eff_unmask,
                prefer_cli=self.prefer_cli,
                cli_executable=self.cli_executable,
                timeout=self.timeout,
            )

        all_chunks = list(raw.get("chunks") or [])
        if isinstance(eff_max_chunks, int) and eff_max_chunks > 0:
            chunks = all_chunks[:eff_max_chunks]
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

    def _run(
        self,
        file_path: str,
        format_hint: str | None = None,
        chunk_size: int | None = None,
        unmask_tin: bool | None = None,
        max_chunks: int | None = None,
        output_format: str | None = None,
    ) -> str:
        """Execute extraction and return Markdown or JSON text for CrewAI agents."""
        eff_output = output_format or self.output_format
        if eff_output not in ("markdown", "json"):
            raise ValueError(f"Unsupported output_format '{eff_output}'. Expected 'markdown' or 'json'.")

        payload = self.extract_dict(
            file_path,
            format_hint=format_hint,
            chunk_size=chunk_size,
            unmask_tin=unmask_tin,
            max_chunks=max_chunks,
        )
        if eff_output == "json":
            return json.dumps(payload, ensure_ascii=False)
        return payload["markdown"]


def vergedocs_extract(
    file_path: str | PathLike[str],
    *,
    format_hint: str | None = None,
    chunk_size: int = 1500,
    unmask_tin: bool = False,
    max_chunks: int | None = None,
    output_format: Literal["markdown", "json"] = "markdown",
    api_url: str | None = None,
    api_key: str | None = None,
    prefer_cli: bool = False,
) -> str:
    """Standalone callable wrapper around ``VergeDocsExtractTool``."""
    tool = VergeDocsExtractTool(
        api_url=api_url,
        api_key=api_key,
        chunk_size=chunk_size,
        unmask_tin=unmask_tin,
        max_chunks=max_chunks,
        output_format=output_format,
        prefer_cli=prefer_cli,
    )
    return tool._run(
        str(file_path),
        format_hint=format_hint,
        chunk_size=chunk_size,
        unmask_tin=unmask_tin,
        max_chunks=max_chunks,
        output_format=output_format,
    )


VergeDocsTool = VergeDocsExtractTool

__all__ = [
    "DEFAULT_CLOUD_API_URL",
    "HAS_CREWAI",
    "VERGEDOCS_INPUT_SCHEMA",
    "VergeDocsExtractInput",
    "VergeDocsExtractTool",
    "VergeDocsTool",
    "VergeDocsToolConfig",
    "VergeDocsToolError",
    "vergedocs_extract",
]
