"""Comprehensive Automated Test Suite for VergeDocs Airgap.

Covers:
1. Offline Ed25519 license generation, signing, verification, tamper/expiry rejection, and CLI.
2. All deterministic native format extractors (.xer, .vsdx, .ods, .odt, .odp, .rtf,
   IRS FIRE .fire/.txt, .eml, .mbox, .docx, .xlsx, .csv, .xps).
3. External CLI adapter capability reporting & honest missing-binary handling.
4. Live HTTP API endpoints (/v1/health, /v1/formats, /v1/extract multipart & raw body,
   unlicensed rejection, eval mode watermark + rate limit, licensed extraction, zero filename logs).
5. Zero leftover temporary files guarantee.

Compatible with both `pytest` and `python -m unittest`.
"""

from __future__ import annotations

import base64
import hashlib
import http.client
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

# Ensure engine root is importable
ENGINE_DIR = Path(__file__).resolve().parent.parent
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

import extractors  # noqa: E402
import keygen_cli  # noqa: E402
import license_manager  # noqa: E402
import server  # noqa: E402


# ---------------------------------------------------------------------------
# Synthetic Realistic Document Fixture Builders (100% In-Memory)
# ---------------------------------------------------------------------------


def build_sample_xer() -> bytes:
    lines = [
        "ERMHDR\t20.12\t2026-12-01\tProject\tadmin\tAdmin\tdbxDatabaseNoName\tProject Management\tUSD",
        "%T\tPROJECT",
        "%F\tproj_id\tproj_short_name\tplan_start_date\tplan_end_date\tlast_recalc_date",
        "%R\t100\tSUB-STATION-01\t2026-01-05 08:00\t2026-06-30 17:00\t2026-12-01 08:00",
        "%T\tPROJWBS",
        "%F\twbs_id\tproj_id\tparent_wbs_id\twbs_short_name\twbs_name",
        "%R\t1\t100\t\tROOT\tSubstation Upgrade",
        "%R\t2\t100\t1\tCIV\tCivil Engineering",
        "%R\t3\t100\t1\tELC\tElectrical Commissioning",
        "%T\tTASK",
        "%F\ttask_id\tproj_id\twbs_id\ttask_code\ttask_name\tstatus_code\ttarget_drtn_hr_cnt\tearly_start_date\tearly_end_date\ttotal_float_hr_cnt",
        "%R\t1001\t100\t2\tA1000\tPour Concrete Foundations\tTK_Complete\t80\t2026-01-05 08:00\t2026-01-16 17:00\t0",
        "%R\t1002\t100\t3\tA1010\tInstall 230kV Transformer\tTK_Active\t120\t2026-01-19 08:00\t2026-02-06 17:00\t16",
        "%T\tTASKPRED",
        "%F\ttask_pred_id\ttask_id\tpred_task_id\tpred_type\tlag_hr_cnt",
        "%R\t5001\t1002\t1001\tPR_FS\t8",
        "%E",
    ]
    return ("\n".join(lines) + "\n").encode("utf-8")


def build_sample_vsdx() -> bytes:
    pages_xml = """<?xml version="1.0" encoding="utf-8"?>
<Pages xmlns="http://schemas.microsoft.com/office/visio/2012/main"
       xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <Page ID="0" Name="VPC Topology" NameU="VPC Topology">
    <Rel r:id="rId1"/>
  </Page>
</Pages>"""

    pages_rels = """<?xml version="1.0" encoding="utf-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.microsoft.com/visio/2010/relationships/page" Target="page1.xml"/>
</Relationships>"""

    page1_xml = """<?xml version="1.0" encoding="utf-8"?>
<PageContents xmlns="http://schemas.microsoft.com/office/visio/2012/main">
  <Shapes>
    <Shape ID="1" NameU="Gateway" Name="Gateway">
      <Cell N="PinX" V="2.0"/>
      <Cell N="PinY" V="5.0"/>
      <Text>Internal API Gateway</Text>
    </Shape>
    <Shape ID="2" NameU="Engine" Name="Engine">
      <Cell N="PinX" V="6.0"/>
      <Cell N="PinY" V="5.0"/>
      <Text>VergeDocs Airgap Node</Text>
    </Shape>
    <Shape ID="3" NameU="Dynamic connector" Name="Dynamic connector">
      <Text>mTLS 1.3</Text>
    </Shape>
  </Shapes>
  <Connects>
    <Connect FromSheet="3" FromCell="BeginX" ToSheet="1" ToCell="PinX"/>
    <Connect FromSheet="3" FromCell="EndX" ToSheet="2" ToCell="PinX"/>
  </Connects>
</PageContents>"""

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("visio/pages/pages.xml", pages_xml)
        zf.writestr("visio/pages/_rels/pages.xml.rels", pages_rels)
        zf.writestr("visio/pages/page1.xml", page1_xml)
    return buf.getvalue()


def build_sample_ods() -> bytes:
    content_xml = """<?xml version="1.0" encoding="UTF-8"?>
<office:document-content
    xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
    xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"
    xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">
  <office:body>
    <office:spreadsheet>
      <table:table table:name="QuarterlyBudget">
        <table:table-row>
          <table:table-cell><text:p>Department</text:p></table:table-cell>
          <table:table-cell><text:p>Q1</text:p></table:table-cell>
          <table:table-cell><text:p>Q2</text:p></table:table-cell>
        </table:table-row>
        <table:table-row>
          <table:table-cell><text:p>Infrastructure</text:p></table:table-cell>
          <table:table-cell table:number-columns-repeated="2"><text:p>125000</text:p></table:table-cell>
        </table:table-row>
      </table:table>
    </office:spreadsheet>
  </office:body>
</office:document-content>"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet")
        zf.writestr("content.xml", content_xml)
    return buf.getvalue()


def build_sample_odt() -> bytes:
    content_xml = """<?xml version="1.0" encoding="UTF-8"?>
<office:document-content
    xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
    xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"
    xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">
  <office:body>
    <office:text>
      <text:h text:outline-level="1">Airgap Compliance Policy</text:h>
      <text:p>All extraction pipelines must execute inside isolated VPC subnets.</text:p>
      <text:list>
        <text:list-item><text:p>Zero outbound internet access</text:p></text:list-item>
        <text:list-item><text:p>Zero retention in persistent volumes</text:p></text:list-item>
      </text:list>
      <table:table table:name="Controls">
        <table:table-row>
          <table:table-cell><text:p>Control</text:p></table:table-cell>
          <table:table-cell><text:p>Status</text:p></table:table-cell>
        </table:table-row>
        <table:table-row>
          <table:table-cell><text:p>SOC2-CC6.1</text:p></table:table-cell>
          <table:table-cell><text:p>Verified</text:p></table:table-cell>
        </table:table-row>
      </table:table>
    </office:text>
  </office:body>
</office:document-content>"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        zf.writestr("content.xml", content_xml)
    return buf.getvalue()


def build_sample_odp() -> bytes:
    content_xml = """<?xml version="1.0" encoding="UTF-8"?>
<office:document-content
    xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
    xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"
    xmlns:presentation="urn:oasis:names:tc:opendocument:xmlns:presentation:1.0"
    xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">
  <office:body>
    <office:presentation>
      <draw:page draw:name="Architecture Overview">
        <draw:frame>
          <draw:text-box>
            <text:p>Deterministic Ingestion Pipeline</text:p>
            <text:p>Zero cloud LLM egress.</text:p>
          </draw:text-box>
        </draw:frame>
        <presentation:notes>
          <draw:frame>
            <draw:text-box>
              <text:p>Emphasize offline Ed25519 signature verification.</text:p>
            </draw:text-box>
          </draw:frame>
        </presentation:notes>
      </draw:page>
    </office:presentation>
  </office:body>
</office:document-content>"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("mimetype", "application/vnd.oasis.opendocument.presentation")
        zf.writestr("content.xml", content_xml)
    return buf.getvalue()


def build_sample_rtf() -> bytes:
    rtf = (
        r"{\rtf1\ansi\deff0"
        r"{\fonttbl{\f0 Arial;}}"
        r"{\*\generator IgnoredMetadata;}"
        r"\pard\fs36\b Executive Summary\par"
        r"\pard\plain\fs24 Caf\'e9 compliance review \u8212? all controls passed.\par"
        r"\trowd\cellx2000\cellx4000\intbl Region\cell Status\cell\row"
        r"\trowd\cellx2000\cellx4000\intbl US-Gov\cell Approved\cell\row"
        r"}"
    )
    return rtf.encode("ascii")


def _place(buf: list[str], start_1based: int, value: str, width: int) -> None:
    padded = value[:width].ljust(width)
    idx = start_1based - 1
    buf[idx : idx + width] = list(padded)


def build_sample_irs_fire() -> bytes:
    """Build a valid IRS Pub. 1220 750-byte fixed-width FIRE 1099-NEC transmission."""
    # T Record
    t_rec = [" "] * 750
    _place(t_rec, 1, "T", 1)
    _place(t_rec, 2, "2026", 4)
    _place(t_rec, 7, "123456789", 9)
    _place(t_rec, 16, "A1B2C", 5)
    _place(t_rec, 30, "ACME TAX TRANSMITTER INC", 40)
    _place(t_rec, 110, "ACME TAX TRANSMITTER INC", 40)
    _place(t_rec, 230, "PHOENIX", 40)
    _place(t_rec, 270, "AZ", 2)
    _place(t_rec, 272, "850040000", 9)
    _place(t_rec, 296, "00000001", 8)
    _place(t_rec, 304, "COMPLIANCE DESK", 40)
    _place(t_rec, 359, "taxops@example.com", 50)

    # A Record (1099-NEC -> Return Type 'NE')
    a_rec = [" "] * 750
    _place(a_rec, 1, "A", 1)
    _place(a_rec, 2, "2026", 4)
    _place(a_rec, 12, "987654321", 9)
    _place(a_rec, 21, "ACME", 4)
    _place(a_rec, 26, "NE", 2)
    _place(a_rec, 28, "1", 18)
    _place(a_rec, 53, "ACME ENTERPRISES LLC", 40)
    _place(a_rec, 134, "100 MAIN ST", 40)
    _place(a_rec, 174, "DENVER", 40)
    _place(a_rec, 214, "CO", 2)
    _place(a_rec, 216, "802020000", 9)

    # B Record (Payee) — Amount 1 = $12,345.67 => 000001234567
    b_rec = [" "] * 750
    _place(b_rec, 1, "B", 1)
    _place(b_rec, 2, "2026", 4)
    _place(b_rec, 11, "2", 1)  # SSN
    _place(b_rec, 12, "555667777", 9)
    _place(b_rec, 21, "ACCT-9001", 20)
    _place(b_rec, 55, "000001234567", 12)
    _place(b_rec, 287, "JANE DOE CONSULTING", 40)
    _place(b_rec, 368, "42 OAK AVE", 40)
    _place(b_rec, 448, "AUSTIN", 40)
    _place(b_rec, 488, "TX", 2)
    _place(b_rec, 490, "787010000", 9)
    _place(b_rec, 723, "000000050000", 12)  # $500.00 state tax withheld
    _place(b_rec, 747, "48", 2)

    # C Record (End of Payer)
    c_rec = [" "] * 750
    _place(c_rec, 1, "C", 1)
    _place(c_rec, 2, "00000001", 8)
    _place(c_rec, 16, "000000000001234567", 18)

    # K Record (State Totals)
    k_rec = [" "] * 750
    _place(k_rec, 1, "K", 1)
    _place(k_rec, 2, "00000001", 8)
    _place(k_rec, 16, "000000000001234567", 18)
    _place(k_rec, 747, "48", 2)

    # F Record (End of Transmission)
    f_rec = [" "] * 750
    _place(f_rec, 1, "F", 1)
    _place(f_rec, 2, "00000001", 8)
    _place(f_rec, 50, "00000001", 8)

    records = ["".join(r) for r in (t_rec, a_rec, b_rec, c_rec, k_rec, f_rec)]
    return ("\r\n".join(records) + "\r\n").encode("ascii")


def build_sample_eml() -> tuple[bytes, str]:
    attachment_payload = b"Contract addendum binary bytes 12345"
    expected_sha256 = hashlib.sha256(attachment_payload).hexdigest()
    b64_att = base64.b64encode(attachment_payload).decode("ascii")
    raw = (
        "From: legal@acme.example\r\n"
        "To: procurement@acme.example\r\n"
        "Date: Tue, 08 Dec 2026 14:30:00 +0000\r\n"
        "Subject: Airgap Security Review Sign-Off\r\n"
        "Message-ID: <msg-001@acme.example>\r\n"
        "MIME-Version: 1.0\r\n"
        'Content-Type: multipart/mixed; boundary="BOUNDARY42"\r\n'
        "\r\n"
        "--BOUNDARY42\r\n"
        "Content-Type: text/plain; charset=utf-8\r\n"
        "\r\n"
        "Security review approved for production VPC deployment.\r\n"
        "--BOUNDARY42\r\n"
        "Content-Type: application/pdf\r\n"
        'Content-Disposition: attachment; filename="signoff.pdf"\r\n'
        "Content-Transfer-Encoding: base64\r\n"
        "\r\n"
        f"{b64_att}\r\n"
        "--BOUNDARY42--\r\n"
    ).encode("utf-8")
    return raw, expected_sha256


def build_sample_mbox() -> bytes:
    eml1, _ = build_sample_eml()
    msg2 = (
        b"From: ops@acme.example\r\n"
        b"To: sec@acme.example\r\n"
        b"Date: Tue, 08 Dec 2026 16:00:00 +0000\r\n"
        b"Subject: Deployment Complete\r\n"
        b"\r\n"
        b"Container started on internal network.\r\n"
    )
    return b"From legal@acme.example Tue Dec  8 14:30:00 2026\n" + eml1 + b"\nFrom ops@acme.example Tue Dec  8 16:00:00 2026\n" + msg2


def build_sample_docx() -> bytes:
    doc_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p>
      <w:pPr><w:pStyle w:val="Heading1"/></w:pPr>
      <w:r><w:t>Master Services Agreement</w:t></w:r>
    </w:p>
    <w:p>
      <w:r><w:t>Vendor agrees to zero data retention across all document workflows.</w:t></w:r>
    </w:p>
    <w:tbl>
      <w:tr>
        <w:tc><w:p><w:r><w:t>Tier</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>Annual Fee</w:t></w:r></w:p></w:tc>
      </w:tr>
      <w:tr>
        <w:tc><w:p><w:r><w:t>Enterprise Airgap</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>$25,000</w:t></w:r></w:p></w:tc>
      </w:tr>
    </w:tbl>
  </w:body>
</w:document>"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("word/document.xml", doc_xml)
    return buf.getvalue()


def build_sample_xlsx() -> bytes:
    workbook_xml = """<?xml version="1.0" encoding="UTF-8"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
          xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets>
    <sheet name="Assets" sheetId="1" r:id="rId1"/>
  </sheets>
</workbook>"""
    rels_xml = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
</Relationships>"""
    shared_strings = """<?xml version="1.0" encoding="UTF-8"?>
<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <si><t>Host</t></si>
  <si><t>Cores</t></si>
  <si><t>airgap-node-01</t></si>
</sst>"""
    sheet1_xml = """<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>
    <row r="1">
      <c r="A1" t="s"><v>0</v></c>
      <c r="B1" t="s"><v>1</v></c>
      <c r="C1" t="inlineStr"><is><t>Active</t></is></c>
    </row>
    <row r="2">
      <c r="A2" t="s"><v>2</v></c>
      <c r="B2"><v>32</v></c>
      <c r="C2" t="b"><v>1</v></c>
    </row>
  </sheetData>
</worksheet>"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", rels_xml)
        zf.writestr("xl/sharedStrings.xml", shared_strings)
        zf.writestr("xl/worksheets/sheet1.xml", sheet1_xml)
    return buf.getvalue()


def build_sample_xps() -> bytes:
    fpage_xml = """<?xml version="1.0" encoding="UTF-8"?>
<FixedPage xmlns="http://schemas.microsoft.com/xps/2005/06" Width="816" Height="1056">
  <Glyphs OriginX="72" OriginY="100" UnicodeString="XPS Compliance"/>
  <Glyphs OriginX="220" OriginY="100" UnicodeString="Certificate"/>
  <Glyphs OriginX="72" OriginY="140" UnicodeString="Verified offline inside enclave."/>
</FixedPage>"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("Documents/1/Pages/1.fpage", fpage_xml)
    return buf.getvalue()


def build_multipart_body(
    field_name: str,
    filename: str,
    file_bytes: bytes,
    extra_fields: dict[str, str] | None = None,
    boundary: str = "----VergeDocsTestBoundary98765",
) -> tuple[str, bytes]:
    parts: list[bytes] = []
    if extra_fields:
        for k, v in extra_fields.items():
            parts.append(
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{k}"\r\n\r\n'
                f"{v}\r\n".encode("utf-8")
            )
    parts.append(
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'
        f"Content-Type: application/octet-stream\r\n\r\n".encode("utf-8")
        + file_bytes
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    return f"multipart/form-data; boundary={boundary}", b"".join(parts)


# ---------------------------------------------------------------------------
# 1. Offline Ed25519 License System Tests
# ---------------------------------------------------------------------------


class TestOfflineLicensing(unittest.TestCase):
    def setUp(self) -> None:
        self.priv_pem, self.pub_pem = license_manager.generate_keypair()

    def test_uses_real_ed25519(self) -> None:
        self.assertEqual(license_manager.CRYPTO_BACKEND, "ed25519")
        self.assertIn(b"BEGIN PRIVATE KEY", self.priv_pem)
        self.assertIn(b"BEGIN PUBLIC KEY", self.pub_pem)

    def test_issue_and_verify_offline_pem_and_b64url(self) -> None:
        token = license_manager.issue_license(
            self.priv_pem,
            org="Acme Defense Corp",
            tier="sovereign",
            max_cores=32,
            days_valid=365,
        )
        self.assertTrue(token.startswith("vd_airgap_v1."))
        self.assertEqual(len(token.split(".")), 3)

        claims = license_manager.verify_license(token, self.pub_pem)
        self.assertEqual(claims.org, "Acme Defense Corp")
        self.assertEqual(claims.tier, "sovereign")
        self.assertEqual(claims.max_cores, 32)
        self.assertTrue(claims.airgap_only)
        self.assertFalse(claims.watermarked)

        # Compact raw base64url public key must also verify identically
        pub_b64 = license_manager.export_public_key_b64url(self.pub_pem)
        claims2 = license_manager.verify_license(token, pub_b64)
        self.assertEqual(claims2.org, "Acme Defense Corp")

    def test_reject_expired_license(self) -> None:
        now = datetime.now(timezone.utc)
        token = license_manager.issue_license(
            self.priv_pem,
            org="Expired Org",
            issued_at=now - timedelta(days=400),
            expires_at=now - timedelta(days=1),
        )
        with self.assertRaises(license_manager.LicenseError) as ctx:
            license_manager.verify_license(token, self.pub_pem, now=now)
        self.assertEqual(ctx.exception.code, "license_expired")

    def test_reject_tampered_payload(self) -> None:
        token = license_manager.issue_license(self.priv_pem, org="Original Org", max_cores=8)
        prefix, payload_b64, sig_b64 = token.split(".")
        payload = license_manager.decode_unverified_payload(token)
        payload["max_cores"] = 512
        tampered_payload = license_manager._b64url_encode(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        )
        tampered_token = f"{prefix}.{tampered_payload}.{sig_b64}"
        with self.assertRaises(license_manager.LicenseError) as ctx:
            license_manager.verify_license(tampered_token, self.pub_pem)
        self.assertEqual(ctx.exception.code, "license_invalid_signature")

    def test_reject_tampered_signature_and_wrong_key(self) -> None:
        token = license_manager.issue_license(self.priv_pem, org="Valid Org", max_cores=16)
        prefix, payload_b64, sig_b64 = token.split(".")
        flipped = ("A" if sig_b64[0] != "A" else "B") + sig_b64[1:]
        with self.assertRaises(license_manager.LicenseError) as ctx:
            license_manager.verify_license(f"{prefix}.{payload_b64}.{flipped}", self.pub_pem)
        self.assertEqual(ctx.exception.code, "license_invalid_signature")

        _, other_pub = license_manager.generate_keypair()
        with self.assertRaises(license_manager.LicenseError) as ctx2:
            license_manager.verify_license(token, other_pub)
        self.assertEqual(ctx2.exception.code, "license_invalid_signature")

    def test_reject_non_airgap_scope(self) -> None:
        token = license_manager.issue_license(self.priv_pem, org="Cloud Only Org", airgap_only=False)
        with self.assertRaises(license_manager.LicenseError) as ctx:
            license_manager.verify_license(token, self.pub_pem)
        self.assertEqual(ctx.exception.code, "license_scope_invalid")

    def test_keygen_cli_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            keys_dir = Path(tmp) / "keys"
            lic_file = Path(tmp) / "enterprise.lic"

            out1 = io.StringIO()
            with mock.patch("sys.stdout", out1):
                rc1 = keygen_cli.main(["keygen", "--out-dir", str(keys_dir)])
            self.assertEqual(rc1, 0)
            self.assertEqual(json.loads(out1.getvalue())["algorithm"], "ed25519")
            self.assertTrue((keys_dir / "private.pem").is_file())
            self.assertTrue((keys_dir / "public.pem").is_file())

            out2 = io.StringIO()
            with mock.patch("sys.stdout", out2):
                rc2 = keygen_cli.main(
                    [
                        "issue",
                        "--private-key",
                        str(keys_dir / "private.pem"),
                        "--org",
                        "CLI Test Enclave",
                        "--tier",
                        "enterprise",
                        "--max-cores",
                        "24",
                        "--days",
                        "180",
                        "--out",
                        str(lic_file),
                    ]
                )
            self.assertEqual(rc2, 0)
            self.assertTrue(lic_file.is_file())
            self.assertTrue(json.loads(out2.getvalue())["token"].startswith("vd_airgap_v1."))

            out3 = io.StringIO()
            with mock.patch("sys.stdout", out3):
                rc3 = keygen_cli.main(
                    [
                        "verify",
                        "--public-key",
                        str(keys_dir / "public.pem"),
                        "--token",
                        str(lic_file),
                    ]
                )
            self.assertEqual(rc3, 0)
            verified = json.loads(out3.getvalue())
            self.assertTrue(verified["valid"])
            self.assertEqual(verified["org"], "CLI Test Enclave")
            self.assertEqual(verified["max_cores"], 24)

            out4 = io.StringIO()
            with mock.patch("sys.stdout", out4):
                rc4 = keygen_cli.main(["inspect", "--token", str(lic_file)])
            self.assertEqual(rc4, 0)
            inspected = json.loads(out4.getvalue())
            self.assertFalse(inspected["verified"])
            self.assertEqual(inspected["payload"]["org"], "CLI Test Enclave")


# ---------------------------------------------------------------------------
# 2. Deterministic Multi-Format Extractor Tests
# ---------------------------------------------------------------------------


class TestExtractors(unittest.TestCase):
    def _assert_common_schema(self, res: dict, expected_format: str) -> None:
        self.assertEqual(res["format"], expected_format)
        self.assertIn("media_type", res)
        self.assertIsInstance(res["elapsed_ms"], float)
        self.assertIsInstance(res["metadata"], dict)
        self.assertIsInstance(res["tables"], list)
        self.assertIsInstance(res["markdown"], str)
        self.assertTrue(len(res["markdown"]) > 0)
        self.assertIsInstance(res["chunks"], list)
        self.assertTrue(len(res["chunks"]) >= 1)

    def test_extract_primavera_xer(self) -> None:
        res = extractors.extract_document(build_sample_xer(), filename="schedule.xer")
        self._assert_common_schema(res, "xer")
        self.assertEqual(res["metadata"]["project_count"], 1)
        self.assertEqual(res["metadata"]["wbs_count"], 3)
        self.assertEqual(res["metadata"]["task_count"], 2)
        self.assertEqual(res["metadata"]["predecessor_count"], 1)
        table_names = {t["name"] for t in res["tables"]}
        self.assertEqual(table_names, {"PROJECT", "PROJWBS", "TASK", "TASKPRED"})
        self.assertIn("Install 230kV Transformer", res["markdown"])
        self.assertIn("ROOT / ELC", res["markdown"])
        self.assertIn("PR_FS", res["markdown"])

    def test_extract_visio_vsdx(self) -> None:
        res = extractors.extract_document(build_sample_vsdx(), filename="topology.vsdx")
        self._assert_common_schema(res, "vsdx")
        self.assertEqual(res["metadata"]["page_count"], 1)
        self.assertEqual(res["metadata"]["shape_count"], 3)
        self.assertEqual(res["metadata"]["connector_count"], 1)
        self.assertIn("VPC Topology", res["markdown"])
        self.assertIn("Internal API Gateway", res["markdown"])
        self.assertIn("VergeDocs Airgap Node", res["markdown"])
        self.assertIn("mTLS 1.3", res["markdown"])

    def test_extract_ods(self) -> None:
        res = extractors.extract_document(build_sample_ods(), filename="budget.ods")
        self._assert_common_schema(res, "ods")
        self.assertEqual(res["metadata"]["sheet_count"], 1)
        self.assertEqual(res["tables"][0]["name"], "QuarterlyBudget")
        self.assertEqual(res["tables"][0]["rows"][0], ["Infrastructure", "125000", "125000"])

    def test_extract_odt(self) -> None:
        res = extractors.extract_document(build_sample_odt(), filename="policy.odt")
        self._assert_common_schema(res, "odt")
        self.assertIn("# Airgap Compliance Policy", res["markdown"])
        self.assertIn("- Zero outbound internet access", res["markdown"])
        self.assertEqual(res["metadata"]["table_count"], 1)
        self.assertIn("SOC2-CC6.1", res["markdown"])

    def test_extract_odp(self) -> None:
        res = extractors.extract_document(build_sample_odp(), filename="deck.odp")
        self._assert_common_schema(res, "odp")
        self.assertEqual(res["metadata"]["slide_count"], 1)
        self.assertIn("## Architecture Overview", res["markdown"])
        self.assertIn("Speaker Notes", res["markdown"])
        self.assertIn("offline Ed25519", res["markdown"])

    def test_extract_rtf(self) -> None:
        res = extractors.extract_document(build_sample_rtf(), filename="memo.rtf")
        self._assert_common_schema(res, "rtf")
        self.assertNotIn("IgnoredMetadata", res["markdown"])
        self.assertNotIn("Arial", res["markdown"])
        self.assertIn("# Executive Summary", res["markdown"])
        self.assertIn("Café compliance review — all controls passed.", res["markdown"])
        self.assertEqual(res["metadata"]["table_count"], 1)
        self.assertEqual(res["tables"][0]["rows"][0], ["US-Gov", "Approved"])

    def test_extract_irs_fire_masked_and_unmasked(self) -> None:
        raw_fire = build_sample_irs_fire()

        # Default masked + .txt auto-detection
        res_masked = extractors.extract_document(raw_fire, filename="irs_1099_2026.txt")
        self._assert_common_schema(res_masked, "fire")
        self.assertTrue(res_masked["metadata"]["validation"]["tin_masked"])
        self.assertTrue(res_masked["metadata"]["validation"]["f_record_payer_match"])
        self.assertTrue(res_masked["metadata"]["validation"]["f_record_payee_match"])
        self.assertEqual(res_masked["metadata"]["payee_count"], 1)
        self.assertIn("***-**-7777", res_masked["markdown"])
        self.assertNotIn("555667777", res_masked["markdown"])
        self.assertNotIn("555-66-7777", res_masked["markdown"])

        iris_tbl = res_masked["tables"][0]
        self.assertEqual(iris_tbl["name"], "iris_1099_payees")
        self.assertIn("12345.67", iris_tbl["rows"][0])
        self.assertIn("500.00", iris_tbl["rows"][0])

        # Explicit unmasked mode
        res_unmasked = extractors.extract_document(raw_fire, filename="filing.fire", unmask_tin=True)
        self.assertFalse(res_unmasked["metadata"]["validation"]["tin_masked"])
        self.assertIn("555-66-7777", res_unmasked["markdown"])

    def test_extract_eml_and_mbox(self) -> None:
        raw_eml, expected_sha = build_sample_eml()
        res_eml = extractors.extract_document(raw_eml, filename="approval.eml")
        self._assert_common_schema(res_eml, "eml")
        self.assertEqual(res_eml["metadata"]["attachment_count"], 1)
        self.assertEqual(res_eml["metadata"]["attachments"][0]["sha256"], expected_sha)
        self.assertIn("signoff.pdf", res_eml["markdown"])

        res_mbox = extractors.extract_document(build_sample_mbox(), filename="archive.mbox")
        self._assert_common_schema(res_mbox, "mbox")
        self.assertEqual(res_mbox["metadata"]["message_count"], 2)
        self.assertEqual(res_mbox["metadata"]["attachment_count"], 1)

    def test_extract_docx_xlsx_csv_xps(self) -> None:
        res_docx = extractors.extract_document(build_sample_docx(), filename="msa.docx")
        self._assert_common_schema(res_docx, "docx")
        self.assertIn("# Master Services Agreement", res_docx["markdown"])
        self.assertEqual(res_docx["metadata"]["table_count"], 1)

        res_xlsx = extractors.extract_document(build_sample_xlsx(), filename="inventory.xlsx")
        self._assert_common_schema(res_xlsx, "xlsx")
        self.assertEqual(res_xlsx["tables"][0]["name"], "Assets")
        self.assertEqual(res_xlsx["tables"][0]["rows"][0], ["airgap-node-01", "32", "TRUE"])

        res_csv = extractors.extract_document(b"id,status,score\n1,pass,99.5\n", filename="metrics.csv")
        self._assert_common_schema(res_csv, "csv")
        self.assertEqual(res_csv["tables"][0]["rows"][0], ["1", "pass", "99.5"])

        res_xps = extractors.extract_document(build_sample_xps(), filename="cert.xps")
        self._assert_common_schema(res_xps, "xps")
        self.assertIn("XPS Compliance Certificate", res_xps["markdown"])
        self.assertIn("Verified offline inside enclave.", res_xps["markdown"])

    def test_adapter_missing_binary_reports_honestly(self) -> None:
        with mock.patch("extractors.shutil.which", return_value=None):
            for ext in ("pub", "mpp", "mdb", "wpd", "pst"):
                with self.assertRaises(extractors.AdapterUnavailableError) as ctx:
                    extractors.extract_document(b"dummy binary content", filename=f"legacy.{ext}")
                self.assertEqual(ctx.exception.status_code, 501)
                self.assertEqual(ctx.exception.code, "adapter_unavailable")

            catalog = extractors.list_supported_formats()
            adapter_entries = {c["format"]: c for c in catalog if c["mode"] == "adapter"}
            for ext in ("pub", "mpp", "mdb", "accdb", "wpd", "pst"):
                self.assertIn(ext, adapter_entries)
                self.assertFalse(adapter_entries[ext]["available"])


# ---------------------------------------------------------------------------
# 3. Live HTTP API Integration & Zero-Retention Tests
# ---------------------------------------------------------------------------


class TestHttpServerAndZeroRetention(unittest.TestCase):
    def _start_server(
        self,
        lm: license_manager.LicenseManager,
        *,
        quiet_logs: bool = True,
    ) -> tuple[server.VergeDocsAirgapServer, threading.Thread, int]:
        srv = server.create_server("127.0.0.1", 0, license_manager=lm, quiet_logs=quiet_logs)
        port = srv.server_address[1]
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        return srv, thread, port

    def _stop_server(self, srv: server.VergeDocsAirgapServer, thread: threading.Thread) -> None:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=3)

    def _request(
        self,
        port: int,
        method: str,
        path: str,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], dict]:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            resp = conn.getresponse()
            raw = resp.read()
            resp_headers = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, resp_headers, json.loads(raw.decode("utf-8"))
        finally:
            conn.close()

    def test_licensed_http_endpoints_and_multipart_raw_extract(self) -> None:
        priv_pem, pub_pem = license_manager.generate_keypair()
        token = license_manager.issue_license(priv_pem, org="Sovereign Energy LLC", tier="enterprise", max_cores=16)
        lm = license_manager.LicenseManager(license_token=token, public_key=pub_pem, eval_mode=False)

        srv, thread, port = self._start_server(lm)
        try:
            # GET /v1/health
            status, headers, data = self._request(port, "GET", "/v1/health")
            self.assertEqual(status, 200)
            self.assertEqual(headers.get("x-vergedocs-airgap"), "true")
            self.assertEqual(data["status"], "ok")
            self.assertEqual(data["product"], "VergeDocs Airgap")
            self.assertEqual(data["vendor"], "Taurus Silver LLC")
            self.assertTrue(data["airgap"])
            self.assertEqual(data["outbound_egress"], "disabled")
            self.assertTrue(data["license"]["valid"])
            self.assertEqual(data["license"]["org"], "Sovereign Energy LLC")
            self.assertGreaterEqual(data["formats_count"], 19)

            # GET /v1/formats
            status, _, fmt_data = self._request(port, "GET", "/v1/formats")
            self.assertEqual(status, 200)
            fmt_ids = {f["format"] for f in fmt_data["formats"]}
            for required in ("xer", "vsdx", "ods", "odt", "odp", "rtf", "fire", "eml", "mbox", "docx", "xlsx", "csv", "xps"):
                self.assertIn(required, fmt_ids)

            # POST /v1/extract via multipart/form-data (binary VSDX)
            ctype, mp_body = build_multipart_body("file", "network.vsdx", build_sample_vsdx())
            status, _, ext_mp = self._request(
                port,
                "POST",
                "/v1/extract",
                body=mp_body,
                headers={"Content-Type": ctype, "Content-Length": str(len(mp_body))},
            )
            self.assertEqual(status, 200)
            self.assertEqual(ext_mp["mode"], "licensed")
            self.assertEqual(ext_mp["format"], "vsdx")
            self.assertNotIn("evaluation_watermark", ext_mp["metadata"])
            self.assertIn("VergeDocs Airgap Node", ext_mp["markdown"])

            # POST /v1/extract via raw binary body + X-Filename (Primavera XER)
            xer_bytes = build_sample_xer()
            status, _, ext_raw = self._request(
                port,
                "POST",
                "/v1/extract",
                body=xer_bytes,
                headers={
                    "Content-Type": "application/octet-stream",
                    "X-Filename": "project_master.xer",
                    "Content-Length": str(len(xer_bytes)),
                },
            )
            self.assertEqual(status, 200)
            self.assertEqual(ext_raw["format"], "xer")
            self.assertEqual(ext_raw["metadata"]["task_count"], 2)
        finally:
            self._stop_server(srv, thread)

    def test_unlicensed_rejected_and_eval_mode_rate_limited(self) -> None:
        # Unlicensed (no token, eval_mode=False) -> 403
        lm_unlic = license_manager.LicenseManager(license_token="", public_key=None, eval_mode=False)
        srv, thread, port = self._start_server(lm_unlic)
        try:
            xer = build_sample_xer()
            status, _, body = self._request(
                port,
                "POST",
                "/v1/extract",
                body=xer,
                headers={"X-Filename": "test.xer", "Content-Length": str(len(xer))},
            )
            self.assertEqual(status, 403)
            self.assertEqual(body["error"]["code"], "license_required")
        finally:
            self._stop_server(srv, thread)

        # Eval mode (rpm=2) -> first 2 watermarked 200, 3rd -> 429
        lm_eval = license_manager.LicenseManager(license_token="", eval_mode=True, eval_rate_limit_rpm=2)
        srv2, thread2, port2 = self._start_server(lm_eval)
        try:
            xer = build_sample_xer()
            for _ in range(2):
                st, _, res = self._request(
                    port2,
                    "POST",
                    "/v1/extract",
                    body=xer,
                    headers={"X-Filename": "eval.xer", "Content-Length": str(len(xer))},
                )
                self.assertEqual(st, 200)
                self.assertEqual(res["mode"], "evaluation")
                self.assertTrue(res["metadata"].get("evaluation_watermark"))
                self.assertIn("Local Evaluation Mode", res["markdown"])

            st3, hdrs3, res3 = self._request(
                port2,
                "POST",
                "/v1/extract",
                body=xer,
                headers={"X-Filename": "eval.xer", "Content-Length": str(len(xer))},
            )
            self.assertEqual(st3, 429)
            self.assertEqual(res3["error"]["code"], "eval_rate_limited")
            self.assertIn("retry-after", hdrs3)
        finally:
            self._stop_server(srv2, thread2)

    def test_zero_filename_logging(self) -> None:
        lm_eval = license_manager.LicenseManager(license_token="", eval_mode=True, eval_rate_limit_rpm=10)
        srv, thread, port = self._start_server(lm_eval, quiet_logs=False)
        captured = io.StringIO()
        secret_filename = "TOP_SECRET_MERGER_2026_SENSITIVE.xer"
        try:
            xer = build_sample_xer()
            with mock.patch("sys.stderr", captured):
                status, _, _ = self._request(
                    port,
                    "POST",
                    f"/v1/extract?filename={secret_filename}",
                    body=xer,
                    headers={"X-Filename": secret_filename, "Content-Length": str(len(xer))},
                )
            self.assertEqual(status, 200)
            log_output = captured.getvalue()
            self.assertIn("path=/v1/extract", log_output)
            self.assertNotIn(secret_filename, log_output)
            self.assertNotIn("TOP_SECRET", log_output)
        finally:
            self._stop_server(srv, thread)

    def test_zero_leftover_temp_files(self) -> None:
        tmp_root = Path(tempfile.gettempdir())
        before = {p.name for p in tmp_root.glob("vd_airgap_*")}

        # Run multiple native extractions + a failing adapter sandbox simulation
        extractors.extract_document(build_sample_xer(), filename="a.xer")
        extractors.extract_document(build_sample_vsdx(), filename="b.vsdx")
        extractors.extract_document(build_sample_ods(), filename="c.ods")
        extractors.extract_document(build_sample_irs_fire(), filename="d.fire")
        extractors.extract_document(build_sample_docx(), filename="e.docx")

        # Simulate adapter invocation that fails mid-run and assert finally wipes temp dir
        fake_proc = subprocess.CompletedProcess(args=["soffice"], returncode=1, stdout=b"", stderr=b"boom")
        with (
            mock.patch("extractors.shutil.which", return_value="/usr/bin/soffice"),
            mock.patch("extractors._run_subprocess_safe", return_value=fake_proc),
        ):
            with self.assertRaises(extractors.ExtractionError):
                extractors.extract_document(b"corrupt publisher bytes", filename="broken.pub")

        after = {p.name for p in tmp_root.glob("vd_airgap_*")}
        self.assertEqual(after - before, set(), f"Leftover temp entries detected: {after - before}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
