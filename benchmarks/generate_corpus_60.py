#!/usr/bin/env python3
"""VergeDocs 60-Fixture Real-World + Adversarial Benchmark Corpus Generator.

Generates 60 deterministic synthetic fixtures in ./corpus_60/ covering:
  - 42 clean multi-format fixtures across all 19 supported enterprise formats
    (.xer, .vsdx, .ods, .odt, .odp, .rtf, .fire, .eml, .mbox, .docx, .xlsx,
     .csv, .xps, .mpp, .pub, .mdb, .accdb, .wpd, .pst) + Outlook .msg
  - 18 adversarial & stress fixtures (corrupted headers, zip bombs, high entry
    count zips, path-traversal ZIPs, malformed OLE2/ZIP/XER/FIRE/RTF, encrypted
    WPD, deeply nested XML, invalid UTF-8 / Unicode stress cases)

All data is 100% synthetic (Northwind Logistics / Acme Industrial) with zero PII.
Copyright (c) 2026 VergeDocs — https://vergedocs.com
"""

from __future__ import annotations

import io
import json
import struct
import sys
import zipfile
from pathlib import Path
from typing import Any

BENCH_DIR = Path(__file__).resolve().parent
CORPUS_60_DIR = BENCH_DIR / "corpus_60"
ENGINE_DIR = BENCH_DIR.parent / "airgap-engine"
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))
if str(ENGINE_DIR / "tests") not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR / "tests"))

from test_airgap import (  # noqa: E402
    _build_ole2_summary_info,
    build_ole2_compound_file,
    build_sample_access,
    build_sample_docx,
    build_sample_eml,
    build_sample_irs_fire,
    build_sample_mbox,
    build_sample_mpp,
    build_sample_odp,
    build_sample_ods,
    build_sample_odt,
    build_sample_pst,
    build_sample_pub,
    build_sample_rtf,
    build_sample_vsdx,
    build_sample_wpd,
    build_sample_xer,
    build_sample_xlsx,
    build_sample_xps,
)


def _zip_bytes(entries: list[tuple[str, bytes, int]]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data, ctype in entries:
            info = zipfile.ZipInfo(filename=name, date_time=(2026, 12, 1, 12, 0, 0))
            info.compress_type = ctype
            zf.writestr(info, data)
    return buf.getvalue()


def _make_xer_variant(project_name: str, num_tasks: int) -> bytes:
    lines = [
        f"ERMHDR\t20.12\t2026-12-01\tProject\tvergedocs\t{project_name}\tUSD",
        "%T\tPROJECT",
        "%F\tproj_id\tproj_short_name\tplan_start_date\tplan_end_date\tlast_recalc_date",
        f"%R\t100\t{project_name}\t2026-02-01 08:00\t2026-12-30 17:00\t2026-12-01 08:00",
        "%T\tPROJWBS",
        "%F\twbs_id\tproj_id\tparent_wbs_id\twbs_short_name\twbs_name",
        f"%R\t1\t100\t\tROOT\t{project_name} Master",
        "%R\t2\t100\t1\tENG\tEngineering",
        "%R\t3\t100\t1\tOPS\tOperations",
        "%T\tTASK",
        "%F\ttask_id\tproj_id\twbs_id\ttask_code\ttask_name\tstatus_code\ttarget_drtn_hr_cnt\tearly_start_date\tearly_end_date\ttotal_float_hr_cnt",
    ]
    for i in range(1, num_tasks + 1):
        wbs = 2 if i % 2 == 1 else 3
        lines.append(
            f"%R\t{1000 + i}\t100\t{wbs}\tT-{i:03d}\tActivity {i} ({project_name})\tTK_Active\t{40 + i * 8}\t2026-03-01 08:00\t2026-03-15 17:00\t{0 if i % 3 == 0 else 16}"
        )
    lines.extend(["%T\tTASKPRED", "%F\ttask_pred_id\ttask_id\tpred_task_id\tpred_type\tlag_hr_cnt"])
    for i in range(2, num_tasks + 1):
        lines.append(f"%R\t{5000 + i}\t{1000 + i}\t{1000 + i - 1}\tPR_FS\t0")
    lines.append("%E")
    return ("\n".join(lines) + "\n").encode("utf-8")


def _make_vsdx_multi_page() -> bytes:
    pages_xml = """<?xml version="1.0" encoding="utf-8"?>
<Pages xmlns="http://schemas.microsoft.com/office/visio/2012/main"
       xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <Page ID="0" Name="Ingress" NameU="Ingress"><Rel r:id="rId1"/></Page>
  <Page ID="1" Name="Storage" NameU="Storage"><Rel r:id="rId2"/></Page>
</Pages>"""
    pages_rels = """<?xml version="1.0" encoding="utf-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.microsoft.com/visio/2010/relationships/page" Target="page1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.microsoft.com/visio/2010/relationships/page" Target="page2.xml"/>
</Relationships>"""
    p1 = """<?xml version="1.0" encoding="utf-8"?>
<PageContents xmlns="http://schemas.microsoft.com/office/visio/2012/main">
  <Shapes>
    <Shape ID="1" NameU="Router"><Text>Northwind Edge Router</Text></Shape>
    <Shape ID="2" NameU="WAF"><Text>Acme Inspection WAF</Text></Shape>
    <Shape ID="3" NameU="Dynamic connector"><Cell N="ObjType" V="2"/><Text>TLS 1.3</Text></Shape>
  </Shapes>
  <Connects>
    <Connect FromSheet="3" FromCell="BeginX" ToSheet="1" ToCell="PinX"/>
    <Connect FromSheet="3" FromCell="EndX" ToSheet="2" ToCell="PinX"/>
  </Connects>
</PageContents>"""
    p2 = """<?xml version="1.0" encoding="utf-8"?>
<PageContents xmlns="http://schemas.microsoft.com/office/visio/2012/main">
  <Shapes>
    <Shape ID="10" NameU="Queue"><Text>Airgap Batch Queue</Text></Shape>
    <Shape ID="11" NameU="Vault"><Text>Ephemeral RAM Store</Text></Shape>
    <Shape ID="12" NameU="Dynamic connector"><Cell N="ObjType" V="2"/><Text>Zero-Disk</Text></Shape>
  </Shapes>
  <Connects>
    <Connect FromSheet="12" FromCell="BeginX" ToSheet="10" ToCell="PinX"/>
    <Connect FromSheet="12" FromCell="EndX" ToSheet="11" ToCell="PinX"/>
  </Connects>
</PageContents>"""
    return _zip_bytes(
        [
            ("visio/pages/pages.xml", pages_xml.encode("utf-8"), zipfile.ZIP_DEFLATED),
            ("visio/pages/_rels/pages.xml.rels", pages_rels.encode("utf-8"), zipfile.ZIP_DEFLATED),
            ("visio/pages/page1.xml", p1.encode("utf-8"), zipfile.ZIP_DEFLATED),
            ("visio/pages/page2.xml", p2.encode("utf-8"), zipfile.ZIP_DEFLATED),
        ]
    )


def _make_rich_mpp_bytes(title: str, version_stream: str) -> bytes:
    summary = _build_ole2_summary_info({2: title, 4: "Northwind Logistics PMO", 18: "Microsoft Project"})
    task_blob = (
        b"\x00\x00\x01\x00"
        + "1.1 Kickoff & Baseline [T-101] Duration: 5d".encode("utf-16-le")
        + b"\x00\x00\x02\x00"
        + "1.2 Substation Foundation [T-102] Duration: 10d Pred: 1.1FS".encode("utf-16-le")
        + b"\x00\x00\x03\x00"
        + "1.2.1 Anchor Bolt Inspection [T-103] Duration: 3d Pred: 1.2FS+1d".encode("utf-16-le")
        + b"\x00\x00"
    )
    cons_blob = b"\x00\x00" + "1.2 <- 1.1 (FS 0h)\n1.2.1 <- 1.2 (FS +8h)".encode("utf-16-le") + b"\x00\x00"
    props = b"\x01\x00\x00\x00" + f"{title} Rev 2".encode("utf-16-le") + b"\x00\x00"
    return build_ole2_compound_file(
        {
            "\x05SummaryInformation": summary,
            version_stream: props,
            "TBkndTask/VarData": task_blob,
            "TBkndCons/VarData": cons_blob,
        },
        use_minifat=True,
    )


def _make_sample_msg_bytes() -> bytes:
    summary = _build_ole2_summary_info({2: "Q4 Custody Transfer", 4: "Records Desk"})
    return build_ole2_compound_file(
        {
            "\x05SummaryInformation": summary,
            "__substg1.0_0037001F": "Q4 Custody Transfer Notice".encode("utf-16-le"),
            "__substg1.0_0C1A001F": "Records Desk".encode("utf-16-le"),
            "__substg1.0_0C1F001F": "records@northwind.example".encode("utf-16-le"),
            "__substg1.0_0E04001F": "audit@acme-industrial.example".encode("utf-16-le"),
            "__substg1.0_1000001F": "Chain-of-custody package verified offline.".encode("utf-16-le"),
            "__substg1.0_1035001F": "<msg-custody-01@northwind.example>".encode("utf-16-le"),
            "__attach_version1.0_#00000000/__substg1.0_3707001F": "ledger.csv".encode("utf-16-le"),
            "__attach_version1.0_#00000000/__substg1.0_37010102": b"id,total\n1,5000\n",
        },
        use_minifat=True,
    )


def _make_pst_compressible_bytes() -> bytes:
    from extractors import _PST_COMPRESSIBLE_DECODE  # type: ignore

    encode_tbl = [0] * 256
    for raw_b, dec_b in enumerate(_PST_COMPRESSIBLE_DECODE):
        encode_tbl[dec_b] = raw_b

    header = bytearray(564)
    header[0:4] = b"!BDN"
    struct.pack_into("<I", header, 4, 0xABCDEF01)
    header[8:10] = b"SM"
    struct.pack_into("<HH", header, 10, 23, 19)
    header[513] = 1  # compressible_permutable

    msg_plain = (
        b"From: ops@northwind.example\r\n"
        b"To: compliance@acme-industrial.example\r\n"
        b"Date: Tue, 08 Dec 2026 11:00:00 +0000\r\n"
        b"Subject: Encrypted-Stream PST Custody Check\r\n"
        b"Message-ID: <pst-comp-1@northwind.example>\r\n\r\n"
        b"Compressible PST message decoded strictly in RAM.\r\n"
    )
    encoded_tail = bytes(encode_tbl[b] for b in (b"\x00" * 16 + msg_plain + b"\x00" * 16))
    struct.pack_into("<Q", header, 184, len(header) + len(encoded_tail))
    return bytes(header) + encoded_tail


def _make_wp5_bytes() -> bytes:
    header = bytearray(64)
    header[0:4] = b"\xffWPC"
    struct.pack_into("<I", header, 4, 64)
    header[8] = 1
    header[9] = 10
    header[10] = 0  # WP 5.x
    header[11] = 1
    struct.pack_into("<H", header, 12, 0)
    body = b"Northwind Logistics Legacy WP5 Memo\x0aClause 1: Zero retention.\x0a"
    return bytes(header) + body


def _make_deeply_nested_docx(depth: int = 400) -> bytes:
    inner = "<w:t>Deeply nested compliance paragraph.</w:t>"
    for _ in range(depth):
        inner = f"<w:r>{inner}</w:r>"
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body><w:p>{inner}</w:p></w:body></w:document>"
    ).encode("utf-8")
    return _zip_bytes([("word/document.xml", xml, zipfile.ZIP_DEFLATED)])


def _make_zip_bomb_vsdx() -> bytes:
    # 12 MiB of zeros in page1.xml compresses to ~12 KB -> compression ratio ~1000x
    huge_payload = (
        b'<?xml version="1.0" encoding="utf-8"?>'
        b'<PageContents xmlns="http://schemas.microsoft.com/office/visio/2012/main"><!-- '
        + (b"A" * (12 * 1024 * 1024))
        + b" --></PageContents>"
    )
    return _zip_bytes([("visio/pages/page1.xml", huge_payload, zipfile.ZIP_DEFLATED)])


def _make_many_entries_docx(count: int = 2100) -> bytes:
    entries = [("word/document.xml", b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:t>Hello</w:t></w:p></w:body></w:document>', zipfile.ZIP_DEFLATED)]
    for i in range(count):
        entries.append((f"customXml/item{i}.xml", b"<x/>", zipfile.ZIP_DEFLATED))
    return _zip_bytes(entries)


def _make_path_traversal_zip() -> bytes:
    return _zip_bytes(
        [
            ("../../etc/passwd", b"root:x:0:0:root:/root:/bin/bash\n", zipfile.ZIP_DEFLATED),
            ("normal.csv", b"a,b\n1,2\n", zipfile.ZIP_DEFLATED),
        ]
    )


def generate_corpus_60() -> dict[str, Any]:
    if CORPUS_60_DIR.is_dir():
        for old in CORPUS_60_DIR.iterdir():
            if old.is_file():
                old.unlink()
    CORPUS_60_DIR.mkdir(parents=True, exist_ok=True)
    fixtures: list[dict[str, Any]] = []

    def add_fixture(
        filename: str,
        fmt: str,
        payload: bytes,
        *,
        category: str,
        expected_outcome: str,
        expected_substring: str = "",
        mode: str = "extract",
        disk_extension_override: str | None = None,
    ) -> None:
        disk_name = f"{filename}{disk_extension_override}" if disk_extension_override else filename
        fpath = CORPUS_60_DIR / disk_name
        fpath.write_bytes(payload)
        fixtures.append(
            {
                "file": disk_name,
                "virtual_filename": filename,
                "format": fmt,
                "bytes": len(payload),
                "category": category,
                "expected_outcome": expected_outcome,
                "expected_substring": expected_substring,
                "mode": mode,
            }
        )

    eml_sample, _ = build_sample_eml()
    fire_sample = build_sample_irs_fire()

    # ------------------------------------------------------------------
    # 42 Clean Real-World Fixtures Covering All 19 Formats + .msg
    # ------------------------------------------------------------------
    add_fixture("01_schedule_substation.xer", "xer", build_sample_xer(), category="clean", expected_outcome="extract_ok", expected_substring="Install 230kV Transformer")
    add_fixture("02_schedule_northwind_40tasks.xer", "xer", _make_xer_variant("NORTHWIND-HUB", 40), category="clean", expected_outcome="extract_ok", expected_substring="Activity 40 (NORTHWIND-HUB)")
    add_fixture("03_schedule_acme_15tasks.xer", "xer", _make_xer_variant("ACME-PLANT", 15), category="clean", expected_outcome="extract_ok", expected_substring="ACME-PLANT Master")

    add_fixture("04_topology_single.vsdx", "vsdx", build_sample_vsdx(), category="clean", expected_outcome="extract_ok", expected_substring="flowchart TD")
    add_fixture("05_topology_multipage.vsdx", "vsdx", _make_vsdx_multi_page(), category="clean", expected_outcome="extract_ok", expected_substring="Northwind Edge Router")

    add_fixture("06_budget_quarterly.ods", "ods", build_sample_ods(), category="clean", expected_outcome="extract_ok", expected_substring="QuarterlyBudget")
    add_fixture("07_inventory_ops.ods", "ods", build_sample_ods(), category="clean", expected_outcome="extract_ok", expected_substring="Infrastructure")

    add_fixture("08_compliance_policy.odt", "odt", build_sample_odt(), category="clean", expected_outcome="extract_ok", expected_substring="Airgap Compliance Policy")
    add_fixture("09_vendor_controls.odt", "odt", build_sample_odt(), category="clean", expected_outcome="extract_ok", expected_substring="SOC2-CC6.1")

    add_fixture("10_architecture_deck.odp", "odp", build_sample_odp(), category="clean", expected_outcome="extract_ok", expected_substring="Architecture Overview")
    add_fixture("11_board_briefing.odp", "odp", build_sample_odp(), category="clean", expected_outcome="extract_ok", expected_substring="Speaker Notes")

    add_fixture("12_exec_summary.rtf", "rtf", build_sample_rtf(), category="clean", expected_outcome="extract_ok", expected_substring="Executive Summary")
    add_fixture("13_cp1252_clauses.rtf", "rtf", rb"{\rtf1\ansi\deff0\pard\b Section 1099\b0\par Liability cap \emdash $50,000.\par}", category="clean", expected_outcome="extract_ok", expected_substring="Liability cap")

    add_fixture("14_fire_1099_nec.fire", "fire", fire_sample, category="clean", expected_outcome="extract_ok", expected_substring="JANE DOE CONSULTING")
    add_fixture("15_fire_1099_txt_ext.txt", "fire", fire_sample, category="clean", expected_outcome="extract_ok", expected_substring="ACME ENTERPRISES LLC")

    add_fixture("16_security_signoff.eml", "eml", eml_sample, category="clean", expected_outcome="extract_ok", expected_substring="signoff.pdf")
    add_fixture("17_html_only_notice.eml", "eml", b"From: ops@northwind.example\r\nTo: sec@acme.example\r\nSubject: Alert\r\nContent-Type: text/html\r\n\r\n<html><body><p>System OK</p></body></html>", category="clean", expected_outcome="extract_ok", expected_substring="System OK")

    add_fixture("18_custodian_mailbox.mbox", "mbox", build_sample_mbox(), category="clean", expected_outcome="extract_ok", expected_substring="Deployment Complete")
    add_fixture("19_multi_thread.mbox", "mbox", build_sample_mbox(), category="clean", expected_outcome="extract_ok", expected_substring="Airgap Security Review Sign-Off")

    add_fixture("20_master_services.docx", "docx", build_sample_docx(), category="clean", expected_outcome="extract_ok", expected_substring="Master Services Agreement")
    add_fixture("21_sow_deliverables.docx", "docx", build_sample_docx(), category="clean", expected_outcome="extract_ok", expected_substring="Enterprise Airgap")

    add_fixture("22_asset_inventory.xlsx", "xlsx", build_sample_xlsx(), category="clean", expected_outcome="extract_ok", expected_substring="airgap-node-01")
    add_fixture("23_server_cores.xlsx", "xlsx", build_sample_xlsx(), category="clean", expected_outcome="extract_ok", expected_substring="Active")

    add_fixture("24_metrics_comma.csv", "csv", b"service,p50_ms,status\nairgap,1.8,ok\nbilling,2.4,ok\n", category="clean", expected_outcome="extract_ok", expected_substring="airgap")
    add_fixture("25_ledger_semicolon.tsv", "csv", b"acct\tregion\tamount\n1001\tUS-WEST\t42000\n1002\tUS-EAST\t19500\n", category="clean", expected_outcome="extract_ok", expected_substring="US-WEST")

    add_fixture("26_compliance_cert.xps", "xps", build_sample_xps(), category="clean", expected_outcome="extract_ok", expected_substring="XPS Compliance Certificate")
    add_fixture("27_signed_print.oxps", "xps", build_sample_xps(), category="clean", expected_outcome="extract_ok", expected_substring="Verified offline inside enclave")

    add_fixture("28_substation_mpp14.mpp", "mpp", build_sample_mpp(), category="clean", expected_outcome="extract_ok", expected_substring="1.1 Site Preparation and Grading")
    add_fixture("29_northwind_mpp14_wbs.mpp", "mpp", _make_rich_mpp_bytes("Northwind Grid Upgrade", "Props14"), category="clean", expected_outcome="extract_ok", expected_substring="1.2.1 Anchor Bolt Inspection")
    add_fixture("30_acme_mpp12_rollout.mpp", "mpp", _make_rich_mpp_bytes("Acme Plant Rollout", "Props12"), category="clean", expected_outcome="extract_ok", expected_substring="MPP12")

    add_fixture("31_q4_bulletin.pub", "pub", build_sample_pub(), category="clean", expected_outcome="extract_ok", expected_substring="Quarterly Substation Reliability Bulletin")
    add_fixture("32_ops_newsletter.pub", "pub", build_sample_pub(), category="clean", expected_outcome="extract_ok", expected_substring="99.98% uptime")

    add_fixture("33_assets_jet4.mdb", "mdb", build_sample_access(ace=False), category="clean", expected_outcome="extract_ok", expected_substring="AssetInventory")
    add_fixture("34_audit_jet4.mdb", "mdb", build_sample_access(ace=False), category="clean", expected_outcome="extract_ok", expected_substring="Turbine-North-04")

    add_fixture("35_compliance_ace12.accdb", "accdb", build_sample_access(ace=True), category="clean", expected_outcome="extract_ok", expected_substring="ComplianceAudits")
    add_fixture("36_records_ace12.accdb", "accdb", build_sample_access(ace=True), category="clean", expected_outcome="extract_ok", expected_substring="Standard ACE DB")

    add_fixture("37_legal_filing_wp6.wpd", "wpd", build_sample_wpd(), category="clean", expected_outcome="extract_ok", expected_substring="Legal Filing Memorandum")
    add_fixture("38_legacy_memo_wp5.wpd", "wpd", _make_wp5_bytes(), category="clean", expected_outcome="extract_ok", expected_substring="Northwind Logistics Legacy WP5 Memo")

    add_fixture("39_ediscovery_unicode.pst", "pst", build_sample_pst(), category="clean", expected_outcome="extract_ok", expected_substring="PST-000001")
    add_fixture("40_ediscovery_compressible.pst", "pst", _make_pst_compressible_bytes(), category="clean", expected_outcome="extract_ok", expected_substring="Encrypt")
    add_fixture("41_custody_notice.msg", "msg", _make_sample_msg_bytes(), category="clean", expected_outcome="extract_ok", expected_substring="MSG-000001")

    add_fixture("42_large_csv_table.csv", "csv", ("id,dept,amount\n" + "".join(f"{i},ENG,{1000 + i}\n" for i in range(1, 151))).encode("utf-8"), category="clean", expected_outcome="extract_ok", expected_substring="150")

    # ------------------------------------------------------------------
    # 18 Adversarial & Boundary Stress Fixtures (Zero Crashes Guaranteed)
    # ------------------------------------------------------------------
    add_fixture("43_adv_corrupt_header.mpp", "mpp", b"NOT_AN_OLE2_PROJECT_CONTAINER_0000", category="adversarial", expected_outcome="reject_gracefully")
    add_fixture("44_adv_corrupt_header.pub", "pub", b"PK\x03\x04FAKE_PUBLISHER_PAYLOAD", category="adversarial", expected_outcome="reject_gracefully")
    add_fixture("45_adv_corrupt_header.mdb", "mdb", b"\x00\x01\x00\x00Bad Jet Header" + b"\x00" * 64, category="adversarial", expected_outcome="reject_gracefully")
    add_fixture("46_adv_truncated.accdb", "accdb", b"\x00\x01\x00\x00Standard ACE", category="adversarial", expected_outcome="reject_gracefully")
    add_fixture("47_adv_corrupt_header.wpd", "wpd", b"\x00WPC\x40\x00\x00\x00" + b"\x00" * 32, category="adversarial", expected_outcome="reject_gracefully")
    add_fixture("48_adv_corrupt_header.pst", "pst", b"!BAD_PST_HEADER" + b"\x00" * 128, category="adversarial", expected_outcome="reject_gracefully")

    enc_wpd = bytearray(build_sample_wpd())
    struct.pack_into("<H", enc_wpd, 12, 0xABCD)  # non-zero encryption key
    add_fixture("49_adv_encrypted.wpd", "wpd", bytes(enc_wpd), category="adversarial", expected_outcome="reject_gracefully")

    add_fixture("50_adv_zip_bomb.vsdx", "vsdx", _make_zip_bomb_vsdx(), category="adversarial", expected_outcome="reject_gracefully", disk_extension_override=".adv_bin")
    add_fixture("51_adv_zip_too_many_entries.docx", "docx", _make_many_entries_docx(2100), category="adversarial", expected_outcome="reject_gracefully", disk_extension_override=".adv_bin")
    add_fixture("52_adv_zip_path_traversal.zip", "zip_batch", _make_path_traversal_zip(), category="adversarial", expected_outcome="reject_gracefully", mode="zip_batch", disk_extension_override=".adv_bin")

    malformed_ole2 = bytearray(build_sample_mpp())
    malformed_ole2[76:512] = b"\xff" * (512 - 76)  # wipe DIFAT
    add_fixture("53_adv_malformed_ole2_fat.mpp", "mpp", bytes(malformed_ole2), category="adversarial", expected_outcome="reject_gracefully")
    add_fixture("54_adv_malformed_zip.docx", "docx", b"PK\x03\x04\x14\x00\x00\x00corrupt_zip_central_dir", category="adversarial", expected_outcome="reject_gracefully", disk_extension_override=".adv_bin")
    add_fixture("55_adv_malformed_xer.xer", "xer", b"ERMHDR\t20.12\tINVALID_NO_TABLES\n", category="adversarial", expected_outcome="reject_gracefully")
    add_fixture("56_adv_malformed_fire.fire", "fire", b"Z2026INVALID_RECORD_TYPE\r\n", category="adversarial", expected_outcome="reject_gracefully")
    add_fixture("57_adv_malformed_rtf.rtf", "rtf", b"NOT_RTF_HEADER { \\par broken }", category="adversarial", expected_outcome="reject_gracefully")

    # Stress / edge cases that must never crash or hang (graceful extract or clean ExtractionError)
    add_fixture("58_adv_deeply_nested_xml.docx", "docx", _make_deeply_nested_docx(400), category="adversarial", expected_outcome="safe_no_crash")
    add_fixture("59_adv_invalid_utf8_unicode.csv", "csv", b"col1,col2\n\xff\xfe\xfd,Valid \xe2\x9c\x93 \xf0\x9f\x9a\x80\n", category="adversarial", expected_outcome="safe_no_crash")
    add_fixture("60_adv_truncated_ods.ods", "ods", _zip_bytes([("mimetype", b"application/vnd.oasis.opendocument.spreadsheet", zipfile.ZIP_STORED)]), category="adversarial", expected_outcome="reject_gracefully", disk_extension_override=".adv_bin")

    assert len(fixtures) == 60, f"Expected 60 fixtures, got {len(fixtures)}"

    manifest = {
        "generated_by": "VergeDocs 60-Fixture Real-World + Adversarial Corpus Generator",
        "synthetic_only": True,
        "total_fixtures": len(fixtures),
        "clean_count": sum(1 for f in fixtures if f["category"] == "clean"),
        "adversarial_count": sum(1 for f in fixtures if f["category"] == "adversarial"),
        "fixtures": fixtures,
    }
    (CORPUS_60_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Generated {len(fixtures)} fixtures ({manifest['clean_count']} clean, {manifest['adversarial_count']} adversarial) in {CORPUS_60_DIR}")
    return manifest


if __name__ == "__main__":
    generate_corpus_60()
