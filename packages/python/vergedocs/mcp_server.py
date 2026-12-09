"""VergeDocs Standards-Compliant Stdio JSON-RPC 2.0 MCP Server.

Exposes deterministic offline document extraction tools over the Model Context
Protocol (MCP) stdio transport for Claude Desktop, Cursor, Windsurf, and LangChain.

Tools:
    - extract_document: Extract structured Markdown or JSON from a local document.
    - list_formats: List all 13 built-in offline local formats plus Cloud/Airgap formats.

Copyright (c) 2026 VergeDocs — https://vergedocs.com
"""

from __future__ import annotations

import json
import sys
from typing import Any, BinaryIO

from vergedocs import __version__
from vergedocs.extractors import (
    ENTERPRISE_FORMATS,
    NATIVE_FORMATS,
    ExtractionError,
    extract_file,
    list_supported_formats,
)

SERVER_NAME = "vergedocs"
DEFAULT_PROTOCOL_VERSION = "2024-11-05"
SUPPORTED_PROTOCOL_VERSIONS = {"2024-11-05", "2025-03-26", "2025-06-18"}

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "extract_document",
        "description": (
            "Deterministically extract structured RAG-ready Markdown, tables, metadata, and chunks "
            "from a local enterprise document (.xer, .vsdx, .ods, .odt, .odp, .rtf, IRS FIRE 1099, "
            ".eml, .mbox, .docx, .xlsx, .csv, .xps) 100% offline with zero network calls."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Local filesystem path to the document to extract.",
                },
                "output_format": {
                    "type": "string",
                    "enum": ["markdown", "json"],
                    "default": "markdown",
                    "description": "Return clean RAG-ready Markdown ('markdown') or full structured JSON ('json').",
                },
                "format_hint": {
                    "type": "string",
                    "description": "Optional explicit format override (e.g. 'xer', 'vsdx', 'fire', 'rtf', 'csv').",
                },
                "chunk_size": {
                    "type": "integer",
                    "minimum": 200,
                    "maximum": 32000,
                    "default": 1500,
                    "description": "Target chunk character size for deterministic RAG chunks.",
                },
                "unmask_tin": {
                    "type": "boolean",
                    "default": False,
                    "description": "When true, disable default TIN masking on IRS FIRE 1099 records.",
                },
            },
            "required": ["path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "list_formats",
        "description": (
            "List all 13 built-in offline VergeDocs local formats and the additional legacy binary "
            "formats (.mpp, .pub, .mdb, .accdb, .wpd, .pst) supported by VergeDocs Cloud API and "
            "VergeDocs Airgap."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
]


def _jsonrpc_result(req_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(req_id: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


def _handle_tool_call(params: dict[str, Any]) -> dict[str, Any]:
    tool_name = params.get("name")
    arguments = params.get("arguments") or {}
    if not isinstance(arguments, dict):
        return {
            "content": [{"type": "text", "text": "Invalid arguments: expected JSON object."}],
            "isError": True,
        }

    if tool_name == "list_formats":
        payload = {
            "version": __version__,
            "local_formats_count": len(NATIVE_FORMATS),
            "enterprise_formats_count": len(ENTERPRISE_FORMATS),
            "formats": list_supported_formats(include_enterprise=True),
            "airgap_url": "https://vergedocs.com/airgap/",
            "cloud_api_url": "https://api.vergedocs.com",
        }
        return {
            "content": [{"type": "text", "text": json.dumps(payload, indent=2, ensure_ascii=False)}],
            "isError": False,
        }

    if tool_name == "extract_document":
        path = arguments.get("path")
        if not isinstance(path, str) or not path.strip():
            return {
                "content": [{"type": "text", "text": "Missing required string parameter: 'path'."}],
                "isError": True,
            }
        output_format = str(arguments.get("output_format", "markdown")).lower()
        if output_format not in {"markdown", "json"}:
            return {
                "content": [
                    {
                        "type": "text",
                        "text": f"Invalid output_format '{output_format}'. Expected 'markdown' or 'json'.",
                    }
                ],
                "isError": True,
            }
        format_hint = arguments.get("format_hint")
        chunk_size = int(arguments.get("chunk_size", 1500))
        unmask_tin = bool(arguments.get("unmask_tin", False))

        try:
            result = extract_file(
                path,
                format_hint=format_hint,
                chunk_size=chunk_size,
                unmask_tin=unmask_tin,
            )
        except FileNotFoundError as exc:
            return {
                "content": [{"type": "text", "text": str(exc)}],
                "isError": True,
            }
        except ExtractionError as exc:
            return {
                "content": [{"type": "text", "text": f"[{exc.code}] {exc.message}"}],
                "isError": True,
            }
        except Exception as exc:  # pragma: no cover - defensive tool guard
            return {
                "content": [{"type": "text", "text": f"Unexpected extraction error: {exc}"}],
                "isError": True,
            }

        text = (
            json.dumps(result, indent=2, ensure_ascii=False)
            if output_format == "json"
            else result["markdown"]
        )
        return {
            "content": [{"type": "text", "text": text}],
            "isError": False,
        }

    return {
        "content": [{"type": "text", "text": f"Unknown tool: '{tool_name}'."}],
        "isError": True,
    }


def handle_jsonrpc_message(message: dict[str, Any]) -> dict[str, Any] | None:
    """Process a single JSON-RPC 2.0 request or notification and return a response dict (or None)."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return _jsonrpc_error(None, -32600, "Invalid Request: expected JSON-RPC 2.0 object.")

    method = message.get("method")
    has_id = "id" in message
    req_id = message.get("id")
    params = message.get("params") or {}

    if not isinstance(method, str):
        return _jsonrpc_error(req_id if has_id else None, -32600, "Invalid Request: missing 'method'.")

    # Notifications (no id) require no response
    if not has_id or method.startswith("notifications/"):
        return None

    if method == "initialize":
        client_version = params.get("protocolVersion") if isinstance(params, dict) else None
        negotiated = (
            client_version
            if isinstance(client_version, str) and client_version in SUPPORTED_PROTOCOL_VERSIONS
            else DEFAULT_PROTOCOL_VERSION
        )
        return _jsonrpc_result(
            req_id,
            {
                "protocolVersion": negotiated,
                "capabilities": {
                    "tools": {
                        "listChanged": False,
                    }
                },
                "serverInfo": {
                    "name": SERVER_NAME,
                    "version": __version__,
                },
            },
        )

    if method == "ping":
        return _jsonrpc_result(req_id, {})

    if method == "tools/list":
        return _jsonrpc_result(req_id, {"tools": MCP_TOOLS})

    if method == "tools/call":
        if not isinstance(params, dict):
            return _jsonrpc_error(req_id, -32602, "Invalid params: expected object.")
        tool_name = params.get("name")
        if tool_name not in {"extract_document", "list_formats"}:
            return _jsonrpc_error(req_id, -32602, f"Unknown tool: '{tool_name}'.")
        return _jsonrpc_result(req_id, _handle_tool_call(params))

    return _jsonrpc_error(req_id, -32601, f"Method not found: '{method}'.")


def _read_message(stream: BinaryIO) -> tuple[dict[str, Any] | None, str]:
    """Read one JSON-RPC message (supports newline-delimited JSON and Content-Length framing)."""
    while True:
        line = stream.readline()
        if not line:
            return None, "ndjson"
        stripped = line.strip()
        if not stripped:
            continue

        # Support optional LSP/Content-Length framing
        if stripped.lower().startswith(b"content-length:"):
            try:
                content_length = int(stripped.split(b":", 1)[1].strip())
            except ValueError as exc:
                raise json.JSONDecodeError("Invalid Content-Length header", stripped.decode("latin-1"), 0) from exc
            # Consume remaining headers until blank line
            while True:
                hdr = stream.readline()
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
            body = stream.read(content_length)
            return json.loads(body.decode("utf-8")), "lsp"

        return json.loads(stripped.decode("utf-8")), "ndjson"


def _write_message(stream: BinaryIO, payload: dict[str, Any], framing: str = "ndjson") -> None:
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if framing == "lsp":
        header = f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii")
        stream.write(header + encoded)
    else:
        stream.write(encoded + b"\n")
    stream.flush()


def run_stdio_server(
    stdin_stream: BinaryIO | None = None,
    stdout_stream: BinaryIO | None = None,
) -> int:
    """Run the MCP JSON-RPC 2.0 server over stdio until EOF."""
    in_stream = stdin_stream or sys.stdin.buffer
    out_stream = stdout_stream or sys.stdout.buffer

    while True:
        try:
            message, framing = _read_message(in_stream)
        except json.JSONDecodeError as exc:
            _write_message(out_stream, _jsonrpc_error(None, -32700, f"Parse error: {exc}"))
            continue
        except (EOFError, BrokenPipeError):
            break

        if message is None:
            break

        response = handle_jsonrpc_message(message)
        if response is not None:
            try:
                _write_message(out_stream, response, framing=framing)
            except BrokenPipeError:
                break

    return 0


def main() -> int:
    return run_stdio_server()


if __name__ == "__main__":
    raise SystemExit(main())
