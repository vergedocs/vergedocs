"""VergeDocs Publisher Rescue — Command-Line Interface.

Usage examples:
    vergedocs-pub-rescue convert ./pub_archive ./migrated --format pdf
    vergedocs-pub-rescue convert ./pub_archive ./migrated --format pdf,docx,pptx --license ./license.key
    vergedocs-pub-rescue inspect-license --license ./license.key
    vergedocs-pub-rescue check-engine
    vergedocs-pub-rescue gui

100% offline execution via local LibreOffice (soffice). Zero cloud uploads.

Copyright (c) 2026 VergeDocs — https://vergedocs.com/tools/publisher-rescue/
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from audit_report import (
    DEFAULT_AUDIT_FILENAME,
    build_migration_audit,
    write_audit_report,
)
from converter import (
    DEFAULT_TIMEOUT_SECONDS,
    SUPPORTED_FORMATS,
    ConversionEngine,
    ConversionItemResult,
    LibreOfficeEngine,
    convert_folder,
)
from license_gate import (
    TRIAL_MAX_FILES,
    LicenseError,
    LicenseGate,
)

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_LICENSE_ERROR = 2
EXIT_PARTIAL_FAILURE = 3
PRODUCT_VERSION = "1.0.0"


def _parse_formats(raw_formats: Sequence[str] | None) -> tuple[str, ...]:
    if not raw_formats:
        return ("pdf",)
    parsed: list[str] = []
    for entry in raw_formats:
        for piece in entry.split(","):
            fmt = piece.strip().lower().lstrip(".")
            if fmt and fmt not in parsed:
                parsed.append(fmt)
    return tuple(parsed) if parsed else ("pdf",)


def _resolve_public_key_arg(raw_pk: str | None) -> tuple[bytes | str | None, Path | None]:
    if getattr(sys, "frozen", False) or not raw_pk:
        return None, None
    candidate = Path(raw_pk)
    if candidate.is_file():
        return None, candidate
    return raw_pk, None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vergedocs-pub-rescue",
        description=(
            "VergeDocs Publisher Rescue — Offline bulk Microsoft Publisher (.pub) converter "
            "with built-in offline extractor and local LibreOffice (soffice) support. Zero cloud uploads. "
            f"Free trial converts the first {TRIAL_MAX_FILES} .pub files to PDF; licensed mode unlocks "
            "unlimited bulk folders, DOCX/PPTX output, and CLI batch automation."
        ),
        epilog="https://vergedocs.com/tools/publisher-rescue/ | support@vergedocs.com | © 2026 VergeDocs",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"VergeDocs Publisher Rescue {PRODUCT_VERSION}",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # convert subcommand
    p_convert = sub.add_parser(
        "convert",
        help="Recursively convert a folder of .pub files offline.",
    )
    p_convert.add_argument("input_dir", type=Path, help="Source folder containing .pub files.")
    p_convert.add_argument("output_dir", type=Path, help="Destination folder mirroring source tree.")
    p_convert.add_argument(
        "-f",
        "--format",
        dest="formats",
        action="append",
        help=(
            f"Target output format ({', '.join(SUPPORTED_FORMATS)}). "
            "Repeat flag or pass comma-separated list (e.g. --format pdf,docx). Default: pdf."
        ),
    )
    p_convert.add_argument(
        "--license",
        dest="license_token",
        default=None,
        help="Offline Ed25519 license token (vd_pub_v1...) or path to license file.",
    )
    p_convert.add_argument(
        "--public-key",
        dest="public_key",
        default=None,
        help="Optional Ed25519 public key file or raw base64url key (overrides env/default).",
    )
    p_convert.add_argument(
        "--soffice",
        dest="soffice_path",
        default=None,
        help="Explicit path to local LibreOffice soffice executable.",
    )
    p_convert.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT_SECONDS,
        help=f"Per-file LibreOffice timeout in seconds (default: {DEFAULT_TIMEOUT_SECONDS}).",
    )
    p_convert.add_argument(
        "--dry-run",
        action="store_true",
        help="Discover and validate .pub files without invoking LibreOffice.",
    )
    p_convert.add_argument(
        "--batch",
        action="store_true",
        help="Require a valid license for unattended CLI batch execution (fails fast if unlicensed).",
    )
    p_convert.add_argument(
        "--no-overwrite",
        action="store_true",
        help="Skip files whose output already exists in output_dir.",
    )
    p_convert.add_argument(
        "--no-report",
        action="store_true",
        help="Do not write conversion-report.csv to output_dir.",
    )
    p_convert.add_argument(
        "--audit-html",
        dest="audit_html",
        type=Path,
        default=None,
        help="Optional path to write the executive EOL migration HTML audit report.",
    )
    p_convert.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        help="Print batch summary as JSON.",
    )
    p_convert.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Suppress per-file progress lines.",
    )

    # inspect-license subcommand (with `license` alias)
    p_lic = sub.add_parser(
        "inspect-license",
        aliases=["license"],
        help="Verify and inspect an offline VergeDocs Publisher Rescue license key.",
    )
    p_lic.add_argument(
        "--license",
        dest="license_token",
        default=None,
        help="Offline license token or path to license file.",
    )
    p_lic.add_argument(
        "--public-key",
        dest="public_key",
        default=None,
        help="Optional Ed25519 public key file or raw base64url key.",
    )
    p_lic.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        help="Print license claims as JSON.",
    )

    # check-engine subcommand
    p_eng = sub.add_parser(
        "check-engine",
        help="Check local LibreOffice (soffice) installation.",
    )
    p_eng.add_argument(
        "--soffice",
        dest="soffice_path",
        default=None,
        help="Explicit path to local LibreOffice soffice executable.",
    )
    p_eng.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        help="Print engine status as JSON.",
    )

    # audit subcommand
    p_audit = sub.add_parser(
        "audit",
        help="Inspect a folder of .pub files and generate an executive Oct 2026 EOL migration HTML report.",
    )
    p_audit.add_argument("input_dir", type=Path, help="Source folder containing .pub files.")
    p_audit.add_argument(
        "--out",
        type=Path,
        default=None,
        help=f"Output HTML path (default: <input_dir>/{DEFAULT_AUDIT_FILENAME}).",
    )
    p_audit.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        help="Print audit summary as JSON.",
    )

    # gui subcommand
    p_gui = sub.add_parser(
        "gui",
        help="Launch the VergeDocs Publisher Rescue desktop interface.",
    )
    p_gui.add_argument(
        "initial_path",
        nargs="?",
        type=Path,
        default=None,
        help="Optional .pub file or folder to pre-load in the GUI.",
    )

    return parser


def _cmd_convert(
    args: argparse.Namespace,
    *,
    engine_override: ConversionEngine | None = None,
    public_key_override: bytes | str | None = None,
) -> int:
    pk_inline, pk_file = _resolve_public_key_arg(args.public_key)
    if public_key_override is not None:
        pk_inline = public_key_override
        pk_file = None

    try:
        gate = LicenseGate(
            license_token=args.license_token,
            public_key=pk_inline,
            public_key_file=pk_file,
            use_stored_license=True,
        )
        claims = gate.get_claims()
    except LicenseError as exc:
        if args.json_output:
            print(json.dumps({"error_code": exc.code, "error": exc.message}, indent=2))
        else:
            print(f"[LICENSE ERROR] ({exc.code}) {exc.message}", file=sys.stderr)
        return EXIT_LICENSE_ERROR

    formats = _parse_formats(args.formats)
    if args.batch and not claims.cli_batch_enabled:
        msg = (
            "Unattended CLI batch mode (--batch) requires a VergeDocs Publisher Rescue license "
            "(Solo $49 / Team $149 / Agency $299). Visit https://vergedocs.com/tools/publisher-rescue/."
        )
        if args.json_output:
            print(json.dumps({"error_code": "license_required_cli_batch", "error": msg}, indent=2))
        else:
            print(f"[LICENSE ERROR] {msg}", file=sys.stderr)
        return EXIT_LICENSE_ERROR

    active_engine: ConversionEngine = engine_override or LibreOfficeEngine(soffice_path=args.soffice_path)

    def _on_progress(item: ConversionItemResult, done: int, total: int) -> None:
        if args.json_output or args.quiet:
            return
        print(
            f"[{done}/{total}] {item.status.upper():<20} {item.source_relative_path} "
            f"-> {item.target_format.upper()} ({item.duration_ms} ms) {item.message}"
        )

    try:
        result = convert_folder(
            args.input_dir,
            args.output_dir,
            formats=formats,
            license_gate=gate,
            engine=active_engine,
            timeout_seconds=args.timeout,
            dry_run=args.dry_run,
            overwrite=not args.no_overwrite,
            write_report=not args.no_report,
            on_progress=_on_progress,
        )
    except LicenseError as exc:
        if args.json_output:
            print(json.dumps({"error_code": exc.code, "error": exc.message}, indent=2))
        else:
            print(f"[LICENSE ERROR] ({exc.code}) {exc.message}", file=sys.stderr)
        return EXIT_LICENSE_ERROR
    except (FileNotFoundError, ValueError) as exc:
        if args.json_output:
            print(json.dumps({"error": str(exc)}, indent=2))
        else:
            print(f"[ERROR] {exc}", file=sys.stderr)
        return EXIT_ERROR

    summary = result.to_summary_dict()
    if getattr(args, "audit_html", None):
        audit_summary = build_migration_audit(args.input_dir, batch_result=result)
        audit_path = write_audit_report(args.audit_html, audit_summary)
        summary["audit_html_path"] = str(audit_path)

    if args.json_output:
        print(json.dumps(summary, indent=2))
    else:
        print("")
        print("VergeDocs Publisher Rescue — Batch Complete")
        print(f"  Mode:            {claims.tier_label} ({claims.mode})")
        print(f"  Discovered:      {result.discovered_files} .pub file(s)")
        if result.dry_run:
            print(f"  Dry-Run Planned: {result.dry_run_count}")
        else:
            print(f"  Converted:       {result.converted_count}")
        if result.skipped_corrupt_count:
            print(f"  Skipped Corrupt: {result.skipped_corrupt_count}")
        if result.skipped_trial_limit_count:
            print(
                f"  Trial Capped:    {result.skipped_trial_limit_count} "
                f"(Free Trial converts first {TRIAL_MAX_FILES} .pub files to PDF)"
            )
        if result.skipped_exists_count:
            print(f"  Skipped Exists:  {result.skipped_exists_count}")
        if result.failed_count:
            print(f"  Failed/Timeout:  {result.failed_count}")
        if result.report_path:
            print(f"  Report CSV:      {result.report_path}")

    return EXIT_PARTIAL_FAILURE if result.failed_count > 0 else EXIT_OK


def _cmd_inspect_license(
    args: argparse.Namespace,
    *,
    public_key_override: bytes | str | None = None,
) -> int:
    pk_inline, pk_file = _resolve_public_key_arg(args.public_key)
    if public_key_override is not None:
        pk_inline = public_key_override
        pk_file = None

    try:
        gate = LicenseGate(
            license_token=args.license_token,
            public_key=pk_inline,
            public_key_file=pk_file,
            use_stored_license=True,
        )
        claims = gate.get_claims()
    except LicenseError as exc:
        if args.json_output:
            print(json.dumps({"valid": False, "error_code": exc.code, "error": exc.message}, indent=2))
        else:
            print(f"[INVALID LICENSE] ({exc.code}) {exc.message}", file=sys.stderr)
        return EXIT_LICENSE_ERROR

    data = claims.to_dict()
    data["valid"] = True
    if args.json_output:
        print(json.dumps(data, indent=2))
    else:
        print("VergeDocs Publisher Rescue — Offline License Status")
        print(f"  Mode:            {claims.mode}")
        print(f"  Tier:            {claims.tier_label} ({claims.tier})")
        print(f"  Holder:          {claims.holder}")
        if claims.license_id:
            print(f"  License ID:      {claims.license_id}")
        print(f"  Allowed Formats: {', '.join(fmt.upper() for fmt in claims.allowed_formats)}")
        print(f"  File Limit:      {'Unlimited' if claims.max_files is None else f'{claims.max_files} files (Free Trial)'}")
        print(f"  CLI Batch:       {'Unlocked' if claims.cli_batch_enabled else 'Locked (Trial)'}")
        if claims.is_licensed:
            print(f"  Expires:         {claims.expires_at or 'Perpetual'}")
    return EXIT_OK


def _cmd_check_engine(args: argparse.Namespace) -> int:
    engine = LibreOfficeEngine(soffice_path=args.soffice_path)
    exe = engine.resolve_executable()
    available, detail = engine.check_available()
    payload = {
        "engine": engine.name,
        "available": available,
        "executable": str(exe) if exe else None,
        "detail": detail,
    }
    if args.json_output:
        print(json.dumps(payload, indent=2))
    else:
        status = "AVAILABLE" if available else "NOT FOUND"
        print(f"LibreOffice Engine: {status}")
        if exe:
            print(f"  Executable: {exe}")
        print(f"  Detail:     {detail}")
    return EXIT_OK if available else EXIT_ERROR


def _cmd_audit(args: argparse.Namespace) -> int:
    try:
        summary = build_migration_audit(args.input_dir)
    except FileNotFoundError as exc:
        if args.json_output:
            print(json.dumps({"error": str(exc)}, indent=2))
        else:
            print(f"[ERROR] {exc}", file=sys.stderr)
        return EXIT_ERROR

    out_path = args.out or (Path(args.input_dir) / DEFAULT_AUDIT_FILENAME)
    written = write_audit_report(out_path, summary)
    payload = summary.to_dict()
    payload["audit_html_path"] = str(written)
    if args.json_output:
        print(json.dumps(payload, indent=2))
    else:
        print(f"{summary.title}")
        print(f"  Files: {summary.total_files} ({summary.valid_files} valid, {summary.corrupt_files} corrupt)")
        print(f"  Pages / Frames: {summary.total_pages} / {summary.total_frames}")
        print(f"  Embedded Media: {summary.total_embedded_media}")
        print(f"  Missing Fonts:  {len(summary.missing_font_fallbacks)}")
        print(f"  Report HTML:    {written}")
    return EXIT_OK


def main(
    argv: Sequence[str] | None = None,
    *,
    engine: ConversionEngine | None = None,
    public_key: bytes | str | None = None,
) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)

    # Zero-arg launch -> launch desktop GUI directly (never exit code 2)
    if not raw_argv:
        from app_gui import launch_gui

        launch_gui(engine=engine, public_key=public_key)
        return EXIT_OK

    # Single path argument (double-clicked .pub file or folder) -> pre-load in desktop GUI
    known_commands = {"convert", "inspect-license", "license", "check-engine", "audit", "gui"}
    if len(raw_argv) == 1 and not raw_argv[0].startswith("-") and raw_argv[0] not in known_commands:
        candidate = Path(raw_argv[0])
        if candidate.exists() or candidate.suffix.lower() == ".pub":
            from app_gui import launch_gui

            launch_gui(engine=engine, public_key=public_key, initial_path=candidate)
            return EXIT_OK

    parser = build_parser()
    args = parser.parse_args(raw_argv)

    if args.command == "convert":
        return _cmd_convert(args, engine_override=engine, public_key_override=public_key)
    if args.command in {"inspect-license", "license"}:
        return _cmd_inspect_license(args, public_key_override=public_key)
    if args.command == "check-engine":
        return _cmd_check_engine(args)
    if args.command == "audit":
        return _cmd_audit(args)
    if args.command == "gui":
        from app_gui import launch_gui

        launch_gui(engine=engine, public_key=public_key, initial_path=getattr(args, "initial_path", None))
        return EXIT_OK

    parser.print_help()
    return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
