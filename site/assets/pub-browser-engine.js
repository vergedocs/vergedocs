/* VergeDocs Publisher Rescue — Browser-Native Offline OLE2 .pub Engine,
 * Oct 2026 EOL Folder Auditor, Pure-JS PDF 1.4 / DOCX / PPTX / PKZIP 2.0 Exporters,
 * and Native WebCrypto Ed25519 Offline License Unlock (vd_pub_v1).
 *
 * 100% client-side browser RAM processing — zero uploads, zero external CDNs, zero telemetry.
 * Works natively in Chrome, Edge, and Safari on macOS, Windows, and Chromebooks.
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

  var OLE2_MAGIC = [0xD0, 0xCF, 0x11, 0xE0, 0xA1, 0xB1, 0x1A, 0xE1];
  var OLE2_FREESECT = 0xFFFFFFFF;
  var OLE2_ENDOFCHAIN = 0xFFFFFFFE;
  var OLE2_FATSECT = 0xFFFFFFFD;
  var OLE2_DIFSECT = 0xFFFFFFFC;
  var OLE2_NOSTREAM = 0xFFFFFFFF;
  var OLE2_MAX_STREAM_BYTES = 64 * 1024 * 1024;
  var MAX_EXTRACTED_PARAGRAPHS = 1200;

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
    var blob = new Blob([content], { type: mimeType || "application/octet-stream" });
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(function () { URL.revokeObjectURL(url); }, 2500);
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
   * ========================================================================= */
  function buildPkzip(entries) {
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
    }

    return {
      majorVersion: majorVersion,
      minorVersion: minorVersion,
      sectorSize: sectorSize,
      entries: resolvedEntries,
      streams: streams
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

  function isAllowedUtf16BmpChar(code) {
    return (
      (code >= 0x0020 && code <= 0x007E) ||
      code === 0x0009 || code === 0x000A || code === 0x000D ||
      (code >= 0x00A0 && code <= 0x024F) ||
      (code >= 0x2010 && code <= 0x2027) ||
      (code >= 0x2030 && code <= 0x203E) ||
      (code >= 0x20A0 && code <= 0x20CF) ||
      code === 0x2122
    );
  }

  function extractCleanParagraphsFromBlobs(blobs) {
    var deduped = [];
    var seen = {};

    function addCandidate(rawPiece) {
      if (deduped.length >= MAX_EXTRACTED_PARAGRAPHS) return;
      var cleaned = stripXmlIllegalChars(rawPiece).replace(/\s+/g, " ").trim();
      if (cleaned.length < 4 || isPublisherNoise(cleaned)) return;
      var key = cleaned.toLowerCase();
      if (!seen[key]) {
        seen[key] = 1;
        deduped.push(cleaned);
      }
    }

    for (var bIdx = 0; bIdx < blobs.length && deduped.length < MAX_EXTRACTED_PARAGRAPHS; bIdx++) {
      var bytes = blobs[bIdx];
      if (!bytes || !bytes.length) continue;

      /* 1. Extract UTF-16LE Unicode BMP runs (Quill text streams) */
      var i = 0;
      var n = bytes.length;
      while (i + 1 < n && deduped.length < MAX_EXTRACTED_PARAGRAPHS) {
        var j = i;
        var chars = [];
        while (j + 1 < n) {
          var code = bytes[j] | (bytes[j + 1] << 8);
          if (isAllowedUtf16BmpChar(code)) {
            chars.push(String.fromCharCode(code));
            j += 2;
          } else {
            break;
          }
        }
        if (chars.length >= 4) {
          var joined = chars.join("");
          var pieces = joined.split(/[\r\n\u000B\u000C]+/);
          for (var p = 0; p < pieces.length; p++) addCandidate(pieces[p]);
          i = j + 2;
        } else {
          i += 2;
        }
      }

      /* 2. Supplement with clean ASCII runs (>= 6 chars, >= 55% alnum/space) */
      var buf = [];
      for (var a = 0; a <= n && deduped.length < MAX_EXTRACTED_PARAGRAPHS; a++) {
        var ch = a < n ? bytes[a] : 0;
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
                addCandidate(str);
              }
            }
          }
          buf = [];
        }
      }
    }

    return deduped;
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

    /* Prioritize Quill / Contents streams before secondary streams */
    var streamPaths = Object.keys(ole.streams);
    var primaryBlobs = [];
    var secondaryBlobs = [];
    streamPaths.forEach(function (sp) {
      var low = sp.toLowerCase();
      var leaf = low.split("/").pop();
      if (low.indexOf("summaryinformation") !== -1 || low.indexOf("escherdelay") !== -1) return;
      if (low.indexOf("quill") !== -1 || leaf === "contents" || low.indexOf("text") !== -1) {
        primaryBlobs.push(ole.streams[sp]);
      } else {
        secondaryBlobs.push(ole.streams[sp]);
      }
    });

    var paragraphs = extractCleanParagraphsFromBlobs(primaryBlobs.concat(secondaryBlobs));
    var joinedText = paragraphs.join("\n\n");
    var wordCount = joinedText ? joinedText.split(/\s+/).filter(Boolean).length : 0;
    var charCount = joinedText.length;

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
      + Math.min(6, specialtyFontCount * 2);
    var complexityScore = Math.max(10, Math.min(100, rawScore));
    var complexityBand = complexityScore >= 65 ? "High" : (complexityScore >= 38 ? "Medium" : "Low");
    var migrationReadiness = (mediaScan.total >= 3 || specialtyFontCount >= 2)
      ? "Ready — Review Media & Fonts"
      : "Ready — Clean Archive";

    if (!paragraphs.length) {
      paragraphs = [
        "Document '" + filename + "' was verified as a genuine Microsoft Publisher OLE2 container.",
        "No uncompressed plain-text Quill story blocks were exposed in raw streams; use desktop LibreOffice mode for vector-only artwork."
      ];
    }

    return {
      relativePath: cleanPath,
      filename: filename,
      title: stemFromFilename(filename),
      sizeBytes: sizeBytes,
      valid: true,
      oleVersion: ole.majorVersion + "." + ole.minorVersion,
      status: "Valid .pub OLE2",
      errorDetail: "",
      entries: ole.entries,
      streamNames: streamPaths,
      paragraphs: paragraphs,
      wordCount: wordCount,
      charCount: charCount,
      estimatedPages: estimatedPages,
      mediaCounts: activeMedia,
      totalMedia: mediaScan.total,
      fontsDetected: fontsDetected,
      complexityScore: complexityScore,
      complexityBand: complexityBand,
      migrationReadiness: migrationReadiness
    };
  }

  /* =========================================================================
   * 5. Pure-JS Clean PDF 1.4, OOXML .docx & ECMA-376 .pptx Exporters
   * ========================================================================= */
  function toPdfLatin1Bytes(str) {
    var norm = normalizeSmartPunctuation(str);
    var out = new Uint8Array(norm.length);
    for (var i = 0; i < norm.length; i++) {
      var code = norm.charCodeAt(i);
      out[i] = (code >= 0x09 && code <= 0xFF) ? code : 0x3F;
    }
    return out;
  }

  function pdfEscapeLiteral(str) {
    var norm = normalizeSmartPunctuation(str);
    var out = "";
    for (var i = 0; i < norm.length; i++) {
      var code = norm.charCodeAt(i);
      var ch = (code >= 0x20 && code <= 0xFF) ? norm.charAt(i) : "?";
      if (ch === "\\" || ch === "(" || ch === ")") out += "\\" + ch;
      else out += ch;
    }
    return out;
  }

  function wrapLines(text, maxWidth) {
    var norm = normalizeSmartPunctuation(text).replace(/\s+/g, " ").trim();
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
      ["F1", "Source: " + doc.relativePath + " | Size: " + formatBytes(doc.sizeBytes) + " | VergeDocs Publisher Rescue", 9]
    ];

    var mediaKeys = Object.keys(doc.mediaCounts || {});
    if (mediaKeys.length) {
      var mediaDesc = mediaKeys.sort().map(function (k) { return k + ": " + doc.mediaCounts[k]; }).join(", ");
      lines.push(["F1", "Embedded media detected: " + mediaDesc, 9]);
    }
    lines.push(["F1", new Array(87).join("-"), 9]);

    for (var p = 0; p < doc.paragraphs.length; p++) {
      var wrapped = wrapLines(doc.paragraphs[p], 84);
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
        escXml("Source: " + doc.relativePath + " (" + formatBytes(doc.sizeBytes) + ") -- Extracted offline by VergeDocs Publisher Rescue") +
      '</w:t></w:r></w:p>'
    ];

    var mediaKeys = Object.keys(doc.mediaCounts || {});
    if (mediaKeys.length) {
      var mediaDesc = mediaKeys.sort().map(function (k) { return k + ": " + doc.mediaCounts[k]; }).join(", ");
      paraParts.push('<w:p><w:r><w:t xml:space="preserve">' + escXml("Embedded media assets detected: " + mediaDesc) + '</w:t></w:r></w:p>');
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
      "complexity_score",
      "complexity_band",
      "migration_readiness",
      "notes"
    ];
    var lines = [headers.map(csvCell).join(",")];
    for (var i = 0; i < items.length; i++) {
      var it = items[i];
      lines.push([
        it.relativePath,
        it.sizeBytes,
        it.status,
        it.oleVersion,
        it.streamNames.length,
        it.estimatedPages,
        it.wordCount,
        it.totalMedia,
        it.complexityScore,
        it.complexityBand,
        it.migrationReadiness,
        it.valid ? (it.fontsDetected.length ? ("Fonts: " + it.fontsDetected.join("; ")) : "Clean OLE2 container") : it.errorDetail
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
          message: "Browser WebCrypto API requires HTTPS or localhost. Open on https://vergedocs.com or use the offline desktop app."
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
            message: "Browser Ed25519 verification unavailable (" + (err && err.message ? err.message : "unsupported browser") + ")."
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
   * 9. Interactive UI Controller (Multi-File + Folder Auditor + Exporter)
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

  function initPubBrowserEngine() {
    var root = document.querySelector("[data-pub-browser-engine]");
    if (!root) return;

    var dropEl = root.querySelector("[data-pub-drop]");
    var fileStatus = root.querySelector("[data-pub-file-status]");
    var sampleBtn = root.querySelector("[data-pub-sample]");
    var filesInput = root.querySelector("[data-pub-files]");
    var folderInput = root.querySelector("[data-pub-folder]");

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
    var auditHtmlBtn = root.querySelector("[data-pub-download-audit-html]");
    var auditCsvBtn = root.querySelector("[data-pub-download-audit-csv]");
    var convertBtn = root.querySelector("[data-pub-convert-btn]");
    var unlockCta = root.querySelector("[data-pub-unlock-cta]");
    var timingEl = root.querySelector("[data-pub-timing]");

    var state = {
      items: [],
      selectedIndex: 0,
      viewTab: "inventory",
      targetFormat: "pdf", /* "pdf" | "docx" | "pptx" | "all" */
      activeLicense: null,
      lastAuditMs: 0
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

    function updateFormatControls() {
      var licensed = isLicensed();
      if (!licensed && state.targetFormat !== "pdf") {
        state.targetFormat = "pdf";
      }

      formatBtns.forEach(function (btn) {
        var fmt = btn.getAttribute("data-pub-format");
        var locked = !licensed && fmt !== "pdf";
        btn.disabled = locked;
        btn.setAttribute("aria-disabled", locked ? "true" : "false");
        btn.classList.toggle("is-locked", locked);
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

      if (auditHtmlBtn) auditHtmlBtn.disabled = total === 0;
      if (auditCsvBtn) auditCsvBtn.disabled = total === 0;

      if (convertBtn) {
        if (validCount === 0) {
          convertBtn.disabled = true;
          convertBtn.textContent = "Convert & Download";
        } else if (!licensed) {
          var capped = Math.min(validCount, TRIAL_MAX_PDF_FILES);
          convertBtn.disabled = false;
          if (validCount > TRIAL_MAX_PDF_FILES) {
            convertBtn.textContent = "Convert " + capped + " of " + validCount + " to PDF (Trial)";
          } else {
            convertBtn.textContent = "Convert " + capped + " to PDF" + (capped > 1 ? " (.zip)" : " (.pdf)");
          }
        } else {
          convertBtn.disabled = false;
          var fmtLabel = state.targetFormat === "all"
            ? "PDF + DOCX + PPTX (.zip)"
            : (state.targetFormat.toUpperCase() + (validCount > 1 ? " (.zip)" : " (." + state.targetFormat + ")"));
          convertBtn.textContent = "Convert All " + validCount + " → " + fmtLabel;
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
          licBadgeText.textContent = "Unlocked · " + c.tierLabel + " License (" + c.holder + " · " + expLabel + ") — Unlimited Mac & Windows offline bulk PDF, DOCX & PPTX ZIP export active";
        } else {
          licBadgeText.textContent = "Free Browser Trial (Unlimited EOL Audit + up to 3 .pub → PDF) — Paste a vd_pub_v1 license key to unlock unlimited bulk PDF, DOCX & PPTX ZIP export on Mac & Windows";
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
        if (selectedFileLabel) selectedFileLabel.textContent = "No .pub file selected";
        if (storyMount) storyMount.innerHTML = '<p class="vd-w1-story-para">Load the sample archive or select local .pub files to preview extracted story text.</p>';
        if (streamsTbody) streamsTbody.innerHTML = '<tr><td colspan="4">No OLE2 streams loaded.</td></tr>';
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
          storyMount.innerHTML = it.paragraphs.slice(0, 14).map(function (p) {
            return '<p class="vd-w1-story-para">' + escHtml(p) + '</p>';
          }).join("");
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
        }
      }

      if (fileStatus) {
        if (!total) {
          fileStatus.textContent = "Ready — click Load Sample .pub Archive, choose files, or select an entire folder";
        } else {
          fileStatus.textContent = total + " file" + (total === 1 ? "" : "s") + " loaded (" + validCount + " valid .pub · " + formatBytes(totalBytes) + ") — 0 bytes uploaded";
        }
      }

      if (kpiMount) {
        if (total > 0 && validCount === 0) {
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
              '<span class="vd-w1-kpi-sub">' + (rejectedCount ? (escHtml(rejectedCount) + ' invalid / spoofed rejected') : 'All containers verified CFBF') + '</span>',
            '</div>',
            '<div class="vd-w1-kpi">',
              '<span class="vd-w1-kpi-label">Est. Pages &amp; Words</span>',
              '<span class="vd-w1-kpi-val">' + escHtml(totalPages) + ' Pages</span>',
              '<span class="vd-w1-kpi-sub">' + escHtml(totalWords.toLocaleString("en-US")) + ' extracted story words</span>',
            '</div>',
            '<div class="vd-w1-kpi">',
              '<span class="vd-w1-kpi-label">Embedded Media</span>',
              '<span class="vd-w1-kpi-val">' + escHtml(totalMedia) + ' Assets</span>',
              '<span class="vd-w1-kpi-sub">Unlimited EOL Audit Report FREE</span>',
            '</div>'
          ].join("");
        }
      }

      if (inventoryTbody) {
        if (!total) {
          inventoryTbody.innerHTML = '<tr><td colspan="6">No files loaded yet.</td></tr>';
        } else {
          inventoryTbody.innerHTML = items.map(function (it, idx) {
            var rowCls = [];
            if (!it.valid) rowCls.push("is-row-error");
            if (idx === state.selectedIndex) rowCls.push("is-row-selected");
            var pillCls = it.valid ? "vd-pub-pill--ok" : "vd-pub-pill--fail";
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

      if (timingEl) {
        var ms = state.lastAuditMs < 1 ? state.lastAuditMs.toFixed(2) : state.lastAuditMs.toFixed(1);
        timingEl.textContent = "Audited " + total + " file" + (total === 1 ? "" : "s") + " locally in " + ms + " ms · 0 bytes uploaded";
      }

      renderSelectedDetail();
      updateFormatControls();
      updateActionButtons();
    }

    function loadParsedItems(parsedList, elapsedMs) {
      state.items = parsedList;
      state.selectedIndex = 0;
      state.lastAuditMs = elapsedMs;
      setExportNotice("", "");
      renderAll();
    }

    function loadSampleArchive() {
      var t0 = performance.now();
      var rawList = buildSamplePubArchive();
      var parsed = rawList.map(function (entry) {
        return inspectPubFileBytes(entry.bytes, entry.relativePath);
      });
      loadParsedItems(parsed, performance.now() - t0);
    }

    function handleFileList(fileList, fromFolder) {
      if (!fileList || !fileList.length) return;
      var arr = Array.prototype.slice.call(fileList);
      /* When selecting an entire directory, filter to .pub files unless none exist (so spoofed/mixed uploads still show clear errors). */
      if (fromFolder) {
        var pubOnly = arr.filter(function (f) { return /\.pub$/i.test(f.name || ""); });
        if (pubOnly.length) arr = pubOnly;
      }
      var t0 = performance.now();
      Promise.all(arr.map(function (file) {
        var rel = (file.webkitRelativePath && file.webkitRelativePath.trim()) ? file.webkitRelativePath : file.name;
        return readFileAsUint8Array(file)
          .then(function (bytes) { return inspectPubFileBytes(bytes, rel); })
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
              wordCount: 0,
              charCount: 0,
              estimatedPages: 0,
              mediaCounts: {},
              totalMedia: 0,
              fontsDetected: [],
              complexityScore: 0,
              complexityBand: "Invalid",
              migrationReadiness: "Blocked — I/O Read Error"
            };
          });
      })).then(function (parsed) {
        loadParsedItems(parsed, performance.now() - t0);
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
      var validItems = getValidItems();
      if (!validItems.length) {
        setExportNotice("warn", "No valid Microsoft Publisher (.pub) files available to convert.");
        return;
      }

      var licensed = isLicensed();
      var fmt = state.targetFormat;

      /* Hard cryptographic license gate: block DOCX, PPTX, and All-3 when unlicensed */
      if (!licensed && fmt !== "pdf") {
        setExportNotice("warn", "DOCX and PPTX export require a valid vd_pub_v1 license key. Free Trial converts up to 3 .pub files to PDF.");
        return;
      }

      if (!licensed) {
        /* Free Trial: strictly cap at TRIAL_MAX_PDF_FILES (3) PDF exports */
        var cappedItems = validItems.slice(0, TRIAL_MAX_PDF_FILES);
        if (cappedItems.length === 1) {
          var singlePdf = buildPdfBytes(cappedItems[0]);
          triggerLocalDownload(safeDownloadFilename(cappedItems[0].filename, "pdf"), singlePdf, "application/pdf");
          setExportNotice("ok", "Exported 1 .pub file to PDF locally in browser RAM.");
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
                "VergeDocs Publisher Rescue — Free Browser Trial Export\r\n" +
                "Converted " + cappedItems.length + " of " + validItems.length + " valid .pub files to PDF (Free Trial cap: 3 files).\r\n" +
                "Unlock unlimited bulk PDF, DOCX, and PPTX ZIP export with a one-time vd_pub_v1 license key at https://vergedocs.com/tools/publisher-rescue/#publisher-pricing\r\n"
              )
            });
          }
          var trialZip = buildPkzip(trialEntries);
          triggerLocalDownload("vergedocs_pub_trial_pdfs.zip", trialZip, "application/zip");
          if (validItems.length > TRIAL_MAX_PDF_FILES) {
            setExportNotice("warn", "Free Trial exported 3 of " + validItems.length + " valid .pub files to PDF (capped at 3). Paste a vd_pub_v1 license key to convert all " + validItems.length + " files and unlock DOCX/PPTX.");
          } else {
            setExportNotice("ok", "Exported " + cappedItems.length + " .pub files to PDF locally in browser RAM.");
          }
        }
        return;
      }

      /* Licensed (vd_pub_v1): unlimited bulk PDF / DOCX / PPTX / All-3 export */
      if (validItems.length === 1 && fmt !== "all") {
        var onlyDoc = validItems[0];
        if (fmt === "pdf") {
          triggerLocalDownload(safeDownloadFilename(onlyDoc.filename, "pdf"), buildPdfBytes(onlyDoc), "application/pdf");
        } else if (fmt === "docx") {
          triggerLocalDownload(safeDownloadFilename(onlyDoc.filename, "docx"), buildDocxBytes(onlyDoc), "application/vnd.openxmlformats-officedocument.wordprocessingml.document");
        } else if (fmt === "pptx") {
          triggerLocalDownload(safeDownloadFilename(onlyDoc.filename, "pptx"), buildPptxBytes(onlyDoc), "application/vnd.openxmlformats-officedocument.presentationml.presentation");
        }
        setExportNotice("ok", "Converted " + onlyDoc.filename + " to " + fmt.toUpperCase() + " locally in browser RAM.");
        return;
      }

      var targetFormats = fmt === "all" ? ["pdf", "docx", "pptx"] : [fmt];
      var zipEntries = [];

      for (var i = 0; i < validItems.length; i++) {
        var doc = validItems[i];
        for (var f = 0; f < targetFormats.length; f++) {
          var tf = targetFormats[f];
          if (tf === "pdf") {
            zipEntries.push({ name: replaceExt(doc.relativePath, "pdf"), data: buildPdfBytes(doc) });
          } else if (tf === "docx") {
            zipEntries.push({ name: replaceExt(doc.relativePath, "docx"), data: buildDocxBytes(doc) });
          } else if (tf === "pptx") {
            zipEntries.push({ name: replaceExt(doc.relativePath, "pptx"), data: buildPptxBytes(doc) });
          }
        }
      }

      zipEntries.push({
        name: "migration-audit-report.csv",
        data: encodeUtf8(buildEolAuditCsvReport(state.items))
      });
      zipEntries.push({
        name: "migration-audit-report.html",
        data: encodeUtf8(buildEolAuditHtmlReport(state.items))
      });

      var batchZip = buildPkzip(zipEntries);
      var zipLabel = fmt === "all" ? "vergedocs_publisher_rescue_all_formats.zip" : ("vergedocs_publisher_rescue_" + fmt + "_batch.zip");
      triggerLocalDownload(zipLabel, batchZip, "application/zip");
      setExportNotice("ok", "Exported all " + validItems.length + " .pub files (" + targetFormats.join(" + ").toUpperCase() + ") + EOL Audit Report to " + zipLabel + " locally in browser RAM.");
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
          setExportNotice("warn", fmt.toUpperCase() + " export requires a valid vd_pub_v1 license key.");
          return;
        }
        state.targetFormat = fmt;
        setExportNotice("", "");
        updateFormatControls();
        updateActionButtons();
      });
    });

    if (auditHtmlBtn) {
      auditHtmlBtn.addEventListener("click", function () {
        if (!state.items.length) return;
        var html = buildEolAuditHtmlReport(state.items);
        triggerLocalDownload("vergedocs-publisher-eol-audit-report.html", html, "text/html;charset=utf-8");
        setExportNotice("ok", "Downloaded free Oct 2026 Publisher EOL Migration Audit Report (.html) for all " + state.items.length + " files.");
      });
    }

    if (auditCsvBtn) {
      auditCsvBtn.addEventListener("click", function () {
        if (!state.items.length) return;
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
        if (licInput) licInput.value = "";
        setLicenseMessage("", "License key removed from this browser. Reverted to Free Browser Trial (unlimited EOL audit + up to 3 PDFs).");
        setExportNotice("", "");
        updateLicenseUi();
      });
    }

    /* Hydrate immediately with realistic 5-file sample archive */
    loadSampleArchive();
    updateLicenseUi();

    /* Auto-restore saved offline license key if present in localStorage */
    var savedToken = loadSavedPubLicenseToken();
    if (savedToken) {
      applyLicenseToken(savedToken, false);
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initPubBrowserEngine);
  } else {
    initPubBrowserEngine();
  }
})();
