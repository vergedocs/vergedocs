#!/usr/bin/env python3
"""Deterministic synthetic enterprise document corpus generator for VergeDocs.

Generates 6 spec-valid, zero-PII enterprise test fixtures in ./corpus/
alongside a ground-truth manifest.json used by run_benchmark.py to verify
structural extraction completeness and measure parsing latency.

All names, TINs, addresses, emails, and project codes are 100% synthetic.
"""

from __future__ import annotations

import datetime as dt
import json
import zipfile
from email.encoders import encode_base64
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

CORPUS_DIR = Path(__file__).resolve().parent / "corpus"


def _write_zip_deterministic(
    out_path: Path,
    entries: list[tuple[str, bytes, int]],
) -> None:
    """Write a reproducible ZIP archive with fixed timestamps."""
    fixed_dt = (2026, 12, 1, 12, 0, 0)
    with zipfile.ZipFile(out_path, "w") as zf:
        for arcname, data, compress_type in entries:
            info = zipfile.ZipInfo(filename=arcname, date_time=fixed_dt)
            info.compress_type = compress_type
            info.external_attr = 0o644 << 16
            zf.writestr(info, data)


def generate_xer(out_path: Path) -> dict[str, Any]:
    """Generate a realistic Oracle Primavera P6 .xer construction schedule."""
    lines: list[str] = [
        "ERMHDR\t20.12\t2026-12-01\tProject\tvergedocs\tVergeDocs Benchmark\tUSD",
        "%T\tCURRTYPE",
        "%F\tcurr_id\tdecimal_digit_cnt\tcurr_symbol\tdecimal_symbol\tdigit_group_symbol\tpos_curr_fmt_type\tneg_curr_fmt_type\tcurr_type\tcurr_short_name\tgroup_digit_cnt\tbase_exch_rate",
        "%R\t1\t2\t$\t.\t,\t#1.1\t(#1.1)\tUS Dollar\tUSD\t3\t1",
        "%T\tPROJECT",
        "%F\tproj_id\tproj_short_name\tplan_start_date\tplan_end_date\tsum_data_flag\tlast_recalc_date",
        "%R\t1001\tNMC-PH2\t2027-01-04 08:00\t2028-06-30 17:00\tY\t2026-12-01 08:00",
    ]

    wbs_nodes = [
        (2001, 1001, "", "NMC-PH2", "Northgate Medical Center Phase II Expansion"),
        (2002, 1001, "2001", "1.0", "Preconstruction & Site Mobilization"),
        (2003, 1001, "2001", "2.0", "Earthwork, Shoring & Deep Foundations"),
        (2004, 1001, "2001", "3.0", "Structural Steel & Concrete Core"),
        (2005, 1001, "2001", "4.0", "Building Envelope & Curtain Wall"),
        (2006, 1001, "2001", "5.0", "MEP Rough-In & Medical Gas Systems"),
        (2007, 1001, "2001", "6.0", "Interior Buildout & Clinical Finishes"),
        (2008, 1001, "2001", "7.0", "Commissioning, AHJ Inspection & Closeout"),
    ]
    lines.append("%T\tPROJWBS")
    lines.append("%F\twbs_id\tproj_id\tparent_wbs_id\twbs_short_name\twbs_name")
    for wbs_id, proj_id, parent_id, short_name, name in wbs_nodes:
        lines.append(f"%R\t{wbs_id}\t{proj_id}\t{parent_id}\t{short_name}\t{name}")

    task_templates = [
        (2002, "MOB", [
            "Notice to Proceed & Master Schedule Baseline",
            "Site Survey, Utility Locates & Staging Fence",
            "Temporary Power, Trailers & SWPPP Controls",
            "Long-Lead Switchgear Submittal & Approval",
            "Medical Imaging Shielding Shop Drawings",
            "Tower Crane Foundation Engineering & Permit",
            "Structural Steel Mill Order & Fabrication",
            "Curtain Wall Mockup Performance Testing",
        ]),
        (2003, "FND", [
            "Mass Excavation & Soil Stabilization",
            "Secant Pile Perimeter Shoring Wall",
            "Dewatering Wellpoints & Sump Installation",
            "Drilled Caissons — East Clinical Wing",
            "Drilled Caissons — West Surgical Tower",
            "Elevator Pit Mat Slab & Waterproofing",
            "Grade Beams, Pile Caps & Tie-Down Anchors",
            "Under-Slab Plumbing, Conduit & Vapor Barrier",
            "Level 1 Slab-on-Grade Concrete Placement",
        ]),
        (2004, "STR", [
            "Tower Crane Erection & Load Certification",
            "Core Shear Wall Formwork & Pour L1-L2",
            "Structural Steel Erection Sequence 1 (L1-L2)",
            "Metal Decking & Stud Welding Sequence 1",
            "Composite Slab Pour — Level 2 Surgical Deck",
            "Core Shear Wall Formwork & Pour L3-L4",
            "Structural Steel Erection Sequence 2 (L3-L4)",
            "Metal Decking & Stud Welding Sequence 2",
            "Composite Slab Pour — Level 3 & Level 4",
            "Penthouse Mechanical Steel & Roof Deck",
            "Spray-Applied Structural Fireproofing",
        ]),
        (2005, "ENV", [
            "Exterior Cold-Formed Metal Framing",
            "Fluid-Applied Air & Moisture Barrier",
            "Unitized Curtain Wall Anchors & Mullions",
            "High-Performance Glazing Installation — North/East",
            "High-Performance Glazing Installation — South/West",
            "Roofing Membrane, Insulation & Parapet Coping",
            "Penthouse Acoustic Louvers & Equipment Curbs",
            "Building Envelope Water Penetration Test",
        ]),
        (2006, "MEP", [
            "Main Electrical Switchgear & Generator Set",
            "Chiller Plant & Cooling Tower Rigging",
            "Air Handling Unit Placement — Penthouse",
            "Primary Ductwork Risers & VAV Boxes",
            "Medical Gas Manifold, Copper Piping & Brazing",
            "Fire Protection Risers & Sprinkler Mains",
            "Normal & Emergency Electrical Feeder Pulls",
            "Low-Voltage Nurse Call & Telemetry Conduits",
            "Pneumatic Tube Station & Transfer Piping",
            "Building Automation System Controls Rough-In",
        ]),
        (2007, "INT", [
            "Interior Metal Stud Framing & Lead-Lined Partitions",
            "In-Wall MEP Rough-In Inspection & Sign-Off",
            "Gypsum Board Hang, Tape & Level-4 Finish",
            "Operating Room Booms & Ceiling Grid Framing",
            "Epoxy Terrazzo & Welded Sheet Vinyl Flooring",
            "Casework, Solid-Surface Counters & Nurse Stations",
            "Doors, Frames, Hardware & Access Control",
            "Acoustical Ceiling Tile & Cleanroom HEPA Diffusers",
        ]),
        (2008, "COM", [
            "HVAC Test, Adjust & Balance (TAB)",
            "Emergency Generator Load Bank & Transfer Test",
            "Medical Gas Purity & Pressure Certification",
            "Fire Alarm, Smoke Control & Life Safety Test",
            "State Department of Health Licensing Walk",
            "Owner Training, O&M Manuals & Substantial Completion",
        ]),
    ]

    lines.append("%T\tTASK")
    lines.append(
        "%F\ttask_id\tproj_id\twbs_id\ttask_code\tstatus_code\ttask_name\t"
        "target_drtn_hr_cnt\ttotal_float_hr_cnt\ttarget_start_date\ttarget_end_date\tdriving_path_flag"
    )

    base_date = dt.datetime(2027, 1, 4, 8, 0)
    tasks_meta: list[tuple[int, int, str, bool]] = []
    task_id = 3001
    day_cursor = 0
    for wbs_id, prefix, names in task_templates:
        for idx, name in enumerate(names, start=1):
            code = f"{prefix}-{idx * 10:03d}"
            dur_days = 5 + ((task_id * 3) % 12)
            dur_hours = dur_days * 8
            is_critical = (idx % 3 == 1) or wbs_id in (2004, 2008)
            float_hours = 0 if is_critical else ((idx * 16) % 96) + 8
            start_dt = base_date + dt.timedelta(days=day_cursor)
            end_dt = start_dt + dt.timedelta(days=dur_days)
            status = "TK_Complete" if task_id <= 3005 else ("TK_Active" if task_id <= 3010 else "TK_NotStart")
            driving = "Y" if is_critical else "N"
            lines.append(
                f"%R\t{task_id}\t1001\t{wbs_id}\t{code}\t{status}\t{name}\t"
                f"{dur_hours}\t{float_hours}\t{start_dt.strftime('%Y-%m-%d %H:%M')}\t"
                f"{end_dt.strftime('%Y-%m-%d %H:%M')}\t{driving}"
            )
            tasks_meta.append((task_id, wbs_id, code, is_critical))
            day_cursor += 6
            task_id += 1

    # Predecessors: linear chain + cross-discipline ties
    lines.append("%T\tTASKPRED")
    lines.append("%F\ttask_pred_id\ttask_id\tpred_task_id\tproj_id\tpred_proj_id\tpred_type\tlag_hr_cnt")
    pred_id = 5001
    pred_count = 0
    for i in range(1, len(tasks_meta)):
        curr_tid = tasks_meta[i][0]
        prev_tid = tasks_meta[i - 1][0]
        pred_type = "PR_FS" if i % 5 != 0 else "PR_SS"
        lag = 0 if pred_type == "PR_FS" else 16
        lines.append(f"%R\t{pred_id}\t{curr_tid}\t{prev_tid}\t1001\t1001\t{pred_type}\t{lag}")
        pred_id += 1
        pred_count += 1
    # Add 6 cross-discipline logic links
    cross_links = [
        (3018, 3007, "PR_FS", 0),
        (3029, 3008, "PR_FS", 0),
        (3037, 3004, "PR_FS", 0),
        (3045, 3005, "PR_FS", 0),
        (3055, 3036, "PR_FS", 8),
        (3060, 3054, "PR_FS", 0),
    ]
    for tid, ptid, ptype, lag in cross_links:
        lines.append(f"%R\t{pred_id}\t{tid}\t{ptid}\t1001\t1001\t{ptype}\t{lag}")
        pred_id += 1
        pred_count += 1

    # Resources
    resources = [
        (4001, "PM-LEAD", "Senior Project Manager", "RT_Labor"),
        (4002, "EXC-CREW", "Earthwork & Shoring Crew", "RT_Labor"),
        (4003, "STL-IRON", "Structural Ironworkers", "RT_Labor"),
        (4004, "CRANE-01", "Potain Tower Crane #1", "RT_Equip"),
        (4005, "GLZ-CREW", "Curtain Wall Glazing Crew", "RT_Labor"),
        (4006, "MEP-ELEC", "Electrical & Switchgear Crew", "RT_Labor"),
        (4007, "MEP-HVAC", "Mechanical & Sheetmetal Crew", "RT_Labor"),
        (4008, "MED-GAS", "Certified Medical Gas Brazer", "RT_Labor"),
        (4009, "INT-FIN", "Clinical Finishes Crew", "RT_Labor"),
        (4010, "CX-ENG", "Commissioning Authority (CxA)", "RT_Labor"),
    ]
    lines.append("%T\tRSRC")
    lines.append("%F\trsrc_id\trsrc_short_name\trsrc_name\trsrc_type")
    for rid, rshort, rname, rtype in resources:
        lines.append(f"%R\t{rid}\t{rshort}\t{rname}\t{rtype}")

    lines.append("%T\tTASKRSRC")
    lines.append("%F\ttaskrsrc_id\ttask_id\tproj_id\trsrc_id\ttarget_qty")
    for idx, (tid, _, _, _) in enumerate(tasks_meta, start=1):
        rid = resources[(idx - 1) % len(resources)][0]
        qty = 40 + ((idx * 12) % 160)
        lines.append(f"%R\t{6000 + idx}\t{tid}\t1001\t{rid}\t{qty}")

    lines.append("%E")
    content = "\r\n".join(lines) + "\r\n"
    out_path.write_bytes(content.encode("utf-8"))

    critical_count = sum(1 for _, _, _, c in tasks_meta if c)
    return {
        "file": out_path.name,
        "format": "xer",
        "bytes": out_path.stat().st_size,
        "tables": 7,
        "projects": 1,
        "wbs_nodes": len(wbs_nodes),
        "tasks": len(tasks_meta),
        "critical_tasks": critical_count,
        "predecessors": pred_count,
        "resources": len(resources),
    }


def generate_vsdx(out_path: Path) -> dict[str, Any]:
    """Generate a spec-valid Visio .vsdx OPC ZIP diagram with 2 pages, nodes & connectors."""
    ns_v = "http://schemas.microsoft.com/office/visio/2012/main"
    ns_r = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

    page1_nodes = [
        (1, "Edge WAF & DDoS Shield", 1.5, 9.5),
        (2, "External HTTPS Load Balancer", 4.5, 9.5),
        (3, "DMZ Inspection Firewall", 7.5, 9.5),
        (4, "API Gateway Cluster (TLS 1.3)", 4.5, 7.5),
        (5, "Identity Broker (OIDC / SAML)", 1.5, 7.5),
        (6, "VergeDocs Airgap Worker Pod A", 3.0, 5.5),
        (7, "VergeDocs Airgap Worker Pod B", 6.0, 5.5),
        (8, "Ephemeral RAM Scratch Pool", 9.0, 5.5),
        (9, "Primary PostgreSQL 16 (Metadata)", 3.0, 3.0),
        (10, "Standby Read Replica DB", 6.0, 3.0),
        (11, "Hardware KMS / HSM Vault", 1.5, 3.0),
        (12, "Immutable SIEM Audit Collector", 9.0, 3.0),
    ]
    page1_edges = [
        (101, 1, 2, "HTTPS 443"),
        (102, 2, 3, "mTLS Inspect"),
        (103, 3, 4, "Verified Ingress"),
        (104, 4, 5, "JWT Introspect"),
        (105, 4, 6, "gRPC Extract A"),
        (106, 4, 7, "gRPC Extract B"),
        (107, 6, 8, "Zero-Disk Buffer"),
        (108, 7, 8, "Zero-Disk Buffer"),
        (109, 6, 9, "Audit Telemetry"),
        (110, 7, 9, "Audit Telemetry"),
        (111, 9, 10, "WAL Streaming"),
        (112, 9, 11, "Envelope DEK"),
        (113, 6, 12, "Syslog TLS"),
        (114, 7, 12, "Syslog TLS"),
    ]

    page2_nodes = [
        (201, "Primary Region (us-west-2)", 2.0, 7.0),
        (202, "Secondary DR Region (us-east-2)", 7.0, 7.0),
        (203, "Encrypted Object Snapshot", 4.5, 5.0),
        (204, "Airgap Container Registry Mirror", 2.0, 3.0),
        (205, "Automated Health Probe", 4.5, 3.0),
        (206, "Global Anycast DNS Failover", 7.0, 3.0),
    ]
    page2_edges = [
        (301, 201, 203, "Hourly Encrypted Sync"),
        (302, 203, 202, "Cross-Region Restore"),
        (303, 204, 201, "Signed Image Pull"),
        (304, 204, 202, "Signed Image Pull"),
        (305, 205, 201, "Liveness Check"),
        (306, 205, 206, "Failover Trigger"),
    ]

    def build_page_xml(nodes: list[tuple[int, str, float, float]], edges: list[tuple[int, int, int, str]]) -> bytes:
        shapes_xml: list[str] = []
        for sid, label, x, y in nodes:
            shapes_xml.append(
                f'    <Shape ID="{sid}" NameU="Node.{sid}" Type="Shape">\n'
                f'      <Cell N="PinX" V="{x:.2f}"/>\n'
                f'      <Cell N="PinY" V="{y:.2f}"/>\n'
                f'      <Cell N="Width" V="2.20"/>\n'
                f'      <Cell N="Height" V="0.80"/>\n'
                f'      <Text>{escape(label)}</Text>\n'
                f'    </Shape>'
            )
        connects_xml: list[str] = []
        for eid, src, dst, label in edges:
            shapes_xml.append(
                f'    <Shape ID="{eid}" NameU="Dynamic connector.{eid}" Type="Shape">\n'
                f'      <Cell N="ObjType" V="2"/>\n'
                f'      <Text>{escape(label)}</Text>\n'
                f'    </Shape>'
            )
            connects_xml.append(
                f'    <Connect FromSheet="{eid}" FromCell="BeginX" ToSheet="{src}" ToCell="PinX"/>\n'
                f'    <Connect FromSheet="{eid}" FromCell="EndX" ToSheet="{dst}" ToCell="PinX"/>'
            )
        xml_str = (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            f'<PageContents xmlns="{ns_v}" xmlns:r="{ns_r}" xml:space="preserve">\n'
            '  <Shapes>\n'
            + "\n".join(shapes_xml)
            + '\n  </Shapes>\n'
            '  <Connects>\n'
            + "\n".join(connects_xml)
            + '\n  </Connects>\n'
            '</PageContents>\n'
        )
        return xml_str.encode("utf-8")

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
        '  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
        '  <Default Extension="xml" ContentType="application/xml"/>\n'
        '  <Override PartName="/visio/document.xml" ContentType="application/vnd.ms-visio.drawing.main+xml"/>\n'
        '  <Override PartName="/visio/pages/pages.xml" ContentType="application/vnd.ms-visio.pages+xml"/>\n'
        '  <Override PartName="/visio/pages/page1.xml" ContentType="application/vnd.ms-visio.page+xml"/>\n'
        '  <Override PartName="/visio/pages/page2.xml" ContentType="application/vnd.ms-visio.page+xml"/>\n'
        '</Types>\n'
    ).encode("utf-8")

    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        '  <Relationship Id="rId1" Type="http://schemas.microsoft.com/visio/2010/relationships/document" Target="visio/document.xml"/>\n'
        '</Relationships>\n'
    ).encode("utf-8")

    document_xml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<VisioDocument xmlns="{ns_v}" xmlns:r="{ns_r}">\n'
        '  <DocumentProperties>\n'
        '    <Title>Enterprise Zero-Egress VPC Architecture</Title>\n'
        '    <Creator>VergeDocs Benchmark Suite</Creator>\n'
        '  </DocumentProperties>\n'
        '</VisioDocument>\n'
    ).encode("utf-8")

    doc_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        '  <Relationship Id="rId1" Type="http://schemas.microsoft.com/visio/2010/relationships/pages" Target="pages/pages.xml"/>\n'
        '</Relationships>\n'
    ).encode("utf-8")

    pages_xml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<Pages xmlns="{ns_v}" xmlns:r="{ns_r}">\n'
        '  <Page ID="0" NameU="Core Production VPC" Name="Core Production VPC">\n'
        '    <Rel r:id="rId1"/>\n'
        '  </Page>\n'
        '  <Page ID="1" NameU="Disaster Recovery" Name="Disaster Recovery">\n'
        '    <Rel r:id="rId2"/>\n'
        '  </Page>\n'
        '</Pages>\n'
    ).encode("utf-8")

    pages_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        '  <Relationship Id="rId1" Type="http://schemas.microsoft.com/visio/2010/relationships/page" Target="page1.xml"/>\n'
        '  <Relationship Id="rId2" Type="http://schemas.microsoft.com/visio/2010/relationships/page" Target="page2.xml"/>\n'
        '</Relationships>\n'
    ).encode("utf-8")

    entries = [
        ("[Content_Types].xml", content_types, zipfile.ZIP_DEFLATED),
        ("_rels/.rels", root_rels, zipfile.ZIP_DEFLATED),
        ("visio/document.xml", document_xml, zipfile.ZIP_DEFLATED),
        ("visio/_rels/document.xml.rels", doc_rels, zipfile.ZIP_DEFLATED),
        ("visio/pages/pages.xml", pages_xml, zipfile.ZIP_DEFLATED),
        ("visio/pages/_rels/pages.xml.rels", pages_rels, zipfile.ZIP_DEFLATED),
        ("visio/pages/page1.xml", build_page_xml(page1_nodes, page1_edges), zipfile.ZIP_DEFLATED),
        ("visio/pages/page2.xml", build_page_xml(page2_nodes, page2_edges), zipfile.ZIP_DEFLATED),
    ]
    _write_zip_deterministic(out_path, entries)

    return {
        "file": out_path.name,
        "format": "vsdx",
        "bytes": out_path.stat().st_size,
        "pages": 2,
        "nodes": len(page1_nodes) + len(page2_nodes),
        "connectors": len(page1_edges) + len(page2_edges),
        "total_shapes": len(page1_nodes) + len(page2_nodes) + len(page1_edges) + len(page2_edges),
    }


def generate_ods(out_path: Path) -> dict[str, Any]:
    """Generate a spec-valid OpenDocument Spreadsheet (.ods) with 3 sheets."""
    departments = [
        ("ENG", "Platform Engineering", 420000.00),
        ("SEC", "Security & Compliance", 185000.00),
        ("INF", "Cloud Infrastructure", 295000.00),
        ("OPS", "Customer Operations", 160000.00),
        ("FIN", "Finance & Treasury", 140000.00),
        ("LEG", "Legal & Contracts", 125000.00),
        ("PRD", "Product Management", 210000.00),
        ("GTM", "Enterprise Revenue", 265000.00),
    ]
    accounts = [
        ("5010", "Compute & Bare-Metal Hosting", "Expense"),
        ("5020", "Hardware Security Modules & KMS", "Expense"),
        ("5100", "Software Licenses & Build Tooling", "Expense"),
        ("5210", "External SOC 2 & Penetration Audit", "Expense"),
        ("5300", "Commercial General Liability Insurance", "Expense"),
        ("5400", "Enterprise Support & SLA Tooling", "Expense"),
        ("6100", "Payroll & Engineering Benefits", "Expense"),
        ("6200", "Legal Retainer & IP Filings", "Expense"),
        ("4010", "Cloud API Subscription Revenue", "Revenue"),
        ("4020", "Airgap VPC Annual License Revenue", "Revenue"),
        ("4030", "Enterprise Support SLA Revenue", "Revenue"),
        ("1010", "Operating Cash Account", "Asset"),
        ("1200", "Accounts Receivable — Net 30", "Asset"),
        ("2010", "Accounts Payable", "Liability"),
        ("2200", "Deferred Annual License Revenue", "Liability"),
        ("3010", "Member Capital & Retained Earnings", "Equity"),
    ]

    def cell_str(val: str) -> str:
        return f'<table:table-cell office:value-type="string"><text:p>{escape(val)}</text:p></table:table-cell>'

    def cell_num(val: float, currency: bool = False) -> str:
        if currency:
            return (
                f'<table:table-cell office:value-type="currency" office:currency="USD" office:value="{val:.2f}">'
                f'<text:p>${val:,.2f}</text:p></table:table-cell>'
            )
        return f'<table:table-cell office:value-type="float" office:value="{val:.2f}"><text:p>{val:.2f}</text:p></table:table-cell>'

    def row_xml(cells: list[str]) -> str:
        return "<table:table-row>" + "".join(cells) + "</table:table-row>"

    # Sheet 1: General_Ledger (1 header + 48 rows)
    gl_rows = [
        row_xml([cell_str(h) for h in [
            "Journal_ID", "Posting_Date", "Account", "Dept", "Memo", "Debit_USD", "Credit_USD", "Status"
        ]])
    ]
    dept_actuals: dict[str, float] = {code: 0.0 for code, _, _ in departments}
    start_date = dt.date(2026, 1, 5)
    for i in range(48):
        jid = f"JE-2026-{i + 1:04d}"
        pdate = (start_date + dt.timedelta(days=i * 7)).isoformat()
        dept_code, dept_name, _ = departments[i % len(departments)]
        acct_code, acct_name, acct_type = accounts[i % 11]
        amount = round(2450.00 + ((i * 731) % 18500) + (i * 0.25), 2)
        if acct_type == "Revenue":
            debit, credit = 0.0, amount
        else:
            debit, credit = amount, 0.0
            dept_actuals[dept_code] += amount
        status = "Posted" if i < 44 else "Pending_Review"
        gl_rows.append(row_xml([
            cell_str(jid),
            cell_str(pdate),
            cell_str(f"{acct_code} {acct_name}"),
            cell_str(dept_code),
            cell_str(f"{dept_name} — Period {1 + (i // 4):02d} Allocation"),
            cell_num(debit, currency=True),
            cell_num(credit, currency=True),
            cell_str(status),
        ]))

    # Sheet 2: Dept_Summary (1 header + 8 rows)
    dept_rows = [
        row_xml([cell_str(h) for h in ["Dept_Code", "Department_Name", "Annual_Budget_USD", "YTD_Actual_USD", "Variance_USD"]])
    ]
    for code, name, budget in departments:
        actual = round(dept_actuals[code], 2)
        variance = round(budget - actual, 2)
        dept_rows.append(row_xml([
            cell_str(code),
            cell_str(name),
            cell_num(budget, currency=True),
            cell_num(actual, currency=True),
            cell_num(variance, currency=True),
        ]))

    # Sheet 3: Chart_of_Accounts (1 header + 16 rows)
    coa_rows = [
        row_xml([cell_str(h) for h in ["Account_Code", "Account_Name", "Classification"]])
    ]
    for code, name, cls in accounts:
        coa_rows.append(row_xml([cell_str(code), cell_str(name), cell_str(cls)]))

    content_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<office:document-content'
        ' xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"'
        ' xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"'
        ' xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"'
        ' office:version="1.2">\n'
        '  <office:body>\n'
        '    <office:spreadsheet>\n'
        '      <table:table table:name="General_Ledger">\n'
        + "\n".join("        " + r for r in gl_rows)
        + '\n      </table:table>\n'
        '      <table:table table:name="Dept_Summary">\n'
        + "\n".join("        " + r for r in dept_rows)
        + '\n      </table:table>\n'
        '      <table:table table:name="Chart_of_Accounts">\n'
        + "\n".join("        " + r for r in coa_rows)
        + '\n      </table:table>\n'
        '    </office:spreadsheet>\n'
        '  </office:body>\n'
        '</office:document-content>\n'
    ).encode("utf-8")

    mimetype = b"application/vnd.oasis.opendocument.spreadsheet"
    manifest_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2">\n'
        '  <manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.spreadsheet"/>\n'
        '  <manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>\n'
        '  <manifest:file-entry manifest:full-path="meta.xml" manifest:media-type="text/xml"/>\n'
        '  <manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/>\n'
        '</manifest:manifest>\n'
    ).encode("utf-8")

    meta_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<office:document-meta xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"'
        ' xmlns:dc="http://purl.org/dc/elements/1.1/" office:version="1.2">\n'
        '  <office:meta>\n'
        '    <dc:title>FY2026 Consolidated Operating Ledger (Synthetic)</dc:title>\n'
        '    <dc:creator>VergeDocs Benchmark Suite</dc:creator>\n'
        '  </office:meta>\n'
        '</office:document-meta>\n'
    ).encode("utf-8")

    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<office:document-styles xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" office:version="1.2"/>\n'
    ).encode("utf-8")

    entries = [
        ("mimetype", mimetype, zipfile.ZIP_STORED),
        ("META-INF/manifest.xml", manifest_xml, zipfile.ZIP_DEFLATED),
        ("meta.xml", meta_xml, zipfile.ZIP_DEFLATED),
        ("styles.xml", styles_xml, zipfile.ZIP_DEFLATED),
        ("content.xml", content_xml, zipfile.ZIP_DEFLATED),
    ]
    _write_zip_deterministic(out_path, entries)

    total_rows = len(gl_rows) + len(dept_rows) + len(coa_rows)
    total_cells = len(gl_rows) * 8 + len(dept_rows) * 5 + len(coa_rows) * 3
    return {
        "file": out_path.name,
        "format": "ods",
        "bytes": out_path.stat().st_size,
        "sheets": 3,
        "rows": total_rows,
        "cells": total_cells,
    }


def generate_rtf(out_path: Path) -> dict[str, Any]:
    """Generate a multi-section formatted RTF legal brief with an embedded exhibit table."""
    sections = [
        (
            "I. PRELIMINARY STATEMENT",
            "Plaintiff Meridian Infrastructure Holdings LLC respectfully submits this Memorandum of Points "
            "and Authorities in support of its Motion for Partial Summary Judgment on Count I (Breach of "
            "Master Supply Agreement). The evidentiary record establishes beyond genuine dispute that "
            "Defendant Cascade Telemetry Corp. failed to deliver contracted substation switchgear within "
            "the milestone window specified in Section 4.2(b) of the Agreement, triggering liquidated "
            "delay credits totaling $412,500.00 under Schedule C."
        ),
        (
            "II. JURISDICTION AND VENUE",
            "This Court exercises diversity jurisdiction pursuant to 28 U.S.C. \\'a7 1332(a)(1) because the "
            "parties are citizens of different states and the amount in controversy exceeds $75,000.00, "
            "exclusive of interest and costs. Venue is proper in this District under 28 U.S.C. \\'a7 1391(b)(2) "
            "and Section 14.3 of the Master Supply Agreement, which designates the federal and state courts "
            "located in Maricopa County as the exclusive forum for contract enforcement."
        ),
        (
            "III. STATEMENT OF UNDISPUTED MATERIAL FACTS",
            "On March 14, 2025, the parties executed Master Supply Agreement No. MSA-2025-0881 governing "
            "the fabrication, factory acceptance testing, and delivery of six medium-voltage switchgear "
            "lineups. Under Exhibit B, Factory Acceptance Testing (FAT) was scheduled for completion no "
            "later than August 15, 2026, with final on-site commissioning targeted for October 1, 2026. "
            "Contemporaneous Primavera P6 schedule revisions and written change-order correspondence "
            "confirm that Defendant never submitted a force majeure notice under Section 9.1 prior to "
            "missing the August 15 FAT milestone."
        ),
        (
            "IV. LEGAL STANDARD FOR SUMMARY JUDGMENT",
            "Summary judgment is mandatory when the movant demonstrates that there is no genuine dispute "
            "as to any material fact and the movant is entitled to judgment as a matter of law. Fed. R. "
            "Civ. P. 56(a). Where contract interpretation turns solely on unambiguous written instruments "
            "and authenticated delivery logs, resolution on summary judgment avoids needless trial expense "
            "and narrows remaining damages discovery."
        ),
        (
            "V. ARGUMENT",
            "A. The Unambiguous Text of Section 4.2(b) Establishes a Firm Delivery Covenant. Time-of-the-"
            "essence clauses in commercial infrastructure procurement agreements are enforced strictly as "
            "written. B. Schedule C Liquidated Delay Credits Are Reasonable and Enforceable. At $2,500.00 "
            "per calendar day capped at 10% of equipment value, the credit reflects a rational pre-estimate "
            "of crane standby and general-conditions overhead rather than an unlawful penalty. C. Defendant "
            "Waived Any Excusable Delay Defense by Omitting Written Notice Within Ten Business Days."
        ),
        (
            "VI. CONCLUSION AND PRAYER FOR RELIEF",
            "For the foregoing reasons, Plaintiff respectfully requests that this Court enter partial "
            "summary judgment in favor of Plaintiff on Count I, enforce the Schedule C delay credit of "
            "$412,500.00, and schedule a status conference on remaining incidental damages."
        ),
    ]

    exhibits = [
        ("Exhibit A", "MSA-2025-0881", "Executed Master Supply Agreement (2025-03-14)"),
        ("Exhibit B", "SCHED-B-REV2", "Baseline FAT & Delivery Milestone Schedule"),
        ("Exhibit C", "SCHED-C-LD", "Liquidated Delay Credit Formula ($2,500/day)"),
        ("Exhibit D", "FAT-LOG-0819", "Factory Acceptance Test Deficiency Report"),
        ("Exhibit E", "P6-UPD-2026Q3", "Certified Critical Path Schedule Impact Analysis"),
        ("Exhibit F", "CORR-2026-09", "Formal Notice of Default & Cure Demand Letter"),
    ]

    rtf_parts = [
        r"{\rtf1\ansi\ansicpg1252\deff0",
        r"{\fonttbl{\f0\froman\fcharset0 Georgia;}{\f1\fswiss\fcharset0 Arial;}}",
        r"{\colortbl;\red8\green27\blue20;\red46\green90\blue68;\red60\green60\blue60;}",
        r"{\info{\title Motion for Partial Summary Judgment (Synthetic Benchmark)}{\author Meridian Counsel LLP}}",
        r"\viewkind4\uc1\pard\qc\cf1\f1\fs28\b UNITED STATES DISTRICT COURT\par",
        r"\fs22 DISTRICT OF ARIZONA (SYNTHETIC BENCHMARK FIXTURE)\par",
        r"\pard\ql\cf0\f0\fs22\b0\par",
        r"\b MERIDIAN INFRASTRUCTURE HOLDINGS LLC, \b0 Plaintiff, v. \b CASCADE TELEMETRY CORP., \b0 Defendant.\par",
        r"\b Case No. 2026-CV-04819-PHX \b0\emdash\b MEMORANDUM OF POINTS AND AUTHORITIES\b0\par\par",
    ]

    for heading, body in sections:
        rtf_parts.append(rf"\pard\sa120\cf2\f1\fs24\b {heading}\b0\par")
        rtf_parts.append(rf"\pard\sa180\cf0\f0\fs22 {body}\par")

    rtf_parts.append(r"\pard\sa120\cf2\f1\fs24\b APPENDIX: SCHEDULE OF AUTHENTICATED EXHIBITS\b0\par")
    rtf_parts.append(r"\trowd\trgaph108\cellx2200\cellx4600\cellx9600\b Exhibit\cell Document ID\cell Description\b0\cell\row")
    for ex, doc_id, desc in exhibits:
        rtf_parts.append(
            rf"\trowd\trgaph108\cellx2200\cellx4600\cellx9600 {ex}\cell {doc_id}\cell {desc}\cell\row"
        )

    rtf_parts.append(r"\pard\sa120\par\f0\fs22 Respectfully submitted, December 1, 2026.\par")
    rtf_parts.append(r"\b MERIDIAN COUNSEL LLP\b0\par Elena Vasquez, Esq. (Synthetic Bar No. 000001)\par")
    rtf_parts.append("}")

    text = "\r\n".join(rtf_parts) + "\r\n"
    out_path.write_bytes(text.encode("ascii"))

    return {
        "file": out_path.name,
        "format": "rtf",
        "bytes": out_path.stat().st_size,
        "sections": len(sections),
        "exhibit_rows": len(exhibits),
        "has_table": True,
    }


def _place(buf: list[str], start_1based: int, width: int, value: str, right: bool = False, fill: str = " ") -> None:
    """Place a fixed-width field into a 750-character IRS Pub 1220 record buffer."""
    val = value[:width]
    padded = val.rjust(width, fill) if right else val.ljust(width, fill)
    idx = start_1based - 1
    buf[idx : idx + width] = list(padded)


def generate_irs_fire(out_path: Path) -> dict[str, Any]:
    """Generate a valid 750-byte fixed-width IRS Pub 1220 FIRE 1099-NEC file (synthetic TINs only)."""
    records: list[str] = []
    seq = 1

    # T Record — Transmitter
    t = [" "] * 750
    _place(t, 1, 1, "T")
    _place(t, 2, 4, "2026")
    _place(t, 6, 1, " ")
    _place(t, 7, 9, "000000001")  # Strictly synthetic dummy TIN
    _place(t, 16, 5, "00000")     # Synthetic TCC
    _place(t, 28, 1, "T")         # Test File Indicator = 'T'
    _place(t, 30, 40, "TAURUS SILVER BENCHMARK TRANSMITTER")
    _place(t, 110, 40, "TAURUS SILVER SYNTHETIC CO")
    _place(t, 190, 40, "100 BENCHMARK PLAZA SUITE 400")
    _place(t, 230, 40, "PHOENIX")
    _place(t, 270, 2, "AZ")
    _place(t, 272, 9, "850040000")
    _place(t, 296, 8, "00000025", right=True, fill="0")
    _place(t, 304, 40, "COMPLIANCE BENCHMARK DESK")
    _place(t, 344, 15, "6025550100")
    _place(t, 359, 50, "compliance@example.test")
    _place(t, 500, 8, str(seq), right=True, fill="0")
    records.append("".join(t))
    seq += 1

    # A Record — Payer
    a = [" "] * 750
    _place(a, 1, 1, "A")
    _place(a, 2, 4, "2026")
    _place(a, 12, 9, "000000002")  # Strictly synthetic dummy EIN
    _place(a, 21, 4, "NORT")       # Payer Name Control
    _place(a, 26, 2, "NE")         # Type of Return: 1099-NEC
    _place(a, 28, 16, "1")         # Amount Codes: Box 1 Nonemployee Compensation
    _place(a, 53, 40, "NORTHGATE SYNTHETIC HOLDINGS LLC")
    _place(a, 134, 40, "200 ENTERPRISE WAY")
    _place(a, 174, 40, "PHOENIX")
    _place(a, 214, 2, "AZ")
    _place(a, 216, 9, "850040001")
    _place(a, 225, 15, "6025550199")
    _place(a, 500, 8, str(seq), right=True, fill="0")
    records.append("".join(a))
    seq += 1

    # 25 B Records — Payees (with leading-zero ZIPs and synthetic dummy TINs 000000101..000000125)
    sample_locations = [
        ("BOSTON", "MA", "02108"),
        ("HOBOKEN", "NJ", "07030"),
        ("HARTFORD", "CT", "06103"),
        ("PHOENIX", "AZ", "85004"),
        ("SEATTLE", "WA", "98101"),
        ("AUSTIN", "TX", "78701"),
        ("DENVER", "CO", "80202"),
        ("CHICAGO", "IL", "60601"),
        ("PORTLAND", "ME", "04101"),
        ("PROVIDENCE", "RI", "02903"),
    ]
    contractor_prefixes = [
        "ALPINE", "BEACON", "CEDAR", "DELTA", "EVERGREEN",
        "FOUNDRY", "GRANITE", "HARBOR", "IRONWOOD", "JUNIPER",
        "KEYSTONE", "LANTERN", "MESA", "NORTHSTAR", "OAKRIDGE",
        "PINNACLE", "QUARRY", "REDWOOD", "SUMMIT", "TIMBERLINE",
        "UPLAND", "VANGUARD", "WESTGATE", "YORKSHIRE", "ZENITH",
    ]
    total_box1_cents = 0
    payee_count = 25
    for idx in range(payee_count):
        b = [" "] * 750
        tin = f"000000{101 + idx:03d}"
        name = f"{contractor_prefixes[idx]} TECHNICAL SERVICES LLC"
        city, state, zip5 = sample_locations[idx % len(sample_locations)]
        # Deterministic dollar amount in cents ($1,250.00 to $14,875.50)
        cents = 125000 + (idx * 56750) + ((idx % 4) * 25)
        total_box1_cents += cents

        _place(b, 1, 1, "B")
        _place(b, 2, 4, "2026")
        _place(b, 7, 4, contractor_prefixes[idx][:4])
        _place(b, 11, 1, "1")  # Type of TIN: 1 = EIN
        _place(b, 12, 9, tin)
        _place(b, 21, 20, f"VEND-{2026}-{idx + 1:03d}")
        _place(b, 55, 12, str(cents), right=True, fill="0")  # Payment Amount 1 (Box 1)
        _place(b, 248, 40, name)
        _place(b, 368, 40, f"{100 + idx * 10} INDUSTRIAL PARKWAY")
        _place(b, 448, 40, city)
        _place(b, 488, 2, state)
        _place(b, 490, 9, zip5)
        _place(b, 500, 8, str(seq), right=True, fill="0")
        records.append("".join(b))
        seq += 1

    # C Record — End of Payer
    c = [" "] * 750
    _place(c, 1, 1, "C")
    _place(c, 2, 8, str(payee_count), right=True, fill="0")
    _place(c, 16, 18, str(total_box1_cents), right=True, fill="0")
    _place(c, 500, 8, str(seq), right=True, fill="0")
    records.append("".join(c))
    seq += 1

    # F Record — End of Transmission
    f = [" "] * 750
    _place(f, 1, 1, "F")
    _place(f, 2, 8, "1", right=True, fill="0")
    _place(f, 10, 21, "0" * 21)
    _place(f, 50, 8, str(payee_count), right=True, fill="0")
    _place(f, 500, 8, str(seq), right=True, fill="0")
    records.append("".join(f))

    # Strict length assertion
    for i, rec in enumerate(records):
        assert len(rec) == 750, f"Record {i} length is {len(rec)}, expected 750"

    out_path.write_bytes(("\r\n".join(records) + "\r\n").encode("ascii"))

    return {
        "file": out_path.name,
        "format": "fire_1099",
        "bytes": out_path.stat().st_size,
        "record_width": 750,
        "total_records": len(records),
        "payee_records": payee_count,
        "box1_total_usd": round(total_box1_cents / 100.0, 2),
    }


def generate_eml(out_path: Path) -> dict[str, Any]:
    """Generate a multi-part RFC 5322 eDiscovery email thread with 2 MIME attachments."""
    msg = MIMEMultipart("mixed")
    msg["From"] = "Claire Bennett <claire.bennett@meridian-holdings.test>"
    msg["To"] = "David Morales <david.morales@meridian-holdings.test>, Litigation Ops <ediscovery@meridian-counsel.test>"
    msg["Cc"] = "Records Governance <records@meridian-holdings.test>"
    msg["Date"] = "Tue, 01 Dec 2026 14:22:10 -0700"
    msg["Subject"] = "RE: Project Northgate — Q4 Diligence Production & Legacy Archive Hold (Matter #2026-04819)"
    msg["Message-ID"] = "<20261201142210.4819.cb@meridian-holdings.test>"
    msg["In-Reply-To"] = "<20261201110542.4819.dm@meridian-holdings.test>"
    msg["References"] = (
        "<20261130091500.4819.el@meridian-counsel.test> "
        "<20261201110542.4819.dm@meridian-holdings.test>"
    )
    msg["X-Matter-ID"] = "2026-CV-04819-PHX"
    msg["X-Privilege-Tag"] = "ATTORNEY-CLIENT PRIVILEGED // SYNTHETIC TEST"

    alt = MIMEMultipart("alternative")
    plain_body = (
        "David and Counsel,\r\n\r\n"
        "Confirmed. Our custodian collection finished at 13:45 MST with zero skipped legacy containers. "
        "We attached the SHA-256 diligence index CSV and custodian manifest JSON covering:\r\n"
        "  1. Primavera P6 baseline & Q3 impact schedules (.xer)\r\n"
        "  2. Core VPC network topology diagrams (.vsdx)\r\n"
        "  3. FY2026 consolidated operating ledger (.ods)\r\n"
        "  4. Historical WordPerfect & RTF contract notices (.wpd / .rtf)\r\n\r\n"
        "All files were processed inside our air-gapped VPC enclave with zero external egress.\r\n\r\n"
        "Best,\r\n"
        "Claire Bennett\r\n"
        "VP, Legal Operations | Meridian Infrastructure Holdings LLC\r\n\r\n"
        "-----Original Message-----\r\n"
        "From: David Morales <david.morales@meridian-holdings.test>\r\n"
        "Sent: Tuesday, December 1, 2026 11:05 AM\r\n"
        "To: Claire Bennett <claire.bennett@meridian-holdings.test>\r\n"
        "Subject: RE: Project Northgate — Q4 Diligence Production & Legacy Archive Hold\r\n\r\n"
        "Claire,\r\n"
        "Please ensure the Primavera .xer schedules and Visio .vsdx architecture exports are indexed "
        "before the 17:00 MST production cutoff. Standard PDF-only tools dropped both formats yesterday.\r\n\r\n"
        "-----Original Message-----\r\n"
        "From: Elena Vasquez <evasquez@meridian-counsel.test>\r\n"
        "Sent: Monday, November 30, 2026 9:15 AM\r\n"
        "Subject: Project Northgate — Q4 Diligence Production & Legacy Archive Hold\r\n\r\n"
        "Team,\r\n"
        "Opposing counsel requested native metadata and text extraction for all Q3 switchgear delay "
        "schedules, Visio drawings, and accounting ledgers under ESI Protocol Section 3.4.\r\n"
    )
    html_body = (
        "<html><body>"
        "<p>David and Counsel,</p>"
        "<p>Confirmed. Our custodian collection finished at 13:45 MST with <strong>zero skipped legacy containers</strong>. "
        "Attached are the diligence index CSV and custodian manifest JSON covering:</p>"
        "<ul>"
        "<li>Primavera P6 baseline &amp; Q3 impact schedules (<code>.xer</code>)</li>"
        "<li>Core VPC network topology diagrams (<code>.vsdx</code>)</li>"
        "<li>FY2026 consolidated operating ledger (<code>.ods</code>)</li>"
        "<li>Historical WordPerfect &amp; RTF contract notices (<code>.wpd</code> / <code>.rtf</code>)</li>"
        "</ul>"
        "<p>All files were processed inside our air-gapped VPC enclave with zero external egress.</p>"
        "<p>Best,<br/>Claire Bennett<br/>VP, Legal Operations | Meridian Infrastructure Holdings LLC</p>"
        "</body></html>"
    )
    alt.attach(MIMEText(plain_body, "plain", "utf-8"))
    alt.attach(MIMEText(html_body, "html", "utf-8"))
    msg.attach(alt)

    # Attachment 1: diligence_index.csv
    csv_bytes = (
        "bates_id,custodian,filename,format,status\r\n"
        "MIH-000101,C.Bennett,construction_schedule.xer,XER,Indexed\r\n"
        "MIH-000102,D.Morales,network_architecture.vsdx,VSDX,Indexed\r\n"
        "MIH-000103,Treasury,financial_ledger.ods,ODS,Indexed\r\n"
        "MIH-000104,E.Vasquez,legal_brief.rtf,RTF,Indexed\r\n"
    ).encode("utf-8")
    part_csv = MIMEBase("text", "csv")
    part_csv.set_payload(csv_bytes)
    encode_base64(part_csv)
    part_csv.add_header("Content-Disposition", 'attachment; filename="diligence_index.csv"')
    msg.attach(part_csv)

    # Attachment 2: custodian_export.json
    json_bytes = json.dumps(
        {
            "matter_id": "2026-CV-04819-PHX",
            "production_batch": "PROD-004",
            "custodians": ["Claire Bennett", "David Morales", "Elena Vasquez"],
            "airgap_verified": True,
            "file_count": 4,
        },
        indent=2,
    ).encode("utf-8")
    part_json = MIMEBase("application", "json")
    part_json.set_payload(json_bytes)
    encode_base64(part_json)
    part_json.add_header("Content-Disposition", 'attachment; filename="custodian_export.json"')
    msg.attach(part_json)

    out_path.write_bytes(msg.as_bytes())

    return {
        "file": out_path.name,
        "format": "eml",
        "bytes": out_path.stat().st_size,
        "headers": ["From", "To", "Cc", "Date", "Subject", "Message-ID", "X-Matter-ID"],
        "thread_messages": 3,
        "attachments": ["diligence_index.csv", "custodian_export.json"],
    }


def main() -> None:
    CORPUS_DIR.mkdir(parents=True, exist_ok=True)
    manifest = {
        "generated_by": "VergeDocs Synthetic Enterprise Corpus Generator",
        "synthetic_only": True,
        "fixtures": [
            generate_xer(CORPUS_DIR / "construction_schedule.xer"),
            generate_vsdx(CORPUS_DIR / "network_architecture.vsdx"),
            generate_ods(CORPUS_DIR / "financial_ledger.ods"),
            generate_rtf(CORPUS_DIR / "legal_brief.rtf"),
            generate_irs_fire(CORPUS_DIR / "irs_fire_1099.txt"),
            generate_eml(CORPUS_DIR / "ediscovery_thread.eml"),
        ],
    }
    manifest_path = CORPUS_DIR / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Generated {len(manifest['fixtures'])} deterministic fixtures in {CORPUS_DIR}:")
    for fx in manifest["fixtures"]:
        print(f"  - {fx['file']:28s} ({fx['bytes']:6d} bytes) [{fx['format']}]")


if __name__ == "__main__":
    main()
