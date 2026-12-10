"""Automated test suite for VergeDocs Suite (local server + /api/samples + /api/preview)."""

from __future__ import annotations

import http.client
import json
import threading
import uuid
from pathlib import Path
from typing import Any

import pytest

SUITE_DIR = Path(__file__).resolve().parent.parent
CORPUS_DIR = SUITE_DIR.parent / "benchmarks" / "corpus"

import sys

if str(SUITE_DIR) not in sys.path:
    sys.path.insert(0, str(SUITE_DIR))

from batch_export import export_directory, get_19_format_registry_summary  # noqa: E402
from license_gate import (  # noqa: E402
    TRIAL_MAX_BATCH_FILES,
    SuiteLicenseError,
    SuiteLicenseGate,
    activate_license,
    export_public_key_b64url,
    generate_keypair,
    issue_license,
    verify_license,
)
import server as suite_server_mod  # noqa: E402
from server import SAMPLE_SPECS, create_server  # noqa: E402


@pytest.fixture(scope="module")
def suite_server(tmp_path_factory: pytest.TempPathFactory):
    store = tmp_path_factory.mktemp("suite_lic") / "suite.lic"
    server = create_server(host="127.0.0.1", port=0, quiet_logs=True, store_path=store)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield ("127.0.0.1", port)
    server.shutdown()
    server.server_close()
    thread.join(timeout=3)


def _request(
    host_port: tuple[str, int],
    method: str,
    path: str,
    *,
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPConnection(host_port[0], host_port[1], timeout=10)
    try:
        req_headers = dict(headers or {})
        if body is not None and "Content-Length" not in req_headers:
            req_headers["Content-Length"] = str(len(body))
        conn.request(method, path, body=body, headers=req_headers)
        resp = conn.getresponse()
        data = resp.read()
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, resp_headers, data
    finally:
        conn.close()


def _build_multipart(filename: str, payload: bytes, fields: dict[str, str] | None = None) -> tuple[str, bytes]:
    boundary = f"vd-suite-{uuid.uuid4().hex}"
    chunks: list[bytes] = []
    for k, v in (fields or {}).items():
        chunks.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{k}"\r\n\r\n'
            f"{v}\r\n".encode("utf-8")
        )
    chunks.append(
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: application/octet-stream\r\n\r\n".encode("utf-8")
    )
    chunks.append(payload)
    chunks.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    return f"multipart/form-data; boundary={boundary}", b"".join(chunks)


def test_root_ui_and_static_assets(suite_server: tuple[str, int]) -> None:
    status, headers, body = _request(suite_server, "GET", "/")
    assert status == 200
    assert "text/html" in headers["content-type"]
    html = body.decode("utf-8")
    assert "VergeDocs Suite" in html
    assert "Load Real Enterprise Sample" in html
    assert "VergeDocs Airgap" in html
    assert "$29 Solo" in html
    assert "$79 5-Seat Team (One-Time)" in html

    for asset, expected_mime in [
        ("/static/suite.css", "text/css"),
        ("/static/suite.js", "application/javascript"),
        ("/static/vergedocs-mark.svg", "image/svg+xml"),
        ("/favicon.ico", "image/svg+xml"),
    ]:
        st, hdrs, raw = _request(suite_server, "GET", asset)
        assert st == 200, f"Asset {asset} failed with {st}"
        assert expected_mime in hdrs["content-type"]
        assert len(raw) > 50


def test_health_and_formats_endpoints(suite_server: tuple[str, int]) -> None:
    status, headers, body = _request(suite_server, "GET", "/api/health")
    assert status == 200
    assert headers["x-vergedocs-zero-retention"] == "true"
    data = json.loads(body)
    assert data["status"] == "ok"
    assert data["product"] == "VergeDocs Suite"
    assert data["zero_retention"] is True
    assert data["samples_count"] == 6

    st_f, _, body_f = _request(suite_server, "GET", "/api/formats")
    assert st_f == 200
    fdata = json.loads(body_f)
    assert fdata["status"] == "ok"
    assert len(fdata["top8_formats"]) == 8
    labels = [g["label"] for g in fdata["top8_formats"]]
    for expected in [".mpp", ".pub", ".vsdx", ".mdb", ".pst / .msg", ".xer", ".wpd", ".ods / .xps"]:
        assert expected in labels


def test_samples_catalog_and_all_sample_previews(suite_server: tuple[str, int]) -> None:
    status, _, body = _request(suite_server, "GET", "/api/samples")
    assert status == 200
    catalog = json.loads(body)
    assert catalog["status"] == "ok"
    assert catalog["samples_count"] == 6
    filenames = {s["filename"] for s in catalog["samples"]}
    assert filenames == {
        "construction_schedule.xer",
        "network_architecture.vsdx",
        "financial_ledger.ods",
        "legal_brief.rtf",
        "irs_fire_1099.txt",
        "ediscovery_thread.eml",
    }

    for sample in catalog["samples"]:
        assert sample["available"] is True
        assert sample["byte_size"] > 0
        st, hdrs, raw = _request(suite_server, "GET", f"/api/samples/{sample['id']}")
        assert st == 200, f"Sample {sample['id']} returned {st}: {raw!r}"
        assert hdrs["cache-control"] == "no-store"
        payload = json.loads(raw)
        assert payload["status"] == "ok"
        assert payload["zero_retention"] is True
        assert payload["filename"] == sample["filename"]
        assert payload["format"] == sample["format"]
        assert isinstance(payload["elapsed_ms"], (int, float))
        assert len(payload["markdown"]) > 100
        assert len(payload["tables"]) >= 1
        assert len(payload["chunks"]) >= 1


@pytest.mark.parametrize(
    ("filename", "expected_format", "min_tables"),
    [
        ("construction_schedule.xer", "xer", 4),
        ("network_architecture.vsdx", "vsdx", 3),
        ("financial_ledger.ods", "ods", 3),
        ("legal_brief.rtf", "rtf", 1),
        ("irs_fire_1099.txt", "fire", 2),
        ("ediscovery_thread.eml", "eml", 1),
    ],
)
def test_preview_multipart_upload_all_corpus_files(
    suite_server: tuple[str, int],
    filename: str,
    expected_format: str,
    min_tables: int,
) -> None:
    raw_bytes = (CORPUS_DIR / filename).read_bytes()
    ctype, body = _build_multipart(filename, raw_bytes)
    status, _, resp_body = _request(
        suite_server,
        "POST",
        "/api/preview",
        body=body,
        headers={"Content-Type": ctype},
    )
    assert status == 200
    data = json.loads(resp_body)
    assert data["status"] == "ok"
    assert data["zero_retention"] is True
    assert data["format"] == expected_format
    assert data["filename"] == filename
    assert data["byte_size"] == len(raw_bytes)
    assert len(data["tables"]) >= min_tables
    assert len(data["markdown"]) > 100
    assert len(data["chunks"]) >= 1


def test_preview_json_sample_and_raw_binary(suite_server: tuple[str, int]) -> None:
    # JSON sample loader via /api/preview
    req_body = json.dumps({"sample": "construction-schedule"}).encode("utf-8")
    status, _, resp_body = _request(
        suite_server,
        "POST",
        "/api/preview",
        body=req_body,
        headers={"Content-Type": "application/json"},
    )
    assert status == 200
    data = json.loads(resp_body)
    assert data["format"] == "xer"
    assert data["metadata"]["task_count"] == 60

    # Raw binary upload with X-Filename header
    ods_bytes = (CORPUS_DIR / "financial_ledger.ods").read_bytes()
    st_bin, _, resp_bin = _request(
        suite_server,
        "POST",
        "/api/preview",
        body=ods_bytes,
        headers={
            "Content-Type": "application/octet-stream",
            "X-Filename": "quarterly_ledger.ods",
        },
    )
    assert st_bin == 200
    bdata = json.loads(resp_bin)
    assert bdata["format"] == "ods"
    assert bdata["filename"] == "quarterly_ledger.ods"
    assert bdata["metadata"]["sheet_count"] == 3


def test_invalid_file_rejections_and_security_guards(suite_server: tuple[str, int]) -> None:
    # 1. Unsupported format (.exe with random binary)
    ctype, body = _build_multipart("installer.exe", b"MZ\x90\x00\x03\x00\x00\x00invalid-binary")
    st, _, raw = _request(suite_server, "POST", "/api/preview", body=body, headers={"Content-Type": ctype})
    assert st == 415
    err = json.loads(raw)
    assert err["status"] == "error"
    assert err["error"]["code"] == "unsupported_format"

    # 2. Corrupt VSDX archive
    ctype_bad_vsdx, body_bad_vsdx = _build_multipart("broken.vsdx", b"not-a-valid-zip-file")
    st2, _, raw2 = _request(
        suite_server, "POST", "/api/preview", body=body_bad_vsdx, headers={"Content-Type": ctype_bad_vsdx}
    )
    assert st2 == 422
    assert json.loads(raw2)["error"]["code"] == "invalid_archive"

    # 3. Malformed XER without %T/%F/%R structure
    ctype_bad_xer, body_bad_xer = _build_multipart("broken.xer", b"plain text without primavera tables")
    st3, _, raw3 = _request(
        suite_server, "POST", "/api/preview", body=body_bad_xer, headers={"Content-Type": ctype_bad_xer}
    )
    assert st3 == 422
    assert json.loads(raw3)["error"]["code"] == "parse_error"

    # 4. Empty request payload
    st4, _, raw4 = _request(
        suite_server,
        "POST",
        "/api/preview",
        body=b"",
        headers={"Content-Type": "application/octet-stream", "Content-Length": "0"},
    )
    assert st4 == 400
    assert json.loads(raw4)["error"]["code"] == "empty_payload"

    # 5. Unknown sample ID
    st5, _, raw5 = _request(suite_server, "GET", "/api/samples/nonexistent-sample")
    assert st5 == 404
    assert json.loads(raw5)["error"]["code"] == "sample_not_found"

    # 6. Static path traversal attempt
    st6, _, _ = _request(suite_server, "GET", "/static/../server.py")
    assert st6 == 404


def test_payload_size_limit_enforcement() -> None:
    tiny_server = create_server(host="127.0.0.1", port=0, max_bytes=128, quiet_logs=True)
    port = tiny_server.server_address[1]
    t = threading.Thread(target=tiny_server.serve_forever, daemon=True)
    t.start()
    try:
        st, _, raw = _request(
            ("127.0.0.1", port),
            "POST",
            "/api/preview",
            body=b"A" * 256,
            headers={"Content-Type": "application/octet-stream", "X-Filename": "oversize.xer"},
        )
        assert st == 413
        assert json.loads(raw)["error"]["code"] == "payload_too_large"
    finally:
        tiny_server.shutdown()
        tiny_server.server_close()
        t.join(timeout=3)


def test_19_format_registry_summary_and_api_endpoint(suite_server: tuple[str, int]) -> None:
    summary = get_19_format_registry_summary()
    assert summary["total_formats"] == 19
    assert summary["native_count"] == 13
    assert summary["adapter_count"] == 6
    assert len(summary["formats"]) == 19
    ext_set = {item["format"] for item in summary["formats"]}
    assert {"xer", "vsdx", "ods", "odt", "odp", "rtf", "fire", "eml", "mbox", "docx", "xlsx", "csv", "xps"} <= ext_set
    assert {"pub", "wpd", "mpp", "mdb", "accdb", "pst"} <= ext_set

    st, _, raw = _request(suite_server, "GET", "/api/registry")
    assert st == 200
    payload = json.loads(raw)
    assert payload["total_formats"] == 19
    assert payload["native_count"] == 13
    assert payload["adapter_count"] == 6

    st_fmt, _, raw_fmt = _request(suite_server, "GET", "/api/formats")
    assert st_fmt == 200
    fmt_data = json.loads(raw_fmt)
    assert fmt_data["registry_summary"]["total_formats"] == 19


def test_batch_directory_export_md_csv_json_html(tmp_path: Path) -> None:
    in_dir = tmp_path / "batch_in"
    out_dir = tmp_path / "batch_out"
    (in_dir / "schedules").mkdir(parents=True)
    (in_dir / "finance").mkdir(parents=True)

    (in_dir / "schedules" / "construction_schedule.xer").write_bytes((CORPUS_DIR / "construction_schedule.xer").read_bytes())
    (in_dir / "finance" / "financial_ledger.ods").write_bytes((CORPUS_DIR / "financial_ledger.ods").read_bytes())
    (in_dir / "legal_brief.rtf").write_bytes((CORPUS_DIR / "legal_brief.rtf").read_bytes())
    (in_dir / "unsupported.bin").write_bytes(b"\x00\x01\x02\x03")

    res = export_directory(in_dir, out_dir, formats=("md", "csv", "json", "html"))
    assert res.total_discovered == 4
    assert res.exported_count == 3
    assert res.skipped_count == 1
    assert res.error_count == 0
    assert res.registry_summary["total_formats"] == 19

    # Standalone batch artifacts exist
    assert (out_dir / "batch_summary.md").is_file()
    assert (out_dir / "batch_index.csv").is_file()
    assert (out_dir / "batch_manifest.json").is_file()
    assert (out_dir / "batch_report.html").is_file()

    # Per-file mirrored outputs exist
    assert (out_dir / "schedules" / "construction_schedule.xer.md").is_file()
    assert (out_dir / "schedules" / "construction_schedule.xer.json").is_file()
    assert (out_dir / "finance" / "financial_ledger.ods.md").is_file()

    # Check CSV index contents
    import csv as _csv
    with (out_dir / "batch_index.csv").open("r", encoding="utf-8", newline="") as fh:
        rows = list(_csv.DictReader(fh))
    assert len(rows) == 4
    by_path = {r["source_relative_path"]: r for r in rows}
    assert by_path["schedules/construction_schedule.xer"]["status"] == "exported"
    assert by_path["schedules/construction_schedule.xer"]["detected_format"] == "xer"
    assert by_path["unsupported.bin"]["status"] == "skipped_unsupported"

    # Check HTML report contents & clean-room OpSec
    html_text = (out_dir / "batch_report.html").read_text(encoding="utf-8")
    assert "VergeDocs Suite" in html_text
    assert "19-Format Extraction Registry" in html_text
    assert "construction_schedule.xer" in html_text
    assert "© 2026 VergeDocs" in html_text or "&copy; 2026 VergeDocs" in html_text
    assert "<script src=" not in html_text.lower()

    # Check JSON manifest
    manifest = json.loads((out_dir / "batch_manifest.json").read_text(encoding="utf-8"))
    assert manifest["summary"]["exported"] == 3
    assert manifest["registry_summary"]["total_formats"] == 19


def test_suite_offline_ed25519_license_activation_and_api(tmp_path: Path) -> None:
    from datetime import datetime, timedelta, timezone

    priv_pem, pub_pem = generate_keypair()
    pub_b64 = export_public_key_b64url(pub_pem)
    _, other_pub = generate_keypair()

    # Issue valid Solo & Team tokens
    solo_tok = issue_license(priv_pem, holder="Meridian Civil", email="ops@meridian.example", tier="solo")
    claims = verify_license(solo_tok, public_key=pub_b64)
    assert claims.is_licensed is True
    assert claims.tier == "solo"
    assert claims.seats == 1
    assert claims.max_batch_files is None

    # Persist activation to store_path
    store = tmp_path / "suite" / "license.key"
    activated = activate_license(solo_tok, public_key=pub_pem, store_path=store, persist=True)
    assert activated.holder == "Meridian Civil"
    assert store.is_file()

    # Tampered payload rejected
    parts = solo_tok.split(".")
    bad_payload = parts[1][:-2] + ("AA" if parts[1][-2:] != "AA" else "BB")
    with pytest.raises(SuiteLicenseError):
        verify_license(f"{parts[0]}.{bad_payload}.{parts[2]}", public_key=pub_pem)

    # Wrong public key rejected
    with pytest.raises(SuiteLicenseError) as exc_key:
        verify_license(solo_tok, public_key=other_pub)
    assert exc_key.value.code == "license_invalid_signature"

    # Expired token rejected
    past = datetime.now(timezone.utc) - timedelta(days=5)
    exp_tok = issue_license(
        priv_pem,
        holder="Expired Co",
        tier="team",
        issued_at=past - timedelta(days=30),
        expires_at=past,
    )
    with pytest.raises(SuiteLicenseError) as exc_exp:
        verify_license(exp_tok, public_key=pub_pem)
    assert exc_exp.value.code == "license_expired"

    # Evaluation cap (5 files) vs Licensed unlimited in export_directory
    in_dir = tmp_path / "cap_in"
    in_dir.mkdir()
    sample_bytes = (CORPUS_DIR / "legal_brief.rtf").read_bytes()
    for i in range(7):
        (in_dir / f"doc_{i}.rtf").write_bytes(sample_bytes)

    trial_gate = SuiteLicenseGate(public_key=pub_pem)
    res_trial = export_directory(in_dir, tmp_path / "cap_out_trial", formats=("md",), license_gate=trial_gate)
    assert res_trial.exported_count == TRIAL_MAX_BATCH_FILES == 5
    assert res_trial.skipped_count == 2

    team_tok = issue_license(priv_pem, holder="Meridian Team", tier="team")
    lic_gate = SuiteLicenseGate(license_token=team_tok, public_key=pub_pem)
    res_lic = export_directory(in_dir, tmp_path / "cap_out_lic", formats=("md",), license_gate=lic_gate)
    assert res_lic.exported_count == 7
    assert res_lic.skipped_count == 0

    # /api/license endpoint activation & restart persistence via use_stored_license=True
    srv_store = tmp_path / "persisted_suite.lic"
    srv = create_server(host="127.0.0.1", port=0, quiet_logs=True, public_key=pub_pem, store_path=srv_store)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        st0, _, raw0 = _request(("127.0.0.1", port), "GET", "/api/license")
        assert st0 == 200
        assert json.loads(raw0)["license"]["mode"] == "trial"

        st1, _, raw1 = _request(
            ("127.0.0.1", port),
            "POST",
            "/api/license",
            body=json.dumps({"license_key": team_tok, "persist": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        assert st1 == 200
        d1 = json.loads(raw1)
        assert d1["valid"] is True
        assert d1["license"]["tier"] == "team"
        assert d1["license"]["seats"] == 5
        assert srv_store.is_file()
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(timeout=3)

    # Restart server pointing at same store_path -> persisted key survives restart
    srv2 = create_server(host="127.0.0.1", port=0, quiet_logs=True, public_key=pub_pem, store_path=srv_store)
    port2 = srv2.server_address[1]
    t2 = threading.Thread(target=srv2.serve_forever, daemon=True)
    t2.start()
    try:
        st2, _, raw2 = _request(("127.0.0.1", port2), "GET", "/api/license")
        assert st2 == 200
        d2 = json.loads(raw2)
        assert d2["license"]["is_licensed"] is True
        assert d2["license"]["tier"] == "team"
    finally:
        srv2.shutdown()
        srv2.server_close()
        t2.join(timeout=3)


def test_suite_cli_commands(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    priv_pem, pub_pem = generate_keypair()
    pub_b64 = export_public_key_b64url(pub_pem)
    tok = issue_license(priv_pem, holder="CLI Test Org", tier="solo")

    rc_fmt = suite_server_mod.main(["formats"])
    assert rc_fmt == 0
    fmt_out = json.loads(capsys.readouterr().out)
    assert fmt_out["total_formats"] == 19

    rc_lic = suite_server_mod.main(["verify-license", "--key", tok, "--public-key", pub_b64])
    assert rc_lic == 0
    lic_out = json.loads(capsys.readouterr().out)
    assert lic_out["valid"] is True

    in_dir = tmp_path / "cli_in"
    out_dir = tmp_path / "cli_out"
    in_dir.mkdir()
    (in_dir / "legal_brief.rtf").write_bytes((CORPUS_DIR / "legal_brief.rtf").read_bytes())
    rc_batch = suite_server_mod.main(
        ["batch-export", str(in_dir), str(out_dir), "--formats", "md,json", "--json"]
    )
    assert rc_batch == 0
    batch_out = json.loads(capsys.readouterr().out)
    assert batch_out["summary"]["exported"] == 1
    assert (out_dir / "batch_summary.md").is_file()
    assert (out_dir / "batch_manifest.json").is_file()


def test_suite_unified_key_msix_store_mode_and_autoload(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from license_gate import DEFAULT_PUBLIC_KEY_B64, default_license_store_path, is_msix_packaged

    assert DEFAULT_PUBLIC_KEY_B64 == "J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM"
    store_p = default_license_store_path()
    assert store_p.name == "suite.lic"
    assert store_p.parent.name == "VergeDocs"

    # Autoload endpoint previews a double-clicked file in memory
    sample_xer = CORPUS_DIR / "construction_schedule.xer"
    srv = create_server(
        host="127.0.0.1",
        port=0,
        quiet_logs=True,
        autoload_file=sample_xer,
        store_path=tmp_path / "suite.lic",
    )
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        st_h, _, raw_h = _request(("127.0.0.1", port), "GET", "/api/health")
        assert st_h == 200
        hdata = json.loads(raw_h)
        assert hdata["autoload_available"] is True
        assert hdata["plans"]["solo"] == "$29 one-time"
        assert hdata["plans"]["team_5_seat"] == "$79 one-time"

        st_a, _, raw_a = _request(("127.0.0.1", port), "GET", "/api/autoload")
        assert st_a == 200
        adata = json.loads(raw_a)
        assert adata["status"] == "ok"
        assert adata["filename"] == "construction_schedule.xer"
        assert adata["format"] == "xer"

        # MSIX Store mode unlocks license + hides .pub and IRS 1099 (Policy 10.1.1 & 10.8)
        monkeypatch.setenv("VERGEDOCS_MSIX_STORE", "1")
        assert is_msix_packaged() is True

        st_lic, _, raw_lic = _request(("127.0.0.1", port), "GET", "/api/license")
        assert st_lic == 200
        lic_data = json.loads(raw_lic)
        assert lic_data["license"]["is_licensed"] is True
        assert lic_data["license"]["msix_store"] is True

        st_fmt, _, raw_fmt = _request(("127.0.0.1", port), "GET", "/api/formats")
        fmt_ids = {g["id"] for g in json.loads(raw_fmt)["top8_formats"]}
        assert "pub" not in fmt_ids

        st_smp, _, raw_smp = _request(("127.0.0.1", port), "GET", "/api/samples")
        smp_ids = {s["id"] for s in json.loads(raw_smp)["samples"]}
        assert "irs-fire-1099" not in smp_ids
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(timeout=3)

    # Zero-arg and 1-file-path-arg launch exit cleanly with rc=0 (never rc=2)
    monkeypatch.setenv("VERGEDOCS_NO_BROWSER", "1")
    monkeypatch.setenv("VERGEDOCS_AUTO_EXIT_MS", "150")
    assert suite_server_mod.main([]) == 0
    assert suite_server_mod.main([str(sample_xer)]) == 0
