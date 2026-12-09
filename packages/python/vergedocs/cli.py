"""VergeDocs Command-Line Interface.

Usage:
    vergedocs extract <path> [--json | --markdown] [--out <file>]
    vergedocs formats [--json]
    vergedocs mcp

Copyright (c) 2026 VergeDocs — https://vergedocs.com
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from vergedocs import __version__
from vergedocs.extractors import (
    ENTERPRISE_FORMATS,
    NATIVE_FORMATS,
    ExtractionError,
    extract_file,
    list_supported_formats,
)
from vergedocs.mcp_server import run_stdio_server


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vergedocs",
        description="Deterministic, zero-dependency document extraction for legacy enterprise formats.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"vergedocs {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command", metavar="<command>")

    # vergedocs extract
    extract_cmd = subparsers.add_parser(
        "extract",
        help="Extract structured Markdown, tables, metadata, and RAG chunks from a local document.",
    )
    extract_cmd.add_argument(
        "path",
        help="Path to the input document (.xer, .vsdx, .ods/.odt/.odp, .rtf, IRS FIRE 1099, .eml/.mbox, .docx/.xlsx/.csv/.xps).",
    )
    out_fmt = extract_cmd.add_mutually_exclusive_group()
    out_fmt.add_argument(
        "--json",
        action="store_true",
        help="Emit full structured JSON (metadata, tables, markdown, chunks).",
    )
    out_fmt.add_argument(
        "--markdown",
        action="store_true",
        help="Emit clean RAG-ready Markdown (default).",
    )
    extract_cmd.add_argument(
        "--format",
        dest="format_hint",
        default=None,
        help="Optional explicit format hint (e.g. xer, vsdx, fire, rtf, csv).",
    )
    extract_cmd.add_argument(
        "--chunk-size",
        type=int,
        default=1500,
        help="Target character size for deterministic RAG chunks in JSON output (default: 1500).",
    )
    extract_cmd.add_argument(
        "--unmask-tin",
        action="store_true",
        help="Disable default TIN masking when extracting IRS FIRE 1099 files.",
    )
    extract_cmd.add_argument(
        "--out",
        "-o",
        dest="out_file",
        default=None,
        help="Write output to a file instead of stdout.",
    )

    # vergedocs formats
    formats_cmd = subparsers.add_parser(
        "formats",
        help="List all 13 built-in offline local formats and enterprise Cloud/Airgap formats.",
    )
    formats_cmd.add_argument(
        "--json",
        action="store_true",
        help="Emit format catalog as JSON.",
    )

    # vergedocs mcp
    subparsers.add_parser(
        "mcp",
        help="Start the stdio JSON-RPC 2.0 MCP server for Claude Desktop, Cursor, Windsurf, and LangChain.",
    )

    return parser


def _cmd_extract(args: argparse.Namespace) -> int:
    try:
        result = extract_file(
            args.path,
            format_hint=args.format_hint,
            chunk_size=args.chunk_size,
            unmask_tin=args.unmask_tin,
        )
    except FileNotFoundError as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 2
    except ExtractionError as exc:
        sys.stderr.write(f"error [{exc.code}]: {exc.message}\n")
        return 1
    except Exception as exc:  # pragma: no cover - defensive CLI guard
        sys.stderr.write(f"error: unexpected extraction failure: {exc}\n")
        return 1

    if args.json:
        output_text = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    else:
        output_text = result["markdown"] + "\n"

    if args.out_file:
        out_path = Path(args.out_file)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(output_text, encoding="utf-8")
    else:
        if hasattr(sys.stdout, "reconfigure"):
            try:
                sys.stdout.reconfigure(encoding="utf-8")
            except Exception:
                pass
        sys.stdout.write(output_text)
        sys.stdout.flush()
    return 0


def _cmd_formats(args: argparse.Namespace) -> int:
    catalog = list_supported_formats(include_enterprise=True)
    if args.json:
        payload = {
            "version": __version__,
            "local_count": len(NATIVE_FORMATS),
            "enterprise_count": len(ENTERPRISE_FORMATS),
            "formats": catalog,
            "enterprise_note": (
                "Legacy binary formats (.mpp, .pub, .mdb, .accdb, .wpd, .pst) are available via "
                "VergeDocs Cloud API (https://api.vergedocs.com) or VergeDocs Airgap self-hosted "
                "VPC Docker (https://vergedocs.com/airgap/)."
            ),
        }
        sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        return 0

    lines: list[str] = [
        f"VergeDocs v{__version__} — Built-In Local Formats ({len(NATIVE_FORMATS)}, 100% offline, 0 dependencies)",
        "",
        f"{'FORMAT':<10} {'EXTENSION':<12} {'DESCRIPTION'}",
        f"{'-' * 10} {'-' * 12} {'-' * 46}",
    ]
    for item in catalog:
        if item["mode"] == "local":
            lines.append(f"{item['format']:<10} {item['extension']:<12} {item['name']}")

    lines.extend(
        [
            "",
            f"Enterprise Binary Formats ({len(ENTERPRISE_FORMATS)}) — VergeDocs Cloud API or VergeDocs Airgap:",
            "",
            f"{'FORMAT':<10} {'EXTENSION':<12} {'DESCRIPTION'}",
            f"{'-' * 10} {'-' * 12} {'-' * 46}",
        ]
    )
    for item in catalog:
        if item["mode"] == "enterprise":
            lines.append(f"{item['format']:<10} {item['extension']:<12} {item['name']}")

    lines.extend(
        [
            "",
            "Need .mpp, .pub, .mdb/.accdb, .wpd, or .pst extraction?",
            "  - VergeDocs Cloud API: https://api.vergedocs.com",
            "  - VergeDocs Airgap (self-hosted zero-egress VPC Docker): https://vergedocs.com/airgap/",
            "  - Docker image: vergedocs/airgap | Enterprise sales: billing@vergedocs.com",
        ]
    )
    sys.stdout.write("\n".join(lines) + "\n")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "extract":
        return _cmd_extract(args)
    if args.command == "formats":
        return _cmd_formats(args)
    if args.command == "mcp":
        return run_stdio_server()

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
