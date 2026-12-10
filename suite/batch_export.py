"""VergeDocs Suite — Batch Directory Export & 19-Format Registry Summary.

Provides offline, zero-retention batch extraction over a local directory and
writes Markdown, CSV, JSON, and standalone HTML outputs alongside a complete
19-format VergeDocs extraction registry summary.

Copyright (c) 2026 VergeDocs — https://vergedocs.com — support@vergedocs.com
"""

from __future__ import annotations

import csv
import datetime as _dt
import html
import io
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

SUITE_DIR = Path(__file__).resolve().parent
REPO_ROOT = SUITE_DIR.parent
AIRGAP_ENGINE_DIR = REPO_ROOT / "airgap-engine"

if str(SUITE_DIR) not in sys.path:
    sys.path.insert(0, str(SUITE_DIR))
if AIRGAP_ENGINE_DIR.is_dir() and str(AIRGAP_ENGINE_DIR) not in sys.path:
    sys.path.append(str(AIRGAP_ENGINE_DIR))

from extractors import (  # noqa: E402
    ADAPTER_FORMATS,
    NATIVE_FORMATS,
    ExtractionError,
    extract_document,
    list_supported_formats,
)
from license_gate import SuiteLicenseClaims, SuiteLicenseGate  # noqa: E402

SUPPORTED_EXPORT_FORMATS: tuple[str, ...] = ("md", "csv", "json", "html")
DEFAULT_MAX_FILE_BYTES = 25 * 1024 * 1024


def get_19_format_registry_summary(
    *,
    exclude_formats: Iterable[str] | None = None,
    product: str = "VergeDocs Suite",
) -> dict[str, Any]:
    """Return a structured summary of VergeDocs extraction formats (optionally excluding formats)."""
    excluded = {str(f).strip().lower() for f in (exclude_formats or ())}
    supported = [f for f in list_supported_formats() if str(f["format"]).lower() not in excluded]
    native_list = [f for f in supported if f["format"] in NATIVE_FORMATS]
    adapter_list = [f for f in supported if f["format"] in ADAPTER_FORMATS]

    enriched: list[dict[str, Any]] = []
    for entry in supported:
        fmt = str(entry["format"])
        spec = NATIVE_FORMATS.get(fmt) or ADAPTER_FORMATS.get(fmt)
        enriched.append(
            {
                "format": fmt,
                "extension": f".{fmt}" if fmt != "fire" else ".txt (IRS FIRE)",
                "name": entry.get("name", fmt.upper()),
                "media_type": entry.get("media_type", "application/octet-stream"),
                "tier": "native" if fmt in NATIVE_FORMATS else "adapter-accelerated",
                "mode": entry.get("mode", "native"),
                "engine": entry.get("engine", ""),
                "available": bool(entry.get("available", False)),
                "capabilities": list(entry.get("capabilities", [])),
                "required_binary": entry.get("required_binary"),
                "install_hint": entry.get("install_hint"),
                "has_native_fallback": bool(
                    fmt in ADAPTER_FORMATS and getattr(spec, "native_extractor", None) is not None
                ),
            }
        )

    return {
        "product": product,
        "total_formats": len(enriched),
        "native_count": len(native_list),
        "adapter_count": len(adapter_list),
        "native_ready_count": sum(1 for f in supported if f.get("mode") == "native"),
        "native_extensions": [f["format"] for f in native_list],
        "adapter_extensions": [f["format"] for f in adapter_list],
        "formats": enriched,
    }


def _normalize_export_formats(formats: Iterable[str]) -> tuple[str, ...]:
    aliases = {
        "markdown": "md",
        "md": "md",
        "csv": "csv",
        "json": "json",
        "html": "html",
        "htm": "html",
    }
    normalized: list[str] = []
    for raw in formats:
        key = aliases.get(str(raw).strip().lower().lstrip("."))
        if key is None:
            raise ValueError(
                f"Unsupported batch export format {raw!r}. Choose from: {', '.join(SUPPORTED_EXPORT_FORMATS)}."
            )
        if key not in normalized:
            normalized.append(key)
    if not normalized:
        raise ValueError("At least one batch export format must be specified.")
    return tuple(normalized)


def _discover_files(input_dir: Path, *, output_dir: Path, recursive: bool) -> list[Path]:
    src_root = input_dir.resolve()
    out_root = output_dir.resolve()
    files: list[Path] = []
    if recursive:
        for dirpath, dirnames, filenames in os.walk(src_root):
            cur = Path(dirpath)
            pruned: list[str] = []
            for dname in sorted(dirnames):
                cand = (cur / dname).resolve()
                if cand == out_root:
                    continue
                pruned.append(dname)
            dirnames[:] = pruned
            for fname in sorted(filenames):
                if fname.startswith("~$") or fname.startswith("."):
                    continue
                files.append(cur / fname)
    else:
        for item in sorted(src_root.iterdir(), key=lambda p: p.name.lower()):
            if item.is_file() and not item.name.startswith("~$") and not item.name.startswith("."):
                files.append(item)
    files.sort(key=lambda p: p.relative_to(src_root).as_posix().lower())
    return files


@dataclass(frozen=True)
class BatchExportItem:
    """Extraction outcome for a single input file in a batch directory run."""

    source_relative_path: str
    byte_size: int
    detected_format: str
    status: str  # "exported" | "skipped_unsupported" | "skipped_oversize" | "skipped_trial_limit" | "error"
    table_count: int = 0
    chunk_count: int = 0
    elapsed_ms: float = 0.0
    markdown_path: str = ""
    json_path: str = ""
    csv_paths: list[str] = field(default_factory=list)
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_relative_path": self.source_relative_path,
            "byte_size": self.byte_size,
            "detected_format": self.detected_format,
            "status": self.status,
            "table_count": self.table_count,
            "chunk_count": self.chunk_count,
            "elapsed_ms": self.elapsed_ms,
            "markdown_path": self.markdown_path,
            "json_path": self.json_path,
            "csv_paths": list(self.csv_paths),
            "error": self.error,
        }


@dataclass
class BatchExportResult:
    """Aggregated batch directory export summary and generated output artifact paths."""

    input_dir: Path
    output_dir: Path
    export_formats: tuple[str, ...]
    generated_utc: str
    registry_summary: dict[str, Any]
    claims: SuiteLicenseClaims | None = None
    items: list[BatchExportItem] = field(default_factory=list)
    artifacts: dict[str, str] = field(default_factory=dict)

    @property
    def total_discovered(self) -> int:
        return len(self.items)

    @property
    def exported_count(self) -> int:
        return sum(1 for i in self.items if i.status == "exported")

    @property
    def skipped_count(self) -> int:
        return sum(1 for i in self.items if i.status.startswith("skipped_"))

    @property
    def error_count(self) -> int:
        return sum(1 for i in self.items if i.status == "error")

    def to_dict(self) -> dict[str, Any]:
        return {
            "product": "VergeDocs Suite",
            "version": "1.0.0",
            "generated_utc": self.generated_utc,
            "input_dir": str(self.input_dir),
            "output_dir": str(self.output_dir),
            "export_formats": list(self.export_formats),
            "license": self.claims.to_dict() if self.claims is not None else None,
            "summary": {
                "total_discovered": self.total_discovered,
                "exported": self.exported_count,
                "skipped": self.skipped_count,
                "errors": self.error_count,
                "total_tables": sum(i.table_count for i in self.items),
                "total_chunks": sum(i.chunk_count for i in self.items),
            },
            "registry_summary": self.registry_summary,
            "artifacts": dict(self.artifacts),
            "items": [i.to_dict() for i in self.items],
        }


def _safe_table_slug(name: str, idx: int) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in (name or f"table_{idx}"))
    cleaned = cleaned.strip("_") or f"table_{idx}"
    return cleaned[:48]


def _render_batch_markdown(
    result: BatchExportResult,
    extracted_payloads: list[tuple[BatchExportItem, dict[str, Any] | None]],
) -> str:
    reg = result.registry_summary
    lines = [
        "# VergeDocs Suite — Batch Directory Export Summary",
        "",
        f"- **Generated (UTC):** {result.generated_utc}",
        f"- **Files Discovered:** {result.total_discovered}",
        f"- **Exported:** {result.exported_count}",
        f"- **Skipped:** {result.skipped_count}",
        f"- **Errors:** {result.error_count}",
        f"- **19-Format Registry:** {reg['total_formats']} formats ({reg['native_count']} native, {reg['adapter_count']} adapter-capable)",
        "",
        "## Processed Files",
        "",
        "| File | Format | Status | Bytes | Tables | Chunks | Time (ms) |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for item in result.items:
        lines.append(
            f"| {item.source_relative_path} | {item.detected_format or '—'} | {item.status} | "
            f"{item.byte_size} | {item.table_count} | {item.chunk_count} | {item.elapsed_ms:.2f} |"
        )
    lines.append("")
    for item, payload in extracted_payloads:
        if payload is not None and payload.get("markdown"):
            lines.append(f"---\n\n<!-- Source: {item.source_relative_path} -->\n")
            lines.append(str(payload["markdown"]))
            lines.append("")
    lines.append("---\n\n© 2026 VergeDocs · https://vergedocs.com · support@vergedocs.com\n")
    return "\n".join(lines)


def _render_batch_html(
    result: BatchExportResult,
    extracted_payloads: list[tuple[BatchExportItem, dict[str, Any] | None]],
) -> str:
    reg = result.registry_summary
    esc = html.escape

    file_rows_html: list[str] = []
    for item in result.items:
        badge_cls = (
            "badge-ok"
            if item.status == "exported"
            else ("badge-warn" if item.status.startswith("skipped_") else "badge-err")
        )
        detail = esc(item.error) if item.error else f"{item.table_count} table(s), {item.chunk_count} chunk(s)"
        file_rows_html.append(
            "<tr>"
            f"<td><code>{esc(item.source_relative_path)}</code></td>"
            f"<td><span class='fmt-pill'>{esc(item.detected_format or 'unknown')}</span></td>"
            f"<td><span class='badge {badge_cls}'>{esc(item.status)}</span></td>"
            f"<td class='num'>{item.byte_size:,}</td>"
            f"<td class='num'>{item.table_count}</td>"
            f"<td class='num'>{item.chunk_count}</td>"
            f"<td class='num'>{item.elapsed_ms:.2f}</td>"
            f"<td>{detail}</td>"
            "</tr>"
        )

    reg_rows_html: list[str] = []
    for fmt in reg["formats"]:
        avail_cls = "badge-ok" if fmt["available"] else "badge-warn"
        avail_lbl = "Ready" if fmt["available"] else "Adapter Optional"
        caps = ", ".join(fmt["capabilities"][:4])
        reg_rows_html.append(
            "<tr>"
            f"<td><code>{esc(fmt['extension'])}</code></td>"
            f"<td>{esc(fmt['name'])}</td>"
            f"<td>{esc(fmt['mode'])}</td>"
            f"<td><span class='badge {avail_cls}'>{avail_lbl}</span></td>"
            f"<td>{esc(caps)}</td>"
            "</tr>"
        )

    previews_html: list[str] = []
    for item, payload in extracted_payloads:
        if payload is None:
            continue
        md_snippet = str(payload.get("markdown", ""))[:1800]
        previews_html.append(
            "<details class='doc-detail'>"
            f"<summary><strong>{esc(item.source_relative_path)}</strong> "
            f"({esc(item.detected_format.upper())} &middot; {item.table_count} tables &middot; {item.chunk_count} chunks)</summary>"
            f"<pre class='md-pre'>{esc(md_snippet)}</pre>"
            "</details>"
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>VergeDocs Suite — Batch Export Report</title>
<style>
  :root {{
    --pine: #081B14;
    --cypress: #103226;
    --steel: #2E5A44;
    --emerald: #34D399;
    --silver: #D4DCE0;
    --mineral: #F6F8F7;
    --ink: #0B1F17;
    --muted: #4B6359;
    --white: #FFFFFF;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    background: var(--mineral);
    color: var(--ink);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    line-height: 1.5;
  }}
  header {{
    background: var(--pine);
    color: var(--white);
    padding: 20px 28px;
    border-bottom: 1px solid var(--steel);
  }}
  header h1 {{ margin: 0 0 4px; font-size: 20px; }}
  header p {{ margin: 0; color: var(--silver); font-size: 13px; }}
  .wrap {{ max-width: 1120px; margin: 0 auto; padding: 24px; }}
  .kpis {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
    gap: 14px;
    margin-bottom: 20px;
  }}
  .card {{
    background: var(--white);
    border: 1px solid var(--silver);
    border-radius: 10px;
    padding: 18px;
    margin-bottom: 18px;
  }}
  .kpi-label {{ font-size: 11.5px; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); }}
  .kpi-val {{ font-size: 26px; font-weight: 700; color: var(--pine); margin-top: 4px; }}
  h2 {{ margin: 0 0 10px; font-size: 16px; color: var(--pine); }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ padding: 9px 10px; border-bottom: 1px solid var(--silver); text-align: left; }}
  th {{ font-size: 11.5px; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); }}
  td.num, th.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .badge {{
    display: inline-block; padding: 2px 8px; border-radius: 999px;
    font-size: 11.5px; font-weight: 600;
  }}
  .badge-ok {{ background: #ECFDF5; color: #065F46; }}
  .badge-warn {{ background: #FFFBEB; color: #92400E; }}
  .badge-err {{ background: #FEF2F2; color: #991B1B; }}
  .fmt-pill {{
    display: inline-block; padding: 2px 7px; border-radius: 6px;
    background: var(--mineral); border: 1px solid var(--silver); font-size: 12px;
  }}
  .doc-detail {{
    border: 1px solid var(--silver); border-radius: 8px; padding: 10px 14px; margin-bottom: 10px;
    background: var(--mineral);
  }}
  .doc-detail summary {{ cursor: pointer; font-size: 13.5px; color: var(--pine); }}
  .md-pre {{
    background: var(--pine); color: var(--mineral); padding: 12px; border-radius: 6px;
    overflow-x: auto; font-size: 12px; white-space: pre-wrap; margin-top: 10px;
  }}
  footer {{
    text-align: center; font-size: 12px; color: var(--muted); padding: 12px 24px 28px;
  }}
</style>
</head>
<body>
<header>
  <h1>VergeDocs Suite &mdash; Offline Batch Export Report</h1>
  <p>Generated {esc(result.generated_utc)} &bull; Zero Cloud Uploads &bull; {reg['total_formats']}-Format Extraction Registry</p>
</header>
<main class="wrap">
  <div class="kpis">
    <div class="card"><div class="kpi-label">Discovered Files</div><div class="kpi-val">{result.total_discovered}</div></div>
    <div class="card"><div class="kpi-label">Exported</div><div class="kpi-val">{result.exported_count}</div></div>
    <div class="card"><div class="kpi-label">Skipped / Errors</div><div class="kpi-val">{result.skipped_count + result.error_count}</div></div>
    <div class="card"><div class="kpi-label">Supported Formats</div><div class="kpi-val">{reg['total_formats']}</div></div>
  </div>

  <div class="card">
    <h2>Batch Extraction Results</h2>
    <table>
      <thead>
        <tr>
          <th>Relative Path</th><th>Format</th><th>Status</th>
          <th class="num">Bytes</th><th class="num">Tables</th><th class="num">Chunks</th><th class="num">Time (ms)</th><th>Detail</th>
        </tr>
      </thead>
      <tbody>
        {''.join(file_rows_html) if file_rows_html else '<tr><td colspan="8">No files processed.</td></tr>'}
      </tbody>
    </table>
  </div>

  <div class="card">
    <h2>Document Previews</h2>
    {''.join(previews_html) if previews_html else '<p>No extracted previews available.</p>'}
  </div>

  <div class="card">
    <h2>19-Format Extraction Registry ({reg['native_count']} Native &middot; {reg['adapter_count']} Adapter-Capable)</h2>
    <table>
      <thead>
        <tr><th>Extension</th><th>Format Name</th><th>Mode</th><th>Availability</th><th>Capabilities</th></tr>
      </thead>
      <tbody>
        {''.join(reg_rows_html)}
      </tbody>
    </table>
  </div>
</main>
<footer>&copy; 2026 VergeDocs &bull; https://vergedocs.com &bull; support@vergedocs.com</footer>
</body>
</html>
"""


def export_directory(
    input_dir: str | Path,
    output_dir: str | Path,
    *,
    formats: Iterable[str] = SUPPORTED_EXPORT_FORMATS,
    recursive: bool = True,
    chunk_size: int = 1500,
    unmask_tin: bool = False,
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
    license_gate: SuiteLicenseGate | None = None,
) -> BatchExportResult:
    """Extract all supported documents under input_dir and export MD/CSV/JSON/HTML."""
    src_root = Path(input_dir).resolve()
    dst_root = Path(output_dir).resolve()
    if not src_root.is_dir():
        raise FileNotFoundError(f"Input directory does not exist: {input_dir}")

    norm_formats = _normalize_export_formats(formats)
    dst_root.mkdir(parents=True, exist_ok=True)

    claims = license_gate.get_claims() if license_gate is not None else None
    max_files = claims.max_batch_files if claims is not None else None

    registry = get_19_format_registry_summary()
    discovered = _discover_files(src_root, output_dir=dst_root, recursive=recursive)

    items: list[BatchExportItem] = []
    extracted_payloads: list[tuple[BatchExportItem, dict[str, Any] | None]] = []
    exported_so_far = 0

    for src_path in discovered:
        rel_posix = src_path.relative_to(src_root).as_posix()
        rel_obj = Path(rel_posix)
        byte_size = src_path.stat().st_size

        if byte_size > max_file_bytes:
            item = BatchExportItem(
                source_relative_path=rel_posix,
                byte_size=byte_size,
                detected_format="",
                status="skipped_oversize",
                error=f"File exceeds max_file_bytes ({max_file_bytes}).",
            )
            items.append(item)
            extracted_payloads.append((item, None))
            continue

        if max_files is not None and exported_so_far >= max_files:
            item = BatchExportItem(
                source_relative_path=rel_posix,
                byte_size=byte_size,
                detected_format="",
                status="skipped_trial_limit",
                error=f"Evaluation batch limit ({max_files} files) reached. Activate a VergeDocs Suite license for unlimited batch export.",
            )
            items.append(item)
            extracted_payloads.append((item, None))
            continue

        raw_bytes = src_path.read_bytes()
        try:
            payload = extract_document(
                raw_bytes,
                filename=src_path.name,
                chunk_size=chunk_size,
                unmask_tin=unmask_tin,
                watermark=False,
            )
        except ExtractionError as exc:
            status = "skipped_unsupported" if exc.code == "unsupported_format" else "error"
            item = BatchExportItem(
                source_relative_path=rel_posix,
                byte_size=byte_size,
                detected_format=str(exc.details.get("format", "")),
                status=status,
                error=exc.message,
            )
            items.append(item)
            extracted_payloads.append((item, None))
            continue
        except Exception as exc:
            item = BatchExportItem(
                source_relative_path=rel_posix,
                byte_size=byte_size,
                detected_format="",
                status="error",
                error=str(exc),
            )
            items.append(item)
            extracted_payloads.append((item, None))
            continue

        exported_so_far += 1
        detected_fmt = str(payload.get("format", ""))
        tables = list(payload.get("tables", []))
        chunks = list(payload.get("chunks", []))
        elapsed_ms = float(payload.get("elapsed_ms", 0.0))

        md_rel_str = ""
        json_rel_str = ""
        csv_rel_list: list[str] = []

        if "md" in norm_formats:
            md_rel = rel_obj.with_suffix(rel_obj.suffix + ".md")
            md_out = dst_root / md_rel
            md_out.parent.mkdir(parents=True, exist_ok=True)
            md_out.write_text(str(payload.get("markdown", "")), encoding="utf-8")
            md_rel_str = md_rel.as_posix()

        if "json" in norm_formats:
            json_rel = rel_obj.with_suffix(rel_obj.suffix + ".json")
            json_out = dst_root / json_rel
            json_out.parent.mkdir(parents=True, exist_ok=True)
            doc_json = {
                "filename": src_path.name,
                "source_relative_path": rel_posix,
                "byte_size": byte_size,
                **payload,
            }
            json_out.write_text(json.dumps(doc_json, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            json_rel_str = json_rel.as_posix()

        if "csv" in norm_formats and tables:
            for t_idx, tbl in enumerate(tables, start=1):
                cols = [str(c) for c in tbl.get("columns", [])]
                rows = tbl.get("rows", [])
                if not cols:
                    continue
                slug = _safe_table_slug(str(tbl.get("name", f"table_{t_idx}")), t_idx)
                csv_rel = rel_obj.parent / f"{rel_obj.stem}_{slug}.csv"
                csv_out = dst_root / csv_rel
                csv_out.parent.mkdir(parents=True, exist_ok=True)
                buf = io.StringIO()
                writer = csv.writer(buf, lineterminator="\n")
                writer.writerow(cols)
                for row in rows:
                    writer.writerow(["" if v is None else str(v) for v in row])
                csv_out.write_text(buf.getvalue(), encoding="utf-8", newline="")
                csv_rel_list.append(csv_rel.as_posix())

        item = BatchExportItem(
            source_relative_path=rel_posix,
            byte_size=byte_size,
            detected_format=detected_fmt,
            status="exported",
            table_count=len(tables),
            chunk_count=len(chunks),
            elapsed_ms=elapsed_ms,
            markdown_path=md_rel_str,
            json_path=json_rel_str,
            csv_paths=csv_rel_list,
        )
        items.append(item)
        extracted_payloads.append((item, payload))

    generated_utc = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    result = BatchExportResult(
        input_dir=src_root,
        output_dir=dst_root,
        export_formats=norm_formats,
        generated_utc=generated_utc,
        registry_summary=registry,
        claims=claims,
        items=items,
    )

    if "csv" in norm_formats:
        index_csv = dst_root / "batch_index.csv"
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")
        writer.writerow(
            [
                "source_relative_path",
                "detected_format",
                "status",
                "byte_size",
                "table_count",
                "chunk_count",
                "elapsed_ms",
                "error",
            ]
        )
        for item in items:
            writer.writerow(
                [
                    item.source_relative_path,
                    item.detected_format,
                    item.status,
                    item.byte_size,
                    item.table_count,
                    item.chunk_count,
                    item.elapsed_ms,
                    item.error,
                ]
            )
        index_csv.write_text(buf.getvalue(), encoding="utf-8", newline="")
        result.artifacts["batch_index_csv"] = str(index_csv)

    if "md" in norm_formats:
        summary_md = dst_root / "batch_summary.md"
        summary_md.write_text(_render_batch_markdown(result, extracted_payloads), encoding="utf-8")
        result.artifacts["batch_summary_md"] = str(summary_md)

    if "html" in norm_formats:
        report_html = dst_root / "batch_report.html"
        report_html.write_text(_render_batch_html(result, extracted_payloads), encoding="utf-8")
        result.artifacts["batch_report_html"] = str(report_html)

    if "json" in norm_formats:
        manifest_json = dst_root / "batch_manifest.json"
        result.artifacts["batch_manifest_json"] = str(manifest_json)
        manifest_json.write_text(json.dumps(result.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    return result
