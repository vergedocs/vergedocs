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

from server import SAMPLE_SPECS, create_server  # noqa: E402


@pytest.fixture(scope="module")
def suite_server():
    server = create_server(host="127.0.0.1", port=0, quiet_logs=True)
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
    assert "$79/yr Solo" in html
    assert "$199/yr 5-Seat Team" in html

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
