"""VergeDocs Publisher Rescue — Microsoft Publisher Oct 2026 EOL Migration Audit Report.

Inspects Microsoft Publisher (.pub) OLE2 containers locally and combines structural
metadata (page/frame totals, embedded media inventory, detected fonts and missing
font fallbacks) with batch conversion results to generate an executive HTML
migration audit report.

100% offline. Zero cloud uploads.

Copyright (c) 2026 VergeDocs — https://vergedocs.com/tools/publisher-rescue/
"""

from __future__ import annotations

import datetime as _dt
import html
import re
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from converter import (
    OLE2_MAGIC,
    BatchConversionResult,
    ConversionItemResult,
    discover_pub_files,
    validate_pub_file,
)

REPORT_TITLE = "Microsoft Publisher Oct 2026 EOL Migration Audit Report"
DEFAULT_AUDIT_FILENAME = "migration-audit-report.html"

# Fonts commonly installed out-of-the-box in cross-platform LibreOffice environments
DEFAULT_AVAILABLE_FONTS: frozenset[str] = frozenset(
    {
        "Arial",
        "Times New Roman",
        "Courier New",
        "Liberation Sans",
        "Liberation Serif",
        "Liberation Mono",
        "DejaVu Sans",
        "DejaVu Serif",
        "DejaVu Sans Mono",
        "Carlito",
        "Caladea",
    }
)

# Curated Microsoft Publisher / Office font -> open metric-compatible fallback table
FONT_FALLBACK_MAP: dict[str, tuple[str, str]] = {
    "Calibri": ("Carlito", "Metric-compatible sans-serif fallback for Office layouts"),
    "Cambria": ("Caladea", "Metric-compatible serif fallback for Office headings/body"),
    "Consolas": ("Liberation Mono", "Fixed-width monospace fallback"),
    "Segoe UI": ("Liberation Sans", "Clean humanist sans-serif UI fallback"),
    "Verdana": ("DejaVu Sans", "Wide-tracking sans-serif screen fallback"),
    "Tahoma": ("DejaVu Sans", "Compact sans-serif label fallback"),
    "Georgia": ("Liberation Serif", "High-legibility display/body serif fallback"),
    "Garamond": ("EB Garamond / Liberation Serif", "Classic book-serif fallback"),
    "Book Antiqua": ("Liberation Serif", "Palatino-style serif fallback"),
    "Century Gothic": ("URW Gothic / Liberation Sans", "Geometric sans-serif display fallback"),
    "Franklin Gothic": ("Liberation Sans Narrow", "Condensed headline sans fallback"),
    "Agency FB": ("Liberation Sans Narrow", "Condensed technical/poster headline fallback"),
    "Impact": ("Liberation Sans Bold", "Heavy condensed display fallback"),
    "Comic Sans MS": ("Comic Neue / Liberation Sans", "Casual script/flyer fallback"),
    "Trebuchet MS": ("Liberation Sans", "Humanist sans-serif brochure fallback"),
    "Tw Cen MT": ("Liberation Sans", "Geometric display sans fallback"),
    "Gill Sans MT": ("Liberation Sans", "Humanist newsletter headline fallback"),
    "Rockwell": ("DejaVu Serif", "Slab-serif display fallback"),
    "Brush Script MT": ("URW Chancery L / Liberation Serif Italic", "Script display fallback"),
    "Mistral": ("Liberation Serif Italic", "Informal script fallback"),
    "Papyrus": ("Liberation Serif", "Stylized display serif fallback"),
    "Algerian": ("Liberation Serif Bold", "Decorative display title fallback"),
    "Bauhaus 93": ("Liberation Sans Bold", "Geometric poster headline fallback"),
    "Lucida Calligraphy": ("URW Chancery L / Liberation Serif Italic", "Calligraphic invitation fallback"),
    "Footlight MT Light": ("Liberation Serif", "Light editorial serif fallback"),
    "Edwardian Script ITC": ("URW Chancery L / Liberation Serif Italic", "Formal script fallback"),
    "Bradley Hand ITC": ("Liberation Sans Italic", "Handwritten note fallback"),
    "Wingdings": ("DejaVu Sans (Symbol Map)", "Icon glyph fallback — review bullet symbols"),
}

KNOWN_PUBLISHER_FONTS: tuple[str, ...] = tuple(
    sorted(set(DEFAULT_AVAILABLE_FONTS) | set(FONT_FALLBACK_MAP.keys()), key=len, reverse=True)
)

_MEDIA_SIGNATURES: tuple[tuple[str, bytes], ...] = (
    ("PNG", b"\x89PNG\r\n\x1a\n"),
    ("JPEG", b"\xff\xd8\xff"),
    ("GIF", b"GIF87a"),
    ("GIF", b"GIF89a"),
    ("TIFF", b"II*\x00"),
    ("TIFF", b"MM\x00*"),
    ("WMF", b"\xd7\xcd\xc6\x9a"),
)


@dataclass(frozen=True)
class EmbeddedMediaItem:
    """Single embedded image/media signature detected inside a .pub container."""

    media_type: str
    offset: int
    estimated_bytes: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "media_type": self.media_type,
            "offset": self.offset,
            "estimated_bytes": self.estimated_bytes,
        }


@dataclass(frozen=True)
class MissingFontFallback:
    """Detected Publisher font absent from baseline fonts with recommended fallback."""

    font: str
    fallback: str
    reason: str
    files_affected: int = 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "font": self.font,
            "fallback": self.fallback,
            "reason": self.reason,
            "files_affected": self.files_affected,
        }


@dataclass(frozen=True)
class PubFileAudit:
    """Structural and conversion audit summary for a single Microsoft Publisher file."""

    source_relative_path: str
    file_bytes: int
    valid_ole2: bool
    page_count: int
    frame_count: int
    embedded_media: tuple[EmbeddedMediaItem, ...]
    fonts_detected: tuple[str, ...]
    missing_font_fallbacks: tuple[MissingFontFallback, ...]
    conversion_status: str = "audited_only"
    target_formats: tuple[str, ...] = ()
    notes: str = ""

    @property
    def media_count(self) -> int:
        return len(self.embedded_media)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_relative_path": self.source_relative_path,
            "file_bytes": self.file_bytes,
            "valid_ole2": self.valid_ole2,
            "page_count": self.page_count,
            "frame_count": self.frame_count,
            "media_count": self.media_count,
            "embedded_media": [m.to_dict() for m in self.embedded_media],
            "fonts_detected": list(self.fonts_detected),
            "missing_font_fallbacks": [f.to_dict() for f in self.missing_font_fallbacks],
            "conversion_status": self.conversion_status,
            "target_formats": list(self.target_formats),
            "notes": self.notes,
        }


@dataclass
class MigrationAuditSummary:
    """Aggregated Microsoft Publisher Oct 2026 EOL Migration Audit Report data."""

    title: str
    generated_utc: str
    input_dir: Path
    total_files: int
    valid_files: int
    corrupt_files: int
    total_bytes: int
    total_pages: int
    total_frames: int
    total_embedded_media: int
    media_by_type: dict[str, int]
    unique_fonts: list[str]
    missing_font_fallbacks: list[MissingFontFallback]
    status_counts: dict[str, int]
    files: list[PubFileAudit] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "product": "VergeDocs Publisher Rescue",
            "title": self.title,
            "generated_utc": self.generated_utc,
            "input_dir": str(self.input_dir),
            "totals": {
                "total_files": self.total_files,
                "valid_files": self.valid_files,
                "corrupt_files": self.corrupt_files,
                "total_bytes": self.total_bytes,
                "total_pages": self.total_pages,
                "total_frames": self.total_frames,
                "total_embedded_media": self.total_embedded_media,
            },
            "media_by_type": dict(self.media_by_type),
            "unique_fonts": list(self.unique_fonts),
            "missing_font_fallbacks": [f.to_dict() for f in self.missing_font_fallbacks],
            "status_counts": dict(self.status_counts),
            "files": [f.to_dict() for f in self.files],
        }


def _scan_embedded_media(data: bytes) -> list[EmbeddedMediaItem]:
    """Detect embedded image/media binary signatures in a .pub payload."""
    found: list[EmbeddedMediaItem] = []
    seen_offsets: set[int] = set()

    for media_type, sig in _MEDIA_SIGNATURES:
        start = 0
        while True:
            idx = data.find(sig, start)
            if idx == -1:
                break
            if idx not in seen_offsets:
                seen_offsets.add(idx)
                est_bytes = _estimate_media_size(data, media_type, idx)
                found.append(EmbeddedMediaItem(media_type=media_type, offset=idx, estimated_bytes=est_bytes))
            start = idx + len(sig)

    # EMF signature: record type 0x00000001 followed by ' EMF' at +40
    pos = 0
    while True:
        idx = data.find(b" EMF", pos)
        if idx == -1:
            break
        if idx >= 40 and data[idx - 40 : idx - 36] == b"\x01\x00\x00\x00":
            base_off = idx - 40
            if base_off not in seen_offsets:
                seen_offsets.add(base_off)
                found.append(EmbeddedMediaItem(media_type="EMF", offset=base_off, estimated_bytes=0))
        pos = idx + 4

    found.sort(key=lambda m: m.offset)
    return found


def _estimate_media_size(data: bytes, media_type: str, offset: int) -> int:
    if media_type == "PNG":
        iend = data.find(b"IEND\xaeB`\x82", offset)
        if iend != -1:
            return (iend + 8) - offset
    elif media_type == "JPEG":
        eoi = data.find(b"\xff\xd9", offset + 3)
        if eoi != -1:
            return (eoi + 2) - offset
    elif media_type == "GIF":
        end = data.find(b"\x00;", offset + 6)
        if end != -1:
            return (end + 2) - offset
    return 0


def _extract_searchable_text(data: bytes) -> str:
    """Extract ASCII and UTF-16LE readable strings from OLE2/Publisher binary payload."""
    ascii_runs = re.findall(rb"[\x20-\x7e]{3,}", data)
    utf16_runs = re.findall(rb"(?:[\x20-\x7e]\x00){3,}", data)
    parts = [r.decode("ascii", errors="ignore") for r in ascii_runs]
    for r in utf16_runs:
        parts.append(r.decode("utf-16-le", errors="ignore"))
    return "\n".join(parts)


def _detect_fonts(searchable_text: str) -> list[str]:
    lowered = searchable_text.lower()
    detected: list[str] = []

    # First check explicit FONT:<name> markers if present
    for match in re.finditer(r"\bFONT\s*:\s*([A-Za-z0-9 _-]{2,48})", searchable_text, re.IGNORECASE):
        name = match.group(1).strip()
        if name and name not in detected:
            detected.append(name)

    for font_name in KNOWN_PUBLISHER_FONTS:
        pattern = r"(?<![A-Za-z0-9])" + re.escape(font_name.lower()) + r"(?![A-Za-z0-9])"
        if re.search(pattern, lowered):
            if not any(existing.lower() == font_name.lower() for existing in detected):
                detected.append(font_name)

    return detected


def _estimate_pages_and_frames(data: bytes, searchable_text: str) -> tuple[int, int]:
    """Estimate page and frame counts from OLE2 SummaryInformation / Publisher markers."""
    page_count = 0
    frame_count = 0

    # Check explicit PageCount / PAGES= markers (used in synthetic or annotated streams)
    m_pages = re.search(r"\bPAGES?\s*[:=]\s*(\d{1,5})\b", searchable_text, re.IGNORECASE)
    if m_pages:
        page_count = max(1, int(m_pages.group(1)))

    m_frames = re.search(r"\bFRAMES?\s*[:=]\s*(\d{1,6})\b", searchable_text, re.IGNORECASE)
    if m_frames:
        frame_count = max(1, int(m_frames.group(1)))

    # Try scanning OLE2 directory entry names if this is a full structured CFBF file
    if len(data) >= 512 and data[:8] == OLE2_MAGIC:
        sector_shift = struct.unpack_from("<H", data, 30)[0]
        sector_size = 1 << sector_shift if 7 <= sector_shift <= 12 else 512
        first_dir_sector = struct.unpack_from("<I", data, 48)[0]
        dir_offset = (first_dir_sector + 1) * sector_size
        if 0 < dir_offset < len(data):
            names: list[str] = []
            for entry_off in range(dir_offset, min(len(data), dir_offset + sector_size * 4), 128):
                if entry_off + 128 > len(data):
                    break
                name_len = struct.unpack_from("<H", data, entry_off + 64)[0]
                if 2 <= name_len <= 64:
                    raw_name = data[entry_off : entry_off + name_len - 2]
                    try:
                        names.append(raw_name.decode("utf-16-le", errors="ignore"))
                    except Exception:
                        pass
            if frame_count == 0:
                story_streams = sum(
                    1
                    for n in names
                    if any(tok in n.lower() for tok in ("quill", "contents", "escher", "text", "story", "frame"))
                )
                if story_streams > 0:
                    frame_count = story_streams

    if page_count == 0:
        page_hits = len(re.findall(r"\b(?:MSPubPage|Page\s+\d+)\b", searchable_text, re.IGNORECASE))
        page_count = max(1, page_hits)

    if frame_count == 0:
        frame_hits = len(re.findall(r"\b(?:TextFrame|ShapeFrame|Escher|Quill|CONTENTS)\b", searchable_text, re.IGNORECASE))
        frame_count = max(1, frame_hits)

    return page_count, frame_count


def _resolve_missing_font_fallbacks(
    fonts: Iterable[str],
    installed_fonts: set[str] | frozenset[str],
) -> list[MissingFontFallback]:
    installed_lower = {f.lower() for f in installed_fonts}
    missing: list[MissingFontFallback] = []
    for font in fonts:
        if font.lower() in installed_lower:
            continue
        fallback, reason = FONT_FALLBACK_MAP.get(
            font,
            ("Liberation Sans", "Font not present in baseline cross-platform LibreOffice set"),
        )
        missing.append(MissingFontFallback(font=font, fallback=fallback, reason=reason, files_affected=1))
    return missing


def inspect_pub_file(
    path: Path,
    *,
    relative_path: str | None = None,
    installed_fonts: Iterable[str] | None = None,
    check_ole2_header: bool = True,
) -> PubFileAudit:
    """Inspect a single .pub file in memory for pages, frames, media, and font fallbacks."""
    rel = relative_path or path.name
    valid, size_bytes, invalid_reason = validate_pub_file(path, check_ole2_header=check_ole2_header)
    if not valid:
        return PubFileAudit(
            source_relative_path=rel,
            file_bytes=size_bytes,
            valid_ole2=False,
            page_count=0,
            frame_count=0,
            embedded_media=(),
            fonts_detected=(),
            missing_font_fallbacks=(),
            notes=invalid_reason,
        )

    data = path.read_bytes()
    searchable = _extract_searchable_text(data)
    pages, frames = _estimate_pages_and_frames(data, searchable)
    media = tuple(_scan_embedded_media(data))
    fonts = tuple(_detect_fonts(searchable))
    avail = frozenset(installed_fonts) if installed_fonts is not None else DEFAULT_AVAILABLE_FONTS
    missing_fonts = tuple(_resolve_missing_font_fallbacks(fonts, avail))

    return PubFileAudit(
        source_relative_path=rel,
        file_bytes=size_bytes,
        valid_ole2=True,
        page_count=pages,
        frame_count=frames,
        embedded_media=media,
        fonts_detected=fonts,
        missing_font_fallbacks=missing_fonts,
    )


def _summarize_conversion_status(items: list[ConversionItemResult]) -> tuple[str, tuple[str, ...], str]:
    if not items:
        return "audited_only", (), ""
    formats = tuple(i.target_format for i in items)
    statuses = [i.status for i in items]
    notes = "; ".join(i.message for i in items if i.message)
    if all(s == "converted" for s in statuses):
        return "converted", formats, notes
    if any(s == "converted" for s in statuses):
        return "partial", formats, notes
    return statuses[0], formats, notes


def build_migration_audit(
    input_dir: str | Path,
    batch_result: BatchConversionResult | None = None,
    *,
    installed_fonts: Iterable[str] | None = None,
    check_ole2_header: bool = True,
) -> MigrationAuditSummary:
    """Build an executive EOL migration audit summary across a folder of .pub files."""
    src_root = Path(input_dir).resolve()
    if not src_root.is_dir():
        raise FileNotFoundError(f"Input directory does not exist: {input_dir}")

    exclude_dir = batch_result.output_dir.resolve() if batch_result is not None and batch_result.output_dir.resolve() != src_root else None
    pub_files = discover_pub_files(src_root, exclude_dir=exclude_dir)

    items_by_rel: dict[str, list[ConversionItemResult]] = {}
    if batch_result is not None:
        for item in batch_result.items:
            items_by_rel.setdefault(item.source_relative_path, []).append(item)

    audits: list[PubFileAudit] = []
    media_by_type: dict[str, int] = {}
    unique_fonts_seen: list[str] = []
    missing_agg: dict[str, MissingFontFallback] = {}
    status_counts: dict[str, int] = {}

    for pub_path in pub_files:
        rel = pub_path.relative_to(src_root).as_posix()
        base = inspect_pub_file(
            pub_path,
            relative_path=rel,
            installed_fonts=installed_fonts,
            check_ole2_header=check_ole2_header,
        )
        conv_items = items_by_rel.get(rel, [])
        conv_status, target_fmts, conv_notes = _summarize_conversion_status(conv_items)
        merged_notes = base.notes or conv_notes
        audit = PubFileAudit(
            source_relative_path=base.source_relative_path,
            file_bytes=base.file_bytes,
            valid_ole2=base.valid_ole2,
            page_count=base.page_count,
            frame_count=base.frame_count,
            embedded_media=base.embedded_media,
            fonts_detected=base.fonts_detected,
            missing_font_fallbacks=base.missing_font_fallbacks,
            conversion_status=conv_status,
            target_formats=target_fmts,
            notes=merged_notes,
        )
        audits.append(audit)

        status_counts[audit.conversion_status] = status_counts.get(audit.conversion_status, 0) + 1
        for m in audit.embedded_media:
            media_by_type[m.media_type] = media_by_type.get(m.media_type, 0) + 1
        for fnt in audit.fonts_detected:
            if fnt not in unique_fonts_seen:
                unique_fonts_seen.append(fnt)
        for mf in audit.missing_font_fallbacks:
            if mf.font in missing_agg:
                prev = missing_agg[mf.font]
                missing_agg[mf.font] = MissingFontFallback(
                    font=mf.font,
                    fallback=mf.fallback,
                    reason=mf.reason,
                    files_affected=prev.files_affected + 1,
                )
            else:
                missing_agg[mf.font] = mf

    return MigrationAuditSummary(
        title=REPORT_TITLE,
        generated_utc=_dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        input_dir=src_root,
        total_files=len(audits),
        valid_files=sum(1 for a in audits if a.valid_ole2),
        corrupt_files=sum(1 for a in audits if not a.valid_ole2),
        total_bytes=sum(a.file_bytes for a in audits),
        total_pages=sum(a.page_count for a in audits),
        total_frames=sum(a.frame_count for a in audits),
        total_embedded_media=sum(a.media_count for a in audits),
        media_by_type=dict(sorted(media_by_type.items())),
        unique_fonts=unique_fonts_seen,
        missing_font_fallbacks=sorted(missing_agg.values(), key=lambda x: (-x.files_affected, x.font)),
        status_counts=status_counts,
        files=audits,
    )


def _status_badge_class(status: str) -> str:
    if status == "converted":
        return "badge-ok"
    if status in {"partial", "dry_run", "audited_only", "skipped_exists", "skipped_trial_limit"}:
        return "badge-warn"
    return "badge-err"


def render_audit_html(summary: MigrationAuditSummary) -> str:
    """Render the executive 'Microsoft Publisher Oct 2026 EOL Migration Audit Report' HTML."""
    esc = html.escape

    media_rows = "".join(
        f"<tr><td><code>{esc(mtype)}</code></td><td class='num'>{count}</td></tr>"
        for mtype, count in summary.media_by_type.items()
    ) or "<tr><td colspan='2' class='muted'>No embedded raster/vector media signatures detected.</td></tr>"

    font_rows = "".join(
        "<tr>"
        f"<td><strong>{esc(mf.font)}</strong></td>"
        f"<td><code>{esc(mf.fallback)}</code></td>"
        f"<td class='num'>{mf.files_affected}</td>"
        f"<td>{esc(mf.reason)}</td>"
        "</tr>"
        for mf in summary.missing_font_fallbacks
    ) or "<tr><td colspan='4' class='muted'>All detected fonts match baseline cross-platform LibreOffice fonts.</td></tr>"

    file_rows = "".join(
        "<tr>"
        f"<td><code>{esc(f.source_relative_path)}</code></td>"
        f"<td class='num'>{f.file_bytes:,}</td>"
        f"<td class='num'>{f.page_count}</td>"
        f"<td class='num'>{f.frame_count}</td>"
        f"<td class='num'>{f.media_count}</td>"
        f"<td>{esc(', '.join(f.fonts_detected) if f.fonts_detected else '—')}</td>"
        f"<td>{esc(', '.join(fmt.upper() for fmt in f.target_formats) if f.target_formats else '—')}</td>"
        f"<td><span class='badge {_status_badge_class(f.conversion_status)}'>{esc(f.conversion_status)}</span></td>"
        "</tr>"
        for f in summary.files
    ) or "<tr><td colspan='8' class='muted'>No .pub files discovered.</td></tr>"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{esc(summary.title)}</title>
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
    padding: 22px 28px;
    border-bottom: 1px solid var(--steel);
  }}
  header h1 {{ margin: 0 0 6px; font-size: 21px; }}
  header p {{ margin: 0; color: var(--silver); font-size: 13px; }}
  .wrap {{ max-width: 1140px; margin: 0 auto; padding: 24px; }}
  .eol-banner {{
    background: var(--cypress);
    color: var(--white);
    border: 1px solid var(--steel);
    border-radius: 10px;
    padding: 14px 18px;
    margin-bottom: 18px;
    font-size: 13.5px;
  }}
  .kpis {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(175px, 1fr));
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
  .kpi-sub {{ font-size: 12px; color: var(--muted); margin-top: 2px; }}
  h2 {{ margin: 0 0 10px; font-size: 16px; color: var(--pine); }}
  .grid-2 {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
    gap: 18px;
  }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ padding: 9px 10px; border-bottom: 1px solid var(--silver); text-align: left; vertical-align: top; }}
  th {{ font-size: 11.5px; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); }}
  td.num, th.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .muted {{ color: var(--muted); }}
  .badge {{
    display: inline-block; padding: 2px 8px; border-radius: 999px;
    font-size: 11.5px; font-weight: 600;
  }}
  .badge-ok {{ background: #ECFDF5; color: #065F46; }}
  .badge-warn {{ background: #FFFBEB; color: #92400E; }}
  .badge-err {{ background: #FEF2F2; color: #991B1B; }}
  footer {{
    text-align: center; font-size: 12px; color: var(--muted); padding: 10px 24px 28px;
  }}
</style>
</head>
<body>
<header>
  <h1>{esc(summary.title)}</h1>
  <p>Generated {esc(summary.generated_utc)} &bull; VergeDocs Publisher Rescue &bull; 100% Offline Local Audit</p>
</header>
<main class="wrap">
  <div class="eol-banner">
    <strong>Microsoft Publisher End-of-Life (October 2026):</strong> Archive and migrate legacy <code>.pub</code> files to durable PDF, DOCX, and PPTX locally via LibreOffice without uploading confidential collateral to cloud converters.
  </div>

  <div class="kpis">
    <div class="card">
      <div class="kpi-label">Total .PUB Files</div>
      <div class="kpi-val">{summary.total_files}</div>
      <div class="kpi-sub">{summary.valid_files} valid OLE2 &bull; {summary.corrupt_files} corrupt/empty</div>
    </div>
    <div class="card">
      <div class="kpi-label">Pages / Frames</div>
      <div class="kpi-val">{summary.total_pages} / {summary.total_frames}</div>
      <div class="kpi-sub">Estimated document pages &amp; story frames</div>
    </div>
    <div class="card">
      <div class="kpi-label">Embedded Media</div>
      <div class="kpi-val">{summary.total_embedded_media}</div>
      <div class="kpi-sub">{len(summary.media_by_type)} asset format(s) detected</div>
    </div>
    <div class="card">
      <div class="kpi-label">Missing Font Fallbacks</div>
      <div class="kpi-val">{len(summary.missing_font_fallbacks)}</div>
      <div class="kpi-sub">{len(summary.unique_fonts)} total font(s) referenced</div>
    </div>
  </div>

  <div class="grid-2">
    <div class="card">
      <h2>Embedded Media Inventory</h2>
      <table>
        <thead><tr><th>Media Signature</th><th class="num">Assets</th></tr></thead>
        <tbody>{media_rows}</tbody>
      </table>
    </div>
    <div class="card">
      <h2>Missing Font Fallbacks</h2>
      <table>
        <thead><tr><th>Detected Font</th><th>Recommended Fallback</th><th class="num">Files</th><th>Guidance</th></tr></thead>
        <tbody>{font_rows}</tbody>
      </table>
    </div>
  </div>

  <div class="card">
    <h2>Per-File Migration &amp; Conversion Status</h2>
    <table>
      <thead>
        <tr>
          <th>Relative Path</th>
          <th class="num">Bytes</th>
          <th class="num">Pages</th>
          <th class="num">Frames</th>
          <th class="num">Media</th>
          <th>Fonts</th>
          <th>Targets</th>
          <th>Status</th>
        </tr>
      </thead>
      <tbody>{file_rows}</tbody>
    </table>
  </div>
</main>
<footer>&copy; 2026 VergeDocs &bull; https://vergedocs.com/tools/publisher-rescue/ &bull; support@vergedocs.com</footer>
</body>
</html>
"""


def write_audit_report(output_path: str | Path, summary: MigrationAuditSummary) -> Path:
    """Write the executive HTML migration audit report to disk."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_audit_html(summary), encoding="utf-8")
    return out
