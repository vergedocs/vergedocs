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
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable, Protocol, Sequence

from license_gate import (
    LICENSED_ALLOWED_FORMATS,
    TRIAL_MAX_FILES,
    LicenseClaims,
    LicenseGate,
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
    ) -> None:
        self._explicit_path = Path(soffice_path) if soffice_path else None
        self._temp_root = Path(temp_root) if temp_root else None
        self._runner = runner or subprocess.run

    @property
    def name(self) -> str:
        return "libreoffice"

    def resolve_executable(self) -> Path | None:
        return find_soffice_executable(self._explicit_path)

    def check_available(self, *, timeout_seconds: int = 15) -> tuple[bool, str]:
        """Verify local LibreOffice soffice installation and return (available, detail)."""
        exe = self.resolve_executable()
        if exe is None:
            return (
                False,
                "LibreOffice (soffice) not found. Install LibreOffice locally or set --soffice / VERGEDOCS_SOFFICE_PATH.",
            )
        temp_parent = str(self._temp_root) if self._temp_root else None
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
            return EngineOutcome(
                False,
                "failed",
                "LibreOffice (soffice) executable not found on this machine.",
            )

        if self._temp_root:
            self._temp_root.mkdir(parents=True, exist_ok=True)
        temp_parent = str(self._temp_root) if self._temp_root else None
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
    """Convert all .pub files in input_dir recursively, preserving subfolder structure."""
    src_root = Path(input_dir).resolve()
    dst_root = Path(output_dir).resolve()

    if not src_root.is_dir():
        raise FileNotFoundError(f"Input directory does not exist: {input_dir}")

    gate = license_gate or LicenseGate()
    claims, normalized_formats = gate.validate_formats(formats, now=now)
    active_engine: ConversionEngine = engine or LibreOfficeEngine()

    exclude_dir = dst_root if dst_root != src_root else None
    discovered = discover_pub_files(src_root, exclude_dir=exclude_dir)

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
