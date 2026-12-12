/* VergeDocs Publisher Rescue — Browser-Native Offline OLE2 .pub Folder Auditor,
 * Text-Reconstruction PDF 1.4 / DOCX / PPTX / PKZIP 2.0 Exporters,
 * and Native WebCrypto Ed25519 Offline License Unlock (vd_pub_v1).
 *
 * Scope honesty: Browser mode recovers full folder inventory, OLE2 metadata,
 * story text in document order, font hints, and embedded image counts
 * (text-reconstruction PDF/DOCX/PPTX). Fixed-page visual archival layout
 * rendering runs in the offline Windows Desktop App (LibreOffice/libmspub engine).
 *
 * 100% client-side browser RAM processing — zero uploads, zero external CDNs, zero telemetry.
 * WebCrypto Ed25519 unlock requires Chrome 137+, Edge 137+, Firefox 129+, or Safari 17+ (HTTPS).
 *
 * © 2026 VergeDocs — https://vergedocs.com/tools/publisher-rescue/
 */
(function () {
  "use strict";

  /* Unified production Ed25519 public verification key (raw 32 bytes, base64url).
   * Exact parity with billing-server/license_issuer.py & tools/publisher-rescue/license_gate.py.
   */
  var LICENSE_PUB_PUBLIC_KEY_B64URL = "J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM";
  var LICENSE_PUB_STORAGE_KEY = "vergedocs_pub_license_v1";
  var LICENSE_PUB_PREFIX = "vd_pub_v1";
  var LICENSE_PUB_PRODUCT_ID = "publisher-rescue";
  var LICENSE_PUB_VALID_TIERS = {
    solo: "Solo",
    team: "Team",
    agency: "Agency"
  };
  var LICENSE_CLOCK_SKEW_MS = 300 * 1000;
  var TRIAL_MAX_PDF_FILES = 3;
  var DESKTOP_INSTALLER_URL = "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-PublisherRescue-1.0.0-win64.exe";

  /* Bounded browser concurrency, RAM safety ceilings, and classic PKZIP 2.0 limits */
  var FILE_READ_CONCURRENCY = 4;
  var BROWSER_MAX_FILES = 2000;
  var BROWSER_MAX_TOTAL_BYTES = 512 * 1024 * 1024;          /* 512 MB cumulative browser input ceiling */
  var ZIP_CLASSIC_MAX_ENTRIES = 65535;
  var ZIP_CLASSIC_MAX_BYTES = 0xFFFFFFFF;
  var ZIP_VOLUME_SAFE_MAX_ENTRIES = 15000;
  var ZIP_VOLUME_SAFE_MAX_BYTES = 64 * 1024 * 1024;         /* 64 MB active RAM cap per split volume */
  var BROWSER_MAX_TOTAL_OUTPUT_BYTES = 512 * 1024 * 1024;   /* 512 MB total streamed output memory budget */

  var OLE2_MAGIC = [0xD0, 0xCF, 0x11, 0xE0, 0xA1, 0xB1, 0x1A, 0xE1];
  var OLE2_FREESECT = 0xFFFFFFFF;
  var OLE2_ENDOFCHAIN = 0xFFFFFFFE;
  var OLE2_FATSECT = 0xFFFFFFFD;
  var OLE2_DIFSECT = 0xFFFFFFFC;
  var OLE2_NOSTREAM = 0xFFFFFFFF;
  var OLE2_MAX_STREAM_BYTES = 64 * 1024 * 1024;
  var MAX_EXTRACTED_PARAGRAPHS = 2500;

  /* Publisher / Office noise filter (parity with tools/publisher-rescue/converter.py) */
  var PUBLISHER_NOISE_EXACT = {
    "root entry": 1,
    "quill": 1,
    "quillsub": 1,
    "contents": 1,
    "compobj": 1,
    "summaryinformation": 1,
    "documentsummaryinformation": 1,
    "escher": 1,
    "escherstm": 1,
    "escherdelaystm": 1,
    "msodrawing": 1,
    "objects": 1,
    "envelope": 1,
    "internal": 1,
    "publisher": 1,
    "mspublisher": 1,
    "microsoft publisher": 1,
    "pub.document": 1,
    "publisher.document": 1,
    "winspool": 1,
    "microsoft print to pdf": 1,
    "microsoft xps document writer": 1,
    "hp universal printing": 1,
    "times new roman": 1,
    "arial": 1,
    "arial narrow": 1,
    "arial black": 1,
    "calibri": 1,
    "calibri light": 1,
    "cambria": 1,
    "cambria math": 1,
    "segoe ui": 1,
    "tahoma": 1,
    "verdana": 1,
    "georgia": 1,
    "comic sans ms": 1,
    "courier new": 1,
    "trebuchet ms": 1,
    "symbol": 1,
    "wingdings": 1,
    "wingdings 2": 1,
    "wingdings 3": 1,
    "webdings": 1,
    "garamond": 1,
    "century gothic": 1,
    "book antiqua": 1,
    "palatino linotype": 1,
    "lucida sans": 1,
    "lucida console": 1,
    "impact": 1,
    "franklin gothic medium": 1,
    "constantia": 1,
    "consolas": 1,
    "corbel": 1,
    "candara": 1
  };

  var PUBLISHER_NOISE_PATTERNS = [
    /^(?:ne\d{2}|lpt\d|com\d|file):$/i,
    /^(?:escher|msodrawing|quill)[a-z0-9_]*$/i,
    /^\\\\[^\\]+\\[^\\]+$/,
    /^(?:pcl\s*6|postscript|winspool)\b/i
  ];

  var KNOWN_PUBLISHER_FONTS = [
    "Calibri", "Cambria", "Georgia", "Garamond", "Century Gothic",
    "Book Antiqua", "Franklin Gothic", "Trebuchet MS", "Comic Sans MS",
    "Times New Roman", "Courier New", "Segoe UI", "Verdana", "Tahoma",
    "Consolas", "Impact", "Palatino Linotype", "Arial", "Wingdings",
    "Brush Script MT", "Papyrus", "Rockwell"
  ];

  var SPECIALTY_FONTS = {
    "Calibri": 1, "Cambria": 1, "Garamond": 1, "Century Gothic": 1,
    "Book Antiqua": 1, "Franklin Gothic": 1, "Trebuchet MS": 1,
    "Comic Sans MS": 1, "Wingdings": 1, "Brush Script MT": 1,
    "Papyrus": 1, "Rockwell": 1, "Palatino Linotype": 1
  };

  /* =========================================================================
   * 1. Low-Level Byte, Text, XML, CSV & CRC-32 Utilities
   * ========================================================================= */
  var textEncoderUtf8 = typeof TextEncoder !== "undefined" ? new TextEncoder() : null;
  var textDecoderUtf8Fatal = typeof TextDecoder !== "undefined" ? new TextDecoder("utf-8", { fatal: true }) : null;

  function encodeUtf8(str) {
    var s = String(str == null ? "" : str);
    if (textEncoderUtf8) return textEncoderUtf8.encode(s);
    var out = [];
    for (var i = 0; i < s.length; i++) {
      var c = s.charCodeAt(i);
      if (c < 0x80) out.push(c);
      else if (c < 0x800) out.push(0xC0 | (c >> 6), 0x80 | (c & 0x3F));
      else out.push(0xE0 | (c >> 12), 0x80 | ((c >> 6) & 0x3F), 0x80 | (c & 0x3F));
    }
    return new Uint8Array(out);
  }

  function decodeUtf8Strict(bytes) {
    if (textDecoderUtf8Fatal) return textDecoderUtf8Fatal.decode(bytes);
    var s = "";
    for (var i = 0; i < bytes.length; i++) s += String.fromCharCode(bytes[i]);
    return decodeURIComponent(escape(s));
  }

  function encodeAsciiBytes(str) {
    var s = String(str == null ? "" : str);
    var out = new Uint8Array(s.length);
    for (var i = 0; i < s.length; i++) {
      out[i] = s.charCodeAt(i) & 0xFF;
    }
    return out;
  }

  function encodeUtf16LeBytes(str) {
    var s = String(str == null ? "" : str);
    var out = new Uint8Array(s.length * 2);
    for (var i = 0; i < s.length; i++) {
      var code = s.charCodeAt(i);
      out[i * 2] = code & 0xFF;
      out[i * 2 + 1] = (code >>> 8) & 0xFF;
    }
    return out;
  }

  function concatByteArrays(arrays) {
    var total = 0;
    for (var i = 0; i < arrays.length; i++) total += arrays[i].length;
    var out = new Uint8Array(total);
    var pos = 0;
    for (var j = 0; j < arrays.length; j++) {
      out.set(arrays[j], pos);
      pos += arrays[j].length;
    }
    return out;
  }

  function readU16(bytes, off) {
    return bytes[off] | (bytes[off + 1] << 8);
  }

  function readU32(bytes, off) {
    return (bytes[off] | (bytes[off + 1] << 8) | (bytes[off + 2] << 16) | (bytes[off + 3] << 24)) >>> 0;
  }

  function writeU16(buf, off, val) {
    buf[off] = val & 0xFF;
    buf[off + 1] = (val >>> 8) & 0xFF;
  }

  function writeU32(buf, off, val) {
    buf[off] = val & 0xFF;
    buf[off + 1] = (val >>> 8) & 0xFF;
    buf[off + 2] = (val >>> 16) & 0xFF;
    buf[off + 3] = (val >>> 24) & 0xFF;
  }

  function escHtml(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function stripXmlIllegalChars(str) {
    if (!str) return "";
    var s = String(str).replace(/[\x00-\x08\x0B\x0C\x0E-\x1F\x7F\uFFFE\uFFFF]/g, "");
    var out = "";
    for (var i = 0; i < s.length; i++) {
      var code = s.charCodeAt(i);
      if (code >= 0xD800 && code <= 0xDBFF) {
        var next = i + 1 < s.length ? s.charCodeAt(i + 1) : 0;
        if (next >= 0xDC00 && next <= 0xDFFF) {
          out += s.charAt(i) + s.charAt(i + 1);
          i++;
        }
      } else if (code >= 0xDC00 && code <= 0xDFFF) {
        continue;
      } else {
        out += s.charAt(i);
      }
    }
    return out;
  }

  function escXml(str) {
    return stripXmlIllegalChars(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&apos;");
  }

  function normalizeSmartPunctuation(str) {
    return stripXmlIllegalChars(str)
      .replace(/[\u2018\u2019\u201A\u201B]/g, "'")
      .replace(/[\u201C\u201D\u201E\u201F]/g, '"')
      .replace(/[\u2013\u2212]/g, "-")
      .replace(/[\u2014\u2015]/g, "--")
      .replace(/[\u2022\u2023\u25E6\u25AA]/g, "*")
      .replace(/\u2026/g, "...")
      .replace(/\u00A0/g, " ")
      .replace(/\u2122/g, "(TM)")
      .replace(/\u20AC/g, "EUR");
  }

  function formatBytes(n) {
    var v = Number(n) || 0;
    if (v < 1024) return v + " B";
    if (v < 1048576) return (v / 1024).toFixed(1) + " KB";
    return (v / 1048576).toFixed(2) + " MB";
  }

  function sanitizeCsvCell(v) {
    var s = String(v == null ? "" : v);
    if (!s) return "";
    if (/^-?\d+(?:\.\d+)?$/.test(s)) return s;
    var first = s.charAt(0);
    if (first === "=" || first === "+" || first === "-" || first === "@" || first === "\t" || first === "\r") {
      return "'" + s;
    }
    var trimmed = s.replace(/^[ \t\r\n]+/, "");
    if (trimmed && /^[=+\-@]/.test(trimmed) && !/^-?\d+(?:\.\d+)?$/.test(trimmed)) {
      return "'" + s;
    }
    return s;
  }

  function csvCell(v) {
    var s = sanitizeCsvCell(v);
    if (/[",\r\n]/.test(s)) return '"' + s.replace(/"/g, '""') + '"';
    return s;
  }

  function sanitizeRelPath(rawPath) {
    var parts = String(rawPath || "document.pub")
      .replace(/\\/g, "/")
      .split("/")
      .filter(function (seg) {
        return seg && seg !== "." && seg !== "..";
      })
      .map(function (seg) {
        return seg.replace(/[\x00-\x1F<>:"|?*]/g, "_").trim();
      })
      .filter(Boolean);
    return parts.length ? parts.join("/") : "document.pub";
  }

  function replaceExt(relPath, newExt) {
    var clean = sanitizeRelPath(relPath);
    if (/\.pub$/i.test(clean)) return clean.slice(0, -4) + "." + newExt;
    return clean + "." + newExt;
  }

  function stemFromFilename(name) {
    var base = String(name || "document").split("/").pop() || "document";
    return base.replace(/\.pub$/i, "").replace(/[_-]+/g, " ").trim() || base;
  }

  function safeDownloadFilename(stem, ext) {
    var clean = String(stem || "vergedocs_pub")
      .replace(/\.pub$/i, "")
      .replace(/[^A-Za-z0-9._-]+/g, "_")
      .replace(/^_+|_+$/g, "");
    return (clean || "vergedocs_pub") + "." + ext;
  }

  function triggerLocalDownload(filename, content, mimeType) {
    if (typeof window !== "undefined" && typeof window.__vdPubDownloadHook === "function") {
      try {
        var hookRes = window.__vdPubDownloadHook(filename, content, mimeType);
        content = null;
        if (hookRes === false) {
          return { ok: false, filename: filename, error: "Browser blocked or cancelled automatic download." };
        }
        if (hookRes && typeof hookRes === "object" && hookRes.ok === false) {
          return { ok: false, filename: filename, error: hookRes.error || "Browser blocked automatic download." };
        }
        return { ok: true, filename: filename };
      } catch (hookErr) {
        content = null;
        return { ok: false, filename: filename, error: (hookErr && hookErr.message) ? hookErr.message : "Browser download error." };
      }
    }
    var blob = null;
    var url = "";
    try {
      blob = new Blob([content], { type: mimeType || "application/octet-stream" });
      content = null;
      url = URL.createObjectURL(blob);
      blob = null;
      var a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      var revokeTarget = url;
      setTimeout(function () {
        try { URL.revokeObjectURL(revokeTarget); } catch (_) {}
      }, 1000);
      return { ok: true, filename: filename };
    } catch (err) {
      blob = null;
      content = null;
      if (url) {
        try { URL.revokeObjectURL(url); } catch (_) {}
      }
      return {
        ok: false,
        filename: filename,
        error: (err && err.message) ? err.message : "Browser refused automatic download."
      };
    }
  }

  var CRC32_TABLE = (function () {
    var table = new Uint32Array(256);
    for (var n = 0; n < 256; n++) {
      var c = n;
      for (var k = 0; k < 8; k++) {
        c = (c & 1) ? (0xEDB88320 ^ (c >>> 1)) : (c >>> 1);
      }
      table[n] = c >>> 0;
    }
    return table;
  })();

  function crc32(bytes) {
    var c = 0xFFFFFFFF;
    for (var i = 0; i < bytes.length; i++) {
      c = CRC32_TABLE[(c ^ bytes[i]) & 0xFF] ^ (c >>> 8);
    }
    return (c ^ 0xFFFFFFFF) >>> 0;
  }

  /* =========================================================================
   * 2. Pure-JS PKZIP 2.0 Archive Builder (STORE + IEEE CRC-32 + UTF-8)
   *    Enforces classic 65,535-entry / 4 GB limits + auto-splits large batches.
   * ========================================================================= */
  function buildPkzip(entries) {
    if (!Array.isArray(entries)) {
      throw new Error("PKZIP entries must be an array.");
    }
    if (entries.length > ZIP_CLASSIC_MAX_ENTRIES) {
      throw new Error(
        "Classic PKZIP 2.0 supports at most " + ZIP_CLASSIC_MAX_ENTRIES +
        " entries (" + entries.length + " requested). Use split ZIP volumes or the offline Windows Desktop CLI."
      );
    }

    var now = new Date();
    var dosTime = ((now.getHours() & 0x1F) << 11) | ((now.getMinutes() & 0x3F) << 5) | ((now.getSeconds() >> 1) & 0x1F);
    var dosDate = ((Math.max(1980, now.getFullYear()) - 1980) << 9) | (((now.getMonth() + 1) & 0x0F) << 5) | (now.getDate() & 0x1F);

    var localParts = [];
    var centralParts = [];
    var offset = 0;
    var usedNames = {};
    var count = 0;

    for (var i = 0; i < entries.length; i++) {
      var entry = entries[i];
      var rawName = sanitizeRelPath(entry.name || ("file_" + (i + 1)));
      var uniqueName = rawName;
      if (usedNames[uniqueName.toLowerCase()]) {
        var dotIdx = rawName.lastIndexOf(".");
        var base = dotIdx > 0 ? rawName.slice(0, dotIdx) : rawName;
        var ext = dotIdx > 0 ? rawName.slice(dotIdx) : "";
        var suffix = 2;
        while (usedNames[(base + "_" + suffix + ext).toLowerCase()]) suffix++;
        uniqueName = base + "_" + suffix + ext;
      }
      usedNames[uniqueName.toLowerCase()] = 1;

      var nameBytes = encodeUtf8(uniqueName);
      var dataBytes = entry.data instanceof Uint8Array ? entry.data : encodeUtf8(String(entry.data || ""));
      var checksum = crc32(dataBytes);
      var size = dataBytes.length;

      if (offset + 30 + nameBytes.length + size > ZIP_CLASSIC_MAX_BYTES) {
        throw new Error("Classic PKZIP 2.0 4 GB offset limit exceeded. Split archive into volumes or use the offline Windows Desktop CLI.");
      }

      var localHdr = new Uint8Array(30 + nameBytes.length);
      writeU32(localHdr, 0, 0x04034B50);
      writeU16(localHdr, 4, 20);
      writeU16(localHdr, 6, 0x0800); /* UTF-8 filename flag */
      writeU16(localHdr, 8, 0);      /* STORE */
      writeU16(localHdr, 10, dosTime);
      writeU16(localHdr, 12, dosDate);
      writeU32(localHdr, 14, checksum);
      writeU32(localHdr, 18, size);
      writeU32(localHdr, 22, size);
      writeU16(localHdr, 26, nameBytes.length);
      writeU16(localHdr, 28, 0);
      localHdr.set(nameBytes, 30);

      localParts.push(localHdr, dataBytes);

      var cdHdr = new Uint8Array(46 + nameBytes.length);
      writeU32(cdHdr, 0, 0x02014B50);
      writeU16(cdHdr, 4, 20);
      writeU16(cdHdr, 6, 20);
      writeU16(cdHdr, 8, 0x0800);
      writeU16(cdHdr, 10, 0);
      writeU16(cdHdr, 12, dosTime);
      writeU16(cdHdr, 14, dosDate);
      writeU32(cdHdr, 16, checksum);
      writeU32(cdHdr, 20, size);
      writeU32(cdHdr, 24, size);
      writeU16(cdHdr, 28, nameBytes.length);
      writeU16(cdHdr, 30, 0);
      writeU16(cdHdr, 32, 0);
      writeU16(cdHdr, 34, 0);
      writeU16(cdHdr, 36, 0);
      writeU32(cdHdr, 38, 0);
      writeU32(cdHdr, 42, offset);
      cdHdr.set(nameBytes, 46);

      centralParts.push(cdHdr);
      offset += localHdr.length + size;
      count++;
    }

    var centralSize = 0;
    for (var c = 0; c < centralParts.length; c++) centralSize += centralParts[c].length;

    if (offset + centralSize + 22 > ZIP_CLASSIC_MAX_BYTES) {
      throw new Error("Classic PKZIP 2.0 4 GB archive size limit exceeded.");
    }

    var eocd = new Uint8Array(22);
    writeU32(eocd, 0, 0x06054B50);
    writeU16(eocd, 4, 0);
    writeU16(eocd, 6, 0);
    writeU16(eocd, 8, count);
    writeU16(eocd, 10, count);
    writeU32(eocd, 12, centralSize);
    writeU32(eocd, 16, offset);
    writeU16(eocd, 20, 0);

    return concatByteArrays(localParts.concat(centralParts, [eocd]));
  }

  function estimateZipEntryOverhead(rawName, payloadByteLength) {
    var nameBytes = encodeUtf8(sanitizeRelPath(rawName || "file"));
    return 30 + 46 + (nameBytes.length * 2) + (Number(payloadByteLength) || 0);
  }

  function materializeZipEntryData(entry) {
    if (!entry) return new Uint8Array(0);
    if (typeof entry.render === "function") {
      var rendered = entry.render();
      return rendered instanceof Uint8Array ? rendered : encodeUtf8(String(rendered || ""));
    }
    if (entry.data instanceof Uint8Array) return entry.data;
    return encodeUtf8(String(entry.data || ""));
  }

  function normalizeVolumeOptions(opts) {
    var cfg = opts || {};
    var rawMaxVol = cfg.maxVolumeBytes != null ? cfg.maxVolumeBytes : cfg.maxBytes;
    var maxEntries = Math.max(1, Math.min(ZIP_CLASSIC_MAX_ENTRIES, Number(cfg.maxEntries) || ZIP_VOLUME_SAFE_MAX_ENTRIES));
    var maxVolumeBytes = Math.max(512, Math.min(ZIP_CLASSIC_MAX_BYTES - 65536, Number(rawMaxVol) || ZIP_VOLUME_SAFE_MAX_BYTES));
    var rawMaxTotal = cfg.maxTotalOutputBytes != null ? cfg.maxTotalOutputBytes : BROWSER_MAX_TOTAL_OUTPUT_BYTES;
    var maxTotalOutputBytes = Math.max(maxVolumeBytes, Number(rawMaxTotal) || BROWSER_MAX_TOTAL_OUTPUT_BYTES);
    return {
      maxEntries: maxEntries,
      maxVolumeBytes: maxVolumeBytes,
      maxTotalOutputBytes: maxTotalOutputBytes
    };
  }

  function createEntryPuller(entrySource) {
    if (typeof entrySource === "function") {
      var fnIdx = 0;
      return function () {
        var item = entrySource(fnIdx++);
        return item == null ? null : item;
      };
    }
    if (entrySource && typeof entrySource.next === "function") {
      return function () {
        var step = entrySource.next();
        return (step && !step.done) ? step.value : null;
      };
    }
    if (Array.isArray(entrySource)) {
      var arrIdx = 0;
      return function () {
        if (arrIdx >= entrySource.length) return null;
        return entrySource[arrIdx++];
      };
    }
    throw new Error("PKZIP volume entry source must be an array, function, or iterator.");
  }

  /* Incremental pull-based generator: renders entries lazily into ONE active volume at a time
   * and enforces explicit maxVolumeBytes + maxTotalOutputBytes RAM budgets.
   */
  function createPkzipVolumeIterator(entrySource, opts) {
    var limits = normalizeVolumeOptions(opts);
    var pullEntry = createEntryPuller(entrySource);
    var pendingEntry = null; /* at most 1 overflow entry carried to the next volume */
    var exhausted = false;
    var emittedAny = false;
    var volumeIndex = 0;
    var totalOutputBytes = 0;
    var totalEntries = 0;

    function buildSingleVolumeObject(activeEntries) {
      volumeIndex++;
      var entryNames = activeEntries.map(function (e) { return e.name; });
      var entryCount = activeEntries.length;
      var zipBytes = buildPkzip(activeEntries);
      /* Release raw per-entry buffers immediately after assembling this single volume */
      activeEntries.length = 0;
      totalOutputBytes += zipBytes.length;
      totalEntries += entryCount;
      emittedAny = true;

      var vol = {
        volumeIndex: volumeIndex,
        entryCount: entryCount,
        byteLength: zipBytes.length,
        entryNames: entryNames,
        bytes: zipBytes,
        released: false,
        release: function () {
          this.bytes = null;
          this.released = true;
        }
      };
      return vol;
    }

    var iterator = {
      limits: limits,
      getStats: function () {
        return {
          totalVolumes: volumeIndex,
          totalEntries: totalEntries,
          totalBytes: totalOutputBytes,
          maxVolumeBytes: limits.maxVolumeBytes,
          maxEntries: limits.maxEntries,
          maxTotalOutputBytes: limits.maxTotalOutputBytes
        };
      },
      next: function () {
        if (exhausted && !pendingEntry) {
          return { done: true, value: undefined };
        }

        var activeEntries = [];
        var activeBytes = 22;

        if (pendingEntry) {
          var carried = pendingEntry;
          pendingEntry = null;
          if (totalOutputBytes + 22 + carried.overhead > limits.maxTotalOutputBytes) {
            carried.data = null;
            exhausted = true;
            var carryErr = new Error(
              "Browser output memory budget exceeded (" + formatBytes(limits.maxTotalOutputBytes) +
              " ceiling). Already-completed volumes remain downloadable; use the Offline Windows Desktop CLI for larger exports."
            );
            carryErr.code = "OUTPUT_MEMORY_BUDGET_EXCEEDED";
            throw carryErr;
          }
          activeEntries.push({ name: carried.name, data: carried.data });
          activeBytes += carried.overhead;
        }

        while (!exhausted) {
          var rawDesc = pullEntry();
          if (rawDesc == null) {
            exhausted = true;
            break;
          }
          var entryName = rawDesc.name || ("file_" + (totalEntries + activeEntries.length + 1));
          var dataBytes = materializeZipEntryData(rawDesc);
          var entryOverhead = estimateZipEntryOverhead(entryName, dataBytes.length);

          if (totalOutputBytes + activeBytes + entryOverhead > limits.maxTotalOutputBytes) {
            if (activeEntries.length > 0) {
              /* Flush already-bounded active volume before reporting budget limit on the next step */
              pendingEntry = { name: entryName, data: dataBytes, overhead: entryOverhead };
              return { done: false, value: buildSingleVolumeObject(activeEntries) };
            }
            dataBytes = null;
            exhausted = true;
            var budgetErr = new Error(
              "Browser output memory budget exceeded (" + formatBytes(limits.maxTotalOutputBytes) +
              " ceiling). Already-completed volumes remain downloadable; use the Offline Windows Desktop CLI for larger exports."
            );
            budgetErr.code = "OUTPUT_MEMORY_BUDGET_EXCEEDED";
            throw budgetErr;
          }

          if (activeEntries.length > 0 && (activeEntries.length >= limits.maxEntries || activeBytes + entryOverhead > limits.maxVolumeBytes)) {
            pendingEntry = { name: entryName, data: dataBytes, overhead: entryOverhead };
            return { done: false, value: buildSingleVolumeObject(activeEntries) };
          }

          activeEntries.push({ name: entryName, data: dataBytes });
          activeBytes += entryOverhead;
        }

        if (activeEntries.length > 0 || !emittedAny) {
          return { done: false, value: buildSingleVolumeObject(activeEntries) };
        }
        return { done: true, value: undefined };
      }
    };

    if (typeof Symbol !== "undefined" && Symbol.iterator) {
      iterator[Symbol.iterator] = function () { return iterator; };
    }
    return iterator;
  }

  /* Async one-volume-at-a-time streaming pipeline: builds 1 volume, awaits onVolume(vol),
   * immediately calls vol.release() to drop its Uint8Array before starting the next volume.
   * Returns metadata-only manifests (zero retained volume buffers).
   */
  function streamPkzipVolumes(entrySource, onVolume, opts) {
    if (typeof onVolume !== "function") {
      return Promise.reject(new Error("streamPkzipVolumes requires an onVolume(volume) callback."));
    }
    var iterator = createPkzipVolumeIterator(entrySource, opts);
    var manifests = [];
    var peakVolumeBytes = 0;

    function pump() {
      var step;
      try {
        step = iterator.next();
      } catch (err) {
        if (err && err.code === "OUTPUT_MEMORY_BUDGET_EXCEEDED") {
          var partialStats = iterator.getStats();
          return Promise.resolve({
            completed: false,
            budgetExceeded: true,
            error: err.message,
            totalVolumes: partialStats.totalVolumes,
            totalEntries: partialStats.totalEntries,
            totalBytes: partialStats.totalBytes,
            peakVolumeBytes: peakVolumeBytes,
            maxVolumeBytes: partialStats.maxVolumeBytes,
            maxTotalOutputBytes: partialStats.maxTotalOutputBytes,
            volumes: manifests
          });
        }
        return Promise.reject(err);
      }

      if (step.done) {
        var doneStats = iterator.getStats();
        return Promise.resolve({
          completed: true,
          budgetExceeded: false,
          error: "",
          totalVolumes: doneStats.totalVolumes,
          totalEntries: doneStats.totalEntries,
          totalBytes: doneStats.totalBytes,
          peakVolumeBytes: peakVolumeBytes,
          maxVolumeBytes: doneStats.maxVolumeBytes,
          maxTotalOutputBytes: doneStats.maxTotalOutputBytes,
          volumes: manifests
        });
      }

      var vol = step.value;
      if (vol.byteLength > peakVolumeBytes) peakVolumeBytes = vol.byteLength;
      manifests.push({
        volumeIndex: vol.volumeIndex,
        entryCount: vol.entryCount,
        byteLength: vol.byteLength,
        entryNames: vol.entryNames
      });

      return Promise.resolve()
        .then(function () { return onVolume(vol); })
        .then(function (cbRes) {
          vol.release();
          vol = null;
          if (cbRes === false) {
            var stopStats = iterator.getStats();
            return {
              completed: false,
              aborted: true,
              budgetExceeded: false,
              error: "Volume streaming paused by caller.",
              totalVolumes: stopStats.totalVolumes,
              totalEntries: stopStats.totalEntries,
              totalBytes: stopStats.totalBytes,
              peakVolumeBytes: peakVolumeBytes,
              maxVolumeBytes: stopStats.maxVolumeBytes,
              maxTotalOutputBytes: stopStats.maxTotalOutputBytes,
              volumes: manifests
            };
          }
          return pump();
        }, function (cbErr) {
          vol.release();
          vol = null;
          throw cbErr;
        });
    }

    return pump();
  }

  /* Non-retaining multi-volume planner & streaming facade:
   * NEVER builds or retains multiple ZIP volume Uint8Array buffers in RAM simultaneously.
   * - With callback (onVolume or opts.onVolume): streams 1 volume at a time, releases each immediately,
   *   and returns metadata-only manifests.
   * - Without callback: plans lazy volume slices using entry metadata/sizes ONLY (0 ZIP buffers held).
   *   Each planned volume exposes buildBytes() to assemble & discard ONE volume on demand.
   */
  function buildPkzipVolumes(entries, optsOrCallback, maybeOpts) {
    var onVolume = null;
    var cfg = {};
    if (typeof optsOrCallback === "function") {
      onVolume = optsOrCallback;
      cfg = maybeOpts || {};
    } else {
      cfg = optsOrCallback || {};
      if (typeof cfg.onVolume === "function") onVolume = cfg.onVolume;
    }

    if (onVolume) {
      return streamPkzipVolumes(entries, onVolume, cfg);
    }

    if (!Array.isArray(entries)) {
      return createPkzipVolumeIterator(entries, cfg);
    }

    var limits = normalizeVolumeOptions(cfg);
    var slices = [];
    var curIndices = [];
    var curBytes = 22;
    var estimatedTotalBytes = 0;
    var budgetExceeded = false;
    var skippedEntryCount = 0;

    for (var i = 0; i < entries.length; i++) {
      var entry = entries[i];
      var name = entry && entry.name ? entry.name : ("file_" + (i + 1));
      var estDataBytes;
      if (entry && entry.data instanceof Uint8Array) {
        estDataBytes = entry.data.length;
      } else if (entry && typeof entry.estimatedBytes === "number" && entry.estimatedBytes >= 0) {
        estDataBytes = entry.estimatedBytes;
      } else if (entry && typeof entry.data === "string") {
        estDataBytes = encodeUtf8(entry.data).length;
      } else {
        estDataBytes = 4096;
      }
      var overhead = estimateZipEntryOverhead(name, estDataBytes);

      if (estimatedTotalBytes + curBytes + overhead > limits.maxTotalOutputBytes) {
        budgetExceeded = true;
        skippedEntryCount = entries.length - i;
        break;
      }

      if (curIndices.length > 0 && (curIndices.length >= limits.maxEntries || curBytes + overhead > limits.maxVolumeBytes)) {
        slices.push({ indices: curIndices, estimatedBytes: curBytes });
        estimatedTotalBytes += curBytes;
        curIndices = [];
        curBytes = 22;
      }
      curIndices.push(i);
      curBytes += overhead;
    }

    if (curIndices.length > 0 || (slices.length === 0 && !budgetExceeded)) {
      slices.push({ indices: curIndices, estimatedBytes: curBytes });
      estimatedTotalBytes += curBytes;
    }

    var totalVolumes = slices.length;
    var plannedVolumes = slices.map(function (sl, idx) {
      var sliceIndices = sl.indices;
      var entryNames = sliceIndices.map(function (ei) {
        return (entries[ei] && entries[ei].name) ? entries[ei].name : ("file_" + (ei + 1));
      });
      return {
        volumeIndex: idx + 1,
        totalVolumes: totalVolumes,
        entryCount: sliceIndices.length,
        estimatedBytes: sl.estimatedBytes,
        entryNames: entryNames,
        /* Build ONLY this single volume on demand; caller releases Uint8Array immediately after use */
        buildBytes: function () {
          var builtEntries = [];
          for (var k = 0; k < sliceIndices.length; k++) {
            var src = entries[sliceIndices[k]];
            builtEntries.push({
              name: (src && src.name) ? src.name : ("file_" + (sliceIndices[k] + 1)),
              data: materializeZipEntryData(src)
            });
          }
          var zipBytes = buildPkzip(builtEntries);
          builtEntries.length = 0;
          return zipBytes;
        }
      };
    });

    var plan = {
      mode: "lazy-volumes",
      volumeCount: totalVolumes,
      totalVolumes: totalVolumes,
      maxVolumeBytes: limits.maxVolumeBytes,
      maxEntries: limits.maxEntries,
      maxTotalOutputBytes: limits.maxTotalOutputBytes,
      estimatedTotalBytes: estimatedTotalBytes,
      budgetExceeded: budgetExceeded,
      skippedEntryCount: skippedEntryCount,
      volumes: plannedVolumes,
      forEachVolume: function (fn) {
        var manifests = [];
        for (var v = 0; v < plannedVolumes.length; v++) {
          var handle = plannedVolumes[v];
          var bytes = handle.buildBytes();
          var volObj = {
            volumeIndex: handle.volumeIndex,
            totalVolumes: totalVolumes,
            entryCount: handle.entryCount,
            byteLength: bytes.length,
            entryNames: handle.entryNames,
            bytes: bytes,
            released: false,
            release: function () {
              this.bytes = null;
              this.released = true;
            }
          };
          manifests.push({
            volumeIndex: handle.volumeIndex,
            totalVolumes: totalVolumes,
            entryCount: handle.entryCount,
            byteLength: bytes.length,
            entryNames: handle.entryNames
          });
          try {
            var res = fn(volObj);
            if (res === false) break;
          } finally {
            volObj.release();
            bytes = null;
          }
        }
        return manifests;
      },
      stream: function (cb) {
        return streamPkzipVolumes(entries, cb, cfg);
      }
    };

    if (typeof Symbol !== "undefined" && Symbol.iterator) {
      plan[Symbol.iterator] = function () {
        return createPkzipVolumeIterator(entries, cfg);
      };
    }

    return plan;
  }

  /* =========================================================================
   * 3. Pure-JS OLE2 Compound File Binary Format (CFBF) Parser & Synthetic Builder
   * ========================================================================= */
  function isOle2Header(bytes) {
    if (!bytes || bytes.length < 512) return false;
    for (var i = 0; i < 8; i++) {
      if (bytes[i] !== OLE2_MAGIC[i]) return false;
    }
    return true;
  }

  function parseOle2Container(bytes) {
    if (!isOle2Header(bytes)) {
      throw new Error("Missing Microsoft OLE2 Compound Binary magic signature (D0 CF 11 E0 A1 B1 1A E1).");
    }

    var minorVersion = readU16(bytes, 24);
    var majorVersion = readU16(bytes, 26);
    var byteOrder = readU16(bytes, 28);
    if (byteOrder !== 0xFFFE) {
      throw new Error("Unsupported OLE2 byte order marker (0x" + byteOrder.toString(16) + ").");
    }
    var sectorShift = readU16(bytes, 30);
    var miniSectorShift = readU16(bytes, 32);
    if ((sectorShift !== 9 && sectorShift !== 12) || (miniSectorShift !== 6 && miniSectorShift !== 7)) {
      throw new Error("Unsupported OLE2 sector shift geometry (" + sectorShift + "/" + miniSectorShift + ").");
    }
    var sectorSize = 1 << sectorShift;
    var miniSectorSize = 1 << miniSectorShift;

    var firstDirSector = readU32(bytes, 48);
    var miniCutoff = readU32(bytes, 56);
    var firstMiniFatSector = readU32(bytes, 60);
    var firstDifatSector = readU32(bytes, 68);
    var numDifatSectors = readU32(bytes, 72);
    var entriesPerSector = sectorSize >>> 2;
    var OLE2_MAXREGSECT = 0xFFFFFFFA;

    function readSector(secId) {
      var off = (secId + 1) * sectorSize;
      if (off < 0 || off >= bytes.length) return null;
      return bytes.subarray(off, Math.min(bytes.length, off + sectorSize));
    }

    var fatSectors = [];
    for (var d = 0; d < 109; d++) {
      var s = readU32(bytes, 76 + d * 4);
      if (s <= OLE2_MAXREGSECT) fatSectors.push(s);
    }

    var difatSec = firstDifatSector;
    var difatSeen = {};
    var difatLimit = Math.min(Math.max(numDifatSectors, 16), 4096);
    var difatSteps = 0;
    while (difatSec <= OLE2_MAXREGSECT && difatSteps < difatLimit && !difatSeen[difatSec]) {
      difatSeen[difatSec] = 1;
      difatSteps++;
      var secBuf = readSector(difatSec);
      if (!secBuf || secBuf.length < sectorSize) break;
      for (var k = 0; k < entriesPerSector - 1; k++) {
        var fs = readU32(secBuf, k * 4);
        if (fs <= OLE2_MAXREGSECT) fatSectors.push(fs);
      }
      difatSec = readU32(secBuf, (entriesPerSector - 1) * 4);
    }

    var fat = [];
    for (var f = 0; f < fatSectors.length; f++) {
      var fSec = readSector(fatSectors[f]);
      if (!fSec) continue;
      var fEntries = fSec.length >>> 2;
      for (var e = 0; e < fEntries; e++) {
        fat.push(readU32(fSec, e * 4));
      }
    }
    if (!fat.length) {
      throw new Error("OLE2 FAT sector table is empty or truncated.");
    }

    function readChain(startSec, maxLen) {
      var chunks = [];
      var cur = startSec;
      var visited = {};
      var total = 0;
      var steps = 0;
      while (cur < fat.length && cur <= OLE2_MAXREGSECT && !visited[cur] && steps < 131072) {
        visited[cur] = 1;
        steps++;
        var chunk = readSector(cur);
        if (!chunk || !chunk.length) break;
        chunks.push(chunk);
        total += chunk.length;
        if (maxLen != null && total >= maxLen) break;
        cur = fat[cur];
      }
      var joined = concatByteArrays(chunks);
      return (maxLen != null && joined.length > maxLen) ? joined.subarray(0, maxLen) : joined;
    }

    var dirBytes = readChain(firstDirSector, OLE2_MAX_STREAM_BYTES);
    if (!dirBytes || dirBytes.length < 128) {
      throw new Error("OLE2 directory stream is missing or corrupt.");
    }

    var miniFatBytes = firstMiniFatSector <= OLE2_MAXREGSECT ? readChain(firstMiniFatSector, OLE2_MAX_STREAM_BYTES) : new Uint8Array(0);
    var miniFat = [];
    for (var mf = 0; mf + 4 <= miniFatBytes.length; mf += 4) {
      miniFat.push(readU32(miniFatBytes, mf));
    }

    var rawEntries = {};
    var rootSid = null;
    var rootMiniStream = new Uint8Array(0);
    var numEntries = Math.floor(dirBytes.length / 128);

    for (var sid = 0; sid < numEntries; sid++) {
      var off = sid * 128;
      var nameLen = readU16(dirBytes, off + 64);
      var objType = dirBytes[off + 66];
      if (objType === 0 || nameLen < 2 || nameLen > 64) continue;

      var nameChars = [];
      for (var nc = 0; nc < nameLen - 2; nc += 2) {
        var code = readU16(dirBytes, off + nc);
        if (code === 0) break;
        nameChars.push(String.fromCharCode(code));
      }
      var name = nameChars.join("").replace(/^\u0005/, "").trim();
      var leftSid = readU32(dirBytes, off + 68);
      var rightSid = readU32(dirBytes, off + 72);
      var childSid = readU32(dirBytes, off + 76);
      var startSec = readU32(dirBytes, off + 116);
      var sizeLo = readU32(dirBytes, off + 120);
      var sizeHi = sectorSize === 4096 ? readU32(dirBytes, off + 124) : 0;
      var streamSize = sizeLo + (sizeHi * 4294967296);

      rawEntries[sid] = {
        sid: sid,
        name: name,
        objType: objType,
        typeLabel: objType === 5 ? "root" : (objType === 1 ? "storage" : "stream"),
        leftSid: leftSid,
        rightSid: rightSid,
        childSid: childSid,
        startSec: startSec,
        size: streamSize
      };
      if (objType === 5) {
        rootSid = sid;
        rootMiniStream = streamSize > 0 ? readChain(startSec, Math.min(streamSize, OLE2_MAX_STREAM_BYTES)) : new Uint8Array(0);
      }
    }

    function readMiniChain(startSec, size) {
      if (!rootMiniStream.length || !miniFat.length) return new Uint8Array(0);
      var chunks = [];
      var cur = startSec;
      var visited = {};
      var total = 0;
      var steps = 0;
      while (cur < miniFat.length && cur <= OLE2_MAXREGSECT && !visited[cur] && total < size && steps < 131072) {
        visited[cur] = 1;
        steps++;
        var mOff = cur * miniSectorSize;
        if (mOff < 0 || mOff >= rootMiniStream.length) break;
        var slice = rootMiniStream.subarray(mOff, Math.min(rootMiniStream.length, mOff + miniSectorSize));
        chunks.push(slice);
        total += slice.length;
        cur = miniFat[cur];
      }
      var joined = concatByteArrays(chunks);
      return joined.length > size ? joined.subarray(0, size) : joined;
    }

    var resolvedEntries = [];
    var visitedSids = {};

    function walkDirTree(startSid, prefix) {
      var stack = [[startSid, prefix]];
      while (stack.length) {
        var top = stack.pop();
        var curSid = top[0];
        var curPrefix = top[1];
        if (curSid === OLE2_NOSTREAM || visitedSids[curSid] || !rawEntries[curSid]) continue;
        visitedSids[curSid] = 1;
        var ent = rawEntries[curSid];
        if (ent.rightSid !== OLE2_NOSTREAM && !visitedSids[ent.rightSid]) stack.push([ent.rightSid, curPrefix]);
        if (ent.leftSid !== OLE2_NOSTREAM && !visitedSids[ent.leftSid]) stack.push([ent.leftSid, curPrefix]);
        var fullPath = curPrefix ? (curPrefix + "/" + ent.name) : ent.name;
        resolvedEntries.push({
          name: ent.name,
          path: fullPath,
          objType: ent.objType,
          typeLabel: ent.typeLabel,
          startSec: ent.startSec,
          size: ent.size
        });
        if (ent.objType === 1 && ent.childSid !== OLE2_NOSTREAM && !visitedSids[ent.childSid]) {
          stack.push([ent.childSid, fullPath]);
        }
      }
    }

    if (rootSid !== null && rawEntries[rootSid]) {
      visitedSids[rootSid] = 1;
      resolvedEntries.push({
        name: rawEntries[rootSid].name || "Root Entry",
        path: rawEntries[rootSid].name || "Root Entry",
        objType: 5,
        typeLabel: "root",
        startSec: rawEntries[rootSid].startSec,
        size: rawEntries[rootSid].size
      });
      if (rawEntries[rootSid].childSid !== OLE2_NOSTREAM) {
        walkDirTree(rawEntries[rootSid].childSid, "");
      }
    }

    /* Include any unlinked stream entries in minimal/synthetic OLE2 fixtures */
    Object.keys(rawEntries).forEach(function (k) {
      var id = Number(k);
      var ent = rawEntries[id];
      if (!visitedSids[id] && ent && ent.name) {
        visitedSids[id] = 1;
        resolvedEntries.push({
          name: ent.name,
          path: ent.name,
          objType: ent.objType,
          typeLabel: ent.typeLabel,
          startSec: ent.startSec,
          size: ent.size
        });
      }
    });

    var streams = {};
    var truncatedStreams = [];
    for (var r = 0; r < resolvedEntries.length; r++) {
      var item = resolvedEntries[r];
      if (item.objType !== 2 || item.size <= 0) continue;
      var readLen = Math.min(item.size, OLE2_MAX_STREAM_BYTES);
      var content = (item.size < miniCutoff && rootMiniStream.length && miniFat.length)
        ? readMiniChain(item.startSec, readLen)
        : readChain(item.startSec, readLen);
      var key = item.path;
      if (streams[key]) {
        var idx = 2;
        while (streams[key + "#" + idx]) idx++;
        key = key + "#" + idx;
      }
      streams[key] = content;
      if (item.size > OLE2_MAX_STREAM_BYTES) {
        truncatedStreams.push({
          path: key,
          declaredBytes: item.size,
          readBytes: content.length,
          reason: "exceeds_browser_stream_limit"
        });
      } else if (content.length < item.size) {
        truncatedStreams.push({
          path: key,
          declaredBytes: item.size,
          readBytes: content.length,
          reason: "truncated_stream_chain"
        });
      }
    }

    return {
      majorVersion: majorVersion,
      minorVersion: minorVersion,
      sectorSize: sectorSize,
      entries: resolvedEntries,
      streams: streams,
      truncatedStreams: truncatedStreams
    };
  }

  function buildSyntheticOle2(streamSpecs) {
    /* Build a genuine valid OLE2 CFBF v3.62 container with 512-byte sectors. */
    var sectorSize = 512;
    var streamSectors = [];
    var fatEntries = [];
    var dirEntries = [];

    /* Sector 0 will be Directory Sector; Sector 1 will be FAT Sector; stream data starts at Sector 2. */
    fatEntries[0] = OLE2_ENDOFCHAIN; /* Directory */
    fatEntries[1] = OLE2_FATSECT;    /* FAT */

    var nextSec = 2;
    for (var i = 0; i < streamSpecs.length; i++) {
      var spec = streamSpecs[i];
      var payload = spec.data instanceof Uint8Array ? spec.data : encodeUtf8(String(spec.data || ""));
      var numSecs = Math.max(1, Math.ceil(payload.length / sectorSize));
      var startSec = payload.length > 0 ? nextSec : OLE2_ENDOFCHAIN;

      for (var s = 0; s < numSecs; s++) {
        var secBuf = new Uint8Array(sectorSize);
        var sliceStart = s * sectorSize;
        if (sliceStart < payload.length) {
          secBuf.set(payload.subarray(sliceStart, Math.min(payload.length, sliceStart + sectorSize)), 0);
        }
        streamSectors.push(secBuf);
        fatEntries[nextSec + s] = (s + 1 < numSecs) ? (nextSec + s + 1) : OLE2_ENDOFCHAIN;
      }
      nextSec += numSecs;
      dirEntries.push({
        name: spec.name,
        objType: 2,
        startSec: startSec,
        size: payload.length
      });
    }

    var totalDirEntries = 1 + dirEntries.length;
    var dirSectorsNeeded = Math.max(1, Math.ceil((totalDirEntries * 128) / sectorSize));
    /* Keep synthetic sample containers compact (<= 4 dir entries per sector -> up to 3 streams per sector;
       if >3 streams, place extra dir sectors at the end and chain from sector 0). */
    var extraDirSecIds = [];
    if (dirSectorsNeeded > 1) {
      var prevDirSec = 0;
      for (var ds = 1; ds < dirSectorsNeeded; ds++) {
        var newDirSecId = nextSec++;
        extraDirSecIds.push(newDirSecId);
        fatEntries[prevDirSec] = newDirSecId;
        fatEntries[newDirSecId] = OLE2_ENDOFCHAIN;
        prevDirSec = newDirSecId;
      }
    }

    var dirBytes = new Uint8Array(dirSectorsNeeded * sectorSize);
    function writeDirEntry(slot, name, objType, leftSid, rightSid, childSid, startSec, size) {
      var off = slot * 128;
      var truncated = String(name || "").slice(0, 31);
      for (var c = 0; c < truncated.length; c++) {
        writeU16(dirBytes, off + c * 2, truncated.charCodeAt(c));
      }
      writeU16(dirBytes, off + truncated.length * 2, 0);
      writeU16(dirBytes, off + 64, (truncated.length + 1) * 2);
      dirBytes[off + 66] = objType;
      dirBytes[off + 67] = 1; /* black node */
      writeU32(dirBytes, off + 68, leftSid);
      writeU32(dirBytes, off + 72, rightSid);
      writeU32(dirBytes, off + 76, childSid);
      writeU32(dirBytes, off + 116, startSec);
      writeU32(dirBytes, off + 120, size >>> 0);
    }

    writeDirEntry(0, "Root Entry", 5, OLE2_NOSTREAM, OLE2_NOSTREAM, dirEntries.length ? 1 : OLE2_NOSTREAM, OLE2_ENDOFCHAIN, 0);
    for (var d = 0; d < dirEntries.length; d++) {
      var slot = d + 1;
      var rightSibling = (d + 1 < dirEntries.length) ? (slot + 1) : OLE2_NOSTREAM;
      writeDirEntry(slot, dirEntries[d].name, 2, OLE2_NOSTREAM, rightSibling, OLE2_NOSTREAM, dirEntries[d].startSec, dirEntries[d].size);
    }

    var header = new Uint8Array(sectorSize);
    for (var m = 0; m < 8; m++) header[m] = OLE2_MAGIC[m];
    writeU16(header, 24, 0x003E); /* minor version 62 */
    writeU16(header, 26, 0x0003); /* major version 3 */
    writeU16(header, 28, 0xFFFE); /* little-endian BOM */
    writeU16(header, 30, 9);      /* 512-byte sectors */
    writeU16(header, 32, 6);      /* 64-byte mini sectors */
    writeU32(header, 44, 1);      /* 1 FAT sector */
    writeU32(header, 48, 0);      /* first dir sector = 0 */
    writeU32(header, 56, 0);      /* miniCutoff = 0 (all streams in normal FAT) */
    writeU32(header, 60, OLE2_ENDOFCHAIN);
    writeU32(header, 64, 0);
    writeU32(header, 68, OLE2_ENDOFCHAIN);
    writeU32(header, 72, 0);
    writeU32(header, 76, 1);      /* DIFAT[0] = sector 1 */
    for (var df = 1; df < 109; df++) {
      writeU32(header, 76 + df * 4, OLE2_FREESECT);
    }

    var fatSector = new Uint8Array(sectorSize);
    for (var fi = 0; fi < 128; fi++) {
      writeU32(fatSector, fi * 4, fi < fatEntries.length && fatEntries[fi] !== undefined ? fatEntries[fi] : OLE2_FREESECT);
    }

    var allSectors = [header, dirBytes.subarray(0, sectorSize), fatSector].concat(streamSectors);
    for (var ed = 0; ed < extraDirSecIds.length; ed++) {
      allSectors.push(dirBytes.subarray((ed + 1) * sectorSize, (ed + 2) * sectorSize));
    }
    return concatByteArrays(allSectors);
  }

  /* =========================================================================
   * 4. Microsoft Publisher (.pub) Classification, Text Extraction & Complexity Scoring
   * ========================================================================= */
  function isPublisherNoise(line) {
    var low = String(line || "").trim().toLowerCase();
    if (!low || PUBLISHER_NOISE_EXACT[low]) return true;
    for (var i = 0; i < PUBLISHER_NOISE_PATTERNS.length; i++) {
      if (PUBLISHER_NOISE_PATTERNS[i].test(low)) return true;
    }
    return false;
  }

  function hasPublisherOle2Signature(ole) {
    var entries = ole && Array.isArray(ole.entries) ? ole.entries : [];
    return entries.some(function (e) {
      var p = String(e.path || e.name || "").toLowerCase();
      var leaf = p.split("/").pop();
      return p.indexOf("quill") !== -1 || leaf === "contents" || p.indexOf("escher") !== -1;
    });
  }

  function detectNonPublisherOle2Hint(ole) {
    var entries = ole && Array.isArray(ole.entries) ? ole.entries : [];
    var names = entries.map(function (e) { return String(e.path || e.name || "").toLowerCase(); });
    if (names.some(function (n) { return n.indexOf("worddocument") !== -1; })) return "Microsoft Word (.doc)";
    if (names.some(function (n) { return n === "workbook" || n === "book" || n.slice(-9) === "/workbook"; })) return "Microsoft Excel (.xls)";
    if (names.some(function (n) { return n.indexOf("powerpoint document") !== -1; })) return "Microsoft PowerPoint (.ppt)";
    if (names.some(function (n) { return n.indexOf("__substg1.0") !== -1; })) return "Microsoft Outlook Message (.msg)";
    if (names.some(function (n) { return n.indexOf("_stringpool") !== -1 || n.indexOf("msi") !== -1; })) return "Windows Installer (.msi)";
    return "non-Publisher OLE2 container";
  }

  function classifyPubStream(path) {
    var low = String(path || "").toLowerCase();
    if (low.indexOf("quill") !== -1) return "Quill Story Text";
    if (low === "contents" || low.slice(-9) === "/contents") return "Document Contents";
    if (low.indexOf("escherdelay") !== -1 || low.indexOf("pictures") !== -1) return "Embedded Media / Blips";
    if (low.indexOf("escher") !== -1) return "Escher Page Layout";
    if (low.indexOf("summaryinformation") !== -1 || low.indexOf("compobj") !== -1) return "OLE2 Metadata";
    return "Container Stream";
  }

  function fromCodePointSafe(cp) {
    if (typeof String.fromCodePoint === "function") return String.fromCodePoint(cp);
    if (cp <= 0xFFFF) return String.fromCharCode(cp);
    var offset = cp - 0x10000;
    return String.fromCharCode(0xD800 + (offset >> 10), 0xDC00 + (offset & 0x3FF));
  }

  function formatUnicodeHex(cp) {
    var hex = (cp >>> 0).toString(16).toUpperCase();
    while (hex.length < 4) hex = "0" + hex;
    return "U+" + hex;
  }

  function forEachCodePoint(str, fn) {
    var s = String(str == null ? "" : str);
    for (var i = 0; i < s.length; i++) {
      var u1 = s.charCodeAt(i);
      if (u1 >= 0xD800 && u1 <= 0xDBFF) {
        if (i + 1 < s.length) {
          var u2 = s.charCodeAt(i + 1);
          if (u2 >= 0xDC00 && u2 <= 0xDFFF) {
            var cp = 0x10000 + ((u1 - 0xD800) << 10) + (u2 - 0xDC00);
            fn(cp, s.slice(i, i + 2), i, false);
            i++;
            continue;
          }
        }
        fn(u1, s.charAt(i), i, true);
        continue;
      }
      if (u1 >= 0xDC00 && u1 <= 0xDFFF) {
        fn(u1, s.charAt(i), i, true);
        continue;
      }
      fn(u1, s.charAt(i), i, false);
    }
  }

  function countCodePoints(str, nonWhitespaceOnly) {
    var count = 0;
    forEachCodePoint(str, function (cp) {
      if (nonWhitespaceOnly && (cp === 0x20 || cp === 0x09 || cp === 0x0A || cp === 0x0D || cp === 0x0B || cp === 0x0C || cp === 0xA0)) {
        return;
      }
      count++;
    });
    return count;
  }

  function isAllowedUtf16BmpChar(code) {
    return (
      (code >= 0x0020 && code <= 0x007E) ||
      code === 0x0009 || code === 0x000A || code === 0x000D ||
      (code >= 0x00A0 && code <= 0x036F) ||   /* Latin-1 Supplement, Extended-A/B & Combining Marks */
      (code >= 0x0370 && code <= 0x03FF) ||   /* Greek & Coptic */
      (code >= 0x0400 && code <= 0x052F) ||   /* Cyrillic & Cyrillic Supplement */
      (code >= 0x0530 && code <= 0x06FF) ||   /* Armenian, Hebrew, Arabic */
      (code >= 0x0900 && code <= 0x0E7F) ||   /* Devanagari through Thai */
      (code >= 0x1E00 && code <= 0x1FFF) ||   /* Latin Extended Additional & Greek Extended */
      (code >= 0x2000 && code <= 0x20CF) ||   /* General Punctuation & Currency */
      (code >= 0x2100 && code <= 0x27BF) ||   /* Letterlike, Arrows, Math, Misc Symbols & Dingbats */
      (code >= 0x3000 && code <= 0x31FF) ||   /* CJK Symbols, Hiragana, Katakana, Bopomofo */
      (code >= 0x3400 && code <= 0x4DBF) ||   /* CJK Unified Ideographs Ext A */
      (code >= 0x4E00 && code <= 0x9FFF) ||   /* CJK Unified Ideographs */
      (code >= 0xAC00 && code <= 0xD7AF) ||   /* Hangul Syllables */
      (code >= 0xF900 && code <= 0xFAFF) ||   /* CJK Compatibility Ideographs */
      (code >= 0xFF01 && code <= 0xFF65)      /* Fullwidth Forms */
    );
  }

  function isAllowedUnicodeCodePoint(cp) {
    if (cp <= 0xFFFF) {
      if (cp >= 0xD800 && cp <= 0xDFFF) return false;
      return isAllowedUtf16BmpChar(cp);
    }
    if (cp > 0x10FFFF) return false;
    if ((cp & 0xFFFF) === 0xFFFE || (cp & 0xFFFF) === 0xFFFF) return false;
    return (
      (cp >= 0x10000 && cp <= 0x1D7FF) ||     /* SMP scripts & mathematical alphanumeric symbols */
      (cp >= 0x1F000 && cp <= 0x1FAFF) ||     /* Emoji, Symbols & Enclosed Alphanumeric/Ideographic */
      (cp >= 0x20000 && cp <= 0x2FA1F) ||     /* CJK Unified Ideographs Ext B-F & Compat Supplement (incl. U+20000) */
      (cp >= 0x30000 && cp <= 0x323AF)        /* CJK Unified Ideographs Ext G-I */
    );
  }

  function isUnicodeWordChar(cp) {
    return (
      (cp >= 0x0030 && cp <= 0x0039) ||
      (cp >= 0x0041 && cp <= 0x005A) ||
      (cp >= 0x0061 && cp <= 0x007A) ||
      (cp >= 0x00C0 && cp <= 0x02AF && cp !== 0x00D7 && cp !== 0x00F7) ||
      (cp >= 0x0370 && cp <= 0x06FF) ||
      (cp >= 0x0900 && cp <= 0x0E7F) ||
      (cp >= 0x1E00 && cp <= 0x1FFF) ||
      (cp >= 0x3040 && cp <= 0x31FF) ||
      (cp >= 0x3400 && cp <= 0x4DBF) ||
      (cp >= 0x4E00 && cp <= 0x9FFF) ||
      (cp >= 0xAC00 && cp <= 0xD7AF) ||
      (cp >= 0xF900 && cp <= 0xFAFF) ||
      (cp >= 0xFF10 && cp <= 0xFF5A) ||
      (cp >= 0x10000 && cp <= 0x1D7FF) ||
      (cp >= 0x1F000 && cp <= 0x1FAFF) ||
      (cp >= 0x20000 && cp <= 0x323AF)
    );
  }

  function isUtf16StructuralDelimiter(code) {
    return (
      code === 0x0000 ||
      code === 0x0009 ||
      code === 0x000A ||
      code === 0x000B ||
      code === 0x000C ||
      code === 0x000D ||
      code === 0xFEFF
    );
  }

  function isMeaningfulExtractedText(cleaned, allowSingleWordChar) {
    if (!cleaned || isPublisherNoise(cleaned)) return false;
    var totalCps = 0;
    var wordCps = 0;
    var hasNonAsciiOrDigit = false;
    forEachCodePoint(cleaned, function (cp, _, __, isLoneSurrogate) {
      if (isLoneSurrogate) return;
      totalCps++;
      if (isUnicodeWordChar(cp)) wordCps++;
      if (
        (cp >= 0x0030 && cp <= 0x0039) ||
        (cp >= 0x0370 && cp <= 0x06FF) ||
        (cp >= 0x3040 && cp <= 0x9FFF) ||
        (cp >= 0xAC00 && cp <= 0xD7AF) ||
        (cp >= 0xF900 && cp <= 0xFAFF) ||
        cp >= 0x10000
      ) {
        hasNonAsciiOrDigit = true;
      }
    });
    if (totalCps === 0) return false;
    if (totalCps === 1) {
      /* Preserve valid isolated 1-character labels (e.g. "X", "1", "𠀀") in confirmed UTF-16 story runs */
      return !!(allowSingleWordChar && wordCps >= 1);
    }
    if (totalCps < 4) {
      return wordCps >= 2 || (wordCps >= 1 && totalCps >= 2 && hasNonAsciiOrDigit);
    }
    return wordCps >= 2;
  }

  function detectNonLatinScripts(paragraphs) {
    var found = {};
    for (var i = 0; i < paragraphs.length; i++) {
      var norm = normalizeSmartPunctuation(paragraphs[i]);
      forEachCodePoint(norm, function (cp, _, __, isLoneSurrogate) {
        if (isLoneSurrogate || cp <= 0x00FF) return;
        if (cp >= 0x0400 && cp <= 0x052F) found["Cyrillic"] = 1;
        else if (cp >= 0x0370 && cp <= 0x03FF) found["Greek"] = 1;
        else if (
          (cp >= 0x3000 && cp <= 0x31FF) ||
          (cp >= 0x3400 && cp <= 0x4DBF) ||
          (cp >= 0x4E00 && cp <= 0x9FFF) ||
          (cp >= 0xAC00 && cp <= 0xD7AF) ||
          (cp >= 0xF900 && cp <= 0xFAFF) ||
          (cp >= 0xFF01 && cp <= 0xFF65)
        ) {
          found["CJK"] = 1;
        } else if (cp >= 0x20000 && cp <= 0x323AF) {
          found["CJK (Supplementary)"] = 1;
        } else if (cp >= 0x1F000 && cp <= 0x1FAFF) {
          found["Emoji/Symbols"] = 1;
        } else if (cp >= 0x0590 && cp <= 0x06FF) {
          found["Hebrew/Arabic"] = 1;
        } else if (cp >= 0x0900 && cp <= 0x0E7F) {
          found["South/SE Asian"] = 1;
        } else {
          found["Extended Unicode"] = 1;
        }
      });
    }
    return Object.keys(found);
  }

  function isPlausibleUtf16StoryRun(run) {
    if (!run || run.cpCount < 1) return false;
    var ascii = 0;
    var asciiLatin = 0;
    var cyrillic = 0;
    var greek = 0;
    var semitic = 0;
    var indic = 0;
    var cjk = 0;
    var hangul = 0;
    var symbols = 0;
    var spaces = 0;

    forEachCodePoint(run.text, function (cp) {
      if (cp === 0x20 || cp === 0x09 || cp === 0x0A || cp === 0x0D || cp === 0x3000) {
        spaces++;
      } else if (cp >= 0x0021 && cp <= 0x007E) {
        ascii++;
        asciiLatin++;
      } else if ((cp >= 0x00A0 && cp <= 0x036F) || (cp >= 0x1E00 && cp <= 0x20CF)) {
        asciiLatin++;
      } else if (cp >= 0x0400 && cp <= 0x052F) {
        cyrillic++;
      } else if (cp >= 0x0370 && cp <= 0x03FF) {
        greek++;
      } else if (cp >= 0x0530 && cp <= 0x06FF) {
        semitic++;
      } else if (cp >= 0x0900 && cp <= 0x0E7F) {
        indic++;
      } else if (
        (cp >= 0x3001 && cp <= 0x31FF) ||
        (cp >= 0x3400 && cp <= 0x4DBF) ||
        (cp >= 0x4E00 && cp <= 0x9FFF) ||
        (cp >= 0xF900 && cp <= 0xFAFF) ||
        (cp >= 0xFF01 && cp <= 0xFF65) ||
        (cp >= 0x20000 && cp <= 0x323AF)
      ) {
        cjk++;
      } else if (cp >= 0xAC00 && cp <= 0xD7AF) {
        hangul++;
      } else {
        symbols++;
      }
    });

    var nonLatinScripts =
      (cyrillic > 0 ? 1 : 0) +
      (greek > 0 ? 1 : 0) +
      (semitic > 0 ? 1 : 0) +
      (indic > 0 ? 1 : 0) +
      (cjk > 0 ? 1 : 0) +
      (hangul > 0 ? 1 : 0);

    /* Reject high-entropy binary mojibake that randomly mixes 3+ unrelated non-Latin scripts without spaces */
    if (nonLatinScripts >= 3 && spaces === 0) return false;

    /* High-density BMP ranges (CJK/Hangul/Symbols cover >55% of 16-bit space): require clean UTF-16 delimiters
     * when unmixed with plain ASCII/spaces so random binary structs never mimic text runs.
     */
    var highDensityCount = cjk + hangul + symbols;
    if (highDensityCount > 0 && ascii === 0 && spaces === 0 && !run.isCleanlyBounded) {
      return false;
    }
    if (cjk > 0 && hangul > 0 && ascii === 0 && spaces === 0 && !run.isCleanlyBounded) {
      return false;
    }
    if (nonLatinScripts >= 2 && ascii === 0 && spaces === 0 && !run.isCleanlyBounded) {
      return false;
    }
    return true;
  }

  function extractCleanParagraphsFromBlobs(blobs) {
    /* Decode complete UTF-16LE code points (including surrogate pairs 0xD800-0xDBFF + 0xDC00-0xDFFF),
     * preserve story runs in exact offset order (including repeated headings & isolated 1-char labels),
     * and count dropped/unrepresentable source characters BEFORE filtering/sanitizing.
     */
    var extracted = [];
    var paragraphsTruncated = false;
    var droppedParagraphCount = 0;
    var droppedCharCount = 0;
    var droppedCharSamples = [];

    function recordDroppedSample(cp) {
      if (droppedCharSamples.length >= 8) return;
      var tag = formatUnicodeHex(cp);
      if (droppedCharSamples.indexOf(tag) === -1) droppedCharSamples.push(tag);
    }

    function addCandidate(rawPiece, allowSingleWordChar, fromUtf16Story) {
      var rawVisibleCps = countCodePoints(rawPiece, true);
      var cleaned = stripXmlIllegalChars(rawPiece).replace(/\s+/g, " ").trim();
      var cleanedVisibleCps = countCodePoints(cleaned, true);
      if (rawVisibleCps > cleanedVisibleCps) {
        droppedCharCount += (rawVisibleCps - cleanedVisibleCps);
      }
      if (!cleaned) return;
      if (isPublisherNoise(cleaned)) return;
      if (!isMeaningfulExtractedText(cleaned, allowSingleWordChar)) {
        if (fromUtf16Story && cleanedVisibleCps > 0) {
          /* Non-noise UTF-16 story fragment could not survive filtering: report exact char loss */
          droppedCharCount += cleanedVisibleCps;
        }
        return;
      }
      if (extracted.length >= MAX_EXTRACTED_PARAGRAPHS) {
        paragraphsTruncated = true;
        droppedParagraphCount++;
        droppedCharCount += countCodePoints(cleaned, false);
        return;
      }
      extracted.push(cleaned);
    }

    for (var bIdx = 0; bIdx < blobs.length; bIdx++) {
      var bytes = blobs[bIdx];
      if (!bytes || !bytes.length) continue;

      /* 1. Scan UTF-16LE stream for complete Unicode code points (BMP + surrogate pairs) */
      var utf16Ranges = [];
      var runs = [];
      var unhandledUnits = [];
      var multiCharRuns = 0;
      var textAndDelimBytes = 0;
      var unhandledBytes = 0;
      var i = 0;
      var n = bytes.length;

      while (i + 1 < n) {
        var j = i;
        var chars = [];
        var cpCount = 0;
        var firstCp = -1;

        while (j + 1 < n) {
          var u1 = bytes[j] | (bytes[j + 1] << 8);
          if (u1 >= 0xD800 && u1 <= 0xDBFF) {
            if (j + 3 < n) {
              var u2 = bytes[j + 2] | (bytes[j + 3] << 8);
              if (u2 >= 0xDC00 && u2 <= 0xDFFF) {
                var supCp = 0x10000 + ((u1 - 0xD800) << 10) + (u2 - 0xDC00);
                if (isAllowedUnicodeCodePoint(supCp)) {
                  if (firstCp === -1) firstCp = supCp;
                  chars.push(fromCodePointSafe(supCp));
                  cpCount++;
                  j += 4;
                  continue;
                }
              }
            }
            break;
          }
          if (u1 >= 0xDC00 && u1 <= 0xDFFF) {
            break;
          }
          if (isAllowedUtf16BmpChar(u1)) {
            if (firstCp === -1) firstCp = u1;
            chars.push(String.fromCharCode(u1));
            cpCount++;
            j += 2;
          } else {
            break;
          }
        }

        if (cpCount >= 1) {
          var leftUnit = i >= 2 ? (bytes[i - 2] | (bytes[i - 1] << 8)) : 0x0000;
          var rightUnit = j + 1 < n ? (bytes[j] | (bytes[j + 1] << 8)) : 0x0000;
          var leftClean = (i === 0) || isUtf16StructuralDelimiter(leftUnit);
          var rightClean = (j >= n) || isUtf16StructuralDelimiter(rightUnit);
          var runObj = {
            start: i,
            end: j,
            text: chars.join(""),
            cpCount: cpCount,
            firstCp: firstCp,
            leftClean: leftClean,
            rightClean: rightClean,
            isCleanlyBounded: leftClean && rightClean
          };
          if (isPlausibleUtf16StoryRun(runObj)) {
            runs.push(runObj);
            if (cpCount >= 2) multiCharRuns++;
            textAndDelimBytes += (j - i);
          }
          i = j;
        } else {
          var badU1 = bytes[i] | (bytes[i + 1] << 8);
          if (isUtf16StructuralDelimiter(badU1)) {
            textAndDelimBytes += 2;
            i += 2;
          } else if (badU1 >= 0xD800 && badU1 <= 0xDBFF && i + 3 < n) {
            var badU2 = bytes[i + 2] | (bytes[i + 3] << 8);
            if (badU2 >= 0xDC00 && badU2 <= 0xDFFF) {
              var badSupCp = 0x10000 + ((badU1 - 0xD800) << 10) + (badU2 - 0xDC00);
              unhandledUnits.push({ offset: i, end: i + 4, cp: badSupCp });
              unhandledBytes += 4;
              i += 4;
            } else {
              unhandledUnits.push({ offset: i, end: i + 2, cp: badU1 });
              unhandledBytes += 2;
              i += 2;
            }
          } else {
            unhandledUnits.push({ offset: i, end: i + 2, cp: badU1 });
            unhandledBytes += 2;
            i += 2;
          }
        }
      }

      var isUtf16TextBlob = (multiCharRuns >= 1) || (runs.length >= 1 && (textAndDelimBytes / n) >= 0.5);

      if (isUtf16TextBlob) {
        var firstRunStart = runs.length ? runs[0].start : 0;
        var lastRunEnd = runs.length ? runs[runs.length - 1].end : 0;
        var predominantlyUtf16 = ((textAndDelimBytes + unhandledBytes) / n) >= 0.5;

        /* Count unrepresentable/malformed source UTF-16 code points BEFORE filtering */
        for (var uIdx = 0; uIdx < unhandledUnits.length; uIdx++) {
          var uh = unhandledUnits[uIdx];
          var insideTextSpan = uh.offset >= firstRunStart && uh.offset <= lastRunEnd;
          var nearTextRun = false;
          if (!insideTextSpan && predominantlyUtf16) {
            for (var rCheck = 0; rCheck < runs.length; rCheck++) {
              if (Math.abs(uh.offset - runs[rCheck].end) <= 4 || Math.abs(runs[rCheck].start - uh.end) <= 4) {
                nearTextRun = true;
                break;
              }
            }
          }
          if (insideTextSpan || nearTextRun) {
            droppedCharCount++;
            recordDroppedSample(uh.cp);
          }
        }

        /* Emit runs in exact stream offset order */
        for (var rIdx = 0; rIdx < runs.length; rIdx++) {
          var run = runs[rIdx];
          if (run.cpCount >= 2) {
            utf16Ranges.push([run.start, run.end]);
            var pieces = run.text.split(/[\r\n\u000B\u000C]+/);
            for (var p = 0; p < pieces.length; p++) {
              addCandidate(pieces[p], true, true);
            }
          } else if (run.cpCount === 1) {
            if (isUnicodeWordChar(run.firstCp) && (run.isCleanlyBounded || run.firstCp >= 0x10000 || predominantlyUtf16)) {
              utf16Ranges.push([run.start, run.end]);
              addCandidate(run.text, true, true);
            }
          }
        }
      }

      /* 2. Supplement with clean 8-bit ASCII runs ONLY outside decoded UTF-16LE byte ranges */
      var rangeIdx = 0;
      var buf = [];
      for (var a = 0; a <= n; a++) {
        while (rangeIdx < utf16Ranges.length && a >= utf16Ranges[rangeIdx][1]) {
          rangeIdx++;
        }
        var insideUtf16 = rangeIdx < utf16Ranges.length && a >= utf16Ranges[rangeIdx][0] && a < utf16Ranges[rangeIdx][1];
        var ch = (!insideUtf16 && a < n) ? bytes[a] : 0;
        if ((ch >= 0x20 && ch <= 0x7E) || ch === 0x09) {
          buf.push(String.fromCharCode(ch));
        } else {
          if (buf.length >= 6) {
            var str = buf.join("").replace(/\s+/g, " ").trim();
            if (str.length >= 6 && !isPublisherNoise(str)) {
              var alnum = 0;
              for (var q = 0; q < str.length; q++) {
                var c = str.charCodeAt(q);
                if ((c >= 48 && c <= 57) || (c >= 65 && c <= 90) || (c >= 97 && c <= 122) || c === 32) alnum++;
              }
              if (alnum / str.length >= 0.55) {
                addCandidate(str, false, false);
              }
            }
          }
          buf = [];
        }
      }
    }

    var pdfFidelity = analyzePdfTextFidelity(extracted);
    var extractionTruncated = paragraphsTruncated || droppedCharCount > 0;
    var truncated = extractionTruncated || pdfFidelity.transliteratedCharCount > 0;

    return {
      paragraphs: extracted,
      truncated: truncated,
      extractionTruncated: extractionTruncated,
      paragraphsTruncated: paragraphsTruncated,
      droppedParagraphCount: droppedParagraphCount,
      droppedCharCount: droppedCharCount,
      droppedCharSamples: droppedCharSamples,
      transliteratedCharCount: pdfFidelity.transliteratedCharCount,
      pdfTransliteratedOnlyCount: pdfFidelity.transliteratedOnlyCount,
      pdfEscapedCharCount: pdfFidelity.escapedCount,
      untouchedPdfCharCount: pdfFidelity.untouchedCount,
      pdfLossy: pdfFidelity.transliteratedCharCount > 0,
      utf8Lossless: !extractionTruncated,
      rawParagraphCount: extracted.length
    };
  }

  function scanMediaCounts(bytes) {
    var counts = { PNG: 0, JPEG: 0, GIF: 0, BMP: 0 };
    if (!bytes || bytes.length < 8) return { counts: counts, total: 0 };
    for (var i = 0; i < bytes.length - 7; i++) {
      if (bytes[i] === 0x89 && bytes[i + 1] === 0x50 && bytes[i + 2] === 0x4E && bytes[i + 3] === 0x47 &&
          bytes[i + 4] === 0x0D && bytes[i + 5] === 0x0A && bytes[i + 6] === 0x1A && bytes[i + 7] === 0x0A) {
        counts.PNG++;
        i += 16;
      } else if (bytes[i] === 0xFF && bytes[i + 1] === 0xD8 && bytes[i + 2] === 0xFF &&
                 (bytes[i + 3] === 0xE0 || bytes[i + 3] === 0xE1 || bytes[i + 3] === 0xDB || bytes[i + 3] === 0xEE)) {
        counts.JPEG++;
        i += 16;
      } else if (bytes[i] === 0x47 && bytes[i + 1] === 0x49 && bytes[i + 2] === 0x46 && bytes[i + 3] === 0x38 &&
                 (bytes[i + 4] === 0x37 || bytes[i + 4] === 0x39) && bytes[i + 5] === 0x61) {
        counts.GIF++;
        i += 12;
      }
    }
    var total = counts.PNG + counts.JPEG + counts.GIF + counts.BMP;
    return { counts: counts, total: total };
  }

  function detectFontsInBytes(bytes) {
    var ascii = [];
    for (var i = 0; i < bytes.length; i++) {
      var b = bytes[i];
      if (b >= 0x20 && b <= 0x7E) ascii.push(String.fromCharCode(b));
      else if (b !== 0x00) ascii.push(" ");
    }
    var haystack = ascii.join("").toLowerCase();
    var detected = [];
    for (var f = 0; f < KNOWN_PUBLISHER_FONTS.length; f++) {
      var name = KNOWN_PUBLISHER_FONTS[f];
      if (haystack.indexOf(name.toLowerCase()) !== -1) {
        detected.push(name);
      }
    }
    return detected;
  }

  function inspectPubFileBytes(bytes, relativePath) {
    var cleanPath = sanitizeRelPath(relativePath);
    var filename = cleanPath.split("/").pop() || cleanPath;
    var sizeBytes = bytes ? bytes.length : 0;

    if (!bytes || sizeBytes === 0) {
      return {
        relativePath: cleanPath,
        filename: filename,
        title: stemFromFilename(filename),
        sizeBytes: 0,
        valid: false,
        oleVersion: "N/A",
        status: "Rejected: Empty (0-byte) file",
        errorDetail: "File is 0 bytes and cannot contain a valid Microsoft Publisher OLE2 archive.",
        entries: [],
        streamNames: [],
        paragraphs: [],
        wordCount: 0,
        charCount: 0,
        estimatedPages: 0,
        mediaCounts: {},
        totalMedia: 0,
        fontsDetected: [],
        complexityScore: 0,
        complexityBand: "Invalid",
        migrationReadiness: "Blocked — Empty / Corrupt File"
      };
    }

    if (!isOle2Header(bytes)) {
      return {
        relativePath: cleanPath,
        filename: filename,
        title: stemFromFilename(filename),
        sizeBytes: sizeBytes,
        valid: false,
        oleVersion: "N/A",
        status: "Rejected: Not an OLE2 .pub file",
        errorDetail: "File does not begin with Microsoft OLE2 Compound Binary magic bytes (D0 CF 11 E0 A1 B1 1A E1).",
        entries: [],
        streamNames: [],
        paragraphs: [],
        wordCount: 0,
        charCount: 0,
        estimatedPages: 0,
        mediaCounts: {},
        totalMedia: 0,
        fontsDetected: [],
        complexityScore: 0,
        complexityBand: "Invalid",
        migrationReadiness: "Blocked — Non-OLE2 File"
      };
    }

    var ole;
    try {
      ole = parseOle2Container(bytes);
    } catch (err) {
      return {
        relativePath: cleanPath,
        filename: filename,
        title: stemFromFilename(filename),
        sizeBytes: sizeBytes,
        valid: false,
        oleVersion: "Corrupt",
        status: "Rejected: Corrupt OLE2 container",
        errorDetail: (err && err.message) ? err.message : "Malformed OLE2 sector table.",
        entries: [],
        streamNames: [],
        paragraphs: [],
        wordCount: 0,
        charCount: 0,
        estimatedPages: 0,
        mediaCounts: {},
        totalMedia: 0,
        fontsDetected: [],
        complexityScore: 0,
        complexityBand: "Invalid",
        migrationReadiness: "Blocked — Corrupt OLE2"
      };
    }

    if (!hasPublisherOle2Signature(ole)) {
      var hint = detectNonPublisherOle2Hint(ole);
      return {
        relativePath: cleanPath,
        filename: filename,
        title: stemFromFilename(filename),
        sizeBytes: sizeBytes,
        valid: false,
        oleVersion: ole.majorVersion + "." + ole.minorVersion,
        status: "Rejected: " + hint,
        errorDetail: "Detected " + hint + " instead of Microsoft Publisher (.pub). Missing Quill, Contents, or Escher Publisher streams.",
        entries: ole.entries,
        streamNames: Object.keys(ole.streams),
        paragraphs: [],
        wordCount: 0,
        charCount: 0,
        estimatedPages: 0,
        mediaCounts: {},
        totalMedia: 0,
        fontsDetected: [],
        complexityScore: 0,
        complexityBand: "Invalid",
        migrationReadiness: "Blocked — Wrong Office Format (" + hint + ")"
      };
    }

    /* Prioritize Quill / Contents streams; exclude pure metadata & Escher binary drawing streams */
    var streamPaths = Object.keys(ole.streams);
    var primaryBlobs = [];
    var secondaryBlobs = [];
    streamPaths.forEach(function (sp) {
      var low = sp.toLowerCase();
      var leaf = low.split("/").pop();
      if (
        low.indexOf("summaryinformation") !== -1 ||
        low.indexOf("compobj") !== -1 ||
        low.indexOf("escher") !== -1 ||
        low.indexOf("pictures") !== -1
      ) {
        return;
      }
      if (low.indexOf("quill") !== -1 || leaf === "contents" || low.indexOf("text") !== -1) {
        primaryBlobs.push(ole.streams[sp]);
      } else {
        secondaryBlobs.push(ole.streams[sp]);
      }
    });

    var extractResult = extractCleanParagraphsFromBlobs(primaryBlobs.concat(secondaryBlobs));
    var paragraphs = extractResult.paragraphs;
    var paragraphsTruncated = !!extractResult.paragraphsTruncated;
    var droppedCharCount = extractResult.droppedCharCount || 0;
    var droppedCharSamples = extractResult.droppedCharSamples || [];
    var transliteratedCharCount = extractResult.transliteratedCharCount || 0;
    var pdfTransliteratedOnlyCount = extractResult.pdfTransliteratedOnlyCount || 0;
    var pdfEscapedCharCount = extractResult.pdfEscapedCharCount || 0;
    var untouchedPdfCharCount = extractResult.untouchedPdfCharCount || 0;
    var truncatedStreams = Array.isArray(ole.truncatedStreams) ? ole.truncatedStreams : [];
    var extractionTruncated = !!(paragraphsTruncated || truncatedStreams.length > 0 || droppedCharCount > 0);
    var truncated = !!(extractionTruncated || transliteratedCharCount > 0);
    var imageOnlyDetected = extractResult.rawParagraphCount === 0;
    var nonLatinScripts = detectNonLatinScripts(paragraphs);
    var nonLatinDetected = nonLatinScripts.length > 0;

    var joinedText = paragraphs.join("\n\n");
    var wordCount = joinedText ? joinedText.split(/\s+/).filter(Boolean).length : 0;
    var charCount = countCodePoints(joinedText, false);

    /* Estimate pages from explicit PAGES=N marker or paragraph density */
    var pageMatch = joinedText.match(/\bPAGES?\s*[:=]\s*(\d{1,4})\b/i);
    var estimatedPages = pageMatch ? Math.max(1, parseInt(pageMatch[1], 10)) : Math.max(1, Math.ceil(Math.max(1, paragraphs.length) / 14));

    var mediaScan = scanMediaCounts(bytes);
    var activeMedia = {};
    Object.keys(mediaScan.counts).forEach(function (k) {
      if (mediaScan.counts[k] > 0) activeMedia[k] = mediaScan.counts[k];
    });

    var fontsDetected = detectFontsInBytes(bytes);
    var specialtyFontCount = fontsDetected.filter(function (f) { return !!SPECIALTY_FONTS[f]; }).length;
    var escherCount = streamPaths.filter(function (sp) { return sp.toLowerCase().indexOf("escher") !== -1; }).length;

    /* Compute 0..100 migration complexity score */
    var rawScore = 14
      + Math.min(28, estimatedPages * 4)
      + Math.min(24, mediaScan.total * 6)
      + Math.min(18, Math.floor(wordCount / 45))
      + Math.min(10, escherCount * 4)
      + Math.min(6, specialtyFontCount * 2)
      + (imageOnlyDetected ? 20 : 0);
    var complexityScore = Math.max(10, Math.min(100, rawScore));
    var complexityBand = complexityScore >= 65 ? "High" : (complexityScore >= 38 ? "Medium" : "Low");

    var completenessWarnings = [];
    if (imageOnlyDetected) {
      completenessWarnings.push("Image-only or artwork-only .pub detected (0 extractable text stories) — use the offline Windows Desktop App (LibreOffice/libmspub) for fixed-layout visual conversion.");
    }
    if (truncatedStreams.length > 0) {
      completenessWarnings.push(truncatedStreams.length + " OLE2 stream(s) truncated in browser RAM — use the offline Windows Desktop App for complete conversion.");
    }
    if (paragraphsTruncated) {
      completenessWarnings.push("Reached browser paragraph cap (" + MAX_EXTRACTED_PARAGRAPHS + " paragraphs; " + (extractResult.droppedParagraphCount || 0) + " paragraph(s) omitted) — use the offline Windows Desktop App for full text extraction.");
    }
    if (droppedCharCount > 0) {
      completenessWarnings.push(
        "Source character loss detected: " + droppedCharCount + " unsupported or malformed source character(s) were dropped before filtering" +
        (droppedCharSamples.length ? (" (e.g. " + droppedCharSamples.join(", ") + ")") : "") +
        ". Use the offline Windows Desktop App for full binary inspection."
      );
    }
    if (transliteratedCharCount > 0) {
      completenessWarnings.push(
        "WinAnsi PDF Transliteration Notice (" + (nonLatinScripts.length ? nonLatinScripts.join(", ") : "Extended Unicode") + "): " +
        transliteratedCharCount + " non-WinAnsi Unicode character(s) (" + pdfTransliteratedOnlyCount + " transliterated to Latin/ASCII, " + pdfEscapedCharCount + " escaped as [U+XXXXX]) " +
        "cannot render natively in Browser Helvetica PDF and are marked [WinAnsi fallback]; untouched original UTF-16 text is preserved verbatim in UTF-8 DOCX/PPTX or Windows Desktop PDF."
      );
    }

    var migrationReadiness = "Browser Text Ready";
    if (imageOnlyDetected) {
      migrationReadiness = "Desktop Required — Image-Only (.pub)";
    } else if (extractionTruncated) {
      migrationReadiness = "Partial Text — Truncated / " + droppedCharCount + " Dropped (Use Desktop)";
    } else if (transliteratedCharCount > 0) {
      migrationReadiness = "UTF-8 DOCX/PPTX Exact (PDF WinAnsi Fallback: " + transliteratedCharCount + " chars)";
    } else if (mediaScan.total >= 3 || specialtyFontCount >= 2) {
      migrationReadiness = "Text Ready — Use Desktop for Visual Layout";
    }

    if (imageOnlyDetected) {
      paragraphs = [
        "[IMAGE-ONLY / VECTOR-ONLY .PUB DETECTED] Document '" + filename + "' is a valid Microsoft Publisher OLE2 container with 0 extractable plain-text story runs" + (mediaScan.total ? (" and " + mediaScan.total + " embedded image(s)") : "") + ".",
        "Browser mode recovers inventory, metadata, and text runs only. Download the offline Windows Desktop App (LibreOffice/libmspub engine) for fixed-layout visual PDF/DOCX/PPTX conversion."
      ];
    }

    return {
      relativePath: cleanPath,
      filename: filename,
      title: stemFromFilename(filename),
      sizeBytes: sizeBytes,
      valid: true,
      oleVersion: ole.majorVersion + "." + ole.minorVersion,
      status: imageOnlyDetected ? "Valid .pub (Image-Only)" : "Valid .pub OLE2",
      errorDetail: "",
      entries: ole.entries,
      streamNames: streamPaths,
      paragraphs: paragraphs,
      rawParagraphCount: extractResult.rawParagraphCount,
      wordCount: wordCount,
      charCount: charCount,
      estimatedPages: estimatedPages,
      mediaCounts: activeMedia,
      totalMedia: mediaScan.total,
      fontsDetected: fontsDetected,
      complexityScore: complexityScore,
      complexityBand: complexityBand,
      migrationReadiness: migrationReadiness,
      image_only_detected: imageOnlyDetected,
      imageOnlyDetected: imageOnlyDetected,
      truncatedStreams: truncatedStreams,
      paragraphsTruncated: paragraphsTruncated,
      truncated: truncated,
      extractionTruncated: extractionTruncated,
      droppedCharCount: droppedCharCount,
      droppedCharSamples: droppedCharSamples,
      transliteratedCharCount: transliteratedCharCount,
      pdfTransliteratedOnlyCount: pdfTransliteratedOnlyCount,
      pdfEscapedCharCount: pdfEscapedCharCount,
      untouchedPdfCharCount: untouchedPdfCharCount,
      pdfLossy: transliteratedCharCount > 0,
      utf8Lossless: !extractionTruncated,
      nonLatinDetected: nonLatinDetected,
      nonLatinScripts: nonLatinScripts,
      completenessWarnings: completenessWarnings
    };
  }

  /* =========================================================================
   * 5. Pure-JS Text-Reconstruction PDF 1.4, OOXML .docx & ECMA-376 .pptx Exporters
   * ========================================================================= */
  var PDF_SMART_PUNCT_FALLBACK = {
    "\u2018": "'", "\u2019": "'", "\u201A": "'", "\u201B": "'",
    "\u201C": '"', "\u201D": '"', "\u201E": '"', "\u201F": '"',
    "\u2013": "-", "\u2212": "-",
    "\u2014": "--", "\u2015": "--",
    "\u2022": "*", "\u2023": "*", "\u25E6": "*", "\u25AA": "*",
    "\u2026": "...",
    "\u2122": "(TM)",
    "\u20AC": "EUR"
  };

  var PDF_CYRILLIC_GREEK_FALLBACK = {
    /* Cyrillic */
    "\u0410": "A", "\u0411": "B", "\u0412": "V", "\u0413": "G", "\u0414": "D", "\u0415": "E", "\u0401": "Yo",
    "\u0416": "Zh", "\u0417": "Z", "\u0418": "I", "\u0419": "Y", "\u041A": "K", "\u041B": "L", "\u041C": "M",
    "\u041D": "N", "\u041E": "O", "\u041F": "P", "\u0420": "R", "\u0421": "S", "\u0422": "T", "\u0423": "U",
    "\u0424": "F", "\u0425": "Kh", "\u0426": "Ts", "\u0427": "Ch", "\u0428": "Sh", "\u0429": "Shch", "\u042A": "",
    "\u042B": "Y", "\u042C": "'", "\u042D": "E", "\u042E": "Yu", "\u042F": "Ya",
    "\u0430": "a", "\u0431": "b", "\u0432": "v", "\u0433": "g", "\u0434": "d", "\u0435": "e", "\u0451": "yo",
    "\u0436": "zh", "\u0437": "z", "\u0438": "i", "\u0439": "y", "\u043A": "k", "\u043B": "l", "\u043C": "m",
    "\u043D": "n", "\u043E": "o", "\u043F": "p", "\u0440": "r", "\u0441": "s", "\u0442": "t", "\u0443": "u",
    "\u0444": "f", "\u0445": "kh", "\u0446": "ts", "\u0447": "ch", "\u0448": "sh", "\u0449": "shch", "\u044A": "",
    "\u044B": "y", "\u044C": "'", "\u044D": "e", "\u044E": "yu", "\u044F": "ya",
    /* Greek */
    "\u0391": "A", "\u0392": "B", "\u0393": "G", "\u0394": "D", "\u0395": "E", "\u0396": "Z", "\u0397": "E",
    "\u0398": "Th", "\u0399": "I", "\u039A": "K", "\u039B": "L", "\u039C": "M", "\u039D": "N", "\u039E": "X",
    "\u039F": "O", "\u03A0": "P", "\u03A1": "R", "\u03A3": "S", "\u03A4": "T", "\u03A5": "Y", "\u03A6": "Ph",
    "\u03A7": "Ch", "\u03A8": "Ps", "\u03A9": "O",
    "\u03B1": "a", "\u03B2": "b", "\u03B3": "g", "\u03B4": "d", "\u03B5": "e", "\u03B6": "z", "\u03B7": "e",
    "\u03B8": "th", "\u03B9": "i", "\u03BA": "k", "\u03BB": "l", "\u03BC": "m", "\u03BD": "n", "\u03BE": "x",
    "\u03BF": "o", "\u03C0": "p", "\u03C1": "r", "\u03C2": "s", "\u03C3": "s", "\u03C4": "t", "\u03C5": "y",
    "\u03C6": "ph", "\u03C7": "ch", "\u03C8": "ps", "\u03C9": "o"
  };

  function toPdfSafeTextWithStats(str) {
    var clean = stripXmlIllegalChars(str);
    var out = "";
    var untouchedCount = 0;
    var transliteratedOnlyCount = 0;
    var escapedCount = 0;

    forEachCodePoint(clean, function (cp, ch, _, isLoneSurrogate) {
      if (isLoneSurrogate) {
        out += "[" + formatUnicodeHex(cp) + "]";
        escapedCount++;
        return;
      }
      if ((cp >= 0x20 && cp <= 0x7E) || (cp >= 0xA1 && cp <= 0xFF)) {
        out += ch;
        untouchedCount++;
      } else if (cp === 0x09 || cp === 0x0A || cp === 0x0D || cp === 0xA0) {
        out += " ";
      } else if (PDF_SMART_PUNCT_FALLBACK[ch] !== undefined) {
        out += PDF_SMART_PUNCT_FALLBACK[ch];
        transliteratedOnlyCount++;
      } else if (PDF_CYRILLIC_GREEK_FALLBACK[ch] !== undefined) {
        out += PDF_CYRILLIC_GREEK_FALLBACK[ch];
        transliteratedOnlyCount++;
      } else {
        out += "[" + formatUnicodeHex(cp) + "]";
        escapedCount++;
      }
    });

    return {
      text: out,
      untouchedCount: untouchedCount,
      transliteratedOnlyCount: transliteratedOnlyCount,
      escapedCount: escapedCount,
      transliteratedCharCount: transliteratedOnlyCount + escapedCount,
      modified: (transliteratedOnlyCount + escapedCount) > 0
    };
  }

  function analyzePdfTextFidelity(paragraphs) {
    var untouchedCount = 0;
    var transliteratedOnlyCount = 0;
    var escapedCount = 0;
    var list = Array.isArray(paragraphs) ? paragraphs : [];
    for (var i = 0; i < list.length; i++) {
      var st = toPdfSafeTextWithStats(list[i]);
      untouchedCount += st.untouchedCount;
      transliteratedOnlyCount += st.transliteratedOnlyCount;
      escapedCount += st.escapedCount;
    }
    return {
      untouchedCount: untouchedCount,
      transliteratedOnlyCount: transliteratedOnlyCount,
      escapedCount: escapedCount,
      transliteratedCharCount: transliteratedOnlyCount + escapedCount
    };
  }

  function toPdfSafeText(str) {
    return toPdfSafeTextWithStats(str).text;
  }

  function toPdfLatin1Bytes(str) {
    var safe = toPdfSafeText(str);
    var out = new Uint8Array(safe.length);
    for (var i = 0; i < safe.length; i++) {
      var code = safe.charCodeAt(i);
      out[i] = (code >= 0x09 && code <= 0xFF) ? code : 0x20;
    }
    return out;
  }

  function pdfEscapeLiteral(str) {
    var safe = toPdfSafeText(str);
    var out = "";
    for (var i = 0; i < safe.length; i++) {
      var ch = safe.charAt(i);
      if (ch === "\\" || ch === "(" || ch === ")") out += "\\" + ch;
      else out += ch;
    }
    return out;
  }

  function wrapLines(text, maxWidth) {
    var norm = toPdfSafeText(text).replace(/\s+/g, " ").trim();
    if (!norm) return [];
    var words = norm.split(" ");
    var lines = [];
    var current = "";
    for (var i = 0; i < words.length; i++) {
      var w = words[i];
      if (!current) {
        while (w.length > maxWidth) {
          lines.push(w.slice(0, maxWidth));
          w = w.slice(maxWidth);
        }
        current = w;
      } else if (current.length + 1 + w.length <= maxWidth) {
        current += " " + w;
      } else {
        lines.push(current);
        while (w.length > maxWidth) {
          lines.push(w.slice(0, maxWidth));
          w = w.slice(maxWidth);
        }
        current = w;
      }
    }
    if (current) lines.push(current);
    return lines;
  }

  function buildPdfBytes(doc) {
    var lines = [
      ["F2", doc.title, 16],
      ["F1", "Source: " + doc.relativePath + " | Size: " + formatBytes(doc.sizeBytes) + " | VergeDocs Publisher Rescue (Browser Text Recovery)", 9]
    ];

    var mediaKeys = Object.keys(doc.mediaCounts || {});
    if (mediaKeys.length) {
      var mediaDesc = mediaKeys.sort().map(function (k) { return k + ": " + doc.mediaCounts[k]; }).join(", ");
      lines.push(["F1", "Embedded media counted (not visually rendered in browser mode): " + mediaDesc, 9]);
    }
    var pdfFidelity = (typeof doc.transliteratedCharCount === "number")
      ? {
          transliteratedCharCount: doc.transliteratedCharCount,
          transliteratedOnlyCount: doc.pdfTransliteratedOnlyCount || 0,
          escapedCount: doc.pdfEscapedCharCount || 0,
          untouchedCount: doc.untouchedPdfCharCount || 0
        }
      : analyzePdfTextFidelity(doc.paragraphs);

    if (pdfFidelity.transliteratedCharCount > 0 || doc.nonLatinDetected) {
      var nlBanner =
        "WINANSI TRANSLITERATION WARNING (Browser PDF): " + pdfFidelity.transliteratedCharCount +
        " non-WinAnsi Unicode character(s) (" + pdfFidelity.transliteratedOnlyCount + " transliterated to ASCII/Latin, " +
        pdfFidelity.escapedCount + " escaped as [U+XXXXX]) could not render natively in Helvetica Latin-1 PDF" +
        (doc.nonLatinScripts && doc.nonLatinScripts.length ? (" [" + doc.nonLatinScripts.join(", ") + "]") : "") +
        ". Paragraphs tagged [WinAnsi fallback] differ from untouched original UTF-16 text (preserved verbatim in UTF-8 DOCX/PPTX or Windows Desktop PDF).";
      var nlWrapped = wrapLines(nlBanner, 90);
      for (var nl = 0; nl < nlWrapped.length; nl++) lines.push(["F1", nlWrapped[nl], 8]);
    }
    if ((doc.truncatedStreams && doc.truncatedStreams.length) || doc.paragraphsTruncated || (doc.droppedCharCount || 0) > 0) {
      var lossParts = [];
      if ((doc.droppedCharCount || 0) > 0) lossParts.push(doc.droppedCharCount + " unsupported source character(s) dropped");
      if (doc.paragraphsTruncated) lossParts.push("browser paragraph cap (" + MAX_EXTRACTED_PARAGRAPHS + ") reached");
      if (doc.truncatedStreams && doc.truncatedStreams.length) lossParts.push(doc.truncatedStreams.length + " OLE2 stream(s) truncated");
      var trWrapped = wrapLines("COMPLETENESS / LOSS NOTICE: " + lossParts.join("; ") + ". Use Windows Desktop App for full archive export.", 90);
      for (var tr = 0; tr < trWrapped.length; tr++) lines.push(["F1", trWrapped[tr], 8]);
    }
    lines.push(["F1", new Array(87).join("-"), 9]);

    for (var p = 0; p < doc.paragraphs.length; p++) {
      var pStat = toPdfSafeTextWithStats(doc.paragraphs[p]);
      var renderText = pStat.modified
        ? (pStat.text + " [WinAnsi fallback: " + pStat.transliteratedCharCount + " non-WinAnsi char(s) altered; original UTF-16 preserved in DOCX/PPTX]")
        : pStat.text;
      var wrapped = wrapLines(renderText, 84);
      for (var wl = 0; wl < wrapped.length; wl++) {
        lines.push(["F1", wrapped[wl], 11]);
      }
      lines.push(["F1", "", 6]);
    }

    /* Paginate across US Letter (612 x 792 pt) */
    var pageStreams = [];
    var curOps = [];
    var y = 740;
    for (var i = 0; i < lines.length; i++) {
      var fontKey = lines[i][0];
      var textLine = lines[i][1];
      var fontSize = lines[i][2];
      var step = fontSize + 5;
      if (y - step < 56 && curOps.length) {
        pageStreams.push(toPdfLatin1Bytes(curOps.join("\n")));
        curOps = [];
        y = 740;
      }
      if (textLine) {
        curOps.push("BT /" + fontKey + " " + fontSize + " Tf 54 " + y + " Td (" + pdfEscapeLiteral(textLine) + ") Tj ET");
      }
      y -= step;
    }
    if (curOps.length || !pageStreams.length) {
      pageStreams.push(toPdfLatin1Bytes(curOps.join("\n")));
    }

    var objects = {};
    objects[3] = encodeAsciiBytes("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>");
    objects[4] = encodeAsciiBytes("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>");

    var pageObjIds = [];
    var nextId = 5;
    for (var pg = 0; pg < pageStreams.length; pg++) {
      var contentId = nextId;
      var pageId = nextId + 1;
      nextId += 2;
      var sBytes = pageStreams[pg];
      objects[contentId] = concatByteArrays([
        encodeAsciiBytes("<< /Length " + sBytes.length + " >>\nstream\n"),
        sBytes,
        encodeAsciiBytes("\nendstream")
      ]);
      objects[pageId] = encodeAsciiBytes(
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents " + contentId + " 0 R >>"
      );
      pageObjIds.push(pageId);
    }

    var kidsStr = pageObjIds.map(function (id) { return id + " 0 R"; }).join(" ");
    objects[2] = encodeAsciiBytes("<< /Type /Pages /Kids [" + kidsStr + "] /Count " + pageObjIds.length + " >>");
    objects[1] = encodeAsciiBytes("<< /Type /Catalog /Pages 2 0 R >>");

    var maxId = nextId - 1;
    var chunks = [
      new Uint8Array([0x25, 0x50, 0x44, 0x46, 0x2D, 0x31, 0x2E, 0x34, 0x0A, 0x25, 0xE2, 0xE3, 0xCF, 0xD3, 0x0A])
    ];
    var bytePos = chunks[0].length;
    var offsets = {};

    for (var oid = 1; oid <= maxId; oid++) {
      offsets[oid] = bytePos;
      var head = encodeAsciiBytes(oid + " 0 obj\n");
      var body = objects[oid];
      var tail = encodeAsciiBytes("\nendobj\n");
      chunks.push(head, body, tail);
      bytePos += head.length + body.length + tail.length;
    }

    var xrefPos = bytePos;
    var xrefLines = ["xref\n0 " + (maxId + 1) + "\n0000000000 65535 f \n"];
    for (var xid = 1; xid <= maxId; xid++) {
      var padded = String(offsets[xid]);
      while (padded.length < 10) padded = "0" + padded;
      xrefLines.push(padded + " 00000 n \n");
    }
    xrefLines.push(
      "trailer\n<< /Size " + (maxId + 1) + " /Root 1 0 R >>\nstartxref\n" + xrefPos + "\n%%EOF\n"
    );
    chunks.push(encodeAsciiBytes(xrefLines.join("")));
    return concatByteArrays(chunks);
  }

  function buildDocxBytes(doc) {
    var contentTypes =
      '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
      '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">' +
      '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>' +
      '<Default Extension="xml" ContentType="application/xml"/>' +
      '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>' +
      '</Types>';

    var rootRels =
      '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
      '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
      '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>' +
      '</Relationships>';

    var docRels =
      '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
      '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"/>';

    var paraParts = [
      '<w:p><w:r><w:rPr><w:b/><w:sz w:val="32"/></w:rPr><w:t xml:space="preserve">' + escXml(doc.title) + '</w:t></w:r></w:p>',
      '<w:p><w:r><w:rPr><w:i/><w:sz w:val="18"/></w:rPr><w:t xml:space="preserve">' +
        escXml("Source: " + doc.relativePath + " (" + formatBytes(doc.sizeBytes) + ") -- Browser Text Recovery by VergeDocs Publisher Rescue") +
      '</w:t></w:r></w:p>'
    ];

    var mediaKeys = Object.keys(doc.mediaCounts || {});
    if (mediaKeys.length) {
      var mediaDesc = mediaKeys.sort().map(function (k) { return k + ": " + doc.mediaCounts[k]; }).join(", ");
      paraParts.push('<w:p><w:r><w:t xml:space="preserve">' + escXml("Embedded media assets counted (use Windows Desktop App for visual layout & images): " + mediaDesc) + '</w:t></w:r></w:p>');
    }
    if ((doc.transliteratedCharCount || 0) > 0) {
      paraParts.push('<w:p><w:r><w:t xml:space="preserve">' + escXml("UTF-8 Fidelity Note: All " + doc.transliteratedCharCount + " non-WinAnsi Unicode character(s) are preserved verbatim as untouched UTF-8 in this DOCX (unlike WinAnsi-transliterated Browser PDF).") + '</w:t></w:r></w:p>');
    }
    if ((doc.droppedCharCount || 0) > 0 || doc.paragraphsTruncated || (doc.truncatedStreams && doc.truncatedStreams.length)) {
      paraParts.push('<w:p><w:r><w:t xml:space="preserve">' + escXml("Completeness Notice: " + (doc.droppedCharCount || 0) + " unsupported source character(s) dropped; use the Windows Desktop App for complete archive conversion.") + '</w:t></w:r></w:p>');
    }

    for (var i = 0; i < doc.paragraphs.length; i++) {
      paraParts.push('<w:p><w:r><w:t xml:space="preserve">' + escXml(doc.paragraphs[i]) + '</w:t></w:r></w:p>');
    }

    var documentXml =
      '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
      '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">' +
      '<w:body>' + paraParts.join("") + '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/></w:sectPr></w:body></w:document>';

    return buildPkzip([
      { name: "[Content_Types].xml", data: encodeUtf8(contentTypes) },
      { name: "_rels/.rels", data: encodeUtf8(rootRels) },
      { name: "word/_rels/document.xml.rels", data: encodeUtf8(docRels) },
      { name: "word/document.xml", data: encodeUtf8(documentXml) }
    ]);
  }

  function buildPptxBytes(doc) {
    var slidesContent = [];
    var chunkSize = 6;
    for (var i = 0; i < doc.paragraphs.length; i += chunkSize) {
      slidesContent.push(doc.paragraphs.slice(i, i + chunkSize));
    }
    if (!slidesContent.length) {
      slidesContent.push(["Extracted offline from " + doc.relativePath]);
    }

    var slideOverrides = slidesContent.map(function (_, idx) {
      return '<Override PartName="/ppt/slides/slide' + (idx + 1) + '.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>';
    }).join("");

    var contentTypes =
      '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
      '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">' +
      '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>' +
      '<Default Extension="xml" ContentType="application/xml"/>' +
      '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>' +
      '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>' +
      '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>' +
      '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>' +
      slideOverrides +
      '</Types>';

    var rootRels =
      '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
      '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
      '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>' +
      '</Relationships>';

    var presRelsItems =
      '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>' +
      slidesContent.map(function (_, idx) {
        return '<Relationship Id="rId' + (idx + 2) + '" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide' + (idx + 1) + '.xml"/>';
      }).join("");

    var presRels =
      '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
      '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
      presRelsItems +
      '</Relationships>';

    var sldIdList = slidesContent.map(function (_, idx) {
      return '<p:sldId id="' + (256 + idx) + '" r:id="rId' + (idx + 2) + '"/>';
    }).join("");

    var presentationXml =
      '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
      '<p:presentation xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" ' +
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" ' +
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">' +
      '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>' +
      '<p:sldIdLst>' + sldIdList + '</p:sldIdLst>' +
      '<p:sldSz cx="12192000" cy="6858000" type="screen16x9"/>' +
      '<p:notesSz cx="6858000" cy="9144000"/>' +
      '</p:presentation>';

    var slideMasterXml =
      '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
      '<p:sldMaster xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" ' +
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" ' +
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">' +
      '<p:cSld>' +
      '<p:bg><p:bgPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>' +
      '<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree>' +
      '</p:cSld>' +
      '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" ' +
      'accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>' +
      '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>' +
      '</p:sldMaster>';

    var slideMasterRels =
      '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
      '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
      '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>' +
      '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>' +
      '</Relationships>';

    var slideLayoutXml =
      '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
      '<p:sldLayout xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" ' +
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" ' +
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" type="blank" preserve="1">' +
      '<p:cSld name="Blank"><p:spTree>' +
      '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>' +
      '</p:spTree></p:cSld>' +
      '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>' +
      '</p:sldLayout>';

    var slideLayoutRels =
      '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
      '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
      '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/>' +
      '</Relationships>';

    var themeXml =
      '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
      '<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="VergeDocs Theme">' +
      '<a:themeElements>' +
      '<a:clrScheme name="VergeDocs">' +
      '<a:dk1><a:srgbClr val="081B14"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1>' +
      '<a:dk2><a:srgbClr val="103226"/></a:dk2><a:lt2><a:srgbClr val="F6F8F7"/></a:lt2>' +
      '<a:accent1><a:srgbClr val="2E5A44"/></a:accent1><a:accent2><a:srgbClr val="34D399"/></a:accent2>' +
      '<a:accent3><a:srgbClr val="465750"/></a:accent3><a:accent4><a:srgbClr val="667871"/></a:accent4>' +
      '<a:accent5><a:srgbClr val="059669"/></a:accent5><a:accent6><a:srgbClr val="D4DCE0"/></a:accent6>' +
      '<a:hlink><a:srgbClr val="2E5A44"/></a:hlink><a:folHlink><a:srgbClr val="103226"/></a:folHlink>' +
      '</a:clrScheme>' +
      '<a:fontScheme name="VergeDocs">' +
      '<a:majorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:majorFont>' +
      '<a:minorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont>' +
      '</a:fontScheme>' +
      '<a:fmtScheme name="VergeDocs">' +
      '<a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst>' +
      '<a:lnStyleLst><a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln><a:ln w="19050"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln><a:ln w="28575"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst>' +
      '<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>' +
      '<a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:bgFillStyleLst>' +
      '</a:fmtScheme>' +
      '</a:themeElements>' +
      '</a:theme>';

    var slideToLayoutRels =
      '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
      '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
      '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>' +
      '</Relationships>';

    var zipEntries = [
      { name: "[Content_Types].xml", data: encodeUtf8(contentTypes) },
      { name: "_rels/.rels", data: encodeUtf8(rootRels) },
      { name: "ppt/_rels/presentation.xml.rels", data: encodeUtf8(presRels) },
      { name: "ppt/presentation.xml", data: encodeUtf8(presentationXml) },
      { name: "ppt/slideMasters/slideMaster1.xml", data: encodeUtf8(slideMasterXml) },
      { name: "ppt/slideMasters/_rels/slideMaster1.xml.rels", data: encodeUtf8(slideMasterRels) },
      { name: "ppt/slideLayouts/slideLayout1.xml", data: encodeUtf8(slideLayoutXml) },
      { name: "ppt/slideLayouts/_rels/slideLayout1.xml.rels", data: encodeUtf8(slideLayoutRels) },
      { name: "ppt/theme/theme1.xml", data: encodeUtf8(themeXml) }
    ];

    for (var s = 0; s < slidesContent.length; s++) {
      var idx = s + 1;
      var heading = idx === 1 ? doc.title : (doc.title + " (Slide " + idx + ")");
      var bodyParas = slidesContent[s].map(function (line) {
        return '<a:p><a:r><a:rPr lang="en-US" sz="1600"/><a:t>' + escXml(line) + '</a:t></a:r></a:p>';
      }).join("");

      var slideXml =
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
        '<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" ' +
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" ' +
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">' +
        '<p:cSld><p:spTree>' +
        '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>' +
        '<p:grpSpPr/>' +
        '<p:sp>' +
        '<p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>' +
        '<p:spPr><a:xfrm><a:off x="457200" y="365760"/><a:ext cx="11277600" cy="914400"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>' +
        '<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="2800" b="1"/><a:t>' + escXml(heading) + '</a:t></a:r></a:p></p:txBody>' +
        '</p:sp>' +
        '<p:sp>' +
        '<p:nvSpPr><p:cNvPr id="3" name="Content"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>' +
        '<p:spPr><a:xfrm><a:off x="457200" y="1371600"/><a:ext cx="11277600" cy="4937760"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>' +
        '<p:txBody><a:bodyPr wrap="square"/><a:lstStyle/>' + bodyParas + '</p:txBody>' +
        '</p:sp>' +
        '</p:spTree></p:cSld>' +
        '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>' +
        '</p:sld>';

      zipEntries.push({ name: "ppt/slides/slide" + idx + ".xml", data: encodeUtf8(slideXml) });
      zipEntries.push({ name: "ppt/slides/_rels/slide" + idx + ".xml.rels", data: encodeUtf8(slideToLayoutRels) });
    }

    return buildPkzip(zipEntries);
  }

  /* =========================================================================
   * 6. FREE Oct 2026 MS Publisher EOL Migration Audit Report (.html & .csv)
   * ========================================================================= */
  function buildEolAuditCsvReport(items) {
    var headers = [
      "relative_path",
      "size_bytes",
      "ole2_status",
      "ole2_version",
      "stream_count",
      "estimated_pages",
      "word_count",
      "embedded_media",
      "image_only_detected",
      "truncated_streams",
      "dropped_char_count",
      "pdf_transliterated_char_count",
      "truncated",
      "complexity_score",
      "complexity_band",
      "migration_readiness",
      "notes"
    ];
    var lines = [headers.map(csvCell).join(",")];
    for (var i = 0; i < items.length; i++) {
      var it = items[i];
      var noteParts = [];
      if (!it.valid) {
        noteParts.push(it.errorDetail);
      } else {
        if (it.image_only_detected) noteParts.push("Image-only .pub (use Desktop LibreOffice mode)");
        if (it.truncatedStreams && it.truncatedStreams.length) noteParts.push("Truncated streams: " + it.truncatedStreams.length);
        if (it.paragraphsTruncated) noteParts.push("Paragraph cap reached");
        if ((it.droppedCharCount || 0) > 0) noteParts.push("Dropped source chars: " + it.droppedCharCount);
        if ((it.transliteratedCharCount || 0) > 0) {
          noteParts.push("PDF WinAnsi fallback chars: " + it.transliteratedCharCount + " (untouched UTF-16 preserved in DOCX/PPTX)");
        }
        if (it.nonLatinDetected) noteParts.push("Non-Latin scripts: " + (it.nonLatinScripts || []).join("/"));
        if (it.fontsDetected && it.fontsDetected.length) noteParts.push("Fonts: " + it.fontsDetected.join("; "));
        if (!noteParts.length) noteParts.push("Clean OLE2 container");
      }
      lines.push([
        it.relativePath,
        it.sizeBytes,
        it.status,
        it.oleVersion,
        it.streamNames.length,
        it.estimatedPages,
        it.wordCount,
        it.totalMedia,
        it.image_only_detected ? "true" : "false",
        it.truncatedStreams ? it.truncatedStreams.length : 0,
        it.droppedCharCount || 0,
        it.transliteratedCharCount || 0,
        it.truncated ? "true" : "false",
        it.complexityScore,
        it.complexityBand,
        it.migrationReadiness,
        noteParts.join(" | ")
      ].map(csvCell).join(","));
    }
    return lines.join("\r\n") + "\r\n";
  }

  function buildEolAuditHtmlReport(items) {
    var nowUtc = new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
    var totalFiles = items.length;
    var validFiles = 0;
    var rejectedFiles = 0;
    var totalBytes = 0;
    var totalPages = 0;
    var totalWords = 0;
    var totalMedia = 0;

    for (var i = 0; i < items.length; i++) {
      var it = items[i];
      totalBytes += it.sizeBytes;
      if (it.valid) {
        validFiles++;
        totalPages += it.estimatedPages;
        totalWords += it.wordCount;
        totalMedia += it.totalMedia;
      } else {
        rejectedFiles++;
      }
    }

    var rowsHtml = items.map(function (it) {
      var statusClass = it.valid ? "badge-ok" : "badge-fail";
      var scoreText = it.valid ? (it.complexityBand + " (" + it.complexityScore + "/100)") : "N/A";
      return [
        '<tr class="' + (it.valid ? "" : "row-fail") + '">',
          '<td><code>' + escHtml(it.relativePath) + '</code></td>',
          '<td>' + escHtml(formatBytes(it.sizeBytes)) + '</td>',
          '<td><span class="badge ' + statusClass + '">' + escHtml(it.status) + '</span></td>',
          '<td>' + escHtml(it.valid ? it.estimatedPages : 0) + '</td>',
          '<td>' + escHtml(it.valid ? it.wordCount.toLocaleString("en-US") : 0) + '</td>',
          '<td>' + escHtml(it.valid ? it.totalMedia : 0) + '</td>',
          '<td>' + escHtml(scoreText) + '</td>',
          '<td>' + escHtml(it.migrationReadiness) + '</td>',
        '</tr>'
      ].join("");
    }).join("\n");

    return [
      '<!DOCTYPE html>',
      '<html lang="en">',
      '<head>',
      '<meta charset="utf-8">',
      '<meta name="viewport" content="width=device-width, initial-scale=1">',
      '<title>Microsoft Publisher Oct 2026 EOL Migration Audit Report — VergeDocs</title>',
      '<style>',
      'body{margin:0;padding:32px 20px;background:#F6F8F7;color:#11231C;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;line-height:1.5;}',
      '.wrap{max-width:1120px;margin:0 auto;background:#FFFFFF;border:1px solid #D4DFDA;border-radius:14px;overflow:hidden;box-shadow:0 8px 24px rgba(8,27,20,.06);}',
      '.hero{background:#081B14;color:#F6F8F7;padding:28px 32px;}',
      '.eyebrow{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:#34D399;margin-bottom:8px;display:block;}',
      'h1{margin:0 0 8px;font-size:24px;line-height:1.25;}',
      '.sub{margin:0;color:#C5D3CD;font-size:14px;}',
      '.content{padding:28px 32px;}',
      '.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:14px;margin-bottom:24px;}',
      '.kpi{background:#F6F8F7;border:1px solid #D4DFDA;border-radius:10px;padding:14px 16px;}',
      '.kpi-lbl{display:block;font-size:11px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;text-transform:uppercase;color:#465750;margin-bottom:4px;}',
      '.kpi-val{display:block;font-size:22px;font-weight:700;color:#081B14;}',
      '.table-wrap{overflow-x:auto;border:1px solid #D4DFDA;border-radius:10px;}',
      'table{width:100%;border-collapse:collapse;font-size:13px;text-align:left;}',
      'th,td{padding:10px 12px;border-bottom:1px solid #E3EAE6;vertical-align:top;}',
      'th{background:#F6F8F7;color:#081B14;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:11px;text-transform:uppercase;letter-spacing:.04em;}',
      'tr.row-fail{background:#FFF6F6;}',
      'code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;word-break:break-all;}',
      '.badge{display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:600;white-space:nowrap;}',
      '.badge-ok{background:#E8F6EF;color:#0E5A3C;}',
      '.badge-fail{background:#FEECEC;color:#B42318;}',
      '.foot{padding:18px 32px;background:#F6F8F7;border-top:1px solid #D4DFDA;font-size:12px;color:#465750;display:flex;flex-wrap:wrap;justify-content:space-between;gap:10px;}',
      '@media print{body{background:#fff;padding:0;}.wrap{box-shadow:none;border:none;}}',
      '</style>',
      '</head>',
      '<body>',
      '<div class="wrap">',
        '<header class="hero">',
          '<span class="eyebrow">Oct 2026 Microsoft Publisher Retirement &middot; 100% Offline Audit</span>',
          '<h1>Microsoft Publisher Oct 2026 EOL Migration Audit Report</h1>',
          '<p class="sub">Generated locally in browser RAM on ' + escHtml(nowUtc) + ' &middot; 0 bytes uploaded to any cloud server.</p>',
        '</header>',
        '<div class="content">',
          '<div class="kpis">',
            '<div class="kpi"><span class="kpi-lbl">Files Scanned</span><span class="kpi-val">' + escHtml(totalFiles) + '</span></div>',
            '<div class="kpi"><span class="kpi-lbl">Valid .pub OLE2</span><span class="kpi-val">' + escHtml(validFiles) + '</span></div>',
            '<div class="kpi"><span class="kpi-lbl">Rejected / Invalid</span><span class="kpi-val">' + escHtml(rejectedFiles) + '</span></div>',
            '<div class="kpi"><span class="kpi-lbl">Total Archive Size</span><span class="kpi-val">' + escHtml(formatBytes(totalBytes)) + '</span></div>',
            '<div class="kpi"><span class="kpi-lbl">Est. Pages</span><span class="kpi-val">' + escHtml(totalPages.toLocaleString("en-US")) + '</span></div>',
            '<div class="kpi"><span class="kpi-lbl">Total Words</span><span class="kpi-val">' + escHtml(totalWords.toLocaleString("en-US")) + '</span></div>',
            '<div class="kpi"><span class="kpi-lbl">Embedded Media</span><span class="kpi-val">' + escHtml(totalMedia) + '</span></div>',
          '</div>',
          '<div class="table-wrap">',
            '<table>',
              '<thead><tr>',
                '<th>File Path</th><th>Size</th><th>OLE2 Status</th><th>Est. Pages</th><th>Words</th><th>Media</th><th>Complexity</th><th>Migration Readiness</th>',
              '</tr></thead>',
              '<tbody>',
                rowsHtml,
              '</tbody>',
            '</table>',
          '</div>',
        '</div>',
        '<footer class="foot">',
          '<span>&copy; 2026 VergeDocs &mdash; Publisher Rescue Offline Bulk Migration</span>',
          '<span>https://vergedocs.com/tools/publisher-rescue/</span>',
        '</footer>',
      '</div>',
      '</body>',
      '</html>'
    ].join("\n");
  }

  /* =========================================================================
   * 7. Built-In Realistic 5-File Synthetic .pub Archive (1-Click Demo)
   * ========================================================================= */
  function buildSamplePubArchive() {
    var samples = [
      {
        relativePath: "2026-Archive/Bulletins/sunday_bulletin_oct2026.pub",
        story: [
          "COMMUNITY FELLOWSHIP WEEKLY BULLETIN -- OCTOBER 2026",
          "Welcome & Announcements: Autumn food pantry drive runs through November 15. Drop non-perishable items at the North Atrium.",
          "Service Order: Prelude in G Major, Community Call to Worship, Youth Choir Anthem, and Benediction.",
          "PAGES=4"
        ],
        contents: [
          "Publisher Layout: Letter Bi-Fold Bulletin",
          "Fonts: Georgia, Calibri",
          "Master Page A: Two-column worship order with calendar sidebar"
        ],
        includeJpeg: true,
        includePng: true
      },
      {
        relativePath: "2026-Archive/Brochures/municipal_parks_brochure.pub",
        story: [
          "SPRING & SUMMER MUNICIPAL PARKS GUIDE (TRI-FOLD BROCHURE)",
          "Regional trail maintenance schedules, community center hours, and seasonal aquatic facility openings across all six park districts.",
          "Facility Rental Policies: Pavilion reservations open 90 days in advance. Submit group permit applications to parks@civic-ops.example.",
          "October 2026 Publisher EOL Notice: Legacy .pub templates archived cleanly to PDF, DOCX, and PPTX.",
          "PAGES=2"
        ],
        contents: [
          "Publisher Layout: Letter Tri-Fold Brochure",
          "Fonts: Trebuchet MS, Cambria",
          "Master Layout B: Trailhead map & contact footer block"
        ],
        includeJpeg: true,
        includePng: false
      },
      {
        relativePath: "2026-Archive/Flyers/fall_fundraiser_flyer.pub",
        story: [
          "ANNUAL HARVEST BENEFIT GALA & SILENT AUCTION",
          "Saturday, October 24, 2026 at 6:00 PM -- Civic Heritage Hall, Main Ballroom.",
          "Proceeds fund neighborhood literacy scholarships and after-school STEM lab equipment.",
          "RSVP online or contact events@nonprofit-demo.example for table sponsorships.",
          "PAGES=1"
        ],
        contents: [
          "Publisher Layout: 8.5 x 11 Full-Bleed Flyer",
          "Fonts: Century Gothic, Garamond"
        ],
        includeJpeg: false,
        includePng: true
      },
      {
        relativePath: "2026-Archive/Newsletters/donor_quarterly_q3.pub",
        story: [
          "QUARTERLY IMPACT NEWSLETTER -- Q3 2026 EDITION",
          "Executive Director Note: Thank you to our 420 sustaining members who powered summer youth mentorship across twelve schools.",
          "Financial Stewardship Summary: 89% of donor contributions directed straight to community programs.",
          "Upcoming Milestones: Winter coat distribution opens December 1; volunteer orientation begins November 12.",
          "PAGES=6"
        ],
        contents: [
          "Publisher Layout: 6-Page Multi-Column Newsletter",
          "Fonts: Book Antiqua, Calibri"
        ],
        includeJpeg: true,
        includePng: true
      },
      {
        relativePath: "2026-Archive/Templates/school_calendar_2026.pub",
        story: [
          "WESTRIDGE ACADEMY ACADEMIC CALENDAR 2026-2027",
          "Key Dates: Fall Parent-Teacher Conferences Oct 15-16, Winter Break Dec 21-Jan 4, Spring Showcase Apr 18.",
          "Emergency Weather Closures: Families receive SMS and email alerts by 6:00 AM.",
          "PAGES=2"
        ],
        contents: [
          "Publisher Layout: Landscape Wall Calendar Grid",
          "Fonts: Segoe UI, Verdana"
        ],
        includeJpeg: false,
        includePng: false
      }
    ];

    return samples.map(function (spec) {
      var mediaBuf = new Uint8Array(160);
      if (spec.includeJpeg) {
        mediaBuf.set([0xFF, 0xD8, 0xFF, 0xE0, 0x00, 0x10, 0x4A, 0x46, 0x49, 0x46], 12);
      }
      if (spec.includePng) {
        mediaBuf.set([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 0x00, 0x00, 0x00, 0x0D, 0x49, 0x48, 0x44, 0x52], 72);
      }

      var oleBytes = buildSyntheticOle2([
        { name: "Quill", data: encodeUtf16LeBytes(spec.story.join("\0\0")) },
        { name: "Contents", data: encodeUtf16LeBytes(spec.contents.join("\0\0")) },
        { name: "EscherStm", data: encodeUtf8("ESCHER_PUB_LAYOUT_FRAMES") },
        { name: "EscherDelayStm", data: mediaBuf },
        { name: "CompObj", data: encodeUtf8("Microsoft Publisher 16.0 Document") }
      ]);

      return {
        relativePath: spec.relativePath,
        bytes: oleBytes
      };
    });
  }

  /* =========================================================================
   * 8. Browser-Native WebCrypto Ed25519 Offline License Verifier (vd_pub_v1)
   * ========================================================================= */
  function b64urlToBytes(segment) {
    if (typeof segment !== "string" || !segment || !/^[A-Za-z0-9_-]+$/.test(segment)) {
      throw new Error("Invalid base64url segment.");
    }
    var b64 = segment.replace(/-/g, "+").replace(/_/g, "/");
    var pad = (4 - (b64.length % 4)) % 4;
    if (pad) b64 += new Array(pad + 1).join("=");
    var bin = atob(b64);
    var out = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i) & 0xFF;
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

  function verifyPubLicenseOffline(token) {
    return Promise.resolve().then(function () {
      if (typeof token !== "string" || !token.trim()) {
        return { valid: false, code: "license_missing", message: "Paste a vd_pub_v1 license key to unlock." };
      }
      var trimmed = token.trim();
      var parts = trimmed.split(".");
      if (parts.length !== 3 || parts[0] !== LICENSE_PUB_PREFIX) {
        return {
          valid: false,
          code: "license_malformed",
          message: "Invalid license key format. Expected vd_pub_v1.<payload>.<signature>."
        };
      }

      var prefix = parts[0];
      var payloadB64 = parts[1];
      var sigB64 = parts[2];

      if (typeof crypto === "undefined" || !crypto.subtle || typeof crypto.subtle.importKey !== "function") {
        return {
          valid: false,
          code: "webcrypto_unavailable",
          message: "Browser WebCrypto API requires HTTPS (Chrome 137+, Edge 137+, Firefox 129+, or Safari 17+). Open on https://vergedocs.com or use the offline Windows Desktop installer."
        };
      }

      var pubKeyBytes;
      var sigBytes;
      var payloadBytes;
      try {
        pubKeyBytes = b64urlToBytes(LICENSE_PUB_PUBLIC_KEY_B64URL);
        sigBytes = b64urlToBytes(sigB64);
        payloadBytes = b64urlToBytes(payloadB64);
      } catch (_) {
        return { valid: false, code: "license_malformed", message: "License key contains invalid base64url characters." };
      }

      if (pubKeyBytes.length !== 32 || sigBytes.length !== 64) {
        return { valid: false, code: "license_malformed", message: "Invalid Ed25519 public key or signature length." };
      }

      var signingInput = encodeAsciiBytes(prefix + "." + payloadB64);
      return crypto.subtle.importKey("raw", pubKeyBytes, { name: "Ed25519" }, false, ["verify"])
        .then(function (cryptoKey) {
          return crypto.subtle.verify("Ed25519", cryptoKey, sigBytes, signingInput);
        })
        .then(function (sigOk) {
          if (!sigOk) {
            return {
              valid: false,
              code: "license_invalid_signature",
              message: "Offline Ed25519 signature verification failed — key is forged, tampered, or untrusted."
            };
          }

          var payload;
          try {
            payload = JSON.parse(decodeUtf8Strict(payloadBytes));
          } catch (_) {
            return { valid: false, code: "license_malformed", message: "License payload JSON could not be decoded." };
          }
          if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
            return { valid: false, code: "license_malformed", message: "License payload must be a JSON object." };
          }

          var product = String(payload.product || "").trim();
          if (product !== LICENSE_PUB_PRODUCT_ID) {
            return {
              valid: false,
              code: "license_wrong_product",
              message: "License key is for product '" + (product || "unknown") + "', not 'publisher-rescue'."
            };
          }

          var tier = String(payload.tier || "").trim().toLowerCase();
          if (!LICENSE_PUB_VALID_TIERS[tier]) {
            return {
              valid: false,
              code: "license_malformed",
              message: "License tier must be one of solo, team, or agency."
            };
          }

          var holder = String(payload.holder || payload.org || "").trim();
          if (!holder) {
            return {
              valid: false,
              code: "license_malformed",
              message: "License payload is missing a valid holder/org name."
            };
          }

          var issuedMs = parseStrictIsoMs(payload.issued_at);
          if (isNaN(issuedMs)) {
            return { valid: false, code: "license_malformed", message: "License payload has an invalid issued_at timestamp." };
          }
          var nowMs = Date.now();
          if (nowMs + LICENSE_CLOCK_SKEW_MS < issuedMs) {
            return { valid: false, code: "license_not_yet_valid", message: "License is not yet valid on this device clock." };
          }

          var expiresAt = payload.expires_at == null ? null : String(payload.expires_at).trim();
          if (expiresAt) {
            var expMs = parseStrictIsoMs(expiresAt);
            if (isNaN(expMs) || expMs <= issuedMs) {
              return { valid: false, code: "license_malformed", message: "License payload has an invalid expires_at timestamp." };
            }
            if (nowMs >= expMs) {
              return { valid: false, code: "license_expired", message: "License key has expired. Contact support@vergedocs.com." };
            }
          }

          return {
            valid: true,
            code: "ok",
            token: trimmed,
            claims: {
              product: product,
              tier: tier,
              tierLabel: LICENSE_PUB_VALID_TIERS[tier],
              holder: holder,
              org: String(payload.org || holder).trim(),
              email: String(payload.email || "").trim(),
              licenseId: String(payload.license_id || "").trim(),
              seats: typeof payload.seats === "number" ? payload.seats : 1,
              issuedAt: String(payload.issued_at || ""),
              expiresAt: expiresAt,
              perpetual: !expiresAt
            }
          };
        })
        .catch(function (err) {
          return {
            valid: false,
            code: "webcrypto_error",
            message: "Browser Ed25519 verification unavailable (" + (err && err.message ? err.message : "unsupported browser") + "). Requires Chrome 137+, Edge 137+, Firefox 129+, or Safari 17+ — or use the offline Windows Desktop installer."
          };
        });
    });
  }

  function probeWebCryptoEd25519() {
    return Promise.resolve().then(function () {
      if (typeof crypto === "undefined" || !crypto.subtle || typeof crypto.subtle.importKey !== "function" || typeof crypto.subtle.verify !== "function") {
        return {
          supported: false,
          reason: "WebCrypto SubtleCrypto API unavailable (requires HTTPS and Chrome 137+, Edge 137+, Firefox 129+, or Safari 17+)."
        };
      }
      var pubKeyBytes;
      try {
        pubKeyBytes = b64urlToBytes(LICENSE_PUB_PUBLIC_KEY_B64URL);
      } catch (e) {
        return { supported: false, reason: "Invalid verification key encoding." };
      }
      var probeSig = new Uint8Array(64);
      var probeMsg = encodeAsciiBytes("vergedocs-ed25519-probe");
      return crypto.subtle.importKey("raw", pubKeyBytes, { name: "Ed25519" }, false, ["verify"])
        .then(function (cryptoKey) {
          return crypto.subtle.verify("Ed25519", cryptoKey, probeSig, probeMsg);
        })
        .then(function () {
          return { supported: true, reason: "" };
        })
        .catch(function (err) {
          return {
            supported: false,
            reason: (err && err.message) ? err.message : "Native Ed25519 WebCrypto not supported in this browser version."
          };
        });
    });
  }

  function savePubLicenseToken(token) {
    try { localStorage.setItem(LICENSE_PUB_STORAGE_KEY, token); } catch (_) {}
  }

  function loadSavedPubLicenseToken() {
    try { return localStorage.getItem(LICENSE_PUB_STORAGE_KEY) || ""; } catch (_) { return ""; }
  }

  function clearSavedPubLicenseToken() {
    try { localStorage.removeItem(LICENSE_PUB_STORAGE_KEY); } catch (_) {}
  }

  /* =========================================================================
   * 9. Interactive UI Controller (Multi-File + Folder Auditor + Text Recovery)
   * ========================================================================= */
  function readFileAsUint8Array(file) {
    return new Promise(function (resolve, reject) {
      var rd = new FileReader();
      rd.onload = function () {
        resolve(new Uint8Array(rd.result || new ArrayBuffer(0)));
      };
      rd.onerror = function () {
        reject(new Error("Browser FileReader I/O error"));
      };
      rd.readAsArrayBuffer(file);
    });
  }

  function mapWithConcurrency(items, limit, workerFn, shouldAbortFn) {
    return new Promise(function (resolve) {
      var total = items.length;
      if (total === 0) {
        resolve({ aborted: false, results: [] });
        return;
      }
      var results = new Array(total);
      var nextIdx = 0;
      var completed = 0;
      var aborted = false;
      var workerCount = Math.max(1, Math.min(limit, total));
      var finishedWorkers = 0;

      function runWorker() {
        function step() {
          if (aborted || (shouldAbortFn && shouldAbortFn())) {
            aborted = true;
            finishedWorkers++;
            if (finishedWorkers === workerCount) resolve({ aborted: true, results: [] });
            return;
          }
          if (nextIdx >= total) {
            finishedWorkers++;
            if (finishedWorkers === workerCount) {
              resolve({ aborted: aborted, results: aborted ? [] : results });
            }
            return;
          }
          var myIdx = nextIdx++;
          Promise.resolve(workerFn(items[myIdx], myIdx)).then(function (res) {
            if (aborted || (shouldAbortFn && shouldAbortFn())) {
              aborted = true;
            } else {
              results[myIdx] = res;
              completed++;
            }
            step();
          });
        }
        step();
      }

      for (var w = 0; w < workerCount; w++) runWorker();
    });
  }

  function initPubBrowserEngine() {
    var root = document.querySelector("[data-pub-browser-engine]");
    if (!root) return;

    var dropEl = root.querySelector("[data-pub-drop]");
    var fileStatus = root.querySelector("[data-pub-file-status]");
    var sampleBtn = root.querySelector("[data-pub-sample]");
    var filesInput = root.querySelector("[data-pub-files]");
    var folderInput = root.querySelector("[data-pub-folder]");

    var webCryptoNotice = root.querySelector("[data-pub-webcrypto-notice]");
    var licBanner = root.querySelector("[data-pub-license-banner]");
    var licBadgeText = root.querySelector("[data-pub-license-badge-text]");
    var licClearBtn = root.querySelector("[data-pub-license-clear]");
    var licDetails = root.querySelector("[data-pub-license-details]");
    var licInput = root.querySelector("[data-pub-license-input]");
    var licApplyBtn = root.querySelector("[data-pub-license-apply]");
    var licMsg = root.querySelector("[data-pub-license-msg]");

    var kpiMount = root.querySelector("[data-pub-kpis]");
    var viewTabBtns = root.querySelectorAll("[data-pub-view-tab]");
    var panelInventory = root.querySelector('[data-pub-panel="inventory"]');
    var panelText = root.querySelector('[data-pub-panel="text"]');
    var panelStreams = root.querySelector('[data-pub-panel="streams"]');

    var inventoryTbody = root.querySelector("[data-pub-inventory-tbody]");
    var storyMount = root.querySelector("[data-pub-story]");
    var selectedFileLabel = root.querySelector("[data-pub-selected-label]");
    var streamsTbody = root.querySelector("[data-pub-streams-tbody]");

    var formatBtns = root.querySelectorAll("[data-pub-format]");
    var exportNotice = root.querySelector("[data-pub-export-notice]");
    var volumeQueueEl = root.querySelector("[data-pub-volume-queue]");
    var auditHtmlBtn = root.querySelector("[data-pub-download-audit-html]");
    var auditCsvBtn = root.querySelector("[data-pub-download-audit-csv]");
    var convertBtn = root.querySelector("[data-pub-convert-btn]");
    var unlockCta = root.querySelector("[data-pub-unlock-cta]");
    var timingEl = root.querySelector("[data-pub-timing]");

    var pubRequestId = 0;

    var state = {
      items: [],
      selectedIndex: 0,
      viewTab: "inventory",
      targetFormat: "pdf", /* "pdf" | "docx" | "pptx" | "all" */
      activeLicense: null,
      lastAuditMs: 0,
      loading: false,
      activeRequestId: 0,
      webCryptoSupported: true,
      exportQueue: null
    };

    function isLicensed() {
      return !!(state.activeLicense && state.activeLicense.valid);
    }

    function getValidItems() {
      return state.items.filter(function (it) { return it.valid; });
    }

    function setLicenseMessage(kind, text) {
      if (!licMsg) return;
      licMsg.className = "vd-w1-lic-msg" + (kind === "pass" ? " vd-w1-lic-msg--pass" : (kind === "fail" ? " vd-w1-lic-msg--fail" : ""));
      licMsg.textContent = text;
    }

    function setExportNotice(kind, text) {
      if (!exportNotice) return;
      if (!text) {
        exportNotice.hidden = true;
        exportNotice.textContent = "";
        return;
      }
      exportNotice.hidden = false;
      exportNotice.className = "vd-pub-notice" + (kind === "warn" ? " is-warn" : (kind === "ok" ? " is-ok" : ""));
      exportNotice.textContent = text;
    }

    function renderWebCryptoNotice(probeRes) {
      state.webCryptoSupported = !!(probeRes && probeRes.supported);
      if (!webCryptoNotice) return;
      if (state.webCryptoSupported) {
        webCryptoNotice.hidden = true;
        webCryptoNotice.innerHTML = "";
        return;
      }
      webCryptoNotice.hidden = false;
      webCryptoNotice.className = "vd-pub-notice is-warn";
      webCryptoNotice.innerHTML =
        "<strong>Browser Ed25519 License Unlock Unsupported Here:</strong> " +
        "Your current browser cannot run native WebCrypto Ed25519 key verification (requires <strong>Chrome 137+, Edge 137+, Firefox 129+, or Safari 17+</strong> over HTTPS). " +
        "Free folder auditing still works in this tab. Before purchasing a license, upgrade your browser or use the " +
        '<a href="' + escHtml(DESKTOP_INSTALLER_URL) + '" style="color:inherit;text-decoration:underline;font-weight:700;">Offline Windows Desktop Installer (.exe)</a>, which verifies <code>vd_pub_v1</code> keys natively with zero browser dependency.';
    }

    function switchViewTab(target) {
      state.viewTab = target;
      viewTabBtns.forEach(function (btn) {
        var on = btn.getAttribute("data-pub-view-tab") === target;
        btn.classList.toggle("is-active", on);
        btn.setAttribute("aria-selected", on ? "true" : "false");
      });
      if (panelInventory) panelInventory.hidden = target !== "inventory";
      if (panelText) panelText.hidden = target !== "text";
      if (panelStreams) panelStreams.hidden = target !== "streams";
    }

    function unlockExports() {
      var count = getValidItems().length;
      window.VergeDocsOpenCheckout({
        slot: "publisher-rescue-solo-stripe",
        product: "VergeDocs Publisher Rescue — Solo",
        price: "$49 one-time",
        contextNote: "Unlocking " + count + " valid .pub files for DOCX/PPTX/ZIP export"
      });
    }

    function updateFormatControls() {
      var licensed = isLicensed();
      if (!licensed && state.targetFormat !== "pdf") {
        state.targetFormat = "pdf";
      }

      formatBtns.forEach(function (btn) {
        var fmt = btn.getAttribute("data-pub-format");
        var locked = !licensed && fmt !== "pdf";
        btn.classList.toggle("is-locked-cta", locked);
        var active = fmt === state.targetFormat;
        btn.classList.toggle("is-active", active);
        btn.setAttribute("aria-pressed", active ? "true" : "false");
      });
    }

    function updateActionButtons() {
      var licensed = isLicensed();
      var total = state.items.length;
      var validItems = getValidItems();
      var validCount = validItems.length;
      var isBusy = !!state.loading;

      if (auditHtmlBtn) auditHtmlBtn.disabled = isBusy || total === 0;
      if (auditCsvBtn) auditCsvBtn.disabled = isBusy || total === 0;

      if (convertBtn) {
        if (isBusy) {
          convertBtn.disabled = true;
          convertBtn.textContent = "Reading Archive...";
        } else if (validCount === 0) {
          convertBtn.disabled = true;
          convertBtn.textContent = "Recover Text & Download";
        } else if (!licensed) {
          var capped = Math.min(validCount, TRIAL_MAX_PDF_FILES);
          convertBtn.disabled = false;
          if (validCount > TRIAL_MAX_PDF_FILES) {
            convertBtn.textContent = "Recover Text: " + capped + " of " + validCount + " PDFs (Trial Batch)";
          } else {
            convertBtn.textContent = "Recover Text: " + capped + " PDF" + (capped > 1 ? "s (.zip)" : " (.pdf)");
          }
        } else {
          convertBtn.disabled = false;
          var fmtLabel = state.targetFormat === "all"
            ? "Text PDF + DOCX + PPTX (.zip)"
            : ("Text " + state.targetFormat.toUpperCase() + (validCount > 1 ? " (.zip)" : " (." + state.targetFormat + ")"));
          convertBtn.textContent = "Recover All " + validCount + " → " + fmtLabel;
        }
      }

      if (unlockCta) {
        unlockCta.hidden = licensed;
      }
    }

    function updateLicenseUi() {
      var licensed = isLicensed();
      if (licBanner) {
        licBanner.classList.toggle("is-unlocked", licensed);
        licBanner.setAttribute("data-license-state", licensed ? "licensed" : "trial");
      }
      if (licBadgeText) {
        if (licensed) {
          var c = state.activeLicense.claims;
          var expLabel = c.perpetual ? "Perpetual" : ("Expires " + c.expiresAt.slice(0, 10));
          licBadgeText.textContent = "Unlocked · " + c.tierLabel + " License (" + c.holder + " · " + expLabel + ") — Unlimited Browser Text Recovery (PDF/DOCX/PPTX ZIP) + Desktop Fixed-Layout Converter unlocked";
        } else {
          licBadgeText.textContent = "Free Browser Trial (Unlimited EOL Audit + 3 text-recovery PDFs per batch) — Paste a vd_pub_v1 license key to unlock unlimited bulk Text PDF/DOCX/PPTX ZIP export (same key unlocks Windows Desktop Fixed-Layout App)";
        }
      }
      if (licClearBtn) licClearBtn.hidden = !licensed;
      if (licInput && !licensed && !licInput.value) {
        licInput.value = "";
      }
      updateFormatControls();
      updateActionButtons();
    }

    function renderSelectedDetail() {
      var it = state.items[state.selectedIndex];
      if (!it) {
        if (selectedFileLabel) selectedFileLabel.textContent = state.loading ? "Reading selected archive..." : "No .pub file selected";
        if (storyMount) storyMount.innerHTML = '<p class="vd-w1-story-para">' + (state.loading ? "Auditing selected .pub files locally in browser RAM..." : "Load the sample archive or select local .pub files to preview recovered story text.") + "</p>";
        if (streamsTbody) streamsTbody.innerHTML = '<tr><td colspan="4">' + (state.loading ? "Reading OLE2 streams..." : "No OLE2 streams loaded.") + "</td></tr>";
        return;
      }

      if (selectedFileLabel) {
        selectedFileLabel.textContent = it.relativePath + " · " + formatBytes(it.sizeBytes) + (it.valid ? (" · CFBF v" + it.oleVersion) : (" · " + it.status));
      }

      if (storyMount) {
        if (!it.valid) {
          storyMount.innerHTML = [
            '<div class="vd-w1-audit-item vd-w1-audit-item--fail">',
              '<span class="vd-w1-status-pill vd-w1-status-pill--fail">INVALID .PUB</span>',
              '<div class="vd-w1-audit-text">',
                '<span class="vd-w1-audit-title">' + escHtml(it.status) + '</span>',
                '<span class="vd-w1-audit-detail">' + escHtml(it.errorDetail) + '</span>',
              '</div>',
            '</div>'
          ].join("");
        } else {
          var warnHtml = "";
          if (it.completenessWarnings && it.completenessWarnings.length) {
            warnHtml = it.completenessWarnings.map(function (w) {
              return '<div class="vd-pub-notice is-warn" style="margin-bottom:10px;">' + escHtml(w) + '</div>';
            }).join("");
          }
          var parasHtml = it.paragraphs.slice(0, 20).map(function (p) {
            return '<p class="vd-w1-story-para">' + escHtml(p) + '</p>';
          }).join("");
          storyMount.innerHTML = warnHtml + parasHtml;
        }
      }

      if (streamsTbody) {
        if (!it.entries.length) {
          streamsTbody.innerHTML = '<tr class="is-row-error"><td colspan="4">' + escHtml(it.status) + ' — no valid Microsoft Publisher OLE2 streams to display.</td></tr>';
        } else {
          streamsTbody.innerHTML = it.entries.map(function (entry) {
            return [
              '<tr>',
                '<td><code>' + escHtml(entry.path) + '</code></td>',
                '<td>' + escHtml(classifyPubStream(entry.path)) + '</td>',
                '<td><code>' + escHtml(entry.typeLabel) + '</code></td>',
                '<td><code>' + escHtml(formatBytes(entry.size)) + '</code></td>',
              '</tr>'
            ].join("");
          }).join("");
        }
      }
    }

    function renderAll() {
      var items = state.items;
      var total = items.length;
      var validItems = getValidItems();
      var validCount = validItems.length;
      var rejectedCount = total - validCount;
      var imageOnlyCount = 0;
      var totalBytes = 0;
      var totalPages = 0;
      var totalWords = 0;
      var totalMedia = 0;

      for (var i = 0; i < items.length; i++) {
        totalBytes += items[i].sizeBytes;
        if (items[i].valid) {
          totalPages += items[i].estimatedPages;
          totalWords += items[i].wordCount;
          totalMedia += items[i].totalMedia;
          if (items[i].image_only_detected) imageOnlyCount++;
        }
      }

      if (fileStatus && !state.loading) {
        if (!total) {
          fileStatus.textContent = "Ready — click Load Sample .pub Archive, choose files, or select a folder (browser cap: " + BROWSER_MAX_FILES.toLocaleString("en-US") + " files / 512 MB; larger archives use Desktop CLI)";
        } else {
          fileStatus.textContent = total + " file" + (total === 1 ? "" : "s") + " loaded (" + validCount + " valid .pub" + (imageOnlyCount ? (" · " + imageOnlyCount + " image-only") : "") + " · " + formatBytes(totalBytes) + ") — 0 bytes uploaded";
        }
      }

      if (kpiMount) {
        if (state.loading) {
          kpiMount.innerHTML = '<div class="vd-pub-notice" style="grid-column:1 / -1;">Reading and auditing selected archive locally in browser RAM (bounded concurrency: ' + FILE_READ_CONCURRENCY + ')...</div>';
        } else if (total > 0 && validCount === 0) {
          var firstErr = items[0];
          kpiMount.innerHTML = [
            '<div class="vd-w1-audit-item vd-w1-audit-item--fail" style="grid-column:1 / -1;">',
              '<span class="vd-w1-status-pill vd-w1-status-pill--fail">INVALID .PUB</span>',
              '<div class="vd-w1-audit-text">',
                '<span class="vd-w1-audit-title">' + escHtml(firstErr.status) + '</span>',
                '<span class="vd-w1-audit-detail">' + escHtml(firstErr.errorDetail) + '</span>',
              '</div>',
            '</div>'
          ].join("");
        } else {
          kpiMount.innerHTML = [
            '<div class="vd-w1-kpi">',
              '<span class="vd-w1-kpi-label">Files Audited</span>',
              '<span class="vd-w1-kpi-val">' + escHtml(total) + ' File' + (total === 1 ? '' : 's') + '</span>',
              '<span class="vd-w1-kpi-sub">' + escHtml(formatBytes(totalBytes)) + ' scanned in browser RAM</span>',
            '</div>',
            '<div class="vd-w1-kpi">',
              '<span class="vd-w1-kpi-label">Valid .pub OLE2</span>',
              '<span class="vd-w1-kpi-val" style="color:var(--vd-steel);">' + escHtml(validCount) + ' Ready</span>',
              '<span class="vd-w1-kpi-sub">' + (rejectedCount ? (escHtml(rejectedCount) + ' invalid / spoofed rejected') : (imageOnlyCount ? (escHtml(imageOnlyCount) + ' image-only → Desktop App') : 'All containers verified CFBF')) + '</span>',
            '</div>',
            '<div class="vd-w1-kpi">',
              '<span class="vd-w1-kpi-label">Est. Pages &amp; Words</span>',
              '<span class="vd-w1-kpi-val">' + escHtml(totalPages) + ' Pages</span>',
              '<span class="vd-w1-kpi-sub">' + escHtml(totalWords.toLocaleString("en-US")) + ' recovered story words</span>',
            '</div>',
            '<div class="vd-w1-kpi">',
              '<span class="vd-w1-kpi-label">Embedded Media</span>',
              '<span class="vd-w1-kpi-val">' + escHtml(totalMedia) + ' Assets</span>',
              '<span class="vd-w1-kpi-sub">Counted in browser · rendered on Desktop</span>',
            '</div>'
          ].join("");
        }
      }

      if (inventoryTbody) {
        if (state.loading) {
          inventoryTbody.innerHTML = '<tr><td colspan="6">Auditing selected files locally...</td></tr>';
        } else if (!total) {
          inventoryTbody.innerHTML = '<tr><td colspan="6">No files loaded yet.</td></tr>';
        } else {
          inventoryTbody.innerHTML = items.map(function (it, idx) {
            var rowCls = [];
            if (!it.valid) rowCls.push("is-row-error");
            if (idx === state.selectedIndex) rowCls.push("is-row-selected");
            var pillCls = !it.valid ? "vd-pub-pill--fail" : (it.image_only_detected ? "vd-pub-pill--warn" : "vd-pub-pill--ok");
            var complexity = it.valid ? (it.complexityBand + " (" + it.complexityScore + ")") : "—";
            return [
              '<tr class="' + rowCls.join(" ") + '" data-pub-row-idx="' + idx + '" tabindex="0">',
                '<td class="vd-w1-cell-wrap"><code>' + escHtml(it.relativePath) + '</code></td>',
                '<td>' + escHtml(formatBytes(it.sizeBytes)) + '</td>',
                '<td><span class="vd-pub-pill ' + pillCls + '">' + escHtml(it.status) + '</span></td>',
                '<td>' + escHtml(it.valid ? (it.estimatedPages + "p / " + it.wordCount + "w") : "—") + '</td>',
                '<td>' + escHtml(complexity) + '</td>',
                '<td>' + escHtml(it.migrationReadiness) + '</td>',
              '</tr>'
            ].join("");
          }).join("");
        }
      }

      if (timingEl && !state.loading) {
        var ms = state.lastAuditMs < 1 ? state.lastAuditMs.toFixed(2) : state.lastAuditMs.toFixed(1);
        timingEl.textContent = "Audited " + total + " file" + (total === 1 ? "" : "s") + " locally in " + ms + " ms · 0 bytes uploaded";
      }

      renderSelectedDetail();
      updateFormatControls();
      updateActionButtons();
    }

    function clearVolumeQueue() {
      state.exportQueue = null;
      if (volumeQueueEl) {
        volumeQueueEl.hidden = true;
        volumeQueueEl.innerHTML = "";
      }
    }

    function estimateRenderedEntryBytes(doc, tf) {
      var chars = (doc && doc.charCount) ? doc.charCount : 0;
      var paras = (doc && doc.paragraphs) ? doc.paragraphs.length : 0;
      if (tf === "pdf") return Math.max(1200, Math.ceil(chars * 1.45) + (paras * 48) + 1200);
      if (tf === "docx") return Math.max(1800, Math.ceil(chars * 1.85) + (paras * 90) + 1800);
      if (tf === "pptx") return Math.max(4500, Math.ceil(chars * 1.65) + (Math.ceil(Math.max(1, paras) / 6) * 1400) + 4200);
      return Math.max(1024, chars + 512);
    }

    function buildLazyExportDescriptors(validItems, allItems, targetFormats) {
      var descriptors = [];
      for (var i = 0; i < validItems.length; i++) {
        (function (doc) {
          for (var f = 0; f < targetFormats.length; f++) {
            (function (tf) {
              descriptors.push({
                name: replaceExt(doc.relativePath, tf),
                estimatedBytes: estimateRenderedEntryBytes(doc, tf),
                render: function () {
                  if (tf === "pdf") return buildPdfBytes(doc);
                  if (tf === "docx") return buildDocxBytes(doc);
                  if (tf === "pptx") return buildPptxBytes(doc);
                  return new Uint8Array(0);
                }
              });
            })(targetFormats[f]);
          }
        })(validItems[i]);
      }

      var estCsvBytes = Math.max(512, allItems.length * 180 + 256);
      var estHtmlBytes = Math.max(2400, allItems.length * 320 + 2200);
      descriptors.push({
        name: "migration-audit-report.csv",
        estimatedBytes: estCsvBytes,
        render: function () {
          return encodeUtf8(buildEolAuditCsvReport(allItems));
        }
      });
      descriptors.push({
        name: "migration-audit-report.html",
        estimatedBytes: estHtmlBytes,
        render: function () {
          return encodeUtf8(buildEolAuditHtmlReport(allItems));
        }
      });
      return descriptors;
    }

    function renderVolumeQueue() {
      if (!volumeQueueEl) return;
      var q = state.exportQueue;
      if (!q || !q.volumes || !q.volumes.length) {
        volumeQueueEl.hidden = true;
        volumeQueueEl.innerHTML = "";
        return;
      }

      var doneCount = 0;
      var blockedCount = 0;
      var nextPendingIdx = -1;
      for (var i = 0; i < q.volumes.length; i++) {
        var st = q.volumes[i].status;
        if (st === "downloaded" || st === "written") {
          doneCount++;
        } else {
          if (st === "blocked") blockedCount++;
          if (nextPendingIdx === -1) nextPendingIdx = i;
        }
      }

      var supportsFsDir = typeof window !== "undefined" && typeof window.showDirectoryPicker === "function";
      var rowsHtml = q.volumes.map(function (v, idx) {
        var pillCls = (v.status === "downloaded" || v.status === "written")
          ? "vd-pub-pill--ok"
          : (v.status === "blocked" ? "vd-pub-pill--fail" : "vd-pub-pill--warn");
        var statusLabel = v.status === "downloaded"
          ? "Downloaded"
          : (v.status === "written"
            ? "Saved to Folder"
            : (v.status === "blocked" ? "Blocked — Click to Retry" : "Ready"));
        var btnLabel = (v.status === "downloaded" || v.status === "written")
          ? ("Re-download Volume " + v.volumeIndex + " of " + q.totalVolumes)
          : (v.status === "blocked"
            ? ("Retry Volume " + v.volumeIndex + " of " + q.totalVolumes)
            : ("Download Volume " + v.volumeIndex + " of " + q.totalVolumes));
        var btnCls = (v.status === "downloaded" || v.status === "written") ? "vd-btn vd-btn--outline vd-btn--sm" : "vd-btn vd-btn--pine vd-btn--sm";
        var sizeText = v.actualBytes ? formatBytes(v.actualBytes) : ("~" + formatBytes(v.estimatedBytes));
        return [
          '<div class="vd-pub-vol-row" data-pub-vol-status="' + escHtml(v.status) + '">',
            '<div class="vd-pub-vol-meta">',
              '<span class="vd-pub-pill ' + pillCls + '">' + escHtml(statusLabel) + '</span>',
              '<code>' + escHtml(v.filename) + '</code>',
              '<span class="vd-pub-vol-detail">' + escHtml(v.entryCount) + ' files &middot; ' + escHtml(sizeText) + '</span>',
            '</div>',
            '<button type="button" class="' + btnCls + '" data-pub-vol-download="' + idx + '">' + escHtml(btnLabel) + '</button>',
          '</div>'
        ].join("");
      }).join("");

      var headerActions = [];
      if (nextPendingIdx !== -1) {
        headerActions.push(
          '<button type="button" class="vd-btn vd-btn--pine vd-btn--sm" data-pub-vol-next>Download Next Volume (' +
          escHtml(q.volumes[nextPendingIdx].volumeIndex) + ' of ' + escHtml(q.totalVolumes) + ')</button>'
        );
      }
      if (supportsFsDir && nextPendingIdx !== -1) {
        headerActions.push(
          '<button type="button" class="vd-btn vd-btn--outline vd-btn--sm" data-pub-vol-stream-dir>Stream Remaining to Folder</button>'
        );
      }

      volumeQueueEl.hidden = false;
      volumeQueueEl.innerHTML = [
        '<div class="vd-pub-vol-head">',
          '<div>',
            '<strong class="vd-pub-vol-title">Recoverable Multi-Volume Export Queue (' + escHtml(doneCount) + ' of ' + escHtml(q.totalVolumes) + ' complete)</strong>',
            '<p class="vd-pub-vol-sub">Streaming 1 volume in RAM at a time (max ' + escHtml(formatBytes(q.maxVolumeBytes)) + '/vol; ' + escHtml(formatBytes(q.maxTotalOutputBytes)) + ' total budget). Each volume buffer is released immediately after download.' + (blockedCount ? ' Click any blocked volume below to resume.' : '') + '</p>',
          '</div>',
          '<div class="vd-pub-vol-actions">' + headerActions.join("") + '</div>',
        '</div>',
        '<div class="vd-pub-vol-list">' + rowsHtml + '</div>'
      ].join("");
    }

    function downloadQueuedVolume(volIdx) {
      var q = state.exportQueue;
      if (!q || !q.volumes || volIdx < 0 || volIdx >= q.volumes.length) return { ok: false };
      var vol = q.volumes[volIdx];
      var zipBytes = null;
      var dlRes;
      try {
        zipBytes = vol.handle.buildBytes();
        vol.actualBytes = zipBytes.length;
        dlRes = triggerLocalDownload(vol.filename, zipBytes, "application/zip");
      } catch (err) {
        dlRes = { ok: false, filename: vol.filename, error: (err && err.message) ? err.message : "Failed to build volume." };
      } finally {
        /* Release active volume Uint8Array immediately before any subsequent volume */
        zipBytes = null;
      }

      if (dlRes && dlRes.ok) {
        vol.status = "downloaded";
        vol.error = "";
      } else {
        vol.status = "blocked";
        vol.error = (dlRes && dlRes.error) ? dlRes.error : "Browser blocked automatic download.";
      }

      var doneCount = q.volumes.filter(function (v) { return v.status === "downloaded" || v.status === "written"; }).length;
      renderVolumeQueue();

      if (dlRes && dlRes.ok) {
        if (doneCount === q.totalVolumes && !q.budgetExceeded) {
          setExportNotice("ok", "Completed all " + q.totalVolumes + " bounded archive volumes (" + q.validCount + " .pub files, " + q.formatsLabel + ") — each volume released immediately after download.");
        } else if (q.budgetExceeded) {
          setExportNotice("warn", "Downloaded Volume " + vol.volumeIndex + " of " + q.totalVolumes + " (" + doneCount + "/" + q.totalVolumes + " done). Browser output memory budget (" + formatBytes(q.maxTotalOutputBytes) + ") omitted " + q.skippedEntryCount + " remaining entry/entries — use the Offline Windows Desktop CLI for full archive export.");
        } else {
          setExportNotice("ok", "Downloaded Volume " + vol.volumeIndex + " of " + q.totalVolumes + " and released its RAM buffer (" + doneCount + "/" + q.totalVolumes + " complete). Click the next volume below to continue with zero lost work.");
        }
      } else {
        setExportNotice("warn", "Volume " + vol.volumeIndex + " of " + q.totalVolumes + " could not download automatically (" + vol.error + "). Your export queue is preserved below — click Retry Volume " + vol.volumeIndex + " of " + q.totalVolumes + ".");
      }
      return dlRes;
    }

    function streamQueueToDirectory() {
      var q = state.exportQueue;
      if (!q || !q.volumes || !q.volumes.length) return Promise.resolve();
      if (typeof window === "undefined" || typeof window.showDirectoryPicker !== "function") {
        setExportNotice("warn", "Direct folder streaming requires File System Access API (Chrome/Edge). Click individual volume download buttons below instead.");
        return Promise.resolve();
      }
      return window.showDirectoryPicker({ mode: "readwrite" }).then(function (dirHandle) {
        var idx = 0;
        function writeNext() {
          while (idx < q.volumes.length && (q.volumes[idx].status === "downloaded" || q.volumes[idx].status === "written")) {
            idx++;
          }
          if (idx >= q.volumes.length) {
            renderVolumeQueue();
            setExportNotice("ok", "Streamed all " + q.totalVolumes + " bounded archive volumes directly to the chosen folder (1 volume in RAM at a time).");
            return Promise.resolve();
          }
          var vol = q.volumes[idx++];
          var zipBytes = vol.handle.buildBytes();
          vol.actualBytes = zipBytes.length;
          return dirHandle.getFileHandle(vol.filename, { create: true })
            .then(function (fh) { return fh.createWritable(); })
            .then(function (writable) {
              return writable.write(zipBytes).then(function () {
                zipBytes = null;
                return writable.close();
              });
            })
            .then(function () {
              zipBytes = null;
              vol.status = "written";
              vol.error = "";
              renderVolumeQueue();
              return writeNext();
            }, function (err) {
              zipBytes = null;
              vol.status = "blocked";
              vol.error = (err && err.message) ? err.message : "Folder write failed.";
              renderVolumeQueue();
              setExportNotice("warn", "Folder write stopped on Volume " + vol.volumeIndex + " (" + vol.error + "). Remaining volumes stay recoverable below.");
            });
        }
        return writeNext();
      }).catch(function (err) {
        if (err && err.name === "AbortError") return;
        setExportNotice("warn", "Folder selection cancelled or unavailable (" + ((err && err.message) ? err.message : "permission denied") + "). Click any volume button below to download individually.");
      });
    }

    function clearSelectionForNewRequest(reqId, statusText) {
      state.activeRequestId = reqId;
      state.loading = true;
      state.items = [];
      state.selectedIndex = 0;
      clearVolumeQueue();
      setExportNotice("", "");
      if (fileStatus && statusText) fileStatus.textContent = statusText;
      if (convertBtn) convertBtn.disabled = true;
      if (auditHtmlBtn) auditHtmlBtn.disabled = true;
      if (auditCsvBtn) auditCsvBtn.disabled = true;
      renderAll();
    }

    function loadParsedItems(parsedList, elapsedMs, reqId) {
      if (reqId !== pubRequestId) return;
      state.activeRequestId = reqId;
      state.loading = false;
      state.items = parsedList;
      state.selectedIndex = 0;
      state.lastAuditMs = elapsedMs;
      clearVolumeQueue();

      var imageOnlyFiles = parsedList.filter(function (it) { return it.valid && it.image_only_detected; });
      var droppedFiles = parsedList.filter(function (it) { return it.valid && ((it.droppedCharCount || 0) > 0 || (it.truncatedStreams && it.truncatedStreams.length) || it.paragraphsTruncated); });
      var transliteratedFiles = parsedList.filter(function (it) { return it.valid && (it.transliteratedCharCount || 0) > 0; });

      if (imageOnlyFiles.length) {
        setExportNotice("warn", imageOnlyFiles.length + " image-only / artwork-only .pub file(s) detected with 0 extractable text stories. Use the Offline Windows Desktop App (LibreOffice/libmspub engine) for fixed-layout visual conversion.");
      } else if (droppedFiles.length) {
        var totalDropped = droppedFiles.reduce(function (acc, it) { return acc + (it.droppedCharCount || 0); }, 0);
        setExportNotice("warn", droppedFiles.length + " file(s) had source truncation or character loss (" + totalDropped + " unsupported source char(s) dropped). Use the Offline Windows Desktop App for complete conversion.");
      } else if (transliteratedFiles.length) {
        var totalTranslit = transliteratedFiles.reduce(function (acc, it) { return acc + (it.transliteratedCharCount || 0); }, 0);
        setExportNotice("warn", transliteratedFiles.length + " file(s) contain " + totalTranslit + " non-WinAnsi Unicode character(s). Untouched original UTF-16 text is preserved verbatim in UTF-8 DOCX/PPTX; Browser PDF marks WinAnsi-transliterated/escaped lines with [WinAnsi fallback].");
      } else {
        setExportNotice("", "");
      }
      renderAll();
    }

    function loadSampleArchive() {
      var reqId = ++pubRequestId;
      var t0 = performance.now();
      var rawList = buildSamplePubArchive();
      var parsed = rawList.map(function (entry) {
        return inspectPubFileBytes(entry.bytes, entry.relativePath);
      });
      loadParsedItems(parsed, performance.now() - t0, reqId);
    }

    function handleFileList(fileList, fromFolder) {
      if (!fileList || !fileList.length) return;
      var reqId = ++pubRequestId;
      var arr = Array.prototype.slice.call(fileList);
      /* When selecting an entire directory, filter to .pub files unless none exist (so spoofed/mixed uploads still show clear errors). */
      if (fromFolder) {
        var pubOnly = arr.filter(function (f) { return /\.pub$/i.test(f.name || ""); });
        if (pubOnly.length) arr = pubOnly;
      }

      /* Immediately clear prior client's data & disable all download buttons */
      clearSelectionForNewRequest(reqId, "Checking " + arr.length + " selected file(s)...");

      /* Enforce explicit browser RAM safety ceiling before reading files */
      var cumulativeBytes = 0;
      for (var bi = 0; bi < arr.length; bi++) {
        cumulativeBytes += (arr[bi] && Number(arr[bi].size)) ? Number(arr[bi].size) : 0;
      }
      if (arr.length > BROWSER_MAX_FILES || cumulativeBytes > BROWSER_MAX_TOTAL_BYTES) {
        state.loading = false;
        state.items = [];
        renderAll();
        setExportNotice(
          "warn",
          "Selection exceeds safe browser RAM limits (" + arr.length.toLocaleString("en-US") + " files, " + formatBytes(cumulativeBytes) +
          "; browser cap is " + BROWSER_MAX_FILES.toLocaleString("en-US") + " files / " + formatBytes(BROWSER_MAX_TOTAL_BYTES) +
          "). Download the Offline Windows Desktop App / CLI to convert massive archives directly on disk with zero browser memory limits."
        );
        if (fileStatus) {
          fileStatus.textContent = "Selection blocked at browser safety cap (" + arr.length.toLocaleString("en-US") + " files · " + formatBytes(cumulativeBytes) + ") — use Desktop CLI for huge archives";
        }
        return;
      }

      var t0 = performance.now();
      var processed = 0;
      mapWithConcurrency(
        arr,
        FILE_READ_CONCURRENCY,
        function (file) {
          var rel = (file.webkitRelativePath && file.webkitRelativePath.trim()) ? file.webkitRelativePath : file.name;
          return readFileAsUint8Array(file)
            .then(function (bytes) {
              if (reqId !== pubRequestId) return null;
              return inspectPubFileBytes(bytes, rel);
            })
            .catch(function (err) {
              return {
                relativePath: sanitizeRelPath(rel),
                filename: file.name,
                title: stemFromFilename(file.name),
                sizeBytes: file.size || 0,
                valid: false,
                oleVersion: "Error",
                status: "Rejected: Read error",
                errorDetail: (err && err.message) ? err.message : "Could not read file in browser.",
                entries: [],
                streamNames: [],
                paragraphs: [],
                rawParagraphCount: 0,
                wordCount: 0,
                charCount: 0,
                estimatedPages: 0,
                mediaCounts: {},
                totalMedia: 0,
                fontsDetected: [],
                complexityScore: 0,
                complexityBand: "Invalid",
                migrationReadiness: "Blocked — I/O Read Error",
                image_only_detected: false,
                imageOnlyDetected: false,
                truncatedStreams: [],
                paragraphsTruncated: false,
                nonLatinDetected: false,
                nonLatinScripts: [],
                completenessWarnings: []
              };
            })
            .then(function (res) {
              processed++;
              if (reqId === pubRequestId && fileStatus && (processed === arr.length || processed % 10 === 0)) {
                fileStatus.textContent = "Auditing locally: " + processed + " / " + arr.length + " files...";
              }
              return res;
            });
        },
        function () {
          return reqId !== pubRequestId;
        }
      ).then(function (outcome) {
        if (outcome.aborted || reqId !== pubRequestId) return;
        loadParsedItems(outcome.results, performance.now() - t0, reqId);
      });
    }

    function applyLicenseToken(rawToken, persist) {
      var trimmed = String(rawToken || "").trim();
      if (!trimmed) {
        setLicenseMessage("fail", "Paste a vd_pub_v1.<payload>.<signature> license key first.");
        return Promise.resolve(false);
      }
      return verifyPubLicenseOffline(trimmed).then(function (res) {
        if (!res.valid) {
          state.activeLicense = null;
          if (!persist) clearSavedPubLicenseToken();
          setLicenseMessage("fail", res.message);
          updateLicenseUi();
          return false;
        }
        state.activeLicense = res;
        if (persist) savePubLicenseToken(res.token);
        if (licInput) licInput.value = res.token;
        setLicenseMessage("pass", "Verified offline via WebCrypto Ed25519 — " + res.claims.tierLabel + " license active for " + res.claims.holder + ".");
        setExportNotice("", "");
        updateLicenseUi();
        return true;
      });
    }

    function runConvertAndDownload() {
      if (state.loading || state.activeRequestId !== pubRequestId) return;
      var validItems = getValidItems();
      if (!validItems.length) {
        setExportNotice("warn", "No valid Microsoft Publisher (.pub) files available for browser text recovery.");
        return;
      }

      var licensed = isLicensed();
      var fmt = state.targetFormat;

      /* Hard cryptographic license gate: block DOCX, PPTX, and All-3 when unlicensed */
      if (!licensed && fmt !== "pdf") {
        setExportNotice("warn", "Text DOCX and PPTX export require a valid vd_pub_v1 license key. Free Browser Trial exports up to 3 text-recovery PDFs per batch.");
        return;
      }

      if (!licensed) {
        /* Free Trial: strictly cap at TRIAL_MAX_PDF_FILES (3) PDF exports per batch */
        var cappedItems = validItems.slice(0, TRIAL_MAX_PDF_FILES);
        if (cappedItems.length === 1) {
          var singlePdf = buildPdfBytes(cappedItems[0]);
          triggerLocalDownload(safeDownloadFilename(cappedItems[0].filename, "pdf"), singlePdf, "application/pdf");
          setExportNotice("ok", "Exported 1 .pub file as a Browser Text Recovery PDF locally in RAM. For fixed-layout visual rendering, use the Windows Desktop App.");
        } else {
          var trialEntries = cappedItems.map(function (doc) {
            return {
              name: replaceExt(doc.relativePath, "pdf"),
              data: buildPdfBytes(doc)
            };
          });
          if (validItems.length > TRIAL_MAX_PDF_FILES) {
            trialEntries.push({
              name: "TRIAL_LIMIT_NOTICE.txt",
              data: encodeUtf8(
                "VergeDocs Publisher Rescue — Free Browser Trial Export (Text Recovery Mode)\r\n" +
                "Exported " + cappedItems.length + " of " + validItems.length + " valid .pub files to text-reconstruction PDF (Free Trial cap: 3 PDFs per batch).\r\n" +
                "Note: Browser mode recovers text, metadata, and media counts. For fixed-page visual archival conversion, use the Offline Windows Desktop App.\r\n" +
                "Unlock unlimited bulk export with a one-time vd_pub_v1 license key at https://vergedocs.com/tools/publisher-rescue/#publisher-pricing\r\n"
              )
            });
          }
          var trialZip = buildPkzip(trialEntries);
          triggerLocalDownload("vergedocs_pub_trial_pdfs.zip", trialZip, "application/zip");
          if (validItems.length > TRIAL_MAX_PDF_FILES) {
            setExportNotice("warn", "Free Trial exported 3 of " + validItems.length + " valid .pub files as Text Recovery PDFs (3 PDFs per batch trial cap). ");
            if (exportNotice) {
              var unlock = document.createElement("button");
              unlock.type = "button";
              unlock.className = "vd-btn vd-btn--pine vd-btn--sm";
              unlock.textContent = "Unlock All " + validItems.length + " Files ($49)";
              unlock.addEventListener("click", unlockExports);
              exportNotice.appendChild(unlock);
            }
          } else {
            setExportNotice("ok", "Exported " + cappedItems.length + " .pub files as Browser Text Recovery PDFs locally in RAM.");
          }
        }
        return;
      }

      /* Licensed (vd_pub_v1): unlimited bulk Text PDF / DOCX / PPTX / All-3 export */
      if (validItems.length === 1 && fmt !== "all") {
        var onlyDoc = validItems[0];
        if (fmt === "pdf") {
          triggerLocalDownload(safeDownloadFilename(onlyDoc.filename, "pdf"), buildPdfBytes(onlyDoc), "application/pdf");
        } else if (fmt === "docx") {
          triggerLocalDownload(safeDownloadFilename(onlyDoc.filename, "docx"), buildDocxBytes(onlyDoc), "application/vnd.openxmlformats-officedocument.wordprocessingml.document");
        } else if (fmt === "pptx") {
          triggerLocalDownload(safeDownloadFilename(onlyDoc.filename, "pptx"), buildPptxBytes(onlyDoc), "application/vnd.openxmlformats-officedocument.presentationml.presentation");
        }
        setExportNotice("ok", "Exported Browser Text Recovery " + fmt.toUpperCase() + " for " + onlyDoc.filename + " locally in RAM.");
        return;
      }

      var targetFormats = fmt === "all" ? ["pdf", "docx", "pptx"] : [fmt];
      var formatsLabel = targetFormats.join(" + ").toUpperCase();
      var baseZipStem = fmt === "all" ? "vergedocs_publisher_rescue_all_formats" : ("vergedocs_publisher_rescue_" + fmt + "_batch");
      var exportCfg = (typeof window !== "undefined" && window.VergeDocsPubEngine && window.VergeDocsPubEngine.exportOptions)
        ? window.VergeDocsPubEngine.exportOptions
        : {};

      /* Lazy descriptors: 0 PDF/DOCX/PPTX buffers materialized until their single active volume builds */
      var descriptors = buildLazyExportDescriptors(validItems, state.items, targetFormats);
      var plan = buildPkzipVolumes(descriptors, exportCfg);

      if (plan.volumeCount === 0) {
        clearVolumeQueue();
        setExportNotice(
          "warn",
          "Export exceeds browser output memory budget (" + formatBytes(plan.maxTotalOutputBytes) +
          "). Download the Offline Windows Desktop App / CLI to convert massive archives directly on disk with zero browser RAM limits."
        );
        return;
      }

      if (plan.volumeCount === 1 && !plan.budgetExceeded) {
        var singleZipName = baseZipStem + ".zip";
        var singleBytes = plan.volumes[0].buildBytes();
        var singleRes = triggerLocalDownload(singleZipName, singleBytes, "application/zip");
        singleBytes = null;
        if (singleRes && singleRes.ok) {
          clearVolumeQueue();
          setExportNotice("ok", "Exported Browser Text Recovery for all " + validItems.length + " .pub files (" + formatsLabel + ") + EOL Audit Report to " + singleZipName + " locally in RAM.");
        } else {
          state.exportQueue = {
            totalVolumes: 1,
            validCount: validItems.length,
            formatsLabel: formatsLabel,
            maxVolumeBytes: plan.maxVolumeBytes,
            maxTotalOutputBytes: plan.maxTotalOutputBytes,
            budgetExceeded: false,
            skippedEntryCount: 0,
            volumes: [{
              volumeIndex: 1,
              filename: singleZipName,
              entryCount: plan.volumes[0].entryCount,
              estimatedBytes: plan.volumes[0].estimatedBytes,
              actualBytes: 0,
              status: "blocked",
              error: (singleRes && singleRes.error) ? singleRes.error : "Browser blocked download.",
              handle: plan.volumes[0]
            }]
          };
          renderVolumeQueue();
          setExportNotice("warn", "Browser blocked automatic download of " + singleZipName + ". Click Retry Volume 1 of 1 below to download cleanly.");
        }
        return;
      }

      /* Multi-volume or budget-bounded streaming export:
       * Keep ZERO rendered buffers in state.exportQueue. Immediately build, download, and release Volume 1
       * in the current user gesture, and expose clickable per-volume buttons for Volumes 2..N so peak RAM
       * stays bounded to ~1 volume and browser multi-download blockers never lose work.
       */
      state.exportQueue = {
        totalVolumes: plan.volumeCount,
        validCount: validItems.length,
        formatsLabel: formatsLabel,
        maxVolumeBytes: plan.maxVolumeBytes,
        maxTotalOutputBytes: plan.maxTotalOutputBytes,
        budgetExceeded: !!plan.budgetExceeded,
        skippedEntryCount: plan.skippedEntryCount || 0,
        volumes: plan.volumes.map(function (handle) {
          return {
            volumeIndex: handle.volumeIndex,
            filename: baseZipStem + "_part" + handle.volumeIndex + "_of_" + plan.volumeCount + ".zip",
            entryCount: handle.entryCount,
            estimatedBytes: handle.estimatedBytes,
            actualBytes: 0,
            status: "pending",
            error: "",
            handle: handle
          };
        })
      };
      downloadQueuedVolume(0);
    }

    /* Wire Event Listeners */
    if (sampleBtn) sampleBtn.addEventListener("click", loadSampleArchive);

    if (filesInput) {
      filesInput.addEventListener("change", function () {
        if (filesInput.files && filesInput.files.length) {
          handleFileList(filesInput.files, false);
          filesInput.value = "";
        }
      });
    }

    if (folderInput) {
      folderInput.addEventListener("change", function () {
        if (folderInput.files && folderInput.files.length) {
          handleFileList(folderInput.files, true);
          folderInput.value = "";
        }
      });
    }

    if (dropEl) {
      ["dragenter", "dragover"].forEach(function (ev) {
        dropEl.addEventListener(ev, function (e) {
          e.preventDefault();
          dropEl.classList.add("is-dragover");
        });
      });
      ["dragleave", "drop"].forEach(function (ev) {
        dropEl.addEventListener(ev, function (e) {
          e.preventDefault();
          dropEl.classList.remove("is-dragover");
        });
      });
      dropEl.addEventListener("drop", function (e) {
        var fl = e.dataTransfer && e.dataTransfer.files;
        if (fl && fl.length) handleFileList(fl, false);
      });
    }

    viewTabBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        switchViewTab(btn.getAttribute("data-pub-view-tab") || "inventory");
      });
    });

    if (inventoryTbody) {
      inventoryTbody.addEventListener("click", function (e) {
        var tr = e.target && e.target.closest ? e.target.closest("tr[data-pub-row-idx]") : null;
        if (!tr) return;
        var idx = parseInt(tr.getAttribute("data-pub-row-idx"), 10);
        if (!isNaN(idx) && idx >= 0 && idx < state.items.length) {
          state.selectedIndex = idx;
          renderAll();
        }
      });
    }

    formatBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        var fmt = btn.getAttribute("data-pub-format") || "pdf";
        if (!isLicensed() && fmt !== "pdf") {
          unlockExports();
          return;
        }
        state.targetFormat = fmt;
        clearVolumeQueue();
        setExportNotice("", "");
        updateFormatControls();
        updateActionButtons();
      });
    });

    if (volumeQueueEl) {
      volumeQueueEl.addEventListener("click", function (e) {
        var target = e.target;
        if (!target || !target.closest) return;
        var volBtn = target.closest("[data-pub-vol-download]");
        if (volBtn) {
          var idx = parseInt(volBtn.getAttribute("data-pub-vol-download"), 10);
          if (!isNaN(idx)) downloadQueuedVolume(idx);
          return;
        }
        if (target.closest("[data-pub-vol-next]")) {
          var q = state.exportQueue;
          if (!q || !q.volumes) return;
          for (var i = 0; i < q.volumes.length; i++) {
            if (q.volumes[i].status !== "downloaded" && q.volumes[i].status !== "written") {
              downloadQueuedVolume(i);
              return;
            }
          }
          return;
        }
        if (target.closest("[data-pub-vol-stream-dir]")) {
          streamQueueToDirectory();
        }
      });
    }

    if (auditHtmlBtn) {
      auditHtmlBtn.addEventListener("click", function () {
        if (state.loading || !state.items.length) return;
        var html = buildEolAuditHtmlReport(state.items);
        triggerLocalDownload("vergedocs-publisher-eol-audit-report.html", html, "text/html;charset=utf-8");
        setExportNotice("ok", "Downloaded free Oct 2026 Publisher EOL Migration Audit Report (.html) for all " + state.items.length + " files.");
      });
    }

    if (auditCsvBtn) {
      auditCsvBtn.addEventListener("click", function () {
        if (state.loading || !state.items.length) return;
        var csv = buildEolAuditCsvReport(state.items);
        triggerLocalDownload("vergedocs-publisher-eol-audit-inventory.csv", csv, "text/csv;charset=utf-8");
        setExportNotice("ok", "Downloaded free Oct 2026 Publisher EOL CSV Inventory for all " + state.items.length + " files.");
      });
    }

    if (convertBtn) {
      convertBtn.addEventListener("click", runConvertAndDownload);
    }

    if (licApplyBtn) {
      licApplyBtn.addEventListener("click", function () {
        applyLicenseToken(licInput ? licInput.value : "", true);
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
        state.activeLicense = null;
        clearSavedPubLicenseToken();
        clearVolumeQueue();
        if (licInput) licInput.value = "";
        setLicenseMessage("", "License key removed from this browser. Reverted to Free Browser Trial (unlimited EOL audit + 3 text-recovery PDFs per batch).");
        setExportNotice("", "");
        updateLicenseUi();
      });
    }

    /* Live Ed25519 WebCrypto capability probe on init (surfaces clear Desktop fallback before purchase) */
    probeWebCryptoEd25519().then(renderWebCryptoNotice);

    /* Hydrate immediately with realistic 5-file sample archive */
    loadSampleArchive();
    updateLicenseUi();

    /* Auto-restore saved offline license key if present in localStorage */
    var savedToken = loadSavedPubLicenseToken();
    if (savedToken) {
      applyLicenseToken(savedToken, false);
    }
  }

  /* Expose pure helpers for deterministic automated verification */
  if (typeof window !== "undefined") {
    window.VergeDocsPubEngine = {
      BROWSER_MAX_FILES: BROWSER_MAX_FILES,
      BROWSER_MAX_TOTAL_BYTES: BROWSER_MAX_TOTAL_BYTES,
      BROWSER_MAX_TOTAL_OUTPUT_BYTES: BROWSER_MAX_TOTAL_OUTPUT_BYTES,
      ZIP_VOLUME_SAFE_MAX_BYTES: ZIP_VOLUME_SAFE_MAX_BYTES,
      ZIP_VOLUME_SAFE_MAX_ENTRIES: ZIP_VOLUME_SAFE_MAX_ENTRIES,
      FILE_READ_CONCURRENCY: FILE_READ_CONCURRENCY,
      ZIP_CLASSIC_MAX_ENTRIES: ZIP_CLASSIC_MAX_ENTRIES,
      exportOptions: {
        maxVolumeBytes: ZIP_VOLUME_SAFE_MAX_BYTES,
        maxEntries: ZIP_VOLUME_SAFE_MAX_ENTRIES,
        maxTotalOutputBytes: BROWSER_MAX_TOTAL_OUTPUT_BYTES
      },
      buildSyntheticOle2: buildSyntheticOle2,
      encodeUtf16LeBytes: encodeUtf16LeBytes,
      extractCleanParagraphsFromBlobs: extractCleanParagraphsFromBlobs,
      analyzePdfTextFidelity: analyzePdfTextFidelity,
      toPdfSafeText: toPdfSafeText,
      toPdfSafeTextWithStats: toPdfSafeTextWithStats,
      inspectPubFileBytes: inspectPubFileBytes,
      buildPdfBytes: buildPdfBytes,
      buildDocxBytes: buildDocxBytes,
      buildPptxBytes: buildPptxBytes,
      buildEolAuditCsvReport: buildEolAuditCsvReport,
      buildEolAuditHtmlReport: buildEolAuditHtmlReport,
      buildPkzip: buildPkzip,
      buildPkzipVolumes: buildPkzipVolumes,
      createPkzipVolumeIterator: createPkzipVolumeIterator,
      streamPkzipVolumes: streamPkzipVolumes,
      probeWebCryptoEd25519: probeWebCryptoEd25519
    };
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initPubBrowserEngine);
  } else {
    initPubBrowserEngine();
  }
})();
