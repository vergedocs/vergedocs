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
    yield ("127.0.0.1", port, server.csrf_token)
    server.shutdown()
    server.server_close()
    thread.join(timeout=3)


def _request(
    host_port: tuple[str, int] | tuple[str, int, str],
    method: str,
    path: str,
    *,
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
    send_csrf: bool = True,
) -> tuple[int, dict[str, str], bytes]:
    host, port = host_port[0], host_port[1]
    csrf_token = host_port[2] if len(host_port) >= 3 else None
    conn = http.client.HTTPConnection(host, port, timeout=10)
    try:
        req_headers = dict(headers or {})
        if send_csrf and csrf_token and "X-VergeDocs-CSRF" not in req_headers:
            if method.upper() == "POST" or path.split("?", 1)[0] == "/api/autoload":
                req_headers["X-VergeDocs-CSRF"] = csrf_token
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
            ("127.0.0.1", port, tiny_server.csrf_token),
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
            ("127.0.0.1", port, srv.csrf_token),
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

        st_a, _, raw_a = _request(("127.0.0.1", port, srv.csrf_token), "GET", "/api/autoload")
        assert st_a == 200
        adata = json.loads(raw_a)
        assert adata["status"] == "ok"
        assert adata["filename"] == "construction_schedule.xer"
        assert adata["format"] == "xer"

        # QA-CRIT-03: VERGEDOCS_MSIX_STORE=1 enables Policy 10.1.1 & 10.8 UI rendering in pytest
        # while NEVER granting paid claims without authenticated Windows StoreContext verification!
        monkeypatch.setenv("VERGEDOCS_MSIX_STORE", "1")
        assert is_msix_packaged() is True

        # Server-rendered index.html in Store mode has ZERO FOUC of pricing, .pub, Airgap, Top-8, or IRS 1099
        st_root, _, raw_root = _request(("127.0.0.1", port), "GET", "/")
        assert st_root == 200
        store_html = raw_root.decode("utf-8")
        assert 'data-store-mode="1"' in store_html
        assert "7 Formats" in store_html
        assert "VergeDocs Studio" in store_html
        assert ".msg" in store_html
        assert "$29 Solo" not in store_html
        assert "$79 5-Seat Team" not in store_html
        assert "VergeDocs Airgap" not in store_html
        assert 'data-format-id="pub"' not in store_html
        assert "IRS <strong>1099</strong>" not in store_html
        assert "Top-8" not in store_html

        st_lic, _, raw_lic = _request(("127.0.0.1", port), "GET", "/api/license")
        assert st_lic == 200
        lic_data = json.loads(raw_lic)
        assert lic_data["license"]["is_licensed"] is False
        assert lic_data["license"]["msix_store"] is False

        st_fmt, _, raw_fmt = _request(("127.0.0.1", port), "GET", "/api/formats")
        fmt_payload = json.loads(raw_fmt)
        fmt_ids = {g["id"] for g in fmt_payload["top8_formats"]}
        assert "pub" not in fmt_ids
        engine_ids = {e["format"] for e in fmt_payload["engine_formats"]}
        assert "pub" not in engine_ids and "fire" not in engine_ids
        reg_ids = {r["format"] for r in fmt_payload["registry_summary"]["formats"]}
        assert "pub" not in reg_ids and "fire" not in reg_ids

        st_reg, _, raw_reg = _request(("127.0.0.1", port), "GET", "/api/registry")
        assert st_reg == 200
        reg_only_ids = {r["format"] for r in json.loads(raw_reg)["formats"]}
        assert "pub" not in reg_only_ids and "fire" not in reg_only_ids

        st_smp, _, raw_smp = _request(("127.0.0.1", port), "GET", "/api/samples")
        smp_ids = {s["id"] for s in json.loads(raw_smp)["samples"]}
        assert "irs-fire-1099" not in smp_ids

        # Backend Policy 10.1.1 guard: /api/samples/irs-fire-1099 returns 404 in Store mode
        st_fire, _, _ = _request(("127.0.0.1", port), "GET", "/api/samples/irs-fire-1099")
        assert st_fire == 404
        st_fire_post, _, _ = _request(
            ("127.0.0.1", port, srv.csrf_token),
            "POST",
            "/api/preview",
            body=json.dumps({"sample": "irs-fire-1099"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        assert st_fire_post == 404
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(timeout=3)

    # Zero-arg and 1-file-path-arg launch exit cleanly with rc=0 (never rc=2)
    monkeypatch.setenv("VERGEDOCS_NO_BROWSER", "1")
    monkeypatch.setenv("VERGEDOCS_AUTO_EXIT_MS", "150")
    assert suite_server_mod.main([]) == 0
    assert suite_server_mod.main([str(sample_xer)]) == 0


def test_suite_csrf_host_origin_csp_and_msg_extension(suite_server: tuple[str, int, str]) -> None:
    """C5 & M1 regression: Host/Origin/CSRF enforcement, CSP/X-Frame-Options, All Formats & .msg."""
    host, port, csrf = suite_server

    def _raw_req(method: str, path: str, headers: dict[str, str], body: bytes = b"") -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection(host, port, timeout=5)
        try:
            conn.putrequest(method, path, skip_host=True)
            for k, v in headers.items():
                conn.putheader(k, v)
            if body:
                conn.putheader("Content-Length", str(len(body)))
            conn.endheaders(body)
            resp = conn.getresponse()
            return resp.status, {k.lower(): v for k, v in resp.getheaders()}, resp.read()
        finally:
            conn.close()

    # Security headers + desktop rail label + .msg support
    st, hdrs, raw_html = _raw_req("GET", "/", {"Host": f"127.0.0.1:{port}"})
    assert st == 200
    assert hdrs["x-frame-options"] == "DENY"
    assert hdrs["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in hdrs["content-security-policy"]
    assert "script-src 'self'" in hdrs["content-security-policy"]
    html = raw_html.decode("utf-8")
    assert csrf in html
    assert "All Formats" in html
    assert "Top-8" not in html
    assert ".msg" in html

    # pst-msg format group includes .msg
    st_f, _, raw_f = _request(suite_server, "GET", "/api/formats")
    assert st_f == 200
    pst_grp = next(g for g in json.loads(raw_f)["top8_formats"] if g["id"] == "pst-msg")
    assert ".msg" in pst_grp["extensions"]

    # Bad / missing Host rejected with 403
    assert _raw_req("GET", "/api/health", {"Host": f"rebind.attacker:{port}"})[0] == 403
    assert _raw_req("GET", "/api/health", {})[0] == 403

    # Cross-origin and Origin: null rejected with 403
    assert _raw_req(
        "POST",
        "/api/preview",
        {
            "Host": f"127.0.0.1:{port}",
            "Origin": "https://evil.example",
            "X-VergeDocs-CSRF": csrf,
            "Content-Type": "application/json",
        },
        b'{"sample":"construction-schedule"}',
    )[0] == 403
    assert _raw_req(
        "POST",
        "/api/preview",
        {
            "Host": f"127.0.0.1:{port}",
            "Origin": "null",
            "X-VergeDocs-CSRF": csrf,
            "Content-Type": "application/json",
        },
        b'{"sample":"construction-schedule"}',
    )[0] == 403

    # Missing CSRF rejected with 403 on POST /api/preview, POST /api/license, and GET /api/autoload
    assert _request(suite_server, "POST", "/api/preview", body=b"{}", headers={"Content-Type": "application/json"}, send_csrf=False)[0] == 403
    assert _request(suite_server, "POST", "/api/license", body=b"{}", headers={"Content-Type": "application/json"}, send_csrf=False)[0] == 403
    assert _request(suite_server, "GET", "/api/autoload", send_csrf=False)[0] == 403


def test_suite_license_tiers_and_seats_validation() -> None:
    """M6 regression: remove orphan 'enterprise' tier and reject bool/negative/non-int seats."""
    import base64
    from cryptography.hazmat.primitives import serialization
    from license_gate import TOKEN_PREFIX, VALID_TIERS

    assert VALID_TIERS == frozenset({"solo", "team"})
    priv_pem, pub_pem = generate_keypair()

    with pytest.raises(SuiteLicenseError) as exc_ent:
        issue_license(priv_pem, holder="BigCo", tier="enterprise")
    assert exc_ent.value.code == "license_invalid_tier"

    for bad_seats in (True, False, 0, -3, "5"):
        with pytest.raises(SuiteLicenseError) as exc_s:
            issue_license(priv_pem, holder="Org", tier="solo", seats=bad_seats)  # type: ignore[arg-type]
        assert exc_s.value.code == "license_malformed"

    # Manually sign a payload containing boolean or negative seats -> verify_license must reject cleanly
    priv = serialization.load_pem_private_key(priv_pem, password=None)
    for bad_val in (True, -1, 0, "five"):
        payload = {
            "product": "suite",
            "license_id": "VD-BAD-SEATS",
            "holder": "Bad Seats Org",
            "email": "",
            "tier": "solo",
            "seats": bad_val,
            "issued_at": "2026-12-01T00:00:00Z",
            "expires_at": None,
        }
        p_b64 = base64.urlsafe_b64encode(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).rstrip(b"=").decode("ascii")
        sig = priv.sign(f"{TOKEN_PREFIX}.{p_b64}".encode("ascii"))  # type: ignore[union-attr]
        sig_b64 = base64.urlsafe_b64encode(sig).rstrip(b"=").decode("ascii")
        with pytest.raises(SuiteLicenseError) as exc_v:
            verify_license(f"{TOKEN_PREFIX}.{p_b64}.{sig_b64}", public_key=pub_pem)
        assert exc_v.value.code == "license_malformed"


def test_store_mode_rejects_pub_and_fire_in_preview_and_autoload_and_brands_studio(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pass 3B H1 regression: Store mode must reject .pub/.fire/.1099/FIRE-.txt in /api/preview & /api/autoload and brand API payloads as VergeDocs Studio."""
    monkeypatch.setenv("VERGEDOCS_MSIX_STORE", "1")

    fire_bytes = (CORPUS_DIR / "irs_fire_1099.txt").read_bytes()
    xer_bytes = (CORPUS_DIR / "construction_schedule.xer").read_bytes()
    pub_bytes = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 512

    # 1. Server with allowed .xer autoload file -> 200 with product == "VergeDocs Studio"
    srv = create_server(
        host="127.0.0.1",
        port=0,
        quiet_logs=True,
        autoload_file=CORPUS_DIR / "construction_schedule.xer",
        store_path=tmp_path / "studio.lic",
    )
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        hp = ("127.0.0.1", port, srv.csrf_token)

        # Allowed endpoints all report "VergeDocs Studio"
        st_auto, _, raw_auto = _request(hp, "GET", "/api/autoload")
        assert st_auto == 200
        assert json.loads(raw_auto)["product"] == "VergeDocs Studio"

        st_smp, _, raw_smp = _request(hp, "GET", "/api/samples/construction-schedule")
        assert st_smp == 200
        assert json.loads(raw_smp)["product"] == "VergeDocs Studio"

        st_reg, _, raw_reg = _request(hp, "GET", "/api/registry")
        assert st_reg == 200
        assert json.loads(raw_reg)["product"] == "VergeDocs Studio"

        st_fmt, _, raw_fmt = _request(hp, "GET", "/api/formats")
        assert st_fmt == 200
        fmt_data = json.loads(raw_fmt)
        assert fmt_data["product"] == "VergeDocs Studio"
        assert fmt_data["registry_summary"]["product"] == "VergeDocs Studio"

        # Allowed upload via POST /api/preview reports "VergeDocs Studio"
        ctype_xer, body_xer = _build_multipart("schedule.xer", xer_bytes)
        st_ok, _, raw_ok = _request(hp, "POST", "/api/preview", body=body_xer, headers={"Content-Type": ctype_xer})
        assert st_ok == 200
        assert json.loads(raw_ok)["product"] == "VergeDocs Studio"

        # Excluded payloads rejected with HTTP 400 + format_excluded_in_store_edition
        excluded_cases = [
            ("brochure.pub", pub_bytes, "VergeDocs Publisher Rescue", "pub"),
            ("filing.fire", fire_bytes, "VergeDocs 1099 IRIS Converter", "fire"),
            ("filing.1099", fire_bytes, "VergeDocs 1099 IRIS Converter", "fire"),
            ("irs_fire_1099.txt", fire_bytes, "VergeDocs 1099 IRIS Converter", "fire"),
        ]
        for fname, payload_bytes, expected_app, expected_fmt in excluded_cases:
            ctype, body = _build_multipart(fname, payload_bytes)
            st, _, raw = _request(hp, "POST", "/api/preview", body=body, headers={"Content-Type": ctype})
            assert st == 400, f"Expected 400 for {fname} in Store mode, got {st}: {raw!r}"
            err_body = json.loads(raw)
            assert err_body["status"] == "error"
            assert err_body["error"]["code"] == "format_excluded_in_store_edition"
            assert expected_app in err_body["error"]["message"]
            assert err_body["error"]["details"]["format"] == expected_fmt
            assert err_body["error"]["details"]["dedicated_app"] == expected_app
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(timeout=3)

    # 2. GET /api/autoload must ALSO reject .pub and FIRE-shaped .txt in Store mode
    pub_file = tmp_path / "legacy_flyer.pub"
    pub_file.write_bytes(pub_bytes)
    fire_txt = tmp_path / "tax_2026.txt"
    fire_txt.write_bytes(fire_bytes)

    for excluded_path, expected_app in [
        (pub_file, "VergeDocs Publisher Rescue"),
        (fire_txt, "VergeDocs 1099 IRIS Converter"),
    ]:
        srv_ex = create_server(
            host="127.0.0.1",
            port=0,
            quiet_logs=True,
            autoload_file=excluded_path,
            store_path=tmp_path / "studio2.lic",
        )
        t_ex = threading.Thread(target=srv_ex.serve_forever, daemon=True)
        t_ex.start()
        try:
            st_ex, _, raw_ex = _request(
                ("127.0.0.1", srv_ex.server_address[1], srv_ex.csrf_token),
                "GET",
                "/api/autoload",
            )
            assert st_ex == 400
            err = json.loads(raw_ex)
            assert err["error"]["code"] == "format_excluded_in_store_edition"
            assert expected_app in err["error"]["message"]
        finally:
            srv_ex.shutdown()
            srv_ex.server_close()
            t_ex.join(timeout=3)
