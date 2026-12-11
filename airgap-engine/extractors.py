"""VergeDocs Airgap — Deterministic Multi-Format Document Extraction Engine.

Zero-retention, zero-egress extraction core producing structured, RAG-ready
Markdown, tables, metadata, and deterministic chunks.

Security & Privacy guarantees:
- All native parsers execute strictly in memory (io.BytesIO).
- Optional external CLI adapters execute in ephemeral TemporaryDirectory sandboxes
  cleaned unconditionally in try/finally blocks.
- Filenames and document payloads are never logged.

Copyright (c) 2026 VergeDocs — https://vergedocs.com
"""

from __future__ import annotations

import csv
import email
import email.policy
import hashlib
import html
import io
import math
import os
import re
import shutil
import struct
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from xml.parsers import expat
import zipfile
import zlib
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable

from chunker import chunk_markdown
from ole2_parser import (
    OLE2ParseError,
    extract_ascii_runs,
    extract_utf16le_runs,
    is_ole2,
    parse_ole2,
)
from redactor import redact_extraction_payload, validate_profile

# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class ExtractionError(Exception):
    """Base error for extraction failures."""

    def __init__(self, code: str, message: str, status_code: int = 422, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}


class UnsupportedFormatError(ExtractionError):
    """Raised when an input format is not recognized or unsupported."""

    def __init__(self, format_hint: str) -> None:
        super().__init__(
            code="unsupported_format",
            message=f"Unsupported document format: '{format_hint}'. Call GET /v1/formats for supported extensions.",
            status_code=415,
            details={"format": format_hint},
        )


class AdapterUnavailableError(ExtractionError):
    """Raised when a format requires an optional system CLI binary not present in this runtime."""

    def __init__(self, fmt: str, adapter_name: str, binary: str, install_hint: str) -> None:
        super().__init__(
            code="adapter_unavailable",
            message=(
                f"Format '.{fmt}' requires optional external adapter '{adapter_name}' "
                f"(binary '{binary}' not found on PATH)."
            ),
            status_code=501,
            details={
                "format": fmt,
                "adapter": adapter_name,
                "required_binary": binary,
                "install_hint": install_hint,
            },
        )


# ---------------------------------------------------------------------------
# Shared Utilities (Markdown, Chunking, XML, Safe Decoding)
# ---------------------------------------------------------------------------


def _decode_text(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


_XML_UNSAFE_RE = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)


def _safe_xml_fromstring(raw: bytes | str, fmt: str = "XML") -> ET.Element:
    """Parse XML strictly in memory with parser-level DTD / XXE / entity rejection across all encodings."""

    class _UnsafeXmlError(Exception):
        pass

    def _forbid_dtd(*_args: Any, **_kwargs: Any) -> None:
        raise _UnsafeXmlError(f"XML DTD/ENTITY declarations are rejected in {fmt} for security.")

    tb = ET.TreeBuilder()
    if isinstance(raw, str):
        payload = raw.encode("utf-8")
        parser = expat.ParserCreate(encoding="utf-8", namespace_separator="}")
    else:
        payload = raw
        parser = expat.ParserCreate(namespace_separator="}")
    parser.buffer_text = True
    parser.StartDoctypeDeclHandler = _forbid_dtd
    parser.EntityDeclHandler = _forbid_dtd
    parser.UnparsedEntityDeclHandler = _forbid_dtd
    parser.ExternalEntityRefHandler = _forbid_dtd
    parser.NotationDeclHandler = _forbid_dtd

    def _clark(name: str) -> str:
        if "}" in name:
            ns, local = name.rsplit("}", 1)
            return f"{{{ns}}}{local}"
        return name

    def _start(tag: str, attrs: dict[str, str]) -> None:
        tb.start(_clark(tag), {_clark(k): v for k, v in attrs.items()})

    def _end(tag: str) -> None:
        tb.end(_clark(tag))

    parser.StartElementHandler = _start
    parser.EndElementHandler = _end
    parser.CharacterDataHandler = tb.data

    try:
        parser.Parse(payload, True)
        root = tb.close()
    except _UnsafeXmlError as exc:
        raise ExtractionError("unsafe_xml", str(exc), status_code=422) from exc
    except expat.ExpatError as exc:
        raise ExtractionError(
            "parse_error",
            f"Malformed XML inside {fmt} container: {exc}",
            status_code=422,
        ) from exc
    if root is None:
        raise ExtractionError("parse_error", f"Empty XML document inside {fmt} container.", status_code=422)
    return root


def _local_name(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def _md_escape_cell(value: Any) -> str:
    text = "" if value is None else str(value)
    text = re.sub(r"\s+", " ", text).strip()
    return text.replace("|", "\\|")


def _render_markdown_table(columns: list[str], rows: list[list[Any]], max_rows: int | None = None) -> str:
    if not columns:
        return ""
    header = "| " + " | ".join(_md_escape_cell(c) for c in columns) + " |"
    sep = "| " + " | ".join("---" for _ in columns) + " |"
    lines = [header, sep]
    display_rows = rows if max_rows is None else rows[:max_rows]
    col_count = len(columns)
    for row in display_rows:
        padded = list(row[:col_count]) + [""] * max(0, col_count - len(row))
        lines.append("| " + " | ".join(_md_escape_cell(v) for v in padded) + " |")
    if max_rows is not None and len(rows) > max_rows:
        lines.append(f"\n*({len(rows) - max_rows} additional rows omitted from Markdown preview; full data in `tables`.)*")
    return "\n".join(lines)


def _strip_html(raw_html: str) -> str:
    cleaned = re.sub(r"(?is)<(script|style).*?>.*?</\1>", "", raw_html)
    cleaned = re.sub(r"(?i)<br\s*/?>", "\n", cleaned)
    cleaned = re.sub(r"(?i)</(p|div|li|tr|h[1-6])>", "\n", cleaned)
    cleaned = re.sub(r"<[^>]+>", "", cleaned)
    cleaned = html.unescape(cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def build_chunks(
    markdown: str,
    chunk_size: int = 1500,
    *,
    max_tokens: int | None = None,
    overlap_tokens: int = 0,
) -> list[dict[str, Any]]:
    """Deterministically split Markdown into table-preserving, token-aware semantic chunks."""
    if max_tokens is not None:
        return chunk_markdown(
            markdown,
            max_tokens=max_tokens,
            overlap_tokens=overlap_tokens,
        )
    chunk_size = max(200, int(chunk_size))
    approx_tokens = max(64, chunk_size // 3)
    return chunk_markdown(
        markdown,
        max_tokens=approx_tokens,
        overlap_tokens=overlap_tokens,
        max_chars=chunk_size,
    )


def _open_zip(data: bytes, fmt: str) -> zipfile.ZipFile:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data), "r")
    except zipfile.BadZipFile as exc:
        raise ExtractionError("invalid_archive", f"Invalid {fmt.upper()} container archive.") from exc

    infos = zf.infolist()
    if len(infos) > 2000:
        zf.close()
        raise ExtractionError("zip_too_many_entries", f"{fmt.upper()} archive exceeds maximum entry count.", status_code=422)
    total_uncompressed = 0
    for info in infos:
        total_uncompressed += max(0, info.file_size)
        if info.file_size > 65536 and info.compress_size > 0 and (info.file_size / info.compress_size) > 150.0:
            zf.close()
            raise ExtractionError("zip_bomb_detected", f"{fmt.upper()} entry exceeds safe compression ratio.", status_code=422)
        if total_uncompressed > 100 * 1024 * 1024:
            zf.close()
            raise ExtractionError("zip_bomb_detected", f"{fmt.upper()} archive exceeds maximum uncompressed size.", status_code=413)
    return zf


# ---------------------------------------------------------------------------
# 1. Primavera P6 .xer Extractor
# ---------------------------------------------------------------------------


def extract_xer(data: bytes, **_: Any) -> dict[str, Any]:
    """Parse Primavera P6 .xer (%T/%F/%R) schedules into structured tables & Markdown."""
    text = _decode_text(data)
    lines = re.split(r"\r\n|\n|\r", text)

    header_info: dict[str, Any] = {}
    tables_raw: dict[str, tuple[list[str], list[dict[str, str]]]] = {}
    current_table: str | None = None
    current_fields: list[str] = []
    row_width_anomalies = 0

    for raw_line in lines:
        if not raw_line:
            continue
        if raw_line.startswith("ERMHDR"):
            parts = raw_line.split("\t")
            header_info = {
                "version": parts[1] if len(parts) > 1 else "",
                "export_date": parts[2] if len(parts) > 2 else "",
                "currency": parts[7] if len(parts) > 7 else "",
            }
        elif raw_line.startswith("%T\t"):
            current_table = raw_line.split("\t", 1)[1].strip()
            current_fields = []
            tables_raw.setdefault(current_table, ([], []))
        elif raw_line.startswith("%F\t") and current_table:
            current_fields = [f.strip() for f in raw_line.split("\t")[1:]]
            while current_fields and current_fields[-1] == "":
                current_fields.pop()
            tables_raw[current_table] = (current_fields, tables_raw[current_table][1])
        elif raw_line.startswith("%R\t") and current_table and current_fields:
            vals = raw_line.split("\t")[1:]
            if len(vals) > len(current_fields):
                row_width_anomalies += 1
                # Preserve overflow tab tokens in the trailing field instead of silently dropping data
                merged_last = "\t".join(vals[len(current_fields) - 1 :])
                vals = vals[: len(current_fields) - 1] + [merged_last]
            padded = vals + [""] * max(0, len(current_fields) - len(vals))
            row_dict = {current_fields[i]: padded[i] for i in range(len(current_fields))}
            tables_raw[current_table][1].append(row_dict)
        elif raw_line.startswith("%E"):
            break

    if not tables_raw:
        raise ExtractionError("parse_error", "No valid Primavera P6 %T/%F/%R tables found in XER input.")

    projects = tables_raw.get("PROJECT", ([], []))[1]
    wbs_rows = tables_raw.get("PROJWBS", ([], []))[1]
    tasks = tables_raw.get("TASK", ([], []))[1]
    preds = tables_raw.get("TASKPRED", ([], []))[1]

    # Build WBS path lookup
    wbs_by_id = {r.get("wbs_id", ""): r for r in wbs_rows if r.get("wbs_id")}

    def _wbs_path(wbs_id: str) -> str:
        chain: list[str] = []
        seen: set[str] = set()
        curr = wbs_id
        while curr and curr in wbs_by_id and curr not in seen:
            seen.add(curr)
            node = wbs_by_id[curr]
            label = node.get("wbs_short_name") or node.get("wbs_name") or curr
            chain.append(label)
            curr = node.get("parent_wbs_id", "")
        return " / ".join(reversed(chain))

    task_by_id = {t.get("task_id", ""): t for t in tasks if t.get("task_id")}

    structured_tables: list[dict[str, Any]] = []
    md_parts: list[str] = ["# Primavera P6 Schedule (XER)"]

    if header_info:
        meta_line = ", ".join(f"**{k}**: {v}" for k, v in header_info.items() if v)
        if meta_line:
            md_parts.append(meta_line)

    # PROJECT table
    if projects:
        proj_cols = ["proj_id", "proj_short_name", "plan_start_date", "plan_end_date", "last_recalc_date"]
        proj_rows = [[p.get(c, "") for c in proj_cols] for p in projects]
        structured_tables.append({"name": "PROJECT", "columns": proj_cols, "rows": proj_rows})
        md_parts.append("## Projects\n\n" + _render_markdown_table(proj_cols, proj_rows))

    # PROJWBS table
    if wbs_rows:
        wbs_cols = ["wbs_id", "wbs_short_name", "wbs_name", "parent_wbs_id", "wbs_path"]
        wbs_table_rows = [
            [
                w.get("wbs_id", ""),
                w.get("wbs_short_name", ""),
                w.get("wbs_name", ""),
                w.get("parent_wbs_id", ""),
                _wbs_path(w.get("wbs_id", "")),
            ]
            for w in wbs_rows
        ]
        structured_tables.append({"name": "PROJWBS", "columns": wbs_cols, "rows": wbs_table_rows})
        md_parts.append("## Work Breakdown Structure (PROJWBS)\n\n" + _render_markdown_table(wbs_cols, wbs_table_rows))

    # TASK table
    if tasks:
        task_cols = [
            "task_code",
            "task_name",
            "wbs_path",
            "status_code",
            "target_drtn_hr_cnt",
            "early_start_date",
            "early_end_date",
            "total_float_hr_cnt",
        ]
        task_table_rows = [
            [
                t.get("task_code", t.get("task_id", "")),
                t.get("task_name", ""),
                _wbs_path(t.get("wbs_id", "")),
                t.get("status_code", ""),
                t.get("target_drtn_hr_cnt", ""),
                t.get("early_start_date", t.get("target_start_date", "")),
                t.get("early_end_date", t.get("target_end_date", "")),
                t.get("total_float_hr_cnt", ""),
            ]
            for t in tasks
        ]
        structured_tables.append({"name": "TASK", "columns": task_cols, "rows": task_table_rows})
        md_parts.append("## Activities (TASK)\n\n" + _render_markdown_table(task_cols, task_table_rows))

    # TASKPRED table
    orphan_predecessor_count = 0
    if preds:
        pred_cols = ["pred_task_code", "task_code", "pred_type", "lag_hr_cnt"]
        pred_table_rows: list[list[str]] = []
        for p in preds:
            pid = p.get("pred_task_id", "")
            tid = p.get("task_id", "")
            if pid not in task_by_id or tid not in task_by_id:
                orphan_predecessor_count += 1
            pred_code = task_by_id.get(pid, {}).get("task_code") or pid
            task_code = task_by_id.get(tid, {}).get("task_code") or tid
            pred_table_rows.append([pred_code, task_code, p.get("pred_type", ""), p.get("lag_hr_cnt", "0")])
        structured_tables.append({"name": "TASKPRED", "columns": pred_cols, "rows": pred_table_rows})
        md_parts.append("## Predecessor Relationships (TASKPRED)\n\n" + _render_markdown_table(pred_cols, pred_table_rows))

    return {
        "metadata": {
            "header": header_info,
            "tables_discovered": {name: len(rows) for name, (_, rows) in tables_raw.items()},
            "project_count": len(projects),
            "wbs_count": len(wbs_rows),
            "task_count": len(tasks),
            "predecessor_count": len(preds),
            "orphan_predecessor_count": orphan_predecessor_count,
            "row_width_anomalies": row_width_anomalies,
        },
        "tables": structured_tables,
        "markdown": "\n\n".join(md_parts),
    }


# ---------------------------------------------------------------------------
# 2. Microsoft Visio .vsdx Extractor
# ---------------------------------------------------------------------------


def extract_vsdx(data: bytes, **_: Any) -> dict[str, Any]:
    """Parse Microsoft Visio .vsdx OPC XML packages into pages, shapes, connectors, and Markdown."""
    with _open_zip(data, "vsdx") as zf:
        names = set(zf.namelist())

        # Discover pages from visio/pages/pages.xml + rels if present
        page_entries: list[tuple[str, str, str]] = []  # (page_id, page_name, target_zip_path)
        rels_map: dict[str, str] = {}
        rels_path = "visio/pages/_rels/pages.xml.rels"
        if rels_path in names:
            rels_root = _safe_xml_fromstring(zf.read(rels_path), "VSDX")
            for rel in rels_root:
                if _local_name(rel.tag) == "Relationship":
                    rid = rel.attrib.get("Id", "")
                    target = rel.attrib.get("Target", "").lstrip("/")
                    if not target.startswith("visio/"):
                        target = f"visio/pages/{target}"
                    rels_map[rid] = target

        if "visio/pages/pages.xml" in names:
            pages_root = _safe_xml_fromstring(zf.read("visio/pages/pages.xml"), "VSDX")
            for elem in pages_root.iter():
                if _local_name(elem.tag) == "Page":
                    pid = elem.attrib.get("ID", "")
                    pname = elem.attrib.get("Name", "") or elem.attrib.get("NameU", "") or f"Page-{pid}"
                    target = ""
                    for child in elem:
                        if _local_name(child.tag) == "Rel":
                            for k, v in child.attrib.items():
                                if k.endswith("id") and v in rels_map:
                                    target = rels_map[v]
                    if target and target in names:
                        page_entries.append((pid, pname, target))

        if not page_entries:
            page_files = sorted(
                (n for n in names if re.match(r"^visio/pages/page\d+\.xml$", n, re.I)),
                key=lambda s: int(re.search(r"(\d+)", Path(s).stem).group(1)),  # type: ignore[union-attr]
            )
            for idx, pf in enumerate(page_files, start=1):
                page_entries.append((str(idx), f"Page-{idx}", pf))

        if not page_entries:
            raise ExtractionError("parse_error", "No Visio pages (visio/pages/page*.xml) found in VSDX archive.")

        page_rows: list[list[str]] = []
        shape_rows: list[list[str]] = []
        connector_rows: list[list[str]] = []
        md_parts: list[str] = ["# Visio Diagram (VSDX)"]
        mermaid_lines: list[str] = ["flowchart TD"]

        def _mermaid_node_id(page_idx: int, shape_id: str) -> str:
            safe_sid = re.sub(r"[^A-Za-z0-9_]", "_", shape_id or "0")
            return f"P{page_idx}_S{safe_sid}"

        def _mermaid_label(text: str) -> str:
            cleaned = re.sub(r"\s+", " ", text or "").strip()
            return cleaned.replace('"', "'").replace("`", "'")

        multi_page = len(page_entries) > 1
        for page_idx, (pid, pname, target) in enumerate(page_entries, start=1):
            page_root = _safe_xml_fromstring(zf.read(target), "VSDX")
            shapes_by_id: dict[str, dict[str, Any]] = {}

            def _walk_shapes(root_container: ET.Element) -> None:
                stack: list[tuple[ET.Element, str]] = [(root_container, "")]
                while stack:
                    container, parent_id = stack.pop()
                    # Push children in reverse order so document order is preserved
                    children = list(container)
                    for child in reversed(children):
                        clname = _local_name(child.tag)
                        if clname == "Shapes":
                            stack.append((child, parent_id))
                        elif clname == "Shape":
                            sid = child.attrib.get("ID", "")
                            sname = child.attrib.get("NameU") or child.attrib.get("Name") or f"Shape-{sid}"
                            text_chunks: list[str] = []
                            pin_x = ""
                            pin_y = ""
                            obj_type = ""
                            nested_shapes: list[ET.Element] = []
                            for sub in child:
                                lname = _local_name(sub.tag)
                                if lname == "Text":
                                    txt = "".join(sub.itertext()).strip()
                                    if txt:
                                        text_chunks.append(re.sub(r"\s+", " ", txt))
                                elif lname == "Cell":
                                    cname = sub.attrib.get("N", "")
                                    if cname == "PinX":
                                        pin_x = sub.attrib.get("V", "")
                                    elif cname == "PinY":
                                        pin_y = sub.attrib.get("V", "")
                                    elif cname == "ObjType":
                                        obj_type = sub.attrib.get("V", "")
                                elif lname == "Shapes":
                                    nested_shapes.append(sub)
                            label = " ".join(text_chunks).strip()
                            shapes_by_id[sid] = {
                                "id": sid,
                                "name": sname,
                                "label": label,
                                "parent_id": parent_id,
                                "pin_x": pin_x,
                                "pin_y": pin_y,
                                "is_connector": obj_type == "2" or "connector" in sname.lower(),
                            }
                            for sub_shapes in reversed(nested_shapes):
                                stack.append((sub_shapes, sid))

            _walk_shapes(page_root)

            # Parse Connects (FromSheet = connector, ToSheet = endpoint shape)
            conn_endpoints: dict[str, dict[str, str]] = {}
            for elem in page_root.iter():
                if _local_name(elem.tag) == "Connect":
                    from_sheet = elem.attrib.get("FromSheet", "")
                    to_sheet = elem.attrib.get("ToSheet", "")
                    from_cell = elem.attrib.get("FromCell", "")
                    if from_sheet and to_sheet:
                        entry = conn_endpoints.setdefault(from_sheet, {})
                        if "Begin" in from_cell:
                            entry["source"] = to_sheet
                        elif "End" in from_cell:
                            entry["target"] = to_sheet
                        elif "source" not in entry:
                            entry["source"] = to_sheet
                        else:
                            entry["target"] = to_sheet

            page_connectors: list[list[str]] = []
            page_mermaid_lines: list[str] = []
            declared_nodes: set[str] = set()

            for sid, info in shapes_by_id.items():
                if info["is_connector"] or sid in conn_endpoints:
                    continue
                nid = _mermaid_node_id(page_idx, sid)
                nlabel = _mermaid_label(info["label"] or info["name"] or sid)
                page_mermaid_lines.append(f'    {nid}["{nlabel}"]')
                declared_nodes.add(sid)

            for conn_id, ep in conn_endpoints.items():
                src_id = ep.get("source", "")
                dst_id = ep.get("target", "")
                src_label = (
                    shapes_by_id.get(src_id, {}).get("label")
                    or shapes_by_id.get(src_id, {}).get("name")
                    or src_id
                )
                dst_label = (
                    shapes_by_id.get(dst_id, {}).get("label")
                    or shapes_by_id.get(dst_id, {}).get("name")
                    or dst_id
                )
                edge_label = shapes_by_id.get(conn_id, {}).get("label", "")
                row = [pname, conn_id, src_label, edge_label, dst_label]
                page_connectors.append(row)
                connector_rows.append(row)

                if src_id and dst_id:
                    if src_id not in declared_nodes:
                        src_nid = _mermaid_node_id(page_idx, src_id)
                        page_mermaid_lines.append(f'    {src_nid}["{_mermaid_label(src_label)}"]')
                        declared_nodes.add(src_id)
                    if dst_id not in declared_nodes:
                        dst_nid = _mermaid_node_id(page_idx, dst_id)
                        page_mermaid_lines.append(f'    {dst_nid}["{_mermaid_label(dst_label)}"]')
                        declared_nodes.add(dst_id)
                    src_nid = _mermaid_node_id(page_idx, src_id)
                    dst_nid = _mermaid_node_id(page_idx, dst_id)
                    elbl = _mermaid_label(edge_label)
                    if elbl:
                        page_mermaid_lines.append(f'    {src_nid} -->|"{elbl}"| {dst_nid}')
                    else:
                        page_mermaid_lines.append(f"    {src_nid} --> {dst_nid}")

            if multi_page:
                safe_pname = _mermaid_label(pname)
                mermaid_lines.append(f'    subgraph P{page_idx}["{safe_pname}"]')
                mermaid_lines.extend(f"    {ln}" for ln in page_mermaid_lines)
                mermaid_lines.append("    end")
            else:
                mermaid_lines.extend(page_mermaid_lines)

            page_shapes: list[list[str]] = []
            for sid, info in shapes_by_id.items():
                row = [pname, sid, info["name"], info["label"], info["parent_id"]]
                page_shapes.append(row)
                shape_rows.append(row)

            page_rows.append([pid, pname, str(len(page_shapes)), str(len(page_connectors))])

            md_parts.append(f"## Page: {pname}")
            if page_shapes:
                md_parts.append(
                    "### Shapes\n\n"
                    + _render_markdown_table(["Page", "Shape ID", "Name", "Text", "Parent ID"], page_shapes)
                )
            if page_connectors:
                edge_lines = [
                    f"- **{r[2]}** --({r[3] or 'connects'})--> **{r[4]}**"
                    for r in page_connectors
                ]
                md_parts.append("### Connections\n\n" + "\n".join(edge_lines))

        mermaid_diagram = "\n".join(mermaid_lines)
        md_parts.append(f"## Mermaid Diagram\n\n```mermaid\n{mermaid_diagram}\n```")

        tables = [
            {"name": "pages", "columns": ["page_id", "page_name", "shape_count", "connector_count"], "rows": page_rows},
            {"name": "shapes", "columns": ["page_name", "shape_id", "name", "text", "parent_id"], "rows": shape_rows},
            {
                "name": "connectors",
                "columns": ["page_name", "connector_id", "source", "label", "target"],
                "rows": connector_rows,
            },
        ]
        return {
            "metadata": {
                "page_count": len(page_rows),
                "shape_count": len(shape_rows),
                "connector_count": len(connector_rows),
                "mermaid_diagram": mermaid_diagram,
            },
            "tables": tables,
            "mermaid_diagram": mermaid_diagram,
            "markdown": "\n\n".join(md_parts),
        }


# ---------------------------------------------------------------------------
# 3. OpenDocument (.ods, .odt, .odp) Extractors
# ---------------------------------------------------------------------------


def _odf_extract_meta(zf: zipfile.ZipFile) -> dict[str, str]:
    meta: dict[str, str] = {}
    if "meta.xml" not in zf.namelist():
        return meta
    try:
        root = _safe_xml_fromstring(zf.read("meta.xml"), "ODF")
        for elem in root.iter():
            lname = _local_name(elem.tag)
            if lname in {"title", "subject", "creator", "initial-creator", "creation-date", "date"}:
                val = "".join(elem.itertext()).strip()
                if val:
                    meta[lname] = val
    except ExtractionError as exc:
        if exc.code == "unsafe_xml":
            raise
    return meta


def _odf_cell_text(cell: ET.Element) -> str:
    paragraphs: list[str] = []
    for child in cell:
        if _local_name(child.tag) in {"p", "h"}:
            txt = "".join(child.itertext()).strip()
            if txt:
                paragraphs.append(txt)
    if paragraphs:
        return " ".join(paragraphs)
    return "".join(cell.itertext()).strip()


def _odf_parse_table(table_elem: ET.Element, max_repeat_cap: int = 256) -> tuple[str, list[list[str]]]:
    table_name = ""
    for k, v in table_elem.attrib.items():
        if _local_name(k) == "name":
            table_name = v
            break

    raw_rows: list[list[str]] = []
    for row_elem in table_elem:
        if _local_name(row_elem.tag) != "table-row":
            continue
        row_repeat = 1
        for k, v in row_elem.attrib.items():
            if _local_name(k) == "number-rows-repeated":
                try:
                    row_repeat = max(1, min(int(v), max_repeat_cap))
                except ValueError:
                    row_repeat = 1

        cells: list[str] = []
        for cell_elem in row_elem:
            lname = _local_name(cell_elem.tag)
            if lname not in {"table-cell", "covered-table-cell"}:
                continue
            col_repeat = 1
            for k, v in cell_elem.attrib.items():
                if _local_name(k) == "number-columns-repeated":
                    try:
                        col_repeat = max(1, min(int(v), max_repeat_cap))
                    except ValueError:
                        col_repeat = 1
            val = "" if lname == "covered-table-cell" else _odf_cell_text(cell_elem)
            # Avoid expanding huge trailing empty column runs
            if not val and col_repeat > 32:
                continue
            cells.extend([val] * col_repeat)

        # Strip trailing empty cells
        while cells and not cells[-1]:
            cells.pop()
        if not cells:
            continue
        for _ in range(row_repeat):
            raw_rows.append(list(cells))

    if not raw_rows:
        return table_name, []

    max_cols = max(len(r) for r in raw_rows)
    normalized = [r + [""] * (max_cols - len(r)) for r in raw_rows]
    return table_name, normalized


def extract_ods(data: bytes, **_: Any) -> dict[str, Any]:
    """Parse OpenDocument Spreadsheet (.ods) content.xml into sheets & Markdown tables."""
    with _open_zip(data, "ods") as zf:
        if "content.xml" not in zf.namelist():
            raise ExtractionError("parse_error", "ODS archive missing content.xml.")
        meta = _odf_extract_meta(zf)
        root = _safe_xml_fromstring(zf.read("content.xml"), "ODS")

    tables: list[dict[str, Any]] = []
    md_parts: list[str] = ["# OpenDocument Spreadsheet (ODS)"]
    sheet_idx = 0

    for elem in root.iter():
        if _local_name(elem.tag) == "table":
            sheet_idx += 1
            tname, rows = _odf_parse_table(elem)
            sheet_name = tname or f"Sheet{sheet_idx}"
            if not rows:
                continue
            columns = rows[0]
            data_rows = rows[1:]
            tables.append({"name": sheet_name, "columns": columns, "rows": data_rows})
            md_parts.append(f"## Sheet: {sheet_name}\n\n" + _render_markdown_table(columns, data_rows))

    return {
        "metadata": {**meta, "sheet_count": len(tables)},
        "tables": tables,
        "markdown": "\n\n".join(md_parts),
    }


def extract_odt(data: bytes, **_: Any) -> dict[str, Any]:
    """Parse OpenDocument Text (.odt) content.xml preserving headings, paragraphs, lists, and tables."""
    with _open_zip(data, "odt") as zf:
        if "content.xml" not in zf.namelist():
            raise ExtractionError("parse_error", "ODT archive missing content.xml.")
        meta = _odf_extract_meta(zf)
        root = _safe_xml_fromstring(zf.read("content.xml"), "ODT")

    office_text = None
    for elem in root.iter():
        if _local_name(elem.tag) == "text":
            office_text = elem
            break
    if office_text is None:
        raise ExtractionError("parse_error", "ODT content.xml missing office:text body.")

    md_blocks: list[str] = []
    tables: list[dict[str, Any]] = []
    tbl_idx = 0

    for child in office_text:
        lname = _local_name(child.tag)
        if lname == "h":
            level = 1
            for k, v in child.attrib.items():
                if _local_name(k) == "outline-level":
                    try:
                        level = max(1, min(6, int(v)))
                    except ValueError:
                        level = 1
            txt = "".join(child.itertext()).strip()
            if txt:
                md_blocks.append(f"{'#' * level} {txt}")
        elif lname == "p":
            txt = "".join(child.itertext()).strip()
            if txt:
                md_blocks.append(txt)
        elif lname == "list":
            items: list[str] = []
            for item in child.iter():
                if _local_name(item.tag) == "list-item":
                    txt = " ".join("".join(p.itertext()).strip() for p in item if _local_name(p.tag) == "p").strip()
                    if txt:
                        items.append(f"- {txt}")
            if items:
                md_blocks.append("\n".join(items))
        elif lname == "table":
            tbl_idx += 1
            tname, rows = _odf_parse_table(child)
            if rows:
                cols = rows[0]
                body = rows[1:]
                tables.append({"name": tname or f"Table{tbl_idx}", "columns": cols, "rows": body})
                md_blocks.append(_render_markdown_table(cols, body))

    return {
        "metadata": {**meta, "table_count": len(tables)},
        "tables": tables,
        "markdown": "\n\n".join(md_blocks),
    }


def extract_odp(data: bytes, **_: Any) -> dict[str, Any]:
    """Parse OpenDocument Presentation (.odp) content.xml slides, frames, speaker notes, and tables."""
    with _open_zip(data, "odp") as zf:
        if "content.xml" not in zf.namelist():
            raise ExtractionError("parse_error", "ODP archive missing content.xml.")
        meta = _odf_extract_meta(zf)
        root = _safe_xml_fromstring(zf.read("content.xml"), "ODP")

    md_parts: list[str] = ["# OpenDocument Presentation (ODP)"]
    tables: list[dict[str, Any]] = []
    slide_count = 0

    for elem in root.iter():
        if _local_name(elem.tag) != "page":
            continue
        slide_count += 1
        slide_name = ""
        for k, v in elem.attrib.items():
            if _local_name(k) == "name":
                slide_name = v
                break
        slide_label = slide_name or f"Slide {slide_count}"
        slide_lines: list[str] = [f"## {slide_label}"]
        notes_lines: list[str] = []

        for child in elem:
            clname = _local_name(child.tag)
            if clname == "notes":
                for p in child.iter():
                    if _local_name(p.tag) == "p":
                        txt = "".join(p.itertext()).strip()
                        if txt:
                            notes_lines.append(txt)
            elif clname == "frame":
                for sub in child.iter():
                    slname = _local_name(sub.tag)
                    if slname == "table":
                        tname, rows = _odf_parse_table(sub)
                        if rows:
                            cols, body = rows[0], rows[1:]
                            tables.append({"name": tname or f"{slide_label}_table", "columns": cols, "rows": body})
                            slide_lines.append(_render_markdown_table(cols, body))
                    elif slname == "p":
                        txt = "".join(sub.itertext()).strip()
                        if txt:
                            slide_lines.append(txt)

        if notes_lines:
            slide_lines.append("> **Speaker Notes:** " + " ".join(notes_lines))
        md_parts.append("\n\n".join(slide_lines))

    return {
        "metadata": {**meta, "slide_count": slide_count, "table_count": len(tables)},
        "tables": tables,
        "markdown": "\n\n".join(md_parts),
    }


# ---------------------------------------------------------------------------
# 4. Rich Text Format (.rtf) Extractor (State-Machine Parser)
# ---------------------------------------------------------------------------

_RTF_SKIP_DESTINATIONS = frozenset(
    {
        "fonttbl",
        "colortbl",
        "stylesheet",
        "info",
        "pict",
        "object",
        "header",
        "footer",
        "headerl",
        "headerr",
        "headerf",
        "footerl",
        "footerr",
        "footerf",
        "listtable",
        "listoverridetable",
        "revtbl",
        "rsidtbl",
        "datastore",
        "themedata",
        "colorschememapping",
        "latentstyles",
        "xmlnstbl",
        "mmathPr",
        "fldinst",
    }
)


def extract_rtf(data: bytes, **_: Any) -> dict[str, Any]:
    """Deterministic RTF state-machine parser preserving headings, paragraphs, and tables."""
    text = _decode_text(data)
    if not text.lstrip().startswith("{\\rtf"):
        raise ExtractionError("parse_error", "Input does not start with a valid {\\rtf header.")

    @dataclass
    class _RtfState:
        uc: int = 1
        skip: bool = False
        bold: bool = False
        fs: int = 24  # half-points (24 = 12pt)
        heading_level: int = 0

    stack: list[_RtfState] = [_RtfState()]
    out_events: list[tuple[str, Any]] = []  # ("text", (str, fs, bold, heading_level)) | ("par", None) | ("cell", None) | ("row", None)

    i = 0
    n = len(text)
    pending_hex = bytearray()
    pending_high_surrogate: int | None = None
    max_stack_depth = 4096

    def _flush_hex() -> None:
        if pending_hex:
            if not stack[-1].skip:
                decoded = pending_hex.decode("cp1252", errors="replace")
                st = stack[-1]
                out_events.append(("text", (decoded, st.fs, st.bold, st.heading_level)))
            pending_hex.clear()

    while i < n:
        ch = text[i]
        st = stack[-1]

        if ch == "{":
            _flush_hex()
            pending_high_surrogate = None
            if len(stack) < max_stack_depth:
                stack.append(
                    _RtfState(
                        uc=st.uc,
                        skip=st.skip,
                        bold=st.bold,
                        fs=st.fs,
                        heading_level=st.heading_level,
                    )
                )
            i += 1
        elif ch == "}":
            _flush_hex()
            pending_high_surrogate = None
            if len(stack) > 1:
                stack.pop()
            i += 1
        elif ch == "\\":
            i += 1
            if i >= n:
                break
            nxt = text[i]
            if nxt in ("\\", "{", "}"):
                _flush_hex()
                pending_high_surrogate = None
                if not st.skip:
                    out_events.append(("text", (nxt, st.fs, st.bold, st.heading_level)))
                i += 1
            elif nxt == "*":
                _flush_hex()
                pending_high_surrogate = None
                st.skip = True
                i += 1
            elif nxt == "'":
                # Hex byte escape \'hh
                pending_high_surrogate = None
                if i + 2 < n:
                    hex_str = text[i + 1 : i + 3]
                    try:
                        pending_hex.append(int(hex_str, 16))
                    except ValueError:
                        pass
                    i += 3
                else:
                    i += 1
            elif nxt == "~":
                _flush_hex()
                pending_high_surrogate = None
                if not st.skip:
                    out_events.append(("text", (" ", st.fs, st.bold, st.heading_level)))
                i += 1
            elif nxt in ("_", "-"):
                _flush_hex()
                pending_high_surrogate = None
                if not st.skip:
                    out_events.append(("text", ("-", st.fs, st.bold, st.heading_level)))
                i += 1
            elif nxt in ("\r", "\n"):
                _flush_hex()
                pending_high_surrogate = None
                if not st.skip:
                    out_events.append(("par", None))
                i += 1
            elif nxt.isascii() and nxt.isalpha():
                _flush_hex()
                j = i
                while j < n and text[j].isascii() and text[j].isalpha():
                    j += 1
                word = text[i:j]
                # Optional signed numeric parameter (bounded ASCII digits to prevent Python int() DoS & superscript '¹' ValueError)
                k = j
                if k < n and text[k] == "-":
                    k += 1
                while k < n and text[k].isascii() and text[k].isdigit():
                    k += 1
                param_str = text[j:k]
                if param_str and param_str != "-" and len(param_str) <= 12:
                    param = int(param_str)
                else:
                    param = None
                # Single delimiter space is consumed
                if k < n and text[k] == " ":
                    k += 1
                i = k

                if word != "u":
                    pending_high_surrogate = None

                if word in _RTF_SKIP_DESTINATIONS:
                    st.skip = True
                elif word == "bin" and param is not None and param > 0:
                    i = min(n, i + param)
                elif word == "uc" and param is not None:
                    st.uc = min(max(0, param), 16)
                elif word == "u" and param is not None:
                    if not st.skip:
                        codepoint = param if param >= 0 else param + 65536
                        if 0xD800 <= codepoint <= 0xDBFF:
                            pending_high_surrogate = codepoint
                        elif 0xDC00 <= codepoint <= 0xDFFF:
                            if pending_high_surrogate is not None:
                                combined = 0x10000 + ((pending_high_surrogate - 0xD800) << 10) + (codepoint - 0xDC00)
                                out_events.append(("text", (chr(combined), st.fs, st.bold, st.heading_level)))
                            pending_high_surrogate = None
                        elif 0 <= codepoint <= 0x10FFFF:
                            pending_high_surrogate = None
                            if codepoint >= 0x20 or codepoint in (0x09, 0x0A, 0x0D):
                                out_events.append(("text", (chr(codepoint), st.fs, st.bold, st.heading_level)))
                    # Skip `st.uc` replacement characters
                    skipped = 0
                    while skipped < st.uc and i < n:
                        if text[i] == "\\" and i + 3 < n and text[i + 1] == "'":
                            i += 4
                        elif text[i] in ("{", "}"):
                            break
                        else:
                            i += 1
                        skipped += 1
                elif not st.skip:
                    if word == "b":
                        st.bold = param != 0
                    elif word == "fs" and param is not None:
                        st.fs = max(1, min(param, 1000))
                    elif word == "s" and param is not None and 1 <= param <= 6:
                        st.heading_level = param
                    elif word in ("pard", "plain"):
                        st.bold = False
                        st.fs = 24
                        st.heading_level = 0
                    elif word in ("par", "line"):
                        out_events.append(("par", None))
                    elif word == "tab":
                        out_events.append(("text", ("\t", st.fs, st.bold, st.heading_level)))
                    elif word == "cell":
                        out_events.append(("cell", None))
                    elif word == "row":
                        out_events.append(("row", None))
                    elif word == "emdash":
                        out_events.append(("text", ("—", st.fs, st.bold, st.heading_level)))
                    elif word == "endash":
                        out_events.append(("text", ("–", st.fs, st.bold, st.heading_level)))
                    elif word in ("lquote", "rquote"):
                        out_events.append(("text", ("'", st.fs, st.bold, st.heading_level)))
                    elif word in ("ldblquote", "rdblquote"):
                        out_events.append(("text", ('"', st.fs, st.bold, st.heading_level)))
            else:
                _flush_hex()
                pending_high_surrogate = None
                i += 1
        elif ch in ("\r", "\n"):
            i += 1
        else:
            _flush_hex()
            pending_high_surrogate = None
            if not st.skip:
                out_events.append(("text", (ch, st.fs, st.bold, st.heading_level)))
            i += 1

    _flush_hex()

    # Reconstruct paragraphs and RTF tables
    md_blocks: list[str] = []
    tables: list[dict[str, Any]] = []
    cur_text: list[str] = []
    cur_max_fs = 24
    cur_all_bold = True
    cur_has_text = False
    cur_heading = 0

    current_row: list[str] = []
    current_table_rows: list[list[str]] = []

    def _flush_table() -> None:
        nonlocal current_table_rows
        if current_table_rows:
            max_cols = max(len(r) for r in current_table_rows)
            norm = [r + [""] * (max_cols - len(r)) for r in current_table_rows]
            cols = norm[0]
            body = norm[1:]
            tables.append({"name": f"Table{len(tables) + 1}", "columns": cols, "rows": body})
            md_blocks.append(_render_markdown_table(cols, body))
            current_table_rows = []

    def _flush_paragraph() -> None:
        nonlocal cur_text, cur_max_fs, cur_all_bold, cur_has_text, cur_heading
        raw = "".join(cur_text).strip()
        if raw:
            _flush_table()
            if cur_heading > 0:
                md_blocks.append(f"{'#' * cur_heading} {raw}")
            elif cur_max_fs >= 36:
                md_blocks.append(f"# {raw}")
            elif cur_max_fs >= 28 or (cur_all_bold and len(raw) <= 80 and not raw.endswith(".")):
                md_blocks.append(f"## {raw}")
            else:
                md_blocks.append(raw)
        cur_text = []
        cur_max_fs = 24
        cur_all_bold = True
        cur_has_text = False
        cur_heading = 0

    for ev_type, payload in out_events:
        if ev_type == "text":
            piece, fs, bold, hlevel = payload
            cur_text.append(piece)
            if piece.strip():
                cur_has_text = True
                cur_max_fs = max(cur_max_fs, fs)
                if not bold:
                    cur_all_bold = False
                if hlevel > 0:
                    cur_heading = hlevel
        elif ev_type == "cell":
            current_row.append("".join(cur_text).strip())
            cur_text = []
            cur_max_fs = 24
            cur_all_bold = True
            cur_has_text = False
            cur_heading = 0
        elif ev_type == "row":
            if cur_text and "".join(cur_text).strip():
                current_row.append("".join(cur_text).strip())
                cur_text = []
            if current_row:
                current_table_rows.append(current_row)
                current_row = []
        elif ev_type == "par":
            _flush_paragraph()

    _flush_paragraph()
    _flush_table()

    return {
        "metadata": {
            "paragraph_count": len(md_blocks),
            "table_count": len(tables),
        },
        "tables": tables,
        "markdown": "\n\n".join(md_blocks),
    }


# ---------------------------------------------------------------------------
# 5. IRS FIRE Fixed-Width 1099 (.fire / .txt) Extractor
# ---------------------------------------------------------------------------

_IRS_RETURN_TYPES: dict[str, str] = {
    "A": "1099-MISC",
    "NE": "1099-NEC",
    "6": "1099-INT",
    "1": "1099-DIV",
    "B": "1099-B",
    "9": "1099-R",
    "MC": "1099-K",
    "3": "1099-G",
    "5": "1099-C",
    "S": "1099-S",
    "7": "1099-PATR",
    "2": "1098",
}

_FIRE_AMOUNT_CODES: tuple[str, ...] = (
    "1", "2", "3", "4", "5", "6", "7", "8", "9",
    "A", "B", "C", "D", "E", "F", "G", "H", "J",
)

_FIRE_VALID_EIN_PREFIXES: frozenset[str] = frozenset(
    {
        *(f"{n:02d}" for n in range(1, 7)),
        *(f"{n:02d}" for n in range(10, 17)),
        *(f"{n:02d}" for n in range(20, 28)),
        *(f"{n:02d}" for n in range(30, 49)),
        *(f"{n:02d}" for n in range(50, 69)),
        *(f"{n:02d}" for n in range(71, 78)),
        *(f"{n:02d}" for n in range(80, 89)),
        *(f"{n:02d}" for n in range(90, 96)),
        "98",
        "99",
    }
)

_FIRE_BUSINESS_TOKENS: frozenset[str] = frozenset(
    {
        "LLC", "INC", "CORP", "CORPORATION", "LTD", "LP", "LLP", "PLLC", "PC", "PA",
        "CO", "COMPANY", "HOLDINGS", "GROUP", "SERVICES", "PARTNERS", "TRUST",
        "BANK", "ASSOCIATION", "ENTERPRISES", "SYSTEMS", "SOLUTIONS", "LABS",
    }
)


def _infer_fire_payer_tin_type(raw_tin: str, payer_name: str) -> str:
    """Return '2' (SSN) for sole-proprietor payers whose TIN is not a valid EIN campus prefix, else '1' (EIN)."""
    digits = re.sub(r"\D", "", raw_tin or "")
    if len(digits) == 9 and digits[:2] not in _FIRE_VALID_EIN_PREFIXES:
        area = int(digits[:3])
        group = int(digits[3:5])
        serial = int(digits[5:])
        if area not in (0, 666) and group != 0 and serial != 0:
            tokens = {tok.rstrip(".,") for tok in (payer_name or "").upper().split()}
            if not (tokens & _FIRE_BUSINESS_TOKENS):
                return "2"
    return "1"


def _mask_tin(tin: str, tin_type: str = "") -> str:
    digits = re.sub(r"\D", "", tin)
    if len(digits) != 9:
        return "***-**-****" if digits else ""
    if tin_type == "1":  # EIN
        return f"**-***{digits[5:]}"
    return f"***-**-{digits[5:]}"


def _format_tin(tin: str, tin_type: str, unmask: bool) -> str:
    """Format TIN: masked by default, or raw unhyphenated 9-digit IRS IRIS string when unmasked."""
    digits = re.sub(r"\D", "", tin)
    if not digits:
        return ""
    if not unmask:
        return _mask_tin(digits, tin_type)
    return digits


def _parse_cents_strict(raw: str, *, allow_negative: bool = False) -> tuple[Decimal, str | None]:
    """Parse fixed-width cent string strictly, returning (Decimal, error_reason_or_None)."""
    digits = raw.strip()
    if not digits:
        return Decimal("0.00"), None
    if digits.startswith("-"):
        if not allow_negative:
            return Decimal("0.00"), f"disallowed negative amount {digits!r}"
        rest = digits[1:].strip()
        if rest and rest.isdigit():
            return (Decimal(-int(rest)) / Decimal(100)).quantize(Decimal("0.01")), None
        return Decimal("0.00"), f"non-numeric negative amount {digits!r}"
    if not digits.isdigit():
        return Decimal("0.00"), f"non-numeric amount {digits!r}"
    return (Decimal(int(digits)) / Decimal(100)).quantize(Decimal("0.01")), None


def _parse_cents(raw: str, *, allow_negative: bool = False) -> Decimal:
    val, _ = _parse_cents_strict(raw, allow_negative=allow_negative)
    return val


def _looks_like_irs_fire(data: bytes) -> bool:
    # Strict 1:1 latin-1 decoding preserves exact 750-byte IRS Pub. 1220 record offsets.
    text = data[:4096].decode("latin-1")
    if not text:
        return False
    if "\n" not in text and "\r" not in text and len(data) >= 750 and len(data) % 750 == 0:
        first = text[:750]
    else:
        lines = [ln for ln in re.split(r"\r\n|\n|\r", text) if ln]
        if not lines:
            return False
        first = lines[0]
    return len(first) >= 748 and first[0] in {"T", "A", "B"} and first[1:5].isdigit()


def _fire_withholding_slot_idx(form_type: str) -> int:
    """Return 0-based amount slot index for Federal Income Tax Withheld (1099-DIV='A'=9, others='4'=3)."""
    return 9 if form_type == "1099-DIV" else 3


def extract_fire(data: bytes, *, unmask_tin: bool = False, **_: Any) -> dict[str, Any]:
    """Parse IRS Pub. 1220 FIRE 750-byte fixed-width 1099 records (T/A/B/C/K/F) into JSON + IRIS CSV rows."""
    # Strict 1:1 latin-1 decoding preserves exact 750-byte Pub. 1220 fixed-width offsets even with high bytes.
    text = data.decode("latin-1")
    if "\n" not in text and "\r" not in text and len(text) >= 750 and len(text) % 750 == 0:
        raw_lines = [text[i : i + 750] for i in range(0, len(text), 750)]
    else:
        # Split strictly on CR/LF only (never on U+0085 NEL / VT / FF!)
        norm = text.replace("\r\n", "\n").replace("\r", "\n")
        if norm.endswith("\n"):
            norm = norm[:-1]
        split_lines = [ln for ln in norm.split("\n") if ln.strip()]
        if len(split_lines) == 1 and len(split_lines[0]) > 750 and len(split_lines[0]) % 750 == 0:
            blob = split_lines[0]
            raw_lines = [blob[i : i + 750] for i in range(0, len(blob), 750)]
        else:
            raw_lines = split_lines
    if not raw_lines:
        raise ExtractionError("parse_error", "Empty IRS FIRE input.")

    transmitter: dict[str, Any] = {}
    payers: list[dict[str, Any]] = []
    payees: list[dict[str, Any]] = []
    c_records: list[dict[str, Any]] = []
    k_records: list[dict[str, Any]] = []
    f_record: dict[str, Any] = {}
    length_warnings: list[str] = []
    amount_errors: list[str] = []
    structure_errors: list[str] = []

    payer_groups: list[dict[str, Any]] = []
    current_group: dict[str, Any] | None = None
    current_payer: dict[str, Any] | None = None

    for line_no, line in enumerate(raw_lines, start=1):
        rec_type = line[0:1]
        if len(line) not in (748, 750):
            length_warnings.append(f"Line {line_no} ({rec_type}): length {len(line)} (expected 750)")
        rec = line.ljust(750)

        if rec_type == "T":
            transmitter = {
                "payment_year": rec[1:5].strip(),
                "prior_year_indicator": rec[5:6].strip(),
                "transmitter_tin": _format_tin(rec[6:15], "1", unmask_tin),
                "tcc": rec[15:20].strip(),
                "test_indicator": rec[27:28].strip(),
                "transmitter_name": (rec[29:69].strip() + " " + rec[69:109].strip()).strip(),
                "company_name": rec[109:149].strip(),
                "city": rec[229:269].strip(),
                "state": rec[269:271].strip(),
                "zip": rec[271:280].strip(),
                "declared_payee_count": int(rec[295:303].strip() or 0) if rec[295:303].strip().isdigit() else 0,
                "contact_name": rec[303:343].strip(),
                "contact_email": rec[358:408].strip(),
            }
        elif rec_type == "A":
            ret_code = rec[25:27].strip().upper()
            payer_name = (rec[52:92].strip() + " " + rec[92:132].strip()).strip()
            raw_payer_tin = rec[11:20]
            p_tin_code = _infer_fire_payer_tin_type(raw_payer_tin, payer_name)
            current_payer = {
                "payer_index": len(payers) + 1,
                "payment_year": rec[1:5].strip(),
                "cfsf_indicator": rec[5:6].strip(),
                "payer_tin_type": "SSN" if p_tin_code == "2" else "EIN",
                "payer_tin": _format_tin(raw_payer_tin, p_tin_code, unmask_tin),
                "payer_name_control": rec[20:24].strip(),
                "return_type_code": ret_code,
                "form_type": _IRS_RETURN_TYPES.get(ret_code, f"1099-{ret_code}"),
                "amount_codes": rec[27:45].strip(),
                "payer_name": payer_name,
                "address": rec[133:173].strip(),
                "city": rec[173:213].strip(),
                "state": rec[213:215].strip(),
                "zip": rec[215:224].strip(),
            }
            payers.append(current_payer)
            current_group = {
                "payer": current_payer,
                "payees": [],
                "c_record": None,
                "k_records": [],
            }
            payer_groups.append(current_group)
        elif rec_type == "B":
            if current_group is None:
                structure_errors.append(f"Line {line_no}: orphan B-record appeared before any Payer 'A' record")
            tin_type = rec[10:11].strip()
            form_type = current_payer["form_type"] if current_payer else "1099"
            wh_slot_idx = _fire_withholding_slot_idx(form_type)
            amounts: dict[str, str] = {}
            slot_decimals: dict[str, Decimal] = {}
            total_payments = Decimal("0.00")
            fed_withheld = Decimal("0.00")
            for idx, code in enumerate(_FIRE_AMOUNT_CODES):
                start = 54 + idx * 12
                allow_neg_slot = form_type == "1099-B" and idx != 3
                val, amt_err = _parse_cents_strict(rec[start : start + 12], allow_negative=allow_neg_slot)
                if amt_err is not None:
                    amount_errors.append(f"Line {line_no} (B Payment Amount {code}): {amt_err}")
                slot_decimals[code] = val
                if val != Decimal("0.00"):
                    amounts[f"amount_{idx + 1}"] = f"{val:.2f}"
                if idx == wh_slot_idx:
                    fed_withheld = val
                else:
                    total_payments += val
            state_tax, st_err = _parse_cents_strict(rec[722:734], allow_negative=False)
            if st_err is not None:
                amount_errors.append(f"Line {line_no} (B State Tax Withheld): {st_err}")
            local_tax, loc_err = _parse_cents_strict(rec[734:746], allow_negative=False)
            if loc_err is not None:
                amount_errors.append(f"Line {line_no} (B Local Tax Withheld): {loc_err}")
            foreign_country_ind = rec[286:287].strip()
            payee_name_1 = rec[287:327].strip()
            payee_name_2 = rec[327:367].strip()
            payee = {
                "payment_year": rec[1:5].strip(),
                "corrected": rec[5:6].strip(),
                "form_type": form_type,
                "payer_tin_type": current_payer["payer_tin_type"] if current_payer else "EIN",
                "payer_tin": current_payer["payer_tin"] if current_payer else "",
                "payer_name": current_payer["payer_name"] if current_payer else "",
                "tin_type": "EIN" if tin_type == "1" else "SSN/ITIN",
                "payee_tin": _format_tin(rec[11:20], tin_type, unmask_tin),
                "account_number": rec[20:40].strip(),
                "foreign_country_indicator": foreign_country_ind,
                "payee_name_1": payee_name_1,
                "payee_name_2": payee_name_2,
                "payee_name": (payee_name_1 + " " + payee_name_2).strip(),
                "address": rec[367:407].strip(),
                "city": rec[447:487].strip(),
                "state": rec[487:489].strip(),
                "zip": rec[489:498].strip(),
                "amounts": amounts,
                "total_amount": f"{total_payments:.2f}",
                "federal_tax_withheld": f"{fed_withheld:.2f}" if fed_withheld != Decimal("0.00") else "",
                "state_tax_withheld": f"{state_tax:.2f}" if state_tax != Decimal("0.00") else "",
                "local_tax_withheld": f"{local_tax:.2f}" if local_tax != Decimal("0.00") else "",
                "cfsf_state_code": rec[746:748].strip(),
                "_slot_decimals": slot_decimals,
                "_state_tax_dec": state_tax,
                "_local_tax_dec": local_tax,
            }
            payees.append(payee)
            if current_group is not None:
                current_group["payees"].append(payee)
        elif rec_type == "C":
            cnt_raw = rec[1:9].strip()
            form_type = current_payer["form_type"] if current_payer else "1099"
            ctrl_total = Decimal("0.00")
            c_slots: dict[str, Decimal] = {}
            for idx, code in enumerate(_FIRE_AMOUNT_CODES):
                start = 15 + idx * 18
                allow_neg_slot = form_type == "1099-B" and idx != 3
                val, amt_err = _parse_cents_strict(rec[start : start + 18], allow_negative=allow_neg_slot)
                if amt_err is not None:
                    amount_errors.append(f"Line {line_no} (C Control Total {code}): {amt_err}")
                c_slots[code] = val
                ctrl_total += val
            c_entry = {
                "payer_name": current_payer["payer_name"] if current_payer else "",
                "declared_payees": int(cnt_raw) if cnt_raw.isdigit() else 0,
                "control_total": f"{ctrl_total:.2f}",
                "slot_totals": {k: f"{v:.2f}" for k, v in c_slots.items() if v != Decimal("0.00")},
            }
            c_records.append(c_entry)
            if current_group is None:
                structure_errors.append(f"Line {line_no}: orphan C-record appeared before any Payer 'A' record")
            elif current_group["c_record"] is not None:
                structure_errors.append(
                    f"Line {line_no}: duplicate Control 'C' record for Payer #{current_group['payer']['payer_index']}"
                )
            else:
                current_group["c_record"] = {
                    **c_entry,
                    "_slot_decimals": c_slots,
                }
        elif rec_type == "K":
            cnt_raw = rec[1:9].strip()
            form_type = current_payer["form_type"] if current_payer else "1099"
            ctrl_total = Decimal("0.00")
            k_slots: dict[str, Decimal] = {}
            for idx, code in enumerate(_FIRE_AMOUNT_CODES):
                start = 15 + idx * 18
                allow_neg_slot = form_type == "1099-B" and idx != 3
                val, amt_err = _parse_cents_strict(rec[start : start + 18], allow_negative=allow_neg_slot)
                if amt_err is not None:
                    amount_errors.append(f"Line {line_no} (K State Control Total {code}): {amt_err}")
                k_slots[code] = val
                ctrl_total += val
            k_state_tax, kst_err = _parse_cents_strict(rec[706:724], allow_negative=False)
            if kst_err is not None:
                amount_errors.append(f"Line {line_no} (K State Tax Withheld): {kst_err}")
            k_local_tax, kloc_err = _parse_cents_strict(rec[724:742], allow_negative=False)
            if kloc_err is not None:
                amount_errors.append(f"Line {line_no} (K Local Tax Withheld): {kloc_err}")
            k_entry = {
                "cfsf_state_code": rec[746:748].strip(),
                "declared_payees": int(cnt_raw) if cnt_raw.isdigit() else 0,
                "control_total": f"{ctrl_total:.2f}",
                "state_tax_withheld": f"{k_state_tax:.2f}",
                "local_tax_withheld": f"{k_local_tax:.2f}",
                "slot_totals": {k: f"{v:.2f}" for k, v in k_slots.items() if v != Decimal("0.00")},
            }
            k_records.append(k_entry)
            if current_group is None:
                structure_errors.append(f"Line {line_no}: orphan K-record appeared before any Payer 'A' record")
            else:
                current_group["k_records"].append(
                    {
                        **k_entry,
                        "_slot_decimals": k_slots,
                        "_state_tax_dec": k_state_tax,
                        "_local_tax_dec": k_local_tax,
                    }
                )
        elif rec_type == "F":
            a_cnt = rec[1:9].strip()
            b_cnt = rec[49:57].strip()
            f_record = {
                "declared_payers": int(a_cnt) if a_cnt.isdigit() else 0,
                "declared_payees": int(b_cnt) if b_cnt.isdigit() else 0,
            }

    if not (transmitter or payers or payees):
        raise ExtractionError("parse_error", "No valid IRS FIRE T/A/B records found.")

    if not transmitter:
        structure_errors.append("Missing required Transmitter 'T' record")
    if not f_record:
        structure_errors.append("Missing required End of Transmission 'F' record")

    # Real per-slot B-vs-C, B-vs-K, and C/T payee count reconciliation tie-outs
    payer_tie_outs: list[dict[str, Any]] = []
    state_tie_outs: list[dict[str, Any]] = []
    for grp in payer_groups:
        grp_payer = grp["payer"]
        grp_payees = grp["payees"]
        c_rec = grp["c_record"]

        b_slot_sums = {
            code: sum((p["_slot_decimals"][code] for p in grp_payees), Decimal("0.00"))
            for code in _FIRE_AMOUNT_CODES
        }
        c_slot_mismatches: dict[str, dict[str, str]] = {}
        if c_rec is None:
            c_count_match = False
            c_passed = False
        else:
            c_count_match = c_rec["declared_payees"] == len(grp_payees)
            for code in _FIRE_AMOUNT_CODES:
                comp = b_slot_sums[code]
                ctrl = c_rec["_slot_decimals"][code]
                if comp != ctrl:
                    c_slot_mismatches[code] = {
                        "computed": f"{comp:.2f}",
                        "control": f"{ctrl:.2f}",
                        "delta": f"{(comp - ctrl):.2f}",
                    }
            c_passed = c_count_match and len(c_slot_mismatches) == 0

        payer_tie_outs.append(
            {
                "payer_index": grp_payer["payer_index"],
                "payer_name": grp_payer["payer_name"],
                "form_type": grp_payer["form_type"],
                "b_payee_count": len(grp_payees),
                "c_declared_payees": c_rec["declared_payees"] if c_rec is not None else None,
                "payee_count_match": c_count_match,
                "slot_mismatches": c_slot_mismatches,
                "passed": c_passed,
            }
        )

        for k_rec in grp["k_records"]:
            cfs_code = k_rec["cfsf_state_code"]
            matching = [p for p in grp_payees if p["cfsf_state_code"] == cfs_code]
            k_count_match = len(matching) == k_rec["declared_payees"]
            k_slot_mismatches: dict[str, dict[str, str]] = {}
            for code in _FIRE_AMOUNT_CODES:
                comp = sum((p["_slot_decimals"][code] for p in matching), Decimal("0.00"))
                ctrl = k_rec["_slot_decimals"][code]
                if comp != ctrl:
                    k_slot_mismatches[code] = {
                        "computed": f"{comp:.2f}",
                        "control": f"{ctrl:.2f}",
                        "delta": f"{(comp - ctrl):.2f}",
                    }
            comp_st = sum((p["_state_tax_dec"] for p in matching), Decimal("0.00"))
            comp_loc = sum((p["_local_tax_dec"] for p in matching), Decimal("0.00"))
            st_match = comp_st == k_rec["_state_tax_dec"]
            loc_match = comp_loc == k_rec["_local_tax_dec"]
            k_passed = k_count_match and len(k_slot_mismatches) == 0 and st_match and loc_match
            state_tie_outs.append(
                {
                    "payer_index": grp_payer["payer_index"],
                    "cfsf_state_code": cfs_code,
                    "b_payee_count": len(matching),
                    "k_declared_payees": k_rec["declared_payees"],
                    "payee_count_match": k_count_match,
                    "slot_mismatches": k_slot_mismatches,
                    "state_tax_match": st_match,
                    "local_tax_match": loc_match,
                    "passed": k_passed,
                }
            )

    f_payer_match = (f_record.get("declared_payers") == len(payers)) if f_record else None
    f_payee_match = (f_record.get("declared_payees") in (0, len(payees))) if f_record else None
    t_payee_match = (transmitter.get("declared_payee_count") == len(payees)) if transmitter else None
    c_payee_match = bool(payer_tie_outs) and all(t["payee_count_match"] for t in payer_tie_outs)
    b_vs_c_passed = bool(payer_tie_outs) and all(t["passed"] for t in payer_tie_outs)
    b_vs_k_passed = all(kt["passed"] for kt in state_tie_outs)
    tie_out_passed = bool(
        b_vs_c_passed
        and b_vs_k_passed
        and (t_payee_match is True)
        and (f_payer_match is True)
        and (f_payee_match is True)
        and len(length_warnings) == 0
        and len(amount_errors) == 0
        and len(structure_errors) == 0
    )

    # Validation summary
    validation = {
        "tin_masked": not unmask_tin,
        "actual_payers": len(payers),
        "actual_payees": len(payees),
        "t_record_payee_match": t_payee_match,
        "c_record_payee_match": c_payee_match,
        "f_record_payer_match": f_payer_match,
        "f_record_payee_match": f_payee_match,
        "b_vs_c_passed": b_vs_c_passed,
        "b_vs_k_passed": b_vs_k_passed,
        "tie_out_passed": tie_out_passed,
        "payer_tie_outs": payer_tie_outs,
        "state_tie_outs": state_tie_outs,
        "length_warnings": length_warnings,
        "amount_errors": amount_errors,
        "structure_errors": structure_errors,
    }

    # IRIS-ready CSV columns & rows (blank "" for unused boxes; Total Payments excludes Fed Withheld)
    iris_columns = [
        "Tax Year",
        "Form Type",
        "Payer TIN Type",
        "Payer TIN",
        "Payer Name",
        "Payee TIN Type",
        "Payee TIN",
        "Payee Name",
        "Account Number",
        "Foreign Country Indicator",
        "Address",
        "City",
        "State",
        "ZIP",
        "Amount 1",
        "Federal Tax Withheld",
        "Total Payments",
        "State Tax Withheld",
    ]
    iris_rows = [
        [
            p["payment_year"],
            p["form_type"],
            p["payer_tin_type"],
            p["payer_tin"],
            p["payer_name"],
            p["tin_type"],
            p["payee_tin"],
            p["payee_name"],
            p["account_number"],
            p["foreign_country_indicator"],
            p["address"],
            p["city"],
            p["state"],
            p["zip"],
            p["amounts"].get("amount_1", ""),
            p["federal_tax_withheld"],
            p["total_amount"],
            p["state_tax_withheld"],
        ]
        for p in payees
    ]

    md_parts = ["# IRS FIRE 1099 Filing Extract"]
    if transmitter:
        md_parts.append(
            f"## Transmitter (T Record)\n\n"
            f"- **Payment Year:** {transmitter.get('payment_year', '')}\n"
            f"- **Transmitter:** {transmitter.get('transmitter_name', '')}\n"
            f"- **TCC:** {transmitter.get('tcc', '')}\n"
            f"- **TIN ({'Unmasked' if unmask_tin else 'Masked'}):** {transmitter.get('transmitter_tin', '')}"
        )
    if payers:
        p_cols = ["Form Type", "Payer TIN", "Payer Name", "City", "State", "ZIP"]
        p_rows = [[p["form_type"], p["payer_tin"], p["payer_name"], p["city"], p["state"], p["zip"]] for p in payers]
        md_parts.append("## Payers (A Records)\n\n" + _render_markdown_table(p_cols, p_rows))
    if iris_rows:
        md_parts.append("## Payees — IRIS-Ready Schedule (B Records)\n\n" + _render_markdown_table(iris_columns, iris_rows))

    tables = [
        {"name": "iris_1099_payees", "columns": iris_columns, "rows": iris_rows},
        {
            "name": "payers",
            "columns": ["payment_year", "form_type", "payer_tin", "payer_name", "city", "state", "zip"],
            "rows": [
                [p["payment_year"], p["form_type"], p["payer_tin"], p["payer_name"], p["city"], p["state"], p["zip"]]
                for p in payers
            ],
        },
    ]

    return {
        "metadata": {
            "transmitter": transmitter,
            "payer_count": len(payers),
            "payee_count": len(payees),
            "c_records": c_records,
            "k_records": k_records,
            "f_record": f_record,
            "validation": validation,
            "iris_csv_ready": True,
        },
        "tables": tables,
        "markdown": "\n\n".join(md_parts),
    }


# ---------------------------------------------------------------------------
# 6. Email (.eml, .mbox) Extractors
# ---------------------------------------------------------------------------


def _normalize_email_headers(headers: dict[str, str]) -> dict[str, str]:
    """Normalize email header values by unfolding whitespace and stripping control chars."""
    normalized: dict[str, str] = {}
    for k, v in headers.items():
        cleaned = re.sub(r"[\r\n\t]+", " ", str(v or "")).replace("\x00", "")
        cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
        normalized[k] = cleaned
    return normalized


def _safe_email_header(msg: email.message.Message, name: str) -> str:
    """Read an RFC 5322 header safely without crashing on malformed RFC 2047/address syntax."""
    try:
        val = msg.get(name, "")
        return str(val or "")
    except Exception:
        try:
            for k, v in msg.raw_items():
                if k.lower() == name.lower():
                    return str(v or "")
        except Exception:
            pass
        return ""


def _decode_email_payload(payload: bytes, charset: str | None) -> str:
    """Decode MIME body bytes respecting valid declared charset (including UTF-7) with safe fallback."""
    if not payload:
        return ""
    if charset:
        clean_cs = charset.strip().strip('"').strip("'")
        if clean_cs:
            try:
                return payload.decode(clean_cs)
            except (LookupError, UnicodeDecodeError, ValueError):
                pass
    return _decode_text(payload)


def _safe_part_payload_bytes(part: email.message.Message) -> bytes:
    """Safely extract decoded payload bytes from a MIME part even on corrupt base64/quoted-printable."""
    try:
        raw = part.get_payload(decode=True)
        if isinstance(raw, (bytes, bytearray)):
            return bytes(raw)
    except Exception:
        pass
    try:
        raw_un = part.get_payload(decode=False)
        if isinstance(raw_un, str):
            return raw_un.encode("utf-8", errors="replace")
        if isinstance(raw_un, (bytes, bytearray)):
            return bytes(raw_un)
    except Exception:
        pass
    return b""


def _parse_single_email(raw_bytes: bytes) -> dict[str, Any]:
    try:
        msg = email.message_from_bytes(raw_bytes, policy=email.policy.default)
    except Exception:
        msg = email.message_from_bytes(raw_bytes, policy=email.policy.compat32)
    headers = _normalize_email_headers(
        {
            "subject": _safe_email_header(msg, "Subject"),
            "from": _safe_email_header(msg, "From"),
            "to": _safe_email_header(msg, "To"),
            "cc": _safe_email_header(msg, "Cc"),
            "date": _safe_email_header(msg, "Date"),
            "message_id": _safe_email_header(msg, "Message-ID"),
        }
    )

    plain_parts: list[str] = []
    html_parts: list[str] = []
    attachments: list[dict[str, Any]] = []

    if msg.is_multipart():
        for part in msg.walk():
            try:
                ctype = (part.get_content_type() or "application/octet-stream").lower()
            except Exception:
                ctype = "application/octet-stream"
            try:
                disp = (part.get_content_disposition() or "").lower()
            except Exception:
                disp = ""
            try:
                fname = part.get_filename()
            except Exception:
                fname = None

            if part.is_multipart():
                # Record nested message/rfc822 attachments explicitly before walking their subparts
                if ctype == "message/rfc822" and (disp == "attachment" or fname):
                    try:
                        nested_bytes = part.as_bytes()
                    except Exception:
                        nested_bytes = b""
                    attachments.append(
                        {
                            "filename": fname or "embedded_message.eml",
                            "content_type": ctype,
                            "size_bytes": len(nested_bytes),
                            "sha256": hashlib.sha256(nested_bytes).hexdigest(),
                            "disposition": disp or "attachment",
                        }
                    )
                continue

            payload = _safe_part_payload_bytes(part)
            try:
                charset = part.get_content_charset()
            except Exception:
                charset = None

            if disp == "attachment" or fname:
                attachments.append(
                    {
                        "filename": fname or "unnamed_attachment",
                        "content_type": ctype,
                        "size_bytes": len(payload),
                        "sha256": hashlib.sha256(payload).hexdigest(),
                        "disposition": disp or "attachment",
                    }
                )
            elif ctype == "text/plain":
                plain_parts.append(_decode_email_payload(payload, charset).strip())
            elif ctype == "text/html":
                html_parts.append(_strip_html(_decode_email_payload(payload, charset)))
    else:
        payload = _safe_part_payload_bytes(msg)
        try:
            charset = msg.get_content_charset()
        except Exception:
            charset = None
        try:
            top_ctype = (msg.get_content_type() or "text/plain").lower()
        except Exception:
            top_ctype = "text/plain"
        if top_ctype == "text/html":
            html_parts.append(_strip_html(_decode_email_payload(payload, charset)))
        else:
            plain_parts.append(_decode_email_payload(payload, charset).strip())

    body = "\n\n".join(p for p in plain_parts if p) or "\n\n".join(p for p in html_parts if p)
    return {"headers": headers, "body": body, "attachments": attachments}


def extract_eml(data: bytes, **_: Any) -> dict[str, Any]:
    """Parse RFC 5322 .eml message with headers, body, and SHA-256 attachment manifest."""
    parsed = _parse_single_email(data)
    h = parsed["headers"]
    attachments = parsed["attachments"]

    md_parts = [
        f"# Email: {h['subject'] or '(No Subject)'}",
        "\n".join(
            [
                f"- **From:** {h['from']}",
                f"- **To:** {h['to']}",
                *([] if not h["cc"] else [f"- **Cc:** {h['cc']}"]),
                f"- **Date:** {h['date']}",
                *([] if not h["message_id"] else [f"- **Message-ID:** `{h['message_id']}`"]),
            ]
        ),
        "## Body\n\n" + (parsed["body"] or "_(Empty message body)_"),
    ]

    tables: list[dict[str, Any]] = []
    if attachments:
        cols = ["filename", "content_type", "size_bytes", "sha256", "disposition"]
        rows = [[a[c] for c in cols] for a in attachments]
        tables.append({"name": "attachments", "columns": cols, "rows": rows})
        md_parts.append("## Attachment Manifest\n\n" + _render_markdown_table(cols, rows))

    return {
        "metadata": {
            "headers": h,
            "attachment_count": len(attachments),
            "attachments": attachments,
        },
        "tables": tables,
        "markdown": "\n\n".join(md_parts),
    }


def extract_mbox(data: bytes, **_: Any) -> dict[str, Any]:
    """Parse RFC 4155 .mbox mailbox strictly in memory into messages & attachment manifests."""
    # Split on mbox "From " envelope lines at start of file or after newline
    raw_messages = re.split(rb"(?m)^From [^\r\n]*\r?\n", data)
    raw_messages = [m for m in raw_messages if m.strip()]
    if not raw_messages:
        raise ExtractionError("parse_error", "No messages found in MBOX archive.")

    msg_rows: list[list[Any]] = []
    att_rows: list[list[Any]] = []
    md_parts: list[str] = [f"# Mailbox Archive (MBOX — {len(raw_messages)} messages)"]

    for idx, raw_msg in enumerate(raw_messages, start=1):
        parsed = _parse_single_email(raw_msg)
        h = parsed["headers"]
        atts = parsed["attachments"]
        msg_rows.append([str(idx), h["date"], h["from"], h["to"], h["subject"], str(len(atts))])
        for a in atts:
            att_rows.append([str(idx), a["filename"], a["content_type"], str(a["size_bytes"]), a["sha256"]])

        md_parts.append(
            f"## Message {idx}: {h['subject'] or '(No Subject)'}\n\n"
            f"- **From:** {h['from']}\n"
            f"- **To:** {h['to']}\n"
            f"- **Date:** {h['date']}\n\n"
            f"{parsed['body'] or '_(Empty body)_'}"
        )

    tables: list[dict[str, Any]] = [
        {"name": "messages", "columns": ["index", "date", "from", "to", "subject", "attachment_count"], "rows": msg_rows}
    ]
    if att_rows:
        tables.append(
            {
                "name": "attachments",
                "columns": ["message_index", "filename", "content_type", "size_bytes", "sha256"],
                "rows": att_rows,
            }
        )

    return {
        "metadata": {
            "message_count": len(raw_messages),
            "attachment_count": len(att_rows),
        },
        "tables": tables,
        "markdown": "\n\n".join(md_parts),
    }


# ---------------------------------------------------------------------------
# 7. Office (.docx, .xlsx, .csv, .xps) Extractors
# ---------------------------------------------------------------------------


def extract_docx(data: bytes, **_: Any) -> dict[str, Any]:
    """Parse OOXML .docx word/document.xml preserving headings, paragraphs, and tables."""
    with _open_zip(data, "docx") as zf:
        if "word/document.xml" not in zf.namelist():
            raise ExtractionError("parse_error", "DOCX archive missing word/document.xml.")
        root = _safe_xml_fromstring(zf.read("word/document.xml"), "DOCX")
        core_meta: dict[str, str] = {}
        if "docProps/core.xml" in zf.namelist():
            try:
                core_root = _safe_xml_fromstring(zf.read("docProps/core.xml"), "DOCX")
                for el in core_root.iter():
                    ln = _local_name(el.tag)
                    if ln in {"title", "subject", "creator", "created", "modified"}:
                        val = "".join(el.itertext()).strip()
                        if val:
                            core_meta[ln] = val
            except ExtractionError as exc:
                if exc.code == "unsafe_xml":
                    raise

    body = None
    for elem in root.iter():
        if _local_name(elem.tag) == "body":
            body = elem
            break
    if body is None:
        raise ExtractionError("parse_error", "DOCX document.xml missing w:body.")

    md_blocks: list[str] = []
    tables: list[dict[str, Any]] = []

    def _para_text(p_elem: ET.Element) -> str:
        parts: list[str] = []
        for sub in p_elem.iter():
            ln = _local_name(sub.tag)
            if ln == "t" and sub.text:
                parts.append(sub.text)
            elif ln == "tab":
                parts.append("\t")
            elif ln == "br":
                parts.append("\n")
        return "".join(parts).strip()

    def _para_heading_level(p_elem: ET.Element) -> int:
        for sub in p_elem:
            if _local_name(sub.tag) == "pPr":
                for prop in sub:
                    if _local_name(prop.tag) == "pStyle":
                        for k, v in prop.attrib.items():
                            if _local_name(k) == "val":
                                m = re.match(r"(?i)^Heading(\d)$", v)
                                if m:
                                    return int(m.group(1))
                                if v.lower() == "title":
                                    return 1
        return 0

    for child in body:
        lname = _local_name(child.tag)
        if lname == "p":
            txt = _para_text(child)
            if not txt:
                continue
            level = _para_heading_level(child)
            if level > 0:
                md_blocks.append(f"{'#' * level} {txt}")
            else:
                md_blocks.append(txt)
        elif lname == "tbl":
            rows: list[list[str]] = []
            for tr in child:
                if _local_name(tr.tag) != "tr":
                    continue
                row: list[str] = []
                for tc in tr:
                    if _local_name(tc.tag) == "tc":
                        cell_txt = " ".join(_para_text(p) for p in tc if _local_name(p.tag) == "p").strip()
                        row.append(cell_txt)
                if row:
                    rows.append(row)
            if rows:
                max_cols = max(len(r) for r in rows)
                norm = [r + [""] * (max_cols - len(r)) for r in rows]
                cols, t_rows = norm[0], norm[1:]
                tables.append({"name": f"Table{len(tables) + 1}", "columns": cols, "rows": t_rows})
                md_blocks.append(_render_markdown_table(cols, t_rows))

    return {
        "metadata": {**core_meta, "table_count": len(tables)},
        "tables": tables,
        "markdown": "\n\n".join(md_blocks),
    }


def _col_letters_to_index(ref: str) -> int:
    letters = "".join(ch for ch in ref if ch.isalpha()).upper()
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return max(0, idx - 1)


def extract_xlsx(data: bytes, **_: Any) -> dict[str, Any]:
    """Pure-ZIP OOXML .xlsx extractor handling sharedStrings, inlineStr, numbers, and sparse cells."""
    with _open_zip(data, "xlsx") as zf:
        names = set(zf.namelist())
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in names:
            ss_root = _safe_xml_fromstring(zf.read("xl/sharedStrings.xml"), "XLSX")
            for si in ss_root:
                if _local_name(si.tag) == "si":
                    shared_strings.append("".join(si.itertext()))

        rels_map: dict[str, str] = {}
        if "xl/_rels/workbook.xml.rels" in names:
            rels_root = _safe_xml_fromstring(zf.read("xl/_rels/workbook.xml.rels"), "XLSX")
            for rel in rels_root:
                if _local_name(rel.tag) == "Relationship":
                    target = rel.attrib.get("Target", "").lstrip("/")
                    if not target.startswith("xl/"):
                        target = f"xl/{target}"
                    rels_map[rel.attrib.get("Id", "")] = target

        sheets: list[tuple[str, str]] = []
        if "xl/workbook.xml" in names:
            wb_root = _safe_xml_fromstring(zf.read("xl/workbook.xml"), "XLSX")
            for elem in wb_root.iter():
                if _local_name(elem.tag) == "sheet":
                    sname = elem.attrib.get("name", "Sheet")
                    rid = ""
                    for k, v in elem.attrib.items():
                        if k.endswith("id"):
                            rid = v
                    target = rels_map.get(rid, "")
                    if target in names:
                        sheets.append((sname, target))

        if not sheets:
            sheet_files = sorted(n for n in names if re.match(r"^xl/worksheets/sheet\d+\.xml$", n, re.I))
            sheets = [(f"Sheet{i + 1}", p) for i, p in enumerate(sheet_files)]

        if not sheets:
            raise ExtractionError("parse_error", "XLSX archive contains no readable worksheets.")

        tables: list[dict[str, Any]] = []
        md_parts: list[str] = ["# Excel Workbook (XLSX)"]

        for sheet_name, sheet_path in sheets:
            s_root = _safe_xml_fromstring(zf.read(sheet_path), "XLSX")
            parsed_rows: list[list[str]] = []
            max_cols = 0

            for elem in s_root.iter():
                if _local_name(elem.tag) != "row":
                    continue
                row_map: dict[int, str] = {}
                col_cursor = 0
                for c_elem in elem:
                    if _local_name(c_elem.tag) != "c":
                        continue
                    ref = c_elem.attrib.get("r", "")
                    col_idx = _col_letters_to_index(ref) if ref else col_cursor
                    col_cursor = col_idx + 1
                    ctype = c_elem.attrib.get("t", "")
                    val = ""
                    if ctype == "inlineStr":
                        val = "".join(c_elem.itertext()).strip()
                    else:
                        v_el = next((ch for ch in c_elem if _local_name(ch.tag) == "v"), None)
                        raw_v = (v_el.text or "") if v_el is not None else ""
                        if ctype == "s" and raw_v.isdigit():
                            sidx = int(raw_v)
                            val = shared_strings[sidx] if 0 <= sidx < len(shared_strings) else raw_v
                        elif ctype == "b":
                            val = "TRUE" if raw_v == "1" else "FALSE"
                        else:
                            val = raw_v
                    row_map[col_idx] = val

                if row_map:
                    width = max(row_map.keys()) + 1
                    max_cols = max(max_cols, width)
                    parsed_rows.append([row_map.get(i, "") for i in range(width)])

            if not parsed_rows:
                continue
            normalized = [r + [""] * (max_cols - len(r)) for r in parsed_rows]
            cols, body = normalized[0], normalized[1:]
            tables.append({"name": sheet_name, "columns": cols, "rows": body})
            md_parts.append(f"## Sheet: {sheet_name}\n\n" + _render_markdown_table(cols, body))

    return {
        "metadata": {"sheet_count": len(tables)},
        "tables": tables,
        "markdown": "\n\n".join(md_parts),
    }


def extract_csv(data: bytes, **_: Any) -> dict[str, Any]:
    """Parse delimited CSV/TSV files deterministically into structured tables & Markdown."""
    text = _decode_text(data)
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel

    reader = csv.reader(io.StringIO(text), dialect)
    rows = [r for r in reader if any(cell.strip() for cell in r)]
    if not rows:
        raise ExtractionError("parse_error", "CSV input is empty.")

    max_cols = max(len(r) for r in rows)
    norm = [r + [""] * (max_cols - len(r)) for r in rows]
    cols, body = norm[0], norm[1:]
    tables = [{"name": "csv_data", "columns": cols, "rows": body}]
    md = "# Delimited Table (CSV)\n\n" + _render_markdown_table(cols, body)
    return {
        "metadata": {"row_count": len(body), "column_count": len(cols), "delimiter": dialect.delimiter},
        "tables": tables,
        "markdown": md,
    }


def extract_xps(data: bytes, **_: Any) -> dict[str, Any]:
    """Parse MS-XPS / OpenXPS ZIP packages extracting FixedPage Glyphs sorted by reading order."""
    with _open_zip(data, "xps") as zf:
        names = zf.namelist()
        fpage_files = sorted(
            (n for n in names if n.lower().endswith(".fpage")),
            key=lambda s: [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", s)],
        )
        if not fpage_files:
            raise ExtractionError("parse_error", "XPS archive contains no .fpage FixedPage XML entries.")

        md_parts: list[str] = ["# XPS Fixed Document"]
        page_summaries: list[list[str]] = []

        for page_num, fpage in enumerate(fpage_files, start=1):
            root = _safe_xml_fromstring(zf.read(fpage), "XPS")
            glyph_items: list[tuple[float, float, str]] = []
            for elem in root.iter():
                if _local_name(elem.tag) == "Glyphs":
                    ustr = elem.attrib.get("UnicodeString", "")
                    if not ustr:
                        continue
                    try:
                        oy = float(elem.attrib.get("OriginY", "0"))
                        ox = float(elem.attrib.get("OriginX", "0"))
                    except ValueError:
                        oy, ox = 0.0, 0.0
                    if not math.isfinite(oy):
                        oy = 0.0
                    if not math.isfinite(ox):
                        ox = 0.0
                    glyph_items.append((oy, ox, ustr))

            # Group into horizontal lines within 4.0pt Y tolerance
            glyph_items.sort(key=lambda t: (round(t[0] / 4.0), t[1]))
            lines: list[str] = []
            last_band: int | None = None
            buf: list[str] = []
            for oy, _ox, ustr in glyph_items:
                band = round(oy / 4.0)
                if last_band is not None and band != last_band:
                    lines.append(" ".join(buf).strip())
                    buf = []
                buf.append(ustr)
                last_band = band
            if buf:
                lines.append(" ".join(buf).strip())

            page_text = "\n".join(ln for ln in lines if ln)
            page_summaries.append([str(page_num), str(len(glyph_items)), str(len(page_text))])
            md_parts.append(f"## Page {page_num}\n\n{page_text or '_(No extractable glyphs)_'}")

    return {
        "metadata": {"page_count": len(fpage_files)},
        "tables": [{"name": "pages", "columns": ["page", "glyph_runs", "char_count"], "rows": page_summaries}],
        "markdown": "\n\n".join(md_parts),
    }


# ---------------------------------------------------------------------------
# 8. Pure-Python Legacy Binary Parsers (.mpp, .pub, .wpd, .mdb/.accdb, .pst)
# ---------------------------------------------------------------------------

_WBS_CODE_RE = re.compile(r"^(?:WBS[-_\s]*)?\d+(?:\.\d+){1,6}\b")

_ACCESS_PAGE_TYPES: dict[int, str] = {
    0x00: "db_header",
    0x01: "data",
    0x02: "tdef",
    0x03: "index_intermediate",
    0x04: "index_leaf",
    0x05: "usage_map",
}

_ACCESS_VERSIONS: dict[int, tuple[str, int]] = {
    0x00: ("Jet 3 (Access 97)", 2048),
    0x01: ("Jet 4 (Access 2000-2003)", 4096),
    0x02: ("ACE 12 (Access 2007)", 4096),
    0x03: ("ACE 14 (Access 2010)", 4096),
    0x04: ("ACE 15 (Access 2013)", 4096),
    0x05: ("ACE 16 (Access 2016+)", 4096),
}

_ACCESS_TABLE_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_ ]{1,62}$")

# Standard [MS-PST] compressible substitution cipher decode table (mpbbR)
_PST_COMPRESSIBLE_DECODE = bytes(
    [
        0x47, 0xF1, 0xB4, 0xE6, 0x0B, 0x6A, 0x72, 0x48, 0x85, 0x4E, 0x9E, 0xEB, 0xE2, 0xF8, 0x94, 0x53,
        0xE0, 0xBB, 0xA0, 0x02, 0xE8, 0x5A, 0x09, 0xAB, 0xDB, 0xE3, 0xBA, 0xC6, 0x7C, 0xC3, 0x10, 0xDD,
        0x39, 0x05, 0x96, 0x30, 0xF5, 0x37, 0x60, 0x82, 0x8C, 0xC9, 0x13, 0x4A, 0x6B, 0x1D, 0xF3, 0xFB,
        0x8F, 0x26, 0x97, 0xCA, 0x91, 0x17, 0x01, 0xC4, 0x32, 0x2D, 0x6E, 0x31, 0x95, 0xFF, 0xD9, 0x23,
        0xD1, 0x00, 0x5E, 0x79, 0xDC, 0x44, 0x3B, 0x1A, 0x28, 0xC5, 0x61, 0x57, 0x20, 0x90, 0x3D, 0x83,
        0xB9, 0x43, 0xBE, 0x67, 0xD2, 0x46, 0x42, 0x76, 0xC0, 0x6D, 0x5B, 0x7E, 0xB2, 0x0F, 0x16, 0x29,
        0x3C, 0xA9, 0x03, 0x54, 0x0D, 0xDA, 0x5D, 0xDF, 0xF6, 0xB7, 0xC7, 0x62, 0xCD, 0x8D, 0x06, 0xD3,
        0x69, 0x5C, 0x86, 0xD6, 0x14, 0xF7, 0xA5, 0x66, 0x75, 0xAC, 0xB1, 0xE9, 0x45, 0x21, 0x70, 0x0C,
        0x87, 0x9F, 0x74, 0xA4, 0x22, 0x4C, 0x6F, 0xBF, 0x1F, 0x56, 0xAA, 0x2E, 0xB3, 0x78, 0x33, 0x50,
        0xB0, 0xA3, 0x92, 0xBC, 0xCF, 0x19, 0x1C, 0xA7, 0x63, 0xCB, 0x1E, 0x4D, 0x3E, 0x4B, 0x1B, 0x9B,
        0x4F, 0xE7, 0xF0, 0xEE, 0xAD, 0x3A, 0xB5, 0x59, 0x04, 0xEA, 0x40, 0x55, 0x25, 0x51, 0xE5, 0x7A,
        0x89, 0x38, 0x68, 0x52, 0x7B, 0xFC, 0x27, 0xAE, 0xD7, 0xBD, 0xFA, 0x07, 0xF4, 0xCC, 0x8E, 0x5F,
        0xEF, 0x35, 0x9C, 0x84, 0x2B, 0x15, 0xD5, 0x77, 0x34, 0x49, 0xB6, 0x12, 0x0A, 0x7F, 0x71, 0x88,
        0xFD, 0x9D, 0x18, 0x41, 0x7D, 0x93, 0xD8, 0x58, 0x2C, 0xCE, 0xFE, 0x24, 0xAF, 0xDE, 0xB8, 0x36,
        0xC8, 0xA1, 0x80, 0xA6, 0x99, 0x98, 0xA8, 0x2F, 0x0E, 0x81, 0x65, 0x73, 0xE4, 0xC2, 0xA2, 0x8A,
        0xD4, 0xE1, 0x11, 0xD0, 0x08, 0x8B, 0x2A, 0xF2, 0xED, 0x9A, 0x64, 0x3F, 0xC1, 0x6C, 0xF9, 0xEC,
    ]
)

_PST_KNOWN_FOLDERS = (
    "Top of Personal Folders",
    "Top of Outlook data file",
    "Inbox",
    "Sent Items",
    "Deleted Items",
    "Drafts",
    "Outbox",
    "Calendar",
    "Contacts",
    "Journal",
    "Notes",
    "Tasks",
    "Junk E-mail",
)

_WP6_TYPO_CHARSET4: dict[int, str] = {
    0: "•",
    1: "◦",
    2: "▪",
    28: "‘",
    29: "’",
    30: "‚",
    31: "“",
    32: "”",
    33: "–",
    34: "—",
    36: "™",
    37: "®",
    38: "©",
    41: "…",
}


_MPP_TASK_ID_RE = re.compile(
    r"(?:\[(T-\d+|\d{1,6})\]|(?:^|\b)(?:Task\s*#?\s*|ID\s*[:#]\s*)(T-\d+|\d{1,6})\b)",
    re.IGNORECASE,
)
_MPP_DURATION_RE = re.compile(
    r"\b(\d+(?:\.\d+)?\s*(?:days?|hrs?|hours?|wks?|weeks?|d|h|w))\b", re.IGNORECASE
)
_MPP_PRED_RE = re.compile(
    r"(?i)\b(?:pred(?:ecessors?)?|depends\s+on)\s*[:=]\s*([A-Za-z0-9_.,+\-\s]+)"
)
_MPP_LINK_TOKEN_RE = re.compile(
    r"\b(T-\d+|\d+(?:\.\d+){1,6}|\d+)\s*(FS|SS|FF|SF)?(?:\s*([+-]\s*\d+[dhw]?))?\b",
    re.IGNORECASE,
)


def extract_mpp_native(data: bytes, **_: Any) -> dict[str, Any]:
    """Pure-Python OLE2 CFBF extractor for Microsoft Project (.mpp) schedules."""
    try:
        ole = parse_ole2(data)
    except OLE2ParseError as exc:
        raise ExtractionError("parse_error", f"Invalid Microsoft Project OLE2 container: {exc}") from exc

    stream_paths = list(ole.streams.keys())
    lower_paths = {p.lower() for p in stream_paths}
    lower_names = {p.rsplit("/", 1)[-1].lower() for p in stream_paths}

    if any("props14" in n or ("14" in n and "props" in n) for n in lower_names):
        project_format = "Microsoft Project 2010-2024 (MPP14)"
    elif any("props12" in n for n in lower_names):
        project_format = "Microsoft Project 2007 (MPP12)"
    elif any("props11" in n for n in lower_names):
        project_format = "Microsoft Project 2003 (MPP11)"
    elif any("props9" in n for n in lower_names):
        project_format = "Microsoft Project 2000 (MPP9)"
    elif any("props8" in n for n in lower_names):
        project_format = "Microsoft Project 98 (MPP8)"
    else:
        project_format = "Microsoft Project OLE2 Container"

    # Prioritize project task/WBS streams before generic streams
    def _stream_priority(path: str) -> tuple[int, str]:
        low = path.lower()
        if "summaryinformation" in low:
            return (9, low)
        if "tbkndtask" in low or "task" in low:
            return (0, low)
        if "tbkndcons" in low or "cons" in low:
            return (1, low)
        if "vardata" in low or "fixeddata" in low:
            return (2, low)
        if "props" in low or "project" in low:
            return (3, low)
        return (5, low)

    extracted_items: list[list[str]] = []
    wbs_strings: list[str] = []
    wbs_hierarchy_rows: list[list[str]] = []
    seen_wbs: set[str] = set()
    predecessor_rows: list[list[str]] = []
    seen_preds: set[tuple[str, str, str, str]] = set()
    seen_texts: set[str] = set()
    durations_detected = 0
    task_ids_detected = 0

    for spath in sorted(stream_paths, key=_stream_priority):
        if "summaryinformation" in spath.lower():
            continue
        payload = ole.streams[spath]
        if not payload:
            continue
        runs = extract_utf16le_runs(payload, min_chars=3, max_runs=500)
        if not runs:
            runs = extract_ascii_runs(payload, min_chars=4, max_runs=500)
        for text in runs:
            if text in seen_texts:
                continue
            seen_texts.add(text)

            # Explicit constraint stream line format: e.g. "102 -> 101 (FS +8h)" or "1.2 <- 1.1 (FS)"
            cons_m = re.match(
                r"^\s*([A-Za-z0-9_.-]+)\s*(<-|->)\s*([A-Za-z0-9_.-]+)(?:\s*\(\s*(FS|SS|FF|SF)\s*([^)]*)\))?",
                text,
                re.IGNORECASE,
            )
            if cons_m and ("cons" in spath.lower() or "pred" in spath.lower() or "task" in spath.lower()):
                left, arrow, right, ltype, lag = cons_m.groups()
                t_ref, p_ref = (left, right) if arrow == "<-" else (right, left)
                lt = (ltype or "FS").upper()
                lg = (lag or "0").strip() or "0"
                pkey = (t_ref, p_ref, lt, lg)
                if pkey not in seen_preds:
                    seen_preds.add(pkey)
                    predecessor_rows.append([t_ref, p_ref, lt, lg])

            wbs_match = _WBS_CODE_RE.match(text)
            wbs_hint = wbs_match.group(0).strip() if wbs_match else ""
            if wbs_hint:
                wbs_strings.append(text)
                if wbs_hint not in seen_wbs:
                    seen_wbs.add(wbs_hint)
                    parent_wbs = wbs_hint.rsplit(".", 1)[0] if "." in wbs_hint else ""
                    level = str(wbs_hint.count(".") + 1)
                    title_part = text[len(wbs_hint) :].strip(" -:|") or text
                    wbs_hierarchy_rows.append([wbs_hint, parent_wbs, level, title_part])

            tid_m = _MPP_TASK_ID_RE.search(text)
            task_id = (tid_m.group(1) or tid_m.group(2)) if tid_m else str(len(extracted_items) + 1)
            if tid_m:
                task_ids_detected += 1

            dur_m = _MPP_DURATION_RE.search(text)
            duration = dur_m.group(1) if dur_m else ""
            if duration:
                durations_detected += 1

            pred_summary = ""
            pred_m = _MPP_PRED_RE.search(text)
            if pred_m:
                pred_raw = pred_m.group(1).strip()
                pred_summary = pred_raw
                for lm in _MPP_LINK_TOKEN_RE.finditer(pred_raw):
                    p_ref = lm.group(1)
                    lt = (lm.group(2) or "FS").upper()
                    lg = re.sub(r"\s+", "", lm.group(3) or "0") or "0"
                    t_ref = wbs_hint or task_id
                    pkey = (t_ref, p_ref, lt, lg)
                    if pkey not in seen_preds:
                        seen_preds.add(pkey)
                        predecessor_rows.append([t_ref, p_ref, lt, lg])

            wbs_level = str(wbs_hint.count(".") + 1) if wbs_hint else ""
            extracted_items.append(
                [
                    str(len(extracted_items) + 1),
                    task_id,
                    wbs_hint,
                    wbs_level,
                    text,
                    duration,
                    pred_summary,
                    spath,
                    wbs_hint,
                ]
            )

    stream_rows = [
        [e.path, e.type_label, str(e.size)]
        for e in ole.entries
        if e.obj_type != 0
    ]

    props = dict(ole.properties)
    md_parts: list[str] = ["# Microsoft Project Schedule (MPP)"]
    meta_bullets = [
        f"- **Project Format:** {project_format}",
        f"- **OLE2 CFBF Version:** {ole.major_version}.{ole.minor_version} (sector size {ole.sector_size} bytes)",
        f"- **Streams Discovered:** {len(ole.streams)}",
    ]
    for k, v in props.items():
        meta_bullets.append(f"- **{k.replace('_', ' ').title()}:** {v}")
    md_parts.append("## Project Properties\n\n" + "\n".join(meta_bullets))

    tables: list[dict[str, Any]] = []
    if props:
        prop_rows = [[k, str(v)] for k, v in props.items()]
        tables.append({"name": "properties", "columns": ["property", "value"], "rows": prop_rows})

    if wbs_hierarchy_rows:
        wbs_cols = ["wbs_code", "parent_wbs", "level", "title"]
        tables.append({"name": "wbs_hierarchy", "columns": wbs_cols, "rows": wbs_hierarchy_rows})
        md_parts.append("## WBS Hierarchy\n\n" + _render_markdown_table(wbs_cols, wbs_hierarchy_rows, max_rows=200))

    if extracted_items:
        task_cols = [
            "index",
            "task_id",
            "wbs_code",
            "wbs_level",
            "text",
            "duration",
            "predecessors",
            "stream",
            "wbs_hint",
        ]
        tables.append({"name": "tasks", "columns": task_cols, "rows": extracted_items})
        md_parts.append("## Extracted Tasks & WBS\n\n" + _render_markdown_table(task_cols, extracted_items, max_rows=200))

    if predecessor_rows:
        pred_cols = ["task_ref", "predecessor_ref", "link_type", "lag"]
        tables.append({"name": "predecessors", "columns": pred_cols, "rows": predecessor_rows})
        md_parts.append("## Predecessor Links\n\n" + _render_markdown_table(pred_cols, predecessor_rows, max_rows=200))

    stream_cols = ["path", "type", "size_bytes"]
    tables.append({"name": "streams", "columns": stream_cols, "rows": stream_rows})
    md_parts.append("## OLE2 Stream Manifest\n\n" + _render_markdown_table(stream_cols, stream_rows, max_rows=100))

    return {
        "metadata": {
            "parser_tier": "native-ole2",
            "ole2_version": f"{ole.major_version}.{ole.minor_version}",
            "sector_size": ole.sector_size,
            "project_format": project_format,
            "properties": props,
            "stream_count": len(ole.streams),
            "task_string_count": len(extracted_items),
            "wbs_string_count": len(wbs_strings),
            "wbs_hierarchy_count": len(wbs_hierarchy_rows),
            "predecessor_count": len(predecessor_rows),
            "durations_detected": durations_detected,
            "task_ids_detected": task_ids_detected,
            "has_props_stream": any("props" in p for p in lower_paths),
        },
        "tables": tables,
        "markdown": "\n\n".join(md_parts),
    }


def _scan_pub_media_markers(data: bytes) -> dict[str, int]:
    """Scan binary Publisher payload for embedded PNG, JPEG, and GIF image headers."""
    counts = {"PNG": 0, "JPEG": 0, "GIF": 0}
    n = len(data)
    i = 0
    while i < n - 7:
        b0 = data[i]
        if b0 == 0x89 and data[i : i + 8] == b"\x89PNG\r\n\x1a\n":
            counts["PNG"] += 1
            i += 16
            continue
        if b0 == 0xFF and data[i + 1] == 0xD8 and data[i + 2] == 0xFF and data[i + 3] in (0xE0, 0xE1, 0xDB, 0xEE):
            counts["JPEG"] += 1
            i += 16
            continue
        if b0 == 0x47 and data[i : i + 6] in (b"GIF87a", b"GIF89a"):
            counts["GIF"] += 1
            i += 12
            continue
        i += 1
    return {k: v for k, v in counts.items() if v > 0}


def extract_pub_native(data: bytes, **_: Any) -> dict[str, Any]:
    """Pure-Python OLE2 CFBF extractor for Microsoft Publisher (.pub) Quill/CONTENTS stories."""
    try:
        ole = parse_ole2(data)
    except OLE2ParseError as exc:
        raise ExtractionError("parse_error", f"Invalid Microsoft Publisher OLE2 container: {exc}") from exc

    media_counts = _scan_pub_media_markers(data)
    media_total = sum(media_counts.values())

    stream_paths = list(ole.streams.keys())
    quill_paths = [
        p
        for p in stream_paths
        if ("quill" in p.lower() or p.rsplit("/", 1)[-1].lower() == "contents")
        and "summaryinformation" not in p.lower()
    ]
    escher_paths = [p for p in stream_paths if "escher" in p.lower() or "envelope" in p.lower()]
    other_paths = [
        p
        for p in stream_paths
        if p not in quill_paths and "summaryinformation" not in p.lower()
    ]

    story_rows: list[list[str]] = []
    paragraphs: list[str] = []
    seen: set[str] = set()

    for spath in quill_paths + other_paths:
        payload = ole.streams[spath]
        if not payload:
            continue
        runs = extract_utf16le_runs(payload, min_chars=3, max_runs=800)
        if not runs:
            runs = extract_ascii_runs(payload, min_chars=5, max_runs=800)
        for para in runs:
            if para in seen:
                continue
            seen.add(para)
            paragraphs.append(para)
            story_rows.append([str(len(story_rows) + 1), spath, para])

    stream_rows = [[e.path, e.type_label, str(e.size)] for e in ole.entries if e.obj_type != 0]
    props = dict(ole.properties)
    word_count = sum(len(p.split()) for p in paragraphs)
    char_count = sum(len(p) for p in paragraphs)
    summary_rows = [
        ["ole2_version", f"{ole.major_version}.{ole.minor_version}"],
        ["sector_size_bytes", str(ole.sector_size)],
        ["quill_streams", str(len(quill_paths))],
        ["escher_layout_streams", str(len(escher_paths))],
        ["total_streams", str(len(ole.streams))],
        ["paragraph_count", str(len(paragraphs))],
        ["word_count", str(word_count)],
        ["char_count", str(char_count)],
    ]

    md_parts: list[str] = ["# Microsoft Publisher Document (PUB)"]
    meta_bullets = [
        f"- **OLE2 CFBF Version:** {ole.major_version}.{ole.minor_version} (sector size {ole.sector_size} bytes)",
        f"- **Quill/CONTENTS Streams:** {len(quill_paths)}",
        f"- **Escher/Layout Streams:** {len(escher_paths)}",
        f"- **Total Streams:** {len(ole.streams)}",
        f"- **Paragraphs / Words:** {len(paragraphs)} paragraphs / {word_count} words",
    ]
    for k, v in props.items():
        meta_bullets.append(f"- **{k.replace('_', ' ').title()}:** {v}")
    md_parts.append("## Document Metadata\n\n" + "\n".join(meta_bullets))
    md_parts.append("## Document Summary\n\n" + _render_markdown_table(["metric", "value"], summary_rows))

    if paragraphs:
        md_parts.append("## Extracted Story Text\n\n" + "\n\n".join(paragraphs))

    tables: list[dict[str, Any]] = [
        {"name": "document_summary", "columns": ["metric", "value"], "rows": summary_rows},
    ]
    if story_rows:
        tables.append({"name": "stories", "columns": ["index", "stream", "paragraph"], "rows": story_rows})
    stream_cols = ["path", "type", "size_bytes"]
    tables.append({"name": "streams", "columns": stream_cols, "rows": stream_rows})
    md_parts.append("## OLE2 Stream Manifest\n\n" + _render_markdown_table(stream_cols, stream_rows, max_rows=100))

    return {
        "metadata": {
            "parser_tier": "native-ole2",
            "ole2_version": f"{ole.major_version}.{ole.minor_version}",
            "sector_size": ole.sector_size,
            "has_quill_stream": len(quill_paths) > 0,
            "quill_streams": quill_paths,
            "escher_stream_count": len(escher_paths),
            "layout_streams": escher_paths,
            "properties": props,
            "stream_count": len(ole.streams),
            "paragraph_count": len(paragraphs),
            "word_count": word_count,
            "char_count": char_count,
            "embedded_media_counts": media_counts,
            "embedded_media_total": media_total,
        },
        "tables": tables,
        "markdown": "\n\n".join(md_parts),
    }


def extract_wpd_native(data: bytes, **_: Any) -> dict[str, Any]:
    """Pure-Python WordPerfect (.wpd) binary header + prefix/document area text extractor."""
    if len(data) < 16 or data[:4] != b"\xffWPC":
        raise ExtractionError("parse_error", "Input does not start with valid WordPerfect (\\xFFWPC) magic signature.")

    doc_area_ptr = struct.unpack_from("<I", data, 4)[0]
    product_type = data[8]
    file_type = data[9]
    major_version = data[10]
    minor_version = data[11]
    encryption_key = struct.unpack_from("<H", data, 12)[0]
    prefix_packet_count = struct.unpack_from("<H", data, 14)[0] if len(data) >= 16 else 0

    if major_version == 0:
        wp_version = f"WordPerfect 5.{minor_version}"
    elif major_version == 2:
        wp_version = f"WordPerfect 6.x/10+ (2.{minor_version})"
    else:
        wp_version = f"WordPerfect {major_version}.{minor_version}"

    if encryption_key != 0:
        raise ExtractionError(
            "encrypted_document",
            "WordPerfect document is password-encrypted (non-zero encryption header key).",
            status_code=422,
        )

    # Extract any readable summary strings from the prefix area (between byte 16 and doc_area_ptr)
    prefix_end = min(len(data), max(16, doc_area_ptr))
    prefix_bytes = data[16:prefix_end]
    prefix_strings = extract_utf16le_runs(prefix_bytes, min_chars=4, max_runs=50)
    if not prefix_strings:
        prefix_strings = extract_ascii_runs(prefix_bytes, min_chars=5, max_runs=50)

    # Walk the WordPerfect document area starting at doc_area_ptr.
    # If doc_area_ptr >= len(data), the document area is empty/truncated — do NOT parse prefix bytes as body text.
    if doc_area_ptr < 16:
        pos = 16
    elif doc_area_ptr >= len(data):
        pos = len(data)
    else:
        pos = doc_area_ptr
    n = len(data)
    out_chars: list[str] = []
    format_packet_count = 0
    extended_chars_decoded = 0

    while pos < n:
        b = data[pos]
        if 0x20 <= b <= 0x7E:
            out_chars.append(chr(b))
            pos += 1
        elif b == 0x09:
            out_chars.append("\t")
            pos += 1
        elif b in (0x0A, 0x0D):
            out_chars.append("\n")
            pos += 1
        elif b == 0x80:
            out_chars.append(" ")
            pos += 1
        elif b == 0x81:
            out_chars.append(" ")
            pos += 1
        elif b in (0x82, 0x83, 0x84):
            out_chars.append("-")
            pos += 1
        elif b in (0x85, 0x86, 0x87, 0xCC, 0xCD):
            out_chars.append("\n")
            pos += 1
        elif b == 0xC0 and pos + 3 < n and data[pos + 3] == 0xC0:
            char_code = data[pos + 1]
            charset = data[pos + 2]
            if charset == 0 and 0x20 <= char_code <= 0x7E:
                out_chars.append(chr(char_code))
                extended_chars_decoded += 1
            elif charset == 1:
                try:
                    out_chars.append(bytes([char_code]).decode("cp1252", errors="ignore"))
                    extended_chars_decoded += 1
                except Exception:
                    pass
            elif charset == 4 and char_code in _WP6_TYPO_CHARSET4:
                out_chars.append(_WP6_TYPO_CHARSET4[char_code])
                extended_chars_decoded += 1
            pos += 4
        elif 0xC1 <= b <= 0xCF:
            end_idx = data.find(bytes([b]), pos + 1, min(n, pos + 32))
            format_packet_count += 1
            if end_idx != -1:
                pos = end_idx + 1
            else:
                pos += 1
        elif b >= 0xD0:
            if pos + 4 <= n:
                pkt_size = struct.unpack_from("<H", data, pos + 2)[0]
                if major_version == 0:
                    step = pkt_size + 4 if pos + pkt_size + 4 <= n and data[pos + pkt_size + 3] == b else pkt_size
                else:
                    step = pkt_size
                if step >= 4 and pos + step <= n:
                    format_packet_count += 1
                    if b == 0xD4:
                        out_chars.append("\n")
                    pos += step
                    continue
            pos += 1
        elif b == 0xA0 and major_version == 0:
            out_chars.append(" ")
            pos += 1
        elif b == 0xA9 and major_version == 0:
            out_chars.append("-")
            pos += 1
        else:
            pos += 1

    raw_text = "".join(out_chars)
    paragraphs: list[str] = []
    for line in re.split(r"\n+", raw_text):
        cleaned = re.sub(r"[ \t]+", " ", line).strip()
        if cleaned:
            paragraphs.append(cleaned)

    word_count = sum(len(p.split()) for p in paragraphs)
    char_count = sum(len(p) for p in paragraphs)

    info_rows = [
        ["version", wp_version],
        ["product_type", str(product_type)],
        ["file_type", str(file_type)],
        ["document_area_offset", str(doc_area_ptr)],
        ["encrypted", "false"],
        ["paragraph_count", str(len(paragraphs))],
        ["word_count", str(word_count)],
        ["format_packet_count", str(format_packet_count)],
    ]
    para_rows = [[str(i + 1), p] for i, p in enumerate(paragraphs)]
    stats_rows = [
        ["paragraphs", str(len(paragraphs))],
        ["words", str(word_count)],
        ["characters", str(char_count)],
        ["format_packets_parsed", str(format_packet_count)],
        ["extended_chars_decoded", str(extended_chars_decoded)],
        ["prefix_strings", str(len(prefix_strings))],
    ]

    md_parts: list[str] = [
        "# WordPerfect Document (WPD)",
        "## Document Header\n\n" + _render_markdown_table(["property", "value"], info_rows),
    ]
    if prefix_strings:
        md_parts.append("## Prefix Metadata\n\n" + "\n".join(f"- {s}" for s in prefix_strings[:20]))
    if paragraphs:
        md_parts.append("## Document Text\n\n" + "\n\n".join(paragraphs))
    else:
        md_parts.append("## Document Text\n\n_(No printable text extracted from document area.)_")

    tables: list[dict[str, Any]] = [
        {"name": "document_info", "columns": ["property", "value"], "rows": info_rows},
        {"name": "document_statistics", "columns": ["metric", "value"], "rows": stats_rows},
    ]
    if para_rows:
        tables.append({"name": "paragraphs", "columns": ["index", "text"], "rows": para_rows})

    return {
        "metadata": {
            "parser_tier": "native-wpd",
            "wpd_version": wp_version,
            "product_type": product_type,
            "file_type": file_type,
            "major_version": major_version,
            "minor_version": minor_version,
            "document_area_offset": doc_area_ptr,
            "prefix_packet_index_hint": prefix_packet_count,
            "encrypted": False,
            "prefix_metadata": prefix_strings[:20],
            "paragraph_count": len(paragraphs),
            "word_count": word_count,
            "char_count": char_count,
            "format_packet_count": format_packet_count,
            "extended_chars_decoded": extended_chars_decoded,
        },
        "tables": tables,
        "markdown": "\n\n".join(md_parts),
    }


def extract_access_native(data: bytes, ext: str = "mdb", **_: Any) -> dict[str, Any]:
    """Pure-Python Microsoft Access Jet 3/4 (.mdb) & ACE (.accdb) binary header & page scanner."""
    if len(data) < 32:
        raise ExtractionError("parse_error", f"Truncated Microsoft Access .{ext} binary input.")

    magic = data[4:20]
    if magic == b"Standard Jet DB\x00":
        engine_sig = "Standard Jet DB"
    elif magic == b"Standard ACE DB\x00":
        engine_sig = "Standard ACE DB"
    else:
        raise ExtractionError(
            "parse_error",
            "Input does not contain a valid Microsoft Access header ('Standard Jet DB' or 'Standard ACE DB').",
        )

    ver_byte = data[20]
    default_psize = 4096 if (engine_sig == "Standard ACE DB" or ver_byte >= 1) else 2048
    format_version, page_size = _ACCESS_VERSIONS.get(ver_byte, (f"{engine_sig} (rev 0x{ver_byte:02x})", default_psize))

    page_count = max(1, (len(data) + page_size - 1) // page_size)
    max_pages = min(page_count, 4096)

    page_summary_rows: list[list[str]] = []
    catalog_tables: list[list[str]] = []
    seen_tables: set[str] = set()
    extracted_records: list[list[str]] = []
    seen_records: set[str] = set()
    table_schema_rows: list[list[str]] = []

    tdef_count = 0
    data_page_count = 0
    index_page_count = 0
    usage_map_page_count = 0

    for p_idx in range(max_pages):
        page = data[p_idx * page_size : (p_idx + 1) * page_size]
        if not page:
            break
        ptype_byte = page[0]
        ptype = _ACCESS_PAGE_TYPES.get(ptype_byte, f"unknown_0x{ptype_byte:02x}")
        if ptype == "tdef":
            tdef_count += 1
        elif ptype == "data":
            data_page_count += 1
        elif ptype in ("index_intermediate", "index_leaf"):
            index_page_count += 1
        elif ptype == "usage_map":
            usage_map_page_count += 1

        if p_idx == 0:
            page_summary_rows.append([str(p_idx), ptype, engine_sig])
            continue

        # Jet 4 / ACE store object & text strings in UTF-16LE; Jet 3 stores ASCII/CP1252
        u16_runs = extract_utf16le_runs(page, min_chars=3, max_runs=250)
        ascii_runs = extract_ascii_runs(page, min_chars=4, max_runs=250)
        combined_runs: list[str] = []
        seen_page: set[str] = set()
        for item in u16_runs + ascii_runs:
            if item not in seen_page:
                seen_page.add(item)
                combined_runs.append(item)

        page_summary_rows.append([str(p_idx), ptype, str(len(combined_runs))])

        if ptype == "tdef":
            declared_rows = struct.unpack_from("<I", page, 16)[0] if len(page) >= 20 else 0
            declared_cols = struct.unpack_from("<H", page, 45)[0] if len(page) >= 47 else 0
            # Guard against arbitrary uninitialized bytes in synthetic pages
            if declared_rows > 100_000_000:
                declared_rows = 0
            if declared_cols > 1024:
                declared_cols = 0
            col_idents = [t for t in combined_runs if _ACCESS_TABLE_NAME_RE.match(t) and " " not in t]
            table_schema_rows.append(
                [
                    str(p_idx),
                    ", ".join(col_idents[:32]),
                    str(declared_rows),
                    str(declared_cols or len(col_idents)),
                ]
            )

        for token in combined_runs:
            if token.startswith("MSys") and _ACCESS_TABLE_NAME_RE.match(token):
                if token not in seen_tables:
                    seen_tables.add(token)
                    catalog_tables.append([token, "system", str(p_idx)])
                continue

            if ptype == "tdef" and _ACCESS_TABLE_NAME_RE.match(token) and " " not in token:
                if token not in seen_tables:
                    seen_tables.add(token)
                    catalog_tables.append([token, "tdef_identifier", str(p_idx)])
            elif ptype == "data" and _ACCESS_TABLE_NAME_RE.match(token) and token not in seen_tables and len(token) <= 40:
                if "_" in token or (token[0].isupper() and " " not in token and token.isalnum()):
                    seen_tables.add(token)
                    catalog_tables.append([token, "user_candidate", str(p_idx)])

            if token not in seen_records:
                seen_records.add(token)
                extracted_records.append([str(p_idx), token])

    table_names = [row[0] for row in catalog_tables]
    db_meta_rows = [
        ["engine_signature", engine_sig],
        ["format_version", format_version],
        ["page_size_bytes", str(page_size)],
        ["page_count", str(page_count)],
        ["tdef_pages", str(tdef_count)],
        ["data_pages", str(data_page_count)],
        ["index_pages", str(index_page_count)],
        ["discovered_tables", str(len(table_names))],
    ]

    md_parts: list[str] = [
        f"# Microsoft Access Database (.{ext.upper()})",
        "## Database Header\n\n" + _render_markdown_table(["property", "value"], db_meta_rows),
    ]
    if catalog_tables:
        md_parts.append(
            "## Discovered Catalog & Tables\n\n"
            + _render_markdown_table(["name", "category", "page_index"], catalog_tables, max_rows=100)
        )
    if table_schema_rows:
        md_parts.append(
            "## TDEF Table Schemas\n\n"
            + _render_markdown_table(
                ["page_index", "identifiers_detected", "declared_rows", "column_count_hint"],
                table_schema_rows,
                max_rows=100,
            )
        )
    if extracted_records:
        md_parts.append(
            "## Extracted Page Strings & Records\n\n"
            + _render_markdown_table(["page_index", "value"], extracted_records, max_rows=200)
        )

    tables: list[dict[str, Any]] = [
        {"name": "database_info", "columns": ["property", "value"], "rows": db_meta_rows},
        {"name": "catalog_tables", "columns": ["name", "category", "page_index"], "rows": catalog_tables},
        {"name": "database_pages", "columns": ["page_index", "page_type", "extracted_items"], "rows": page_summary_rows},
    ]
    if table_schema_rows:
        tables.append(
            {
                "name": "table_schemas",
                "columns": ["page_index", "identifiers_detected", "declared_rows", "column_count_hint"],
                "rows": table_schema_rows,
            }
        )
    if extracted_records:
        tables.append({"name": "extracted_records", "columns": ["page_index", "value"], "rows": extracted_records})

    return {
        "metadata": {
            "parser_tier": "native-jet-ace",
            "engine_signature": engine_sig,
            "format_version": format_version,
            "version_byte": ver_byte,
            "page_size": page_size,
            "page_count": page_count,
            "tdef_page_count": tdef_count,
            "data_page_count": data_page_count,
            "index_page_count": index_page_count,
            "usage_map_page_count": usage_map_page_count,
            "table_names": table_names,
            "table_count": len(table_names),
            "table_schema_count": len(table_schema_rows),
            "extracted_string_count": len(extracted_records),
        },
        "tables": tables,
        "markdown": "\n\n".join(md_parts),
    }


_PST_RFC822_BLOCK_RE = re.compile(
    rb"(?:From|Date|Subject|Return-Path|Received|Message-ID):\s+[^\r\n]{2,300}\r?\n"
    rb"(?:[A-Za-z][A-Za-z0-9-]{1,40}:\s+[^\r\n]{0,500}\r?\n){1,25}"
    rb"\r?\n"
    rb"[\x20-\x7e\r\n\t]{4,4000}"
)


def _build_bates_custody_chain(
    container_bytes: bytes,
    messages: list[dict[str, Any]],
    *,
    bates_prefix: str = "PST",
) -> dict[str, Any]:
    """Compute deterministic Bates IDs & SHA-256 chain-of-custody hashes for extracted messages."""
    container_sha256 = hashlib.sha256(container_bytes).hexdigest()
    prev_chain = container_sha256
    records: list[dict[str, Any]] = []

    for idx, msg in enumerate(messages, start=1):
        h = _normalize_email_headers(msg.get("headers", {}))
        msg["headers"] = h
        body = msg.get("body", "")
        bates_id = f"{bates_prefix}-{idx:06d}"
        canonical = "\n".join(
            [
                f"from:{h.get('from', '')}",
                f"to:{h.get('to', '')}",
                f"cc:{h.get('cc', '')}",
                f"date:{h.get('date', '')}",
                f"subject:{h.get('subject', '')}",
                f"message_id:{h.get('message_id', '')}",
                f"body:{body}",
            ]
        ).encode("utf-8")
        message_sha256 = hashlib.sha256(canonical).hexdigest()
        chain_sha256 = hashlib.sha256(
            f"{prev_chain}:{bates_id}:{message_sha256}".encode("utf-8")
        ).hexdigest()
        msg["bates_id"] = bates_id
        msg["message_sha256"] = message_sha256
        msg["chain_of_custody_sha256"] = chain_sha256
        records.append(
            {
                "bates_id": bates_id,
                "message_sha256": message_sha256,
                "prev_chain_sha256": prev_chain,
                "chain_of_custody_sha256": chain_sha256,
            }
        )
        prev_chain = chain_sha256

    return {
        "bates_prefix": bates_prefix,
        "custody_hash_algorithm": "SHA-256",
        "container_sha256": container_sha256,
        "head_chain_sha256": prev_chain,
        "record_count": len(records),
        "records": records,
    }


def extract_pst_native(data: bytes, **_: Any) -> dict[str, Any]:
    """Pure-Python Outlook Personal Storage (.pst) !BDN binary header & message block extractor."""
    if len(data) < 64 or data[:4] != b"!BDN":
        raise ExtractionError("parse_error", "Input does not start with valid Outlook PST (!BDN) magic signature.")

    crc_partial = struct.unpack_from("<I", data, 4)[0]
    client_magic = data[8:10].decode("ascii", errors="replace")
    w_ver, w_ver_client = struct.unpack_from("<HH", data, 10)
    is_unicode = w_ver >= 23
    pst_format = "Unicode 64-bit" if is_unicode else "ANSI 32-bit"

    if is_unicode:
        declared_eof = struct.unpack_from("<Q", data, 184)[0] if len(data) >= 192 else len(data)
        crypt_byte = data[513] if len(data) >= 514 else 0
    else:
        declared_eof = struct.unpack_from("<I", data, 168)[0] if len(data) >= 172 else len(data)
        crypt_byte = data[461] if len(data) >= 462 else 0

    crypt_map = {0: "none", 1: "compressible_permutable", 2: "cyclic"}
    encryption_method = crypt_map.get(crypt_byte, f"unknown_0x{crypt_byte:02x}")

    # Scan raw payload (and compressible-decoded buffer if bCryptMethod == 1)
    scan_buffers: list[bytes] = [data]
    if crypt_byte == 1 and len(data) > 512:
        decoded_tail = bytes(_PST_COMPRESSIBLE_DECODE[b] for b in data[512:])
        scan_buffers.append(decoded_tail)

    messages: list[dict[str, Any]] = []
    seen_msg_keys: set[tuple[str, str, str]] = set()
    folder_hints: list[str] = []
    extra_text_runs: list[str] = []
    seen_runs: set[str] = set()

    for buf in scan_buffers:
        # 1. Extract embedded RFC822/MIME message blocks
        for match in _PST_RFC822_BLOCK_RE.finditer(buf):
            raw_block = match.group(0)
            parsed = _parse_single_email(raw_block)
            h = parsed["headers"]
            if not (h["subject"] or h["from"] or h["to"]):
                continue
            key = (h["from"], h["subject"], h["date"])
            if key in seen_msg_keys:
                continue
            seen_msg_keys.add(key)
            messages.append(parsed)

        # 2. Extract UTF-16LE & ASCII runs for Outlook folder hints and property strings
        payload_slice = buf[512:] if len(buf) > 512 else buf[16:]
        u16_runs = extract_utf16le_runs(payload_slice, min_chars=4, max_runs=400)
        ascii_runs = extract_ascii_runs(payload_slice, min_chars=5, max_runs=400)
        for run in u16_runs + ascii_runs:
            if run in _PST_KNOWN_FOLDERS and run not in folder_hints:
                folder_hints.append(run)
            elif run not in seen_runs and not any(
                run in (m["headers"]["subject"] + " " + m["body"]) for m in messages
            ):
                seen_runs.add(run)
                extra_text_runs.append(run)

    custody = _build_bates_custody_chain(data, messages, bates_prefix="PST")

    pst_info_rows = [
        ["signature", "!BDN"],
        ["client_magic", client_magic],
        ["pst_format", pst_format],
        ["format_version", str(w_ver)],
        ["client_version", str(w_ver_client)],
        ["encryption_method", encryption_method],
        ["declared_file_eof", str(declared_eof)],
        ["actual_size_bytes", str(len(data))],
        ["container_sha256", custody["container_sha256"]],
        ["head_chain_sha256", custody["head_chain_sha256"]],
        ["messages_extracted", str(len(messages))],
    ]

    msg_rows: list[list[str]] = []
    custody_rows: list[list[str]] = []
    md_parts: list[str] = [
        "# Microsoft Outlook Personal Storage (PST)",
        "## Container Metadata\n\n" + _render_markdown_table(["property", "value"], pst_info_rows),
    ]

    if folder_hints:
        md_parts.append("## Discovered Folders\n\n" + "\n".join(f"- {f}" for f in folder_hints))

    if messages:
        for idx, msg in enumerate(messages, start=1):
            h = msg["headers"]
            body = msg["body"]
            bates_id = msg["bates_id"]
            msg_sha = msg["message_sha256"]
            chain_sha = msg["chain_of_custody_sha256"]
            preview = body[:160].replace("\n", " ")
            msg_rows.append([str(idx), bates_id, h["date"], h["from"], h["to"], h["subject"], preview, msg_sha])
            custody_rows.append([bates_id, msg_sha, chain_sha])
            md_parts.append(
                f"## Message {idx} [{bates_id}]: {h['subject'] or '(No Subject)'}\n\n"
                f"- **Bates ID:** `{bates_id}`\n"
                f"- **Message SHA-256:** `{msg_sha}`\n"
                f"- **Chain-of-Custody SHA-256:** `{chain_sha}`\n"
                f"- **From:** {h['from']}\n"
                f"- **To:** {h['to']}\n"
                f"- **Date:** {h['date']}\n"
                f"{'- **Message-ID:** `' + h['message_id'] + '`\\n' if h['message_id'] else ''}\n"
                f"{body or '_(Empty body)_'}"
            )

    if extra_text_runs:
        md_parts.append("## Additional Extracted Text\n\n" + "\n\n".join(extra_text_runs[:100]))

    tables: list[dict[str, Any]] = [
        {"name": "pst_info", "columns": ["property", "value"], "rows": pst_info_rows},
        {
            "name": "messages",
            "columns": ["index", "bates_id", "date", "from", "to", "subject", "preview", "message_sha256"],
            "rows": msg_rows,
        },
        {
            "name": "chain_of_custody",
            "columns": ["bates_id", "message_sha256", "chain_of_custody_sha256"],
            "rows": custody_rows,
        },
    ]

    return {
        "metadata": {
            "parser_tier": "native-pst",
            "signature": "!BDN",
            "crc_partial": crc_partial,
            "client_magic": client_magic,
            "pst_format": pst_format,
            "version": w_ver,
            "client_version": w_ver_client,
            "encryption_method": encryption_method,
            "declared_file_eof": declared_eof,
            "file_size_bytes": len(data),
            "container_sha256": custody["container_sha256"],
            "chain_of_custody": custody,
            "message_count": len(messages),
            "folder_hints": folder_hints,
            "extra_text_count": len(extra_text_runs),
        },
        "tables": tables,
        "markdown": "\n\n".join(md_parts),
    }


def _decode_mapi_prop_value(prop_type: str, payload: bytes) -> str:
    if prop_type == "001F":
        return payload.decode("utf-16-le", errors="replace").rstrip("\x00").strip()
    if prop_type == "001E":
        return payload.decode("cp1252", errors="replace").rstrip("\x00").strip()
    return ""


def extract_msg_native(data: bytes, **_: Any) -> dict[str, Any]:
    """Pure-Python Outlook Message (.msg) OLE2 MAPI extractor with Bates SHA-256 chain of custody."""
    try:
        ole = parse_ole2(data)
    except OLE2ParseError as exc:
        raise ExtractionError("parse_error", f"Invalid Outlook MSG OLE2 container: {exc}") from exc

    mapi_props: dict[str, str] = {}
    attach_groups: dict[str, dict[str, Any]] = {}

    for path, payload in ole.streams.items():
        leaf = path.rsplit("/", 1)[-1]
        m_att = re.match(r"^(.*__attach_version1\.0_#[^/]+)/", path, re.IGNORECASE)
        if m_att:
            grp = attach_groups.setdefault(m_att.group(1), {})
            m_prop = re.match(r"__substg1\.0_([0-9A-Fa-f]{4})([0-9A-Fa-f]{4})$", leaf)
            if m_prop:
                pid, ptype = m_prop.group(1).upper(), m_prop.group(2).upper()
                if pid in ("3707", "3704") and ptype in ("001F", "001E"):
                    grp["filename"] = _decode_mapi_prop_value(ptype, payload)
                elif pid == "3701" and ptype == "0102":
                    grp["size_bytes"] = len(payload)
                    grp["sha256"] = hashlib.sha256(payload).hexdigest()
                elif pid == "370E" and ptype in ("001F", "001E"):
                    grp["content_type"] = _decode_mapi_prop_value(ptype, payload)
            continue

        m_prop = re.match(r"__substg1\.0_([0-9A-Fa-f]{4})([0-9A-Fa-f]{4})$", leaf)
        if m_prop:
            pid, ptype = m_prop.group(1).upper(), m_prop.group(2).upper()
            if ptype in ("001F", "001E"):
                val = _decode_mapi_prop_value(ptype, payload)
                if val and (pid not in mapi_props or ptype == "001F"):
                    mapi_props[pid] = val

    transport_headers: dict[str, str] = {}
    if "007D" in mapi_props:
        parsed_hdrs = _parse_single_email(mapi_props["007D"].encode("utf-8", errors="replace") + b"\r\n\r\n")["headers"]
        transport_headers = parsed_hdrs

    sender_name = mapi_props.get("0C1A", "")
    sender_email = mapi_props.get("0C1F") or mapi_props.get("0065") or ""
    from_val = (
        f"{sender_name} <{sender_email}>".strip()
        if sender_name and sender_email
        else (sender_email or sender_name or transport_headers.get("from", ""))
    )
    body = mapi_props.get("1000") or (
        _strip_html(mapi_props["1013"]) if "1013" in mapi_props else ""
    )
    if not body:
        fallback_runs: list[str] = []
        for spath, payload in ole.streams.items():
            if "summaryinformation" in spath.lower():
                continue
            fallback_runs.extend(extract_utf16le_runs(payload, min_chars=4, max_runs=200))
        body = "\n\n".join(fallback_runs)

    headers = _normalize_email_headers(
        {
            "subject": mapi_props.get("0037") or transport_headers.get("subject", "") or str(ole.properties.get("title", "")),
            "from": from_val,
            "to": mapi_props.get("0E04") or transport_headers.get("to", ""),
            "cc": mapi_props.get("0E03") or transport_headers.get("cc", ""),
            "date": transport_headers.get("date", "") or str(ole.properties.get("created", "")),
            "message_id": mapi_props.get("1035") or transport_headers.get("message_id", ""),
        }
    )

    msg_obj = {"headers": headers, "body": body}
    custody = _build_bates_custody_chain(data, [msg_obj], bates_prefix="MSG")

    attachments = [
        {
            "filename": info.get("filename", "unnamed_attachment"),
            "content_type": info.get("content_type", "application/octet-stream"),
            "size_bytes": info.get("size_bytes", 0),
            "sha256": info.get("sha256", ""),
        }
        for info in attach_groups.values()
        if info
    ]

    header_rows = [[k, v] for k, v in headers.items() if v]
    custody_rows = [
        [msg_obj["bates_id"], msg_obj["message_sha256"], msg_obj["chain_of_custody_sha256"]]
    ]
    tables: list[dict[str, Any]] = [
        {"name": "headers", "columns": ["header", "value"], "rows": header_rows},
        {
            "name": "chain_of_custody",
            "columns": ["bates_id", "message_sha256", "chain_of_custody_sha256"],
            "rows": custody_rows,
        },
    ]
    if attachments:
        tables.append(
            {
                "name": "attachments",
                "columns": ["filename", "content_type", "size_bytes", "sha256"],
                "rows": [[a["filename"], a["content_type"], str(a["size_bytes"]), a["sha256"]] for a in attachments],
            }
        )

    md_parts = [
        f"# Outlook Message (MSG) [{msg_obj['bates_id']}]: {headers['subject'] or '(No Subject)'}",
        "\n".join(
            [
                f"- **Bates ID:** `{msg_obj['bates_id']}`",
                f"- **Container SHA-256:** `{custody['container_sha256']}`",
                f"- **Message SHA-256:** `{msg_obj['message_sha256']}`",
                f"- **Chain-of-Custody SHA-256:** `{msg_obj['chain_of_custody_sha256']}`",
                f"- **From:** {headers['from']}",
                f"- **To:** {headers['to']}",
                *([] if not headers["cc"] else [f"- **Cc:** {headers['cc']}"]),
                f"- **Date:** {headers['date']}",
                *([] if not headers["message_id"] else [f"- **Message-ID:** `{headers['message_id']}`"]),
            ]
        ),
        "## Body\n\n" + (body or "_(Empty message body)_"),
    ]
    if attachments:
        md_parts.append(
            "## Attachment Manifest\n\n"
            + _render_markdown_table(
                ["filename", "content_type", "size_bytes", "sha256"],
                [[a["filename"], a["content_type"], str(a["size_bytes"]), a["sha256"]] for a in attachments],
            )
        )

    return {
        "metadata": {
            "parser_tier": "native-msg",
            "headers": headers,
            "bates_id": msg_obj["bates_id"],
            "container_sha256": custody["container_sha256"],
            "message_sha256": msg_obj["message_sha256"],
            "chain_of_custody": custody,
            "attachment_count": len(attachments),
            "attachments": attachments,
            "stream_count": len(ole.streams),
        },
        "tables": tables,
        "markdown": "\n\n".join(md_parts),
    }


# ---------------------------------------------------------------------------
# Pluggable External CLI Adapter Hooks (.pub, .mpp, .mdb, .accdb, .wpd, .pst)
# Seamlessly preferred when system CLI binaries are installed; otherwise
# native pure-Python binary parsers above execute with zero external binaries.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AdapterSpec:
    extension: str
    name: str
    media_type: str
    adapter_name: str
    binary: str
    install_hint: str
    runner: Callable[[bytes, str, dict[str, Any]], dict[str, Any]]
    native_engine: str
    native_extractor: Callable[..., dict[str, Any]]
    native_capabilities: list[str]
    adapter_capabilities: list[str]


def _run_subprocess_safe(cmd: list[str], cwd: str, timeout: int = 60) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        cmd,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        check=False,
    )


def _find_mpxj_command() -> list[str] | None:
    binary = shutil.which("mpxj")
    if binary:
        return [binary]
    jar_path = os.environ.get("VERGEDOCS_MPXJ_JAR", "/opt/mpxj/mpxj-cli.jar").strip()
    java_bin = shutil.which("java")
    if java_bin and jar_path and Path(jar_path).is_file():
        return [java_bin, "-jar", jar_path]
    return None


def _is_adapter_available(spec: AdapterSpec) -> bool:
    if spec.binary == "soffice":
        return bool(shutil.which("soffice") or shutil.which("libreoffice"))
    if spec.binary == "mpxj":
        return _find_mpxj_command() is not None
    if spec.binary == "mdb-tables":
        return bool(shutil.which("mdb-tables") and shutil.which("mdb-export"))
    return bool(shutil.which(spec.binary))


def _adapter_libreoffice(data: bytes, ext: str, opts: dict[str, Any]) -> dict[str, Any]:
    binary = shutil.which("soffice") or shutil.which("libreoffice")
    if not binary:
        raise AdapterUnavailableError(
            ext,
            "libreoffice",
            "soffice",
            "Install libreoffice-writer + libreoffice-draw (or build Docker image with --build-arg WITH_ADAPTERS=1).",
        )
    # Zero-retention ephemeral sandbox cleaned unconditionally in finally
    tmp_dir = tempfile.mkdtemp(prefix="vd_airgap_")
    try:
        src = Path(tmp_dir) / f"input.{ext}"
        src.write_bytes(data)
        proc = _run_subprocess_safe(
            [binary, "--headless", "--norestore", "--convert-to", "odt", "--outdir", tmp_dir, str(src)],
            cwd=tmp_dir,
        )
        out_file = Path(tmp_dir) / "input.odt"
        if proc.returncode != 0 or not out_file.is_file():
            raise ExtractionError("adapter_failed", f"LibreOffice conversion failed for .{ext} (rc={proc.returncode}).")
        odt_bytes = out_file.read_bytes()
        result = extract_odt(odt_bytes, **opts)
        result["metadata"]["adapter"] = "libreoffice"
        return result
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _adapter_mpxj(data: bytes, ext: str, opts: dict[str, Any]) -> dict[str, Any]:
    base_cmd = _find_mpxj_command()
    if not base_cmd:
        raise AdapterUnavailableError(
            ext,
            "mpxj",
            "mpxj",
            "Install MPXJ CLI bridge or mount /opt/mpxj/mpxj-cli.jar with WITH_ADAPTERS=1.",
        )
    tmp_dir = tempfile.mkdtemp(prefix="vd_airgap_")
    try:
        src = Path(tmp_dir) / f"input.{ext}"
        dst = Path(tmp_dir) / "output.xer"
        src.write_bytes(data)
        proc = _run_subprocess_safe([*base_cmd, str(src), str(dst)], cwd=tmp_dir)
        if proc.returncode != 0 or not dst.is_file():
            raise ExtractionError("adapter_failed", f"MPXJ conversion failed for .{ext} (rc={proc.returncode}).")
        result = extract_xer(dst.read_bytes(), **opts)
        result["metadata"]["adapter"] = "mpxj"
        return result
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _adapter_mdbtools(data: bytes, ext: str, _: dict[str, Any]) -> dict[str, Any]:
    binary = shutil.which("mdb-tables")
    export_bin = shutil.which("mdb-export")
    if not binary or not export_bin:
        raise AdapterUnavailableError(
            ext,
            "mdbtools",
            "mdb-tables",
            "Install mdbtools (or build Docker image with --build-arg WITH_ADAPTERS=1).",
        )
    tmp_dir = tempfile.mkdtemp(prefix="vd_airgap_")
    try:
        src = Path(tmp_dir) / f"input.{ext}"
        src.write_bytes(data)
        proc = _run_subprocess_safe([binary, "-1", str(src)], cwd=tmp_dir)
        if proc.returncode != 0:
            raise ExtractionError("adapter_failed", f"mdb-tables failed for .{ext} (rc={proc.returncode}).")
        table_names = [t.strip() for t in _decode_text(proc.stdout).splitlines() if t.strip()]
        tables: list[dict[str, Any]] = []
        md_parts = [f"# Microsoft Access Database (.{ext.upper()})"]
        for tname in table_names:
            exp = _run_subprocess_safe([export_bin, str(src), tname], cwd=tmp_dir)
            if exp.returncode == 0 and exp.stdout:
                parsed = extract_csv(exp.stdout)
                if parsed["tables"]:
                    tbl = parsed["tables"][0]
                    tbl["name"] = tname
                    tables.append(tbl)
                    md_parts.append(f"## Table: {tname}\n\n" + _render_markdown_table(tbl["columns"], tbl["rows"]))
        return {
            "metadata": {"adapter": "mdbtools", "table_count": len(tables)},
            "tables": tables,
            "markdown": "\n\n".join(md_parts),
        }
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _adapter_pst(data: bytes, ext: str, opts: dict[str, Any]) -> dict[str, Any]:
    binary = shutil.which("readpst")
    if not binary:
        raise AdapterUnavailableError(
            ext,
            "libpst",
            "readpst",
            "Install pst-utils (or build Docker image with --build-arg WITH_ADAPTERS=1).",
        )
    tmp_dir = tempfile.mkdtemp(prefix="vd_airgap_")
    try:
        src = Path(tmp_dir) / f"input.{ext}"
        out_dir = Path(tmp_dir) / "out"
        out_dir.mkdir()
        src.write_bytes(data)
        proc = _run_subprocess_safe([binary, "-r", "-o", str(out_dir), str(src)], cwd=tmp_dir)
        if proc.returncode != 0:
            raise ExtractionError("adapter_failed", f"readpst failed for .{ext} (rc={proc.returncode}).")
        mbox_files = sorted(out_dir.rglob("mbox"))
        combined = b"\n".join(f.read_bytes() for f in mbox_files)
        if not combined.strip():
            return {"metadata": {"adapter": "libpst", "message_count": 0}, "tables": [], "markdown": "# Outlook PST\n\n_(No messages extracted)_"}
        result = extract_mbox(combined, **opts)
        result["metadata"]["adapter"] = "libpst"
        return result
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# ---------------------------------------------------------------------------
# Format Registry & Dispatch
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class NativeFormatSpec:
    extension: str
    name: str
    media_type: str
    engine: str
    extractor: Callable[..., dict[str, Any]]
    capabilities: list[str]


NATIVE_FORMATS: dict[str, NativeFormatSpec] = {
    "xer": NativeFormatSpec(
        "xer",
        "Primavera P6 Schedule (XER)",
        "application/x-primavera-xer",
        "vergedocs-native-xer",
        extract_xer,
        ["tables", "wbs_hierarchy", "predecessors", "markdown", "chunks"],
    ),
    "vsdx": NativeFormatSpec(
        "vsdx",
        "Microsoft Visio Drawing (VSDX)",
        "application/vnd.ms-visio.drawing",
        "vergedocs-native-vsdx",
        extract_vsdx,
        ["pages", "shapes", "connectors", "mermaid_diagram", "markdown", "chunks"],
    ),
    "ods": NativeFormatSpec(
        "ods",
        "OpenDocument Spreadsheet (ODS)",
        "application/vnd.oasis.opendocument.spreadsheet",
        "vergedocs-native-odf",
        extract_ods,
        ["sheets", "tables", "markdown", "chunks"],
    ),
    "odt": NativeFormatSpec(
        "odt",
        "OpenDocument Text (ODT)",
        "application/vnd.oasis.opendocument.text",
        "vergedocs-native-odf",
        extract_odt,
        ["headings", "paragraphs", "lists", "tables", "markdown", "chunks"],
    ),
    "odp": NativeFormatSpec(
        "odp",
        "OpenDocument Presentation (ODP)",
        "application/vnd.oasis.opendocument.presentation",
        "vergedocs-native-odf",
        extract_odp,
        ["slides", "speaker_notes", "tables", "markdown", "chunks"],
    ),
    "rtf": NativeFormatSpec(
        "rtf",
        "Rich Text Format (RTF)",
        "application/rtf",
        "vergedocs-native-rtf",
        extract_rtf,
        ["headings", "paragraphs", "tables", "unicode", "markdown", "chunks"],
    ),
    "fire": NativeFormatSpec(
        "fire",
        "IRS Pub. 1220 FIRE Fixed-Width 1099",
        "text/x-irs-fire",
        "vergedocs-native-fire",
        extract_fire,
        ["t_a_b_c_k_f_records", "tin_masking", "iris_csv_rows", "control_validation", "markdown", "chunks"],
    ),
    "eml": NativeFormatSpec(
        "eml",
        "Email Message (RFC 5322 EML)",
        "message/rfc822",
        "vergedocs-native-email",
        extract_eml,
        ["headers", "body", "attachment_manifest_sha256", "markdown", "chunks"],
    ),
    "mbox": NativeFormatSpec(
        "mbox",
        "Email Mailbox Archive (MBOX)",
        "application/mbox",
        "vergedocs-native-email",
        extract_mbox,
        ["multi_message", "headers", "body", "attachment_manifest_sha256", "markdown", "chunks"],
    ),
    "docx": NativeFormatSpec(
        "docx",
        "Microsoft Word Document (DOCX)",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "vergedocs-native-ooxml",
        extract_docx,
        ["headings", "paragraphs", "tables", "markdown", "chunks"],
    ),
    "xlsx": NativeFormatSpec(
        "xlsx",
        "Microsoft Excel Workbook (XLSX)",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "vergedocs-native-ooxml",
        extract_xlsx,
        ["sheets", "shared_strings", "tables", "markdown", "chunks"],
    ),
    "csv": NativeFormatSpec(
        "csv",
        "Comma/Delimited Values (CSV)",
        "text/csv",
        "vergedocs-native-csv",
        extract_csv,
        ["dialect_sniff", "tables", "markdown", "chunks"],
    ),
    "xps": NativeFormatSpec(
        "xps",
        "XML Paper Specification (XPS/OXPS)",
        "application/vnd.ms-xpsdocument",
        "vergedocs-native-xps",
        extract_xps,
        ["fixed_pages", "glyph_reading_order", "markdown", "chunks"],
    ),
}

ADAPTER_FORMATS: dict[str, AdapterSpec] = {
    "pub": AdapterSpec(
        "pub",
        "Microsoft Publisher (PUB)",
        "application/x-mspublisher",
        "libreoffice",
        "soffice",
        "Optional acceleration: install libreoffice-draw + libreoffice-writer or build with WITH_ADAPTERS=1",
        _adapter_libreoffice,
        "vergedocs-native-ole2-pub",
        extract_pub_native,
        ["ole2_cfbf", "quill_story_text", "summary_properties", "stream_manifest", "markdown", "chunks"],
        ["full_layout_conversion", "headings", "paragraphs", "tables", "markdown", "chunks"],
    ),
    "wpd": AdapterSpec(
        "wpd",
        "WordPerfect Document (WPD)",
        "application/vnd.wordperfect",
        "libreoffice",
        "soffice",
        "Optional acceleration: install libreoffice-writer or build with WITH_ADAPTERS=1",
        _adapter_libreoffice,
        "vergedocs-native-wpd",
        extract_wpd_native,
        ["wpc_header", "prefix_metadata", "wp5_wp6_text_runs", "paragraphs", "markdown", "chunks"],
        ["full_layout_conversion", "headings", "paragraphs", "tables", "markdown", "chunks"],
    ),
    "mpp": AdapterSpec(
        "mpp",
        "Microsoft Project Schedule (MPP)",
        "application/vnd.ms-project",
        "mpxj",
        "mpxj",
        "Optional acceleration: install MPXJ CLI or mount /opt/mpxj/mpxj-cli.jar with WITH_ADAPTERS=1",
        _adapter_mpxj,
        "vergedocs-native-ole2-mpp",
        extract_mpp_native,
        ["ole2_cfbf", "summary_properties", "task_and_wbs_strings", "stream_manifest", "markdown", "chunks"],
        ["full_schedule_conversion", "wbs_hierarchy", "predecessors", "tables", "markdown", "chunks"],
    ),
    "mdb": AdapterSpec(
        "mdb",
        "Microsoft Access Legacy Database (MDB)",
        "application/x-msaccess",
        "mdbtools",
        "mdb-tables",
        "Optional acceleration: install mdbtools or build with WITH_ADAPTERS=1",
        _adapter_mdbtools,
        "vergedocs-native-jet-mdb",
        lambda data, **kw: extract_access_native(data, ext="mdb", **kw),
        ["jet_header", "page_classification", "catalog_table_names", "utf16_ascii_records", "markdown", "chunks"],
        ["full_table_export", "sql_schema_rows", "tables", "markdown", "chunks"],
    ),
    "accdb": AdapterSpec(
        "accdb",
        "Microsoft Access Database (ACCDB)",
        "application/x-msaccess",
        "mdbtools",
        "mdb-tables",
        "Optional acceleration: install mdbtools or build with WITH_ADAPTERS=1",
        _adapter_mdbtools,
        "vergedocs-native-ace-accdb",
        lambda data, **kw: extract_access_native(data, ext="accdb", **kw),
        ["ace_header", "page_classification", "catalog_table_names", "utf16_ascii_records", "markdown", "chunks"],
        ["full_table_export", "sql_schema_rows", "tables", "markdown", "chunks"],
    ),
    "pst": AdapterSpec(
        "pst",
        "Microsoft Outlook Personal Storage (PST)",
        "application/vnd.ms-outlook",
        "libpst",
        "readpst",
        "Optional acceleration: install pst-utils or build with WITH_ADAPTERS=1",
        _adapter_pst,
        "vergedocs-native-pst",
        extract_pst_native,
        ["bdn_header", "ansi_unicode_detection", "rfc822_mime_messages", "folder_hints", "markdown", "chunks"],
        ["full_mbox_export", "multi_message", "attachment_manifest_sha256", "markdown", "chunks"],
    ),
}

FORMAT_ALIASES: dict[str, str] = {
    "oxps": "xps",
    "tsv": "csv",
}


def list_supported_formats() -> list[dict[str, Any]]:
    """Return honest live catalog of all 19 supported formats with active engine & capabilities."""
    catalog: list[dict[str, Any]] = []
    for ext, spec in sorted(NATIVE_FORMATS.items()):
        catalog.append(
            {
                "format": ext,
                "extension": f".{ext}",
                "name": spec.name,
                "media_type": spec.media_type,
                "mode": "native",
                "engine": spec.engine,
                "available": True,
                "adapter_available": False,
                "capabilities": spec.capabilities,
            }
        )
    for ext, spec in sorted(ADAPTER_FORMATS.items()):
        adapter_ready = _is_adapter_available(spec)
        active_engine = f"vergedocs-adapter-{spec.adapter_name}" if adapter_ready else spec.native_engine
        catalog.append(
            {
                "format": ext,
                "extension": f".{ext}",
                "name": spec.name,
                "media_type": spec.media_type,
                "mode": "adapter" if adapter_ready else "native",
                "engine": active_engine,
                "native_engine": spec.native_engine,
                "adapter_engine": f"vergedocs-adapter-{spec.adapter_name}",
                "adapter_available": adapter_ready,
                "optional_binary": spec.binary,
                "available": True,
                "capabilities": spec.adapter_capabilities if adapter_ready else spec.native_capabilities,
                "install_hint": spec.install_hint,
            }
        )
    return catalog


def detect_format(data: bytes, filename: str | None = None, format_hint: str | None = None) -> str:
    """Resolve canonical format identifier from explicit hint, filename extension, or content sniffing."""
    candidate = ""
    if format_hint:
        candidate = format_hint.strip().lower().lstrip(".")
    elif filename:
        suffix = Path(filename).suffix.lower().lstrip(".")
        candidate = suffix

    candidate = FORMAT_ALIASES.get(candidate, candidate)

    # IRS FIRE files commonly arrive with .txt, .dat, or .1099 extension
    if candidate in ("", "txt", "dat", "1099") and _looks_like_irs_fire(data):
        return "fire"

    if candidate == "msg":
        return "msg"

    if candidate in NATIVE_FORMATS or candidate in ADAPTER_FORMATS:
        return candidate

    # Content-based sniffing when no/unknown filename supplied
    head = data[:512]
    if head.lstrip().startswith(b"{\\rtf"):
        return "rtf"
    if head.startswith(b"ERMHDR\t") or b"\n%T\t" in data[:2048]:
        return "xer"
    if head.startswith(b"From "):
        return "mbox"
    if head.startswith(b"!BDN"):
        return "pst"
    if head.startswith(b"\xffWPC"):
        return "wpd"
    if len(head) >= 20 and head[4:20] == b"Standard Jet DB\x00":
        return "mdb"
    if len(head) >= 20 and head[4:20] == b"Standard ACE DB\x00":
        return "accdb"
    if is_ole2(data):
        try:
            ole = parse_ole2(data)
            lower_paths = {p.lower() for p in ole.streams.keys()}
            if any("__substg1.0" in p or "__properties_version1.0" in p for p in lower_paths):
                return "msg"
            if any("quill" in p or p.rsplit("/", 1)[-1] == "contents" for p in lower_paths):
                return "pub"
            if any("props" in p or "tbknd" in p or "project" in p for p in lower_paths):
                return "mpp"
        except OLE2ParseError:
            pass
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
                names = set(zf.namelist())
                if "word/document.xml" in names:
                    return "docx"
                if "xl/workbook.xml" in names:
                    return "xlsx"
                if any(n.startswith("visio/pages/") for n in names):
                    return "vsdx"
                if any(n.lower().endswith(".fpage") for n in names):
                    return "xps"
                if "mimetype" in names:
                    mt = zf.read("mimetype").decode("ascii", errors="ignore").strip()
                    if "spreadsheet" in mt:
                        return "ods"
                    if "presentation" in mt:
                        return "odp"
                    if "text" in mt:
                        return "odt"
        except zipfile.BadZipFile:
            pass

    raise UnsupportedFormatError(candidate or "unknown")


def extract_document(
    data: bytes,
    *,
    filename: str | None = None,
    format_hint: str | None = None,
    chunk_size: int = 1500,
    chunk_max_tokens: int | None = None,
    chunk_overlap_tokens: int = 0,
    redact: str = "off",
    unmask_tin: bool = False,
    watermark: bool = False,
) -> dict[str, Any]:
    """Extract a document strictly in memory / zero-retention sandbox into RAG-ready JSON + Markdown."""
    if not data:
        raise ExtractionError("empty_payload", "Uploaded document payload is empty.", status_code=400)

    try:
        redact_profile = validate_profile(redact)
    except ValueError as exc:
        raise ExtractionError("invalid_redact_profile", str(exc), status_code=400) from exc

    start = time.perf_counter()
    fmt = detect_format(data, filename=filename, format_hint=format_hint)
    opts = {"unmask_tin": unmask_tin}

    try:
        if fmt == "msg":
            raw_res = extract_msg_native(data, **opts)
            media_type = "application/vnd.ms-outlook"
            engine = "vergedocs-native-msg"
        elif fmt in NATIVE_FORMATS:
            spec = NATIVE_FORMATS[fmt]
            raw_res = spec.extractor(data, **opts)
            media_type = spec.media_type
            engine = spec.engine
        elif fmt in ADAPTER_FORMATS:
            aspec = ADAPTER_FORMATS[fmt]
            media_type = aspec.media_type
            if _is_adapter_available(aspec):
                raw_res = aspec.runner(data, fmt, opts)
                engine = f"vergedocs-adapter-{aspec.adapter_name}"
            else:
                raw_res = aspec.native_extractor(data, **opts)
                engine = aspec.native_engine
        else:
            raise UnsupportedFormatError(fmt)
    except ExtractionError:
        raise
    except (ET.ParseError, zipfile.BadZipFile, zlib.error, struct.error, KeyError, ValueError, EOFError) as exc:
        raise ExtractionError(
            "parse_error",
            f"Malformed or corrupted .{fmt} document container: {type(exc).__name__}.",
            status_code=422,
        ) from exc

    markdown = raw_res.get("markdown", "")
    metadata = dict(raw_res.get("metadata", {}))
    tables = list(raw_res.get("tables", []))

    if watermark:
        notice = (
            "\n\n---\n"
            "> **[VergeDocs Airgap — Local Evaluation Mode]** "
            "Watermarked output. Activate an offline Ed25519 enterprise license at https://vergedocs.com "
            "or contact support@vergedocs.com."
        )
        markdown = markdown + notice
        metadata["evaluation_watermark"] = True

    markdown, tables, metadata, redaction_audit = redact_extraction_payload(
        markdown,
        tables,
        metadata,
        profile=redact_profile,
    )
    if redact_profile != "off":
        metadata["redaction"] = redaction_audit

    chunks = build_chunks(
        markdown,
        chunk_size=chunk_size,
        max_tokens=chunk_max_tokens,
        overlap_tokens=chunk_overlap_tokens,
    )
    elapsed_ms = round((time.perf_counter() - start) * 1000.0, 3)

    out: dict[str, Any] = {
        "format": fmt,
        "media_type": media_type,
        "engine": engine,
        "elapsed_ms": elapsed_ms,
        "metadata": metadata,
        "tables": tables,
        "markdown": markdown,
        "chunks": chunks,
        "redaction": redaction_audit,
    }
    if "mermaid_diagram" in raw_res:
        out["mermaid_diagram"] = raw_res["mermaid_diagram"]
    return out
