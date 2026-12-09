"""Comprehensive test suite for the vergedocs Python package (SDK, CLI, and MCP server)."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any

import pytest

import vergedocs
from vergedocs import (
    ENTERPRISE_FORMATS,
    NATIVE_FORMATS,
    EnterpriseFormatError,
    UnsupportedFormatError,
    extract_document,
    extract_file,
    list_formats,
)
from vergedocs.cli import main as cli_main
from vergedocs.mcp_server import handle_jsonrpc_message

CORPUS_DIR = Path(
    os.environ.get(
        "VERGEDOCS_CORPUS_DIR",
        str(Path(__file__).resolve().parents[3] / "benchmarks" / "corpus"),
    )
)


# ---------------------------------------------------------------------------
# Synthetic helpers for formats not in the 6-file benchmark corpus
# ---------------------------------------------------------------------------


def _make_zip_bytes(entries: dict[str, str | bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in entries.items():
            zf.writestr(name, content.encode("utf-8") if isinstance(content, str) else content)
    return buf.getvalue()


def _sample_odt_bytes() -> bytes:
    content_xml = """<?xml version="1.0" encoding="UTF-8"?>
<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
  xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"
  xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0">
  <office:body>
    <office:text>
      <text:h text:outline-level="1">Compliance Memo</text:h>
      <text:p>All extraction executes locally in memory.</text:p>
      <text:list>
        <text:list-item><text:p>Zero outbound egress</text:p></text:list-item>
        <text:list-item><text:p>Deterministic chunks</text:p></text:list-item>
      </text:list>
    </office:text>
  </office:body>
</office:document-content>"""
    return _make_zip_bytes(
        {
            "mimetype": "application/vnd.oasis.opendocument.text",
            "content.xml": content_xml,
        }
    )


def _sample_odp_bytes() -> bytes:
    content_xml = """<?xml version="1.0" encoding="UTF-8"?>
<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
  xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"
  xmlns:presentation="urn:oasis:names:tc:opendocument:xmlns:presentation:1.0"
  xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">
  <office:body>
    <office:presentation>
      <draw:page draw:name="Architecture">
        <draw:frame><draw:text-box><text:p>Zero-Dependency Parser Engine</text:p></draw:text-box></draw:frame>
        <presentation:notes><draw:frame><draw:text-box><text:p>Emphasize offline guarantees.</text:p></draw:text-box></draw:frame></presentation:notes>
      </draw:page>
    </office:presentation>
  </office:body>
</office:document-content>"""
    return _make_zip_bytes(
        {
            "mimetype": "application/vnd.oasis.opendocument.presentation",
            "content.xml": content_xml,
        }
    )


def _sample_docx_bytes() -> bytes:
    doc_xml = """<?xml version="1.0" encoding="UTF-8"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Master Services Agreement</w:t></w:r></w:p>
    <w:p><w:r><w:t>Effective date is January 1, 2026.</w:t></w:r></w:p>
    <w:tbl>
      <w:tr><w:tc><w:p><w:r><w:t>Deliverable</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>SLA</w:t></w:r></w:p></w:tc></w:tr>
      <w:tr><w:tc><w:p><w:r><w:t>Airgap Engine</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>99.95%</w:t></w:r></w:p></w:tc></w:tr>
    </w:tbl>
  </w:body>
</w:document>"""
    return _make_zip_bytes({"word/document.xml": doc_xml})


def _sample_xlsx_bytes() -> bytes:
    workbook_xml = """<?xml version="1.0" encoding="UTF-8"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
  xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets><sheet name="Summary" sheetId="1" r:id="rId1"/></sheets>
</workbook>"""
    rels_xml = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Target="worksheets/sheet1.xml"/>
</Relationships>"""
    ss_xml = """<?xml version="1.0" encoding="UTF-8"?>
<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <si><t>Quarter</t></si>
  <si><t>ARR</t></si>
  <si><t>Q1</t></si>
</sst>"""
    sheet_xml = """<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>
    <row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>
    <row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2"><v>25000</v></c></row>
  </sheetData>
</worksheet>"""
    return _make_zip_bytes(
        {
            "xl/workbook.xml": workbook_xml,
            "xl/_rels/workbook.xml.rels": rels_xml,
            "xl/sharedStrings.xml": ss_xml,
            "xl/worksheets/sheet1.xml": sheet_xml,
        }
    )


def _sample_xps_bytes() -> bytes:
    fpage = """<?xml version="1.0" encoding="UTF-8"?>
<FixedPage xmlns="http://schemas.microsoft.com/xps/2005/06" Width="816" Height="1056">
  <Glyphs OriginX="72" OriginY="96" UnicodeString="Invoice #1042"/>
  <Glyphs OriginX="72" OriginY="120" UnicodeString="Total Due: $12,000.00"/>
</FixedPage>"""
    return _make_zip_bytes({"Documents/1/Pages/1.fpage": fpage})


def _sample_mbox_bytes() -> bytes:
    return (
        b"From alice@example.com Mon Jan 05 09:00:00 2026\r\n"
        b"From: Alice <alice@example.com>\r\n"
        b"To: Bob <bob@example.com>\r\n"
        b"Date: Mon, 5 Jan 2026 09:00:00 +0000\r\n"
        b"Subject: Schedule Review\r\n\r\n"
        b"Please review the attached P6 baseline.\r\n"
        b"From bob@example.com Mon Jan 05 10:15:00 2026\r\n"
        b"From: Bob <bob@example.com>\r\n"
        b"To: Alice <alice@example.com>\r\n"
        b"Date: Mon, 5 Jan 2026 10:15:00 +0000\r\n"
        b"Subject: Re: Schedule Review\r\n\r\n"
        b"Baseline verified and approved.\r\n"
    )


# ---------------------------------------------------------------------------
# 1. SDK Tests (Real Corpus + All 13 Local Formats)
# ---------------------------------------------------------------------------


def test_package_metadata_and_format_catalog() -> None:
    assert vergedocs.__version__ == "0.1.0"
    assert len(NATIVE_FORMATS) == 13
    assert {"mpp", "pub", "mdb", "accdb", "wpd", "pst"}.issubset(ENTERPRISE_FORMATS.keys())

    catalog = list_formats(include_enterprise=True)
    local_items = [c for c in catalog if c["mode"] == "local"]
    ent_items = [c for c in catalog if c["mode"] == "enterprise"]
    assert len(local_items) == 13
    assert all(item["available"] is True for item in local_items)
    assert len(ent_items) == 6
    assert all(item["available"] is False for item in ent_items)


@pytest.mark.parametrize(
    "filename,expected_fmt,checks",
    [
        ("construction_schedule.xer", "xer", {"project_count": 1, "wbs_count": 8, "task_count": 60, "predecessor_count": 65}),
        ("network_architecture.vsdx", "vsdx", {"page_count": 2, "shape_count": 38, "connector_count": 20}),
        ("financial_ledger.ods", "ods", {"sheet_count": 3}),
        ("legal_brief.rtf", "rtf", {"table_count": 1}),
        ("irs_fire_1099.txt", "fire", {"payer_count": 1, "payee_count": 25}),
        ("ediscovery_thread.eml", "eml", {"attachment_count": 2}),
    ],
)
def test_sdk_extract_file_on_real_corpus(filename: str, expected_fmt: str, checks: dict[str, int]) -> None:
    fixture = CORPUS_DIR / filename
    assert fixture.is_file(), f"Missing benchmark corpus fixture: {fixture}"

    res = extract_file(fixture)
    assert res["format"] == expected_fmt
    assert res["markdown"].strip()
    assert len(res["chunks"]) >= 1
    assert res["elapsed_ms"] >= 0
    for key, val in checks.items():
        assert res["metadata"][key] == val

    if expected_fmt == "fire":
        assert res["metadata"]["validation"]["tin_masked"] is True
        assert res["metadata"]["validation"]["length_warnings"] == []
        assert "02108" in res["markdown"]


def test_sdk_all_remaining_native_formats() -> None:
    odt = extract_document(_sample_odt_bytes(), filename="memo.odt")
    assert odt["format"] == "odt"
    assert "Compliance Memo" in odt["markdown"]

    odp = extract_document(_sample_odp_bytes(), filename="deck.odp")
    assert odp["format"] == "odp"
    assert "Speaker Notes" in odp["markdown"]

    docx = extract_document(_sample_docx_bytes(), filename="msa.docx")
    assert docx["format"] == "docx"
    assert docx["metadata"]["table_count"] == 1
    assert "Master Services Agreement" in docx["markdown"]

    xlsx = extract_document(_sample_xlsx_bytes(), filename="kpi.xlsx")
    assert xlsx["format"] == "xlsx"
    assert xlsx["metadata"]["sheet_count"] == 1
    assert "25000" in xlsx["markdown"]

    csv_res = extract_document(b"id,name,amount\n1,Alpha,100.50\n2,Beta,250.00\n", filename="ledger.csv")
    assert csv_res["format"] == "csv"
    assert csv_res["metadata"]["row_count"] == 2
    assert csv_res["tables"][0]["columns"] == ["id", "name", "amount"]

    xps = extract_document(_sample_xps_bytes(), filename="invoice.xps")
    assert xps["format"] == "xps"
    assert "Invoice #1042" in xps["markdown"]

    mbox = extract_document(_sample_mbox_bytes(), filename="archive.mbox")
    assert mbox["format"] == "mbox"
    assert mbox["metadata"]["message_count"] == 2


def test_sdk_enterprise_and_unsupported_errors() -> None:
    with pytest.raises(EnterpriseFormatError) as exc_info:
        extract_document(b"fake-mpp-payload", filename="plan.mpp")
    assert exc_info.value.code == "enterprise_format_required"
    assert "vergedocs.com/airgap" in exc_info.value.message

    with pytest.raises(UnsupportedFormatError):
        extract_document(b"random unknown bytes", filename="binary.xyz")


# ---------------------------------------------------------------------------
# 2. CLI Tests
# ---------------------------------------------------------------------------


def test_cli_formats_text_and_json(capsys: pytest.CaptureFixture[str]) -> None:
    rc = cli_main(["formats"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Built-In Local Formats (13" in out
    assert ".xer" in out
    assert ".mpp" in out
    assert "https://vergedocs.com/airgap/" in out

    rc_json = cli_main(["formats", "--json"])
    assert rc_json == 0
    data = json.loads(capsys.readouterr().out)
    assert data["local_count"] == 13
    assert data["enterprise_count"] == 6


def test_cli_extract_markdown_json_and_out_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    xer_path = CORPUS_DIR / "construction_schedule.xer"
    assert xer_path.is_file()

    # Markdown to stdout
    rc = cli_main(["extract", str(xer_path), "--markdown"])
    assert rc == 0
    md_out = capsys.readouterr().out
    assert "# Primavera P6 Schedule (XER)" in md_out

    # JSON to --out file
    out_json = tmp_path / "schedule.json"
    rc2 = cli_main(["extract", str(xer_path), "--json", "--out", str(out_json)])
    assert rc2 == 0
    parsed = json.loads(out_json.read_text(encoding="utf-8"))
    assert parsed["format"] == "xer"
    assert parsed["metadata"]["task_count"] == 60
    assert len(parsed["chunks"]) >= 1

    # Missing file returns non-zero exit code
    rc_missing = cli_main(["extract", str(tmp_path / "nope.xer")])
    assert rc_missing == 2


# ---------------------------------------------------------------------------
# 3. MCP JSON-RPC 2.0 Server Tests (Unit + Live Subprocess Stdio)
# ---------------------------------------------------------------------------


def test_mcp_handler_protocol_unit() -> None:
    init_resp = handle_jsonrpc_message(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2024-11-05", "clientInfo": {"name": "pytest", "version": "1.0"}},
        }
    )
    assert init_resp is not None
    assert init_resp["result"]["serverInfo"]["name"] == "vergedocs"
    assert init_resp["result"]["protocolVersion"] == "2024-11-05"

    # Notifications must return None
    assert handle_jsonrpc_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None

    # Unknown method returns JSON-RPC -32601
    err_resp = handle_jsonrpc_message({"jsonrpc": "2.0", "id": 99, "method": "unknown/method"})
    assert err_resp is not None
    assert err_resp["error"]["code"] == -32601


def test_mcp_stdio_subprocess_end_to_end() -> None:
    vsdx_path = CORPUS_DIR / "network_architecture.vsdx"
    fire_path = CORPUS_DIR / "irs_fire_1099.txt"
    assert vsdx_path.is_file() and fire_path.is_file()

    requests: list[dict[str, Any]] = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2024-11-05", "capabilities": {}},
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "list_formats", "arguments": {}},
        },
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "extract_document",
                "arguments": {"path": str(vsdx_path), "output_format": "json"},
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "extract_document",
                "arguments": {"path": str(fire_path), "output_format": "markdown"},
            },
        },
    ]

    stdin_payload = "\n".join(json.dumps(r) for r in requests) + "\n"
    env = os.environ.copy()
    pkg_root = str(Path(__file__).resolve().parents[1])
    env["PYTHONPATH"] = pkg_root + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")

    proc = subprocess.run(
        [sys.executable, "-m", "vergedocs.cli", "mcp"],
        input=stdin_payload.encode("utf-8"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        timeout=15,
        check=False,
    )
    assert proc.returncode == 0, f"MCP stderr: {proc.stderr.decode('utf-8', errors='replace')}"

    responses = [json.loads(line) for line in proc.stdout.decode("utf-8").splitlines() if line.strip()]
    assert len(responses) == 5  # 5 requests with id; 1 notification has no response

    by_id = {r["id"]: r for r in responses}
    assert by_id[1]["result"]["serverInfo"]["name"] == "vergedocs"

    tool_names = {t["name"] for t in by_id[2]["result"]["tools"]}
    assert tool_names == {"extract_document", "list_formats"}

    fmt_payload = json.loads(by_id[3]["result"]["content"][0]["text"])
    assert fmt_payload["local_formats_count"] == 13
    assert fmt_payload["enterprise_formats_count"] == 6

    vsdx_res = json.loads(by_id[4]["result"]["content"][0]["text"])
    assert by_id[4]["result"]["isError"] is False
    assert vsdx_res["format"] == "vsdx"
    assert vsdx_res["metadata"]["connector_count"] == 20

    fire_md = by_id[5]["result"]["content"][0]["text"]
    assert by_id[5]["result"]["isError"] is False
    assert "# IRS FIRE 1099 Filing Extract" in fire_md
