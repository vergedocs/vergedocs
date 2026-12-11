"""Hardening verification tests for VergeDocs Publisher Rescue Browser Engine.

Covers Codex adversarial audit findings:
  - #9: Complete UTF-16 code point decoding (including surrogate pairs like U+20000),
        isolated 1-character label preservation ("X") without binary false positives,
        pre-filter dropped source character counting + truncated flag, and explicit
        WinAnsi transliteration distinction vs untouched original UTF-16 text.
  - #33: Incremental one-volume-at-a-time PKZIP streaming with explicit maxVolumeBytes
         & maxTotalOutputBytes memory budgets, immediate buffer release, non-retaining
         buildPkzipVolumes planner, and recoverable partial-export UI queue + folder streaming.
  - #31: Publisher page trial terms (3 browser text-recovery PDFs per batch), $29 Studio
         vs $49 Rescue Solo distinction, and seat/organization tiers beside pricing.

Copyright (c) 2026 VergeDocs
"""

from __future__ import annotations

import base64
import csv
import functools
import http.server
import io
import json
import socketserver
import subprocess
import threading
import zipfile
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from playwright.sync_api import sync_playwright

REPO_ROOT = Path(__file__).resolve().parents[1]
SITE_DIR = REPO_ROOT / "site"
PUB_JS = SITE_DIR / "assets" / "pub-browser-engine.js"
PUB_HTML = SITE_DIR / "tools" / "publisher-rescue" / "index.html"


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _run_node(script: str, extra_args: list[str] | None = None, stdin_bytes: bytes = b"") -> dict[str, Any]:
    proc = subprocess.run(
        ["node", "-e", script, str(PUB_JS), *(extra_args or [])],
        input=stdin_bytes,
        capture_output=True,
        check=False,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr.decode("utf-8", errors="replace")
    return json.loads(proc.stdout.decode("utf-8"))


# ===========================================================================
# Finding #9: Complete UTF-16 Surrogate Pairs, Isolated 1-Char Labels, Loss
#             Telemetry Before Filtering, & WinAnsi vs UTF-16 Distinction
# ===========================================================================


@pytest.mark.parametrize("delimiter", ["\x00\x00", "\r\n"])
def test_pub_utf16_surrogate_pair_isolated_x_ab_cyrillic_and_repeated_header_survive(delimiter: str) -> None:
    """Synthetic UTF-16 fixture with repeated header, 'AB', isolated 'X', Cyrillic, and U+20000 survives intact."""
    node_script = r"""
const fs = require("fs");
const vm = require("vm");
const jsPath = process.argv[1];
const delim = JSON.parse(process.argv[2]);

const src = fs.readFileSync(jsPath, "utf8");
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
  ArrayBuffer,
  Symbol
};
ctx.globalThis = ctx;
vm.runInNewContext(src, ctx);
const eng = ctx.window.VergeDocsPubEngine;

const storyItems = [
  "QUARTERLY CIVIC HEADER",
  "AB",
  "X",
  "\u041F\u0440\u0438\u0432\u0435\u0442",
  "\uD840\uDC00",
  "QUARTERLY CIVIC HEADER"
];
const storyUtf16 = eng.encodeUtf16LeBytes(storyItems.join(delim));
const pubBytes = eng.buildSyntheticOle2([
  { name: "Quill", data: storyUtf16 },
  { name: "Contents", data: eng.encodeUtf16LeBytes("Layout Metadata") },
  { name: "EscherStm", data: new Uint8Array([0x45, 0x53, 0x43, 0x48]) }
]);

const doc = eng.inspectPubFileBytes(pubBytes, "fixture/multilingual_labels.pub");
const pdfBytes = eng.buildPdfBytes(doc);
const docxBytes = eng.buildDocxBytes(doc);
const auditCsv = eng.buildEolAuditCsvReport([doc]);

process.stdout.write(JSON.stringify({
  doc,
  pdfText: Buffer.from(pdfBytes).toString("latin1"),
  docxB64: Buffer.from(docxBytes).toString("base64"),
  auditCsv
}));
"""
    res = _run_node(node_script, [json.dumps(delimiter)])
    doc = res["doc"]
    paras = doc["paragraphs"]

    assert doc["valid"] is True
    # All 6 story entries survive in exact document order (plus Contents "Layout Metadata")
    assert paras.count("QUARTERLY CIVIC HEADER") == 2, f"Repeated header lost: {paras}"
    assert "AB" in paras, f"2-char label AB lost: {paras}"
    assert "X" in paras, f"Isolated 1-char label X lost: {paras}"
    assert "Привет" in paras, f"Cyrillic word lost: {paras}"
    assert "\U00020000" in paras, f"Supplementary-plane ideograph U+20000 lost: {paras}"
    assert paras[:6] == [
        "QUARTERLY CIVIC HEADER",
        "AB",
        "X",
        "Привет",
        "\U00020000",
        "QUARTERLY CIVIC HEADER",
    ]

    # Exact extraction vs WinAnsi PDF transliteration telemetry
    assert doc["droppedCharCount"] == 0
    assert doc["extractionTruncated"] is False
    assert doc["utf8Lossless"] is True
    # 6 Cyrillic chars transliterated + 1 supplementary ideograph escaped = 7
    assert doc["pdfTransliteratedOnlyCount"] == 6
    assert doc["pdfEscapedCharCount"] == 1
    assert doc["transliteratedCharCount"] == 7
    assert doc["pdfLossy"] is True
    assert doc["truncated"] is True
    assert "Cyrillic" in doc["nonLatinScripts"]
    assert any("CJK" in s for s in doc["nonLatinScripts"])

    # Verify UTF-8 DOCX preserves untouched original UTF-16 text verbatim
    docx_bytes = base64.b64decode(res["docxB64"])
    with zipfile.ZipFile(io.BytesIO(docx_bytes), "r") as zf:
        doc_xml = zf.read("word/document.xml").decode("utf-8")
    assert "QUARTERLY CIVIC HEADER" in doc_xml
    assert ">AB<" in doc_xml
    assert ">X<" in doc_xml
    assert "Привет" in doc_xml
    assert "\U00020000" in doc_xml
    assert "UTF-8 Fidelity Note" in doc_xml

    # Verify PDF explicitly distinguishes WinAnsi transliterated/escaped lines from untouched UTF-16 text
    pdf_text = res["pdfText"]
    assert "WINANSI TRANSLITERATION WARNING" in pdf_text
    assert "Privet" in pdf_text
    assert "[U+20000]" in pdf_text
    assert "[U+D840]" not in pdf_text and "[U+DC00]" not in pdf_text
    assert "[WinAnsi fallback:" in pdf_text
    # Untouched ASCII lines must NOT be tagged with WinAnsi fallback
    assert "(AB) Tj" in pdf_text
    assert "(X) Tj" in pdf_text

    # Verify CSV audit telemetry columns
    rows = list(csv.DictReader(io.StringIO(res["auditCsv"])))
    assert len(rows) == 1
    assert rows[0]["dropped_char_count"] == "0"
    assert rows[0]["pdf_transliterated_char_count"] == "7"
    assert rows[0]["truncated"] == "true"


def test_pub_source_char_loss_counted_before_filtering_and_no_binary_false_positives() -> None:
    """Dropped/unrepresentable UTF-16 chars increment droppedCharCount & set truncated=true; binary noise stays clean."""
    node_script = r"""
const fs = require("fs");
const vm = require("vm");
const jsPath = process.argv[1];
const src = fs.readFileSync(jsPath, "utf8");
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
  ArrayBuffer,
  Symbol
};
ctx.globalThis = ctx;
vm.runInNewContext(src, ctx);
const eng = ctx.window.VergeDocsPubEngine;

// 1. Fixture with 3 unrepresentable/malformed source UTF-16 units inside valid story text:
//    lone high surrogate 0xD800, PUA 0xE001, XML-illegal BEL 0x0007
const lossyUnits = [];
function pushStr(s) {
  for (let i = 0; i < s.length; i++) lossyUnits.push(s.charCodeAt(i));
}
pushStr("Section One");
lossyUnits.push(0x0000, 0x0000);
pushStr("Alpha ");
lossyUnits.push(0xD800); // lone high surrogate
pushStr(" Beta");
lossyUnits.push(0x0000, 0x0000);
pushStr("Gamma ");
lossyUnits.push(0xE001); // Private Use Area
pushStr(" Delta");
lossyUnits.push(0x0000, 0x0000);
pushStr("Epsilon ");
lossyUnits.push(0x0007); // XML-illegal control char
pushStr(" Zeta");

const lossyBytes = new Uint8Array(lossyUnits.length * 2);
for (let i = 0; i < lossyUnits.length; i++) {
  lossyBytes[i * 2] = lossyUnits[i] & 0xFF;
  lossyBytes[i * 2 + 1] = (lossyUnits[i] >>> 8) & 0xFF;
}
const lossyPub = eng.buildSyntheticOle2([
  { name: "Quill", data: lossyBytes },
  { name: "Contents", data: eng.encodeUtf16LeBytes("Doc Info") }
]);
const lossyDoc = eng.inspectPubFileBytes(lossyPub, "lossy.pub");
const lossyPdf = Buffer.from(eng.buildPdfBytes(lossyDoc)).toString("latin1");

// 2. Clean pure-ASCII fixture: 0 dropped, 0 transliterated, truncated=false
const cleanPub = eng.buildSyntheticOle2([
  { name: "Quill", data: eng.encodeUtf16LeBytes("Clean Latin Bulletin\0\0Paragraph Two") },
  { name: "Contents", data: eng.encodeUtf16LeBytes("Standard Layout") }
]);
const cleanDoc = eng.inspectPubFileBytes(cleanPub, "clean.pub");

// 3. Binary-only / image-only fixture with binary 32-bit int 65 (00 00 41 00 00 00) inside binary header:
//    must NOT turn binary struct integer into a bogus 1-char "A" story!
const binHeader = new Uint8Array(256);
for (let k = 0; k < binHeader.length; k++) binHeader[k] = (k * 37 + 13) & 0xFF;
binHeader[20] = 0x00; binHeader[21] = 0x00;
binHeader[22] = 0x41; binHeader[23] = 0x00; // 0x0041 = 'A' surrounded by NULs in binary struct
binHeader[24] = 0x00; binHeader[25] = 0x00;
const imgBuf = new Uint8Array([0xFF, 0xD8, 0xFF, 0xE0, 0x00, 0x10, 0x4A, 0x46, 0x49, 0x46, 0x00, 0x01, 0x01, 0x00, 0x00, 0x01, 0x00, 0x01]);
const imgOnlyPub = eng.buildSyntheticOle2([
  { name: "Contents", data: binHeader },
  { name: "EscherDelayStm", data: imgBuf }
]);
const imgOnlyDoc = eng.inspectPubFileBytes(imgOnlyPub, "artwork_only.pub");

process.stdout.write(JSON.stringify({ lossyDoc, lossyPdf, cleanDoc, imgOnlyDoc }));
"""
    res = _run_node(node_script)

    lossy = res["lossyDoc"]
    assert lossy["valid"] is True
    assert lossy["droppedCharCount"] == 3, f"Expected 3 dropped source chars, got {lossy}"
    assert lossy["extractionTruncated"] is True
    assert lossy["truncated"] is True
    assert lossy["utf8Lossless"] is False
    assert "U+D800" in lossy["droppedCharSamples"]
    assert "U+E001" in lossy["droppedCharSamples"]
    assert "U+0007" in lossy["droppedCharSamples"]
    assert "COMPLETENESS / LOSS NOTICE" in res["lossyPdf"]
    assert r"3 unsupported source character\(s\) dropped" in res["lossyPdf"]

    clean = res["cleanDoc"]
    assert clean["valid"] is True
    assert clean["droppedCharCount"] == 0
    assert clean["transliteratedCharCount"] == 0
    assert clean["truncated"] is False
    assert clean["extractionTruncated"] is False
    assert clean["pdfLossy"] is False
    assert clean["utf8Lossless"] is True

    img_only = res["imgOnlyDoc"]
    assert img_only["valid"] is True
    assert img_only["imageOnlyDetected"] is True
    assert img_only["rawParagraphCount"] == 0
    assert img_only["totalMedia"] >= 1


# ===========================================================================
# Finding #33: One-Volume-at-a-Time Streaming PKZIP & Memory Budget Enforcement
# ===========================================================================


def test_pub_streaming_pkzip_one_volume_at_a_time_and_memory_budget() -> None:
    """Verify lazy entry rendering, zero simultaneous multi-volume retention, immediate release, and output budget."""
    node_script = r"""
const fs = require("fs");
const vm = require("vm");
const jsPath = process.argv[1];
const src = fs.readFileSync(jsPath, "utf8");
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
  ArrayBuffer,
  Symbol
};
ctx.globalThis = ctx;
vm.runInNewContext(src, ctx);
const eng = ctx.window.VergeDocsPubEngine;

async function main() {
  // 1. Verify buildPkzipVolumes returns a non-retaining lazy plan (0 Uint8Array buffers retained)
  let eagerRenderCount = 0;
  const descriptors = [];
  for (let i = 1; i <= 9; i++) {
    descriptors.push({
      name: `folder/doc_${i}.txt`,
      estimatedBytes: 1200,
      render() {
        eagerRenderCount++;
        return new Uint8Array(1200).fill(65 + (i % 26));
      }
    });
  }

  const plan = eng.buildPkzipVolumes(descriptors, { maxVolumeBytes: 3200, maxTotalOutputBytes: 65536 });
  const retainedBufferCount = plan.volumes.filter(v => v.bytes !== undefined).length;
  const rendersDuringPlan = eagerRenderCount;

  // 2. Verify streamPkzipVolumes renders lazily, keeps at most 1 live volume buffer at a time,
  //    and releases each volume immediately after onVolume completes.
  let renderEvents = [];
  const lazyDescriptors = [];
  for (let i = 1; i <= 9; i++) {
    lazyDescriptors.push({
      name: `batch/item_${i}.txt`,
      estimatedBytes: 1200,
      render() {
        renderEvents.push(`render:${i}`);
        return new Uint8Array(1200).fill(65 + (i % 26));
      }
    });
  }

  const capturedRefs = [];
  const emittedZipsB64 = [];
  let maxSimultaneousLiveVolumes = 0;

  const streamSummary = await eng.streamPkzipVolumes(
    lazyDescriptors,
    async (vol) => {
      renderEvents.push(`emit_vol:${vol.volumeIndex}`);
      capturedRefs.push(vol);
      const liveNow = capturedRefs.filter(r => r.bytes !== null && !r.released).length;
      if (liveNow > maxSimultaneousLiveVolumes) maxSimultaneousLiveVolumes = liveNow;
      // Copy bytes only for Python zipfile structural verification
      emittedZipsB64.push(Buffer.from(vol.bytes).toString("base64"));
    },
    { maxVolumeBytes: 3200, maxTotalOutputBytes: 65536 }
  );

  const liveAfterStream = capturedRefs.filter(r => r.bytes !== null || !r.released).length;
  const summaryRetainedBuffers = streamSummary.volumes.filter(v => v.bytes !== undefined).length;

  // 3. Verify explicit maxTotalOutputBytes memory budget halts cleanly and keeps completed volumes
  const budgetVolumes = [];
  const budgetSummary = await eng.streamPkzipVolumes(
    lazyDescriptors,
    async (vol) => {
      budgetVolumes.push({ idx: vol.volumeIndex, bytes: vol.byteLength });
    },
    { maxVolumeBytes: 3200, maxTotalOutputBytes: 6200 }
  );

  process.stdout.write(JSON.stringify({
    planMode: plan.mode,
    planVolumeCount: plan.volumeCount,
    retainedBufferCount,
    rendersDuringPlan,
    renderEvents,
    maxSimultaneousLiveVolumes,
    liveAfterStream,
    summaryRetainedBuffers,
    streamSummary,
    emittedZipsB64,
    budgetSummary,
    budgetVolumes
  }));
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
"""
    res = _run_node(node_script)

    # Non-retaining planner assertions
    assert res["planMode"] == "lazy-volumes"
    assert res["planVolumeCount"] >= 4
    assert res["retainedBufferCount"] == 0, "buildPkzipVolumes must NOT retain volume Uint8Arrays simultaneously!"
    assert res["rendersDuringPlan"] == 0, "Planning volumes must NOT eagerly render all entries!"

    # Streaming one-volume-at-a-time & release assertions
    assert res["maxSimultaneousLiveVolumes"] == 1, "Peak live volume buffers must never exceed 1!"
    assert res["liveAfterStream"] == 0, "All volume buffers must be released (bytes=null) immediately!"
    assert res["summaryRetainedBuffers"] == 0
    assert res["streamSummary"]["completed"] is True
    assert res["streamSummary"]["totalEntries"] == 9
    assert res["streamSummary"]["totalVolumes"] >= 4

    # Verify lazy interleaving: Volume 1 MUST be emitted BEFORE item 9 is rendered!
    events = res["renderEvents"]
    assert events.index("emit_vol:1") < events.index("render:9"), f"Entries rendered upfront instead of lazily: {events}"

    # Verify every streamed volume is a genuine valid PKZIP 2.0 archive containing all 9 unique entries total
    recovered_names: list[str] = []
    for z_b64 in res["emittedZipsB64"]:
        raw_zip = base64.b64decode(z_b64)
        with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as zf:
            assert zf.testzip() is None
            for info in zf.infolist():
                recovered_names.append(info.filename)
                assert len(zf.read(info.filename)) == 1200
    assert sorted(recovered_names) == sorted(f"batch/item_{i}.txt" for i in range(1, 10))

    # Explicit output memory budget enforcement
    budget = res["budgetSummary"]
    assert budget["completed"] is False
    assert budget["budgetExceeded"] is True
    assert budget["totalBytes"] <= 6200
    assert budget["totalVolumes"] >= 1
    assert "memory budget exceeded" in budget["error"].lower()


# ===========================================================================
# Playwright E2E: Recoverable Partial-Export Queue, Blocked Multi-Download
# Recovery, File System Access API Folder Streaming, & #31 Pricing Alignment
# ===========================================================================


class _QuietHTTPHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return


class _ThreadingTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


def test_pub_playwright_recoverable_partial_export_folder_streaming_and_tier_copy() -> None:
    """End-to-end Playwright test of multi-volume queue recovery, blocked download retry, folder streaming & #31 UI."""
    # Generate ephemeral Ed25519 keypair for this isolated Playwright session
    priv = Ed25519PrivateKey.generate()
    pub_raw = priv.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    test_pub_b64 = _b64url(pub_raw)
    payload_obj = {
        "product": "publisher-rescue",
        "tier": "team",
        "holder": "Civic Archive QA",
        "org": "Civic Archive QA",
        "email": "qa@civic-archive.example",
        "license_id": "lic_pub_hardening_01",
        "seats": 5,
        "issued_at": "2026-12-01T00:00:00Z",
        "expires_at": None,
    }
    payload_b64 = _b64url(json.dumps(payload_obj, separators=(",", ":")).encode("utf-8"))
    signing_input = f"vd_pub_v1.{payload_b64}".encode("ascii")
    sig_b64 = _b64url(priv.sign(signing_input))
    test_token = f"vd_pub_v1.{payload_b64}.{sig_b64}"

    # Read actual JS and substitute ONLY the public key for this isolated Playwright route
    js_src = PUB_JS.read_text(encoding="utf-8")
    prod_pub_marker = 'var LICENSE_PUB_PUBLIC_KEY_B64URL = "'
    start_idx = js_src.index(prod_pub_marker) + len(prod_pub_marker)
    end_idx = js_src.index('";', start_idx)
    patched_js = js_src[:start_idx] + test_pub_b64 + js_src[end_idx:]

    handler = functools.partial(_QuietHTTPHandler, directory=str(SITE_DIR))
    server = _ThreadingTCPServer(("127.0.0.1", 0), handler)
    port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1280, "height": 800})
            page = context.new_page()
            page_errors: list[str] = []
            page.on("pageerror", lambda e: page_errors.append(str(e)))

            page.route(
                "**/assets/pub-browser-engine.js",
                lambda route: route.fulfill(
                    status=200,
                    content_type="application/javascript; charset=utf-8",
                    body=patched_js,
                ),
            )

            page.goto(f"http://127.0.0.1:{port}/tools/publisher-rescue/", wait_until="networkidle")

            # Verify #31 alignment beside pricing (3 browser text-recovery PDFs per batch, $29 Studio vs $49 Rescue, seats/orgs)
            pricing_text = page.locator("#publisher-pricing").inner_text()
            assert "3 browser text-recovery PDFs per batch" in pricing_text
            assert "VergeDocs Studio Solo" in pricing_text and "$29" in pricing_text
            assert "Publisher Rescue Solo" in pricing_text and "$49" in pricing_text
            assert "Up to 5 seats" in pricing_text and "Unlimited (25+) seats" in pricing_text

            # Unlock with valid ephemeral Ed25519 key
            page.locator("[data-pub-license-details]").evaluate("el => el.open = true")
            page.locator("[data-pub-license-input]").fill(test_token)
            page.locator("[data-pub-license-apply]").click()
            page.wait_for_function(
                "() => document.querySelector('[data-pub-license-badge-text]').textContent.includes('Civic Archive QA')",
                timeout=5000,
            )

            # Select All 3 (ZIP) and configure small maxVolumeBytes to force multi-volume split on the 5-file sample archive
            page.locator('[data-pub-format="all"]').click()
            page.evaluate(
                """() => {
                    window.VergeDocsPubEngine.exportOptions.maxVolumeBytes = 12000;
                    window.__downloads = [];
                    window.__blockNextVolume = false;
                    window.__vdPubDownloadHook = (filename, content, mimeType) => {
                        if (window.__blockNextVolume) {
                            window.__blockNextVolume = false;
                            return { ok: false, error: "Browser blocked automatic multi-file download" };
                        }
                        const len = content && content.length ? content.length : 0;
                        window.__downloads.push({ filename, len, mimeType });
                        return { ok: true };
                    };
                }"""
            )

            # Trigger export -> Volume 1 downloads & releases immediately; Volumes 2..N stay queued (recoverable UI)
            page.locator("[data-pub-convert-btn]").click()
            queue_el = page.locator("[data-pub-volume-queue]")
            queue_el.wait_for(state="visible", timeout=5000)

            vol_rows = queue_el.locator(".vd-pub-vol-row")
            total_vols = vol_rows.count()
            assert total_vols >= 3, f"Expected >= 3 split volumes, got {total_vols}"
            assert vol_rows.nth(0).get_attribute("data-pub-vol-status") == "downloaded"
            assert vol_rows.nth(1).get_attribute("data-pub-vol-status") == "pending"
            assert f"Download Volume 2 of {total_vols}" in queue_el.inner_text()

            # Simulate browser blocking Volume 2 -> queue surfaces Retry Volume 2 of N with zero lost state
            page.evaluate("() => { window.__blockNextVolume = true; }")
            queue_el.locator('[data-pub-vol-download="1"]').click()
            assert vol_rows.nth(1).get_attribute("data-pub-vol-status") == "blocked"
            assert f"Retry Volume 2 of {total_vols}" in queue_el.inner_text()

            # Retry Volume 2 -> succeeds cleanly
            queue_el.locator('[data-pub-vol-download="1"]').click()
            assert vol_rows.nth(1).get_attribute("data-pub-vol-status") == "downloaded"

            # Verify File System Access API folder streaming writes remaining volumes one at a time
            page.evaluate(
                """() => {
                    window.__fsWritten = [];
                    window.showDirectoryPicker = async () => ({
                        getFileHandle: async (name) => ({
                            createWritable: async () => ({
                                write: async (data) => {
                                    window.__fsWritten.push({ name, len: data.length });
                                },
                                close: async () => {}
                            })
                        })
                    });
                }"""
            )
            # Re-render queue button visibility by clicking Volume 3 or calling stream button after picker is present
            # Trigger a fresh export with showDirectoryPicker already available to test the Stream Remaining to Folder button!
            page.locator("[data-pub-convert-btn]").click()
            stream_btn = queue_el.locator("[data-pub-vol-stream-dir]")
            stream_btn.wait_for(state="visible", timeout=5000)
            stream_btn.click()
            page.wait_for_function(
                f"() => window.__fsWritten.length === {total_vols - 1}",
                timeout=5000,
            )

            fs_written = page.evaluate("() => window.__fsWritten")
            assert len(fs_written) == total_vols - 1
            assert all(w["len"] > 100 for w in fs_written)
            assert not page_errors, f"Unexpected page errors: {page_errors}"

            context.close()
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
