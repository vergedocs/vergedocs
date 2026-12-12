"""Comprehensive offline test suite for VergeDocs Publisher Rescue.

Covers:
  - Recursive .pub discovery & nested folder tree mirroring
  - Free Trial 3-file PDF limit & DOCX/PPTX gating
  - Offline Ed25519 license verification across Solo / Team / Agency tiers
  - Expired, tampered, wrong-key, wrong-product, and malformed key rejection
  - Corrupted / 0-byte file skipping, engine errors, timeouts & conversion-report.csv
  - LibreOfficeEngine -env:UserInstallation isolation & zero temporary directory leaks
  - CLI subcommands, flags, JSON outputs, and exit codes
  - Desktop GUI theme palette & honest fidelity/trial banners
"""

from __future__ import annotations

import base64
import csv
import json
import subprocess
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import app_gui
from audit_report import (
    REPORT_TITLE,
    build_migration_audit,
    inspect_pub_file,
    render_audit_html,
    write_audit_report,
)
import cli
from converter import (
    OLE2_MAGIC,
    REPORT_COLUMNS,
    REPORT_FILENAME,
    LibreOfficeEngine,
    MockConversionEngine,
    convert_folder,
    discover_pub_files,
)
from license_gate import (
    TOKEN_PREFIX,
    TRIAL_MAX_FILES,
    LicenseError,
    LicenseGate,
    export_public_key_b64url,
    generate_keypair,
    issue_license,
    verify_license,
)


def _write_valid_pub(path: Path, body: bytes = b"VergeDocs sample Publisher payload") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(OLE2_MAGIC + body)
    return path


@pytest.fixture()
def ed25519_keypair() -> tuple[bytes, bytes]:
    return generate_keypair()


# ---------------------------------------------------------------------------
# 1. Recursive Discovery & Folder Tree Mirroring
# ---------------------------------------------------------------------------


def test_recursive_pub_discovery_ignores_non_pub_and_lock_files(tmp_path: Path) -> None:
    src = tmp_path / "archive"
    _write_valid_pub(src / "root_flyer.pub")
    _write_valid_pub(src / "2024" / "Q1" / "Newsletter.PUB")
    _write_valid_pub(src / "2025" / "brochure.Pub")
    # Ignored files: Office lock file + non-.pub files
    _write_valid_pub(src / "2024" / "~$Newsletter.pub")
    (src / "notes.txt").write_text("ignore me", encoding="utf-8")
    (src / "image.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    # Nested output directory that should be pruned when excluded
    nested_out = src / "migrated_out"
    _write_valid_pub(nested_out / "should_be_ignored.pub")

    found = discover_pub_files(src, exclude_dir=nested_out)
    rel_paths = [p.relative_to(src).as_posix() for p in found]

    assert rel_paths == [
        "2024/Q1/Newsletter.PUB",
        "2025/brochure.Pub",
        "root_flyer.pub",
    ]


def test_folder_tree_mirroring_and_csv_report(tmp_path: Path, ed25519_keypair: tuple[bytes, bytes]) -> None:
    priv_pem, pub_pem = ed25519_keypair
    token = issue_license(priv_pem, holder="City Communications", tier="team")
    gate = LicenseGate(license_token=token, public_key=pub_pem)

    src = tmp_path / "in"
    dst = tmp_path / "out"
    _write_valid_pub(src / "2022" / "flyers" / "summer.pub")
    _write_valid_pub(src / "2023" / "newsletters" / "fall" / "issue1.pub")

    engine = MockConversionEngine()
    result = convert_folder(src, dst, formats=("pdf", "docx"), license_gate=gate, engine=engine)

    assert result.discovered_files == 2
    assert result.converted_count == 4
    assert result.failed_count == 0

    assert (dst / "2022" / "flyers" / "summer.pdf").is_file()
    assert (dst / "2022" / "flyers" / "summer.docx").is_file()
    assert (dst / "2023" / "newsletters" / "fall" / "issue1.pdf").is_file()
    assert (dst / "2023" / "newsletters" / "fall" / "issue1.docx").is_file()

    report_file = dst / REPORT_FILENAME
    assert report_file.is_file()
    with report_file.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        assert tuple(reader.fieldnames or ()) == REPORT_COLUMNS
        rows = list(reader)
    assert len(rows) == 4
    assert all(row["status"] == "converted" for row in rows)
    assert {row["output_relative_path"] for row in rows} == {
        "2022/flyers/summer.pdf",
        "2022/flyers/summer.docx",
        "2023/newsletters/fall/issue1.pdf",
        "2023/newsletters/fall/issue1.docx",
    }


# ---------------------------------------------------------------------------
# 2. Free Trial 3-File PDF Limit & Format Gating
# ---------------------------------------------------------------------------


def test_free_trial_converts_first_three_valid_pdfs_and_skips_rest(tmp_path: Path) -> None:
    src = tmp_path / "trial_in"
    dst = tmp_path / "trial_out"

    # Put a 0-byte corrupt file first to ensure it does not consume trial quota
    src.mkdir(parents=True, exist_ok=True)
    (src / "00_empty.pub").write_bytes(b"")
    for idx in range(1, 6):
        _write_valid_pub(src / f"doc_{idx:02d}.pub")

    engine = MockConversionEngine()
    result = convert_folder(src, dst, formats=("pdf",), license_gate=LicenseGate(), engine=engine)

    assert result.claims.mode == "trial"
    assert result.claims.is_licensed is False
    assert result.discovered_files == 6
    assert result.skipped_corrupt_count == 1
    assert result.converted_count == TRIAL_MAX_FILES == 3
    assert result.skipped_trial_limit_count == 2
    assert len(engine.calls) == 3

    assert (dst / "doc_01.pdf").is_file()
    assert (dst / "doc_02.pdf").is_file()
    assert (dst / "doc_03.pdf").is_file()
    assert not (dst / "doc_04.pdf").exists()
    assert not (dst / "doc_05.pdf").exists()

    # Verify report records trial cap accurately
    with (dst / REPORT_FILENAME).open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    statuses = {row["source_relative_path"]: row["status"] for row in rows}
    assert statuses == {
        "00_empty.pub": "skipped_corrupt",
        "doc_01.pub": "converted",
        "doc_02.pub": "converted",
        "doc_03.pub": "converted",
        "doc_04.pub": "skipped_trial_limit",
        "doc_05.pub": "skipped_trial_limit",
    }


@pytest.mark.parametrize("locked_fmt", ["docx", "pptx"])
def test_free_trial_blocks_docx_and_pptx(tmp_path: Path, locked_fmt: str) -> None:
    src = tmp_path / "in"
    dst = tmp_path / "out"
    _write_valid_pub(src / "sample.pub")

    with pytest.raises(LicenseError) as exc_info:
        convert_folder(src, dst, formats=(locked_fmt,), license_gate=LicenseGate(), engine=MockConversionEngine())

    assert exc_info.value.code == "license_required_format"


# ---------------------------------------------------------------------------
# 3. Offline Ed25519 License Verification (Solo / Team / Agency & Tamper/Expiry)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("tier,expected_seats", [("solo", 1), ("team", 5), ("agency", 0)])
def test_ed25519_licensed_unlock_all_tiers_and_formats(
    tmp_path: Path,
    ed25519_keypair: tuple[bytes, bytes],
    tier: str,
    expected_seats: int,
) -> None:
    priv_pem, pub_pem = ed25519_keypair
    pub_b64 = export_public_key_b64url(pub_pem)
    token = issue_license(
        priv_pem,
        holder=f"Northwind {tier.title()}",
        email=f"ops@{tier}.example",
        tier=tier,
    )

    claims = verify_license(token, pub_b64)
    assert claims.is_licensed is True
    assert claims.is_perpetual is True
    assert claims.tier == tier
    assert claims.seats == expected_seats
    assert claims.max_files is None
    assert claims.cli_batch_enabled is True
    assert claims.allowed_formats == ("pdf", "docx", "pptx")

    # Convert 5 files across all 3 target formats (15 outputs) — exceeds trial limit
    src = tmp_path / f"in_{tier}"
    dst = tmp_path / f"out_{tier}"
    for i in range(5):
        _write_valid_pub(src / f"batch_{i}.pub")

    gate = LicenseGate(license_token=token, public_key=pub_b64)
    result = convert_folder(src, dst, formats=("pdf", "docx", "pptx"), license_gate=gate, engine=MockConversionEngine())
    assert result.converted_count == 15
    assert result.skipped_trial_limit_count == 0


def test_license_rejection_expired_tampered_wrong_key_malformed(ed25519_keypair: tuple[bytes, bytes]) -> None:
    priv_pem, pub_pem = ed25519_keypair
    other_priv, other_pub = generate_keypair()

    # 1. Expired license rejected
    past_issued = datetime(2025, 1, 1, tzinfo=timezone.utc)
    past_expired = datetime(2026, 1, 1, tzinfo=timezone.utc)
    expired_token = issue_license(
        priv_pem,
        holder="Expired Org",
        tier="solo",
        issued_at=past_issued,
        expires_at=past_expired,
    )
    with pytest.raises(LicenseError) as exc_exp:
        verify_license(expired_token, pub_pem, now=datetime(2026, 6, 1, tzinfo=timezone.utc))
    assert exc_exp.value.code == "license_expired"

    # 2. Not-yet-valid license rejected
    future_issued = datetime(2030, 1, 1, tzinfo=timezone.utc)
    future_token = issue_license(priv_pem, holder="Future Org", tier="team", issued_at=future_issued)
    with pytest.raises(LicenseError) as exc_future:
        verify_license(future_token, pub_pem, now=datetime(2026, 10, 1, tzinfo=timezone.utc))
    assert exc_future.value.code == "license_not_yet_valid"

    # 3. Tampered payload (upgrading solo -> agency without private key) rejected
    valid_token = issue_license(priv_pem, holder="Honest Org", tier="solo")
    prefix, payload_b64, sig_b64 = valid_token.split(".")
    padded = payload_b64 + "=" * ((4 - len(payload_b64) % 4) % 4)
    payload_obj = json.loads(base64.urlsafe_b64decode(padded))
    payload_obj["tier"] = "agency"
    tampered_payload_b64 = base64.urlsafe_b64encode(
        json.dumps(payload_obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).rstrip(b"=").decode("ascii")
    tampered_token = f"{prefix}.{tampered_payload_b64}.{sig_b64}"
    with pytest.raises(LicenseError) as exc_tamper:
        verify_license(tampered_token, pub_pem)
    assert exc_tamper.value.code == "license_invalid_signature"

    # 4. Tampered signature rejected
    bad_sig = ("A" if sig_b64[0] != "A" else "B") + sig_b64[1:]
    with pytest.raises(LicenseError) as exc_sig:
        verify_license(f"{prefix}.{payload_b64}.{bad_sig}", pub_pem)
    assert exc_sig.value.code == "license_invalid_signature"

    # 5. Wrong public key rejected
    with pytest.raises(LicenseError) as exc_wrong_key:
        verify_license(valid_token, other_pub)
    assert exc_wrong_key.value.code == "license_invalid_signature"

    # 6. Malformed prefix / segments rejected
    for bad in ["", "not-a-token", "vd_airgap_v1.abc.def", f"{TOKEN_PREFIX}.onlytwo"]:
        with pytest.raises(LicenseError):
            verify_license(bad, pub_pem)

    # 7. Wrong product scope signed by valid key rejected
    wrong_product_payload = {
        "product": "other-tool",
        "license_id": "X1",
        "holder": "Org",
        "email": "",
        "tier": "solo",
        "seats": 1,
        "issued_at": "2026-10-01T00:00:00Z",
        "expires_at": None,
    }
    wp_b64 = base64.urlsafe_b64encode(
        json.dumps(wrong_product_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).rstrip(b"=").decode("ascii")
    from license_gate import load_private_key

    sig = load_private_key(other_priv).sign(f"{TOKEN_PREFIX}.{wp_b64}".encode("ascii"))
    wp_sig = base64.urlsafe_b64encode(sig).rstrip(b"=").decode("ascii")
    with pytest.raises(LicenseError) as exc_prod:
        verify_license(f"{TOKEN_PREFIX}.{wp_b64}.{wp_sig}", other_pub)
    assert exc_prod.value.code == "license_wrong_product"


def test_license_gate_persistence_and_strict_invalid_rejection(
    tmp_path: Path, ed25519_keypair: tuple[bytes, bytes]
) -> None:
    priv_pem, pub_pem = ed25519_keypair
    store = tmp_path / "config" / "license.key"
    token = issue_license(priv_pem, holder="Stored Org", tier="agency")

    gate = LicenseGate(public_key=pub_pem, store_path=store, use_stored_license=True)
    assert gate.get_claims().mode == "trial"

    activated = gate.activate_token(token, persist=True)
    assert activated.is_licensed and activated.tier == "agency"
    assert store.is_file()

    reloaded = LicenseGate(public_key=pub_pem, store_path=store, use_stored_license=True)
    assert reloaded.get_claims().holder == "Stored Org"

    reloaded.clear_stored_license()
    assert not store.exists()
    assert reloaded.get_claims().mode == "trial"

    # Explicit invalid token must raise, never silently fall back to trial
    bad_gate = LicenseGate(license_token="vd_pub_v1.bad.sig", public_key=pub_pem)
    with pytest.raises(LicenseError):
        bad_gate.get_claims()


# ---------------------------------------------------------------------------
# 4. Error Recovery, Dry-Run, No-Overwrite, Cancellation & Zero Temp Leaks
# ---------------------------------------------------------------------------


def test_error_recovery_corrupt_engine_failure_and_timeout(
    tmp_path: Path, ed25519_keypair: tuple[bytes, bytes]
) -> None:
    priv_pem, pub_pem = ed25519_keypair
    token = issue_license(priv_pem, holder="Recovery Org", tier="solo")
    gate = LicenseGate(license_token=token, public_key=pub_pem)

    src = tmp_path / "mixed"
    dst = tmp_path / "out"
    src.mkdir(parents=True)

    (src / "01_zero_byte.pub").write_bytes(b"")
    (src / "02_bad_header.pub").write_bytes(b"NOT_AN_OLE2_PUBLISHER_FILE")
    _write_valid_pub(src / "03_engine_fail.pub")
    _write_valid_pub(src / "04_engine_timeout.pub")
    _write_valid_pub(src / "05_healthy.pub")

    engine = MockConversionEngine(
        fail_names={"03_engine_fail.pub"},
        timeout_names={"04_engine_timeout.pub"},
    )
    result = convert_folder(src, dst, formats=("pdf",), license_gate=gate, engine=engine)

    assert result.discovered_files == 5
    assert result.skipped_corrupt_count == 2
    assert result.failed_count == 2
    assert result.converted_count == 1
    assert (dst / "05_healthy.pdf").is_file()

    with (dst / REPORT_FILENAME).open("r", encoding="utf-8", newline="") as fh:
        rows = {row["source_relative_path"]: row["status"] for row in csv.DictReader(fh)}
    assert rows == {
        "01_zero_byte.pub": "skipped_corrupt",
        "02_bad_header.pub": "skipped_corrupt",
        "03_engine_fail.pub": "failed",
        "04_engine_timeout.pub": "timeout",
        "05_healthy.pub": "converted",
    }


def test_dry_run_and_no_overwrite_and_cancellation(
    tmp_path: Path, ed25519_keypair: tuple[bytes, bytes]
) -> None:
    priv_pem, pub_pem = ed25519_keypair
    token = issue_license(priv_pem, holder="Ops Org", tier="team")
    gate = LicenseGate(license_token=token, public_key=pub_pem)

    src = tmp_path / "src"
    dst = tmp_path / "dst"
    _write_valid_pub(src / "a.pub")
    _write_valid_pub(src / "b.pub")

    # Dry run creates report but zero converted PDFs and never calls engine
    engine = MockConversionEngine()
    dry_res = convert_folder(src, dst, formats=("pdf",), license_gate=gate, engine=engine, dry_run=True)
    assert dry_res.dry_run_count == 2
    assert len(engine.calls) == 0
    assert not (dst / "a.pdf").exists()
    assert (dst / REPORT_FILENAME).is_file()

    # Real run, then second run with overwrite=False skips existing files
    convert_folder(src, dst, formats=("pdf",), license_gate=gate, engine=engine)
    assert len(engine.calls) == 2
    skip_res = convert_folder(src, dst, formats=("pdf",), license_gate=gate, engine=engine, overwrite=False)
    assert skip_res.skipped_exists_count == 2
    assert len(engine.calls) == 2

    # Cancellation stops batch immediately
    cancel = threading.Event()
    cancel.set()
    cancel_res = convert_folder(src, dst, formats=("pdf",), license_gate=gate, engine=engine, cancel_event=cancel)
    assert cancel_res.cancelled is True
    assert len(cancel_res.items) == 0


def test_libreoffice_engine_isolated_profile_and_zero_temp_leaks(tmp_path: Path) -> None:
    fake_soffice = tmp_path / "soffice.exe"
    fake_soffice.write_bytes(b"stub")
    temp_root = tmp_path / "isolated_tmp"
    temp_root.mkdir()

    src_file = _write_valid_pub(tmp_path / "input" / "newsletter.pub")
    out_pdf = tmp_path / "output" / "newsletter.pdf"
    out_docx = tmp_path / "output" / "newsletter.docx"

    observed_cmds: list[list[str]] = []

    def fake_runner_success(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        observed_cmds.append(list(cmd))
        assert "--headless" in cmd
        assert any(arg.startswith("-env:UserInstallation=file://") for arg in cmd)
        convert_to = cmd[cmd.index("--convert-to") + 1]
        outdir = Path(cmd[cmd.index("--outdir") + 1])
        input_src = Path(cmd[-1])
        # Simulate direct PDF success, and two-step DOCX fallback (direct Draw->DOCX produces nothing; PDF->DOCX succeeds)
        if convert_to == "pdf":
            (outdir / f"{input_src.stem}.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
            return subprocess.CompletedProcess(cmd, 0, stdout="ok", stderr="")
        if convert_to == "docx" and any("writer_pdf_import" in a for a in cmd):
            (outdir / f"{input_src.stem}.docx").write_bytes(b"PK\x03\x04docx-content")
            return subprocess.CompletedProcess(cmd, 0, stdout="ok", stderr="")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    engine = LibreOfficeEngine(soffice_path=fake_soffice, temp_root=temp_root, runner=fake_runner_success)

    # 1. Successful PDF conversion -> zero temp leaks
    res_pdf = engine.convert(src_file, out_pdf, "pdf", timeout_seconds=30)
    assert res_pdf.success is True
    assert out_pdf.is_file()
    assert list(temp_root.iterdir()) == []

    # 2. Successful two-step DOCX conversion -> zero temp leaks
    res_docx = engine.convert(src_file, out_docx, "docx", timeout_seconds=30)
    assert res_docx.success is True
    assert out_docx.is_file()
    assert list(temp_root.iterdir()) == []

    # 3. Failure (non-zero exit code) -> zero temp leaks
    def fake_runner_fail(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="Error: corrupt stream")

    fail_engine = LibreOfficeEngine(soffice_path=fake_soffice, temp_root=temp_root, runner=fake_runner_fail)
    res_fail = fail_engine.convert(src_file, tmp_path / "output" / "fail.pdf", "pdf", timeout_seconds=10)
    assert res_fail.success is False
    assert res_fail.status == "failed"
    assert list(temp_root.iterdir()) == []

    # 4. Timeout -> zero temp leaks
    def fake_runner_timeout(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=5)

    timeout_engine = LibreOfficeEngine(soffice_path=fake_soffice, temp_root=temp_root, runner=fake_runner_timeout)
    res_to = timeout_engine.convert(src_file, tmp_path / "output" / "to.pdf", "pdf", timeout_seconds=5)
    assert res_to.success is False
    assert res_to.status == "timeout"
    assert list(temp_root.iterdir()) == []


# ---------------------------------------------------------------------------
# 5. CLI Subcommands, Flags & Exit Codes
# ---------------------------------------------------------------------------


def test_cli_convert_trial_and_licensed_and_inspect(
    tmp_path: Path,
    ed25519_keypair: tuple[bytes, bytes],
    capsys: pytest.CaptureFixture[str],
) -> None:
    priv_pem, pub_pem = ed25519_keypair
    src = tmp_path / "cli_in"
    for i in range(4):
        _write_valid_pub(src / f"pub_{i}.pub")

    # 1. Free Trial PDF conversion via CLI -> 3 converted, 1 trial-capped
    dst_trial = tmp_path / "cli_out_trial"
    code = cli.main(
        ["convert", str(src), str(dst_trial), "--format", "pdf", "--json"],
        engine=MockConversionEngine(),
        public_key=pub_pem,
    )
    assert code == cli.EXIT_OK
    payload = json.loads(capsys.readouterr().out)
    assert payload["converted"] == 3
    assert payload["skipped_trial_limit"] == 1
    assert payload["license_mode"] == "trial"

    # 2. Free Trial requesting DOCX -> exit code 2 (license error)
    code_docx = cli.main(
        ["convert", str(src), str(tmp_path / "cli_docx"), "--format", "docx", "--json"],
        engine=MockConversionEngine(),
        public_key=pub_pem,
    )
    assert code_docx == cli.EXIT_LICENSE_ERROR
    err_payload = json.loads(capsys.readouterr().out)
    assert err_payload["error_code"] == "license_required_format"

    # 3. Free Trial passing --batch -> exit code 2 (license error)
    code_batch = cli.main(
        ["convert", str(src), str(tmp_path / "cli_batch"), "--format", "pdf", "--batch", "--json"],
        engine=MockConversionEngine(),
        public_key=pub_pem,
    )
    assert code_batch == cli.EXIT_LICENSE_ERROR
    batch_err = json.loads(capsys.readouterr().out)
    assert batch_err["error_code"] == "license_required_cli_batch"

    # 4. Licensed CLI multi-format --batch conversion -> all 4 files x 3 formats = 12 outputs
    token = issue_license(priv_pem, holder="Regional School District", tier="agency")
    lic_file = tmp_path / "district.key"
    lic_file.write_text(token, encoding="utf-8")

    dst_lic = tmp_path / "cli_out_licensed"
    code_lic = cli.main(
        [
            "convert",
            str(src),
            str(dst_lic),
            "--format",
            "pdf,docx,pptx",
            "--license",
            str(lic_file),
            "--batch",
            "--json",
        ],
        engine=MockConversionEngine(),
        public_key=pub_pem,
    )
    assert code_lic == cli.EXIT_OK
    lic_payload = json.loads(capsys.readouterr().out)
    assert lic_payload["license_mode"] == "licensed"
    assert lic_payload["license_tier"] == "agency"
    assert lic_payload["converted"] == 12
    assert lic_payload["skipped_trial_limit"] == 0

    # 5. inspect-license (valid vs invalid)
    code_inspect_ok = cli.main(
        ["inspect-license", "--license", str(lic_file), "--json"],
        public_key=pub_pem,
    )
    assert code_inspect_ok == cli.EXIT_OK
    inspect_data = json.loads(capsys.readouterr().out)
    assert inspect_data["valid"] is True
    assert inspect_data["tier"] == "agency"
    assert inspect_data["holder"] == "Regional School District"

    code_inspect_bad = cli.main(
        ["inspect-license", "--license", "vd_pub_v1.tampered.bad", "--json"],
        public_key=pub_pem,
    )
    assert code_inspect_bad == cli.EXIT_LICENSE_ERROR
    bad_data = json.loads(capsys.readouterr().out)
    assert bad_data["valid"] is False


# ---------------------------------------------------------------------------
# 6. Desktop GUI Theme & Honest Copy Verification
# ---------------------------------------------------------------------------


def test_gui_palette_and_honest_banners(ed25519_keypair: tuple[bytes, bytes]) -> None:
    # Verify exact Deep Sovereign Pine & Brushed Silver palette values
    assert app_gui.THEME["bg_primary"] == "#081B14"
    assert app_gui.THEME["bg_surface"] == "#103226"
    assert app_gui.THEME["border"] == "#2E5A44"
    assert app_gui.THEME["accent"] == "#34D399"
    assert app_gui.THEME["text_secondary"] == "#D4DCE0"
    assert app_gui.THEME["text_primary"] == "#F6F8F7"

    # Verify honest offline LibreOffice + DOCX/PPTX fidelity claims
    notice_lower = app_gui.HONEST_FIDELITY_NOTICE.lower()
    assert "libreoffice" in notice_lower
    assert "zero files uploaded" in notice_lower
    assert "docx" in notice_lower and "pptx" in notice_lower
    assert "complexity" in notice_lower

    # Verify Free Trial vs Licensed banner text
    trial_banner = app_gui.build_license_banner_text(LicenseGate().get_claims())
    assert "first 3 .pub files to PDF" in trial_banner

    priv_pem, pub_pem = ed25519_keypair
    tok = issue_license(priv_pem, holder="Civic Library", tier="solo")
    lic_claims = verify_license(tok, pub_pem)
    lic_banner = app_gui.build_license_banner_text(lic_claims)
    assert "Solo" in lic_banner
    assert "Civic Library" in lic_banner
    assert "Perpetual" in lic_banner


# ---------------------------------------------------------------------------
# 7. Microsoft Publisher Oct 2026 EOL Migration Audit Report
# ---------------------------------------------------------------------------


def test_eol_migration_audit_report_html_and_cli(
    tmp_path: Path,
    ed25519_keypair: tuple[bytes, bytes],
    capsys: pytest.CaptureFixture[str],
) -> None:
    priv_pem, pub_pem = ed25519_keypair
    token = issue_license(priv_pem, holder="Audit District", tier="team")
    gate = LicenseGate(license_token=token, public_key=pub_pem)

    src = tmp_path / "pub_audit_src"
    dst = tmp_path / "pub_audit_out"

    # File 1: 4 pages, 9 frames, PNG + JPEG embedded media, Calibri + Agency FB + Arial fonts
    png_stub = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDRfake-pngIEND\xaeB`\x82"
    jpg_stub = b"\xff\xd8\xff\xe0fake-jpeg\xff\xd9"
    _write_valid_pub(
        src / "2026" / "brochure.pub",
        body=(
            b"PAGES=4 FRAMES=9 Quill CONTENTS Calibri Agency FB Arial "
            + png_stub
            + jpg_stub
        ),
    )

    # File 2: UTF-16LE font name ("Cambria") + GIF + 2 pages
    gif_stub = b"GIF89a\x01\x00\x01\x00\x00\x00;"
    _write_valid_pub(
        src / "newsletter.pub",
        body=(
            b"PAGES=2 FRAMES=5 "
            + "Cambria".encode("utf-16-le")
            + b" "
            + gif_stub
        ),
    )

    # File 3: Corrupt 0-byte file
    (src / "broken.pub").parent.mkdir(parents=True, exist_ok=True)
    (src / "broken.pub").write_bytes(b"")

    # Run conversion first
    batch_res = convert_folder(src, dst, formats=("pdf",), license_gate=gate, engine=MockConversionEngine())
    assert batch_res.converted_count == 2
    assert batch_res.skipped_corrupt_count == 1

    # Inspect individual file directly
    single = inspect_pub_file(src / "2026" / "brochure.pub")
    assert single.valid_ole2 is True
    assert single.page_count == 4
    assert single.frame_count == 9
    assert single.media_count == 2
    assert {m.media_type for m in single.embedded_media} == {"PNG", "JPEG"}
    assert "Calibri" in single.fonts_detected
    assert "Agency FB" in single.fonts_detected
    assert {mf.font for mf in single.missing_font_fallbacks} == {"Calibri", "Agency FB"}

    # Build combined executive audit
    summary = build_migration_audit(src, batch_result=batch_res)
    assert summary.title == REPORT_TITLE == "Microsoft Publisher Oct 2026 EOL Migration Audit Report"
    assert summary.total_files == 3
    assert summary.valid_files == 2
    assert summary.corrupt_files == 1
    assert summary.total_pages == 6
    assert summary.total_frames == 14
    assert summary.total_embedded_media == 3
    assert summary.media_by_type == {"GIF": 1, "JPEG": 1, "PNG": 1}
    assert {mf.font for mf in summary.missing_font_fallbacks} == {"Calibri", "Agency FB", "Cambria"}
    assert summary.status_counts == {"converted": 2, "skipped_corrupt": 1}

    audit_html_path = write_audit_report(dst / "eol-audit.html", summary)
    html_text = audit_html_path.read_text(encoding="utf-8")
    assert "Microsoft Publisher Oct 2026 EOL Migration Audit Report" in html_text
    assert "2026/brochure.pub" in html_text
    assert "Carlito" in html_text  # Calibri fallback
    assert "Caladea" in html_text  # Cambria fallback
    assert "Liberation Sans Narrow" in html_text  # Agency FB fallback
    assert "converted" in html_text
    assert "skipped_corrupt" in html_text
    assert "<script src=" not in html_text.lower()
    assert "VergeDocs" in html_text

    # Test CLI `audit` subcommand and `convert --audit-html`
    cli_html = tmp_path / "cli_audit.html"
    rc_audit = cli.main(["audit", str(src), "--out", str(cli_html), "--json"])
    assert rc_audit == cli.EXIT_OK
    audit_json = json.loads(capsys.readouterr().out)
    assert audit_json["totals"]["total_pages"] == 6
    assert cli_html.is_file()

    cli_conv_html = tmp_path / "conv_audit.html"
    rc_conv = cli.main(
        [
            "convert",
            str(src),
            str(tmp_path / "cli_dst"),
            "--format",
            "pdf",
            "--license",
            token,
            "--audit-html",
            str(cli_conv_html),
            "--json",
        ],
        engine=MockConversionEngine(),
        public_key=pub_pem,
    )
    assert rc_conv == cli.EXIT_OK
    conv_json = json.loads(capsys.readouterr().out)
    assert conv_json["audit_html_path"] == str(cli_conv_html)
    assert cli_conv_html.is_file()


# ---------------------------------------------------------------------------
# 8. Pure-Python Offline Fallback (No LibreOffice), Unified Key & MSIX Store Mode
# ---------------------------------------------------------------------------


def test_pure_python_offline_pub_fallback_pdf_docx_pptx_without_libreoffice(
    tmp_path: Path,
    ed25519_keypair: tuple[bytes, bytes],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zipfile
    import converter as conv_mod
    from license_gate import DEFAULT_PUBLIC_KEY_B64, default_license_store_path

    assert DEFAULT_PUBLIC_KEY_B64 == "J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM"
    store_p = default_license_store_path()
    assert store_p.name == "publisher-rescue.lic"
    assert store_p.parent.name == "VergeDocs"

    # Simulate clean Microsoft Store certification VM where LibreOffice is NOT installed
    monkeypatch.setattr(conv_mod, "find_libreoffice", lambda _p=None: None)

    priv_pem, pub_pem = ed25519_keypair
    token = issue_license(priv_pem, holder="Clean VM Tester", tier="solo")
    gate = LicenseGate(license_token=token, public_key=pub_pem)

    src = tmp_path / "pub_src"
    dst = tmp_path / "pub_out"
    utf16_story = "Quarterly Community Newsletter 2026\r\nAnnual budget town hall on Thursday.".encode("utf-16-le")
    png_stub = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDRfakeIEND\xaeB`\x82"
    _write_valid_pub(src / "town_hall.pub", body=b"PAGES=2 Quill CONTENTS " + utf16_story + png_stub)

    engine = LibreOfficeEngine()
    assert engine.resolve_executable() is None
    assert engine.name == "builtin-offline-extractor"

    result = convert_folder(src, dst, formats=("pdf", "docx", "pptx"), license_gate=gate, engine=engine)
    assert result.discovered_files == 1
    assert result.converted_count == 3
    assert result.failed_count == 0
    assert result.report_path is not None and result.report_path.is_file()

    # Verify real PDF 1.4 output
    pdf_bytes = (dst / "town_hall.pdf").read_bytes()
    assert pdf_bytes.startswith(b"%PDF-1.4")
    assert b"xref" in pdf_bytes
    assert b"%%EOF" in pdf_bytes
    assert b"Quarterly Community Newsletter 2026" in pdf_bytes

    # Verify real OOXML .docx ZIP output
    docx_path = dst / "town_hall.docx"
    with zipfile.ZipFile(docx_path, "r") as zf:
        assert zf.testzip() is None
        names = set(zf.namelist())
        assert {"[Content_Types].xml", "_rels/.rels", "word/document.xml"} <= names
        doc_xml = zf.read("word/document.xml").decode("utf-8")
        assert "Quarterly Community Newsletter 2026" in doc_xml
        assert "Annual budget town hall on Thursday." in doc_xml

    # Verify real OOXML .pptx ZIP output
    pptx_path = dst / "town_hall.pptx"
    with zipfile.ZipFile(pptx_path, "r") as zf:
        assert zf.testzip() is None
        names = set(zf.namelist())
        assert {"[Content_Types].xml", "_rels/.rels", "ppt/presentation.xml", "ppt/slides/slide1.xml"} <= names
        slide_xml = zf.read("ppt/slides/slide1.xml").decode("utf-8")
        assert "Quarterly Community Newsletter 2026" in slide_xml


def test_msix_store_unlock_and_zero_arg_plus_file_arg_cli_launch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sys
    import types
    from unittest import mock

    import license_gate as lg
    from license_gate import is_msix_packaged

    # QA-CRIT-03: VERGEDOCS_MSIX_STORE=1 is UI-only in pytest and NEVER grants paid claims!
    monkeypatch.setenv("VERGEDOCS_MSIX_STORE", "1")
    assert is_msix_packaged() is True
    unverified_claims = LicenseGate().get_claims()
    assert unverified_claims.is_licensed is False
    assert unverified_claims.max_files == 3
    assert unverified_claims.allowed_formats == ("pdf",)

    # Authenticated Windows StoreContext (active, non-trial inside real MSIX) unlocks paid Store tier
    class _ActiveStoreLicense:
        is_active = True
        is_trial = False
        expiration_date = None

    class _ActiveStoreContext:
        @staticmethod
        def get_default():
            return _ActiveStoreContext()

        async def get_app_license_async(self):
            return _ActiveStoreLicense()

    fake_store_mod = types.ModuleType("winrt.windows.services.store")
    fake_store_mod.StoreContext = _ActiveStoreContext  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "winrt", types.ModuleType("winrt"))
    monkeypatch.setitem(sys.modules, "winrt.windows", types.ModuleType("winrt.windows"))
    monkeypatch.setitem(sys.modules, "winrt.windows.services", types.ModuleType("winrt.windows.services"))
    monkeypatch.setitem(sys.modules, "winrt.windows.services.store", fake_store_mod)

    with mock.patch.object(lg, "_get_win32_package_full_name", return_value="VergeDocs.PublisherRescue_1.0.0.0_x64__8wekyb3d8bbwe"):
        claims = LicenseGate().get_claims()
    assert claims.is_licensed is True
    assert claims.tier == "store"
    assert claims.max_files is None
    assert claims.allowed_formats == ("pdf", "docx", "pptx")
    banner = app_gui.build_license_banner_text(claims)
    assert "vergedocs.com" not in banner.lower()
    assert "Microsoft Store" in banner

    # Zero-arg and 1-file-arg CLI launches invoke launch_gui cleanly (no rc=2)
    calls: list[Path | None] = []

    def _fake_launch_gui(*, engine=None, public_key=None, initial_path=None) -> None:
        _ = (engine, public_key)
        calls.append(initial_path)

    monkeypatch.setattr(app_gui, "launch_gui", _fake_launch_gui)
    sample_pub = _write_valid_pub(tmp_path / "brochure.pub")

    assert cli.main([]) == cli.EXIT_OK
    assert cli.main([str(sample_pub)]) == cli.EXIT_OK
    assert calls == [None, sample_pub]


# ---------------------------------------------------------------------------
# 9. Pass 2B Regression Tests (C4 Closure, H4 Stored CLI License, H1 OOXML/OLE2)
# ---------------------------------------------------------------------------


def test_gui_worker_error_closure_fires_without_nameerror(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """C4 regression: deferred root.after(0, ...) callbacks must bind exc message eagerly."""
    import converter as conv_mod

    src = tmp_path / "src"
    dst = tmp_path / "dst"
    _write_valid_pub(src / "sample.pub")

    scheduled_callbacks: list[object] = []
    handled_errors: list[str] = []

    class _FakeVar:
        def __init__(self, val: object) -> None:
            self._val = val

        def get(self) -> object:
            return self._val

        def set(self, val: object) -> None:
            self._val = val

    class _FakeWidget:
        def configure(self, **_kwargs: object) -> None:
            return None

    class _FakeRoot:
        def after(self, _delay: int, fn: object) -> None:
            scheduled_callbacks.append(fn)

    app = object.__new__(app_gui.PublisherRescueApp)
    app.root = _FakeRoot()
    app.gate = LicenseGate()
    app.engine = MockConversionEngine()
    app._cancel_event = threading.Event()
    app._worker_thread = None
    app._last_output_dir = None
    app.input_var = _FakeVar(str(src))
    app.output_var = _FakeVar(str(dst))
    app.format_var = _FakeVar("docx")  # Trial mode -> raises LicenseError
    app.dry_run_var = _FakeVar(False)
    app.status_var = _FakeVar("")
    app.convert_btn = _FakeWidget()
    app.cancel_btn = _FakeWidget()
    app.open_output_btn = _FakeWidget()
    app.progress = _FakeWidget()
    app._append_log = lambda _line: None  # type: ignore[method-assign]
    app._handle_worker_error = lambda msg: handled_errors.append(msg)  # type: ignore[method-assign]

    # Case 1: LicenseError in worker thread (runs after except block exits)
    app._start_conversion()
    assert app._worker_thread is not None
    app._worker_thread.join(timeout=5)
    assert scheduled_callbacks, "Expected root.after callback for LicenseError"
    for cb in list(scheduled_callbacks):
        cb()  # Must not raise NameError: free variable 'exc' referenced before assignment
    assert len(handled_errors) == 1
    assert handled_errors[0].startswith("License required:")

    # Case 2: Generic Exception in worker thread
    scheduled_callbacks.clear()
    handled_errors.clear()
    app.format_var = _FakeVar("pdf")

    def _boom(*_args: object, **_kwargs: object) -> object:
        raise RuntimeError("simulated disk full")

    monkeypatch.setattr(app_gui, "convert_folder", _boom)
    app._start_conversion()
    assert app._worker_thread is not None
    app._worker_thread.join(timeout=5)
    assert scheduled_callbacks, "Expected root.after callback for RuntimeError"
    for cb in list(scheduled_callbacks):
        cb()
    assert handled_errors == ["Conversion error: simulated disk full"]

    # Truthful PDF output label check
    gui_src = Path(app_gui.__file__).read_text(encoding="utf-8")
    assert "PDF (Offline Extract — uses LibreOffice if installed)" in gui_src
    assert "PDF (Archival Layout)" not in gui_src
    _ = conv_mod


def test_cli_honors_stored_license_from_gui_activation(
    tmp_path: Path,
    ed25519_keypair: tuple[bytes, bytes],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """H4 regression: CLI convert & inspect-license must auto-load stored GUI license."""
    priv_pem, pub_pem = ed25519_keypair
    fake_appdata = tmp_path / "localappdata"
    monkeypatch.setenv("LOCALAPPDATA", str(fake_appdata))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(fake_appdata))
    monkeypatch.delenv("VERGEDOCS_MSIX_STORE", raising=False)
    monkeypatch.delenv("VERGEDOCS_PUB_LICENSE", raising=False)

    token = issue_license(priv_pem, holder="Stored GUI Buyer", tier="team")
    gui_gate = LicenseGate(public_key=pub_pem, use_stored_license=True)
    gui_gate.activate_token(token, persist=True)

    # inspect-license without --license picks up stored key
    rc_inspect = cli.main(["inspect-license", "--json"], public_key=pub_pem)
    assert rc_inspect == cli.EXIT_OK
    inspect_out = json.loads(capsys.readouterr().out)
    assert inspect_out["valid"] is True
    assert inspect_out["is_licensed"] is True
    assert inspect_out["tier"] == "team"
    assert inspect_out["holder"] == "Stored GUI Buyer"

    # convert --batch --format docx without --license unlocks via stored key
    src = tmp_path / "src_stored"
    dst = tmp_path / "dst_stored"
    for idx in range(4):
        _write_valid_pub(src / f"file_{idx}.pub")
    rc_conv = cli.main(
        ["convert", str(src), str(dst), "--format", "docx", "--batch", "--json"],
        engine=MockConversionEngine(),
        public_key=pub_pem,
    )
    assert rc_conv == cli.EXIT_OK
    conv_out = json.loads(capsys.readouterr().out)
    assert conv_out["license_mode"] == "licensed"
    assert conv_out["converted"] == 4


def _build_synthetic_ole2_nested(streams_spec: list[tuple[str, bytes]]) -> bytes:
    """Build a valid minimal OLE2 CFBF container with nested storages and same-named leaf streams."""
    import struct

    sector_size = 512
    nostream = 0xFFFFFFFF
    endofchain = 0xFFFFFFFE
    freesect = 0xFFFFFFFF
    fatsect = 0xFFFFFFFD

    # Allocate data sectors starting at sector 2 (sector 0 = FAT, sector 1 = Directory)
    sectors: list[bytes] = []
    # Placeholder for sector 0 (FAT) and sector 1 (Directory)
    fat: list[int] = [fatsect, endofchain]
    next_sec = 2

    def _alloc_stream_data(payload: bytes) -> int:
        nonlocal next_sec
        if not payload:
            return endofchain
        start = next_sec
        num_s = (len(payload) + sector_size - 1) // sector_size
        padded = payload.ljust(num_s * sector_size, b"\x00")
        for i in range(num_s):
            sectors.append(padded[i * sector_size : (i + 1) * sector_size])
            cur_id = next_sec
            next_sec += 1
            fat.append(cur_id + 1 if i + 1 < num_s else endofchain)
        return start

    # Build directory tree nodes:
    # 0: Root Entry (child -> 1)
    # 1: Quill (storage, child -> 2, right -> 4)
    # 2: QuillSub (storage, child -> 3)
    # 3: CONTENTS (stream under Quill/QuillSub)
    # 4: AltStorage (storage, child -> 5)
    # 5: CONTENTS (stream under AltStorage)
    s1_bytes = streams_spec[0][1]
    s2_bytes = streams_spec[1][1]
    s1_start = _alloc_stream_data(s1_bytes)
    s2_start = _alloc_stream_data(s2_bytes)

    def _dir_entry(
        name: str,
        obj_type: int,
        left: int = nostream,
        right: int = nostream,
        child: int = nostream,
        start_sec: int = 0,
        size: int = 0,
    ) -> bytes:
        raw_name = (name + "\x00").encode("utf-16-le")
        name_field = raw_name.ljust(64, b"\x00")
        buf = bytearray(128)
        buf[0:64] = name_field
        struct.pack_into("<H", buf, 64, len(raw_name))
        buf[66] = obj_type
        buf[67] = 1  # black
        struct.pack_into("<III", buf, 68, left, right, child)
        struct.pack_into("<I", buf, 116, start_sec)
        struct.pack_into("<Q", buf, 120, size)
        return bytes(buf)

    dir_entries = [
        _dir_entry("Root Entry", 5, child=1, start_sec=endofchain, size=0),
        _dir_entry("Quill", 1, right=4, child=2),
        _dir_entry("QuillSub", 1, child=3),
        _dir_entry("CONTENTS", 2, start_sec=s1_start, size=len(s1_bytes)),
        _dir_entry("AltStorage", 1, child=5),
        _dir_entry("CONTENTS", 2, start_sec=s2_start, size=len(s2_bytes)),
    ]
    dir_raw = b"".join(dir_entries)
    dir_num_sec = (len(dir_raw) + sector_size - 1) // sector_size
    dir_padded = dir_raw.ljust(dir_num_sec * sector_size, b"\x00")

    # Directory occupies sector 1 (plus extra sector if > 4 entries -> chain sector 1 -> next_sec)
    dir_sector_list = [dir_padded[0:sector_size]]
    if dir_num_sec > 1:
        extra_dir_sec = next_sec
        fat[1] = extra_dir_sec
        for i in range(1, dir_num_sec):
            sectors.append(dir_padded[i * sector_size : (i + 1) * sector_size])
            cur_id = next_sec
            next_sec += 1
            fat.append(cur_id + 1 if i + 1 < dir_num_sec else endofchain)

    fat_padded = fat + [freesect] * ((sector_size // 4) - len(fat))
    fat_sector = struct.pack(f"<{sector_size // 4}I", *fat_padded[: sector_size // 4])

    header = bytearray(sector_size)
    header[0:8] = OLE2_MAGIC
    struct.pack_into("<HH", header, 24, 0x003E, 0x0003)  # minor, major v3
    struct.pack_into("<HHH", header, 28, 0xFFFE, 9, 6)  # byte order, 512B sector, 64B mini
    struct.pack_into("<I", header, 44, 1)  # num FAT sectors
    struct.pack_into("<I", header, 48, 1)  # first dir sector = 1
    struct.pack_into("<I", header, 56, 4096)  # mini cutoff (we use regular streams >= 4096 or no mini stream)
    struct.pack_into("<I", header, 60, endofchain)  # first mini FAT
    struct.pack_into("<I", header, 68, endofchain)  # first DIFAT
    struct.pack_into("<I", header, 72, 0)
    difat_arr = [0] + [freesect] * 108
    struct.pack_into("<109I", header, 76, *difat_arr)

    return bytes(header) + fat_sector + dir_sector_list[0] + b"".join(sectors)


def test_pure_python_pptx_ecma376_xml_sanitization_and_ole2_full_paths(tmp_path: Path) -> None:
    """H1 regression: ECMA-376 PPTX parts, XML control-char stripping, full OLE2 paths, BMP Unicode, clean PDF."""
    import xml.etree.ElementTree as ET
    import zipfile
    from converter import (
        PurePythonPubEngine,
        _parse_ole2_cfbf_streams,
        extract_pub_document,
    )

    story_1 = (
        "Annual Café Review — “Smart Quotes” & Bob’s Update • Item 1\r\n"
        "Control\x00\x07\x0b\x0c\x1b\x1fPayload Preserved Safely\r\n"
        "Calibri\r\nWINSPOOL\r\nEscherDelayStm\r\nNe00:\r\n"
    ).encode("utf-16-le").ljust(4096, b"\x00")
    story_2 = (
        "Secondary Storage Narrative From Nested AltStorage Stream\r\n"
        + "\r\n".join(f"Paragraph Line Number {i:04d} For Long Archive" for i in range(1, 310))
    ).encode("utf-16-le")
    if len(story_2) < 4096:
        story_2 = story_2.ljust(4096, b"\x00")

    ole2_bytes = _build_synthetic_ole2_nested([("s1", story_1), ("s2", story_2)])
    streams = _parse_ole2_cfbf_streams(ole2_bytes)
    assert "Quill/QuillSub/CONTENTS" in streams
    assert "AltStorage/CONTENTS" in streams
    assert streams["Quill/QuillSub/CONTENTS"] != streams["AltStorage/CONTENTS"]

    pub_file = tmp_path / "nested_unicode.pub"
    pub_file.write_bytes(ole2_bytes)

    doc = extract_pub_document(pub_file)
    joined = "\n".join(doc.paragraphs)
    assert "Annual Café Review — “Smart Quotes” & Bob’s Update • Item 1" in joined
    assert "Secondary Storage Narrative From Nested AltStorage Stream" in joined
    assert "Paragraph Line Number 0305 For Long Archive" in joined  # > 250 lines preserved
    # Common Publisher noise stripped
    assert all(p.lower() not in {"calibri", "winspool", "escherdelaystm", "ne00:"} for p in doc.paragraphs)

    engine = PurePythonPubEngine()
    pdf_out = tmp_path / "out.pdf"
    docx_out = tmp_path / "out.docx"
    pptx_out = tmp_path / "out.pptx"
    assert engine.convert(pub_file, pdf_out, "pdf").success is True
    assert engine.convert(pub_file, docx_out, "docx").success is True
    assert engine.convert(pub_file, pptx_out, "pptx").success is True

    # PDF must NOT contain internal "OLE2 streams:" debug line and must normalize smart punctuation cleanly
    pdf_bytes = pdf_out.read_bytes()
    assert b"OLE2 streams:" not in pdf_bytes
    assert b'Annual Caf\xe9 Review -- "Smart Quotes" & Bob\'s Update * Item 1' in pdf_bytes

    # Every XML and RELS file inside DOCX must parse cleanly with ElementTree (no illegal control chars)
    with zipfile.ZipFile(docx_out, "r") as zf:
        for member in zf.namelist():
            if member.endswith((".xml", ".rels")):
                ET.fromstring(zf.read(member))

    # Every XML and RELS file inside PPTX must parse cleanly AND include full ECMA-376 master/layout/theme parts
    with zipfile.ZipFile(pptx_out, "r") as zf:
        names = set(zf.namelist())
        required_ecma376 = {
            "[Content_Types].xml",
            "_rels/.rels",
            "ppt/presentation.xml",
            "ppt/_rels/presentation.xml.rels",
            "ppt/slideMasters/slideMaster1.xml",
            "ppt/slideMasters/_rels/slideMaster1.xml.rels",
            "ppt/slideLayouts/slideLayout1.xml",
            "ppt/slideLayouts/_rels/slideLayout1.xml.rels",
            "ppt/theme/theme1.xml",
            "ppt/slides/slide1.xml",
            "ppt/slides/_rels/slide1.xml.rels",
        }
        assert required_ecma376 <= names

        for member in names:
            if member.endswith((".xml", ".rels")):
                ET.fromstring(zf.read(member))

        ct_xml = zf.read("[Content_Types].xml").decode("utf-8")
        assert "/ppt/slideMasters/slideMaster1.xml" in ct_xml
        assert "/ppt/slideLayouts/slideLayout1.xml" in ct_xml
        assert "/ppt/theme/theme1.xml" in ct_xml

        pres_xml = zf.read("ppt/presentation.xml").decode("utf-8")
        assert "sldMasterIdLst" in pres_xml

        slide1_xml = zf.read("ppt/slides/slide1.xml").decode("utf-8")
        assert 'prstGeom prst="rect"' in slide1_xml

        slide1_rels = zf.read("ppt/slides/_rels/slide1.xml.rels").decode("utf-8")
        assert "../slideLayouts/slideLayout1.xml" in slide1_rels


def test_gui_generate_eol_audit_report_button_and_method(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pass 3B H3 regression: GUI wires 'Generate EOL Audit Report (.html)' and writes the HTML audit."""
    src = tmp_path / "pub_gui_audit_src"
    dst = tmp_path / "pub_gui_audit_out"
    png_stub = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDRfakeIEND\xaeB`\x82"
    _write_valid_pub(
        src / "Q4" / "newsletter.pub",
        body=b"PAGES=3 FRAMES=6 Quill CONTENTS Calibri " + png_stub,
    )

    class _FakeVar:
        def __init__(self, val: object) -> None:
            self._val = val

        def get(self) -> object:
            return self._val

        def set(self, val: object) -> None:
            self._val = val

    class _FakeWidget:
        def __init__(self) -> None:
            self.configs: list[dict[str, object]] = []

        def configure(self, **kwargs: object) -> None:
            self.configs.append(kwargs)

    class _FakeMessageBox:
        def __init__(self) -> None:
            self.warnings: list[tuple[str, str]] = []
            self.errors: list[tuple[str, str]] = []

        def showwarning(self, title: str, msg: str) -> None:
            self.warnings.append((title, msg))

        def showerror(self, title: str, msg: str) -> None:
            self.errors.append((title, msg))

    opened_uris: list[str] = []
    monkeypatch.setattr(app_gui.webbrowser, "open", lambda uri: opened_uris.append(uri) or True)

    logs: list[str] = []
    mbox = _FakeMessageBox()
    app = object.__new__(app_gui.PublisherRescueApp)
    app._messagebox = mbox
    app._last_batch_result = None
    app._last_output_dir = None
    app._last_audit_path = None
    app.input_var = _FakeVar(str(src))
    app.output_var = _FakeVar(str(dst))
    app.status_var = _FakeVar("")
    app.open_output_btn = _FakeWidget()
    app._append_log = lambda line: logs.append(line)  # type: ignore[method-assign]

    report_path = app._generate_audit_report(open_in_browser=True)
    assert report_path is not None
    assert report_path == dst / "migration-audit-report.html"
    assert report_path.is_file()
    assert app._last_audit_path == report_path
    assert app._last_output_dir == dst
    assert mbox.warnings == []
    assert mbox.errors == []
    assert len(opened_uris) == 1
    assert opened_uris[0].startswith("file:///")
    assert any("EOL Audit Report saved" in line for line in logs)

    html_out = report_path.read_text(encoding="utf-8")
    assert "Microsoft Publisher Oct 2026 EOL Migration Audit Report" in html_out
    assert "Q4/newsletter.pub" in html_out
    assert "Calibri" in html_out
    assert "Carlito" in html_out

    # Empty source path warns cleanly without writing
    app.input_var = _FakeVar("")
    assert app._generate_audit_report(open_in_browser=False) is None
    assert len(mbox.warnings) == 1

    # Verify button label exists in GUI source
    gui_src = Path(app_gui.__file__).read_text(encoding="utf-8")
    assert "Generate EOL Audit Report (.html)" in gui_src
