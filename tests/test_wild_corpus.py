"""VergeDocs Wild-File Real-World Torture Test Suite.

Hammers production parsers across all 4 real-world failure classes:
  1. IRS Pub. 1220 FIRE -> Pub. 5717 IRIS (Python tools/1099-converter + airgap-engine
     + browser site/assets/wave1-tools.js exact Node parity)
  2. Microsoft Publisher .pub Wild OLE2 Binary Torture (Python airgap-engine/ole2_parser.py
     & extractors.py + browser site/assets/pub-browser-engine.js via Node)
  3. Airgap Legacy Binary & XML Torture (Primavera P6 .xer, Visio .vsdx, Access .mdb/.accdb,
     WordPerfect .wpd, Outlook .msg/.eml, RTF control-word fuzzing, XPS/OXPS malformed XML)
  4. End-to-end security & robustness invariants (CSV formula neutralization, XXE blocking,
     UTF-8/JSON serializability, cycle & recursion immunity).

© 2026 VergeDocs
"""

from __future__ import annotations

import csv
import io
import json
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
CONVERTER_DIR = REPO_ROOT / "tools" / "1099-converter"
AIRGAP_DIR = REPO_ROOT / "airgap-engine"
WAVE1_JS = REPO_ROOT / "site" / "assets" / "wave1-tools.js"
PUB_JS = REPO_ROOT / "site" / "assets" / "pub-browser-engine.js"

for _p in (str(CONVERTER_DIR), str(AIRGAP_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import extractors  # noqa: E402
import ole2_parser  # noqa: E402
from fire_parser import (  # noqa: E402
    B_AMOUNT_CODES,
    C_CONTROL_CODES,
    FORM_FATCA_POSITION,
    decode_fire_bytes,
    mask_tin,
    parse_fire_file,
    parse_fire_text,
    render_iris_csv,
)
from iris_exchange import (  # noqa: E402
    iris_csv_to_fire,
    iris_xml_to_fire,
    render_iris_portal_batches,
    render_iris_xml,
)
from preflight import run_preflight_checks  # noqa: E402


# ---------------------------------------------------------------------------
# Helpers: Exact 750-Byte IRS Pub. 1220 FIRE Builders (Text & Raw Bytes)
# ---------------------------------------------------------------------------


def _put_b(buf: bytearray, pos1: int, width: int, val: bytes, *, right: bool = False, fill: bytes = b" ") -> None:
    clipped = val[:width]
    pad = fill * (width - len(clipped))
    placed = (pad + clipped) if right else (clipped + pad)
    buf[pos1 - 1 : pos1 - 1 + width] = placed


def _fmt_cents_b(val: int, width: int) -> bytes:
    if val < 0:
        return ("-" + str(abs(val)).rjust(width - 1, "0")).encode("ascii")
    return str(val).rjust(width, "0").encode("ascii")


def _t_rec_b(
    total_payees: int,
    *,
    seq: int = 1,
    tax_year: bytes = b"2026",
    tin: bytes = b"123456781",
    width: int = 750,
) -> bytes:
    buf = bytearray(b" " * width)
    _put_b(buf, 1, 1, b"T")
    _put_b(buf, 2, 4, tax_year)
    _put_b(buf, 7, 9, tin)
    _put_b(buf, 16, 5, b"9Z401")
    _put_b(buf, 30, 40, b"VERGEDOCS FILING BUREAU")
    _put_b(buf, 110, 40, b"VERGEDOCS FILING BUREAU")
    _put_b(buf, 190, 40, b"100 FEDERAL ST")
    _put_b(buf, 230, 40, b"BOSTON")
    _put_b(buf, 270, 2, b"MA")
    _put_b(buf, 272, 9, b"02110")
    _put_b(buf, 296, 8, str(total_payees).encode("ascii"), right=True, fill=b"0")
    _put_b(buf, 500, 8, str(seq).encode("ascii"), right=True, fill=b"0")
    return bytes(buf)


def _a_rec_b(
    ret_code: bytes = b"NE",
    amt_codes: bytes = b"14",
    *,
    payer_tin: bytes = b"012345678",
    payer_name: bytes = b"MERIDIAN SERVICES LLC",
    seq: int = 2,
    tax_year: bytes = b"2026",
    width: int = 750,
) -> bytes:
    buf = bytearray(b" " * width)
    _put_b(buf, 1, 1, b"A")
    _put_b(buf, 2, 4, tax_year)
    _put_b(buf, 12, 9, payer_tin)
    _put_b(buf, 21, 4, b"MERI")
    _put_b(buf, 26, 2, ret_code)
    _put_b(buf, 28, 18, amt_codes)
    _put_b(buf, 53, 40, payer_name)
    _put_b(buf, 134, 40, b"100 FEDERAL ST")
    _put_b(buf, 174, 40, b"BOSTON")
    _put_b(buf, 214, 2, b"MA")
    _put_b(buf, 216, 9, b"02110")
    _put_b(buf, 225, 15, b"6175550199")
    _put_b(buf, 500, 8, str(seq).encode("ascii"), right=True, fill=b"0")
    return bytes(buf)


def _b_rec_b(
    amounts: dict[str, int] | None = None,
    *,
    raw_amount_slots: dict[str, bytes] | None = None,
    seq: int = 3,
    tax_year: bytes = b"2026",
    tin_type: bytes = b"1",
    tin: bytes = b"201234567",
    acct: bytes = b"0001042",
    name1: bytes = b"NORTHSTAR CONSULTING LLC",
    name2: bytes = b"",
    addr: bytes = b"410 CONGRESS ST",
    city: bytes = b"BOSTON",
    state: bytes = b"MA",
    zip_code: bytes = b"02108",
    foreign_ind: bytes = b" ",
    state_tax_raw: bytes | None = None,
    local_tax_raw: bytes | None = None,
    extra_pos: dict[int, bytes] | None = None,
    width: int = 750,
) -> bytes:
    buf = bytearray(b" " * width)
    _put_b(buf, 1, 1, b"B")
    _put_b(buf, 2, 4, tax_year)
    _put_b(buf, 7, 4, b"NORT")
    _put_b(buf, 11, 1, tin_type)
    _put_b(buf, 12, 9, tin)
    _put_b(buf, 21, 20, acct)
    for idx, code in enumerate(B_AMOUNT_CODES):
        start = 55 + idx * 12
        if raw_amount_slots and code in raw_amount_slots:
            _put_b(buf, start, 12, raw_amount_slots[code])
        elif amounts and code in amounts:
            _put_b(buf, start, 12, _fmt_cents_b(amounts[code], 12))
    _put_b(buf, 287, 1, foreign_ind)
    _put_b(buf, 288, 40, name1)
    if name2:
        _put_b(buf, 328, 40, name2)
    _put_b(buf, 368, 40, addr)
    _put_b(buf, 448, 40, city)
    _put_b(buf, 488, 2, state)
    _put_b(buf, 490, 9, zip_code)
    if width >= 507:
        _put_b(buf, 500, 8, str(seq).encode("ascii"), right=True, fill=b"0")
    if state_tax_raw is not None and width >= 734:
        _put_b(buf, 723, 12, state_tax_raw)
    if local_tax_raw is not None and width >= 746:
        _put_b(buf, 735, 12, local_tax_raw)
    for pos1, val in (extra_pos or {}).items():
        if pos1 - 1 + len(val) <= width:
            _put_b(buf, pos1, len(val), val)
    return bytes(buf)


def _c_rec_b(
    count: int | bytes,
    totals: dict[str, int] | None = None,
    *,
    raw_totals: dict[str, bytes] | None = None,
    seq: int = 4,
    width: int = 750,
) -> bytes:
    buf = bytearray(b" " * width)
    _put_b(buf, 1, 1, b"C")
    if isinstance(count, bytes):
        _put_b(buf, 2, 8, count)
    else:
        _put_b(buf, 2, 8, str(count).encode("ascii"), right=True, fill=b"0")
    for idx, code in enumerate(C_CONTROL_CODES):
        start = 16 + idx * 18
        if raw_totals and code in raw_totals:
            _put_b(buf, start, 18, raw_totals[code])
        elif totals and code in totals:
            _put_b(buf, start, 18, _fmt_cents_b(totals[code], 18))
    if width >= 507:
        _put_b(buf, 500, 8, str(seq).encode("ascii"), right=True, fill=b"0")
    return bytes(buf)


def _f_rec_b(payers: int, payees: int, *, seq: int = 5, width: int = 750) -> bytes:
    buf = bytearray(b" " * width)
    _put_b(buf, 1, 1, b"F")
    _put_b(buf, 2, 8, str(payers).encode("ascii"), right=True, fill=b"0")
    _put_b(buf, 10, 21, b"0" * 21)
    _put_b(buf, 50, 8, str(payees).encode("ascii"), right=True, fill=b"0")
    if width >= 507:
        _put_b(buf, 500, 8, str(seq).encode("ascii"), right=True, fill=b"0")
    return bytes(buf)


# ---------------------------------------------------------------------------
# Helpers: Node.js Sandbox Runners for wave1-tools.js & pub-browser-engine.js
# ---------------------------------------------------------------------------


def _run_wave1_js_fire(raw_bytes: bytes, *, build_zip: bool = False, mask_tins: bool = False) -> dict[str, Any]:
    """Execute site/assets/wave1-tools.js directly in Node VM on identical raw bytes."""
    runner = r"""
const fs = require("fs");
const vm = require("vm");
const jsPath = process.argv[1];
const buildZip = process.argv[2] === "1";
const maskTins = process.argv[3] === "1";
const rawBuf = fs.readFileSync(0);

const src = fs.readFileSync(jsPath, "utf8");
const exposed = src.replace(
  /function buildMaskedIrisCsv\([^)]*\)/,
  (m) => [
    "globalThis.__exports = {",
    "  decodeLatin1Bytes, parseFireText, buildIrisCsv, buildIrisPortalBatchesZip, maskTin, csvCell",
    "};",
    "  " + m
  ].join("\n")
);

const ctx = {
  console,
  performance: { now: () => 0 },
  document: { querySelector: () => null, addEventListener: () => {} },
  window: {},
  TextDecoder,
  TextEncoder,
  Uint8Array,
  Uint32Array,
  DataView,
  ArrayBuffer
};
ctx.globalThis = ctx;
vm.runInNewContext(exposed, ctx);

const { decodeLatin1Bytes, parseFireText, buildIrisCsv, buildIrisPortalBatchesZip, maskTin } = ctx.__exports;
const text = decodeLatin1Bytes(new Uint8Array(rawBuf));
const parsed = parseFireText(text, "wild.txt");
const SUPPORTED_PORTAL = new Set(["1099-NEC","1099-MISC","1099-INT","1099-DIV","1099-R","1099-K","1099-B"]);
const csvFormat = (parsed.formTypes.length === 1 && SUPPORTED_PORTAL.has(parsed.formTypes[0])) ? "iris" : "diagnostic";
const csvText = buildIrisCsv(parsed, { maskTins, maxPayees: null, csvFormat });

let zipInfo = null;
if (buildZip) {
  const z = buildIrisPortalBatchesZip(parsed);
  zipInfo = {
    totalBatches: z.totalBatches,
    totalReturns: z.totalReturns,
    manifest: z.manifest,
    zipB64: Buffer.from(z.zipBytes).toString("base64")
  };
}

process.stdout.write(JSON.stringify({
  parsed: {
    taxYear: parsed.taxYear,
    formTypes: parsed.formTypes,
    counts: parsed.counts,
    totalLines: parsed.totalLines,
    payeeCount: parsed.payees.length,
    sumBox1Cents: parsed.sumBox1Cents,
    sumBox4Cents: parsed.sumBox4Cents,
    tieOutPass: parsed.tieOutPass,
    totalErrors: parsed.totalErrors,
    batchCount: parsed.batchCount,
    isInvalidFile: parsed.isInvalidFile,
    non750Count: parsed.non750Count,
    orphanBCount: parsed.orphanBCount,
    missingCRecordPayers: parsed.missingCRecordPayers,
    amountErrors: parsed.amountErrors,
    transmissionErrors: parsed.transmissionErrors,
    payerMismatches: parsed.payerMismatches,
    tinErrorCount: parsed.tinErrors.length,
    stateErrorCount: parsed.stateErrors.length,
    payees: parsed.payees.map((p) => ({
      formType: p.formType,
      rawTin: p.rawTin,
      tinType: p.tinType,
      name: p.name,
      addr: p.addr,
      city: p.city,
      state: p.state,
      zip: p.zip,
      foreignInd: p.foreignInd,
      amountsCents: p.amountsCents,
      tinValid: p.tinValid,
      stateValid: p.stateValid,
      errors: p.errors
    }))
  },
  csvText,
  zipInfo,
  maskSamples: {
    ein: maskTin("012345678", "1"),
    ssn: maskTin("234567891", "2"),
    unknown: maskTin("234567891", ""),
    short4: maskTin("1234", "2")
  }
}));
"""
    proc = subprocess.run(
        ["node", "-e", runner, str(WAVE1_JS), "1" if build_zip else "0", "1" if mask_tins else "0"],
        input=raw_bytes,
        capture_output=True,
        check=False,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr.decode("utf-8", errors="replace")
    return json.loads(proc.stdout.decode("utf-8"))


def _run_pub_js(raw_bytes: bytes, filename: str = "wild.pub") -> dict[str, Any]:
    """Execute site/assets/pub-browser-engine.js inspectPubFileBytes & buildEolAuditCsvReport in Node VM."""
    runner = r"""
const fs = require("fs");
const vm = require("vm");
const jsPath = process.argv[1];
const fname = process.argv[2];
const rawBuf = fs.readFileSync(0);

const src = fs.readFileSync(jsPath, "utf8");
const exposed = src.replace(
  "function initPubBrowserEngine()",
  [
    "globalThis.__pubExports = {",
    "  parseOle2Container, inspectPubFileBytes, buildEolAuditCsvReport, buildPdfBytes, buildDocxBytes, buildPptxBytes, csvCell",
    "};",
    "  function initPubBrowserEngine()"
  ].join("\n")
);

const ctx = {
  console,
  performance: { now: () => 0 },
  document: { readyState: "complete", querySelector: () => null, addEventListener: () => {} },
  window: {},
  TextDecoder,
  TextEncoder,
  Uint8Array,
  Uint32Array,
  DataView,
  ArrayBuffer
};
ctx.globalThis = ctx;
vm.runInNewContext(exposed, ctx);

const { inspectPubFileBytes, buildEolAuditCsvReport } = ctx.__pubExports;
const doc = inspectPubFileBytes(new Uint8Array(rawBuf), fname);
const auditCsv = buildEolAuditCsvReport([doc]);
process.stdout.write(JSON.stringify({ doc, auditCsv }));
"""
    proc = subprocess.run(
        ["node", "-e", runner, str(PUB_JS), filename],
        input=raw_bytes,
        capture_output=True,
        check=False,
        timeout=20,
    )
    assert proc.returncode == 0, proc.stderr.decode("utf-8", errors="replace")
    return json.loads(proc.stdout.decode("utf-8"))


# ---------------------------------------------------------------------------
# Helpers: Flexible Synthetic OLE2 CFBF Builder (v3/v4, MiniFAT, Cycles, Odd)
# ---------------------------------------------------------------------------


def _build_ole2_advanced(
    streams: list[tuple[str, bytes]],
    *,
    major_version: int = 3,
    use_minifat: bool = False,
    mini_cutoff: int = 4096,
    non_contiguous_fat: bool = False,
    truncate_tail_bytes: int = 0,
    corrupt_sector_shift: int | None = None,
    cyclic_fat: bool = False,
    cyclic_difat: bool = False,
    huge_difat_count: int | None = None,
    declared_stream_size_override: int | None = None,
    deep_sibling_chain_count: int = 0,
    storage_tree: bool = False,
) -> bytes:
    """Build real-structure OLE2 CFBF v3 (512B) or v4 (4096B) containers, optionally adversarial."""
    sector_shift = 12 if major_version >= 4 else 9
    sector_size = 1 << sector_shift
    mini_sector_size = 64
    freesect = 0xFFFFFFFF
    endofchain = 0xFFFFFFFE
    fatsect = 0xFFFFFFFD
    nostream = 0xFFFFFFFF

    # Allocate sectors dynamically:
    # Sector 0 = FAT (1 sector supports up to 128 sectors in v3, 1024 in v4)
    # Remaining sectors = directory, minifat, root ministream, and regular stream sectors
    fat: dict[int, int] = {0: fatsect}
    sectors: dict[int, bytes] = {}
    next_sec = 1

    def _alloc_chain(payload: bytes, *, scramble: bool = False) -> tuple[int, list[int]]:
        nonlocal next_sec
        if not payload:
            return endofchain, []
        nsecs = (len(payload) + sector_size - 1) // sector_size
        sec_ids = list(range(next_sec, next_sec + nsecs))
        next_sec += nsecs
        if scramble and len(sec_ids) >= 3:
            # Reverse order of physical sectors so chain jumps backward & forward!
            order = list(reversed(sec_ids))
        else:
            order = sec_ids
        for idx, sid in enumerate(order):
            chunk = payload[idx * sector_size : (idx + 1) * sector_size]
            sectors[sid] = chunk.ljust(sector_size, b"\x00")
            fat[sid] = order[idx + 1] if (idx + 1 < len(order)) else endofchain
        return order[0], order

    # Partition mini-streams vs regular streams
    mini_buf = bytearray()
    mini_fat: list[int] = []
    dir_entries_spec: list[dict[str, Any]] = []

    for name, payload in streams:
        if use_minifat and 0 < len(payload) < mini_cutoff:
            start_ms = len(mini_fat)
            nms = (len(payload) + mini_sector_size - 1) // mini_sector_size
            for i in range(nms):
                chunk = payload[i * mini_sector_size : (i + 1) * mini_sector_size]
                mini_buf.extend(chunk.ljust(mini_sector_size, b"\x00"))
                mini_fat.append((start_ms + i + 1) if (i + 1 < nms) else endofchain)
            dir_entries_spec.append(
                {
                    "name": name,
                    "obj_type": 2,
                    "start_sec": start_ms,
                    "size": declared_stream_size_override if declared_stream_size_override is not None else len(payload),
                }
            )
        else:
            start_s, _ = _alloc_chain(payload, scramble=non_contiguous_fat)
            dir_entries_spec.append(
                {
                    "name": name,
                    "obj_type": 2,
                    "start_sec": start_s,
                    "size": declared_stream_size_override if declared_stream_size_override is not None else len(payload),
                }
            )

    # Optional deep sibling chain for RecursionError stress testing
    for idx in range(deep_sibling_chain_count):
        dir_entries_spec.append({"name": f"DeepNode{idx}", "obj_type": 2, "start_sec": endofchain, "size": 0})

    # Optional nested storage tree (for .msg nested attachments or Publisher Quill/QuillSub)
    first_minifat_sec = endofchain
    num_minifat_secs = 0
    root_mini_start = endofchain
    root_mini_size = 0
    if use_minifat and mini_fat:
        mf_raw = bytearray()
        for entry in mini_fat:
            mf_raw.extend(struct.pack("<I", entry))
        first_minifat_sec, mf_ids = _alloc_chain(bytes(mf_raw))
        num_minifat_secs = len(mf_ids)
        root_mini_start, _ = _alloc_chain(bytes(mini_buf))
        root_mini_size = len(mini_buf)

    # Build directory stream
    total_dir_slots = 1 + len(dir_entries_spec)
    dir_bytes = bytearray(((total_dir_slots * 128 + sector_size - 1) // sector_size) * sector_size)

    def _write_dir(
        slot: int,
        name: str,
        obj_type: int,
        left_sid: int,
        right_sid: int,
        child_sid: int,
        start_sec: int,
        size: int,
    ) -> None:
        off = slot * 128
        raw_name = (name[:31] + "\x00").encode("utf-16-le")
        dir_bytes[off : off + len(raw_name)] = raw_name
        struct.pack_into("<H", dir_bytes, off + 64, len(raw_name))
        dir_bytes[off + 66] = obj_type
        dir_bytes[off + 67] = 1
        struct.pack_into("<III", dir_bytes, off + 68, left_sid, right_sid, child_sid)
        struct.pack_into("<I", dir_bytes, off + 116, start_sec)
        if major_version >= 4:
            struct.pack_into("<Q", dir_bytes, off + 120, size)
        else:
            struct.pack_into("<I", dir_bytes, off + 120, size & 0xFFFFFFFF)

    _write_dir(
        0,
        "Root Entry",
        5,
        nostream,
        nostream,
        1 if dir_entries_spec else nostream,
        root_mini_start,
        root_mini_size,
    )
    for idx, spec in enumerate(dir_entries_spec, start=1):
        right = idx + 1 if idx < len(dir_entries_spec) else nostream
        _write_dir(idx, spec["name"], spec["obj_type"], nostream, right, nostream, spec["start_sec"], spec["size"])

    first_dir_sec, dir_sec_ids = _alloc_chain(bytes(dir_bytes))

    # Optional cyclic DIFAT sector
    first_difat_sec = endofchain
    num_difat_secs = 0
    if cyclic_difat:
        difat_sid = next_sec
        next_sec += 1
        dsec = bytearray(sector_size)
        entries_per = sector_size // 4
        for k in range(entries_per - 1):
            struct.pack_into("<I", dsec, k * 4, freesect)
        # Point next DIFAT sector right back to itself!
        struct.pack_into("<I", dsec, (entries_per - 1) * 4, difat_sid)
        sectors[difat_sid] = bytes(dsec)
        fat[difat_sid] = 0xFFFFFFFC
        first_difat_sec = difat_sid
        num_difat_secs = huge_difat_count if huge_difat_count is not None else 1

    # Optional cyclic FAT loop on first stream's sectors
    if cyclic_fat and len(dir_entries_spec) >= 1:
        s0 = dir_entries_spec[0]["start_sec"]
        if s0 < 0xFFFFFFFA:
            s1 = fat.get(s0, endofchain)
            if s1 < 0xFFFFFFFA:
                fat[s1] = s0  # 2-cycle loop!
            else:
                fat[s0] = s0  # self-loop!

    # Support multiple FAT sectors if next_sec exceeds entries_per_sector
    entries_per = sector_size // 4
    total_sectors_needed = next_sec
    fat_sec_ids = [0]
    while total_sectors_needed > len(fat_sec_ids) * entries_per:
        extra_fsid = next_sec
        next_sec += 1
        total_sectors_needed = next_sec
        fat[extra_fsid] = fatsect
        fat_sec_ids.append(extra_fsid)

    for fidx, fsid in enumerate(fat_sec_ids):
        fbuf = bytearray(sector_size)
        base = fidx * entries_per
        for i in range(entries_per):
            struct.pack_into("<I", fbuf, i * 4, fat.get(base + i, freesect))
        sectors[fsid] = bytes(fbuf)

    # Header (always padded to full sector_size for v4 4096-byte sectors)
    header = bytearray(sector_size)
    header[0:8] = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
    minor_ver = 0x003E
    struct.pack_into(
        "<HHHHHH",
        header,
        24,
        minor_ver,
        major_version,
        0xFFFE,
        corrupt_sector_shift if corrupt_sector_shift is not None else sector_shift,
        6,
        0,
    )
    struct.pack_into(
        "<IIIIIIIII",
        header,
        40,
        len(dir_sec_ids) if major_version >= 4 else 0,
        len(fat_sec_ids),
        first_dir_sec,
        0,
        mini_cutoff if use_minifat else 0,
        first_minifat_sec,
        num_minifat_secs,
        first_difat_sec,
        huge_difat_count if huge_difat_count is not None else num_difat_secs,
    )
    for idx in range(109):
        val = fat_sec_ids[idx] if idx < len(fat_sec_ids) else freesect
        struct.pack_into("<I", header, 76 + idx * 4, val)

    out = bytearray(header)
    for sid in range(next_sec):
        out.extend(sectors.get(sid, b"\x00" * sector_size))

    if truncate_tail_bytes > 0:
        return bytes(out[:-truncate_tail_bytes])
    return bytes(out)


def _zip_bytes(entries: dict[str, bytes | str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in entries.items():
            zf.writestr(name, content.encode("utf-8") if isinstance(content, str) else content)
    return buf.getvalue()


# ===========================================================================
# CLASS 1: IRS PUB. 1220 FIRE -> PUB. 5717 IRIS WILD TORTURE & JS PARITY
# ===========================================================================


@pytest.mark.parametrize(
    "mode",
    [
        "crlf_750",
        "lf_750",
        "crlf_748",
        "mixed_crlf_lf_cr",
        "continuous_no_newline",
        "continuous_trailing_crlf",
    ],
)
def test_fire_wild_line_endings_and_continuous_blocks_python_js_parity(mode: str):
    w = 748 if mode == "crlf_748" else 750
    recs = [
        _t_rec_b(2, seq=1, width=w),
        _a_rec_b(b"NE", b"14", seq=2, width=w),
        _b_rec_b({"1": 125000, "4": 15000}, seq=3, name1=b"ALPHA DESIGN LLC", tin=b"201111111", width=w),
        _b_rec_b({"1": 275050, "4": 0}, seq=4, name1=b"BETA LABS INC", tin=b"202222222", width=w),
        _c_rec_b(2, {"1": 400050, "4": 15000}, seq=5, width=w),
        _f_rec_b(1, 2, seq=6, width=w),
    ]
    if mode == "crlf_750" or mode == "crlf_748":
        raw = b"\r\n".join(recs) + b"\r\n"
    elif mode == "lf_750":
        raw = b"\n".join(recs) + b"\n"
    elif mode == "mixed_crlf_lf_cr":
        raw = recs[0] + b"\r\n" + recs[1] + b"\n" + recs[2] + b"\r" + recs[3] + b"\r\n" + recs[4] + b"\n" + recs[5]
    elif mode == "continuous_no_newline":
        raw = b"".join(recs)
    elif mode == "continuous_trailing_crlf":
        raw = b"".join(recs) + b"\r\n"
    else:
        raise AssertionError(mode)

    # Python 1099-converter
    py_text = decode_fire_bytes(raw)
    py_res = parse_fire_text(py_text, strict_tin=True)
    assert py_res.tie_out_passed is True, [e.to_dict() for e in py_res.errors]
    assert py_res.total_payees == 2

    # Airgap engine extract_fire
    ag_res = extractors.extract_fire(raw, unmask_tin=True)
    assert ag_res["metadata"]["validation"]["tie_out_passed"] is True
    assert ag_res["metadata"]["payee_count"] == 2

    # Browser wave1-tools.js via Node
    js_out = _run_wave1_js_fire(raw, mask_tins=False)
    assert js_out["parsed"]["isInvalidFile"] is False
    assert js_out["parsed"]["tieOutPass"] is True
    assert js_out["parsed"]["payeeCount"] == 2
    assert js_out["parsed"]["sumBox1Cents"] == 400050
    assert js_out["parsed"]["sumBox4Cents"] == 15000


@pytest.mark.parametrize(
    "raw_name_bytes,expected_substr",
    [
        ("JOSÉ GARCÍA".encode("cp1252"), "JOSÉ GARCÍA"),
        ("FRANÇOIS MÜLLER".encode("cp1252"), "FRANÇOIS MÜLLER"),
        (b'O\'BRIEN, "NORTH" & CO., LLC', 'O\'BRIEN, "NORTH" & CO., LLC'),
        (b"O\x92BRIEN \x80500 CONSULTING", "O\u2019BRIEN \u20ac500 CONSULTING"),
        # Windows-1252 0x85 = horizontal ellipsis (U+2026); raw latin-1 0x85 is NEL which breaks str.splitlines()!
        (b"ACME\x85HOLDINGS LLC", "ACME\u2026HOLDINGS LLC"),
    ],
)
def test_fire_cp1252_accented_names_quotes_and_0x85_ellipsis_parity(
    tmp_path: Path, raw_name_bytes: bytes, expected_substr: str
):
    recs = [
        _t_rec_b(1, seq=1),
        _a_rec_b(b"NE", b"1", seq=2),
        _b_rec_b({"1": 150000}, seq=3, name1=raw_name_bytes, tin=b"203333333", tin_type=b"1"),
        _c_rec_b(1, {"1": 150000}, seq=4),
        _f_rec_b(1, 1, seq=5),
    ]
    raw = b"\r\n".join(recs) + b"\r\n"
    f = tmp_path / "cp1252_wild.txt"
    f.write_bytes(raw)

    py_res = parse_fire_file(f, strict_tin=True)
    assert py_res.tie_out_passed is True, [e.to_dict() for e in py_res.errors]
    payee = py_res.payer_groups[0].payees[0]
    assert payee.payee_name_1 == expected_substr
    assert payee.payee_city == "BOSTON"
    assert payee.payee_state == "MA"
    assert payee.payee_zip == "02108"

    py_csv, _ = render_iris_csv(py_res, mask_tins=False)
    py_rows = list(csv.DictReader(io.StringIO(py_csv)))
    assert py_rows[0]["Recipient Business or Entity Name Line 1"] == expected_substr

    # Exact parity with browser wave1-tools.js
    js_out = _run_wave1_js_fire(raw, mask_tins=False)
    assert js_out["parsed"]["isInvalidFile"] is False
    assert js_out["parsed"]["tieOutPass"] is True
    assert js_out["parsed"]["payees"][0]["name"] == expected_substr
    assert js_out["parsed"]["payees"][0]["city"] == "BOSTON"
    assert js_out["parsed"]["payees"][0]["zip"] == "02108"
    js_rows = list(csv.DictReader(io.StringIO(js_out["csvText"])))
    assert js_rows[0]["Recipient Business or Entity Name Line 1"] == expected_substr

    # Airgap extract_fire also preserves 750-byte alignment with 0x85 byte
    ag_res = extractors.extract_fire(raw, unmask_tin=True)
    assert ag_res["metadata"]["validation"]["tie_out_passed"] is True
    assert ag_res["metadata"]["validation"]["length_warnings"] == []


@pytest.mark.parametrize(
    "payload,field_slot",
    [
        (b"=CMD|' /C calc'!A0", "name"),
        (b"+1+1", "addr"),
        (b"-2+3", "name"),
        (b"@SUM(A1)", "acct"),
        (b"\t=HYPERLINK(\"http://x\",\"y\")", "name"),
        (b" =1+1", "addr"),
    ],
)
def test_fire_csv_formula_injection_neutralized_python_and_js_without_corrupting_numbers(
    payload: bytes, field_slot: str
):
    kw: dict[str, Any] = {
        "name1": b"SAFE PAYEE LLC",
        "addr": b"100 MAIN ST",
        "acct": b"00042",
    }
    if field_slot == "name":
        kw["name1"] = payload
    elif field_slot == "addr":
        kw["addr"] = payload
    elif field_slot == "acct":
        kw["acct"] = payload

    # Use 1099-B with a legitimate negative loss (-1250.50 in Box 8 / code 9) AND leading-zero TIN/ZIP to verify zero numeric corruption!
    recs = [
        _t_rec_b(1, seq=1),
        _a_rec_b(b"B ", b"49", payer_tin=b"012345678", seq=2),
        _b_rec_b(
            {"9": -125050, "4": 5000},
            seq=3,
            tin_type=b"1",
            tin=b"021234567",
            zip_code=b"02108",
            **kw,
        ),
        _c_rec_b(1, {"9": -125050, "4": 5000}, seq=4),
        _f_rec_b(1, 1, seq=5),
    ]
    raw = b"\r\n".join(recs) + b"\r\n"

    py_res = parse_fire_text(decode_fire_bytes(raw), strict_tin=True)
    assert py_res.tie_out_passed is True

    py_csv, _ = render_iris_csv(py_res, mask_tins=False)
    py_batches, _ = render_iris_portal_batches(py_res, mask_tins=False)
    py_batch_csv = next(iter(py_batches.values()))

    js_out = _run_wave1_js_fire(raw, build_zip=True, mask_tins=False)
    js_csv = js_out["csvText"]
    with zipfile.ZipFile(io.BytesIO(__import__("base64").b64decode(js_out["zipInfo"]["zipB64"]))) as zf:
        js_batch_csv = zf.read("iris_1099_b_batch_001.csv").decode("utf-8")

    col_map = {
        "name": "Recipient Business or Entity Name Line 1",
        "addr": "Recipient Address Line 1",
        "acct": "Form Account Number",
    }
    target_col = col_map[field_slot]

    for label, csv_doc in [
        ("py_csv", py_csv),
        ("py_batch_csv", py_batch_csv),
        ("js_csv", js_csv),
        ("js_batch_csv", js_batch_csv),
    ]:
        rows = list(csv.DictReader(io.StringIO(csv_doc)))
        assert len(rows) == 1, label
        row = rows[0]
        # Formula cell MUST be neutralized with a leading apostrophe!
        assert row[target_col].startswith("'"), f"{label}: {target_col} not neutralized: {row[target_col]!r}"
        # Legitimate numeric TINs, ZIPs, positive & negative 1099-B amounts MUST NOT be corrupted!
        assert row["Payer Taxpayer ID Number"] == "01-2345678", label
        assert row["Recipient Taxpayer ID Number"] == "02-1234567", label
        assert row["Recipient ZIP/Postal Code"] == "02108", label
        assert row["Box 8 - Profit or (loss) realized in 2025 on closed contracts"] == "-1250.50", label
        assert row["Box 4 - Federal income tax withheld"] == "50.00", label


def test_fire_all_7_forms_multi_payer_single_file_exact_python_js_parity():
    """Single FIRE transmission containing all 7 supported 1099 forms across 7 distinct payers."""
    specs = [
        ("1099-NEC", b"NE", b"14", b"011111111", {"1": 450000, "4": 45000}, {547: b"1"}),
        ("1099-MISC", b"A ", b"134", b"022222222", {"1": 120000, "3": 30000, "4": 10000}, {548: b"1"}),
        ("1099-INT", b"6 ", b"14", b"033333333", {"1": 8525, "4": 1200}, {600: b"1"}),
        ("1099-DIV", b"1 ", b"12A", b"044444444", {"1": 50000, "2": 25000, "A": 5000}, {587: b"1"}),
        ("1099-R", b"9 ", b"1249", b"055555555", {"1": 300000, "2": 280000, "4": 60000, "9": 20000}, {545: b"7 ", 547: b"1", 548: b"1", 549: b"1"}),
        ("1099-K", b"MC", b"14", b"066666666", {"1": 999900, "4": 0}, {547: b"2", 548: b"1"}),
        ("1099-B", b"B ", b"234", b"107777777", {"2": -18500, "3": 50000, "4": 0}, {619: b"1"}),
    ]
    seq = 1
    recs = [_t_rec_b(len(specs), seq=seq)]
    seq += 1
    for idx, (_ft, rc, ac, ptin, amts, extra) in enumerate(specs, start=1):
        recs.append(_a_rec_b(rc, ac, payer_tin=ptin, payer_name=f"PAYER {idx} LLC".encode("ascii"), seq=seq))
        seq += 1
        recs.append(
            _b_rec_b(
                amts,
                seq=seq,
                tin_type=b"1",
                tin=f"2000000{idx:02d}".encode("ascii"),
                name1=f"RECIPIENT {idx} CORP".encode("ascii"),
                extra_pos=extra,
            )
        )
        seq += 1
        recs.append(_c_rec_b(1, amts, seq=seq))
        seq += 1
    recs.append(_f_rec_b(len(specs), len(specs), seq=seq))
    raw = b"\r\n".join(recs) + b"\r\n"

    py_res = parse_fire_text(decode_fire_bytes(raw), strict_tin=True)
    assert py_res.tie_out_passed is True, [e.to_dict() for e in py_res.errors]
    assert py_res.total_payees == 7
    py_csv_files, py_manifest = render_iris_portal_batches(py_res, mask_tins=False)

    js_out = _run_wave1_js_fire(raw, build_zip=True, mask_tins=False)
    assert js_out["parsed"]["tieOutPass"] is True
    assert js_out["parsed"]["payeeCount"] == 7
    assert js_out["parsed"]["batchCount"] == 7
    assert js_out["zipInfo"]["totalBatches"] == py_manifest["total_batches"] == 7
    assert js_out["zipInfo"]["manifest"]["total_box_amount_cents"] == py_manifest["total_box_amount_cents"]

    # Exact byte-for-byte CSV parity across all 7 form batch files!
    with zipfile.ZipFile(io.BytesIO(__import__("base64").b64decode(js_out["zipInfo"]["zipB64"]))) as zf:
        for fname, py_batch_csv in py_csv_files.items():
            js_batch_csv = zf.read(fname).decode("utf-8")
            assert js_batch_csv == py_batch_csv, f"CSV mismatch on {fname}"


@pytest.mark.parametrize(
    "payee_count,expected_batches",
    [
        (99, [99]),
        (100, [100]),
        (101, [100, 1]),
        (200, [100, 100]),
        (250, [100, 100, 50]),
    ],
)
def test_fire_exact_100_row_iris_splitting_boundary_python_and_js(payee_count: int, expected_batches: list[int]):
    seq = 1
    recs = [_t_rec_b(payee_count, seq=seq)]
    seq += 1
    recs.append(_a_rec_b(b"NE", b"1", payer_tin=b"012345678", seq=seq))
    seq += 1
    total_box1 = 0
    for i in range(1, payee_count + 1):
        amt = 60000 + i
        total_box1 += amt
        recs.append(
            _b_rec_b(
                {"1": amt},
                seq=seq,
                tin_type=b"1",
                tin=f"20{i:07d}".encode("ascii"),
                name1=f"VENDOR {i:04d} LLC".encode("ascii"),
            )
        )
        seq += 1
    recs.append(_c_rec_b(payee_count, {"1": total_box1}, seq=seq))
    seq += 1
    recs.append(_f_rec_b(1, payee_count, seq=seq))
    raw = b"\r\n".join(recs) + b"\r\n"

    py_res = parse_fire_text(decode_fire_bytes(raw), strict_tin=True)
    assert py_res.tie_out_passed is True
    _, py_manifest = render_iris_portal_batches(py_res, max_per_file=100, mask_tins=False)
    py_row_counts = [b["row_count"] for b in py_manifest["batches"]]
    assert py_row_counts == expected_batches
    assert py_manifest["total_box_amount_cents"] == total_box1

    js_out = _run_wave1_js_fire(raw, build_zip=True, mask_tins=False)
    assert js_out["parsed"]["tieOutPass"] is True
    assert js_out["parsed"]["batchCount"] == len(expected_batches)
    js_row_counts = [b["row_count"] for b in js_out["zipInfo"]["manifest"]["batches"]]
    assert js_row_counts == expected_batches
    assert js_out["zipInfo"]["manifest"]["total_box_amount_cents"] == total_box1


@pytest.mark.parametrize(
    "case_name,raw_amt",
    [
        ("alpha_garbage", b"00000012AB56"),
        ("ebcdic_overpunch_pos", b"00000012345{"),
        ("ebcdic_overpunch_neg", b"00000012345}"),
        ("ebcdic_overpunch_J", b"00000012345J"),
        ("illegal_negative_nec", b"-00000010000"),
    ],
)
def test_fire_malformed_overpunched_and_negative_amounts_rejected_python_and_js(case_name: str, raw_amt: bytes):
    recs = [
        _t_rec_b(1, seq=1),
        _a_rec_b(b"NE", b"1", seq=2),
        _b_rec_b(raw_amount_slots={"1": raw_amt}, seq=3),
        _c_rec_b(1, {"1": 0}, seq=4),
        _f_rec_b(1, 1, seq=5),
    ]
    raw = b"\r\n".join(recs) + b"\r\n"

    py_res = parse_fire_text(decode_fire_bytes(raw), strict_tin=True)
    assert py_res.tie_out_passed is False, case_name
    assert any(e.code == "invalid_numeric_field" for e in py_res.errors), [e.to_dict() for e in py_res.errors]

    js_out = _run_wave1_js_fire(raw, mask_tins=False)
    assert js_out["parsed"]["tieOutPass"] is False, case_name
    assert len(js_out["parsed"]["amountErrors"]) >= 1, case_name
    assert js_out["parsed"]["totalErrors"] >= 1, case_name


@pytest.mark.parametrize("foreign_zip", [b"M5V 3L9", b"SW1A 1AA", b"75001", b"10115"])
def test_fire_foreign_postal_codes_accepted_cleanly_python_and_js(foreign_zip: bytes):
    recs = [
        _t_rec_b(1, seq=1),
        _a_rec_b(b"NE", b"1", seq=2),
        _b_rec_b(
            {"1": 240000},
            seq=3,
            tin_type=b"1",
            tin=b"981234567",
            foreign_ind=b"1",
            state=b"  ",
            city=b"TORONTO",
            zip_code=foreign_zip,
        ),
        _c_rec_b(1, {"1": 240000}, seq=4),
        _f_rec_b(1, 1, seq=5),
    ]
    raw = b"\r\n".join(recs) + b"\r\n"

    py_res = parse_fire_text(decode_fire_bytes(raw), strict_tin=True)
    assert py_res.tie_out_passed is True
    assert not any(w.code == "unusual_zip_code" for w in py_res.warnings)

    pf = run_preflight_checks(py_res, target_tax_year="2026", mask_tins=False)
    assert pf.ready_to_file is True, [e.to_dict() for e in pf.errors]

    js_out = _run_wave1_js_fire(raw, mask_tins=False)
    assert js_out["parsed"]["tieOutPass"] is True
    assert js_out["parsed"]["stateErrorCount"] == 0
    assert js_out["parsed"]["totalErrors"] == 0


@pytest.mark.parametrize("missing_rec", ["T", "A", "C", "F"])
def test_fire_missing_control_records_fail_python_and_js_parity(missing_rec: str):
    t = _t_rec_b(1, seq=1)
    a = _a_rec_b(b"NE", b"1", seq=2)
    b = _b_rec_b({"1": 100000}, seq=3)
    c = _c_rec_b(1, {"1": 100000}, seq=4)
    f = _f_rec_b(1, 1, seq=5)

    recs = [r for tag, r in [("T", t), ("A", a), ("B", b), ("C", c), ("F", f)] if tag != missing_rec]
    raw = b"\r\n".join(recs) + b"\r\n"

    py_res = parse_fire_text(decode_fire_bytes(raw), strict_tin=True)
    assert py_res.tie_out_passed is False
    expected_code = f"missing_{missing_rec.lower()}_record"
    assert any(e.code == expected_code for e in py_res.errors), [e.to_dict() for e in py_res.errors]

    js_out = _run_wave1_js_fire(raw, mask_tins=False)
    assert js_out["parsed"]["tieOutPass"] is False, f"JS failed to reject missing {missing_rec} record"
    assert js_out["parsed"]["totalErrors"] >= 1, f"JS totalErrors was 0 for missing {missing_rec} record"


def test_fire_short_and_overlong_lines_rejected_python_and_js():
    short_b = _b_rec_b({"1": 50000}, seq=3, width=600)
    recs = [_t_rec_b(1, seq=1), _a_rec_b(b"NE", b"1", seq=2), short_b, _c_rec_b(1, {"1": 50000}, seq=4), _f_rec_b(1, 1, seq=5)]
    raw = b"\r\n".join(recs) + b"\r\n"

    py_res = parse_fire_text(decode_fire_bytes(raw), strict_tin=True)
    assert py_res.tie_out_passed is False
    assert any(e.code == "invalid_record_length" for e in py_res.errors)

    js_out = _run_wave1_js_fire(raw, mask_tins=False)
    assert js_out["parsed"]["isInvalidFile"] is True
    assert js_out["parsed"]["non750Count"] == 1


def test_fire_invalid_c_count_and_state_tax_flagged_python_and_js():
    recs = [
        _t_rec_b(1, seq=1),
        _a_rec_b(b"NE", b"1", seq=2),
        _b_rec_b({"1": 100000}, seq=3, state_tax_raw=b"0000BADTAX00"),
        _c_rec_b(b"000001A0", {"1": 100000}, seq=4),
        _f_rec_b(1, 1, seq=5),
    ]
    raw = b"\r\n".join(recs) + b"\r\n"

    py_res = parse_fire_text(decode_fire_bytes(raw), strict_tin=True)
    assert py_res.tie_out_passed is False

    js_out = _run_wave1_js_fire(raw, mask_tins=False)
    assert js_out["parsed"]["tieOutPass"] is False
    assert len(js_out["parsed"]["amountErrors"]) >= 1
    assert js_out["parsed"]["totalErrors"] >= 2


def test_fire_mask_tin_exact_python_js_parity():
    raw = b"\r\n".join(
        [
            _t_rec_b(1, seq=1),
            _a_rec_b(b"NE", b"1", seq=2),
            _b_rec_b({"1": 100000}, seq=3),
            _c_rec_b(1, {"1": 100000}, seq=4),
            _f_rec_b(1, 1, seq=5),
        ]
    ) + b"\r\n"
    js_masks = _run_wave1_js_fire(raw)["maskSamples"]
    assert js_masks["ein"] == mask_tin("012345678", "1") == "**-***5678"
    assert js_masks["ssn"] == mask_tin("234567891", "2") == "***-**-7891"
    assert js_masks["unknown"] == mask_tin("234567891", "") == "*****7891"
    assert js_masks["short4"] == mask_tin("1234", "2") == "***-**-****"


def test_fire_xml_export_strips_illegal_control_chars_and_roundtrips():
    recs = [
        _t_rec_b(1, seq=1),
        _a_rec_b(b"NE", b"1", seq=2),
        _b_rec_b({"1": 120000}, seq=3, name1=b"CLEAN\x07\x08\x0b\x1fVENDOR LLC"),
        _c_rec_b(1, {"1": 120000}, seq=4),
        _f_rec_b(1, 1, seq=5),
    ]
    raw = b"\r\n".join(recs) + b"\r\n"
    py_res = parse_fire_text(decode_fire_bytes(raw), strict_tin=True)
    xml_text, exported = render_iris_xml(py_res, mask_tins=False)
    assert exported == 1
    # Must parse as valid XML 1.0 and round-trip back to FIRE cleanly!
    ET.fromstring(xml_text)
    _, rt = iris_xml_to_fire(xml_text, strict_tin=True)
    assert rt.tie_out_passed is True


# ===========================================================================
# CLASS 2: MICROSOFT PUBLISHER .PUB WILD OLE2 BINARY TORTURE (PYTHON + JS)
# ===========================================================================


def test_pub_ole2_v3_minifat_small_streams_python_and_js():
    story = "MiniFAT Publisher Story: Quarterly Civic Newsletter 2026.".encode("utf-16-le")
    contents = "Publisher Layout MiniFAT".encode("utf-16-le")
    raw = _build_ole2_advanced(
        [
            ("Quill", story),
            ("Contents", contents),
            ("EscherStm", b"ESCHER_MINI"),
        ],
        major_version=3,
        use_minifat=True,
        mini_cutoff=4096,
    )

    py_res = extractors.extract_pub_native(raw)
    assert "Quarterly Civic Newsletter 2026." in py_res["markdown"]
    assert py_res["metadata"]["ole2_version"] == "3.62"

    js_res = _run_pub_js(raw, "minifat_v3.pub")["doc"]
    assert js_res["valid"] is True
    assert any("Quarterly Civic Newsletter 2026." in p for p in js_res["paragraphs"])


def test_pub_ole2_v4_4096_sectors_python_and_js():
    story = ("CFBF v4 4096-Byte Sector Publisher Brochure — " + ("Municipal Archive Entry. " * 25)).encode("utf-16-le")
    raw = _build_ole2_advanced(
        [
            ("Quill", story),
            ("Contents", "Layout v4".encode("utf-16-le")),
            ("EscherStm", b"ESCHER_V4"),
        ],
        major_version=4,
    )

    py_res = extractors.extract_pub_native(raw)
    assert py_res["metadata"]["sector_size"] == 4096
    assert py_res["metadata"]["ole2_version"] == "4.62"
    assert "CFBF v4 4096-Byte Sector Publisher Brochure" in py_res["markdown"]

    js_res = _run_pub_js(raw, "cfbf_v4.pub")["doc"]
    assert js_res["valid"] is True
    assert js_res["oleVersion"] == "4.62"
    assert any("CFBF v4 4096-Byte Sector Publisher Brochure" in p for p in js_res["paragraphs"])


def test_pub_ole2_multi_sector_non_contiguous_fat_chain_python_and_js():
    # 6+ sectors scrambled in reverse physical order
    blocks = [f"SECTION_{i:02d}_MARKER: Publisher multi-sector payload text block #{i}." for i in range(1, 35)]
    story = "\x00\x00".join(blocks).encode("utf-16-le")
    assert len(story) > 512 * 6
    raw = _build_ole2_advanced(
        [("Quill", story), ("Contents", "Contents".encode("utf-16-le"))],
        major_version=3,
        non_contiguous_fat=True,
    )

    py_res = extractors.extract_pub_native(raw)
    assert "SECTION_01_MARKER" in py_res["markdown"]
    assert "SECTION_34_MARKER" in py_res["markdown"]

    js_res = _run_pub_js(raw, "multichain.pub")["doc"]
    assert js_res["valid"] is True
    joined = "\n".join(js_res["paragraphs"])
    assert "SECTION_01_MARKER" in joined
    assert "SECTION_34_MARKER" in joined


def test_pub_ole2_utf16le_non_ascii_unicode_python_and_js():
    unicode_para = "Café Report by José García & François — München €1,250 “Annual” Edition"
    story = (unicode_para + "\x00\x00Second paragraph with naïve résumé notes.").encode("utf-16-le")
    raw = _build_ole2_advanced(
        [("Quill", story), ("Contents", "Unicode Layout".encode("utf-16-le"))],
        major_version=3,
    )

    py_res = extractors.extract_pub_native(raw)
    assert "José García" in py_res["markdown"]
    assert "François" in py_res["markdown"]
    assert "München €1,250" in py_res["markdown"]

    js_res = _run_pub_js(raw, "unicode_quill.pub")["doc"]
    assert js_res["valid"] is True
    joined = "\n".join(js_res["paragraphs"])
    assert "José García" in joined
    assert "François" in joined
    assert "München €1,250" in joined


def test_pub_ole2_embedded_jpeg_and_png_markers_python_and_js():
    media = bytearray(256)
    media[10:20] = b"\xff\xd8\xff\xe0\x00\x10JFIF"
    media[80:96] = b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR"
    media[160:170] = b"\xff\xd8\xff\xe1\x00\x12Exif"
    raw = _build_ole2_advanced(
        [
            ("Quill", "Brochure with embedded photos.".encode("utf-16-le")),
            ("Contents", "Photo Layout".encode("utf-16-le")),
            ("EscherDelayStm", bytes(media)),
        ],
        major_version=3,
    )

    py_res = extractors.extract_pub_native(raw)
    assert py_res["metadata"]["embedded_media_counts"]["JPEG"] == 2
    assert py_res["metadata"]["embedded_media_counts"]["PNG"] == 1
    assert py_res["metadata"]["embedded_media_total"] == 3

    js_res = _run_pub_js(raw, "media_markers.pub")["doc"]
    assert js_res["valid"] is True
    assert js_res["mediaCounts"]["JPEG"] == 2
    assert js_res["mediaCounts"]["PNG"] == 1
    assert js_res["totalMedia"] == 3


def test_pub_ole2_odd_truncated_trailing_sector_python_and_js():
    # Put Quill as the final stream and truncate 37 bytes off the trailing padding of the last sector
    story = "Odd-Sector Trailing Truncation Recovery Text OK".encode("utf-16-le")
    raw = _build_ole2_advanced(
        [("Contents", "Layout".encode("utf-16-le")), ("Quill", story)],
        major_version=3,
        truncate_tail_bytes=37,
    )
    assert len(raw) % 512 != 0

    py_res = extractors.extract_pub_native(raw)
    assert "Odd-Sector Trailing Truncation Recovery Text OK" in py_res["markdown"]

    js_res = _run_pub_js(raw, "odd_sector.pub")["doc"]
    assert js_res["valid"] is True
    assert any("Odd-Sector Trailing Truncation Recovery Text OK" in p for p in js_res["paragraphs"])


def test_pub_ole2_truncated_stream_declared_huge_size_python_and_js():
    story = "Truncated stream still recovers intact prefix.".encode("utf-16-le")
    raw = _build_ole2_advanced(
        [("Quill", story), ("Contents", "Layout".encode("utf-16-le"))],
        major_version=3,
        declared_stream_size_override=2_000_000,
    )

    py_res = extractors.extract_pub_native(raw)
    assert "Truncated stream still recovers intact prefix." in py_res["markdown"]

    js_res = _run_pub_js(raw, "truncated_stream.pub")["doc"]
    assert js_res["valid"] is True
    assert any("Truncated stream still recovers intact prefix." in p for p in js_res["paragraphs"])


def test_pub_ole2_cyclic_fat_loop_attack_terminates_cleanly_python_and_js():
    story = ("Cyclic FAT Attack Payload " * 40).encode("utf-16-le")
    raw = _build_ole2_advanced(
        [("Quill", story), ("Contents", "Layout".encode("utf-16-le"))],
        major_version=3,
        cyclic_fat=True,
    )

    py_res = extractors.extract_pub_native(raw)
    assert "Cyclic FAT Attack Payload" in py_res["markdown"]

    js_res = _run_pub_js(raw, "cyclic_fat.pub")["doc"]
    assert js_res["valid"] is True
    assert any("Cyclic FAT Attack Payload" in p for p in js_res["paragraphs"])


def test_pub_ole2_cyclic_difat_and_huge_difat_count_terminates_python_and_js():
    raw = _build_ole2_advanced(
        [("Quill", "Safe DIFAT Loop Test".encode("utf-16-le")), ("Contents", "Layout".encode("utf-16-le"))],
        major_version=3,
        cyclic_difat=True,
        huge_difat_count=0xFFFFFFFF,
    )

    py_res = extractors.extract_pub_native(raw)
    assert "Safe DIFAT Loop Test" in py_res["markdown"]

    js_res = _run_pub_js(raw, "cyclic_difat.pub")["doc"]
    assert js_res["valid"] is True


def test_pub_ole2_deep_directory_tree_no_recursion_error_python_and_js():
    raw = _build_ole2_advanced(
        [("Quill", "Deep Tree Resilience".encode("utf-16-le")), ("Contents", "Layout".encode("utf-16-le"))],
        major_version=4,
        deep_sibling_chain_count=1500,
    )

    py_res = extractors.extract_pub_native(raw)
    assert "Deep Tree Resilience" in py_res["markdown"]

    js_res = _run_pub_js(raw, "deep_tree.pub")["doc"]
    assert js_res["valid"] is True


def test_pub_ole2_corrupt_sector_shift_41_rejected_python_and_js():
    # In JS, (1 << 41) wraps modulo 32 to (1 << 9) == 512! Must be rejected explicitly!
    raw = _build_ole2_advanced(
        [("Quill", "Corrupt Shift".encode("utf-16-le"))],
        major_version=3,
        corrupt_sector_shift=41,
    )

    with pytest.raises(extractors.ExtractionError):
        extractors.extract_pub_native(raw)

    js_res = _run_pub_js(raw, "corrupt_shift.pub")["doc"]
    assert js_res["valid"] is False


@pytest.mark.parametrize(
    "case_name,payload",
    [
        ("empty_0_bytes", b""),
        ("short_7_bytes", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a"),
        ("truncated_511_bytes", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 503),
        ("random_plaintext", b"This is not a Publisher file at all."),
        ("header_only_zero_fat", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 504),
        (
            "huge_header_fields",
            b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
            + b"\x00" * 16
            + struct.pack("<HHHHH", 62, 3, 0xFFFE, 9, 6)
            + b"\xff" * (512 - 34),
        ),
    ],
)
def test_pub_browser_engine_handles_corrupt_empty_huge_headers_cleanly(case_name: str, payload: bytes):
    js_res = _run_pub_js(payload, f"{case_name}.pub")["doc"]
    assert js_res["valid"] is False, case_name
    assert js_res["status"]


def test_pub_browser_engine_neutralizes_csv_formula_in_audit_report_filename():
    raw = _build_ole2_advanced(
        [("Quill", "Audit CSV safety".encode("utf-16-le")), ("Contents", "Layout".encode("utf-16-le"))],
        major_version=3,
    )
    out = _run_pub_js(raw, "=CMD|' /C calc'!A0.pub")
    rows = list(csv.DictReader(io.StringIO(out["auditCsv"])))
    assert len(rows) == 1
    assert rows[0]["relative_path"].startswith("'")


# ===========================================================================
# CLASS 3: AIRGAP LEGACY BINARY & XML TORTURE (extractors.py)
# ===========================================================================


def test_xer_windows1252_and_0x85_ellipsis_no_line_split():
    # Include Windows-1252 bytes: é (0xE9), ç (0xE7), € (0x80), ellipsis … (0x85)
    xer_bytes = (
        b"ERMHDR\t20.12\t2026-12-01\tProject\tadmin\tAdmin\tdb\tUSD\r\n"
        b"%T\tTASK\r\n"
        b"%F\ttask_id\ttask_code\ttask_name\twbs_id\tstatus_code\ttarget_drtn_hr_cnt\r\n"
        b"%R\t100\tA100\tJos\xe9 & Fran\xe7ois \x80500\x85Phase 1\t10\tTK_Active\t40\r\n"
        b"%E\r\n"
    )
    res = extractors.extract_xer(xer_bytes)
    assert res["metadata"]["task_count"] == 1
    row = res["tables"][0]["rows"][0]
    assert "José" in row[1]
    assert "François" in row[1]
    assert "€500" in row[1]
    assert "Phase 1" in row[1]


def test_xer_tabs_inside_last_field_and_trailing_tab_in_header():
    xer_bytes = (
        b"ERMHDR\t20.12\r\n"
        b"%T\tTASK\r\n"
        b"%F\ttask_id\ttask_code\ttask_name\t\r\n"
        b"%R\t101\tA101\tInstall Turbine\tBay 4\tEast Wing\r\n"
        b"%E\r\n"
    )
    res = extractors.extract_xer(xer_bytes)
    assert res["metadata"]["task_count"] == 1
    assert res["metadata"]["row_width_anomalies"] >= 1
    task_name = res["tables"][0]["rows"][0][1]
    assert "Install Turbine" in task_name
    assert "Bay 4" in task_name
    assert "East Wing" in task_name


def test_xer_missing_table_or_field_headers():
    # Only %R rows with zero %T/%F headers -> clean ExtractionError
    with pytest.raises(extractors.ExtractionError) as exc:
        extractors.extract_xer(b"ERMHDR\t20.12\n%R\t1\t2\t3\n%E\n")
    assert exc.value.code == "parse_error"

    # %T with missing %F -> %R skipped cleanly, returns empty tables without crashing
    res = extractors.extract_xer(b"ERMHDR\t20.12\n%T\tTASK\n%R\t1\tA1\tOrphan\n%E\n")
    assert res["metadata"]["task_count"] == 0


def test_xer_orphan_taskpred_rows_and_empty_tables_and_wbs_cycle():
    xer_bytes = (
        b"ERMHDR\t20.12\n"
        b"%T\tPROJECT\n%F\tproj_id\tproj_short_name\n"
        b"%T\tPROJWBS\n%F\twbs_id\twbs_short_name\tparent_wbs_id\n"
        b"%R\t1\tWBS1\t2\n"
        b"%R\t2\tWBS2\t1\n"
        b"%T\tTASK\n%F\ttask_id\ttask_code\ttask_name\twbs_id\n"
        b"%R\t10\t\tBlank Code Task\t1\n"
        b"%T\tTASKPRED\n%F\ttask_id\tpred_task_id\tpred_type\tlag_hr_cnt\n"
        b"%R\t10\t9999\tPR_FS\t8\n"
        b"%R\t8888\t7777\tPR_SS\t0\n"
        b"%E\n"
    )
    res = extractors.extract_xer(xer_bytes)
    assert res["metadata"]["project_count"] == 0
    assert res["metadata"]["predecessor_count"] == 2
    assert res["metadata"]["orphan_predecessor_count"] == 2
    pred_table = next(t for t in res["tables"] if t["name"] == "TASKPRED")
    # Task 10 has empty task_code, so must fall back to "10", not ""!
    assert pred_table["rows"][0][0] == "9999"
    assert pred_table["rows"][0][1] == "10"


def test_vsdx_missing_pages_xml_and_masters_falls_back_to_page1():
    page_xml = (
        '<PageContents xmlns="http://schemas.microsoft.com/office/visio/2012/main">'
        '<Shapes><Shape ID="1" NameU="Server"><Text>Primary Firewall</Text></Shape></Shapes>'
        "</PageContents>"
    )
    data = _zip_bytes({"visio/pages/page1.xml": page_xml})
    res = extractors.extract_vsdx(data)
    assert res["metadata"]["page_count"] == 1
    assert "Primary Firewall" in res["markdown"]


@pytest.mark.parametrize(
    "malicious_xml",
    [
        '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><PageContents><Shapes><Shape ID="1"><Text>&xxe;</Text></Shape></Shapes></PageContents>',
        '<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;&lol;">]><PageContents><Shapes><Shape ID="1"><Text>&lol2;</Text></Shape></Shapes></PageContents>',
    ],
)
def test_vsdx_blocks_xxe_and_entity_expansion_attacks(malicious_xml: str):
    data = _zip_bytes({"visio/pages/page1.xml": malicious_xml})
    with pytest.raises(extractors.ExtractionError) as exc:
        extractors.extract_vsdx(data)
    assert exc.value.code == "unsafe_xml"


def test_vsdx_deeply_nested_shapes_no_recursion_error():
    depth = 1300
    opening = "".join(f'<Shapes><Shape ID="{i}" NameU="Box{i}">' for i in range(1, depth + 1))
    closing = "".join("</Shape></Shapes>" for _ in range(depth))
    xml_doc = (
        '<PageContents xmlns="http://schemas.microsoft.com/office/visio/2012/main">'
        + opening
        + "<Text>Deep Leaf Shape</Text>"
        + closing
        + "</PageContents>"
    )
    data = _zip_bytes({"visio/pages/page1.xml": xml_doc})
    res = extractors.extract_vsdx(data)
    assert res["metadata"]["shape_count"] == depth
    assert "Deep Leaf Shape" in res["markdown"]


def test_vsdx_broken_connectors_and_dangling_endpoints():
    xml_doc = (
        '<PageContents xmlns="http://schemas.microsoft.com/office/visio/2012/main">'
        '<Shapes>'
        '  <Shape ID="1" NameU="NodeA"><Text>Gateway</Text></Shape>'
        '  <Shape ID="2" NameU="Dynamic connector"><Cell N="ObjType" V="2"/><Text>TLS</Text></Shape>'
        '</Shapes>'
        '<Connects>'
        '  <Connect FromSheet="2" FromCell="BeginX" ToSheet="1"/>'
        '  <Connect FromSheet="2" FromCell="EndX" ToSheet="999"/>'
        '  <Connect FromSheet="3" FromCell="BeginX" ToSheet="888"/>'
        '  <Connect FromSheet="" FromCell="BeginX" ToSheet="1"/>'
        '</Connects>'
        '</PageContents>'
    )
    data = _zip_bytes({"visio/pages/page1.xml": xml_doc})
    res = extractors.extract_vsdx(data)
    assert res["metadata"]["connector_count"] == 2
    assert "Gateway" in res["markdown"]
    assert "999" in res["markdown"]


def test_vsdx_malformed_xml_raises_clean_extraction_error():
    data = _zip_bytes({"visio/pages/page1.xml": "<PageContents><Shapes><Shape ID='1'"})
    with pytest.raises(extractors.ExtractionError) as exc:
        extractors.extract_vsdx(data)
    assert exc.value.code == "parse_error"


@pytest.mark.parametrize("bad_len", [0, 8, 19, 31])
def test_access_truncated_headers_raise_clean_extraction_error(bad_len: int):
    raw = (b"\x00\x01\x00\x00Standard Jet DB\x00\x01" + b"\x00" * 32)[:bad_len]
    with pytest.raises(extractors.ExtractionError) as exc:
        extractors.extract_access_native(raw, ext="mdb")
    assert exc.value.code == "parse_error"


def test_access_minimal_32byte_header_and_truncated_trailing_tdef_page():
    hdr32 = b"\x00\x01\x00\x00Standard Jet DB\x00\x01" + b"\x00" * 11
    res32 = extractors.extract_access_native(hdr32, ext="mdb")
    assert res32["metadata"]["page_count"] == 1

    # Full page 0 + 1-byte truncated TDEF page 1 (0x02) -> must not crash with struct.error
    page0 = bytearray(4096)
    page0[0:21] = b"\x00\x01\x00\x00Standard ACE DB\x00\x05"
    res_trunc = extractors.extract_access_native(bytes(page0) + b"\x02", ext="accdb")
    assert res_trunc["metadata"]["tdef_page_count"] == 1


def test_access_accdb_utf16le_non_ascii_records():
    page0 = bytearray(4096)
    page0[0:21] = b"\x00\x01\x00\x00Standard ACE DB\x00\x05"
    page1 = bytearray(4096)
    page1[0] = 0x01  # data page
    payload = "MSysObjects\x00\x00Client_José_García\x00\x00".encode("utf-16-le")
    page1[32 : 32 + len(payload)] = payload
    res = extractors.extract_access_native(bytes(page0) + bytes(page1), ext="accdb")
    assert "MSysObjects" in res["metadata"]["table_names"]
    assert "Client_José_García" in res["markdown"]


def test_wpd_prefix_and_packet_edge_cases():
    # 1. Empty document area (doc_area_ptr == len(data)) MUST NOT leak prefix bytes as document body!
    prefix = b"PREFIX_ONLY_META_STR"
    doc_ptr = 16 + len(prefix)
    hdr = b"\xffWPC" + struct.pack("<I", doc_ptr) + bytes([1, 10, 2, 1]) + struct.pack("<HH", 0, 0)
    res_empty_doc = extractors.extract_wpd_native(hdr + prefix)
    assert res_empty_doc["metadata"]["paragraph_count"] == 0
    assert "PREFIX_ONLY_META_STR" in res_empty_doc["metadata"]["prefix_metadata"]

    # 2. Adversarial WP6 packets: zero-size, under-size (<4), overflow-size (65535), unterminated 0xC5, valid 0xC0 typography
    doc_area = (
        b"Opening sentence"
        + b"\xc0\x22\x04\xc0"  # WP6 charset 4 em-dash (0x22 == 34 -> '—')
        + b"\xd0\x00\x00\x00"  # pkt_size == 0
        + b"\xd1\x00\x02\x00"  # pkt_size == 2 (<4)
        + b"\xd2\x00\xff\xff"  # pkt_size == 65535 (past EOF)
        + b"\xc5unterminated"  # 0xC1..0xCF without closing 0xC5
        + b"\x85Closing paragraph."
    )
    wpd_wild = b"\xffWPC" + struct.pack("<I", 16) + bytes([1, 10, 2, 1]) + struct.pack("<HH", 0, 0) + doc_area
    res_wild = extractors.extract_wpd_native(wpd_wild)
    assert "Opening sentence" in res_wild["markdown"]
    assert "—" in res_wild["markdown"]
    assert "Closing paragraph." in res_wild["markdown"]

    # 3. Encrypted WPD raises encrypted_document
    wpd_enc = b"\xffWPC" + struct.pack("<I", 16) + bytes([1, 10, 2, 1]) + struct.pack("<HH", 0xBEEF, 0) + b"secret"
    with pytest.raises(extractors.ExtractionError) as exc:
        extractors.extract_wpd_native(wpd_enc)
    assert exc.value.code == "encrypted_document"


def test_eml_malformed_mime_headers_and_corrupt_base64():
    raw_eml = (
        b"From: =?invalid-charset?B?!!!notbase64?=\r\n"
        b"To: broken-group:a@b, <bad\r\n"
        b"Date: Not A Real RFC Date 99/99/9999\r\n"
        b"Subject: =?utf-8?Q?Wild_Test_=FF=FE?=\r\n"
        b"MIME-Version: 1.0\r\n"
        b"Content-Type: multipart/mixed; boundary=\"bnd1\"\r\n"
        b"\r\n"
        b"--bnd1\r\n"
        b"Content-Type: text/plain; charset=\"bogus-9999\"\r\n"
        b"Content-Transfer-Encoding: base64\r\n"
        b"\r\n"
        b"!!!NOT_VALID_BASE64@@@\r\n"
        b"--bnd1\r\n"
        b"Content-Type: text/plain; charset=\"utf-8\"\r\n"
        b"\r\n"
        b"Recovered clean fallback body text.\r\n"
        b"--bnd1--\r\n"
    )
    res = extractors.extract_eml(raw_eml)
    assert "Recovered clean fallback body text." in res["markdown"]


def test_eml_utf7_valid_and_malformed_and_nested_rfc822_attachment():
    # Valid UTF-7 ("Caf+AOk-" -> "Café") + malformed UTF-7 ("+INVALID-") + nested message/rfc822 attachment
    raw_eml = (
        b"From: sender@example.test\r\n"
        b"To: ops@example.test\r\n"
        b"Subject: UTF-7 and Nested EML\r\n"
        b"MIME-Version: 1.0\r\n"
        b"Content-Type: multipart/mixed; boundary=\"outer\"\r\n"
        b"\r\n"
        b"--outer\r\n"
        b"Content-Type: text/plain; charset=\"utf-7\"\r\n"
        b"\r\n"
        b"Caf+AOk- budget review.\r\n"
        b"--outer\r\n"
        b"Content-Type: text/plain; charset=\"utf-7\"\r\n"
        b"\r\n"
        b"Broken +@@@INVALID- sequence stays safe.\r\n"
        b"--outer\r\n"
        b"Content-Type: message/rfc822; name=\"forwarded.eml\"\r\n"
        b"Content-Disposition: attachment; filename=\"forwarded.eml\"\r\n"
        b"\r\n"
        b"From: inner@example.test\r\n"
        b"Subject: Inner Forwarded Note\r\n"
        b"\r\n"
        b"Inner message body content.\r\n"
        b"--outer--\r\n"
    )
    res = extractors.extract_eml(raw_eml)
    assert "Café budget review." in res["markdown"]
    assert "sequence stays safe." in res["markdown"]
    att_names = [a["filename"] for a in res["metadata"]["attachments"]]
    assert "forwarded.eml" in att_names


def test_msg_nested_embedded_attachments_do_not_clobber_filenames():
    # Build an OLE2 .msg with an outer attachment and a nested embedded .msg attachment
    # using distinct hierarchical storage paths.
    sector_size = 512
    freesect, endofchain, fatsect, nostream = 0xFFFFFFFF, 0xFFFFFFFE, 0xFFFFFFFD, 0xFFFFFFFF

    # Manually build hierarchical OLE2 with storages:
    # 0: Root Entry (child=1)
    # 1: __substg1.0_0037001F (Subject) (right=2)
    # 2: __substg1.0_1000001F (Body) (right=3)
    # 3: __attach_version1.0_#00000000 (storage, child=4)
    # 4: __substg1.0_3707001F ("outer_wrapper.msg") (right=5)
    # 5: __substg1.0_3701000D (storage, child=6)
    # 6: __attach_version1.0_#00000000 (nested storage, child=7)
    # 7: __substg1.0_3707001F ("inner_invoice.pdf") (right=8)
    # 8: __substg1.0_37010102 (b"%PDF-1.4 inner")
    stream_payloads = {
        1: "Parent Subject".encode("utf-16-le"),
        2: "Parent body text.".encode("utf-16-le"),
        4: "outer_wrapper.msg".encode("utf-16-le"),
        7: "inner_invoice.pdf".encode("utf-16-le"),
        8: b"%PDF-1.4 inner",
    }
    fat: dict[int, int] = {0: fatsect}
    sectors: dict[int, bytes] = {}
    start_map: dict[int, int] = {}
    next_sec = 1
    for sid, payload in stream_payloads.items():
        sectors[next_sec] = payload.ljust(sector_size, b"\x00")
        fat[next_sec] = endofchain
        start_map[sid] = next_sec
        next_sec += 1

    dir_buf = bytearray(3 * sector_size)  # 12 entries capacity

    def _wd(slot: int, name: str, otype: int, right: int, child: int, ssec: int, sz: int) -> None:
        off = slot * 128
        rn = (name[:31] + "\x00").encode("utf-16-le")
        dir_buf[off : off + len(rn)] = rn
        struct.pack_into("<H", dir_buf, off + 64, len(rn))
        dir_buf[off + 66] = otype
        dir_buf[off + 67] = 1
        struct.pack_into("<III", dir_buf, off + 68, nostream, right, child)
        struct.pack_into("<II", dir_buf, off + 116, ssec, sz)

    _wd(0, "Root Entry", 5, nostream, 1, endofchain, 0)
    _wd(1, "__substg1.0_0037001F", 2, 2, nostream, start_map[1], len(stream_payloads[1]))
    _wd(2, "__substg1.0_1000001F", 2, 3, nostream, start_map[2], len(stream_payloads[2]))
    _wd(3, "__attach_version1.0_#00000000", 1, nostream, 4, endofchain, 0)
    _wd(4, "__substg1.0_3707001F", 2, 5, nostream, start_map[4], len(stream_payloads[4]))
    _wd(5, "__substg1.0_3701000D", 1, nostream, 6, endofchain, 0)
    _wd(6, "__attach_version1.0_#00000000", 1, nostream, 7, endofchain, 0)
    _wd(7, "__substg1.0_3707001F", 2, 8, nostream, start_map[7], len(stream_payloads[7]))
    _wd(8, "__substg1.0_37010102", 2, nostream, nostream, start_map[8], len(stream_payloads[8]))

    dir_start = next_sec
    for d in range(3):
        sectors[next_sec] = bytes(dir_buf[d * sector_size : (d + 1) * sector_size])
        fat[next_sec] = (next_sec + 1) if d < 2 else endofchain
        next_sec += 1

    fsec = bytearray(sector_size)
    for i in range(128):
        struct.pack_into("<I", fsec, i * 4, fat.get(i, freesect))
    sectors[0] = bytes(fsec)

    hdr = bytearray(sector_size)
    hdr[0:8] = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
    struct.pack_into("<HHHHHH", hdr, 24, 62, 3, 0xFFFE, 9, 6, 0)
    struct.pack_into("<IIIIIIIII", hdr, 40, 0, 1, dir_start, 0, 0, endofchain, 0, endofchain, 0)
    struct.pack_into("<I", hdr, 76, 0)
    for i in range(1, 109):
        struct.pack_into("<I", hdr, 76 + i * 4, freesect)

    msg_bytes = bytes(hdr) + b"".join(sectors[i] for i in range(next_sec))
    res = extractors.extract_msg_native(msg_bytes)
    att_names = {a["filename"] for a in res["metadata"]["attachments"]}
    assert "outer_wrapper.msg" in att_names
    assert "inner_invoice.pdf" in att_names
    assert res["metadata"]["attachment_count"] == 2


def test_rtf_fuzz_huge_numeric_param_lone_surrogate_bin_and_deep_braces():
    # 1. 5000-digit numeric parameter (Python 3.12 int() raises ValueError at >4300 digits!)
    huge_param = b"{\\rtf1\\ansi\\fs" + (b"9" * 5000) + b" Safe After Huge Param\\par}"
    r1 = extractors.extract_rtf(huge_param)
    assert "Safe After Huge Param" in r1["markdown"]

    # 2. Lone UTF-16 surrogate \u55296? + valid surrogate pair \u55357?\u56832? (😀) -> MUST encode as valid UTF-8!
    surrogate_rtf = b"{\\rtf1\\ansi Before \\u55296? Middle \\u-10179?\\u-8704? After\\par}"
    r2 = extractors.extract_rtf(surrogate_rtf)
    r2["markdown"].encode("utf-8")  # Must NEVER raise UnicodeEncodeError!
    json.dumps(r2)
    assert "Before" in r2["markdown"]
    assert "After" in r2["markdown"]

    # 3. \bin10 containing closing braces + malformed hex escape \'ZZ + huge \uc999999
    bin_rtf = b"{\\rtf1\\ansi\\uc999999 \\bin10}}}}}}}}}}Hello \\'ZZWorld\\par}"
    r3 = extractors.extract_rtf(bin_rtf)
    assert "Hello" in r3["markdown"]
    assert "World" in r3["markdown"]

    # 4. 3000 nested braces
    deep_rtf = b"{\\rtf1" + (b"{" * 3000) + b"Deep RTF Text" + (b"}" * 3000) + b"}"
    r4 = extractors.extract_rtf(deep_rtf)
    assert "Deep RTF Text" in r4["markdown"]


def test_xps_malformed_xml_xxe_and_nan_inf_origin_coords():
    # 1. Malformed XML raises clean ExtractionError (not raw ET.ParseError!)
    bad_xps = _zip_bytes({"Documents/1/Pages/1.fpage": "<FixedPage><Glyphs UnicodeString='unclosed'"})
    with pytest.raises(extractors.ExtractionError) as exc1:
        extractors.extract_xps(bad_xps)
    assert exc1.value.code == "parse_error"

    # 2. XXE attempt in XPS .fpage is blocked with unsafe_xml!
    xxe_xps = _zip_bytes(
        {
            "Documents/1/Pages/1.fpage": (
                '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/hosts">]>'
                '<FixedPage><Glyphs OriginX="10" OriginY="20" UnicodeString="&e;"/></FixedPage>'
            )
        }
    )
    with pytest.raises(extractors.ExtractionError) as exc2:
        extractors.extract_xps(xxe_xps)
    assert exc2.value.code == "unsafe_xml"

    # 3. NaN / inf / -inf OriginX & OriginY MUST NOT crash round(oy / 4.0)!
    nan_xps = _zip_bytes(
        {
            "Documents/1/Pages/1.fpage": (
                '<FixedPage xmlns="http://schemas.microsoft.com/xps/2005/06">'
                '<Glyphs OriginX="NaN" OriginY="NaN" UnicodeString="Alpha"/>'
                '<Glyphs OriginX="inf" OriginY="-inf" UnicodeString="Beta"/>'
                '<Glyphs OriginX="20" OriginY="40" UnicodeString="Gamma"/>'
                "</FixedPage>"
            )
        }
    )
    res = extractors.extract_document(nan_xps, filename="wild_nan.oxps")
    assert res["format"] == "xps"
    assert "Alpha" in res["markdown"]
    assert "Beta" in res["markdown"]
    assert "Gamma" in res["markdown"]


@pytest.mark.parametrize("fmt_ext,xml_member", [("docx", "word/document.xml"), ("ods", "content.xml"), ("odt", "content.xml"), ("odp", "content.xml"), ("xlsx", "xl/workbook.xml")])
def test_ooxml_and_odf_extractors_block_xxe_attempts(fmt_ext: str, xml_member: str):
    xxe_payload = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY p SYSTEM "file:///etc/passwd">]><root>&p;</root>'
    data = _zip_bytes({xml_member: xxe_payload})
    with pytest.raises(extractors.ExtractionError) as exc:
        extractors.extract_document(data, filename=f"attack.{fmt_ext}")
    assert exc.value.code == "unsafe_xml"


def test_fire_multi_payer_same_form_never_mixed_in_portal_batch_python_and_js():
    recs = [
        _t_rec_b(2, seq=1),
        _a_rec_b(b"NE", b"1", payer_tin=b"011111111", payer_name=b"PAYER ONE LLC", seq=2),
        _b_rec_b({"1": 110000}, seq=3, tin=b"201111111", name1=b"CONTRACTOR ONE LLC"),
        _c_rec_b(1, {"1": 110000}, seq=4),
        _a_rec_b(b"NE", b"1", payer_tin=b"022222222", payer_name=b"PAYER TWO LLC", seq=5),
        _b_rec_b({"1": 220000}, seq=6, tin=b"202222222", name1=b"CONTRACTOR TWO LLC"),
        _c_rec_b(1, {"1": 220000}, seq=7),
        _f_rec_b(2, 2, seq=8),
    ]
    raw = b"\r\n".join(recs) + b"\r\n"

    py_res = parse_fire_text(decode_fire_bytes(raw), strict_tin=True)
    py_files, py_manifest = render_iris_portal_batches(py_res, mask_tins=False)
    assert py_manifest["total_batches"] == 2
    assert set(py_files.keys()) == {"iris_1099_nec_2026_p01_batch_001.csv", "iris_1099_nec_2026_p02_batch_001.csv"}

    js_out = _run_wave1_js_fire(raw, build_zip=True, mask_tins=False)
    assert js_out["parsed"]["batchCount"] == 2
    assert js_out["zipInfo"]["totalBatches"] == 2
    with zipfile.ZipFile(io.BytesIO(__import__("base64").b64decode(js_out["zipInfo"]["zipB64"]))) as zf:
        for fname, py_csv in py_files.items():
            assert zf.read(fname).decode("utf-8") == py_csv


def test_fire_blank_payee_name_csv_parity_and_unsupported_return_type_and_dup_c():
    # (a) Blank payee name in FIRE emits "" in IRIS CSV (never UI placeholder "Payee #1") in BOTH Python & JS
    recs_blank = [
        _t_rec_b(1, seq=1),
        _a_rec_b(b"NE", b"1", seq=2),
        _b_rec_b({"1": 50000}, seq=3, name1=b""),
        _c_rec_b(1, {"1": 50000}, seq=4),
        _f_rec_b(1, 1, seq=5),
    ]
    raw_blank = b"\r\n".join(recs_blank) + b"\r\n"
    py_csv, _ = render_iris_csv(parse_fire_text(decode_fire_bytes(raw_blank), strict_tin=True), mask_tins=False)
    js_out = _run_wave1_js_fire(raw_blank, mask_tins=False)
    assert js_out["csvText"] == py_csv

    # (b) Unsupported A-record return type ("ZZ") & duplicate C-record fail tie-out in BOTH Python & JS
    recs_bad = [
        _t_rec_b(1, seq=1),
        _a_rec_b(b"ZZ", b"1", seq=2),
        _b_rec_b({"1": 50000}, seq=3),
        _c_rec_b(1, {"1": 50000}, seq=4),
        _c_rec_b(1, {"1": 50000}, seq=5),
        _f_rec_b(1, 1, seq=6),
    ]
    raw_bad = b"\r\n".join(recs_bad) + b"\r\n"
    py_bad = parse_fire_text(decode_fire_bytes(raw_bad), strict_tin=True)
    assert py_bad.tie_out_passed is False
    js_bad = _run_wave1_js_fire(raw_bad, mask_tins=False)
    assert js_bad["parsed"]["tieOutPass"] is False
    assert js_bad["parsed"]["totalErrors"] >= 2


def test_fire_overlong_800_byte_line_rejected_python_and_js():
    long_b = _b_rec_b({"1": 50000}, seq=3, width=800)
    raw = b"\r\n".join([_t_rec_b(1, seq=1), _a_rec_b(b"NE", b"1", seq=2), long_b, _c_rec_b(1, {"1": 50000}, seq=4), _f_rec_b(1, 1, seq=5)]) + b"\r\n"
    py_res = parse_fire_text(decode_fire_bytes(raw), strict_tin=True)
    assert py_res.tie_out_passed is False
    assert any(e.code == "invalid_record_length" for e in py_res.errors)
    js_out = _run_wave1_js_fire(raw, mask_tins=False)
    assert js_out["parsed"]["isInvalidFile"] is True
    assert js_out["parsed"]["non750Count"] == 1


@pytest.mark.parametrize("stream_name,expected_hint", [("WordDocument", "Word"), ("Workbook", "Excel")])
def test_pub_browser_engine_rejects_spoofed_non_publisher_ole2(stream_name: str, expected_hint: str):
    raw = _build_ole2_advanced([(stream_name, b"Spoofed Office document bytes")], major_version=3)
    js_res = _run_pub_js(raw, f"spoof_{stream_name.lower()}.pub")["doc"]
    assert js_res["valid"] is False
    assert expected_hint in js_res["status"]


def test_legacy_corrupt_wpd_msg_rtf_raise_clean_extraction_errors():
    with pytest.raises(extractors.ExtractionError) as e_wpd:
        extractors.extract_wpd_native(b"\xffWPC\x00\x00")
    assert e_wpd.value.code == "parse_error"

    with pytest.raises(extractors.ExtractionError) as e_msg:
        extractors.extract_msg_native(b"not an ole2 msg container")
    assert e_msg.value.code == "parse_error"

    with pytest.raises(extractors.ExtractionError) as e_rtf:
        extractors.extract_rtf(b"plain text without rtf header")
    assert e_rtf.value.code == "parse_error"

