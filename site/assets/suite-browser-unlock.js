/* VergeDocs Suite — Browser-Native WebCrypto Ed25519 Unlock & Multi-File Batch ZIP Exporter
 * 100% client-side in-browser RAM processing — zero uploads, zero external network requests.
 * Works natively on macOS, Linux, and Windows browsers with zero .exe download required.
 *
 * Offline Ed25519 token format (exact parity with billing-server/license_issuer.py & suite/license_gate.py):
 *   vd_suite_v1.<base64url_canonical_json_payload>.<base64url_ed25519_sig>
 *
 * © 2026 VergeDocs — https://vergedocs.com
 */
(function () {
  "use strict";

  /* Unified production Ed25519 verification public key (raw 32 bytes, base64url).
   * Exact parity with billing-server/license_issuer.py and suite/license_gate.py.
   */
  var LICENSE_SUITE_PUBLIC_KEY_B64URL = "J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM";
  var LICENSE_SUITE_STORAGE_KEY = "vergedocs_suite_license_v1";
  var LICENSE_SUITE_PREFIX = "vd_suite_v1";
  var LICENSE_SUITE_PRODUCT_ID = "suite";
  var LICENSE_SUITE_VALID_TIERS = { solo: 1, team: 1 };
  var LICENSE_CLOCK_SKEW_MS = 300 * 1000;
  var FREE_BATCH_FILE_LIMIT = 5;

  var SAMPLE_BATCH_IDS = ["xer", "vsdx", "ods", "rtf", "eml", "pub", "xps"];

  /* -------------------------------------------------------------------------
   * 1. Encoding, Escaping & Formatting Helpers
   * ------------------------------------------------------------------------- */
  function encodeUtf8Bytes(str) {
    var s = String(str == null ? "" : str);
    if (typeof TextEncoder !== "undefined") {
      return new TextEncoder().encode(s);
    }
    var out = [];
    for (var i = 0; i < s.length; i++) {
      var c = s.charCodeAt(i);
      if (c < 0x80) {
        out.push(c);
      } else if (c < 0x800) {
        out.push(0xC0 | (c >> 6), 0x80 | (c & 0x3F));
      } else {
        out.push(0xE0 | (c >> 12), 0x80 | ((c >> 6) & 0x3F), 0x80 | (c & 0x3F));
      }
    }
    return new Uint8Array(out);
  }

  function decodeUtf8Strict(bytes) {
    if (typeof TextDecoder !== "undefined") {
      return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
    }
    var s = "";
    for (var i = 0; i < bytes.length; i++) {
      s += String.fromCharCode(bytes[i]);
    }
    return decodeURIComponent(escape(s));
  }

  function decodeUtf8Lossy(bytes) {
    if (!bytes || !bytes.length) return "";
    if (typeof TextDecoder !== "undefined") {
      return new TextDecoder("utf-8", { fatal: false }).decode(bytes);
    }
    var s = "";
    for (var i = 0; i < bytes.length; i++) {
      s += String.fromCharCode(bytes[i]);
    }
    return s;
  }

  function escHtml(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatBytes(n) {
    var num = Number(n) || 0;
    if (num < 1024) return num + " B";
    if (num < 1048576) return (num / 1024).toFixed(1) + " KB";
    return (num / 1048576).toFixed(2) + " MB";
  }

  function formatMs(ms) {
    var n = Number(ms) || 0;
    return n < 1 ? n.toFixed(2) + " ms" : n.toFixed(1) + " ms";
  }

  function b64urlToBytes(segment) {
    if (typeof segment !== "string" || !segment || !/^[A-Za-z0-9_-]+$/.test(segment)) {
      throw new Error("Invalid base64url segment.");
    }
    var b64 = segment.replace(/-/g, "+").replace(/_/g, "/");
    var pad = (4 - (b64.length % 4)) % 4;
    if (pad) b64 += new Array(pad + 1).join("=");
    var bin = atob(b64);
    var out = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) {
      out[i] = bin.charCodeAt(i) & 0xFF;
    }
    return out;
  }

  function parseStrictIsoMs(rawVal) {
    if (typeof rawVal !== "string" || !rawVal.trim()) return NaN;
    var s = rawVal.trim();
    if (!/^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?$/.test(s)) {
      return NaN;
    }
    return Date.parse(s);
  }

  /* -------------------------------------------------------------------------
   * 2. Browser-Native WebCrypto Ed25519 Offline License Verifier (vd_suite_v1)
   * ------------------------------------------------------------------------- */
  function verifySuiteLicenseOffline(token) {
    return Promise.resolve().then(function () {
      if (typeof token !== "string" || !token.trim()) {
        return {
          valid: false,
          code: "license_missing",
          message: "Paste a vd_suite_v1 license key to unlock unlimited batch export."
        };
      }

      var trimmed = token.trim();
      var parts = trimmed.split(".");
      if (parts.length !== 3 || parts[0] !== LICENSE_SUITE_PREFIX) {
        return {
          valid: false,
          code: "license_malformed",
          message: "Invalid license key format. Expected vd_suite_v1.<payload>.<signature>."
        };
      }

      var prefix = parts[0];
      var payloadB64 = parts[1];
      var sigB64 = parts[2];

      if (typeof crypto === "undefined" || !crypto.subtle || typeof crypto.subtle.importKey !== "function") {
        return {
          valid: false,
          code: "webcrypto_unavailable",
          message: "Browser WebCrypto API requires HTTPS or localhost. Open on https://vergedocs.com to unlock offline."
        };
      }

      var pubKeyBytes;
      var sigBytes;
      var payloadBytes;
      try {
        pubKeyBytes = b64urlToBytes(LICENSE_SUITE_PUBLIC_KEY_B64URL);
        sigBytes = b64urlToBytes(sigB64);
        payloadBytes = b64urlToBytes(payloadB64);
      } catch (_) {
        return {
          valid: false,
          code: "license_malformed",
          message: "License key contains invalid base64url characters."
        };
      }

      if (pubKeyBytes.length !== 32 || sigBytes.length !== 64) {
        return {
          valid: false,
          code: "license_malformed",
          message: "Invalid Ed25519 key or signature length."
        };
      }

      var signingInput = encodeUtf8Bytes(prefix + "." + payloadB64);

      return crypto.subtle.importKey("raw", pubKeyBytes, { name: "Ed25519" }, false, ["verify"])
        .then(function (cryptoKey) {
          return crypto.subtle.verify("Ed25519", cryptoKey, sigBytes, signingInput);
        })
        .then(function (sigOk) {
          if (!sigOk) {
            return {
              valid: false,
              code: "license_invalid_signature",
              message: "Offline Ed25519 signature verification failed — key is tampered or invalid."
            };
          }

          var payload;
          try {
            payload = JSON.parse(decodeUtf8Strict(payloadBytes));
          } catch (_) {
            return {
              valid: false,
              code: "license_malformed",
              message: "License payload JSON could not be decoded."
            };
          }

          if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
            return {
              valid: false,
              code: "license_malformed",
              message: "License payload must be a JSON object."
            };
          }

          var product = String(payload.product || "").trim();
          if (product !== LICENSE_SUITE_PRODUCT_ID) {
            return {
              valid: false,
              code: "license_wrong_product",
              message: "License key is scoped to '" + (product || "unknown") + "', expected 'suite'."
            };
          }

          var tier = String(payload.tier || "").trim().toLowerCase();
          if (!LICENSE_SUITE_VALID_TIERS[tier]) {
            return {
              valid: false,
              code: "license_invalid_tier",
              message: "Unsupported VergeDocs Suite tier '" + (tier || "missing") + "'."
            };
          }

          var holder = String(payload.holder || payload.org || "").trim();
          if (!holder) {
            return {
              valid: false,
              code: "license_malformed",
              message: "License payload is missing organization / holder name."
            };
          }

          var rawSeats = payload.seats !== undefined ? payload.seats : (tier === "team" ? 5 : 1);
          if (typeof rawSeats !== "number" || !isFinite(rawSeats) || Math.floor(rawSeats) !== rawSeats || rawSeats < 1) {
            return {
              valid: false,
              code: "license_malformed",
              message: "License seat count must be a positive integer."
            };
          }

          var nowMs = Date.now();
          var issuedMs = parseStrictIsoMs(payload.issued_at);
          if (isNaN(issuedMs)) {
            return {
              valid: false,
              code: "license_malformed",
              message: "License payload has missing or invalid issued_at timestamp."
            };
          }
          if (issuedMs > nowMs + LICENSE_CLOCK_SKEW_MS) {
            return {
              valid: false,
              code: "license_not_yet_valid",
              message: "License issued_at timestamp is in the future."
            };
          }

          var expiresAt = null;
          if (payload.expires_at !== null && payload.expires_at !== undefined && String(payload.expires_at).trim() !== "") {
            var expMs = parseStrictIsoMs(payload.expires_at);
            if (isNaN(expMs)) {
              return {
                valid: false,
                code: "license_malformed",
                message: "License payload has invalid expires_at timestamp."
              };
            }
            if (expMs < nowMs - LICENSE_CLOCK_SKEW_MS) {
              return {
                valid: false,
                code: "license_expired",
                message: "License expired on " + String(payload.expires_at) + "."
              };
            }
            expiresAt = String(payload.expires_at);
          }

          return {
            valid: true,
            code: "ok",
            token: trimmed,
            product: product,
            tier: tier,
            tierLabel: tier === "team" ? "5-Seat Team" : "Solo",
            holder: holder,
            org: String(payload.org || holder).trim(),
            email: String(payload.email || "").trim(),
            seats: rawSeats,
            licenseId: String(payload.license_id || "").trim(),
            issuedAt: String(payload.issued_at),
            expiresAt: expiresAt
          };
        })
        .catch(function (err) {
          var name = err && err.name ? err.name : "";
          if (name === "NotSupportedError") {
            return {
              valid: false,
              code: "ed25519_unsupported",
              message: "This browser does not support WebCrypto Ed25519. Use Chrome 113+, Edge 113+, Firefox 129+, or Safari 17+."
            };
          }
          return {
            valid: false,
            code: "license_verify_error",
            message: "Offline Ed25519 signature verification failed."
          };
        });
    });
  }

  function loadSavedSuiteToken() {
    try {
      return window.localStorage ? (window.localStorage.getItem(LICENSE_SUITE_STORAGE_KEY) || "") : "";
    } catch (_) {
      return "";
    }
  }

  function saveSuiteToken(token) {
    try {
      if (window.localStorage) window.localStorage.setItem(LICENSE_SUITE_STORAGE_KEY, token);
    } catch (_) {}
  }

  function clearSavedSuiteToken() {
    try {
      if (window.localStorage) window.localStorage.removeItem(LICENSE_SUITE_STORAGE_KEY);
    } catch (_) {}
  }

  /* -------------------------------------------------------------------------
   * 3. Zero-Dependency Pure-JS PKZIP 2.0 Builder (STORE + IEEE 802.3 CRC-32)
   * ------------------------------------------------------------------------- */
  var CRC32_TABLE = null;

  function getCrc32Table() {
    if (CRC32_TABLE) return CRC32_TABLE;
    var tbl = new Uint32Array(256);
    for (var n = 0; n < 256; n++) {
      var c = n;
      for (var k = 0; k < 8; k++) {
        c = (c & 1) ? (0xEDB88320 ^ (c >>> 1)) : (c >>> 1);
      }
      tbl[n] = c >>> 0;
    }
    CRC32_TABLE = tbl;
    return tbl;
  }

  function crc32Bytes(u8) {
    var tbl = getCrc32Table();
    var crc = 0xFFFFFFFF;
    for (var i = 0; i < u8.length; i++) {
      crc = tbl[(crc ^ u8[i]) & 0xFF] ^ (crc >>> 8);
    }
    return (crc ^ 0xFFFFFFFF) >>> 0;
  }

  function getDosDateTime(dt) {
    var d = dt || new Date();
    var year = Math.max(1980, d.getFullYear());
    var dosTime = ((d.getHours() & 0x1F) << 11) | ((d.getMinutes() & 0x3F) << 5) | ((d.getSeconds() >> 1) & 0x1F);
    var dosDate = (((year - 1980) & 0x7F) << 9) | (((d.getMonth() + 1) & 0x0F) << 5) | (d.getDate() & 0x1F);
    return { time: dosTime & 0xFFFF, date: dosDate & 0xFFFF };
  }

  function buildZipStore(entries) {
    var nowDos = getDosDateTime(new Date());
    var prepared = [];
    var localTotal = 0;
    var cdTotal = 0;

    for (var i = 0; i < entries.length; i++) {
      var nameBytes = encodeUtf8Bytes(entries[i].name);
      var dataBytes = entries[i].data instanceof Uint8Array
        ? entries[i].data
        : encodeUtf8Bytes(String(entries[i].data == null ? "" : entries[i].data));
      var crc = crc32Bytes(dataBytes);
      prepared.push({
        nameBytes: nameBytes,
        dataBytes: dataBytes,
        crc: crc,
        localOffset: localTotal
      });
      localTotal += 30 + nameBytes.length + dataBytes.length;
      cdTotal += 46 + nameBytes.length;
    }

    var totalSize = localTotal + cdTotal + 22;
    var out = new Uint8Array(totalSize);
    var view = new DataView(out.buffer);
    var pos = 0;

    for (var j = 0; j < prepared.length; j++) {
      var e = prepared[j];
      view.setUint32(pos, 0x04034B50, true);
      view.setUint16(pos + 4, 20, true);
      view.setUint16(pos + 6, 0x0800, true);
      view.setUint16(pos + 8, 0, true);
      view.setUint16(pos + 10, nowDos.time, true);
      view.setUint16(pos + 12, nowDos.date, true);
      view.setUint32(pos + 14, e.crc, true);
      view.setUint32(pos + 18, e.dataBytes.length, true);
      view.setUint32(pos + 22, e.dataBytes.length, true);
      view.setUint16(pos + 26, e.nameBytes.length, true);
      view.setUint16(pos + 28, 0, true);
      out.set(e.nameBytes, pos + 30);
      out.set(e.dataBytes, pos + 30 + e.nameBytes.length);
      pos += 30 + e.nameBytes.length + e.dataBytes.length;
    }

    var cdOffset = pos;
    for (var m = 0; m < prepared.length; m++) {
      var c = prepared[m];
      view.setUint32(pos, 0x02014B50, true);
      view.setUint16(pos + 4, 20, true);
      view.setUint16(pos + 6, 20, true);
      view.setUint16(pos + 8, 0x0800, true);
      view.setUint16(pos + 10, 0, true);
      view.setUint16(pos + 12, nowDos.time, true);
      view.setUint16(pos + 14, nowDos.date, true);
      view.setUint32(pos + 16, c.crc, true);
      view.setUint32(pos + 20, c.dataBytes.length, true);
      view.setUint32(pos + 24, c.dataBytes.length, true);
      view.setUint16(pos + 28, c.nameBytes.length, true);
      view.setUint16(pos + 30, 0, true);
      view.setUint16(pos + 32, 0, true);
      view.setUint16(pos + 34, 0, true);
      view.setUint16(pos + 36, 0, true);
      view.setUint32(pos + 38, 0, true);
      view.setUint32(pos + 42, c.localOffset, true);
      out.set(c.nameBytes, pos + 46);
      pos += 46 + c.nameBytes.length;
    }

    view.setUint32(pos, 0x06054B50, true);
    view.setUint16(pos + 4, 0, true);
    view.setUint16(pos + 6, 0, true);
    view.setUint16(pos + 8, prepared.length, true);
    view.setUint16(pos + 10, prepared.length, true);
    view.setUint32(pos + 12, cdTotal, true);
    view.setUint32(pos + 16, cdOffset, true);
    view.setUint16(pos + 20, 0, true);

    return out;
  }

  function triggerBlobDownload(filename, bytes, mimeType) {
    var blob = new Blob([bytes], { type: mimeType || "application/zip" });
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(function () { URL.revokeObjectURL(url); }, 1500);
  }

  /* -------------------------------------------------------------------------
   * 4. Offline Deterministic Batch Extractor (Engine Reuse + Clean Fallbacks)
   * ------------------------------------------------------------------------- */
  function detectExt(filename) {
    var m = /\.([^.]+)$/.exec(String(filename || "").toLowerCase());
    return m ? m[1] : "";
  }

  function sanitizeArchiveStem(filename, usedStems) {
    var base = String(filename || "document").replace(/^.*[\\/]/, "");
    var stem = base.replace(/\.[^.]+$/, "") || "document";
    stem = stem.replace(/[^A-Za-z0-9._-]+/g, "_").replace(/^_+|_+$/g, "") || "document";
    var candidate = stem;
    var counter = 2;
    while (usedStems[candidate.toLowerCase()]) {
      candidate = stem + "_" + counter;
      counter += 1;
    }
    usedStems[candidate.toLowerCase()] = 1;
    return candidate;
  }

  function fallbackChunkText(markdown, filename, maxTokens) {
    var limit = Math.max(64, maxTokens || 512);
    var paragraphs = String(markdown || "").split(/\n{2,}/).filter(function (p) { return p.trim().length > 0; });
    if (!paragraphs.length) {
      return [{ chunk_index: 0, source: filename, estimated_tokens: 0, text: "" }];
    }
    var chunks = [];
    var buf = [];
    var words = 0;
    for (var i = 0; i < paragraphs.length; i++) {
      var p = paragraphs[i].trim();
      var w = p.split(/\s+/).length;
      if (buf.length && words + w > limit) {
        chunks.push({
          chunk_index: chunks.length,
          source: filename,
          estimated_tokens: Math.round(words * 1.3),
          text: buf.join("\n\n")
        });
        buf = [p];
        words = w;
      } else {
        buf.push(p);
        words += w;
      }
    }
    if (buf.length) {
      chunks.push({
        chunk_index: chunks.length,
        source: filename,
        estimated_tokens: Math.round(words * 1.3),
        text: buf.join("\n\n")
      });
    }
    return chunks;
  }

  function stripRtfBasic(raw) {
    return raw
      .replace(/\\par[d]?/g, "\n")
      .replace(/\\tab/g, "\t")
      .replace(/\\'[0-9a-fA-F]{2}/g, " ")
      .replace(/\\[a-zA-Z]+-?\d* ?/g, "")
      .replace(/[{}]/g, "")
      .replace(/\n{3,}/g, "\n\n")
      .trim();
  }

  function extractPrintableRuns(bytes) {
    var runs = [];
    var cur = [];
    for (var i = 0; i < bytes.length; i++) {
      var b = bytes[i];
      if ((b >= 0x20 && b <= 0x7E) || b === 0x09) {
        cur.push(String.fromCharCode(b));
      } else {
        if (cur.length >= 6) runs.push(cur.join("").trim());
        cur = [];
      }
    }
    if (cur.length >= 6) runs.push(cur.join("").trim());
    return runs.slice(0, 80);
  }

  function fallbackParseBytes(bytes, filename, forcedExt) {
    var t0 = performance.now();
    var ext = (forcedExt || detectExt(filename) || "txt").toLowerCase();
    var text = "";
    var formatLabel = "Document (." + ext + ")";
    var isOle2 = bytes.length >= 8 &&
      bytes[0] === 0xD0 && bytes[1] === 0xCF && bytes[2] === 0x11 && bytes[3] === 0xE0;
    var isZip = bytes.length >= 4 &&
      bytes[0] === 0x50 && bytes[1] === 0x4B && bytes[2] === 0x03 && bytes[3] === 0x04;

    if (ext === "rtf") {
      formatLabel = "Rich Text Format (.rtf)";
      text = stripRtfBasic(decodeUtf8Lossy(bytes));
    } else if (ext === "xer") {
      formatLabel = "Primavera P6 (.xer)";
      var lines = decodeUtf8Lossy(bytes).split(/\r?\n/);
      var tables = [];
      lines.forEach(function (ln) {
        if (ln.indexOf("%T\t") === 0) tables.push(ln.slice(3).trim());
      });
      text = "Tables detected: " + (tables.join(", ") || "None") + "\n\n" + lines.slice(0, 40).join("\n");
    } else if (ext === "eml") {
      formatLabel = "Email Message (.eml)";
      text = decodeUtf8Lossy(bytes).trim();
    } else if (isOle2 || ext === "msg" || ext === "pub" || ext === "mpp" || ext === "wpd" || ext === "mdb") {
      formatLabel = "Binary / OLE2 (." + ext + ")";
      var runs = extractPrintableRuns(bytes);
      text = runs.length ? runs.join("\n") : "OLE2 compound binary container (" + bytes.length + " bytes).";
    } else if (isZip || ext === "vsdx" || ext === "ods" || ext === "xps") {
      formatLabel = "XML Package (." + ext + ")";
      var xmlRuns = extractPrintableRuns(bytes);
      text = xmlRuns.length ? xmlRuns.join("\n") : "ZIP/XML package (" + bytes.length + " bytes).";
    } else {
      formatLabel = ext === "fire" || ext === "1099" ? "IRS FIRE 1099 (." + ext + ")" : "Plain Text (." + ext + ")";
      text = decodeUtf8Lossy(bytes).trim();
    }

    var markdown = "# " + filename + "\n\n" +
      "- **Format:** " + formatLabel + "\n" +
      "- **Size:** " + formatBytes(bytes.length) + "\n\n" +
      (text || "(No extractable text content)");
    var chunks = fallbackChunkText(markdown, filename, 512);
    var elapsed = performance.now() - t0;

    return Promise.resolve({
      filename: filename,
      format: ext,
      formatLabel: formatLabel,
      byteLength: bytes.length,
      parseMs: elapsed,
      metadata: {
        filename: filename,
        format: ext,
        format_label: formatLabel,
        bytes: bytes.length,
        zero_upload: true
      },
      markdown: markdown,
      chunks: chunks,
      json: {
        schema: "vergedocs.rag.v1",
        source_file: filename,
        format: ext,
        format_label: formatLabel,
        chunk_count: chunks.length,
        chunks: chunks
      }
    });
  }

  function parseSingleBatchFile(bytes, filename, forcedExt) {
    var engine = window.VergeDocsEngine;
    if (engine && typeof engine.parseBytes === "function") {
      return Promise.resolve()
        .then(function () {
          return engine.parseBytes(bytes, filename, forcedExt || null);
        })
        .then(function (baseRes) {
          if (typeof engine.applyRedactionAndChunking === "function") {
            return engine.applyRedactionAndChunking(baseRes, "off", 512, 64);
          }
          return baseRes;
        })
        .catch(function () {
          return fallbackParseBytes(bytes, filename, forcedExt);
        });
    }
    return fallbackParseBytes(bytes, filename, forcedExt);
  }

  function getMixedSampleSpecs() {
    var engine = window.VergeDocsEngine;
    var samples = engine && engine.SAMPLES ? engine.SAMPLES : null;

    var fallbackSamples = [
      {
        id: "xer",
        filename: "substation_west_2026.xer",
        bytes: encodeUtf8Bytes("ERMHDR\t20.12\t2026-04-01\n%T\tPROJECT\n%F\tproj_id\tproj_short_name\n%R\t4102\tSUB-WEST-26\n")
      },
      {
        id: "vsdx",
        filename: "payment_clearing_arch.vsdx",
        bytes: encodeUtf8Bytes("<VisioDocument><Page Name='ClearingFlow'><Shape Name='Gateway'/></Page></VisioDocument>")
      },
      {
        id: "ods",
        filename: "q4_field_budget.ods",
        bytes: encodeUtf8Bytes("<spreadsheet><table name='Budget'><row><cell>Line Item</cell><cell>Amount</cell></row></table></spreadsheet>")
      },
      {
        id: "rtf",
        filename: "master_services_brief.rtf",
        bytes: encodeUtf8Bytes("{\\rtf1\\ansi Master Services Agreement Brief\\par Section 1: Zero-Upload Data Handling.\\par}")
      },
      {
        id: "eml",
        filename: "discovery_thread_042.eml",
        bytes: encodeUtf8Bytes("From: legal@meridian.example\nTo: counsel@northstar.example\nSubject: Q4 eDiscovery Export\n\nAll files verified offline.\n")
      },
      {
        id: "pub",
        filename: "q3_newsletter_archive.pub",
        bytes: encodeUtf8Bytes("VergeDocs Publisher Archive Sample — Quarterly Operations Bulletin")
      },
      {
        id: "xps",
        filename: "compliance_certificate.xps",
        bytes: encodeUtf8Bytes("<FixedPage><Glyphs UnicodeString='VERGEDOCS ZERO-EGRESS COMPLIANCE CERTIFICATE'/></FixedPage>")
      }
    ];

    if (!samples) return fallbackSamples;

    return SAMPLE_BATCH_IDS.map(function (id, idx) {
      var spec = samples[id];
      if (!spec || typeof spec.getData !== "function") {
        return fallbackSamples[idx];
      }
      var raw = spec.getData();
      var bytes = typeof raw === "string" ? encodeUtf8Bytes(raw) : raw;
      return {
        id: id,
        filename: spec.filename,
        forcedExt: id === "fire" ? "fire" : id,
        bytes: bytes
      };
    });
  }

  /* -------------------------------------------------------------------------
   * 5. Batch ZIP Archive Construction
   * ------------------------------------------------------------------------- */
  function buildBatchZipArchive(items, licenseState) {
    var isLicensed = !!(licenseState && licenseState.valid);
    var exportLimit = isLicensed ? items.length : Math.min(FREE_BATCH_FILE_LIMIT, items.length);
    var exportable = items.slice(0, exportLimit);
    var locked = items.slice(exportLimit);

    var entries = [];
    var usedStems = {};
    var manifestFiles = [];

    for (var i = 0; i < exportable.length; i++) {
      var item = exportable[i];
      var stem = sanitizeArchiveStem(item.filename, usedStems);
      var mdPath = "markdown/" + stem + ".md";
      var chunksPath = "chunks/" + stem + ".chunks.json";

      var mdText = String(item.markdown || "");
      var chunksPayload = item.json && typeof item.json === "object"
        ? item.json
        : {
            schema: "vergedocs.rag.v1",
            source_file: item.filename,
            format: item.format,
            format_label: item.formatLabel,
            metadata: item.metadata || {},
            chunk_count: (item.chunks || []).length,
            chunks: item.chunks || []
          };

      entries.push({ name: mdPath, data: encodeUtf8Bytes(mdText) });
      entries.push({ name: chunksPath, data: encodeUtf8Bytes(JSON.stringify(chunksPayload, null, 2)) });

      manifestFiles.push({
        index: i + 1,
        filename: item.filename,
        format: item.format,
        format_label: item.formatLabel,
        bytes: item.byteLength,
        parse_ms: Number((item.parseMs || 0).toFixed(2)),
        chunk_count: Array.isArray(item.chunks) ? item.chunks.length : 0,
        markdown_path: mdPath,
        chunks_path: chunksPath,
        status: "exported"
      });
    }

    var skippedFiles = locked.map(function (item, idx) {
      return {
        index: exportable.length + idx + 1,
        filename: item.filename,
        format: item.format,
        format_label: item.formatLabel,
        bytes: item.byteLength,
        status: "locked_free_trial_cap"
      };
    });

    var manifest = {
      generator: "VergeDocs Suite Browser Batch Exporter",
      schema: "vergedocs.suite.batch.v1",
      generated_at: new Date().toISOString(),
      zero_upload: true,
      offline_verified: true,
      license_mode: isLicensed ? "licensed" : "trial",
      license_tier: isLicensed ? licenseState.tier : "trial",
      license_holder: isLicensed ? licenseState.holder : "Free Browser Trial",
      license_seats: isLicensed ? licenseState.seats : 1,
      free_batch_limit: FREE_BATCH_FILE_LIMIT,
      total_queued_files: items.length,
      exported_files_count: exportable.length,
      locked_files_count: locked.length,
      files: manifestFiles,
      locked_files: skippedFiles
    };

    entries.push({
      name: "batch-manifest.json",
      data: encodeUtf8Bytes(JSON.stringify(manifest, null, 2))
    });

    return {
      zipBytes: buildZipStore(entries),
      manifest: manifest,
      exportedCount: exportable.length,
      lockedCount: locked.length
    };
  }

  /* -------------------------------------------------------------------------
   * 6. Interactive Batch Workbench UI Controller
   * ------------------------------------------------------------------------- */
  function initSuiteBatchWorkbench() {
    var root = document.querySelector("[data-suite-batch-root]");
    if (!root) return;

    var dropzone = root.querySelector("[data-sb-dropzone]");
    var fileInput = root.querySelector("[data-sb-file-input]");
    var sampleBtn = root.querySelector("[data-sb-load-sample]");
    var exportBtn = root.querySelector("[data-sb-export-zip]");
    var clearBtn = root.querySelector("[data-sb-clear]");

    var summaryBadge = root.querySelector("[data-sb-summary]");
    var tableWrap = root.querySelector("[data-sb-table-wrap]");
    var tbody = root.querySelector("[data-sb-tbody]");
    var emptyState = root.querySelector("[data-sb-empty]");
    var capNote = root.querySelector("[data-sb-cap-note]");
    var statusLive = root.querySelector("[data-sb-status]");

    var licBanner = root.querySelector("[data-sb-license-banner]");
    var licBadgeText = root.querySelector("[data-sb-license-badge-text]");
    var licClearBtn = root.querySelector("[data-sb-license-clear]");
    var licDetails = root.querySelector("[data-sb-license-details]");
    var licInput = root.querySelector("[data-sb-license-input]");
    var licApplyBtn = root.querySelector("[data-sb-license-apply]");
    var licMsg = root.querySelector("[data-sb-license-msg]");
    var pricingLink = root.querySelector("[data-sb-pricing-link]");

    var state = {
      items: [],
      license: null,
      busy: false
    };

    function setLicenseMessage(text, kind) {
      if (!licMsg) return;
      licMsg.textContent = text;
      licMsg.className = "vd-sb-lic-msg" + (kind ? " vd-sb-lic-msg--" + kind : "");
    }

    function renderLicenseUi() {
      var lic = state.license;
      var unlocked = !!(lic && lic.valid);

      if (licBanner) {
        licBanner.setAttribute("data-license-state", unlocked ? "licensed" : "trial");
        licBanner.classList.toggle("is-unlocked", unlocked);
      }
      if (licBadgeText) {
        if (unlocked) {
          licBadgeText.textContent =
            "Unlocked Offline (" + lic.tierLabel + " · " + lic.seats + (lic.seats === 1 ? " seat" : " seats") +
            ") — Licensed to " + lic.holder + " · Unlimited browser batch ZIP export active (0 network calls)";
        } else {
          licBadgeText.textContent =
            "Free Browser Trial (up to " + FREE_BATCH_FILE_LIMIT + " files per batch ZIP) — Paste a vd_suite_v1 key to unlock unlimited Mac, Linux & Windows browser batch export";
        }
      }
      if (licClearBtn) {
        licClearBtn.hidden = !unlocked;
      }
      if (pricingLink) {
        pricingLink.hidden = unlocked;
      }
    }

    function renderBatchTable() {
      var items = state.items;
      var unlocked = !!(state.license && state.license.valid);
      var total = items.length;
      var exportableCount = unlocked ? total : Math.min(FREE_BATCH_FILE_LIMIT, total);
      var lockedCount = Math.max(0, total - exportableCount);

      if (summaryBadge) {
        if (!total) {
          summaryBadge.textContent = "0 files queued · 0 B uploaded";
        } else {
          var totalMs = items.reduce(function (acc, it) { return acc + (it.parseMs || 0); }, 0);
          summaryBadge.textContent = total + (total === 1 ? " file" : " files") +
            " parsed in " + formatMs(totalMs) + " · 0 B uploaded";
        }
      }

      if (emptyState) emptyState.hidden = total > 0;
      if (tableWrap) tableWrap.hidden = total === 0;

      if (tbody) {
        if (!total) {
          tbody.innerHTML = "";
        } else {
          tbody.innerHTML = items.map(function (it, idx) {
            var isLocked = !unlocked && idx >= FREE_BATCH_FILE_LIMIT;
            var statusBadge = isLocked
              ? '<span class="vd-sb-pill vd-sb-pill--locked" data-sb-row-status="locked">Locked (Free cap: ' + FREE_BATCH_FILE_LIMIT + ")</span>"
              : '<span class="vd-sb-pill vd-sb-pill--ready" data-sb-row-status="ready">' + (unlocked ? "Unlocked" : "Ready") + "</span>";
            var chunkCount = Array.isArray(it.chunks) ? it.chunks.length : 0;
            return (
              '<tr class="' + (isLocked ? "vd-sb-row-locked" : "") + '" data-sb-row="' + idx + '">' +
                "<td>" + (idx + 1) + "</td>" +
                '<td><code class="vd-sb-fname">' + escHtml(it.filename) + "</code></td>" +
                "<td>" + escHtml(it.formatLabel) + "</td>" +
                "<td>" + escHtml(formatBytes(it.byteLength)) + "</td>" +
                "<td>" + chunkCount + "</td>" +
                "<td>" + statusBadge + "</td>" +
              "</tr>"
            );
          }).join("");
        }
      }

      if (capNote) {
        if (lockedCount > 0) {
          capNote.hidden = false;
          capNote.innerHTML =
            "<strong>" + lockedCount + (lockedCount === 1 ? " file is" : " files are") +
            " locked in Free Trial mode.</strong> Free batch export includes the first " +
            FREE_BATCH_FILE_LIMIT + " files (" + exportableCount + " of " + total +
            "). Unlock all " + total + " files with a <code>vd_suite_v1</code> key below or get one at " +
            '<a href="/pricing/#suite" class="vd-sb-inline-link">$29 Solo / $79 Team one-time &rarr;</a>';
        } else if (total > 0 && unlocked) {
          capNote.hidden = false;
          capNote.innerHTML =
            "<strong>All " + total + " of " + total + " files unlocked.</strong> Ready to export Markdown, RAG Chunks JSON, and <code>batch-manifest.json</code> into one local PKZIP 2.0 archive.";
        } else {
          capNote.hidden = true;
          capNote.textContent = "";
        }
      }

      if (exportBtn) {
        exportBtn.disabled = total === 0 || state.busy;
        if (!total) {
          exportBtn.textContent = "Export Batch ZIP";
        } else if (lockedCount > 0) {
          exportBtn.textContent = "Export Batch ZIP (" + exportableCount + " of " + total + " Files)";
        } else {
          exportBtn.textContent = "Export Batch ZIP (All " + total + " Files)";
        }
      }

      if (clearBtn) {
        clearBtn.disabled = total === 0 || state.busy;
      }
    }

    function announce(msg) {
      if (statusLive) statusLive.textContent = msg;
    }

    function readFileAsUint8Array(file) {
      return new Promise(function (resolve, reject) {
        var reader = new FileReader();
        reader.onload = function () {
          resolve(new Uint8Array(reader.result || new ArrayBuffer(0)));
        };
        reader.onerror = function () {
          reject(new Error("Could not read local file: " + file.name));
        };
        reader.readAsArrayBuffer(file);
      });
    }

    function enqueueLocalFiles(fileList) {
      if (!fileList || !fileList.length) return;
      state.busy = true;
      renderBatchTable();

      var files = Array.prototype.slice.call(fileList);
      var chain = Promise.resolve();
      var parsedBatch = [];

      files.forEach(function (file) {
        chain = chain.then(function () {
          return readFileAsUint8Array(file).then(function (bytes) {
            return parseSingleBatchFile(bytes, file.name, null).then(function (res) {
              parsedBatch.push(res);
            });
          });
        });
      });

      chain.then(function () {
        state.items = state.items.concat(parsedBatch);
        state.busy = false;
        renderBatchTable();
        announce("Added " + parsedBatch.length + " files to offline batch queue.");
      }).catch(function (err) {
        state.busy = false;
        renderBatchTable();
        announce("Error reading files: " + (err && err.message ? err.message : String(err)));
      });
    }

    function loadMixedSampleBatch() {
      state.busy = true;
      renderBatchTable();

      var specs = getMixedSampleSpecs();
      var parsedBatch = [];
      var chain = Promise.resolve();

      specs.forEach(function (spec) {
        chain = chain.then(function () {
          return parseSingleBatchFile(spec.bytes, spec.filename, spec.forcedExt || spec.id).then(function (res) {
            parsedBatch.push(res);
          });
        });
      });

      return chain.then(function () {
        state.items = parsedBatch;
        state.busy = false;
        renderBatchTable();
        announce("Loaded 7-file mixed sample batch offline in browser RAM.");
      }).catch(function (err) {
        state.busy = false;
        renderBatchTable();
        announce("Sample batch error: " + (err && err.message ? err.message : String(err)));
      });
    }

    function handleExportZip() {
      if (!state.items.length || state.busy) return;
      var result = buildBatchZipArchive(state.items, state.license);
      var modeTag = state.license && state.license.valid ? "suite-unlocked" : "trial-5";
      var zipFilename = "vergedocs-batch-" + result.exportedCount + "files-" + modeTag + ".zip";
      triggerBlobDownload(zipFilename, result.zipBytes, "application/zip");
      announce(
        "Exported " + result.exportedCount + " files to " + zipFilename +
        (result.lockedCount > 0 ? " (" + result.lockedCount + " locked in Free Trial)." : " (all files unlocked).")
      );
    }

    function applyLicenseToken(rawToken, persist) {
      return verifySuiteLicenseOffline(rawToken).then(function (res) {
        if (!res.valid) {
          state.license = null;
          setLicenseMessage(res.message, "fail");
          renderLicenseUi();
          renderBatchTable();
          return res;
        }
        state.license = res;
        if (persist) saveSuiteToken(res.token);
        setLicenseMessage(
          "Verified offline via WebCrypto Ed25519 — " + res.tierLabel + " license for " + res.holder +
          " (" + res.seats + (res.seats === 1 ? " seat" : " seats") + "). Unlimited batch ZIP export unlocked.",
          "pass"
        );
        renderLicenseUi();
        renderBatchTable();
        return res;
      });
    }

    /* Wire UI Events */
    if (sampleBtn) {
      sampleBtn.addEventListener("click", function () {
        loadMixedSampleBatch();
      });
    }

    if (fileInput) {
      fileInput.addEventListener("change", function () {
        if (fileInput.files && fileInput.files.length) {
          enqueueLocalFiles(fileInput.files);
          fileInput.value = "";
        }
      });
    }

    if (dropzone) {
      ["dragenter", "dragover"].forEach(function (evt) {
        dropzone.addEventListener(evt, function (e) {
          e.preventDefault();
          e.stopPropagation();
          dropzone.classList.add("is-dragover");
        });
      });
      ["dragleave", "drop"].forEach(function (evt) {
        dropzone.addEventListener(evt, function (e) {
          e.preventDefault();
          e.stopPropagation();
          dropzone.classList.remove("is-dragover");
        });
      });
      dropzone.addEventListener("drop", function (e) {
        var files = e.dataTransfer && e.dataTransfer.files;
        if (files && files.length) enqueueLocalFiles(files);
      });
    }

    if (exportBtn) {
      exportBtn.addEventListener("click", handleExportZip);
    }

    if (clearBtn) {
      clearBtn.addEventListener("click", function () {
        state.items = [];
        renderBatchTable();
        announce("Cleared offline batch queue.");
      });
    }

    if (licApplyBtn) {
      licApplyBtn.addEventListener("click", function () {
        var val = licInput ? licInput.value : "";
        applyLicenseToken(val, true);
      });
    }

    if (licInput) {
      licInput.addEventListener("keydown", function (e) {
        if (e.key === "Enter") {
          e.preventDefault();
          applyLicenseToken(licInput.value, true);
        }
      });
    }

    if (licClearBtn) {
      licClearBtn.addEventListener("click", function () {
        clearSavedSuiteToken();
        state.license = null;
        if (licInput) licInput.value = "";
        setLicenseMessage(
          "License key removed from local browser storage. Returned to Free Trial mode (5-file batch cap).",
          ""
        );
        renderLicenseUi();
        renderBatchTable();
      });
    }

    /* Initial Render & Auto-Restore Saved License from localStorage */
    renderLicenseUi();
    renderBatchTable();

    var savedToken = loadSavedSuiteToken();
    if (savedToken) {
      verifySuiteLicenseOffline(savedToken).then(function (res) {
        if (res.valid) {
          state.license = res;
          if (licInput) licInput.value = res.token;
          setLicenseMessage(
            "Restored offline license for " + res.holder + " (" + res.tierLabel + "). Unlimited batch ZIP export active.",
            "pass"
          );
          renderLicenseUi();
          renderBatchTable();
        } else {
          clearSavedSuiteToken();
        }
      });
    }

    /* Expose clean read-only helper namespace */
    window.VergeDocsSuiteUnlock = {
      PUBLIC_KEY_B64URL: LICENSE_SUITE_PUBLIC_KEY_B64URL,
      STORAGE_KEY: LICENSE_SUITE_STORAGE_KEY,
      FREE_BATCH_FILE_LIMIT: FREE_BATCH_FILE_LIMIT,
      verifySuiteLicenseOffline: verifySuiteLicenseOffline,
      buildZipStore: buildZipStore
    };
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initSuiteBatchWorkbench);
  } else {
    initSuiteBatchWorkbench();
  }
})();
