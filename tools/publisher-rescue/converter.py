"""VergeDocs Publisher Rescue — Offline Recursive .pub Folder Converter.

Recursively discovers Microsoft Publisher (.pub) files, mirrors the source
subfolder tree in the output directory, skips 0-byte or corrupted files
gracefully, runs local LibreOffice (soffice --headless --convert-to) with an
isolated per-file user profile (-env:UserInstallation=...) and timeout safety,
and writes a structured conversion-report.csv audit log.

100% offline. Zero cloud uploads. Zero temporary profile leaks.

Copyright (c) 2026 VergeDocs — https://vergedocs.com/tools/publisher-rescue/
"""

from __future__ import annotations

import csv
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable, Protocol, Sequence
from xml.sax.saxutils import escape as xml_escape

from license_gate import (
    LICENSED_ALLOWED_FORMATS,
    TRIAL_MAX_FILES,
    LicenseClaims,
    LicenseGate,
    is_msix_packaged,
)

OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
SUPPORTED_FORMATS: tuple[str, ...] = LICENSED_ALLOWED_FORMATS
REPORT_FILENAME = "conversion-report.csv"
DEFAULT_TIMEOUT_SECONDS = 120

REPORT_COLUMNS: tuple[str, ...] = (
    "source_relative_path",
    "source_bytes",
    "target_format",
    "output_relative_path",
    "status",
    "duration_ms",
    "engine",
    "message",
)


@dataclass(frozen=True)
class EngineOutcome:
    """Result returned by a conversion engine for a single (file, format) conversion."""

    success: bool
    status: str  # "converted" | "failed" | "timeout"
    message: str = ""
    output_path: Path | None = None


class ConversionEngine(Protocol):
    """Protocol for pluggable local conversion engines (LibreOffice or test mocks)."""

    @property
    def name(self) -> str:
        ...

    def convert(
        self,
        source_path: Path,
        output_path: Path,
        target_format: str,
        *,
        timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    ) -> EngineOutcome:
        ...


@dataclass(frozen=True)
class ConversionItemResult:
    """Single row recorded in the batch result and conversion-report.csv."""

    source_relative_path: str
    source_bytes: int
    target_format: str
    output_relative_path: str
    status: str
    duration_ms: int
    engine: str
    message: str = ""

    def to_csv_row(self) -> dict[str, Any]:
        return {
            "source_relative_path": self.source_relative_path,
            "source_bytes": self.source_bytes,
            "target_format": self.target_format,
            "output_relative_path": self.output_relative_path,
            "status": self.status,
            "duration_ms": self.duration_ms,
            "engine": self.engine,
            "message": self.message,
        }


@dataclass
class BatchConversionResult:
    """Aggregated summary of a recursive folder conversion run."""

    input_dir: Path
    output_dir: Path
    formats: tuple[str, ...]
    claims: LicenseClaims
    dry_run: bool
    discovered_files: int
    report_path: Path | None
    items: list[ConversionItemResult] = field(default_factory=list)
    cancelled: bool = False

    @property
    def converted_count(self) -> int:
        return sum(1 for item in self.items if item.status == "converted")

    @property
    def dry_run_count(self) -> int:
        return sum(1 for item in self.items if item.status == "dry_run")

    @property
    def skipped_corrupt_count(self) -> int:
        return sum(1 for item in self.items if item.status == "skipped_corrupt")

    @property
    def skipped_trial_limit_count(self) -> int:
        return sum(1 for item in self.items if item.status == "skipped_trial_limit")

    @property
    def skipped_exists_count(self) -> int:
        return sum(1 for item in self.items if item.status == "skipped_exists")

    @property
    def failed_count(self) -> int:
        return sum(1 for item in self.items if item.status in {"failed", "timeout"})

    def to_summary_dict(self) -> dict[str, object]:
        return {
            "input_dir": str(self.input_dir),
            "output_dir": str(self.output_dir),
            "formats": list(self.formats),
            "license_mode": self.claims.mode,
            "license_tier": self.claims.tier,
            "dry_run": self.dry_run,
            "cancelled": self.cancelled,
            "discovered_files": self.discovered_files,
            "converted": self.converted_count,
            "dry_run_planned": self.dry_run_count,
            "skipped_corrupt": self.skipped_corrupt_count,
            "skipped_trial_limit": self.skipped_trial_limit_count,
            "skipped_exists": self.skipped_exists_count,
            "failed": self.failed_count,
            "report_path": str(self.report_path) if self.report_path else None,
        }


# Typing alias kept local so dataclass stays clean without circular imports
Any = object
ProgressCallback = Callable[[ConversionItemResult, int, int], None]


def find_soffice_executable(explicit_path: str | Path | None = None) -> Path | None:
    """Locate the local LibreOffice soffice executable across Windows, macOS, and Linux."""
    candidates: list[Path] = []
    if explicit_path:
        candidates.append(Path(explicit_path))
    env_path = os.environ.get("VERGEDOCS_SOFFICE_PATH")
    if env_path and env_path.strip():
        candidates.append(Path(env_path.strip()))

    which_soffice = shutil.which("soffice")
    if which_soffice:
        candidates.append(Path(which_soffice))

    which_libreoffice = shutil.which("libreoffice")
    if which_libreoffice:
        candidates.append(Path(which_libreoffice))

    if sys.platform == "win32":
        program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
        program_files_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        candidates.extend(
            [
                Path(program_files) / "LibreOffice" / "program" / "soffice.com",
                Path(program_files_x86) / "LibreOffice" / "program" / "soffice.com",
                Path(program_files) / "LibreOffice" / "program" / "soffice.exe",
                Path(program_files_x86) / "LibreOffice" / "program" / "soffice.exe",
            ]
        )
    elif sys.platform == "darwin":
        candidates.append(Path("/Applications/LibreOffice.app/Contents/MacOS/soffice"))
    else:
        candidates.extend(
            [
                Path("/usr/bin/soffice"),
                Path("/usr/local/bin/soffice"),
                Path("/snap/bin/libreoffice"),
            ]
        )

    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def find_libreoffice(explicit_path: str | Path | None = None) -> Path | None:
    """Alias for find_soffice_executable used by LibreOfficeEngine and tests."""
    return find_soffice_executable(explicit_path)


def _resolve_temp_parent(explicit_temp_root: Path | None) -> str | None:
    """Resolve a user-accessible temp parent directory (MSIX VFS safe)."""
    if explicit_temp_root is not None:
        explicit_temp_root.mkdir(parents=True, exist_ok=True)
        return str(explicit_temp_root)
    if sys.platform == "win32" and is_msix_packaged():
        base = Path(os.environ.get("TEMP") or (Path.home() / "AppData" / "Local" / "Temp"))
        target = base / "VergeDocs-PubRescue"
        target.mkdir(parents=True, exist_ok=True)
        return str(target)
    return None


# ---------------------------------------------------------------------------
# Pure-Python Offline .PUB (OLE2 CFBF) Extractor & PDF / DOCX / PPTX Fallback
# ---------------------------------------------------------------------------

_OLE2_FREESECT = 0xFFFFFFFF
_OLE2_ENDOFCHAIN = 0xFFFFFFFE
_OLE2_FATSECT = 0xFFFFFFFD
_OLE2_DIFSECT = 0xFFFFFFFC
_OLE2_NOSTREAM = 0xFFFFFFFF
_OLE2_MAX_STREAM_BYTES = 128 * 1024 * 1024
_EXTRACTION_MAX_PARAGRAPHS = 2000
_TEXT_SCAN_CHUNK_BYTES = 4 * 1024 * 1024

_XML_ILLEGAL_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffe\uffff]")

# UTF-16LE runs supporting ASCII, Latin-1 Supplement, Latin Extended-A, smart quotes,
# dashes, bullets, ellipsis, currency symbols, and trademark symbol.
_UTF16LE_BMP_RUN_RE = re.compile(
    rb"(?:"
    rb"[\x20-\x7e\r\n\t\xa0-\xff]\x00|"
    rb"[\x00-\x7f]\x01|"
    rb"[\x10-\x27\x30-\x3e\xa0-\xcf]\x20|"
    rb"\x22\x21"
    rb"){4,}"
)

_PUBLISHER_NOISE_EXACT: frozenset[str] = frozenset(
    {
        "root entry",
        "quill",
        "quillsub",
        "contents",
        "compobj",
        "summaryinformation",
        "documentsummaryinformation",
        "escher",
        "escherdelaystm",
        "msodrawing",
        "objects",
        "envelope",
        "internal",
        "publisher",
        "mspublisher",
        "microsoft publisher",
        "pub.document",
        "publisher.document",
        "winspool",
        "microsoft print to pdf",
        "microsoft xps document writer",
        "hp universal printing",
        "times new roman",
        "arial",
        "arial narrow",
        "arial black",
        "calibri",
        "calibri light",
        "cambria",
        "cambria math",
        "segoe ui",
        "tahoma",
        "verdana",
        "georgia",
        "comic sans ms",
        "courier new",
        "trebuchet ms",
        "symbol",
        "wingdings",
        "wingdings 2",
        "wingdings 3",
        "webdings",
        "garamond",
        "century gothic",
        "book antiqua",
        "palatino linotype",
        "lucida sans",
        "lucida console",
        "impact",
        "franklin gothic medium",
        "constantia",
        "consolas",
        "corbel",
        "candara",
    }
)

_PUBLISHER_NOISE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^(?:ne\d{2}|lpt\d|com\d|file):$", re.IGNORECASE),
    re.compile(r"^(?:escher|msodrawing|quill)[a-z0-9_]*$", re.IGNORECASE),
    re.compile(r"^\\\\[^\\]+\\[^\\]+$"),  # UNC printer share paths
    re.compile(r"^(?:pcl\s*6|postscript|winspool)\b", re.IGNORECASE),
)

_PDF_PUNCT_TRANSLATION = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201a": "'",
        "\u201b": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u201e": '"',
        "\u201f": '"',
        "\u2013": "-",
        "\u2014": "--",
        "\u2015": "--",
        "\u2212": "-",
        "\u2022": "*",
        "\u2023": "*",
        "\u25e6": "*",
        "\u25aa": "*",
        "\u2026": "...",
        "\u00a0": " ",
        "\u2122": "(TM)",
        "\u20ac": "EUR",
    }
)


def _xml_clean(text: str) -> str:
    """Strip all XML 1.0 illegal control characters and non-characters."""
    if not text:
        return ""
    cleaned = _XML_ILLEGAL_CTRL_RE.sub("", text)
    # Strip any lone UTF-16 surrogates just in case
    return "".join(ch for ch in cleaned if not (0xD800 <= ord(ch) <= 0xDFFF))


def _xml_safe_escape(text: str) -> str:
    return xml_escape(_xml_clean(text))


def _normalize_for_pdf_latin1(text: str) -> str:
    """Normalize smart punctuation cleanly before Latin-1 PDF encoding."""
    cleaned = _xml_clean(text).translate(_PDF_PUNCT_TRANSLATION)
    return cleaned.encode("latin-1", errors="replace").decode("latin-1")


def _is_publisher_noise(line: str) -> bool:
    low = line.strip().lower()
    if not low or low in _PUBLISHER_NOISE_EXACT:
        return True
    return any(rx.match(low) for rx in _PUBLISHER_NOISE_PATTERNS)


_PURE_MEDIA_SIGS: tuple[tuple[str, bytes], ...] = (
    ("PNG", b"\x89PNG\r\n\x1a\n"),
    ("JPEG", b"\xff\xd8\xff"),
    ("GIF", b"GIF87a"),
    ("GIF", b"GIF89a"),
)


@dataclass(frozen=True)
class PubExtractedDocument:
    """Structured text and media summary extracted offline from a .pub OLE2 file."""

    title: str
    source_name: str
    file_bytes: int
    stream_names: tuple[str, ...]
    paragraphs: tuple[str, ...]
    media_counts: dict[str, int]
    estimated_pages: int


def _parse_ole2_cfbf_streams(data: bytes) -> dict[str, bytes]:
    """Parse OLE2 Compound File Binary Format (CFBF) streams keyed by full storage path."""
    if len(data) < 512 or data[:8] != OLE2_MAGIC:
        return {}
    try:
        sector_shift = struct.unpack_from("<H", data, 30)[0]
        mini_sector_shift = struct.unpack_from("<H", data, 32)[0]
        sector_size = 1 << sector_shift
        mini_sector_size = 1 << mini_sector_shift
        if sector_size not in (512, 4096) or mini_sector_size not in (64, 128):
            return {}
        first_dir_sector = struct.unpack_from("<I", data, 48)[0]
        mini_cutoff = struct.unpack_from("<I", data, 56)[0]
        first_mini_fat_sector = struct.unpack_from("<I", data, 60)[0]
        first_difat_sector = struct.unpack_from("<I", data, 68)[0]
        num_difat_sectors = struct.unpack_from("<I", data, 72)[0]

        def _read_sector(sec_id: int) -> bytes:
            offset = (sec_id + 1) * sector_size
            if offset < 0 or offset + sector_size > len(data):
                return b""
            return data[offset : offset + sector_size]

        # Build DIFAT -> FAT sector list
        fat_sectors: list[int] = [
            s for s in struct.unpack_from("<109I", data, 76) if s < _OLE2_DIFSECT
        ]
        difat_sec = first_difat_sector
        difat_seen: set[int] = set()
        entries_per_sector = sector_size // 4
        while (
            difat_sec < _OLE2_DIFSECT
            and len(difat_seen) < max(num_difat_sectors, 16)
            and difat_sec not in difat_seen
        ):
            difat_seen.add(difat_sec)
            sec_bytes = _read_sector(difat_sec)
            if len(sec_bytes) < sector_size:
                break
            ints = struct.unpack(f"<{entries_per_sector}I", sec_bytes)
            for s in ints[:-1]:
                if s < _OLE2_DIFSECT:
                    fat_sectors.append(s)
            difat_sec = ints[-1]

        fat: list[int] = []
        for fs in fat_sectors:
            sec_bytes = _read_sector(fs)
            if len(sec_bytes) < sector_size:
                continue
            fat.extend(struct.unpack(f"<{entries_per_sector}I", sec_bytes))
        if not fat:
            return {}

        def _read_chain(start_sec: int, max_len: int | None = None) -> bytes:
            chunks: list[bytes] = []
            cur = start_sec
            visited: set[int] = set()
            total = 0
            while cur < len(fat) and cur < _OLE2_DIFSECT and cur not in visited:
                visited.add(cur)
                chunk = _read_sector(cur)
                if not chunk:
                    break
                chunks.append(chunk)
                total += len(chunk)
                if max_len is not None and total >= max_len:
                    break
                cur = fat[cur]
            raw = b"".join(chunks)
            return raw[:max_len] if max_len is not None else raw

        dir_bytes = _read_chain(first_dir_sector)
        if not dir_bytes:
            return {}

        # Read MiniFAT & Root mini-stream container if present
        mini_fat_bytes = _read_chain(first_mini_fat_sector) if first_mini_fat_sector < _OLE2_DIFSECT else b""
        mini_fat = (
            list(struct.unpack(f"<{len(mini_fat_bytes) // 4}I", mini_fat_bytes[: (len(mini_fat_bytes) // 4) * 4]))
            if len(mini_fat_bytes) >= 4
            else []
        )

        # Parse all 128-byte directory entries with red-black sibling/child pointers
        raw_dir_entries: dict[int, tuple[str, int, int, int, int, int, int]] = {}
        root_sid: int | None = None
        root_mini_stream = b""
        num_entries = len(dir_bytes) // 128
        for sid in range(num_entries):
            off = sid * 128
            entry = dir_bytes[off : off + 128]
            name_len = struct.unpack_from("<H", entry, 64)[0]
            obj_type = entry[66]
            left_sid = struct.unpack_from("<I", entry, 68)[0]
            right_sid = struct.unpack_from("<I", entry, 72)[0]
            child_sid = struct.unpack_from("<I", entry, 76)[0]
            start_sec = struct.unpack_from("<I", entry, 116)[0]
            stream_size = struct.unpack_from("<Q", entry, 120)[0]
            if sector_size == 512:
                stream_size &= 0xFFFFFFFF
            if obj_type == 0 or name_len < 2 or name_len > 64:
                continue
            name = entry[: name_len - 2].decode("utf-16-le", errors="ignore").strip("\x00")
            raw_dir_entries[sid] = (name, obj_type, left_sid, right_sid, child_sid, start_sec, int(stream_size))
            if obj_type == 5:  # Root Entry
                root_sid = sid
                root_mini_stream = _read_chain(start_sec, int(stream_size))

        def _read_mini_chain(start_sec: int, size: int) -> bytes:
            if not root_mini_stream or not mini_fat:
                return b""
            chunks: list[bytes] = []
            cur = start_sec
            visited: set[int] = set()
            total = 0
            while cur < len(mini_fat) and cur < _OLE2_DIFSECT and cur not in visited and total < size:
                visited.add(cur)
                off = cur * mini_sector_size
                if off + mini_sector_size > len(root_mini_stream):
                    break
                chunks.append(root_mini_stream[off : off + mini_sector_size])
                total += mini_sector_size
                cur = mini_fat[cur]
            return b"".join(chunks)[:size]

        # Traverse directory tree from Root Entry to resolve full storage paths (e.g. Quill/QuillSub/CONTENTS)
        resolved_streams: list[tuple[str, int, int]] = []
        visited_sids: set[int] = set()

        def _walk_tree(start_sid: int, prefix: str) -> None:
            stack: list[tuple[int, str]] = [(start_sid, prefix)]
            while stack:
                sid, cur_prefix = stack.pop()
                if sid == _OLE2_NOSTREAM or sid in visited_sids or sid not in raw_dir_entries:
                    continue
                visited_sids.add(sid)
                name, obj_type, left_sid, right_sid, child_sid, start_sec, stream_size = raw_dir_entries[sid]
                if right_sid != _OLE2_NOSTREAM and right_sid not in visited_sids:
                    stack.append((right_sid, cur_prefix))
                if left_sid != _OLE2_NOSTREAM and left_sid not in visited_sids:
                    stack.append((left_sid, cur_prefix))
                full_path = f"{cur_prefix}/{name}" if cur_prefix else name
                if obj_type == 1:  # Storage
                    if child_sid != _OLE2_NOSTREAM and child_sid not in visited_sids:
                        stack.append((child_sid, full_path))
                elif obj_type == 2 and name:  # Stream
                    resolved_streams.append((full_path, start_sec, stream_size))

        if root_sid is not None:
            visited_sids.add(root_sid)
            _, _, _, _, root_child, _, _ = raw_dir_entries[root_sid]
            if root_child != _OLE2_NOSTREAM:
                _walk_tree(root_child, "")

        # Include any unlinked stream entries from minimal/synthetic CFBF fixtures
        for sid, (name, obj_type, _, _, _, start_sec, stream_size) in raw_dir_entries.items():
            if sid not in visited_sids and obj_type == 2 and name:
                resolved_streams.append((name, start_sec, stream_size))

        streams: dict[str, bytes] = {}
        for full_path, start_sec, stream_size in resolved_streams:
            if stream_size <= 0:
                continue
            read_size = min(stream_size, _OLE2_MAX_STREAM_BYTES)
            if stream_size < mini_cutoff and root_mini_stream and mini_fat:
                content = _read_mini_chain(start_sec, read_size)
            else:
                content = _read_chain(start_sec, read_size)
            if not content:
                continue
            key = full_path
            if key in streams:
                suffix = 2
                while f"{full_path}#{suffix}" in streams:
                    suffix += 1
                key = f"{full_path}#{suffix}"
            streams[key] = content
        return streams
    except Exception:
        return {}


def _extract_clean_paragraphs(blobs: Sequence[bytes], *, max_paragraphs: int = _EXTRACTION_MAX_PARAGRAPHS) -> list[str]:
    """Extract clean readable UTF-16LE (Unicode BMP) and ASCII text paragraphs from .pub streams."""
    deduped: list[str] = []
    seen: set[str] = set()

    def _add_candidate(raw_piece: str) -> None:
        if len(deduped) >= max_paragraphs:
            return
        cleaned = re.sub(r"\s+", " ", _xml_clean(raw_piece)).strip()
        if len(cleaned) < 4 or _is_publisher_noise(cleaned):
            return
        key = cleaned.lower()
        if key not in seen:
            seen.add(key)
            deduped.append(cleaned)

    for blob in blobs:
        if len(deduped) >= max_paragraphs:
            break
        # Stream-scan large blobs in bounded chunks with slight overlap so runs don't split
        blob_len = len(blob)
        step = _TEXT_SCAN_CHUNK_BYTES
        overlap = 512
        offset = 0
        while offset < blob_len and len(deduped) < max_paragraphs:
            end = min(blob_len, offset + step + overlap)
            chunk = blob[offset:end]

            # Prefer UTF-16LE runs (Microsoft Publisher Quill text streams store story text in UTF-16LE)
            for match in _UTF16LE_BMP_RUN_RE.finditer(chunk):
                decoded = match.group(0).decode("utf-16-le", errors="ignore")
                for piece in re.split(r"[\r\n\x0b\x0c]+", decoded):
                    _add_candidate(piece)
                if len(deduped) >= max_paragraphs:
                    break

            if len(deduped) >= max_paragraphs:
                break

            # Supplement with readable ASCII runs
            for match in re.finditer(rb"[\x20-\x7e]{6,}", chunk):
                decoded = match.group(0).decode("ascii", errors="ignore")
                cleaned = re.sub(r"\s+", " ", _xml_clean(decoded)).strip()
                if len(cleaned) < 6 or _is_publisher_noise(cleaned):
                    continue
                alnum = sum(1 for ch in cleaned if ch.isalnum() or ch == " ")
                if alnum / max(1, len(cleaned)) < 0.55:
                    continue
                _add_candidate(cleaned)
                if len(deduped) >= max_paragraphs:
                    break

            if end >= blob_len:
                break
            offset += step

    return deduped[:max_paragraphs]


def extract_pub_document(source_path: Path) -> PubExtractedDocument:
    """Parse a .pub OLE2 container natively in Python for offline fallback conversion."""
    data = source_path.read_bytes()
    streams = _parse_ole2_cfbf_streams(data)

    # Prioritize Quill / Contents text streams, then remaining streams, plus full payload fallback
    ordered_blobs: list[bytes] = []
    seen_blob_ids: set[int] = set()
    for name, content in streams.items():
        if any(tok in name.lower() for tok in ("quill", "text", "content", "summary")):
            ordered_blobs.append(content)
            seen_blob_ids.add(id(content))
    for name, content in streams.items():
        if id(content) not in seen_blob_ids:
            ordered_blobs.append(content)
            seen_blob_ids.add(id(content))
    if not ordered_blobs:
        ordered_blobs.append(data)

    paragraphs = _extract_clean_paragraphs(ordered_blobs)
    if not paragraphs:
        paragraphs = _extract_clean_paragraphs([data])

    media_counts: dict[str, int] = {}
    for mtype, sig in _PURE_MEDIA_SIGS:
        count = 0
        pos = 0
        while True:
            idx = data.find(sig, pos)
            if idx == -1:
                break
            count += 1
            pos = idx + len(sig)
        if count:
            media_counts[mtype] = media_counts.get(mtype, 0) + count

    m_pages = re.search(rb"PAGES?\s*[:=]\s*(\d{1,4})", data, re.IGNORECASE)
    estimated_pages = max(1, int(m_pages.group(1))) if m_pages else max(1, (len(paragraphs) + 18) // 19)

    title = source_path.stem.replace("_", " ").replace("-", " ").strip() or source_path.name
    if not paragraphs:
        paragraphs = [
            f"Document '{source_path.name}' was extracted offline from its Microsoft Publisher OLE2 container.",
            "No plain-text story blocks were exposed in raw streams; install LibreOffice locally for full vector/DTP layout rendering.",
        ]

    return PubExtractedDocument(
        title=title,
        source_name=source_path.name,
        file_bytes=len(data),
        stream_names=tuple(sorted(streams.keys())),
        paragraphs=tuple(paragraphs),
        media_counts=media_counts,
        estimated_pages=estimated_pages,
    )


def _pdf_escape(text: str) -> str:
    latin1_safe = _normalize_for_pdf_latin1(text)
    return latin1_safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _write_valid_pdf(doc: PubExtractedDocument, output_path: Path) -> None:
    """Write a real, standards-compliant pure-Python PDF 1.4 document with valid xref table."""
    lines_for_pages: list[tuple[str, str, int]] = [
        ("F2", doc.title, 16),
        (
            "F1",
            f"Source: {doc.source_name} | Size: {doc.file_bytes:,} bytes | Extracted offline by VergeDocs Publisher Rescue",
            9,
        ),
    ]
    if doc.media_counts:
        media_str = ", ".join(f"{k}: {v}" for k, v in sorted(doc.media_counts.items()))
        lines_for_pages.append(("F1", f"Embedded media detected: {media_str}", 9))
    lines_for_pages.append(("F1", "-" * 86, 9))

    for para in doc.paragraphs:
        norm_para = _normalize_for_pdf_latin1(para)
        wrapped = textwrap.wrap(norm_para, width=84) or [norm_para[:84]]
        for wline in wrapped:
            lines_for_pages.append(("F1", wline, 11))
        lines_for_pages.append(("F1", "", 6))

    # Paginate across US Letter (612 x 792 pt)
    pages_ops: list[bytes] = []
    cur_ops: list[str] = []
    y = 740
    for font_key, text_line, size in lines_for_pages:
        step = size + 5
        if y - step < 56 and cur_ops:
            pages_ops.append("\n".join(cur_ops).encode("latin-1"))
            cur_ops = []
            y = 740
        if text_line:
            cur_ops.append(f"BT /{font_key} {size} Tf 54 {y} Td ({_pdf_escape(text_line)}) Tj ET")
        y -= step
    if cur_ops or not pages_ops:
        pages_ops.append("\n".join(cur_ops).encode("latin-1"))

    # Object numbering:
    # 1: Catalog, 2: Pages, 3: Helvetica, 4: Helvetica-Bold,
    # then pairs of (Content stream, Page dict) starting at 5.
    objects: dict[int, bytes] = {}
    objects[3] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    objects[4] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>"

    page_obj_ids: list[int] = []
    next_id = 5
    for stream_bytes in pages_ops:
        content_id = next_id
        page_id = next_id + 1
        next_id += 2
        objects[content_id] = (
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream"
        )
        objects[page_id] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {content_id} 0 R >>"
        ).encode("ascii")
        page_obj_ids.append(page_id)

    kids_str = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
    objects[2] = f"<< /Type /Pages /Kids [{kids_str}] /Count {len(page_obj_ids)} >>".encode("ascii")
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"

    max_id = max(objects.keys())
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: dict[int, int] = {}
    for obj_id in range(1, max_id + 1):
        offsets[obj_id] = len(out)
        out.extend(f"{obj_id} 0 obj\n".encode("ascii"))
        out.extend(objects[obj_id])
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {max_id + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for obj_id in range(1, max_id + 1):
        out.extend(f"{offsets[obj_id]:010d} 00000 n \n".encode("ascii"))

    out.extend(
        (
            f"trailer\n<< /Size {max_id + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(bytes(out))


def _write_valid_docx(doc: PubExtractedDocument, output_path: Path) -> None:
    """Write a real, valid OOXML .docx archive containing the extracted .pub paragraphs."""
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/>'
        "</Relationships>"
    )
    doc_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"/>'
    )

    para_xml_parts: list[str] = [
        f'<w:p><w:r><w:rPr><w:b/><w:sz w:val="32"/></w:rPr><w:t xml:space="preserve">{_xml_safe_escape(doc.title)}</w:t></w:r></w:p>',
        f'<w:p><w:r><w:rPr><w:i/><w:sz w:val="18"/></w:rPr>'
        f'<w:t xml:space="preserve">{_xml_safe_escape(f"Source: {doc.source_name} ({doc.file_bytes:,} bytes) — Extracted offline by VergeDocs Publisher Rescue")}</w:t></w:r></w:p>',
    ]
    if doc.media_counts:
        media_summary = ", ".join(f"{k}: {v}" for k, v in sorted(doc.media_counts.items()))
        para_xml_parts.append(
            f'<w:p><w:r><w:t xml:space="preserve">{_xml_safe_escape(f"Embedded media assets detected: {media_summary}")}</w:t></w:r></w:p>'
        )
    for para in doc.paragraphs:
        para_xml_parts.append(
            f'<w:p><w:r><w:t xml:space="preserve">{_xml_safe_escape(para)}</w:t></w:r></w:p>'
        )

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>"
        + "".join(para_xml_parts)
        + '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/></w:sectPr>'
        "</w:body></w:document>"
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types.encode("utf-8"))
        zf.writestr("_rels/.rels", root_rels.encode("utf-8"))
        zf.writestr("word/_rels/document.xml.rels", doc_rels.encode("utf-8"))
        zf.writestr("word/document.xml", document_xml.encode("utf-8"))


def _write_valid_pptx(doc: PubExtractedDocument, output_path: Path) -> None:
    """Write a real, PowerPoint-valid ECMA-376 OOXML .pptx presentation archive."""
    slides_content: list[list[str]] = []
    chunk_size = 6
    for i in range(0, len(doc.paragraphs), chunk_size):
        slides_content.append(list(doc.paragraphs[i : i + chunk_size]))
    if not slides_content:
        slides_content.append([f"Extracted from {doc.source_name}"])

    slide_overrides = "".join(
        f'<Override PartName="/ppt/slides/slide{idx}.xml" '
        f'ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
        for idx in range(1, len(slides_content) + 1)
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/ppt/presentation.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
        '<Override PartName="/ppt/slideMasters/slideMaster1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>'
        '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>'
        '<Override PartName="/ppt/theme/theme1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>'
        f"{slide_overrides}"
        "</Types>"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="ppt/presentation.xml"/>'
        "</Relationships>"
    )
    pres_rels_items = (
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" '
        'Target="slideMasters/slideMaster1.xml"/>'
        + "".join(
            f'<Relationship Id="rId{idx + 1}" '
            f'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" '
            f'Target="slides/slide{idx}.xml"/>'
            for idx in range(1, len(slides_content) + 1)
        )
    )
    pres_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f"{pres_rels_items}"
        "</Relationships>"
    )
    sld_id_list = "".join(
        f'<p:sldId id="{255 + idx}" r:id="rId{idx + 1}"/>'
        for idx in range(1, len(slides_content) + 1)
    )
    presentation_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:presentation xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
        '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        f"<p:sldIdLst>{sld_id_list}</p:sldIdLst>"
        '<p:sldSz cx="12192000" cy="6858000" type="screen16x9"/>'
        '<p:notesSz cx="6858000" cy="9144000"/>'
        "</p:presentation>"
    )

    slide_master_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:sldMaster xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
        "<p:cSld>"
        '<p:bg><p:bgPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'
        "<p:spTree>"
        '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        "<p:grpSpPr/>"
        "</p:spTree></p:cSld>"
        '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" '
        'accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
        '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>'
        "</p:sldMaster>"
    )
    slide_master_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" '
        'Target="../slideLayouts/slideLayout1.xml"/>'
        '<Relationship Id="rId2" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" '
        'Target="../theme/theme1.xml"/>'
        "</Relationships>"
    )

    slide_layout_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:sldLayout xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" type="blank" preserve="1">'
        '<p:cSld name="Blank"><p:spTree>'
        '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        "<p:grpSpPr/>"
        "</p:spTree></p:cSld>"
        "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>"
        "</p:sldLayout>"
    )
    slide_layout_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" '
        'Target="../slideMasters/slideMaster1.xml"/>'
        "</Relationships>"
    )

    theme_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="VergeDocs Theme">'
        "<a:themeElements>"
        '<a:clrScheme name="VergeDocs">'
        '<a:dk1><a:srgbClr val="081B14"/></a:dk1>'
        '<a:lt1><a:srgbClr val="FFFFFF"/></a:lt1>'
        '<a:dk2><a:srgbClr val="103226"/></a:dk2>'
        '<a:lt2><a:srgbClr val="F6F8F7"/></a:lt2>'
        '<a:accent1><a:srgbClr val="2E5A44"/></a:accent1>'
        '<a:accent2><a:srgbClr val="34D399"/></a:accent2>'
        '<a:accent3><a:srgbClr val="465750"/></a:accent3>'
        '<a:accent4><a:srgbClr val="667871"/></a:accent4>'
        '<a:accent5><a:srgbClr val="059669"/></a:accent5>'
        '<a:accent6><a:srgbClr val="D4DCE0"/></a:accent6>'
        '<a:hlink><a:srgbClr val="2E5A44"/></a:hlink>'
        '<a:folHlink><a:srgbClr val="103226"/></a:folHlink>'
        "</a:clrScheme>"
        '<a:fontScheme name="VergeDocs">'
        '<a:majorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:majorFont>'
        '<a:minorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont>'
        "</a:fontScheme>"
        '<a:fmtScheme name="VergeDocs">'
        '<a:fillStyleLst>'
        '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
        '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
        '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
        "</a:fillStyleLst>"
        '<a:lnStyleLst>'
        '<a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
        '<a:ln w="19050"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
        '<a:ln w="28575"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
        "</a:lnStyleLst>"
        '<a:effectStyleLst>'
        "<a:effectStyle><a:effectLst/></a:effectStyle>"
        "<a:effectStyle><a:effectLst/></a:effectStyle>"
        "<a:effectStyle><a:effectLst/></a:effectStyle>"
        "</a:effectStyleLst>"
        '<a:bgFillStyleLst>'
        '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
        '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
        '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
        "</a:bgFillStyleLst>"
        "</a:fmtScheme>"
        "</a:themeElements>"
        "</a:theme>"
    )

    slide_to_layout_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" '
        'Target="../slideLayouts/slideLayout1.xml"/>'
        "</Relationships>"
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types.encode("utf-8"))
        zf.writestr("_rels/.rels", root_rels.encode("utf-8"))
        zf.writestr("ppt/_rels/presentation.xml.rels", pres_rels.encode("utf-8"))
        zf.writestr("ppt/presentation.xml", presentation_xml.encode("utf-8"))
        zf.writestr("ppt/slideMasters/slideMaster1.xml", slide_master_xml.encode("utf-8"))
        zf.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels", slide_master_rels.encode("utf-8"))
        zf.writestr("ppt/slideLayouts/slideLayout1.xml", slide_layout_xml.encode("utf-8"))
        zf.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels", slide_layout_rels.encode("utf-8"))
        zf.writestr("ppt/theme/theme1.xml", theme_xml.encode("utf-8"))

        for idx, lines in enumerate(slides_content, start=1):
            heading = doc.title if idx == 1 else f"{doc.title} (Slide {idx})"
            body_paras = "".join(
                f'<a:p><a:r><a:rPr lang="en-US" sz="1600"/><a:t>{_xml_safe_escape(line)}</a:t></a:r></a:p>'
                for line in lines
            )
            slide_xml = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
                'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
                "<p:cSld><p:spTree>"
                '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
                "<p:grpSpPr/>"
                "<p:sp>"
                '<p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                '<p:spPr><a:xfrm><a:off x="457200" y="365760"/><a:ext cx="11277600" cy="914400"/></a:xfrm>'
                '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                f'<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="2800" b="1"/>'
                f"<a:t>{_xml_safe_escape(heading)}</a:t></a:r></a:p></p:txBody>"
                "</p:sp>"
                "<p:sp>"
                '<p:nvSpPr><p:cNvPr id="3" name="Content"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                '<p:spPr><a:xfrm><a:off x="457200" y="1371600"/><a:ext cx="11277600" cy="4937760"/></a:xfrm>'
                '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                f'<p:txBody><a:bodyPr wrap="square"/><a:lstStyle/>{body_paras}</p:txBody>'
                "</p:sp>"
                "</p:spTree></p:cSld>"
                "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>"
                "</p:sld>"
            )
            zf.writestr(f"ppt/slides/slide{idx}.xml", slide_xml.encode("utf-8"))
            zf.writestr(f"ppt/slides/_rels/slide{idx}.xml.rels", slide_to_layout_rels.encode("utf-8"))


class PurePythonPubEngine:
    """Zero-dependency pure-Python offline .pub extractor & PDF/DOCX/PPTX writer."""

    @property
    def name(self) -> str:
        return "builtin-offline-extractor"

    def convert(
        self,
        source_path: Path,
        output_path: Path,
        target_format: str,
        *,
        timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    ) -> EngineOutcome:
        _ = timeout_seconds
        fmt = target_format.strip().lower()
        if fmt not in SUPPORTED_FORMATS:
            return EngineOutcome(False, "failed", f"Unsupported target format: {target_format}")
        try:
            doc = extract_pub_document(source_path)
            if fmt == "pdf":
                _write_valid_pdf(doc, output_path)
            elif fmt == "docx":
                _write_valid_docx(doc, output_path)
            elif fmt == "pptx":
                _write_valid_pptx(doc, output_path)
            return EngineOutcome(
                True,
                "converted",
                (
                    f"Converted to {fmt.upper()} via built-in offline extractor "
                    "(install LibreOffice for full DTP layout fidelity)."
                ),
                output_path,
            )
        except Exception as exc:
            return EngineOutcome(False, "failed", f"Built-in offline extraction failed: {exc}")


def _path_to_file_uri(path: Path) -> str:
    """Convert a local filesystem path to a LibreOffice-compatible file:// URI."""
    return path.resolve().as_uri()


def _safe_rmtree(path: Path, *, retries: int = 3, delay_sec: float = 0.05) -> None:
    """Remove a temporary directory reliably on Windows and POSIX without leaking."""
    for attempt in range(retries):
        if not path.exists():
            return
        try:
            shutil.rmtree(path)
            return
        except OSError:
            if attempt + 1 < retries:
                time.sleep(delay_sec)
    shutil.rmtree(path, ignore_errors=True)


class LibreOfficeEngine:
    """Local offline LibreOffice (soffice) conversion engine with isolated per-file profiles."""

    def __init__(
        self,
        soffice_path: str | Path | None = None,
        *,
        temp_root: str | Path | None = None,
        runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
        allow_fallback: bool = True,
    ) -> None:
        self._explicit_path = Path(soffice_path) if soffice_path else None
        self._temp_root = Path(temp_root) if temp_root else None
        self._runner = runner or subprocess.run
        self._allow_fallback = allow_fallback
        self._fallback_engine = PurePythonPubEngine()

    @property
    def name(self) -> str:
        if self.resolve_executable() is None and self._allow_fallback:
            return self._fallback_engine.name
        return "libreoffice"

    def resolve_executable(self) -> Path | None:
        return find_libreoffice(self._explicit_path)

    def check_available(self, *, timeout_seconds: int = 15) -> tuple[bool, str]:
        """Verify local LibreOffice soffice installation and return (available, detail)."""
        exe = self.resolve_executable()
        if exe is None:
            return (
                False,
                "LibreOffice not installed — using Built-in Offline Extractor (install LibreOffice for full DTP layout fidelity).",
            )
        temp_parent = _resolve_temp_parent(self._temp_root)
        profile_dir = Path(tempfile.mkdtemp(prefix="vd-pub-check-", dir=temp_parent))
        try:
            cmd = [
                str(exe),
                "--headless",
                f"-env:UserInstallation={_path_to_file_uri(profile_dir)}",
                "--version",
            ]
            if sys.platform == "win32" and self._runner is subprocess.run:
                proc = self._runner(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=timeout_seconds,
                    check=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            else:
                proc = self._runner(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=timeout_seconds,
                    check=False,
                )
            version_out = (proc.stdout or proc.stderr or "").strip()
            if proc.returncode == 0:
                return True, version_out or f"Found {exe}"
            return False, f"soffice exited with code {proc.returncode}: {version_out}"
        except subprocess.TimeoutExpired:
            return False, f"Timed out checking LibreOffice version at {exe}."
        except OSError as exc:
            return False, f"Unable to launch LibreOffice at {exe}: {exc}"
        finally:
            _safe_rmtree(profile_dir)

    def _run_soffice(
        self,
        exe: Path,
        *,
        profile_dir: Path,
        source_path: Path,
        out_dir: Path,
        convert_to: str,
        timeout_seconds: int,
        infilter: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        cmd = [
            str(exe),
            "--headless",
            "--norestore",
            "--nolockcheck",
            "--nodefault",
            f"-env:UserInstallation={_path_to_file_uri(profile_dir)}",
        ]
        if infilter:
            cmd.append(f"--infilter={infilter}")
        cmd.extend(
            [
                "--convert-to",
                convert_to,
                "--outdir",
                str(out_dir),
                str(source_path),
            ]
        )
        creationflags = 0
        if sys.platform == "win32" and self._runner is subprocess.run:
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            return self._runner(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
                creationflags=creationflags,
            )
        return self._runner(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )

    def convert(
        self,
        source_path: Path,
        output_path: Path,
        target_format: str,
        *,
        timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    ) -> EngineOutcome:
        fmt = target_format.strip().lower()
        if fmt not in SUPPORTED_FORMATS:
            return EngineOutcome(False, "failed", f"Unsupported target format: {target_format}")

        exe = self.resolve_executable()
        if exe is None:
            if self._allow_fallback:
                return self._fallback_engine.convert(
                    source_path,
                    output_path,
                    fmt,
                    timeout_seconds=timeout_seconds,
                )
            return EngineOutcome(
                False,
                "failed",
                "LibreOffice (soffice) executable not found on this machine.",
            )

        temp_parent = _resolve_temp_parent(self._temp_root)
        work_dir = Path(tempfile.mkdtemp(prefix="vd-pub-job-", dir=temp_parent))
        profile_dir = work_dir / "profile"
        staging_dir = work_dir / "out"
        profile_dir.mkdir(parents=True, exist_ok=True)
        staging_dir.mkdir(parents=True, exist_ok=True)

        try:
            expected_staged = staging_dir / f"{source_path.stem}.{fmt}"
            proc = self._run_soffice(
                exe,
                profile_dir=profile_dir,
                source_path=source_path,
                out_dir=staging_dir,
                convert_to=fmt,
                timeout_seconds=timeout_seconds,
            )

            # LibreOffice opens .pub files in Draw; direct Draw->DOCX export can emit
            # no output on some LibreOffice builds. When that happens, fall back cleanly
            # inside the same isolated temp workspace to .pub -> temp .pdf -> Writer .docx.
            if fmt == "docx" and not expected_staged.is_file():
                inter_dir = work_dir / "inter"
                inter_dir.mkdir(parents=True, exist_ok=True)
                pdf_proc = self._run_soffice(
                    exe,
                    profile_dir=profile_dir,
                    source_path=source_path,
                    out_dir=inter_dir,
                    convert_to="pdf",
                    timeout_seconds=timeout_seconds,
                )
                inter_pdf = inter_dir / f"{source_path.stem}.pdf"
                if pdf_proc.returncode == 0 and inter_pdf.is_file():
                    proc = self._run_soffice(
                        exe,
                        profile_dir=profile_dir,
                        source_path=inter_pdf,
                        out_dir=staging_dir,
                        convert_to="docx",
                        timeout_seconds=timeout_seconds,
                        infilter="writer_pdf_import",
                    )

            if fmt == "pptx" and not expected_staged.is_file():
                inter_dir = work_dir / "inter-odp"
                inter_dir.mkdir(parents=True, exist_ok=True)
                odp_proc = self._run_soffice(
                    exe,
                    profile_dir=profile_dir,
                    source_path=source_path,
                    out_dir=inter_dir,
                    convert_to="odp",
                    timeout_seconds=timeout_seconds,
                )
                inter_odp = inter_dir / f"{source_path.stem}.odp"
                if odp_proc.returncode == 0 and inter_odp.is_file():
                    proc = self._run_soffice(
                        exe,
                        profile_dir=profile_dir,
                        source_path=inter_odp,
                        out_dir=staging_dir,
                        convert_to="pptx",
                        timeout_seconds=timeout_seconds,
                    )

            if proc.returncode != 0:
                stderr_snippet = (proc.stderr or proc.stdout or "").strip().splitlines()
                detail = stderr_snippet[-1] if stderr_snippet else f"soffice exited with code {proc.returncode}"
                return EngineOutcome(False, "failed", f"LibreOffice error (exit {proc.returncode}): {detail}")

            if not expected_staged.is_file():
                return EngineOutcome(
                    False,
                    "failed",
                    f"LibreOffice completed without producing expected '.{fmt}' output.",
                )

            if expected_staged.stat().st_size == 0:
                return EngineOutcome(
                    False,
                    "failed",
                    f"LibreOffice produced an empty 0-byte '.{fmt}' output.",
                )

            output_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(expected_staged), str(output_path))
            return EngineOutcome(True, "converted", f"Converted to {fmt.upper()} via local LibreOffice.", output_path)
        except subprocess.TimeoutExpired:
            return EngineOutcome(
                False,
                "timeout",
                f"Conversion timed out after {timeout_seconds}s.",
            )
        except OSError as exc:
            return EngineOutcome(False, "failed", f"OS error running LibreOffice: {exc}")
        finally:
            _safe_rmtree(work_dir)


class MockConversionEngine:
    """Deterministic in-memory mock engine for fast offline unit testing."""

    def __init__(
        self,
        *,
        fail_names: set[str] | None = None,
        timeout_names: set[str] | None = None,
        engine_name: str = "mock-libreoffice",
    ) -> None:
        self._fail_names = {n.lower() for n in (fail_names or set())}
        self._timeout_names = {n.lower() for n in (timeout_names or set())}
        self._engine_name = engine_name
        self.calls: list[tuple[Path, Path, str, int]] = []

    @property
    def name(self) -> str:
        return self._engine_name

    def convert(
        self,
        source_path: Path,
        output_path: Path,
        target_format: str,
        *,
        timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    ) -> EngineOutcome:
        self.calls.append((source_path, output_path, target_format, timeout_seconds))
        lname = source_path.name.lower()
        if lname in self._timeout_names:
            return EngineOutcome(False, "timeout", f"Simulated timeout after {timeout_seconds}s.")
        if lname in self._fail_names:
            return EngineOutcome(False, "failed", f"Simulated conversion error for {source_path.name}.")

        output_path.parent.mkdir(parents=True, exist_ok=True)
        fmt = target_format.strip().lower()
        if fmt == "pdf":
            payload = f"%PDF-1.4\n% VergeDocs Publisher Rescue mock output for {source_path.name}\n%%EOF\n".encode("utf-8")
        else:
            payload = f"PK\x03\x04MOCK-{fmt.upper()}-{source_path.name}".encode("utf-8")
        output_path.write_bytes(payload)
        return EngineOutcome(True, "converted", f"Mock converted to {fmt.upper()}.", output_path)


def discover_pub_files(
    input_dir: Path,
    *,
    exclude_dir: Path | None = None,
) -> list[Path]:
    """Recursively find all .pub files under input_dir in deterministic relative order."""
    root = input_dir.resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Input directory does not exist: {input_dir}")

    resolved_exclude = exclude_dir.resolve() if exclude_dir is not None else None
    found: list[Path] = []

    for dirpath, dirnames, filenames in os.walk(root):
        current_dir = Path(dirpath)
        # Prune output_dir if nested inside input_dir to prevent self-scanning
        if resolved_exclude is not None:
            pruned: list[str] = []
            for dname in dirnames:
                candidate = (current_dir / dname).resolve()
                if candidate == resolved_exclude:
                    continue
                pruned.append(dname)
            dirnames[:] = sorted(pruned)
        else:
            dirnames.sort()

        for fname in sorted(filenames):
            # Skip temporary Microsoft Office lock files (e.g. ~$newsletter.pub)
            if fname.startswith("~$"):
                continue
            if fname.lower().endswith(".pub"):
                found.append(current_dir / fname)

    found.sort(key=lambda p: p.relative_to(root).as_posix().lower())
    return found


def validate_pub_file(
    path: Path,
    *,
    check_ole2_header: bool = True,
) -> tuple[bool, int, str]:
    """Validate that a .pub file is non-empty and has a valid Publisher OLE2 container header."""
    try:
        stat = path.stat()
    except OSError as exc:
        return False, 0, f"Unreadable .pub file: {exc}"

    size = stat.st_size
    if size == 0:
        return False, 0, "Skipped 0-byte empty .pub file."

    try:
        with path.open("rb") as fh:
            header = fh.read(len(OLE2_MAGIC))
    except OSError as exc:
        return False, size, f"Unable to read .pub file header: {exc}"

    if check_ole2_header and header != OLE2_MAGIC:
        return (
            False,
            size,
            "Skipped corrupted or invalid .pub file (missing OLE2 Publisher header).",
        )
    return True, size, ""


def write_conversion_report(report_path: Path, items: Sequence[ConversionItemResult]) -> Path:
    """Write a UTF-8 CSV audit report of every discovered file and target format."""
    report_path.parent.mkdir(parents=True, exist_ok=True)
    with report_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(REPORT_COLUMNS))
        writer.writeheader()
        for item in items:
            writer.writerow(item.to_csv_row())
    return report_path


def convert_folder(
    input_dir: str | Path,
    output_dir: str | Path,
    *,
    formats: Iterable[str] = ("pdf",),
    license_gate: LicenseGate | None = None,
    engine: ConversionEngine | None = None,
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    dry_run: bool = False,
    overwrite: bool = True,
    write_report: bool = True,
    check_ole2_header: bool = True,
    now: datetime | None = None,
    on_progress: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> BatchConversionResult:
    """Convert all .pub files in input_dir recursively (or a single .pub file), preserving subfolder structure."""
    raw_input = Path(input_dir).resolve()
    dst_root = Path(output_dir).resolve()

    if raw_input.is_file():
        src_root = raw_input.parent
        discovered = [raw_input]
    elif raw_input.is_dir():
        src_root = raw_input
        exclude_dir = dst_root if dst_root != src_root else None
        discovered = discover_pub_files(src_root, exclude_dir=exclude_dir)
    else:
        raise FileNotFoundError(f"Input directory or file does not exist: {input_dir}")

    gate = license_gate or LicenseGate()
    claims, normalized_formats = gate.validate_formats(formats, now=now)
    active_engine: ConversionEngine = engine or LibreOfficeEngine()

    items: list[ConversionItemResult] = []
    valid_files_processed = 0
    cancelled = False
    total_units = len(discovered) * len(normalized_formats)
    completed_units = 0

    def _emit(item: ConversionItemResult) -> None:
        nonlocal completed_units
        items.append(item)
        completed_units += 1
        if on_progress is not None:
            on_progress(item, completed_units, total_units)

    for src_file in discovered:
        if cancel_event is not None and cancel_event.is_set():
            cancelled = True
            break

        rel_posix = src_file.relative_to(src_root).as_posix()
        is_valid, size_bytes, invalid_reason = validate_pub_file(
            src_file,
            check_ole2_header=check_ole2_header,
        )

        if not is_valid:
            for fmt in normalized_formats:
                _emit(
                    ConversionItemResult(
                        source_relative_path=rel_posix,
                        source_bytes=size_bytes,
                        target_format=fmt,
                        output_relative_path="",
                        status="skipped_corrupt",
                        duration_ms=0,
                        engine="validator",
                        message=invalid_reason,
                    )
                )
            continue

        # Enforce Free Trial cap (first 3 valid .pub files -> PDF)
        if claims.max_files is not None and valid_files_processed >= claims.max_files:
            for fmt in normalized_formats:
                _emit(
                    ConversionItemResult(
                        source_relative_path=rel_posix,
                        source_bytes=size_bytes,
                        target_format=fmt,
                        output_relative_path="",
                        status="skipped_trial_limit",
                        duration_ms=0,
                        engine="license_gate",
                        message=(
                            f"Free Trial converts the first {TRIAL_MAX_FILES} .pub files to PDF. "
                            "Activate a Solo ($49), Team ($149), or Agency ($299) license at "
                            "https://vergedocs.com/tools/publisher-rescue/ for unlimited bulk conversion."
                        ),
                    )
                )
            continue

        valid_files_processed += 1

        for fmt in normalized_formats:
            if cancel_event is not None and cancel_event.is_set():
                cancelled = True
                break

            rel_out = src_file.relative_to(src_root).with_suffix(f".{fmt}")
            out_path = dst_root / rel_out
            out_rel_posix = rel_out.as_posix()

            if dry_run:
                _emit(
                    ConversionItemResult(
                        source_relative_path=rel_posix,
                        source_bytes=size_bytes,
                        target_format=fmt,
                        output_relative_path=out_rel_posix,
                        status="dry_run",
                        duration_ms=0,
                        engine="dry-run",
                        message=f"Dry run: would convert to {out_rel_posix}.",
                    )
                )
                continue

            if not overwrite and out_path.exists():
                _emit(
                    ConversionItemResult(
                        source_relative_path=rel_posix,
                        source_bytes=size_bytes,
                        target_format=fmt,
                        output_relative_path=out_rel_posix,
                        status="skipped_exists",
                        duration_ms=0,
                        engine=active_engine.name,
                        message="Skipped because destination file already exists (--no-overwrite).",
                    )
                )
                continue

            t0 = time.perf_counter()
            try:
                outcome = active_engine.convert(
                    src_file,
                    out_path,
                    fmt,
                    timeout_seconds=timeout_seconds,
                )
            except Exception as exc:  # Defensive catch so one file never aborts a folder batch
                outcome = EngineOutcome(False, "failed", f"Unexpected engine exception: {exc}")
            elapsed_ms = max(0, int((time.perf_counter() - t0) * 1000))

            _emit(
                ConversionItemResult(
                    source_relative_path=rel_posix,
                    source_bytes=size_bytes,
                    target_format=fmt,
                    output_relative_path=out_rel_posix if outcome.success else "",
                    status=outcome.status,
                    duration_ms=elapsed_ms,
                    engine=active_engine.name,
                    message=outcome.message,
                )
            )

        if cancelled:
            break

    report_path: Path | None = None
    if write_report:
        report_path = write_conversion_report(dst_root / REPORT_FILENAME, items)

    return BatchConversionResult(
        input_dir=src_root,
        output_dir=dst_root,
        formats=normalized_formats,
        claims=claims,
        dry_run=dry_run,
        discovered_files=len(discovered),
        report_path=report_path,
        items=items,
        cancelled=cancelled,
    )
