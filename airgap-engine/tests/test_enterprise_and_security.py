"""Enterprise Features & Security Test Suite for VergeDocs Airgap.

Covers:
  1. Redactor engine profiles (off, strict, hipaa, tax_1099), deterministic
     indexed placeholders, Luhn credit-card validation, and audit counts.
  2. Table-preserving token-aware semantic chunker (never splits Markdown
     tables mid-row, repeats headers, preserves section_path & provenance metadata,
     supports max_tokens & overlap_tokens).
  3. Deepened extractors: .vsdx Mermaid flowchart TD generation, .mpp WBS/task IDs/
     durations/predecessors, .pst/.msg Bates SHA-256 chain-of-custody & header
     normalization, .pub/.mdb/.accdb/.wpd structured tables & metadata.
  4. HTTP server enterprise & security endpoints:
     - POST /v1/extract with redact & chunk_max_tokens / chunk_overlap_tokens
     - Async batch jobs: POST /v1/jobs (ZIP & JSON) + GET /v1/jobs/{job_id}
     - GET /metrics (Prometheus text exposition format)
     - Structured JSON audit logs (zero PII / document text / filenames)
     - Zip-bomb, path-traversal, malformed-header, oversized-payload, unsupported-
       media-type, and XSS-in-filename safety.

Copyright (c) 2026 VergeDocs — https://vergedocs.com
"""

from __future__ import annotations

import base64
import builtins
import hashlib
import http.client
import io
import json
import sys
import threading
import time
import zipfile
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

ENGINE_DIR = Path(__file__).resolve().parent.parent
TESTS_DIR = Path(__file__).resolve().parent
for p in (str(ENGINE_DIR), str(TESTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import chunker  # noqa: E402
import extractors  # noqa: E402
import license_manager  # noqa: E402
import redactor  # noqa: E402
import server  # noqa: E402
from test_airgap import (  # noqa: E402
    _build_ole2_summary_info,
    build_ole2_compound_file,
    build_sample_access,
    build_sample_irs_fire,
    build_sample_pst,
    build_sample_pub,
    build_sample_vsdx,
    build_sample_wpd,
    build_sample_xer,
)


def _zip_bytes(entries: list[tuple[str, bytes, int]]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data, ctype in entries:
            info = zipfile.ZipInfo(filename=name, date_time=(2026, 12, 1, 12, 0, 0))
            info.compress_type = ctype
            zf.writestr(info, data)
    return buf.getvalue()


@pytest.fixture()
def live_airgap_server():
    priv_pem, pub_pem = license_manager.generate_keypair()
    token = license_manager.issue_license(
        priv_pem, org="Enterprise Security Test", tier="sovereign", max_cores=8
    )
    lm = license_manager.LicenseManager(license_token=token, public_key=pub_pem, eval_mode=False)
    srv = server.create_server("127.0.0.1", 0, license_manager=lm, max_bytes=2 * 1024 * 1024, quiet_logs=True)
    port = srv.server_address[1]
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        yield srv, port
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=3)


def _http_req(
    port: int,
    method: str,
    path: str,
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        raw = resp.read()
        hdrs = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, hdrs, raw
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 1. Redactor Profiles & Deterministic Placeholders
# ---------------------------------------------------------------------------


def test_redactor_profiles_deterministic_indexed_placeholders_and_audit() -> None:
    sample = (
        "SSN: 123-45-6789 and repeat 123-45-6789; second SSN 234-56-7890.\n"
        "EIN: 12-3456789; TIN: 000000101; Masked: ***-**-7777.\n"
        "Email: Alice.Smith@northwind.example (cc alice.smith@northwind.example).\n"
        "Phone: (602) 555-0142; Card: 4111-1111-1111-1111; FakeCard: 4111-1111-1111-1112.\n"
        "DOB: 1985-04-12; MRN: MRN-88412; IP: 10.20.30.40.\n"
    )

    # Off profile leaves text intact
    off_txt, off_audit = redactor.redact_text(sample, profile="off")
    assert off_txt == sample
    assert off_audit["total_redactions"] == 0
    assert off_audit["by_type"] == {}

    # Strict profile redacts all supported types with deterministic reuse
    strict_txt, strict_audit = redactor.redact_text(sample, profile="strict")
    assert "[SSN_1]" in strict_txt
    assert "[SSN_2]" in strict_txt
    assert strict_txt.count("[SSN_1]") == 2
    assert "123-45-6789" not in strict_txt
    assert "[EIN_1]" in strict_txt
    assert "[TIN_1]" in strict_txt
    assert "[EMAIL_1]" in strict_txt
    assert strict_txt.count("[EMAIL_1]") == 2
    assert "[PHONE_1]" in strict_txt
    assert "[CC_1]" in strict_txt
    # Luhn-invalid card must not be falsely tagged as CC
    assert "4111-1111-1111-1112" in strict_txt
    assert "[DOB_1]" in strict_txt
    assert "[MRN_1]" in strict_txt
    assert "[IP_1]" in strict_txt
    assert strict_audit["total_redactions"] == sum(strict_audit["by_type"].values())
    assert strict_audit["by_type"]["SSN"] == 3

    # HIPAA profile keeps EIN/TIN if unlabeled but redacts SSN/DOB/MRN/EMAIL/PHONE/CC/IP
    hipaa_txt, hipaa_audit = redactor.redact_text(sample, profile="hipaa")
    assert "[SSN_1]" in hipaa_txt
    assert "[MRN_1]" in hipaa_txt
    assert "[DOB_1]" in hipaa_txt
    assert "12-3456789" in hipaa_txt
    assert hipaa_audit["profile"] == "hipaa"

    # Tax 1099 profile targets SSN/EIN/TIN/EMAIL/PHONE/CC, leaves IP/DOB/MRN
    tax_txt, tax_audit = redactor.redact_text(sample, profile="tax_1099")
    assert "[TIN_1]" in tax_txt
    assert "[EIN_1]" in tax_txt
    assert "[SSN_1]" in tax_txt
    assert "10.20.30.40" in tax_txt
    assert tax_audit["profile"] == "tax_1099"

    with pytest.raises(redactor.RedactionError):
        redactor.validate_profile("unknown_profile")


# ---------------------------------------------------------------------------
# 2. Table-Preserving Token-Aware Semantic Chunker
# ---------------------------------------------------------------------------


def test_chunker_preserves_tables_never_splits_mid_row_and_tracks_hierarchy() -> None:
    rows = "\n".join(f"| R-{i:03d} | Northwind Asset {i} | ${1000 + i}.00 |" for i in range(1, 31))
    md = (
        "# Master Audit Report\n\n"
        "## Page 1\n\n"
        "Introductory compliance paragraph explaining the asset schedule and verification controls.\n\n"
        "### Asset Table\n\n"
        "| ID | Asset Name | Value |\n"
        "| --- | --- | --- |\n"
        f"{rows}\n\n"
        "## Page 2\n\n"
        "### Findings\n\n"
        "First sentence of findings. Second sentence confirms zero drift. Third sentence closes section.\n"
    )

    chunks = chunker.chunk_markdown(md, max_tokens=90, overlap_tokens=15)
    assert len(chunks) >= 4

    table_chunks = [c for c in chunks if c["metadata"]["has_table"]]
    assert len(table_chunks) >= 2
    for tc in table_chunks:
        lines = [ln for ln in tc["text"].splitlines() if ln.strip()]
        # Every split table chunk starts with full header + separator and complete rows
        assert lines[0] == "| ID | Asset Name | Value |"
        assert lines[1] == "| --- | --- | --- |"
        for row_ln in lines[2:]:
            assert row_ln.startswith("| R-") and row_ln.endswith("|")
        assert tc["section"] == "Asset Table"
        assert tc["section_path"] == ["Master Audit Report", "Page 1", "Asset Table"]
        assert tc["metadata"]["page"] == 1
        assert tc["metadata"]["row_start"] is not None
        assert tc["metadata"]["row_end"] >= tc["metadata"]["row_start"]

    # Check Page 2 hierarchy preserved
    findings_chunks = [c for c in chunks if c["section"] == "Findings"]
    assert findings_chunks
    assert findings_chunks[0]["section_path"] == ["Master Audit Report", "Page 2", "Findings"]
    assert findings_chunks[0]["metadata"]["page"] == 2


# ---------------------------------------------------------------------------
# 3. Deepened Extractors (.vsdx Mermaid, .mpp, .pst/.msg, .pub/.mdb/.wpd)
# ---------------------------------------------------------------------------


def test_vsdx_generates_valid_mermaid_flowchart() -> None:
    res = extractors.extract_document(build_sample_vsdx(), filename="arch.vsdx")
    assert "mermaid_diagram" in res
    mermaid = res["mermaid_diagram"]
    assert mermaid.startswith("flowchart TD")
    assert "Internal API Gateway" in mermaid
    assert "VergeDocs Airgap Node" in mermaid
    assert "-->|\"mTLS 1.3\"|" in mermaid
    assert "```mermaid\nflowchart TD" in res["markdown"]


def test_mpp_deepened_wbs_durations_and_predecessors() -> None:
    summary = _build_ole2_summary_info({2: "Grid Upgrade", 4: "PMO", 18: "Microsoft Project"})
    task_blob = (
        b"\x00\x00"
        + "1.1 Site Prep [T-101] Duration: 5d".encode("utf-16-le")
        + b"\x00\x00"
        + "1.1.1 Soil Testing [T-102] Duration: 3d Pred: 1.1FS".encode("utf-16-le")
        + b"\x00\x00"
    )
    cons_blob = b"\x00\x00" + "1.1.1 <- 1.1 (FS +8h)".encode("utf-16-le") + b"\x00\x00"
    mpp_bytes = build_ole2_compound_file(
        {
            "\x05SummaryInformation": summary,
            "Props14": b"\x01\x00\x00\x00" + "Rev 1".encode("utf-16-le"),
            "TBkndTask/VarData": task_blob,
            "TBkndCons/VarData": cons_blob,
        },
        use_minifat=True,
    )
    with mock.patch("extractors.shutil.which", return_value=None):
        res = extractors.extract_document(mpp_bytes, filename="grid.mpp")
    meta = res["metadata"]
    assert meta["wbs_hierarchy_count"] >= 2
    assert meta["predecessor_count"] >= 1
    assert meta["durations_detected"] >= 2
    assert meta["task_ids_detected"] >= 2
    table_names = {t["name"] for t in res["tables"]}
    assert {"wbs_hierarchy", "tasks", "predecessors"}.issubset(table_names)


def test_pst_and_msg_bates_sha256_custody_and_header_normalization() -> None:
    with mock.patch("extractors.shutil.which", return_value=None):
        pst_res = extractors.extract_document(build_sample_pst(), filename="custody.pst")
    custody = pst_res["metadata"]["chain_of_custody"]
    assert custody["custody_hash_algorithm"] == "SHA-256"
    assert custody["record_count"] == 2
    rec1, rec2 = custody["records"]
    assert rec1["bates_id"] == "PST-000001"
    assert rec2["bates_id"] == "PST-000002"
    # Verify chain link math deterministically
    expected_chain1 = hashlib.sha256(
        f"{custody['container_sha256']}:PST-000001:{rec1['message_sha256']}".encode("utf-8")
    ).hexdigest()
    assert rec1["chain_of_custody_sha256"] == expected_chain1
    assert rec2["prev_chain_sha256"] == rec1["chain_of_custody_sha256"]

    # Outlook .msg MAPI container with folded header normalization
    msg_bytes = build_ole2_compound_file(
        {
            "__substg1.0_0037001F": "Folded \r\n\t Subject Line".encode("utf-16-le"),
            "__substg1.0_0C1A001F": "Jane   Doe".encode("utf-16-le"),
            "__substg1.0_0C1F001F": "jane@northwind.example".encode("utf-16-le"),
            "__substg1.0_0E04001F": "audit@acme.example".encode("utf-16-le"),
            "__substg1.0_1000001F": "Custody message body.".encode("utf-16-le"),
            "__attach_version1.0_#00000000/__substg1.0_3707001F": "evidence.txt".encode("utf-16-le"),
            "__attach_version1.0_#00000000/__substg1.0_37010102": b"evidence-bytes",
        },
        use_minifat=True,
    )
    msg_res = extractors.extract_document(msg_bytes, filename="evidence.msg")
    assert msg_res["format"] == "msg"
    assert msg_res["metadata"]["headers"]["subject"] == "Folded Subject Line"
    assert msg_res["metadata"]["bates_id"] == "MSG-000001"
    assert msg_res["metadata"]["attachment_count"] == 1
    assert msg_res["metadata"]["chain_of_custody"]["custody_hash_algorithm"] == "SHA-256"


def test_pub_mdb_wpd_deepened_tables_and_metadata() -> None:
    with mock.patch("extractors.shutil.which", return_value=None):
        pub = extractors.extract_document(build_sample_pub(), filename="b.pub")
        assert pub["metadata"]["word_count"] > 0
        assert any(t["name"] == "document_summary" for t in pub["tables"])

        mdb = extractors.extract_document(build_sample_access(ace=False), filename="d.mdb")
        assert mdb["metadata"]["table_schema_count"] >= 1
        assert any(t["name"] == "table_schemas" for t in mdb["tables"])

        wpd = extractors.extract_document(build_sample_wpd(), filename="f.wpd")
        assert wpd["metadata"]["word_count"] > 0
        assert wpd["metadata"]["format_packet_count"] >= 1
        assert any(t["name"] == "document_statistics" for t in wpd["tables"])


# ---------------------------------------------------------------------------
# 4. HTTP Server: Redact, Chunking, Async Batch Jobs, Metrics, Audit Logs & OWASP
# ---------------------------------------------------------------------------


def test_http_extract_with_redact_and_chunk_tokens_and_json_audit_logs(
    live_airgap_server: tuple[server.VergeDocsAirgapServer, int],
) -> None:
    srv, port = live_airgap_server
    srv.quiet_logs = False

    fire_bytes = build_sample_irs_fire()
    captured = io.StringIO()
    with mock.patch("sys.stderr", captured):
        st, hdrs, raw = _http_req(
            port,
            "POST",
            "/v1/extract?redact=tax_1099&chunk_max_tokens=120&chunk_overlap_tokens=15&unmask_tin=1",
            body=fire_bytes,
            headers={
                "Content-Type": "application/octet-stream",
                "X-Filename": "SENSITIVE_PAYROLL_1099.fire",
                "Content-Length": str(len(fire_bytes)),
            },
        )
        # Wait briefly for the server handler thread to emit its post-response JSON audit log
        # before restoring sys.stderr (prevents client/server thread scheduling race on CI).
        deadline = time.monotonic() + 1.5
        while not captured.getvalue().strip() and time.monotonic() < deadline:
            time.sleep(0.01)
    assert st == 200
    assert hdrs.get("x-content-type-options") == "nosniff"
    data = json.loads(raw.decode("utf-8"))
    assert data["redaction"]["profile"] == "tax_1099"
    assert data["redaction"]["total_redactions"] >= 1
    assert "555-66-7777" not in data["markdown"]
    assert "taxops@example.com" not in json.dumps(data)
    assert data["metadata"]["transmitter"]["contact_email"] == "[EMAIL_1]"
    assert "[SSN_1]" in data["markdown"]
    assert all("section_path" in c and "token_count" in c for c in data["chunks"])

    # Structured JSON audit log check: valid JSON, zero PII, zero filenames
    log_lines = [ln for ln in captured.getvalue().splitlines() if ln.strip()]
    assert len(log_lines) >= 1
    audit_obj = json.loads(log_lines[-1])
    assert audit_obj["event"] == "http_audit"
    assert audit_obj["path"] == "/v1/extract"
    assert audit_obj["status"] == 200
    assert "SENSITIVE_PAYROLL_1099" not in captured.getvalue()
    assert "555-66-7777" not in captured.getvalue()
    assert "JANE DOE" not in captured.getvalue()


def test_async_batch_jobs_zip_and_json_and_prometheus_metrics(
    live_airgap_server: tuple[server.VergeDocsAirgapServer, int],
) -> None:
    _srv, port = live_airgap_server

    # 1. Submit ZIP batch job
    zip_payload = _zip_bytes(
        [
            ("docs/schedule.xer", build_sample_xer(), zipfile.ZIP_DEFLATED),
            ("docs/diagram.vsdx", build_sample_vsdx(), zipfile.ZIP_DEFLATED),
            ("docs/metrics.csv", b"name,email\nAlice,alice@northwind.example\n", zipfile.ZIP_DEFLATED),
        ]
    )
    st, _, raw = _http_req(
        port,
        "POST",
        "/v1/jobs?redact=strict",
        body=zip_payload,
        headers={
            "Content-Type": "application/zip",
            "Content-Length": str(len(zip_payload)),
        },
    )
    assert st == 202
    job_resp = json.loads(raw.decode("utf-8"))
    job_id = job_resp["job_id"]
    assert job_resp["file_count"] == 3

    # Poll GET /v1/jobs/{job_id}
    final_job: dict[str, Any] = {}
    for _ in range(50):
        jst, _, jraw = _http_req(port, "GET", f"/v1/jobs/{job_id}")
        assert jst == 200
        final_job = json.loads(jraw.decode("utf-8"))
        if final_job["job_status"] in ("completed", "partial", "failed"):
            break
        time.sleep(0.05)

    assert final_job["job_status"] == "completed"
    assert final_job["completed_count"] == 3
    assert final_job["failed_count"] == 0
    csv_entry = next(r for r in final_job["results"] if r["filename"] == "docs/metrics.csv")
    assert "[EMAIL_1]" in csv_entry["markdown"]
    assert "alice@northwind.example" not in csv_entry["markdown"]

    # 2. Submit JSON batch job
    json_payload = json.dumps(
        {
            "redact": "off",
            "chunk_max_tokens": 128,
            "files": [
                {"filename": "a.csv", "content_text": "k,v\nx,1\n"},
                {"filename": "b.xer", "content_base64": base64.b64encode(build_sample_xer()).decode("ascii")},
            ],
        }
    ).encode("utf-8")
    st2, _, raw2 = _http_req(
        port,
        "POST",
        "/v1/jobs",
        body=json_payload,
        headers={"Content-Type": "application/json", "Content-Length": str(len(json_payload))},
    )
    assert st2 == 202
    job_id2 = json.loads(raw2.decode("utf-8"))["job_id"]
    for _ in range(50):
        _, _, jraw2 = _http_req(port, "GET", f"/v1/jobs/{job_id2}")
        j2 = json.loads(jraw2.decode("utf-8"))
        if j2["job_status"] == "completed":
            break
        time.sleep(0.05)
    assert j2["completed_count"] == 2

    # 3. Verify GET /metrics Prometheus exposition format
    mst, mhdrs, mraw = _http_req(port, "GET", "/metrics")
    assert mst == 200
    assert "text/plain" in mhdrs.get("content-type", "")
    mtext = mraw.decode("utf-8")
    assert "vergedocs_airgap_requests_total" in mtext
    assert "vergedocs_airgap_bytes_processed_total" in mtext
    assert "vergedocs_airgap_jobs_completed_total" in mtext
    assert "vergedocs_airgap_redactions_total" in mtext
    assert "vergedocs_airgap_request_duration_ms_bucket" in mtext


def test_security_zip_bomb_path_traversal_oversized_and_xss_safety(
    live_airgap_server: tuple[server.VergeDocsAirgapServer, int],
) -> None:
    _srv, port = live_airgap_server

    # 1. Path traversal in ZIP archive -> 400 path_traversal_detected
    trav_zip = _zip_bytes([("../../etc/passwd", b"root:x:0:0\n", zipfile.ZIP_DEFLATED)])
    st, _, raw = _http_req(
        port,
        "POST",
        "/v1/jobs",
        body=trav_zip,
        headers={"Content-Type": "application/zip", "Content-Length": str(len(trav_zip))},
    )
    assert st == 400
    assert json.loads(raw)["error"]["code"] == "path_traversal_detected"

    # 2. Path traversal in JSON batch filename -> 400
    trav_json = json.dumps({"files": [{"filename": "../secret.csv", "content_text": "a,b\n1,2\n"}]}).encode("utf-8")
    st_j, _, raw_j = _http_req(
        port,
        "POST",
        "/v1/jobs",
        body=trav_json,
        headers={"Content-Type": "application/json", "Content-Length": str(len(trav_json))},
    )
    assert st_j == 400
    assert json.loads(raw_j)["error"]["code"] == "path_traversal_detected"

    # 3. Zip bomb (high compression ratio) in /v1/jobs -> 422 zip_bomb_detected
    bomb_zip = _zip_bytes([("bomb.csv", b"0" * (1024 * 1024), zipfile.ZIP_DEFLATED)])
    st_b, _, raw_b = _http_req(
        port,
        "POST",
        "/v1/jobs",
        body=bomb_zip,
        headers={"Content-Type": "application/zip", "Content-Length": str(len(bomb_zip))},
    )
    assert st_b == 422
    assert json.loads(raw_b)["error"]["code"] == "zip_bomb_detected"

    # 4. Zip too many entries -> 422
    many_zip = _zip_bytes([(f"f{i}.csv", b"a,b\n1,2\n", zipfile.ZIP_DEFLATED) for i in range(205)])
    st_m, _, raw_m = _http_req(
        port,
        "POST",
        "/v1/jobs",
        body=many_zip,
        headers={"Content-Type": "application/zip", "Content-Length": str(len(many_zip))},
    )
    assert st_m == 422
    assert json.loads(raw_m)["error"]["code"] == "zip_too_many_entries"

    # 5. Oversized payload -> 413 payload_too_large (server configured with 2 MiB max_bytes)
    oversized_len = 2 * 1024 * 1024 + 10
    conn_o = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn_o.putrequest("POST", "/v1/extract")
        conn_o.putheader("Content-Type", "application/octet-stream")
        conn_o.putheader("X-Filename", "big.csv")
        conn_o.putheader("Content-Length", str(oversized_len))
        conn_o.endheaders()
        resp_o = conn_o.getresponse()
        raw_o = resp_o.read()
        st_o = resp_o.status
    finally:
        conn_o.close()
    assert st_o == 413
    assert json.loads(raw_o)["error"]["code"] == "payload_too_large"

    # 6. Unsupported Media Type on /v1/jobs -> 415
    st_u, _, raw_u = _http_req(
        port,
        "POST",
        "/v1/jobs",
        body=b"<xml/>",
        headers={"Content-Type": "application/xml", "Content-Length": "6"},
    )
    assert st_u == 415
    assert json.loads(raw_u)["error"]["code"] == "unsupported_media_type"

    # 7. Malformed header / Content-Length -> 400
    st_cl, _, raw_cl = _http_req(
        port,
        "POST",
        "/v1/extract",
        body=b"abc",
        headers={"Content-Type": "application/octet-stream", "Content-Length": "not_an_int"},
    )
    assert st_cl == 400
    assert json.loads(raw_cl)["error"]["code"] == "invalid_content_length"

    # 8. Invalid redact profile & chunk params -> 400
    st_rp, _, raw_rp = _http_req(
        port,
        "POST",
        "/v1/extract?redact=bogus",
        body=b"a,b\n1,2\n",
        headers={"X-Filename": "ok.csv", "Content-Length": "8"},
    )
    assert st_rp == 400
    assert json.loads(raw_rp)["error"]["code"] == "invalid_redact_profile"

    # 9. XSS-in-filename safety: JSON content-type, nosniff header, filename not reflected in error
    st_xss, xss_hdrs, raw_xss = _http_req(
        port,
        "POST",
        "/v1/extract",
        body=b"corrupt",
        headers={"X-Filename": "<script>alert(1)</script>.mpp", "Content-Length": "7"},
    )
    assert st_xss == 422
    assert xss_hdrs.get("x-content-type-options") == "nosniff"
    assert "application/json" in xss_hdrs.get("content-type", "")
    assert "<script>" not in raw_xss.decode("utf-8")


@pytest.mark.parametrize("flag_value", [None, "", "0", "false", "true", "yes"])
def test_maybe_register_aws_marketplace_is_zero_egress_noop_by_default(
    monkeypatch: pytest.MonkeyPatch, flag_value: str | None
) -> None:
    real_import = builtins.__import__

    def guarded_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name in ("boto3", "metering") or name.startswith(("boto3.", "metering.")):
            raise AssertionError(f"Unexpected import {name!r} when AWS_MARKETPLACE_METERING != '1'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    monkeypatch.setattr(
        server.importlib.util,
        "find_spec",
        lambda name: (_ for _ in ()).throw(AssertionError(f"Unexpected find_spec({name!r})")),
    )

    env: dict[str, str] = {}
    if flag_value is not None:
        env["AWS_MARKETPLACE_METERING"] = flag_value

    mock_client = mock.MagicMock()
    res = server._maybe_register_aws_marketplace(environ=env, client=mock_client)
    assert res == {"status": "disabled", "enabled": False}
    mock_client.register_usage.assert_not_called()


def test_maybe_register_aws_marketplace_opt_in_registers_and_never_crashes() -> None:
    mock_client = mock.MagicMock()
    mock_client.register_usage.return_value = {"Signature": "sig-optin-001"}

    res = server._maybe_register_aws_marketplace(
        environ={
            "AWS_MARKETPLACE_METERING": "1",
            "AWS_MARKETPLACE_PRODUCT_CODE": "vdairgap123456",
            "AWS_MARKETPLACE_PUBLIC_KEY_VERSION": "1",
        },
        client=mock_client,
    )
    assert res["status"] == "registered"
    assert res["enabled"] is True
    assert res["product_code"] == "vdairgap123456"
    mock_client.register_usage.assert_called_once_with(
        ProductCode="vdairgap123456",
        PublicKeyVersion=1,
    )

    # Missing ProductCode when enabled must return error dict safely (never raise)
    err_res = server._maybe_register_aws_marketplace(
        environ={"AWS_MARKETPLACE_METERING": "1"},
        client=mock_client,
    )
    assert err_res["status"] == "error"
    assert err_res["enabled"] is True
