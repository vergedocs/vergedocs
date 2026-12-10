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
    from license_gate import is_msix_packaged

    # MSIX Store mode unlocks all formats & removes external paywall URLs (Policy 10.8)
    monkeypatch.setenv("VERGEDOCS_MSIX_STORE", "1")
    assert is_msix_packaged() is True
    claims = LicenseGate().get_claims()
    assert claims.is_licensed is True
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
