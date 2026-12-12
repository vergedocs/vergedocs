/* VergeDocs Client-Side Binary Parser & Zero-Upload Playground Engine
 * 100% local in-browser parsing — zero network requests, zero uploads, zero external CDN dependencies.
 * Supports: .xer, .vsdx, .ods, .rtf, .eml, .msg, .mpp, .pub, .wpd, .mdb/.accdb, .xps/.oxps, IRS FIRE 1099, CSV/TSV.
 * © 2026 VergeDocs — https://vergedocs.com
 */
(function () {
  "use strict";

  /* -------------------------------------------------------------------------
   * 1. Low-Level Utilities, Encoding & Pure-JS SHA-256 / CRC32
   * ------------------------------------------------------------------------- */
  var textDecoderUtf8 = typeof TextDecoder !== "undefined" ? new TextDecoder("utf-8", { fatal: false }) : null;
  var textDecoderUtf16 = typeof TextDecoder !== "undefined" ? new TextDecoder("utf-16le", { fatal: false }) : null;
  var textEncoderUtf8 = typeof TextEncoder !== "undefined" ? new TextEncoder() : null;

  function encodeUtf8(str) {
    if (textEncoderUtf8) return textEncoderUtf8.encode(str);
    var out = [];
    for (var i = 0; i < str.length; i++) {
      var c = str.charCodeAt(i);
      if (c < 128) out.push(c);
      else if (c < 2048) out.push(192 | (c >> 6), 128 | (c & 63));
      else out.push(224 | (c >> 12), 128 | ((c >> 6) & 63), 128 | (c & 63));
    }
    return new Uint8Array(out);
  }

  function decodeUtf8(bytes) {
    if (!bytes || !bytes.length) return "";
    if (textDecoderUtf8) return textDecoderUtf8.decode(bytes);
    var s = "";
    for (var i = 0; i < bytes.length; i++) s += String.fromCharCode(bytes[i]);
    return s;
  }

  function decodeCp1252Byte(b) {
    var cp1252Extra = {
      0x80: "\u20AC", 0x82: "\u201A", 0x83: "\u0192", 0x84: "\u201E", 0x85: "\u2026",
      0x86: "\u2020", 0x87: "\u2021", 0x88: "\u02C6", 0x89: "\u2030", 0x8A: "\u0160",
      0x8B: "\u2039", 0x8C: "\u0152", 0x8E: "\u017D", 0x91: "\u2018", 0x92: "\u2019",
      0x93: "\u201C", 0x94: "\u201D", 0x95: "\u2022", 0x96: "\u2013", 0x97: "\u2014",
      0x98: "\u02DC", 0x99: "\u2122", 0x9A: "\u0161", 0x9B: "\u203A", 0x9C: "\u0153",
      0x9E: "\u017E", 0x9F: "\u0178"
    };
    if (b >= 0x80 && b <= 0x9F && cp1252Extra[b]) return cp1252Extra[b];
    return String.fromCharCode(b);
  }

  function decodeUtf16Le(bytes) {
    if (!bytes || bytes.length < 2) return "";
    if (textDecoderUtf16) return textDecoderUtf16.decode(bytes);
    var out = [];
    for (var i = 0; i + 1 < bytes.length; i += 2) {
      out.push(String.fromCharCode(bytes[i] | (bytes[i + 1] << 8)));
    }
    return out.join("");
  }

  function escapeHtml(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function escapeMdCell(str) {
    return String(str == null ? "" : str)
      .replace(/\r?\n/g, " ")
      .replace(/\|/g, "\\|")
      .trim();
  }

  function formatBytes(bytes) {
    if (bytes < 1024) return bytes + " B";
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
    return (bytes / (1024 * 1024)).toFixed(2) + " MB";
  }

  function formatMoneyCents(cents) {
    var sign = cents < 0 ? "-" : "";
    var abs = Math.abs(Math.round(cents));
    var dollars = String(Math.floor(abs / 100)).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
    var rem = abs % 100;
    return sign + "$" + dollars + "." + (rem < 10 ? "0" : "") + rem;
  }

  function formatPlainDollars(cents) {
    var sign = cents < 0 ? "-" : "";
    var abs = Math.abs(Math.round(cents));
    var dollars = Math.floor(abs / 100);
    var rem = abs % 100;
    return sign + dollars + "." + (rem < 10 ? "0" : "") + rem;
  }

  function mdTable(headers, rows, maxRows) {
    var subset = maxRows && rows.length > maxRows ? rows.slice(0, maxRows) : rows;
    var head = "| " + headers.map(escapeMdCell).join(" | ") + " |";
    var sep = "| " + headers.map(function () { return "---"; }).join(" | ") + " |";
    var body = subset.map(function (r) {
      return "| " + headers.map(function (_, idx) { return escapeMdCell(r[idx] !== undefined ? r[idx] : ""); }).join(" | ") + " |";
    });
    return [head, sep].concat(body).join("\n");
  }

  function csvEscape(val) {
    var s = String(val == null ? "" : val);
    if (/[",\r\n]/.test(s)) {
      return '"' + s.replace(/"/g, '""') + '"';
    }
    return s;
  }

  function buildCsvFromRows(headers, rows) {
    var lines = [headers.map(csvEscape).join(",")];
    rows.forEach(function (r) {
      lines.push(headers.map(function (_, idx) {
        return csvEscape(r[idx] !== undefined ? r[idx] : "");
      }).join(","));
    });
    return lines.join("\n");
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

  var CRC_TABLE = (function () {
    var t = new Uint32Array(256);
    for (var n = 0; n < 256; n++) {
      var c = n;
      for (var k = 0; k < 8; k++) {
        c = (c & 1) ? (0xEDB88320 ^ (c >>> 1)) : (c >>> 1);
      }
      t[n] = c >>> 0;
    }
    return t;
  })();

  function crc32(bytes) {
    var c = 0xFFFFFFFF;
    for (var i = 0; i < bytes.length; i++) {
      c = CRC_TABLE[(c ^ bytes[i]) & 0xFF] ^ (c >>> 8);
    }
    return (c ^ 0xFFFFFFFF) >>> 0;
  }

  /* Pure-JS synchronous SHA-256 for zero-network attachment & Bates Chain-of-Custody hashes */
  function sha256Hex(bytes) {
    var K = [
      0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
      0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
      0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
      0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
      0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
      0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
      0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
      0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2
    ];
    var H = [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19];
    var len = bytes.length;
    var bitLen = len * 8;
    var paddedLen = ((len + 9 + 63) >> 6) << 6;
    var padded = new Uint8Array(paddedLen);
    padded.set(bytes);
    padded[len] = 0x80;
    var hi = Math.floor(bitLen / 0x100000000);
    var lo = bitLen >>> 0;
    padded[paddedLen - 8] = (hi >>> 24) & 0xff;
    padded[paddedLen - 7] = (hi >>> 16) & 0xff;
    padded[paddedLen - 6] = (hi >>> 8) & 0xff;
    padded[paddedLen - 5] = hi & 0xff;
    padded[paddedLen - 4] = (lo >>> 24) & 0xff;
    padded[paddedLen - 3] = (lo >>> 16) & 0xff;
    padded[paddedLen - 2] = (lo >>> 8) & 0xff;
    padded[paddedLen - 1] = lo & 0xff;

    var w = new Int32Array(64);
    function rotr(x, n) { return (x >>> n) | (x << (32 - n)); }

    for (var off = 0; off < paddedLen; off += 64) {
      for (var i = 0; i < 16; i++) {
        var j = off + i * 4;
        w[i] = (padded[j] << 24) | (padded[j + 1] << 16) | (padded[j + 2] << 8) | padded[j + 3];
      }
      for (var i2 = 16; i2 < 64; i2++) {
        var s0 = rotr(w[i2 - 15], 7) ^ rotr(w[i2 - 15], 18) ^ (w[i2 - 15] >>> 3);
        var s1 = rotr(w[i2 - 2], 17) ^ rotr(w[i2 - 2], 19) ^ (w[i2 - 2] >>> 10);
        w[i2] = (w[i2 - 16] + s0 + w[i2 - 7] + s1) | 0;
      }
      var a = H[0], b = H[1], c = H[2], d = H[3], e = H[4], f = H[5], g = H[6], h = H[7];
      for (var k = 0; k < 64; k++) {
        var S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
        var ch = (e & f) ^ ((~e) & g);
        var temp1 = (h + S1 + ch + K[k] + w[k]) | 0;
        var S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
        var maj = (a & b) ^ (a & c) ^ (b & c);
        var temp2 = (S0 + maj) | 0;
        h = g; g = f; f = e; e = (d + temp1) | 0;
        d = c; c = b; b = a; a = (temp1 + temp2) | 0;
      }
      H[0] = (H[0] + a) | 0; H[1] = (H[1] + b) | 0; H[2] = (H[2] + c) | 0; H[3] = (H[3] + d) | 0;
      H[4] = (H[4] + e) | 0; H[5] = (H[5] + f) | 0; H[6] = (H[6] + g) | 0; H[7] = (H[7] + h) | 0;
    }
    return H.map(function (x) {
      return ("00000000" + (x >>> 0).toString(16)).slice(-8);
    }).join("");
  }

  /* Extract printable UTF-16LE and ASCII text runs (mirrors airgap-engine/ole2_parser.py) */
  function extractUtf16LeRuns(bytes, minChars, maxRuns) {
    minChars = minChars || 3;
    maxRuns = maxRuns || 600;
    var runs = [];
    var seen = {};
    var i = 0;
    var n = bytes.length;
    while (i + 1 < n && runs.length < maxRuns) {
      var chars = [];
      var j = i;
      while (j + 1 < n) {
        var lo = bytes[j];
        var hi = bytes[j + 1];
        if (hi === 0 && ((lo >= 0x20 && lo <= 0x7E) || lo === 0x09 || lo === 0x0A || lo === 0x0D)) {
          chars.push(String.fromCharCode(lo));
          j += 2;
        } else {
          break;
        }
      }
      if (chars.length >= minChars) {
        var s = chars.join("").replace(/\s+/g, " ").trim();
        if (s.length >= minChars && !seen[s]) {
          seen[s] = true;
          runs.push(s);
        }
        i = j + 2;
      } else {
        i += 2;
      }
    }
    return runs;
  }

  function extractAsciiRuns(bytes, minChars, maxRuns) {
    minChars = minChars || 4;
    maxRuns = maxRuns || 600;
    var runs = [];
    var seen = {};
    var buf = [];
    for (var i = 0; i <= bytes.length; i++) {
      var b = i < bytes.length ? bytes[i] : 0;
      if ((b >= 0x20 && b <= 0x7E) || b === 0x09) {
        buf.push(String.fromCharCode(b));
      } else {
        if (buf.length >= minChars && runs.length < maxRuns) {
          var s = buf.join("").replace(/\s+/g, " ").trim();
          if (s.length >= minChars && !seen[s]) {
            seen[s] = true;
            runs.push(s);
          }
        }
        buf = [];
      }
    }
    return runs;
  }

  /* -------------------------------------------------------------------------
   * 2. Zero-Network ZIP Reader (DecompressionStream + Pure-JS RFC 1951 Fallback)
   * ------------------------------------------------------------------------- */
  function inflateRawPureJS(src) {
    var pos = 0;
    var bitBuf = 0;
    var bitCnt = 0;

    function needBits(n) {
      while (bitCnt < n) {
        if (pos >= src.length) throw new Error("Unexpected end of DEFLATE stream");
        bitBuf |= src[pos++] << bitCnt;
        bitCnt += 8;
      }
    }

    function readBits(n) {
      if (n === 0) return 0;
      needBits(n);
      var v = bitBuf & ((1 << n) - 1);
      bitBuf >>>= n;
      bitCnt -= n;
      return v;
    }

    function alignByte() {
      bitBuf = 0;
      bitCnt = 0;
    }

    function buildTree(lengths) {
      var maxLen = 0;
      for (var i = 0; i < lengths.length; i++) {
        if (lengths[i] > maxLen) maxLen = lengths[i];
      }
      if (maxLen === 0) return { maxLen: 0, table: {} };
      var count = new Int32Array(maxLen + 1);
      for (var j = 0; j < lengths.length; j++) {
        if (lengths[j] > 0) count[lengths[j]]++;
      }
      var nextCode = new Int32Array(maxLen + 1);
      var code = 0;
      for (var bits = 1; bits <= maxLen; bits++) {
        code = (code + count[bits - 1]) << 1;
        nextCode[bits] = code;
      }
      var lookup = {};
      for (var sym = 0; sym < lengths.length; sym++) {
        var len = lengths[sym];
        if (len !== 0) {
          var c = nextCode[len]++;
          var rev = 0;
          for (var b = 0; b < len; b++) {
            rev = (rev << 1) | ((c >>> b) & 1);
          }
          lookup[(len << 16) | rev] = sym;
        }
      }
      return { maxLen: maxLen, lookup: lookup };
    }

    function decodeSym(tree) {
      var rev = 0;
      for (var len = 1; len <= tree.maxLen; len++) {
        rev |= readBits(1) << (len - 1);
        var key = (len << 16) | rev;
        if (tree.lookup[key] !== undefined) return tree.lookup[key];
      }
      throw new Error("Invalid Huffman code in DEFLATE stream");
    }

    var fixedLitLen = (function () {
      var l = new Uint8Array(288);
      for (var i = 0; i <= 143; i++) l[i] = 8;
      for (var i2 = 144; i2 <= 255; i2++) l[i2] = 9;
      for (var i3 = 256; i3 <= 279; i3++) l[i3] = 7;
      for (var i4 = 280; i4 <= 287; i4++) l[i4] = 8;
      return buildTree(l);
    })();
    var fixedDist = (function () {
      var l = new Uint8Array(32);
      for (var i = 0; i < 32; i++) l[i] = 5;
      return buildTree(l);
    })();

    var LEN_BASE = [3,4,5,6,7,8,9,10,11,13,15,17,19,23,27,31,35,43,51,59,67,83,99,115,131,163,195,227,258];
    var LEN_EXTRA = [0,0,0,0,0,0,0,0,1,1,1,1,2,2,2,2,3,3,3,3,4,4,4,4,5,5,5,5,0];
    var DIST_BASE = [1,2,3,4,5,7,9,13,17,25,33,49,65,97,129,193,257,385,513,769,1025,1537,2049,3073,4097,6145,8193,12289,16385,24577];
    var DIST_EXTRA = [0,0,0,0,1,1,2,2,3,3,4,4,5,5,6,6,7,7,8,8,9,9,10,10,11,11,12,12,13,13];
    var CL_ORDER = [16,17,18,0,8,7,9,6,10,5,11,4,12,3,13,2,14,1,15];

    var out = [];
    var bfinal = 0;
    while (!bfinal) {
      bfinal = readBits(1);
      var btype = readBits(2);
      if (btype === 0) {
        alignByte();
        if (pos + 4 > src.length) throw new Error("Truncated stored DEFLATE block");
        var len = src[pos] | (src[pos + 1] << 8);
        pos += 4; // skip LEN + NLEN
        if (pos + len > src.length) throw new Error("Truncated stored block payload");
        for (var k = 0; k < len; k++) out.push(src[pos++]);
      } else if (btype === 1 || btype === 2) {
        var litTree = fixedLitLen;
        var distTree = fixedDist;
        if (btype === 2) {
          var hlit = readBits(5) + 257;
          var hdist = readBits(5) + 1;
          var hclen = readBits(4) + 4;
          var clLens = new Uint8Array(19);
          for (var c = 0; c < hclen; c++) clLens[CL_ORDER[c]] = readBits(3);
          var clTree = buildTree(clLens);
          var totalCodes = hlit + hdist;
          var allLens = new Uint8Array(totalCodes);
          var idx = 0;
          while (idx < totalCodes) {
            var s = decodeSym(clTree);
            if (s < 16) {
              allLens[idx++] = s;
            } else if (s === 16) {
              var rep16 = readBits(2) + 3;
              var prev = idx > 0 ? allLens[idx - 1] : 0;
              while (rep16-- > 0 && idx < totalCodes) allLens[idx++] = prev;
            } else if (s === 17) {
              var rep17 = readBits(3) + 3;
              while (rep17-- > 0 && idx < totalCodes) allLens[idx++] = 0;
            } else {
              var rep18 = readBits(7) + 11;
              while (rep18-- > 0 && idx < totalCodes) allLens[idx++] = 0;
            }
          }
          litTree = buildTree(allLens.subarray(0, hlit));
          distTree = buildTree(allLens.subarray(hlit));
        }
        while (true) {
          var sym = decodeSym(litTree);
          if (sym < 256) {
            out.push(sym);
          } else if (sym === 256) {
            break;
          } else {
            var lIdx = sym - 257;
            var matchLen = LEN_BASE[lIdx] + readBits(LEN_EXTRA[lIdx]);
            var dSym = decodeSym(distTree);
            var dist = DIST_BASE[dSym] + readBits(DIST_EXTRA[dSym]);
            for (var m = 0; m < matchLen; m++) {
              out.push(out[out.length - dist]);
            }
          }
        }
      } else {
        throw new Error("Invalid DEFLATE block type 3");
      }
    }
    return new Uint8Array(out);
  }

  function decompressDeflateRaw(compressed) {
    if (typeof DecompressionStream === "function") {
      try {
        var ds = new DecompressionStream("deflate-raw");
        var writer = ds.writable.getWriter();
        writer.write(compressed);
        writer.close();
        return new Response(ds.readable).arrayBuffer().then(function (ab) {
          return new Uint8Array(ab);
        }).catch(function () {
          return inflateRawPureJS(compressed);
        });
      } catch (_e) {
        return Promise.resolve(inflateRawPureJS(compressed));
      }
    }
    return Promise.resolve(inflateRawPureJS(compressed));
  }

  function readZip(bytes) {
    if (!bytes || bytes.length < 22) {
      return Promise.reject(new Error("Invalid or truncated ZIP archive."));
    }
    var minOff = Math.max(0, bytes.length - 65557);
    var eocdOff = -1;
    for (var i = bytes.length - 22; i >= minOff; i--) {
      if (bytes[i] === 0x50 && bytes[i + 1] === 0x4B && bytes[i + 2] === 0x05 && bytes[i + 3] === 0x06) {
        eocdOff = i;
        break;
      }
    }
    if (eocdOff < 0) {
      return Promise.reject(new Error("ZIP End-of-Central-Directory signature not found."));
    }
    var totalEntries = readU16(bytes, eocdOff + 10);
    var cdSize = readU32(bytes, eocdOff + 12);
    var cdOffset = readU32(bytes, eocdOff + 16);
    if (totalEntries > 2000) {
      return Promise.reject(new Error("Archive exceeds safe browser entry limit (" + totalEntries + ")."));
    }
    if (cdOffset + cdSize > bytes.length) {
      return Promise.reject(new Error("ZIP Central Directory offset out of bounds."));
    }

    var entries = [];
    var ptr = cdOffset;
    var totalUncompressed = 0;
    for (var e = 0; e < totalEntries && ptr + 46 <= bytes.length; e++) {
      if (readU32(bytes, ptr) !== 0x02014B50) break;
      var method = readU16(bytes, ptr + 10);
      var compSize = readU32(bytes, ptr + 20);
      var uncompSize = readU32(bytes, ptr + 24);
      var nameLen = readU16(bytes, ptr + 28);
      var extraLen = readU16(bytes, ptr + 30);
      var commentLen = readU16(bytes, ptr + 32);
      var localOff = readU32(bytes, ptr + 42);
      var name = decodeUtf8(bytes.subarray(ptr + 46, ptr + 46 + nameLen));
      ptr += 46 + nameLen + extraLen + commentLen;

      if (name.indexOf("..") !== -1 || name.charAt(0) === "/") {
        return Promise.reject(new Error("Path traversal entry rejected: " + name));
      }
      totalUncompressed += uncompSize;
      if (totalUncompressed > 64 * 1024 * 1024) {
        return Promise.reject(new Error("Archive uncompressed size exceeds 64 MiB browser safety cap."));
      }
      if (name.slice(-1) === "/") continue;
      if (localOff + 30 > bytes.length || readU32(bytes, localOff) !== 0x04034B50) continue;
      var lfNameLen = readU16(bytes, localOff + 26);
      var lfExtraLen = readU16(bytes, localOff + 28);
      var dataStart = localOff + 30 + lfNameLen + lfExtraLen;
      var compSlice = bytes.subarray(dataStart, dataStart + compSize);
      entries.push({ name: name, method: method, compSlice: compSlice });
    }

    var fileMap = {};
    var tasks = entries.map(function (ent) {
      if (ent.method === 0) {
        fileMap[ent.name] = ent.compSlice;
        return Promise.resolve();
      }
      if (ent.method === 8) {
        return decompressDeflateRaw(ent.compSlice).then(function (plain) {
          fileMap[ent.name] = plain;
        });
      }
      return Promise.reject(new Error("Unsupported ZIP compression method (" + ent.method + ") for " + ent.name));
    });

    return Promise.all(tasks).then(function () {
      return {
        files: fileMap,
        names: Object.keys(fileMap),
        getText: function (path) {
          return fileMap[path] ? decodeUtf8(fileMap[path]) : "";
        }
      };
    });
  }

  /* Pure-JS ZIP Builder (Stored Method 0 + CRC32) for genuine in-browser binary sample fixtures */
  function buildZip(fileMap) {
    var names = Object.keys(fileMap);
    var localParts = [];
    var cdParts = [];
    var offset = 0;

    names.forEach(function (name) {
      var nameBytes = encodeUtf8(name);
      var payload = typeof fileMap[name] === "string" ? encodeUtf8(fileMap[name]) : fileMap[name];
      var crc = crc32(payload);

      var lfh = new Uint8Array(30 + nameBytes.length);
      writeU32(lfh, 0, 0x04034B50);
      writeU16(lfh, 4, 20);
      writeU16(lfh, 8, 0); // stored
      writeU32(lfh, 14, crc);
      writeU32(lfh, 18, payload.length);
      writeU32(lfh, 22, payload.length);
      writeU16(lfh, 26, nameBytes.length);
      lfh.set(nameBytes, 30);

      var cd = new Uint8Array(46 + nameBytes.length);
      writeU32(cd, 0, 0x02014B50);
      writeU16(cd, 4, 20);
      writeU16(cd, 6, 20);
      writeU16(cd, 10, 0); // stored
      writeU32(cd, 16, crc);
      writeU32(cd, 20, payload.length);
      writeU32(cd, 24, payload.length);
      writeU16(cd, 28, nameBytes.length);
      writeU32(cd, 42, offset);
      cd.set(nameBytes, 46);

      localParts.push(lfh, payload);
      cdParts.push(cd);
      offset += lfh.length + payload.length;
    });

    var cdSize = cdParts.reduce(function (acc, b) { return acc + b.length; }, 0);
    var eocd = new Uint8Array(22);
    writeU32(eocd, 0, 0x06054B50);
    writeU16(eocd, 8, names.length);
    writeU16(eocd, 10, names.length);
    writeU32(eocd, 12, cdSize);
    writeU32(eocd, 16, offset);

    var totalLen = offset + cdSize + 22;
    var out = new Uint8Array(totalLen);
    var cursor = 0;
    localParts.concat(cdParts, [eocd]).forEach(function (part) {
      out.set(part, cursor);
      cursor += part.length;
    });
    return out;
  }

  /* -------------------------------------------------------------------------
   * 3. Pure-JS OLE2 Compound File Binary Format (CFBF) Reader & Builder
   * ------------------------------------------------------------------------- */
  var OLE2_MAGIC = [0xD0, 0xCF, 0x11, 0xE0, 0xA1, 0xB1, 0x1A, 0xE1];
  var MAXREGSECT = 0xFFFFFFFA;
  var ENDOFCHAIN = 0xFFFFFFFE;
  var FREESECT = 0xFFFFFFFF;
  var NOSTREAM = 0xFFFFFFFF;

  function isOle2(bytes) {
    if (!bytes || bytes.length < 8) return false;
    for (var i = 0; i < 8; i++) {
      if (bytes[i] !== OLE2_MAGIC[i]) return false;
    }
    return true;
  }

  function parseOle2PropertySet(streamData, pidMap) {
    var props = {};
    if (!streamData || streamData.length < 48) return props;
    if (readU16(streamData, 0) !== 0xFFFE) return props;
    var secCount = readU32(streamData, 24);
    if (secCount === 0 || secCount > 16) return props;
    var secOff = readU32(streamData, 44);
    if (secOff + 8 > streamData.length) return props;
    var propCount = Math.min(readU32(streamData, secOff + 4), 128);
    for (var i = 0; i < propCount; i++) {
      var off = secOff + 8 + i * 8;
      if (off + 8 > streamData.length) break;
      var pid = readU32(streamData, off);
      var relOff = readU32(streamData, off + 4);
      var valOff = secOff + relOff;
      if (!pidMap[pid] || valOff + 8 > streamData.length) continue;
      var vtype = readU32(streamData, valOff);
      if (vtype === 30) { // VT_LPSTR
        var slen = readU32(streamData, valOff + 4);
        if (slen > 0 && valOff + 8 + slen <= streamData.length) {
          var s = decodeUtf8(streamData.subarray(valOff + 8, valOff + 8 + slen)).replace(/\0+$/, "").trim();
          if (s) props[pidMap[pid]] = s;
        }
      } else if (vtype === 31) { // VT_LPWSTR
        var wchars = readU32(streamData, valOff + 4);
        if (wchars > 0 && valOff + 8 + wchars * 2 <= streamData.length) {
          var ws = decodeUtf16Le(streamData.subarray(valOff + 8, valOff + 8 + wchars * 2)).replace(/\0+$/, "").trim();
          if (ws) props[pidMap[pid]] = ws;
        }
      }
    }
    return props;
  }

  function parseOle2(bytes) {
    if (!isOle2(bytes) || bytes.length < 512) {
      throw new Error("Input is not a valid OLE2 Compound File Binary container.");
    }
    var minorVersion = readU16(bytes, 24);
    var majorVersion = readU16(bytes, 26);
    var sectorShift = readU16(bytes, 30);
    var miniSectorShift = readU16(bytes, 32);
    var sectorSize = 1 << (sectorShift || 9);
    var miniSectorSize = 1 << (miniSectorShift || 6);
    var firstDirSector = readU32(bytes, 48);
    var miniCutoff = readU32(bytes, 56) || 4096;
    var firstMiniFatSector = readU32(bytes, 60);
    var numMiniFatSectors = readU32(bytes, 64);
    var firstDifatSector = readU32(bytes, 68);
    var numDifatSectors = readU32(bytes, 72);

    function readSector(sid) {
      var start = (sid + 1) * sectorSize;
      if (start < 0 || start >= bytes.length) return new Uint8Array(0);
      return bytes.subarray(start, Math.min(bytes.length, start + sectorSize));
    }

    var difat = [];
    for (var i = 0; i < 109; i++) {
      var s = readU32(bytes, 76 + i * 4);
      if (s <= MAXREGSECT) difat.push(s);
    }
    var dCur = firstDifatSector;
    var dSteps = 0;
    while (dCur <= MAXREGSECT && dSteps < numDifatSectors && dSteps < 1024) {
      dSteps++;
      var dSec = readSector(dCur);
      if (dSec.length < sectorSize) break;
      var slotsPerSec = (sectorSize >> 2) - 1;
      for (var k = 0; k < slotsPerSec; k++) {
        var val = readU32(dSec, k * 4);
        if (val <= MAXREGSECT) difat.push(val);
      }
      dCur = readU32(dSec, slotsPerSec * 4);
    }

    var fat = [];
    for (var f = 0; f < difat.length; f++) {
      var fSec = readSector(difat[f]);
      for (var off = 0; off + 4 <= fSec.length; off += 4) {
        fat.push(readU32(fSec, off));
      }
    }

    function readChain(startSid, table, blockReader, maxBytes) {
      if (startSid > MAXREGSECT) return new Uint8Array(0);
      var chunks = [];
      var total = 0;
      var seen = {};
      var cur = startSid;
      var steps = 0;
      while (cur <= MAXREGSECT && !seen[cur] && steps < 65536) {
        seen[cur] = true;
        steps++;
        var blk = blockReader(cur);
        if (!blk || !blk.length) break;
        chunks.push(blk);
        total += blk.length;
        if (maxBytes != null && total >= maxBytes) break;
        if (cur >= table.length) break;
        cur = table[cur];
      }
      var finalLen = maxBytes != null && maxBytes >= 0 ? Math.min(total, maxBytes) : total;
      var out = new Uint8Array(finalLen);
      var pos = 0;
      for (var c = 0; c < chunks.length && pos < finalLen; c++) {
        var copyLen = Math.min(chunks[c].length, finalLen - pos);
        out.set(chunks[c].subarray(0, copyLen), pos);
        pos += copyLen;
      }
      return out;
    }

    var dirBytes = readChain(firstDirSector, fat, readSector, null);
    var entries = [];
    var dirCount = Math.floor(dirBytes.length / 128);
    for (var sid = 0; sid < dirCount; sid++) {
      var base = sid * 128;
      var objType = dirBytes[base + 66];
      if (objType === 0) {
        entries.push(null);
        continue;
      }
      var nameLen = Math.min(readU16(dirBytes, base + 64), 64);
      var rawName = dirBytes.subarray(base, base + nameLen);
      if (rawName.length >= 2 && rawName[rawName.length - 1] === 0 && rawName[rawName.length - 2] === 0) {
        rawName = rawName.subarray(0, rawName.length - 2);
      }
      var name = decodeUtf16Le(rawName).replace(/\0+$/, "");
      var leftSid = readU32(dirBytes, base + 68);
      var rightSid = readU32(dirBytes, base + 72);
      var childSid = readU32(dirBytes, base + 76);
      var startSec = readU32(dirBytes, base + 116);
      var size = majorVersion >= 4 ? readU32(dirBytes, base + 120) : readU32(dirBytes, base + 120);
      entries.push({
        sid: sid,
        name: name,
        path: name,
        objType: objType,
        typeLabel: objType === 5 ? "root" : objType === 1 ? "storage" : "stream",
        leftSid: leftSid,
        rightSid: rightSid,
        childSid: childSid,
        startSector: startSec,
        size: size
      });
    }

    // Reconstruct tree paths
    var visitedDir = {};
    function walkTree(nodeSid, prefix) {
      if (nodeSid === NOSTREAM || nodeSid >= entries.length || visitedDir[nodeSid]) return;
      visitedDir[nodeSid] = true;
      var ent = entries[nodeSid];
      if (!ent) return;
      walkTree(ent.leftSid, prefix);
      var curPath = prefix ? (prefix + "/" + ent.name) : ent.name;
      ent.path = curPath;
      if (ent.childSid !== NOSTREAM) {
        walkTree(ent.childSid, ent.objType === 5 ? "" : curPath);
      }
      walkTree(ent.rightSid, prefix);
    }
    if (entries[0]) walkTree(entries[0].childSid, "");

    var rootEnt = entries[0];
    var miniStream = rootEnt && rootEnt.startSector <= MAXREGSECT && rootEnt.size > 0
      ? readChain(rootEnt.startSector, fat, readSector, rootEnt.size)
      : new Uint8Array(0);
    var miniFatBytes = firstMiniFatSector <= MAXREGSECT && numMiniFatSectors > 0
      ? readChain(firstMiniFatSector, fat, readSector, numMiniFatSectors * sectorSize)
      : new Uint8Array(0);
    var miniFat = [];
    for (var mf = 0; mf + 4 <= miniFatBytes.length; mf += 4) {
      miniFat.push(readU32(miniFatBytes, mf));
    }

    function readMiniSector(msid) {
      var off = msid * miniSectorSize;
      if (off < 0 || off >= miniStream.length) return new Uint8Array(0);
      return miniStream.subarray(off, Math.min(miniStream.length, off + miniSectorSize));
    }

    var streams = {};
    entries.forEach(function (ent) {
      if (!ent || ent.objType !== 2 || ent.size === 0) return;
      if (ent.size < miniCutoff && miniStream.length > 0 && miniFat.length > 0) {
        streams[ent.path] = readChain(ent.startSector, miniFat, readMiniSector, ent.size);
      } else {
        streams[ent.path] = readChain(ent.startSector, fat, readSector, ent.size);
      }
    });

    var properties = {};
    Object.keys(streams).forEach(function (spath) {
      var low = spath.toLowerCase();
      if (low.indexOf("summaryinformation") !== -1 && low.indexOf("documentsummaryinformation") === -1) {
        var sProps = parseOle2PropertySet(streams[spath], { 2: "title", 3: "subject", 4: "author", 6: "comments", 18: "application" });
        Object.keys(sProps).forEach(function (k) { properties[k] = sProps[k]; });
      } else if (low.indexOf("documentsummaryinformation") !== -1) {
        var dProps = parseOle2PropertySet(streams[spath], { 2: "category", 14: "manager", 15: "company" });
        Object.keys(dProps).forEach(function (k) { properties[k] = dProps[k]; });
      }
    });

    return {
      majorVersion: majorVersion,
      minorVersion: minorVersion,
      sectorSize: sectorSize,
      miniSectorSize: miniSectorSize,
      entries: entries.filter(Boolean),
      streams: streams,
      properties: properties
    };
  }

  /* Pure-JS OLE2 CFBF Builder for genuine in-browser binary .mpp/.pub/.msg sample fixtures */
  function encodeUtf16LeBytes(str) {
    var out = new Uint8Array(str.length * 2);
    for (var i = 0; i < str.length; i++) {
      var c = str.charCodeAt(i);
      out[i * 2] = c & 0xFF;
      out[i * 2 + 1] = (c >>> 8) & 0xFF;
    }
    return out;
  }

  function buildOle2(streamList) {
    // streamList: [{ name: "StreamName", data: Uint8Array }] (flat under Root Entry, all stored in regular FAT sectors >= 4096 cutoff bypassed by setting cutoff=0)
    var secSize = 512;
    var dirEntriesPerSec = 4;
    var dirSectorsCount = Math.max(1, Math.ceil((streamList.length + 1) / dirEntriesPerSec));

    var streamSectorCounts = streamList.map(function (st) {
      return Math.max(1, Math.ceil(st.data.length / secSize));
    });
    var totalDataSectors = streamSectorCounts.reduce(function (a, b) { return a + b; }, 0);
    var fatSlotsPerSec = 128;
    var totalSectorsApprox = 1 + dirSectorsCount + totalDataSectors;
    var fatSectorsCount = Math.max(1, Math.ceil(totalSectorsApprox / fatSlotsPerSec));
    var totalSectors = fatSectorsCount + dirSectorsCount + totalDataSectors;

    var buf = new Uint8Array((totalSectors + 1) * secSize);
    // Header
    buf.set(OLE2_MAGIC, 0);
    writeU16(buf, 24, 0x003E); // minor
    writeU16(buf, 26, 0x0003); // major v3
    writeU16(buf, 28, 0xFFFE); // little endian
    writeU16(buf, 30, 9);      // 512B sectors
    writeU16(buf, 32, 6);      // 64B mini
    writeU32(buf, 44, fatSectorsCount);
    writeU32(buf, 48, fatSectorsCount); // first dir sector right after FAT sectors
    writeU32(buf, 56, 0);      // miniStreamCutoff = 0 so all streams use regular FAT
    writeU32(buf, 60, ENDOFCHAIN);
    writeU32(buf, 68, ENDOFCHAIN);
    for (var i = 0; i < 109; i++) {
      writeU32(buf, 76 + i * 4, i < fatSectorsCount ? i : FREESECT);
    }

    // Build FAT array
    var fat = new Uint32Array(fatSectorsCount * fatSlotsPerSec);
    for (var fi = 0; fi < fat.length; fi++) fat[fi] = FREESECT;
    for (var fs = 0; fs < fatSectorsCount; fs++) fat[fs] = 0xFFFFFFFD; // FATSECT
    for (var ds = 0; ds < dirSectorsCount; ds++) {
      var sid = fatSectorsCount + ds;
      fat[sid] = ds + 1 < dirSectorsCount ? sid + 1 : ENDOFCHAIN;
    }

    var nextDataSid = fatSectorsCount + dirSectorsCount;
    var dirBaseOff = (1 + fatSectorsCount) * secSize;

    function writeDirEntry(slotIdx, name, objType, startSid, size, leftSid, rightSid, childSid) {
      var off = dirBaseOff + slotIdx * 128;
      var nameBytes = encodeUtf16LeBytes(name);
      buf.set(nameBytes.subarray(0, 62), off);
      writeU16(buf, off + 64, Math.min(64, nameBytes.length + 2));
      buf[off + 66] = objType;
      buf[off + 67] = 1; // black
      writeU32(buf, off + 68, leftSid);
      writeU32(buf, off + 72, rightSid);
      writeU32(buf, off + 76, childSid);
      writeU32(buf, off + 116, startSid);
      writeU32(buf, off + 120, size);
    }

    writeDirEntry(0, "Root Entry", 5, ENDOFCHAIN, 0, NOSTREAM, NOSTREAM, streamList.length > 0 ? 1 : NOSTREAM);

    streamList.forEach(function (st, idx) {
      var slot = idx + 1;
      var count = streamSectorCounts[idx];
      var startSid = nextDataSid;
      for (var c = 0; c < count; c++) {
        var curSid = startSid + c;
        fat[curSid] = c + 1 < count ? curSid + 1 : ENDOFCHAIN;
        var dstOff = (1 + curSid) * secSize;
        var slice = st.data.subarray(c * secSize, (c + 1) * secSize);
        buf.set(slice, dstOff);
      }
      nextDataSid += count;
      var right = slot + 1 <= streamList.length ? slot + 1 : NOSTREAM;
      writeDirEntry(slot, st.name, 2, startSid, st.data.length, NOSTREAM, right, NOSTREAM);
    });

    // Flush FAT sectors
    for (var fsec = 0; fsec < fatSectorsCount; fsec++) {
      var fOff = (1 + fsec) * secSize;
      for (var s = 0; s < fatSlotsPerSec; s++) {
        writeU32(buf, fOff + s * 4, fat[fsec * fatSlotsPerSec + s]);
      }
    }
    return buf;
  }

  /* -------------------------------------------------------------------------
   * 4. Deterministic Redaction Engine (Matches airgap-engine/redactor.py)
   * ------------------------------------------------------------------------- */
  var PROFILE_TYPES = {
    off: {},
    strict: { SSN: 1, EIN: 1, TIN: 1, EMAIL: 1, PHONE: 1, CC: 1, DOB: 1, MRN: 1, IP: 1 },
    hipaa: { SSN: 1, EMAIL: 1, PHONE: 1, CC: 1, DOB: 1, MRN: 1, IP: 1 },
    tax_1099: { SSN: 1, EIN: 1, TIN: 1, EMAIL: 1, PHONE: 1, CC: 1 }
  };

  function luhnValid(digits) {
    if (digits.length < 13 || digits.length > 19 || !/^\d+$/.test(digits)) return false;
    if (/^0+$/.test(digits)) return false;
    var sum = 0;
    var dbl = false;
    for (var i = digits.length - 1; i >= 0; i--) {
      var n = parseInt(digits.charAt(i), 10);
      if (dbl) {
        n *= 2;
        if (n > 9) n -= 9;
      }
      sum += n;
      dbl = !dbl;
    }
    return sum % 10 === 0;
  }

  function createRedactor(profile) {
    var prof = PROFILE_TYPES[profile] ? profile : "off";
    var enabled = PROFILE_TYPES[prof];
    var counters = {};
    var valueMap = {};
    var byType = {};
    var total = 0;

    function placeholderFor(type, rawVal) {
      var norm = String(rawVal || "").trim();
      var keyVal = type === "EMAIL" ? norm.toLowerCase() : norm.replace(/\s+/g, " ");
      var key = type + "::" + keyVal;
      var ph = valueMap[key];
      if (!ph) {
        counters[type] = (counters[type] || 0) + 1;
        ph = "[" + type + "_" + counters[type] + "]";
        valueMap[key] = ph;
      }
      byType[type] = (byType[type] || 0) + 1;
      total += 1;
      return ph;
    }

    function collectMatches(text) {
      var hits = [];
      function addMatches(re, type, groupIdx) {
        re.lastIndex = 0;
        var m;
        while ((m = re.exec(text)) !== null) {
          var val = groupIdx ? m[groupIdx] : m[0];
          if (!val) continue;
          var start = groupIdx ? m.index + m[0].indexOf(val) : m.index;
          var end = start + val.length;
          hits.push({ start: start, end: end, type: type, val: val });
        }
      }
      if (enabled.EMAIL) addMatches(/\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/g, "EMAIL", 0);
      if (enabled.TIN) {
        addMatches(/\b(?:tin|itin|ptin|payer[_\s]*tin|payee[_\s]*tin|transmitter[_\s]*tin)\s*[:=#]?\s*(\*{2,3}-?\*{2,3}-?\d{4}|\d{3}-\d{2}-\d{4}|\d{2}-\d{7}|\d{9})\b/gi, "TIN", 1);
        addMatches(/(?:\*{3}-\*{2}-\d{4}|\*{2}-\*{3}\d{4})/g, "TIN", 0);
      }
      if (enabled.SSN) addMatches(/\b(?!000|666|9\d{2})\d{3}-(?!00)\d{2}-(?!0000)\d{4}\b/g, "SSN", 0);
      if (enabled.EIN) addMatches(/\b(?!00)\d{2}-(?!0000000)\d{7}\b/g, "EIN", 0);
      if (enabled.CC) {
        var ccRe = /(?:\d[ -]?){13,19}/g;
        var cm;
        while ((cm = ccRe.exec(text)) !== null) {
          var raw = cm[0].trim();
          var digits = raw.replace(/\D/g, "");
          if (luhnValid(digits)) {
            hits.push({ start: cm.index, end: cm.index + raw.length, type: "CC", val: raw });
          }
        }
      }
      if (enabled.PHONE) addMatches(/(?:\+?1[-.\s]?)?(?:\(\d{3}\)|\d{3})[-.\s]\d{3}[-.\s]\d{4}\b/g, "PHONE", 0);
      if (enabled.DOB) addMatches(/\b(?:dob|date\s+of\s+birth|birth\s*date)\s*[:=#]?\s*(\d{4}-\d{2}-\d{2}|\d{1,2}\/\d{1,2}\/\d{2,4})\b/gi, "DOB", 1);
      if (enabled.MRN) addMatches(/\b(?:mrn|medical\s+record(?:\s+number|#)?|patient[_\s]*id)\s*[:=#]?\s*([A-Z0-9][A-Z0-9-]{3,15})\b/gi, "MRN", 1);
      if (enabled.IP) addMatches(/\b(?:(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\b/g, "IP", 0);

      hits.sort(function (a, b) {
        return a.start !== b.start ? a.start - b.start : (b.end - b.start) - (a.end - a.start);
      });
      var resolved = [];
      var cursor = 0;
      hits.forEach(function (h) {
        if (h.start >= cursor) {
          resolved.push(h);
          cursor = h.end;
        }
      });
      return resolved;
    }

    function redactString(text) {
      if (!text || prof === "off") return String(text || "");
      var s = String(text);
      var spans = collectMatches(s);
      if (!spans.length) return s;
      var out = [];
      var pos = 0;
      spans.forEach(function (sp) {
        out.push(s.slice(pos, sp.start));
        out.push(placeholderFor(sp.type, sp.val));
        pos = sp.end;
      });
      out.push(s.slice(pos));
      return out.join("");
    }

    function redactValue(val) {
      if (prof === "off" || val == null) return val;
      if (typeof val === "string") return redactString(val);
      if (Array.isArray(val)) return val.map(redactValue);
      if (typeof val === "object") {
        var copy = {};
        Object.keys(val).forEach(function (k) {
          copy[k] = redactValue(val[k]);
        });
        return copy;
      }
      return val;
    }

    return {
      profile: prof,
      redactString: redactString,
      redactValue: redactValue,
      getAudit: function () {
        return {
          profile: prof,
          total_redactions: total,
          by_type: byType
        };
      }
    };
  }

  /* -------------------------------------------------------------------------
   * 5. Table-Preserving Token-Aware Chunker (Matches airgap-engine/chunker.py)
   * ------------------------------------------------------------------------- */
  function estimateTokens(text) {
    if (!text || !text.trim()) return 0;
    var m = text.match(/\w+|[^\w\s]/g);
    return m ? m.length : 0;
  }

  function isTableRowLine(line) {
    var s = line.trim();
    return s.charAt(0) === "|" && s.charAt(s.length - 1) === "|" && s.length >= 3;
  }

  function isTableSepLine(line) {
    return /^\|\s*:?-{2,}:?(?:\s*\|\s*:?-{2,}:?)*\s*\|?$/.test(line.trim());
  }

  function buildChunks(markdown, maxTokens, overlapTokens) {
    maxTokens = Math.max(64, Math.min(2048, Number(maxTokens) || 512));
    overlapTokens = Math.max(0, Math.min(maxTokens - 16, Number(overlapTokens) || 0));

    var lines = String(markdown || "").split(/\r?\n/);
    var headingStack = [];
    var currentPath = ["Document"];
    var currentSection = "Document";
    var inFence = false;
    var sectionLines = [];
    var sections = [];

    function flushSection() {
      var blocks = [];
      var i = 0;
      while (i < sectionLines.length) {
        var ln = sectionLines[i];
        var st = ln.trim();
        if (!st) { i++; continue; }
        if (st.indexOf("```") === 0) {
          var codeLines = [ln];
          i++;
          while (i < sectionLines.length) {
            codeLines.push(sectionLines[i]);
            if (sectionLines[i].trim().indexOf("```") === 0) { i++; break; }
            i++;
          }
          blocks.push({ kind: "code", lines: codeLines });
          continue;
        }
        if (isTableRowLine(ln) && i + 1 < sectionLines.length && isTableSepLine(sectionLines[i + 1])) {
          var headerLines = [ln.trim(), sectionLines[i + 1].trim()];
          i += 2;
          var dataRows = [];
          while (i < sectionLines.length && isTableRowLine(sectionLines[i])) {
            dataRows.push(sectionLines[i].trim());
            i++;
          }
          blocks.push({ kind: "table", lines: headerLines.concat(dataRows), headerLines: headerLines, dataRows: dataRows });
          continue;
        }
        var proseLines = [];
        while (i < sectionLines.length) {
          var cur = sectionLines[i];
          var curS = cur.trim();
          if (!curS || curS.indexOf("```") === 0) break;
          if (isTableRowLine(cur) && i + 1 < sectionLines.length && isTableSepLine(sectionLines[i + 1])) break;
          proseLines.push(cur);
          i++;
        }
        if (proseLines.length) blocks.push({ kind: "prose", lines: proseLines });
      }
      if (blocks.length) {
        sections.push({
          section: currentSection,
          sectionPath: currentPath.slice(),
          blocks: blocks
        });
      }
      sectionLines = [];
    }

    lines.forEach(function (line) {
      var st = line.trim();
      if (st.indexOf("```") === 0) {
        inFence = !inFence;
        sectionLines.push(line);
        return;
      }
      if (!inFence) {
        var hm = /^(#{1,6})\s+(.*)$/.exec(line);
        if (hm) {
          flushSection();
          var level = hm[1].length;
          var title = hm[2].trim();
          while (headingStack.length && headingStack[headingStack.length - 1][0] >= level) {
            headingStack.pop();
          }
          headingStack.push([level, title]);
          currentPath = headingStack.map(function (h) { return h[1]; });
          currentSection = title;
          return;
        }
      }
      sectionLines.push(line);
    });
    flushSection();

    var chunks = [];
    sections.forEach(function (sec) {
      var headingPrefix = "# " + sec.sectionPath.join(" > ");
      var headingToks = estimateTokens(headingPrefix);
      var budget = Math.max(48, maxTokens - headingToks - 4);
      var curParts = [];
      var curToks = 0;
      var curHasTable = false;

      function emitChunk(parts, hasTable, isCont) {
        var bodyText = parts.join("\n\n").trim();
        if (!bodyText) return;
        var fullText = headingPrefix + "\n\n" + bodyText;
        chunks.push({
          chunk_index: chunks.length,
          section: sec.section,
          section_path: sec.sectionPath,
          token_count: estimateTokens(fullText),
          char_count: fullText.length,
          text: fullText,
          metadata: {
            has_table: hasTable,
            table_continuation: !!isCont
          }
        });
      }

      sec.blocks.forEach(function (blk) {
        if (blk.kind === "table") {
          var fullTableText = blk.lines.join("\n");
          var fullTableToks = estimateTokens(fullTableText);
          if (curToks > 0 && curToks + fullTableToks > budget) {
            emitChunk(curParts, curHasTable, false);
            curParts = [];
            curToks = 0;
            curHasTable = false;
          }
          if (fullTableToks <= budget) {
            curParts.push(fullTableText);
            curToks += fullTableToks;
            curHasTable = true;
          } else {
            // Split table between rows, repeating header + separator on every chunk
            var hdrText = blk.headerLines.join("\n");
            var hdrToks = estimateTokens(hdrText);
            var rowBatch = [];
            var rowBatchToks = hdrToks;
            var cont = false;
            blk.dataRows.forEach(function (rowLine) {
              var rt = estimateTokens(rowLine);
              if (rowBatch.length > 0 && rowBatchToks + rt > budget) {
                emitChunk([hdrText + "\n" + rowBatch.join("\n")], true, cont);
                cont = true;
                rowBatch = [];
                rowBatchToks = hdrToks;
              }
              rowBatch.push(rowLine);
              rowBatchToks += rt;
            });
            if (rowBatch.length > 0) {
              emitChunk([hdrText + "\n" + rowBatch.join("\n")], true, cont);
            }
          }
        } else {
          var blkText = blk.lines.join("\n");
          var blkToks = estimateTokens(blkText);
          if (curToks > 0 && curToks + blkToks > budget) {
            emitChunk(curParts, curHasTable, false);
            var overlapBuf = [];
            if (overlapTokens > 0 && curParts.length) {
              var words = curParts[curParts.length - 1].split(/\s+/);
              var tail = words.slice(Math.max(0, words.length - Math.floor(overlapTokens * 0.75))).join(" ");
              if (tail) overlapBuf.push(tail);
            }
            curParts = overlapBuf;
            curToks = estimateTokens(overlapBuf.join("\n\n"));
            curHasTable = false;
          }
          if (blkToks <= budget) {
            curParts.push(blkText);
            curToks += blkToks;
          } else {
            // Split long prose by words
            var wordsAll = blkText.split(/\s+/);
            var wordBuf = [];
            var wordToks = 0;
            wordsAll.forEach(function (w) {
              var wt = estimateTokens(w) || 1;
              if (wordBuf.length > 0 && wordToks + wt > budget) {
                emitChunk([wordBuf.join(" ")], false, false);
                var keepCount = overlapTokens > 0 ? Math.min(wordBuf.length, Math.floor(overlapTokens * 0.75)) : 0;
                wordBuf = keepCount > 0 ? wordBuf.slice(wordBuf.length - keepCount) : [];
                wordToks = estimateTokens(wordBuf.join(" "));
              }
              wordBuf.push(w);
              wordToks += wt;
            });
            if (wordBuf.length > 0) {
              curParts.push(wordBuf.join(" "));
              curToks += estimateTokens(wordBuf.join(" "));
            }
          }
        }
      });
      if (curParts.length) emitChunk(curParts, curHasTable, false);
    });
    return chunks;
  }

  /* -------------------------------------------------------------------------
   * 6. Dedicated Parsers for All 12 Enterprise Formats
   * ------------------------------------------------------------------------- */
  function makeResult(opts) {
    return {
      format: opts.format,
      formatLabel: opts.formatLabel,
      filename: opts.filename,
      metadata: opts.metadata || {},
      tables: opts.tables || [],
      markdown: opts.markdown || "",
      ganttTasks: opts.ganttTasks || [],
      graph: opts.graph || null,
      mermaid: opts.mermaid || "",
      json: opts.json || {},
      rawPreview: opts.rawPreview || ""
    };
  }

  /* 1) Primavera P6 (.xer) */
  function parseXER(text, filename) {
    var lines = text.replace(/\r\n/g, "\n").split("\n");
    var tables = {};
    var curTable = null;
    var curFields = [];
    var headerMeta = [];

    lines.forEach(function (line) {
      if (!line) return;
      var parts = line.split("\t");
      var tag = parts[0];
      if (tag === "ERMHDR") headerMeta = parts.slice(1);
      else if (tag === "%T") {
        curTable = (parts[1] || "").trim();
        if (!tables[curTable]) tables[curTable] = { fields: [], rows: [] };
      } else if (tag === "%F" && curTable) {
        curFields = parts.slice(1);
        tables[curTable].fields = curFields;
      } else if (tag === "%R" && curTable) {
        var vals = parts.slice(1);
        var obj = {};
        curFields.forEach(function (f, idx) { obj[f] = vals[idx] !== undefined ? vals[idx] : ""; });
        tables[curTable].rows.push(obj);
      }
    });

    var projects = tables.PROJECT ? tables.PROJECT.rows : [];
    var wbsRows = tables.PROJWBS ? tables.PROJWBS.rows : [];
    var taskRows = tables.TASK ? tables.TASK.rows : [];
    var predRows = tables.TASKPRED ? tables.TASKPRED.rows : [];
    var rsrcRows = tables.RSRC ? tables.RSRC.rows : [];

    var wbsById = {};
    wbsRows.forEach(function (w) { wbsById[w.wbs_id] = w; });
    var taskById = {};
    taskRows.forEach(function (t) { taskById[t.task_id] = t; });

    var taskCols = ["task_code", "task_name", "wbs", "status", "duration_hr", "float_hr", "critical", "start_date", "end_date"];
    var taskTableRows = [];
    var ganttTasks = [];
    var criticalCount = 0;

    taskRows.forEach(function (t) {
      var drtn = parseFloat(t.target_drtn_hr_cnt || "0") || 0;
      var flt = parseFloat(t.total_float_hr_cnt || "0");
      var isCrit = t.driving_path_flag === "Y" || (!isNaN(flt) && flt <= 0);
      if (isCrit) criticalCount++;
      var wbsObj = wbsById[t.wbs_id];
      var wbsName = wbsObj ? (wbsObj.wbs_short_name + " " + wbsObj.wbs_name).trim() : (t.wbs_id || "");
      taskTableRows.push([
        t.task_code || t.task_id || "",
        t.task_name || "",
        wbsName,
        (t.status_code || "").replace("TK_", ""),
        String(drtn),
        isNaN(flt) ? "0" : String(flt),
        isCrit ? "Yes" : "No",
        t.target_start_date || "",
        t.target_end_date || ""
      ]);
      ganttTasks.push({
        id: t.task_code || t.task_id || String(ganttTasks.length + 1),
        name: t.task_name || "Task",
        wbs: wbsName,
        durationHours: drtn,
        durationLabel: drtn === 0 ? "0h (Milestone)" : drtn + "h (" + (drtn / 8).toFixed(1) + "d)",
        floatHours: isNaN(flt) ? 0 : flt,
        critical: isCrit,
        milestone: drtn === 0 || (t.task_type || "").indexOf("Mile") !== -1,
        startDate: t.target_start_date || "",
        endDate: t.target_end_date || ""
      });
    });

    var predTableRows = predRows.map(function (p) {
      var tObj = taskById[p.task_id];
      var pObj = taskById[p.pred_task_id];
      return [
        tObj ? tObj.task_code : p.task_id,
        pObj ? pObj.task_code : p.pred_task_id,
        (p.pred_type || "PR_FS").replace("PR_", ""),
        (p.lag_hr_cnt || "0") + "h"
      ];
    });

    var rsrcTableRows = rsrcRows.map(function (r) {
      return [r.rsrc_short_name || r.rsrc_id, r.rsrc_name || "", (r.rsrc_type || "").replace("RT_", "")];
    });

    var projName = projects[0] ? projects[0].proj_short_name : filename;
    var mdParts = [
      "# Primavera P6 Schedule: " + projName + " (.xer)",
      "- **Version:** " + (headerMeta[0] || "XER") + " · **WBS Nodes:** " + wbsRows.length + " · **Tasks:** " + taskRows.length + " · **Critical Tasks:** " + criticalCount + " · **Predecessors:** " + predRows.length + " · **Resources:** " + rsrcRows.length,
      "## Schedule Tasks\n\n" + mdTable(taskCols, taskTableRows)
    ];
    if (predTableRows.length) {
      mdParts.push("## Predecessor Logic\n\n" + mdTable(["task_code", "predecessor_code", "link_type", "lag"], predTableRows));
    }
    if (rsrcTableRows.length) {
      mdParts.push("## Resources (RSRC)\n\n" + mdTable(["code", "name", "type"], rsrcTableRows));
    }

    // Also synthesize dependency flowchart for Mermaid tab
    var mermaidLines = ["flowchart TD"];
    var nodes = [];
    var edges = [];
    taskRows.slice(0, 18).forEach(function (t) {
      var nid = "T_" + (t.task_code || t.task_id).replace(/[^A-Za-z0-9_]/g, "_");
      var lbl = (t.task_code || t.task_id) + ": " + (t.task_name || "").slice(0, 26);
      nodes.push({ id: nid, label: lbl, page: "Schedule", x: 0, y: 0 });
      mermaidLines.push("  " + nid + '["' + lbl.replace(/"/g, "'") + '"]');
    });
    predRows.slice(0, 24).forEach(function (p) {
      var tObj = taskById[p.task_id];
      var pObj = taskById[p.pred_task_id];
      if (!tObj || !pObj) return;
      var src = "T_" + (pObj.task_code || pObj.task_id).replace(/[^A-Za-z0-9_]/g, "_");
      var dst = "T_" + (tObj.task_code || tObj.task_id).replace(/[^A-Za-z0-9_]/g, "_");
      var lbl = (p.pred_type || "PR_FS").replace("PR_", "");
      edges.push({ from: src, to: dst, label: lbl });
      mermaidLines.push("  " + src + " -->|" + lbl + "| " + dst);
    });

    var outTables = [{ name: "tasks", columns: taskCols, rows: taskTableRows }];
    if (predTableRows.length) outTables.push({ name: "predecessors", columns: ["task_code", "predecessor_code", "link_type", "lag"], rows: predTableRows });
    if (rsrcTableRows.length) outTables.push({ name: "resources", columns: ["code", "name", "type"], rows: rsrcTableRows });

    return makeResult({
      format: "xer",
      formatLabel: "Primavera P6 (.xer)",
      filename: filename,
      metadata: {
        project: projName,
        wbs_count: wbsRows.length,
        task_count: taskRows.length,
        critical_count: criticalCount,
        predecessor_count: predRows.length,
        resource_count: rsrcRows.length
      },
      tables: outTables,
      markdown: mdParts.join("\n\n"),
      ganttTasks: ganttTasks,
      graph: nodes.length ? { pages: [{ name: projName, nodes: nodes, edges: edges }] } : null,
      mermaid: mermaidLines.join("\n"),
      json: {
        format: "xer",
        parser: "vergedocs-browser-xer",
        project: projName,
        summary: { wbs_nodes: wbsRows.length, tasks: taskRows.length, critical_tasks: criticalCount, predecessors: predRows.length, resources: rsrcRows.length },
        tables: outTables
      },
      rawPreview: text
    });
  }

  /* 2) Microsoft Visio (.vsdx) */
  function parseXmlDoc(xmlStr) {
    if (typeof DOMParser !== "undefined") {
      return new DOMParser().parseFromString(xmlStr, "application/xml");
    }
    return null;
  }

  function localName(el) {
    return (el.localName || el.nodeName || "").replace(/^.*:/, "");
  }

  function parseVSDX(bytes, filename) {
    return readZip(bytes).then(function (zip) {
      var names = zip.names;
      var pageEntries = [];
      var relsMap = {};

      if (zip.files["visio/pages/_rels/pages.xml.rels"]) {
        var relDoc = parseXmlDoc(zip.getText("visio/pages/_rels/pages.xml.rels"));
        if (relDoc) {
          var relEls = relDoc.getElementsByTagName("*");
          for (var r = 0; r < relEls.length; r++) {
            if (localName(relEls[r]) === "Relationship") {
              var rid = relEls[r].getAttribute("Id") || "";
              var tgt = (relEls[r].getAttribute("Target") || "").replace(/^\/+/, "");
              if (tgt && tgt.indexOf("visio/") !== 0) tgt = "visio/pages/" + tgt;
              relsMap[rid] = tgt;
            }
          }
        }
      }

      if (zip.files["visio/pages/pages.xml"]) {
        var pagesDoc = parseXmlDoc(zip.getText("visio/pages/pages.xml"));
        if (pagesDoc) {
          var pEls = pagesDoc.getElementsByTagName("*");
          for (var p = 0; p < pEls.length; p++) {
            if (localName(pEls[p]) === "Page") {
              var pid = pEls[p].getAttribute("ID") || String(pageEntries.length + 1);
              var pname = pEls[p].getAttribute("Name") || pEls[p].getAttribute("NameU") || ("Page-" + pid);
              var pTarget = "";
              for (var c = 0; c < pEls[p].childNodes.length; c++) {
                var ch = pEls[p].childNodes[c];
                if (ch.nodeType === 1 && localName(ch) === "Rel") {
                  for (var a = 0; a < ch.attributes.length; a++) {
                    var attr = ch.attributes[a];
                    if (attr.name.slice(-2) === "id" && relsMap[attr.value]) {
                      pTarget = relsMap[attr.value];
                    }
                  }
                }
              }
              if (pTarget && zip.files[pTarget]) pageEntries.push({ id: pid, name: pname, target: pTarget });
            }
          }
        }
      }

      if (!pageEntries.length) {
        names.filter(function (n) { return /^visio\/pages\/page\d+\.xml$/i.test(n); })
          .sort()
          .forEach(function (n, idx) {
            pageEntries.push({ id: String(idx + 1), name: "Page-" + (idx + 1), target: n });
          });
      }
      if (!pageEntries.length) {
        throw new Error("No Visio pages (visio/pages/page*.xml) found in VSDX archive.");
      }

      var shapeRows = [];
      var edgeRows = [];
      var mdParts = ["# Visio Diagram: " + filename + " (.vsdx)"];
      var mermaidLines = ["flowchart TD"];
      var graphPages = [];

      pageEntries.forEach(function (pe, pIdx) {
        var doc = parseXmlDoc(zip.getText(pe.target));
        if (!doc) return;
        var shapesById = {};
        var allEls = doc.getElementsByTagName("*");
        for (var i = 0; i < allEls.length; i++) {
          var el = allEls[i];
          if (localName(el) !== "Shape") continue;
          var sid = el.getAttribute("ID") || "";
          var sname = el.getAttribute("NameU") || el.getAttribute("Name") || ("Shape-" + sid);
          var texts = [];
          var pinX = "";
          var pinY = "";
          var objType = "";
          for (var k = 0; k < el.childNodes.length; k++) {
            var sub = el.childNodes[k];
            if (sub.nodeType !== 1) continue;
            var ln = localName(sub);
            if (ln === "Text") {
              var t = (sub.textContent || "").replace(/\s+/g, " ").trim();
              if (t) texts.push(t);
            } else if (ln === "Cell") {
              var cn = sub.getAttribute("N") || "";
              if (cn === "PinX") pinX = sub.getAttribute("V") || "";
              else if (cn === "PinY") pinY = sub.getAttribute("V") || "";
              else if (cn === "ObjType") objType = sub.getAttribute("V") || "";
            }
          }
          shapesById[sid] = {
            id: sid,
            name: sname,
            label: texts.join(" ").trim(),
            pinX: parseFloat(pinX) || 0,
            pinY: parseFloat(pinY) || 0,
            isConnector: objType === "2" || sname.toLowerCase().indexOf("connector") !== -1
          };
        }

        var connEndpoints = {};
        for (var c = 0; c < allEls.length; c++) {
          var ce = allEls[c];
          if (localName(ce) !== "Connect") continue;
          var fromSheet = ce.getAttribute("FromSheet") || "";
          var toSheet = ce.getAttribute("ToSheet") || "";
          var fromCell = ce.getAttribute("FromCell") || "";
          if (fromSheet && toSheet) {
            if (!connEndpoints[fromSheet]) connEndpoints[fromSheet] = {};
            if (fromCell.indexOf("Begin") !== -1) connEndpoints[fromSheet].source = toSheet;
            else if (fromCell.indexOf("End") !== -1) connEndpoints[fromSheet].target = toSheet;
            else if (!connEndpoints[fromSheet].source) connEndpoints[fromSheet].source = toSheet;
            else connEndpoints[fromSheet].target = toSheet;
          }
        }

        var pageNodes = [];
        var pageEdges = [];
        Object.keys(shapesById).forEach(function (sid) {
          var sh = shapesById[sid];
          if (sh.isConnector || connEndpoints[sid]) return;
          var mid = "P" + (pIdx + 1) + "_S" + sid.replace(/[^A-Za-z0-9_]/g, "_");
          var display = sh.label || sh.name;
          shapeRows.push([pe.name, sid, sh.name, display, String(sh.pinX), String(sh.pinY)]);
          pageNodes.push({ id: mid, rawId: sid, name: sh.name, label: display, x: sh.pinX, y: sh.pinY, page: pe.name });
          mermaidLines.push("  " + mid + '["' + display.replace(/"/g, "'") + '"]');
        });

        Object.keys(connEndpoints).forEach(function (cid) {
          var ep = connEndpoints[cid];
          if (!ep.source || !ep.target) return;
          var srcShape = shapesById[ep.source];
          var dstShape = shapesById[ep.target];
          var connShape = shapesById[cid];
          var srcMid = "P" + (pIdx + 1) + "_S" + ep.source.replace(/[^A-Za-z0-9_]/g, "_");
          var dstMid = "P" + (pIdx + 1) + "_S" + ep.target.replace(/[^A-Za-z0-9_]/g, "_");
          var edgeLabel = connShape && connShape.label ? connShape.label : "";
          edgeRows.push([
            pe.name,
            srcShape ? (srcShape.label || srcShape.name) : ep.source,
            dstShape ? (dstShape.label || dstShape.name) : ep.target,
            edgeLabel || "connects"
          ]);
          pageEdges.push({ from: srcMid, to: dstMid, label: edgeLabel });
          mermaidLines.push("  " + srcMid + (edgeLabel ? (" -->|" + edgeLabel.replace(/"/g, "'") + "| ") : " --> ") + dstMid);
        });
        graphPages.push({ name: pe.name, nodes: pageNodes, edges: pageEdges });
      });

      var mermaidText = mermaidLines.join("\n");
      mdParts.push("- **Pages:** " + pageEntries.length + " · **Shapes:** " + shapeRows.length + " · **Connectors:** " + edgeRows.length);
      if (shapeRows.length) mdParts.push("## Shapes & Nodes\n\n" + mdTable(["page", "shape_id", "master", "label", "pin_x", "pin_y"], shapeRows));
      if (edgeRows.length) mdParts.push("## Graph Connectors\n\n" + mdTable(["page", "source", "target", "label"], edgeRows));
      mdParts.push("## Mermaid Flowchart\n\n```mermaid\n" + mermaidText + "\n```");

      var outTables = [];
      if (shapeRows.length) outTables.push({ name: "shapes", columns: ["page", "shape_id", "master", "label", "pin_x", "pin_y"], rows: shapeRows });
      if (edgeRows.length) outTables.push({ name: "connectors", columns: ["page", "source", "target", "label"], rows: edgeRows });

      return makeResult({
        format: "vsdx",
        formatLabel: "Microsoft Visio (.vsdx)",
        filename: filename,
        metadata: { page_count: pageEntries.length, node_count: shapeRows.length, connector_count: edgeRows.length },
        tables: outTables,
        markdown: mdParts.join("\n\n"),
        graph: { pages: graphPages },
        mermaid: mermaidText,
        json: {
          format: "vsdx",
          parser: "vergedocs-browser-vsdx",
          summary: { pages: pageEntries.length, shapes: shapeRows.length, connectors: edgeRows.length },
          mermaid: mermaidText,
          tables: outTables
        },
        rawPreview: "[VSDX OPC Package: " + names.length + " XML entries parsed locally]"
      });
    });
  }

  /* 3) OpenDocument Calc (.ods) */
  function parseODS(bytes, filename) {
    return readZip(bytes).then(function (zip) {
      if (!zip.files["content.xml"]) {
        throw new Error("ODS archive is missing content.xml.");
      }
      var doc = parseXmlDoc(zip.getText("content.xml"));
      if (!doc) throw new Error("Unable to parse ODS content.xml.");
      var tables = [];
      var mdParts = ["# OpenDocument Spreadsheet: " + filename + " (.ods)"];
      var allEls = doc.getElementsByTagName("*");
      var totalRows = 0;
      var totalCells = 0;

      for (var i = 0; i < allEls.length; i++) {
        var el = allEls[i];
        if (localName(el) !== "table") continue;
        var sheetName = el.getAttribute("table:name") || el.getAttribute("name") || ("Sheet" + (tables.length + 1));
        var rawRows = [];
        for (var r = 0; r < el.childNodes.length; r++) {
          var rowEl = el.childNodes[r];
          if (rowEl.nodeType !== 1 || localName(rowEl) !== "table-row") continue;
          var rowRepeat = Math.min(128, Math.max(1, parseInt(rowEl.getAttribute("table:number-rows-repeated") || "1", 10) || 1));
          var cells = [];
          for (var c = 0; c < rowEl.childNodes.length; c++) {
            var cellEl = rowEl.childNodes[c];
            if (cellEl.nodeType !== 1) continue;
            var cln = localName(cellEl);
            if (cln !== "table-cell" && cln !== "covered-table-cell") continue;
            var colRepeat = Math.min(128, Math.max(1, parseInt(cellEl.getAttribute("table:number-columns-repeated") || "1", 10) || 1));
            var val = cln === "covered-table-cell" ? "" : (cellEl.textContent || "").replace(/\s+/g, " ").trim();
            if (!val && colRepeat > 16) continue;
            for (var cr = 0; cr < colRepeat; cr++) cells.push(val);
          }
          while (cells.length && !cells[cells.length - 1]) cells.pop();
          if (!cells.length) continue;
          for (var rr = 0; rr < rowRepeat; rr++) rawRows.push(cells.slice());
        }
        if (!rawRows.length) continue;
        var maxCols = rawRows.reduce(function (m, r) { return Math.max(m, r.length); }, 0);
        var norm = rawRows.map(function (r) {
          var copy = r.slice();
          while (copy.length < maxCols) copy.push("");
          return copy;
        });
        var cols = norm[0].map(function (h, idx) { return h || ("col_" + (idx + 1)); });
        var dataRows = norm.slice(1);
        totalRows += dataRows.length;
        totalCells += dataRows.length * cols.length;
        tables.push({ name: sheetName, columns: cols, rows: dataRows });
        mdParts.push("## Sheet: " + sheetName + "\n\n" + mdTable(cols, dataRows));
      }

      return makeResult({
        format: "ods",
        formatLabel: "OpenDocument Calc (.ods)",
        filename: filename,
        metadata: { sheet_count: tables.length, row_count: totalRows, cell_count: totalCells },
        tables: tables,
        markdown: mdParts.join("\n\n"),
        json: { format: "ods", parser: "vergedocs-browser-ods", summary: { sheets: tables.length, rows: totalRows, cells: totalCells }, tables: tables },
        rawPreview: "[ODS Archive: " + zip.names.length + " entries; content.xml parsed locally]"
      });
    });
  }

  /* 4) Rich Text Format (.rtf) */
  function parseRTF(text, filename) {
    if (text.trim().indexOf("{\\rtf") !== 0) {
      throw new Error("Input does not start with a valid {\\rtf header.");
    }
    var stack = [{ uc: 1, skip: false, bold: false, fs: 24 }];
    var events = [];
    var hexBuf = [];
    var i = 0;
    var n = text.length;

    function flushHex() {
      if (!hexBuf.length) return;
      var st = stack[stack.length - 1];
      if (!st.skip) {
        var chars = hexBuf.map(decodeCp1252Byte).join("");
        events.push({ kind: "text", val: chars, fs: st.fs, bold: st.bold });
      }
      hexBuf = [];
    }

    while (i < n) {
      var ch = text.charAt(i);
      var st = stack[stack.length - 1];
      if (ch === "{") {
        flushHex();
        stack.push({ uc: st.uc, skip: st.skip, bold: st.bold, fs: st.fs });
        i++;
      } else if (ch === "}") {
        flushHex();
        if (stack.length > 1) stack.pop();
        i++;
      } else if (ch === "\\") {
        i++;
        if (i >= n) break;
        var nxt = text.charAt(i);
        if (nxt === "\\" || nxt === "{" || nxt === "}") {
          flushHex();
          if (!st.skip) events.push({ kind: "text", val: nxt, fs: st.fs, bold: st.bold });
          i++;
        } else if (nxt === "*") {
          flushHex();
          st.skip = true;
          i++;
        } else if (nxt === "'") {
          if (i + 2 < n) {
            var code = parseInt(text.slice(i + 1, i + 3), 16);
            if (!isNaN(code)) hexBuf.push(code);
            i += 3;
          } else i++;
        } else if (nxt === "~") {
          flushHex();
          if (!st.skip) events.push({ kind: "text", val: " ", fs: st.fs, bold: st.bold });
          i++;
        } else if (nxt === "-" || nxt === "_") {
          flushHex();
          if (!st.skip) events.push({ kind: "text", val: "-", fs: st.fs, bold: st.bold });
          i++;
        } else if (/[A-Za-z]/.test(nxt)) {
          flushHex();
          var wordStart = i;
          while (i < n && /[A-Za-z]/.test(text.charAt(i))) i++;
          var word = text.slice(wordStart, i);
          var param = null;
          if (i < n && (text.charAt(i) === "-" || /[0-9]/.test(text.charAt(i)))) {
            var numStart = i;
            if (text.charAt(i) === "-") i++;
            while (i < n && /[0-9]/.test(text.charAt(i))) i++;
            param = parseInt(text.slice(numStart, i), 10);
          }
          if (i < n && text.charAt(i) === " ") i++;

          if (word === "fonttbl" || word === "colortbl" || word === "stylesheet" || word === "info" || word === "pict" || word === "object" || word === "header" || word === "footer") {
            st.skip = true;
          } else if (word === "uc" && param !== null) {
            st.uc = Math.max(0, param);
          } else if (word === "u" && param !== null) {
            if (!st.skip) {
              var cp = param < 0 ? param + 65536 : param;
              events.push({ kind: "text", val: String.fromCharCode(cp), fs: st.fs, bold: st.bold });
            }
            var skipCnt = st.uc;
            while (skipCnt > 0 && i < n) {
              if (text.charAt(i) === "\\" && text.charAt(i + 1) === "'") i += 3;
              else i++;
              skipCnt--;
            }
          } else if (word === "b") {
            st.bold = param !== 0;
          } else if (word === "fs" && param !== null) {
            st.fs = param;
          } else if (word === "par" || word === "line") {
            if (!st.skip) events.push({ kind: "par" });
          } else if (word === "tab") {
            if (!st.skip) events.push({ kind: "text", val: "\t", fs: st.fs, bold: st.bold });
          } else if (word === "cell") {
            if (!st.skip) events.push({ kind: "cell" });
          } else if (word === "row") {
            if (!st.skip) events.push({ kind: "row" });
          } else if (word === "emdash") {
            if (!st.skip) events.push({ kind: "text", val: "\u2014", fs: st.fs, bold: st.bold });
          } else if (word === "endash") {
            if (!st.skip) events.push({ kind: "text", val: "\u2013", fs: st.fs, bold: st.bold });
          }
        } else {
          i++;
        }
      } else if (ch === "\r" || ch === "\n") {
        i++;
      } else {
        flushHex();
        if (!st.skip) events.push({ kind: "text", val: ch, fs: st.fs, bold: st.bold });
        i++;
      }
    }
    flushHex();

    var paragraphs = [];
    var rtfTables = [];
    var curCells = [];
    var curTableRows = [];
    var buf = [];
    var bufFs = 24;
    var bufBold = false;

    function flushBufAsPar() {
      var s = buf.join("").replace(/[ \t]+/g, " ").trim();
      buf = [];
      if (!s) return;
      if (bufFs >= 32) paragraphs.push("# " + s);
      else if (bufFs >= 28 || (bufBold && s.length < 90)) paragraphs.push("## " + s);
      else paragraphs.push(s);
      bufFs = 24;
      bufBold = false;
    }

    events.forEach(function (ev) {
      if (ev.kind === "text") {
        buf.push(ev.val);
        if (ev.fs > bufFs) bufFs = ev.fs;
        if (ev.bold) bufBold = true;
      } else if (ev.kind === "cell") {
        curCells.push(buf.join("").replace(/\s+/g, " ").trim());
        buf = [];
      } else if (ev.kind === "row") {
        if (curCells.length) {
          curTableRows.push(curCells);
          curCells = [];
        }
      } else if (ev.kind === "par") {
        if (curTableRows.length && !curCells.length) {
          var cols = curTableRows[0];
          var rows = curTableRows.slice(1);
          rtfTables.push({ name: "exhibit_table_" + (rtfTables.length + 1), columns: cols, rows: rows });
          paragraphs.push(mdTable(cols, rows));
          curTableRows = [];
        }
        flushBufAsPar();
      }
    });
    if (curTableRows.length) {
      rtfTables.push({ name: "exhibit_table_" + (rtfTables.length + 1), columns: curTableRows[0], rows: curTableRows.slice(1) });
      paragraphs.push(mdTable(curTableRows[0], curTableRows.slice(1)));
    }
    flushBufAsPar();

    if (!rtfTables.length) {
      rtfTables.push({
        name: "sections",
        columns: ["index", "paragraph"],
        rows: paragraphs.map(function (p, idx) { return [String(idx + 1), p]; })
      });
    }

    return makeResult({
      format: "rtf",
      formatLabel: "Rich Text (.rtf)",
      filename: filename,
      metadata: { paragraph_count: paragraphs.length, table_count: rtfTables.length },
      tables: rtfTables,
      markdown: paragraphs.join("\n\n"),
      json: { format: "rtf", parser: "vergedocs-browser-rtf", paragraphs: paragraphs.length, tables: rtfTables },
      rawPreview: text
    });
  }

  /* 5) IRS Pub. 1220 FIRE 750-Byte 1099 */
  function parseFIRE(text, filename) {
    var normalized = text.replace(/\r\n/g, "\n").replace(/\r/g, "\n");
    var rawLines = normalized.split("\n").filter(function (l) { return l.length > 0; });
    var records = [];
    if (rawLines.length === 1 && rawLines[0].length >= 1500 && rawLines[0].length % 750 === 0) {
      for (var i = 0; i < rawLines[0].length; i += 750) records.push(rawLines[0].slice(i, i + 750));
    } else {
      records = rawLines;
    }

    function slice1(line, p1, len) { return line.slice(p1 - 1, p1 - 1 + len); }
    var transmitter = null;
    var payer = null;
    var payees = [];
    var cRecord = null;
    var fRecord = null;
    var sumBox1 = 0;
    var sumBox4 = 0;

    records.forEach(function (line) {
      var rtype = line.charAt(0);
      if (rtype === "T") {
        transmitter = {
          taxYear: slice1(line, 2, 4).trim(),
          tin: slice1(line, 7, 9).trim(),
          tcc: slice1(line, 16, 5).trim(),
          name: slice1(line, 30, 40).trim(),
          city: slice1(line, 160, 40).trim(),
          state: slice1(line, 200, 2).trim(),
          zip: slice1(line, 202, 9).trim()
        };
      } else if (rtype === "A") {
        payer = {
          taxYear: slice1(line, 2, 4).trim(),
          tin: slice1(line, 12, 9).trim(),
          returnType: slice1(line, 26, 2).trim(),
          name: slice1(line, 53, 40).trim(),
          city: slice1(line, 175, 40).trim(),
          state: slice1(line, 215, 2).trim(),
          zip: slice1(line, 217, 9).trim()
        };
      } else if (rtype === "B") {
        var tinType = slice1(line, 11, 1).trim();
        var rawTin = slice1(line, 12, 9).trim();
        var fmtTin = rawTin.length === 9
          ? (tinType === "1" ? rawTin.slice(0, 2) + "-" + rawTin.slice(2) : rawTin.slice(0, 3) + "-" + rawTin.slice(3, 5) + "-" + rawTin.slice(5))
          : rawTin;
        var box1 = parseInt(slice1(line, 55, 12).replace(/\D/g, "") || "0", 10) || 0;
        var box4 = parseInt(slice1(line, 91, 12).replace(/\D/g, "") || "0", 10) || 0;
        sumBox1 += box1;
        sumBox4 += box4;
        payees.push({
          seq: slice1(line, 500, 8).trim(),
          acct: slice1(line, 21, 20).trim(),
          name: slice1(line, 248, 40).trim(),
          tin: fmtTin,
          address: slice1(line, 368, 40).trim(),
          city: slice1(line, 448, 40).trim(),
          state: slice1(line, 488, 2).trim(),
          zip: slice1(line, 490, 9).trim(),
          box1Cents: box1,
          box4Cents: box4
        });
      } else if (rtype === "C") {
        cRecord = {
          payeeCount: parseInt(slice1(line, 2, 8).replace(/\D/g, "") || "0", 10) || 0,
          box1Cents: parseInt(slice1(line, 16, 18).replace(/\D/g, "") || "0", 10) || 0,
          box4Cents: parseInt(slice1(line, 70, 18).replace(/\D/g, "") || "0", 10) || 0
        };
      } else if (rtype === "F") {
        fRecord = {
          payerCount: parseInt(slice1(line, 2, 8).replace(/\D/g, "") || "0", 10) || 0,
          totalPayees: parseInt(slice1(line, 50, 8).replace(/\D/g, "") || "0", 10) || 0
        };
      }
    });

    var tieOutMatch = (!cRecord || (cRecord.payeeCount === payees.length && cRecord.box1Cents === sumBox1 && cRecord.box4Cents === sumBox4));
    var cols = ["Account", "Payee Name", "Payee TIN", "City", "State", "ZIP", "Box 1 (NEC)", "Box 4 (Tax)"];
    var rows = payees.map(function (p) {
      return [p.acct, p.name, "TIN: " + p.tin, p.city, p.state, p.zip, formatMoneyCents(p.box1Cents), formatMoneyCents(p.box4Cents)];
    });

    var mdParts = [
      "# IRS FIRE Pub. 1220 Batch: " + filename,
      "- **Tax Year:** " + ((payer && payer.taxYear) || (transmitter && transmitter.taxYear) || "2025") + " · **Payer:** " + (payer ? payer.name : "N/A") + " · **Payees:** " + payees.length,
      "- **Box 1 Control Total:** " + formatMoneyCents(sumBox1) + " · **Tie-Out Verified:** " + (tieOutMatch ? "PASS" : "MISMATCH"),
      "## Payee B-Records\n\n" + mdTable(cols, rows)
    ];

    return makeResult({
      format: "fire_1099",
      formatLabel: "IRS FIRE Pub 1220 (1099)",
      filename: filename,
      metadata: {
        tax_year: (payer && payer.taxYear) || "2025",
        payer: payer ? payer.name : "",
        payee_count: payees.length,
        box1_total: formatMoneyCents(sumBox1),
        tie_out_pass: tieOutMatch,
        record_count: records.length
      },
      tables: [{ name: "payees", columns: cols, rows: rows }],
      markdown: mdParts.join("\n\n"),
      json: {
        format: "fire_1099",
        parser: "vergedocs-browser-fire",
        transmitter: transmitter,
        payer: payer,
        control_tie_out: { passed: tieOutMatch, b_records: payees.length, box1_dollars: formatPlainDollars(sumBox1), box4_dollars: formatPlainDollars(sumBox4) },
        payees: payees
      },
      rawPreview: text
    });
  }

  /* 6) RFC 5322 eDiscovery (.eml) */
  function decodeQuotedPrintable(str) {
    return str
      .replace(/=\r?\n/g, "")
      .replace(/=([0-9A-Fa-f]{2})/g, function (_m, hex) {
        return String.fromCharCode(parseInt(hex, 16));
      });
  }

  function stripHtml(html) {
    return html
      .replace(/<style[\s\S]*?<\/style>/gi, " ")
      .replace(/<script[\s\S]*?<\/script>/gi, " ")
      .replace(/<br\s*\/?>/gi, "\n")
      .replace(/<\/(p|div|li|tr|h[1-6])>/gi, "\n")
      .replace(/<[^>]+>/g, " ")
      .replace(/&nbsp;/gi, " ")
      .replace(/&amp;/gi, "&")
      .replace(/&lt;/gi, "<")
      .replace(/&gt;/gi, ">")
      .replace(/\n{3,}/g, "\n\n")
      .trim();
  }

  function parseEML(text, filename) {
    var norm = text.replace(/\r\n/g, "\n");
    var splitIdx = norm.indexOf("\n\n");
    var rawHdrs = splitIdx >= 0 ? norm.slice(0, splitIdx) : norm;
    var rawBody = splitIdx >= 0 ? norm.slice(splitIdx + 2) : "";
    var unfolded = rawHdrs.replace(/\n[ \t]+/g, " ");
    var headers = {};
    unfolded.split("\n").forEach(function (line) {
      var col = line.indexOf(":");
      if (col > 0) {
        var k = line.slice(0, col).trim().toLowerCase();
        var v = line.slice(col + 1).trim();
        if (!headers[k]) headers[k] = v;
      }
    });

    var textBodies = [];
    var attachments = [];
    var ct = headers["content-type"] || "text/plain";
    var bm = /boundary="?([^";\s]+)"?/i.exec(ct);

    function walkMime(bodyStr, boundary) {
      if (!boundary) {
        textBodies.push(bodyStr.trim());
        return;
      }
      var parts = bodyStr.split("--" + boundary);
      parts.slice(1).forEach(function (part) {
        if (part.indexOf("--") === 0) return;
        var pSplit = part.indexOf("\n\n");
        if (pSplit < 0) return;
        var pHdr = part.slice(0, pSplit).replace(/\n[ \t]+/g, " ");
        var pBody = part.slice(pSplit + 2).replace(/\n$/, "");
        var pMap = {};
        pHdr.split("\n").forEach(function (hl) {
          var ci = hl.indexOf(":");
          if (ci > 0) pMap[hl.slice(0, ci).trim().toLowerCase()] = hl.slice(ci + 1).trim();
        });
        var pct = pMap["content-type"] || "text/plain";
        var pDisp = pMap["content-disposition"] || "";
        var cte = (pMap["content-transfer-encoding"] || "").toLowerCase();
        var subBm = /boundary="?([^";\s]+)"?/i.exec(pct);
        if (subBm) {
          walkMime(pBody, subBm[1]);
          return;
        }
        var fnameM = /filename="?([^";\r\n]+)"?/i.exec(pDisp) || /name="?([^";\r\n]+)"?/i.exec(pct);
        if (pDisp.toLowerCase().indexOf("attachment") !== -1 || fnameM) {
          var cleanB64 = pBody.replace(/\s+/g, "");
          var rawBytes;
          if (cte === "base64" && /^[A-Za-z0-9+/=]+$/.test(cleanB64)) {
            try {
              var bin = atob(cleanB64);
              rawBytes = new Uint8Array(bin.length);
              for (var bi = 0; bi < bin.length; bi++) rawBytes[bi] = bin.charCodeAt(bi);
            } catch (_e) {
              rawBytes = encodeUtf8(pBody);
            }
          } else {
            rawBytes = encodeUtf8(pBody);
          }
          attachments.push({
            filename: fnameM ? fnameM[1] : "attachment.bin",
            contentType: pct.split(";")[0].trim(),
            sizeBytes: rawBytes.length,
            sha256: sha256Hex(rawBytes)
          });
        } else if (pct.toLowerCase().indexOf("text/plain") !== -1) {
          textBodies.push(cte === "quoted-printable" ? decodeQuotedPrintable(pBody) : pBody.trim());
        } else if (pct.toLowerCase().indexOf("text/html") !== -1 && !textBodies.length) {
          var decoded = cte === "quoted-printable" ? decodeQuotedPrintable(pBody) : pBody;
          textBodies.push(stripHtml(decoded));
        }
      });
    }
    walkMime(rawBody, bm ? bm[1] : null);

    var combinedBody = textBodies.join("\n\n").trim();
    var hdrRows = [
      ["Subject", headers.subject || "(No Subject)"],
      ["From", headers.from || ""],
      ["To", headers.to || ""],
      ["Cc", headers.cc || ""],
      ["Date", headers.date || ""],
      ["Message-ID", headers["message-id"] || ""]
    ].filter(function (r) { return r[1]; });

    var attRows = attachments.map(function (a) {
      return [a.filename, a.contentType, formatBytes(a.sizeBytes), a.sha256];
    });

    var mdParts = [
      "# eDiscovery Email: " + (headers.subject || filename),
      "## RFC 5322 Headers\n\n" + mdTable(["header", "value"], hdrRows),
      "## Message Body\n\n" + (combinedBody || "_(Empty body)_")
    ];
    if (attRows.length) mdParts.push("## MIME Attachments\n\n" + mdTable(["filename", "content_type", "size", "sha256"], attRows));

    var outTables = [{ name: "headers", columns: ["header", "value"], rows: hdrRows }];
    if (attRows.length) outTables.push({ name: "attachments", columns: ["filename", "content_type", "size", "sha256"], rows: attRows });

    return makeResult({
      format: "eml",
      formatLabel: "RFC 5322 Email (.eml)",
      filename: filename,
      metadata: { subject: headers.subject || "", attachments: attachments.length },
      tables: outTables,
      markdown: mdParts.join("\n\n"),
      json: { format: "eml", parser: "vergedocs-browser-eml", headers: headers, attachments: attachments, body: combinedBody },
      rawPreview: text
    });
  }

  /* 7) Outlook Message (.msg — OLE2 MAPI) */
  function parseMSG(bytes, filename) {
    var ole = parseOle2(bytes);
    var mapiProps = {};
    var attachGroups = {};

    Object.keys(ole.streams).forEach(function (spath) {
      var payload = ole.streams[spath];
      var leaf = spath.split("/").pop();
      var attM = /(__attach_version1\.0_#[^/]+)/i.exec(spath);
      var propM = /^__substg1\.0_([0-9A-Fa-f]{4})([0-9A-Fa-f]{4})$/.exec(leaf);
      if (attM && propM) {
        var gid = attM[1];
        if (!attachGroups[gid]) attachGroups[gid] = {};
        var pid = propM[1].toUpperCase();
        var ptype = propM[2].toUpperCase();
        if ((pid === "3707" || pid === "3704") && (ptype === "001F" || ptype === "001E")) {
          attachGroups[gid].filename = (ptype === "001F" ? decodeUtf16Le(payload) : decodeUtf8(payload)).replace(/\0+$/, "").trim();
        } else if (pid === "3701" && ptype === "0102") {
          attachGroups[gid].sizeBytes = payload.length;
          attachGroups[gid].sha256 = sha256Hex(payload);
        } else if (pid === "370E" && (ptype === "001F" || ptype === "001E")) {
          attachGroups[gid].contentType = (ptype === "001F" ? decodeUtf16Le(payload) : decodeUtf8(payload)).replace(/\0+$/, "").trim();
        }
        return;
      }
      if (propM) {
        var mPid = propM[1].toUpperCase();
        var mType = propM[2].toUpperCase();
        if (mType === "001F" || mType === "001E") {
          var val = (mType === "001F" ? decodeUtf16Le(payload) : decodeUtf8(payload)).replace(/\0+$/, "").trim();
          if (val && (!mapiProps[mPid] || mType === "001F")) mapiProps[mPid] = val;
        }
      }
    });

    var subject = mapiProps["0037"] || ole.properties.title || "(No Subject)";
    var senderName = mapiProps["0C1A"] || "";
    var senderEmail = mapiProps["0C1F"] || mapiProps["0065"] || "";
    var fromVal = senderName && senderEmail ? (senderName + " <" + senderEmail + ">") : (senderEmail || senderName);
    var toVal = mapiProps["0E04"] || "";
    var ccVal = mapiProps["0E03"] || "";
    var msgId = mapiProps["1035"] || "";
    var body = mapiProps["1000"] || (mapiProps["1013"] ? stripHtml(mapiProps["1013"]) : "");
    if (!body) {
      var fallbackRuns = [];
      Object.keys(ole.streams).forEach(function (sp) {
        if (sp.toLowerCase().indexOf("summaryinformation") === -1) {
          fallbackRuns = fallbackRuns.concat(extractUtf16LeRuns(ole.streams[sp], 4, 200));
        }
      });
      body = fallbackRuns.join("\n\n");
    }

    var containerSha = sha256Hex(bytes);
    var msgSha = sha256Hex(encodeUtf8([fromVal, toVal, ccVal, subject, body].join("\n")));
    var batesId = "MSG-000001";

    var hdrRows = [
      ["Bates ID", batesId],
      ["Subject", subject],
      ["From", fromVal],
      ["To", toVal],
      ["Cc", ccVal],
      ["Message-ID", msgId],
      ["Container SHA-256", containerSha],
      ["Message SHA-256", msgSha]
    ].filter(function (r) { return r[1]; });

    var attRows = Object.keys(attachGroups).map(function (k) {
      var a = attachGroups[k];
      return [a.filename || "attachment.bin", a.contentType || "application/octet-stream", formatBytes(a.sizeBytes || 0), a.sha256 || ""];
    });

    var mdParts = [
      "# Outlook Message [" + batesId + "]: " + subject,
      "## MAPI Headers & Chain of Custody\n\n" + mdTable(["property", "value"], hdrRows),
      "## Message Body\n\n" + (body || "_(Empty body)_")
    ];
    if (attRows.length) mdParts.push("## MAPI Attachments\n\n" + mdTable(["filename", "content_type", "size", "sha256"], attRows));

    var outTables = [{ name: "headers", columns: ["property", "value"], rows: hdrRows }];
    if (attRows.length) outTables.push({ name: "attachments", columns: ["filename", "content_type", "size", "sha256"], rows: attRows });

    return makeResult({
      format: "msg",
      formatLabel: "Outlook Message (.msg)",
      filename: filename,
      metadata: { bates_id: batesId, stream_count: Object.keys(ole.streams).length, attachments: attRows.length, container_sha256: containerSha },
      tables: outTables,
      markdown: mdParts.join("\n\n"),
      json: { format: "msg", parser: "vergedocs-browser-ole2-msg", bates_id: batesId, headers: hdrRows, attachments: attRows, body: body },
      rawPreview: "[OLE2 CFBF .msg container: " + Object.keys(ole.streams).length + " MAPI streams parsed locally]"
    });
  }

  /* 8) Microsoft Project (.mpp — OLE2 CFBF) */
  function parseMPP(bytes, filename) {
    var ole = parseOle2(bytes);
    var streamPaths = Object.keys(ole.streams);
    var lowerNames = streamPaths.map(function (p) { return p.split("/").pop().toLowerCase(); });
    var projFormat = "Microsoft Project OLE2 Container";
    if (lowerNames.some(function (n) { return n.indexOf("props14") !== -1; })) projFormat = "Microsoft Project 2010–2024 (MPP14)";
    else if (lowerNames.some(function (n) { return n.indexOf("props12") !== -1; })) projFormat = "Microsoft Project 2007 (MPP12)";
    else if (lowerNames.some(function (n) { return n.indexOf("props11") !== -1; })) projFormat = "Microsoft Project 2003 (MPP11)";

    var taskRows = [];
    var ganttTasks = [];
    var predRows = [];
    var seen = {};
    var wbsRe = /^(?:WBS[-_\s]*)?(\d+(?:\.\d+){1,6})\b/;
    var durRe = /\b(\d+(?:\.\d+)?)\s*(days?|hrs?|hours?|wks?|weeks?|d|h|w)\b/i;
    var predRe = /\b(?:pred(?:ecessors?)?|depends\s+on)\s*[:=]\s*([A-Za-z0-9_.,+\-\s]+)/i;
    var critRe = /\b(?:critical|0d\s*float|float\s*[:=]\s*0)\b/i;

    streamPaths.forEach(function (sp) {
      if (sp.toLowerCase().indexOf("summaryinformation") !== -1) return;
      var payload = ole.streams[sp];
      var runs = extractUtf16LeRuns(payload, 3, 400);
      if (!runs.length) runs = extractAsciiRuns(payload, 4, 400);
      runs.forEach(function (txt) {
        if (seen[txt]) return;
        seen[txt] = true;

        var consM = /^\s*([A-Za-z0-9_.-]+)\s*(<-|->)\s*([A-Za-z0-9_.-]+)(?:\s*\(\s*(FS|SS|FF|SF)\s*([^)]*)\))?/i.exec(txt);
        if (consM) {
          predRows.push([consM[2] === "<-" ? consM[1] : consM[3], consM[2] === "<-" ? consM[3] : consM[1], (consM[4] || "FS").toUpperCase(), (consM[5] || "0").trim()]);
          return;
        }
        var wm = wbsRe.exec(txt);
        var wbsCode = wm ? wm[1] : "";
        var dm = durRe.exec(txt);
        var durStr = dm ? (dm[1] + dm[2].charAt(0).toLowerCase()) : "1d";
        var durHours = dm ? (parseFloat(dm[1]) * (dm[2].toLowerCase().charAt(0) === "h" ? 1 : dm[2].toLowerCase().charAt(0) === "w" ? 40 : 8)) : 8;
        var pm = predRe.exec(txt);
        var predStr = pm ? pm[1].trim() : "";
        var isCrit = critRe.test(txt) || (wbsCode !== "" && predStr !== "");
        var cleanTitle = txt.replace(wbsRe, "").replace(/\[(?:critical|pred[^\]]*)\]/gi, "").replace(/\s+/g, " ").trim() || txt;

        if (wbsCode || dm || pm || sp.toLowerCase().indexOf("task") !== -1) {
          var tid = wbsCode || ("T-" + (taskRows.length + 1));
          taskRows.push([tid, wbsCode, cleanTitle, durStr, isCrit ? "Yes" : "No", predStr, sp]);
          ganttTasks.push({
            id: tid,
            name: cleanTitle.replace(/\([^)]*\)$/, "").trim(),
            wbs: wbsCode || "Project",
            durationHours: durHours,
            durationLabel: durStr,
            floatHours: isCrit ? 0 : 16,
            critical: isCrit,
            milestone: durHours === 0
          });
        }
      });
    });

    var streamRows = ole.entries.map(function (e) { return [e.path, e.typeLabel, String(e.size)]; });
    var mdParts = [
      "# Microsoft Project Schedule: " + filename + " (.mpp)",
      "- **Project Format:** " + projFormat + " · **OLE2 Version:** " + ole.majorVersion + "." + ole.minorVersion + " · **Streams:** " + streamPaths.length + " · **Tasks Extracted:** " + taskRows.length
    ];
    if (taskRows.length) {
      mdParts.push("## Extracted Tasks & WBS\n\n" + mdTable(["task_id", "wbs_code", "task_name", "duration", "critical", "predecessors", "stream"], taskRows));
    }
    if (predRows.length) {
      mdParts.push("## Predecessor Links\n\n" + mdTable(["task_ref", "predecessor_ref", "link_type", "lag"], predRows));
    }
    mdParts.push("## OLE2 Stream Manifest\n\n" + mdTable(["path", "type", "size_bytes"], streamRows));

    var outTables = [];
    if (taskRows.length) outTables.push({ name: "tasks", columns: ["task_id", "wbs_code", "task_name", "duration", "critical", "predecessors", "stream"], rows: taskRows });
    if (predRows.length) outTables.push({ name: "predecessors", columns: ["task_ref", "predecessor_ref", "link_type", "lag"], rows: predRows });
    outTables.push({ name: "streams", columns: ["path", "type", "size_bytes"], rows: streamRows });

    return makeResult({
      format: "mpp",
      formatLabel: "Microsoft Project (.mpp)",
      filename: filename,
      metadata: { project_format: projFormat, stream_count: streamPaths.length, task_count: taskRows.length, predecessor_count: predRows.length },
      tables: outTables,
      markdown: mdParts.join("\n\n"),
      ganttTasks: ganttTasks,
      json: { format: "mpp", parser: "vergedocs-browser-ole2-mpp", project_format: projFormat, properties: ole.properties, tables: outTables },
      rawPreview: "[OLE2 CFBF .mpp container: " + streamPaths.length + " streams parsed locally]"
    });
  }

  /* 9) Microsoft Publisher (.pub — OLE2 CFBF) */
  function parsePUB(bytes, filename) {
    var ole = parseOle2(bytes);
    var streamPaths = Object.keys(ole.streams);
    var quillPaths = streamPaths.filter(function (p) {
      var low = p.toLowerCase();
      return (low.indexOf("quill") !== -1 || p.split("/").pop().toLowerCase() === "contents") && low.indexOf("summaryinformation") === -1;
    });
    var escherPaths = streamPaths.filter(function (p) {
      var low = p.toLowerCase();
      return low.indexOf("escher") !== -1 || low.indexOf("envelope") !== -1;
    });
    var ordered = quillPaths.concat(streamPaths.filter(function (p) {
      return quillPaths.indexOf(p) === -1 && p.toLowerCase().indexOf("summaryinformation") === -1;
    }));

    var paragraphs = [];
    var storyRows = [];
    var seen = {};
    ordered.forEach(function (sp) {
      var payload = ole.streams[sp];
      var runs = extractUtf16LeRuns(payload, 3, 500);
      if (!runs.length) runs = extractAsciiRuns(payload, 5, 500);
      runs.forEach(function (para) {
        if (seen[para]) return;
        seen[para] = true;
        paragraphs.push(para);
        storyRows.push([String(storyRows.length + 1), sp, para]);
      });
    });

    var wordCount = paragraphs.reduce(function (acc, p) { return acc + p.split(/\s+/).filter(Boolean).length; }, 0);
    var streamRows = ole.entries.map(function (e) { return [e.path, e.typeLabel, String(e.size)]; });
    var mdParts = [
      "# Microsoft Publisher Document: " + filename + " (.pub)",
      "- **OLE2 CFBF Version:** " + ole.majorVersion + "." + ole.minorVersion + " · **Quill/CONTENTS Streams:** " + quillPaths.length + " · **Escher Layout Streams:** " + escherPaths.length + " · **Paragraphs:** " + paragraphs.length + " · **Words:** " + wordCount
    ];
    if (paragraphs.length) mdParts.push("## Extracted Story Text\n\n" + paragraphs.join("\n\n"));
    mdParts.push("## OLE2 Stream Manifest\n\n" + mdTable(["path", "type", "size_bytes"], streamRows));

    var outTables = [];
    if (storyRows.length) outTables.push({ name: "stories", columns: ["index", "stream", "paragraph"], rows: storyRows });
    outTables.push({ name: "streams", columns: ["path", "type", "size_bytes"], rows: streamRows });

    return makeResult({
      format: "pub",
      formatLabel: "Microsoft Publisher (.pub)",
      filename: filename,
      metadata: { quill_streams: quillPaths.length, escher_streams: escherPaths.length, paragraph_count: paragraphs.length, word_count: wordCount },
      tables: outTables,
      markdown: mdParts.join("\n\n"),
      json: { format: "pub", parser: "vergedocs-browser-ole2-pub", properties: ole.properties, paragraphs: paragraphs, tables: outTables },
      rawPreview: "[OLE2 CFBF .pub container: " + streamPaths.length + " streams parsed locally]"
    });
  }

  /* 10) Corel WordPerfect (.wpd) */
  function parseWPD(bytes, filename) {
    if (bytes.length < 16 || bytes[0] !== 0xFF || bytes[1] !== 0x57 || bytes[2] !== 0x50 || bytes[3] !== 0x43) {
      throw new Error("Input does not start with valid WordPerfect (\\xFFWPC) magic signature.");
    }
    var docAreaPtr = readU32(bytes, 4);
    var productType = bytes[8];
    var fileType = bytes[9];
    var majorVer = bytes[10];
    var minorVer = bytes[11];
    var encKey = readU16(bytes, 12);
    if (encKey !== 0) {
      throw new Error("WordPerfect document is password-encrypted (non-zero encryption key).");
    }
    var wpVersion = majorVer === 0 ? ("WordPerfect 5." + minorVer) : majorVer === 2 ? ("WordPerfect 6.x/10+ (2." + minorVer + ")") : ("WordPerfect " + majorVer + "." + minorVer);
    var wpTypo = { 0: "•", 1: "◦", 2: "▪", 28: "‘", 29: "’", 31: "“", 32: "”", 33: "–", 34: "—", 36: "™", 37: "®", 38: "©", 41: "…" };

    var pos = docAreaPtr >= 16 && docAreaPtr < bytes.length ? docAreaPtr : 16;
    var out = [];
    var fmtPackets = 0;
    while (pos < bytes.length) {
      var b = bytes[pos];
      if (b >= 0x20 && b <= 0x7E) {
        out.push(String.fromCharCode(b));
        pos++;
      } else if (b === 0x09) {
        out.push("\t"); pos++;
      } else if (b === 0x0A || b === 0x0D || b === 0x85 || b === 0x86 || b === 0x87 || b === 0xCC || b === 0xCD) {
        out.push("\n"); pos++;
      } else if (b === 0x80 || b === 0x81) {
        out.push(" "); pos++;
      } else if (b >= 0x82 && b <= 0x84) {
        out.push("-"); pos++;
      } else if (b === 0xC0 && pos + 3 < bytes.length && bytes[pos + 3] === 0xC0) {
        var chCode = bytes[pos + 1];
        var chSet = bytes[pos + 2];
        if (chSet === 0 && chCode >= 0x20 && chCode <= 0x7E) out.push(String.fromCharCode(chCode));
        else if (chSet === 1) out.push(decodeCp1252Byte(chCode));
        else if (chSet === 4 && wpTypo[chCode]) out.push(wpTypo[chCode]);
        pos += 4;
      } else if (b >= 0xC1 && b <= 0xCF) {
        var endIdx = -1;
        for (var j = pos + 1; j < Math.min(bytes.length, pos + 32); j++) {
          if (bytes[j] === b) { endIdx = j; break; }
        }
        fmtPackets++;
        pos = endIdx !== -1 ? endIdx + 1 : pos + 1;
      } else if (b >= 0xD0 && pos + 4 <= bytes.length) {
        var pktSize = readU16(bytes, pos + 2);
        var step = pktSize >= 4 && pos + pktSize <= bytes.length ? pktSize : 1;
        if (step >= 4) fmtPackets++;
        if (b === 0xD4) out.push("\n");
        pos += step;
      } else {
        pos++;
      }
    }

    var paragraphs = out.join("").split(/\n+/).map(function (l) {
      return l.replace(/[ \t]+/g, " ").trim();
    }).filter(Boolean);

    var infoRows = [
      ["version", wpVersion],
      ["product_type", String(productType)],
      ["file_type", String(fileType)],
      ["document_area_offset", String(docAreaPtr)],
      ["format_packets", String(fmtPackets)],
      ["paragraph_count", String(paragraphs.length)]
    ];
    var paraRows = paragraphs.map(function (p, idx) { return [String(idx + 1), p]; });
    var mdParts = [
      "# WordPerfect Document: " + filename + " (.wpd)",
      "## Document Header\n\n" + mdTable(["property", "value"], infoRows),
      "## Extracted Text\n\n" + (paragraphs.length ? paragraphs.join("\n\n") : "_(No printable text extracted.)_")
    ];

    return makeResult({
      format: "wpd",
      formatLabel: "Corel WordPerfect (.wpd)",
      filename: filename,
      metadata: { wpd_version: wpVersion, paragraph_count: paragraphs.length, format_packets: fmtPackets },
      tables: [
        { name: "document_info", columns: ["property", "value"], rows: infoRows },
        { name: "paragraphs", columns: ["index", "text"], rows: paraRows }
      ],
      markdown: mdParts.join("\n\n"),
      json: { format: "wpd", parser: "vergedocs-browser-wpd", version: wpVersion, paragraphs: paragraphs },
      rawPreview: "[WordPerfect Binary " + wpVersion + " · " + bytes.length + " bytes parsed locally]"
    });
  }

  /* 11) Microsoft Access (.mdb / .accdb — Jet 3/4 & ACE) */
  function parseMDB(bytes, filename) {
    if (bytes.length < 32) throw new Error("Truncated Microsoft Access binary input.");
    var magic = decodeUtf8(bytes.subarray(4, 20));
    if (magic !== "Standard Jet DB\0" && magic !== "Standard ACE DB\0") {
      throw new Error("Input missing valid Access header ('Standard Jet DB' or 'Standard ACE DB').");
    }
    var engineSig = magic.replace(/\0+$/, "");
    var verByte = bytes[20];
    var verMap = {
      0x00: ["Jet 3 (Access 97)", 2048],
      0x01: ["Jet 4 (Access 2000–2003)", 4096],
      0x02: ["ACE 12 (Access 2007)", 4096],
      0x03: ["ACE 14 (Access 2010)", 4096],
      0x04: ["ACE 15 (Access 2013)", 4096],
      0x05: ["ACE 16 (Access 2016+)", 4096]
    };
    var info = verMap[verByte] || [engineSig, engineSig === "Standard ACE DB" ? 4096 : 2048];
    var formatVersion = info[0];
    var pageSize = info[1];
    var pageCount = Math.max(1, Math.ceil(bytes.length / pageSize));
    var pageTypes = { 0x00: "db_header", 0x01: "data", 0x02: "tdef", 0x03: "index_intermediate", 0x04: "index_leaf", 0x05: "usage_map" };

    var catalogRows = [];
    var schemaRows = [];
    var recordRows = [];
    var seenTables = {};
    var seenRecs = {};

    for (var p = 0; p < Math.min(pageCount, 1024); p++) {
      var page = bytes.subarray(p * pageSize, Math.min(bytes.length, (p + 1) * pageSize));
      if (!page.length) break;
      var ptype = pageTypes[page[0]] || ("0x" + page[0].toString(16));
      if (p === 0) continue;

      var combined = [];
      var seenPage = {};
      extractUtf16LeRuns(page, 3, 200).concat(extractAsciiRuns(page, 4, 200)).forEach(function (t) {
        if (!seenPage[t]) { seenPage[t] = true; combined.push(t); }
      });

      if (ptype === "tdef") {
        var declaredRows = page.length >= 20 ? readU32(page, 16) : 0;
        var declaredCols = page.length >= 47 ? readU16(page, 45) : 0;
        if (declaredRows > 100000000) declaredRows = 0;
        if (declaredCols > 1024) declaredCols = 0;
        var idents = combined.filter(function (t) { return /^[A-Za-z_][A-Za-z0-9_]{1,48}$/.test(t); });
        schemaRows.push([String(p), idents.slice(0, 24).join(", "), String(declaredRows), String(declaredCols || idents.length)]);
      }

      combined.forEach(function (tok) {
        if (tok.indexOf("MSys") === 0 && !seenTables[tok]) {
          seenTables[tok] = true;
          catalogRows.push([tok, "system", String(p)]);
        } else if (ptype === "tdef" && /^[A-Za-z_][A-Za-z0-9_]{1,48}$/.test(tok) && !seenTables[tok]) {
          seenTables[tok] = true;
          catalogRows.push([tok, "tdef_table", String(p)]);
        }
        if (!seenRecs[tok]) {
          seenRecs[tok] = true;
          recordRows.push([String(p), ptype, tok]);
        }
      });
    }

    var metaRows = [
      ["engine_signature", engineSig],
      ["format_version", formatVersion],
      ["page_size_bytes", String(pageSize)],
      ["page_count", String(pageCount)],
      ["discovered_tables", String(catalogRows.length)],
      ["extracted_values", String(recordRows.length)]
    ];

    var mdParts = [
      "# Microsoft Access Database: " + filename,
      "## Database Header\n\n" + mdTable(["property", "value"], metaRows)
    ];
    if (catalogRows.length) mdParts.push("## Discovered Tables\n\n" + mdTable(["name", "category", "page_index"], catalogRows));
    if (schemaRows.length) mdParts.push("## TDEF Table Schemas\n\n" + mdTable(["page_index", "identifiers", "declared_rows", "column_count"], schemaRows));
    if (recordRows.length) mdParts.push("## Extracted Page Strings & Records\n\n" + mdTable(["page_index", "page_type", "value"], recordRows, 150));

    var outTables = [{ name: "database_info", columns: ["property", "value"], rows: metaRows }];
    if (catalogRows.length) outTables.push({ name: "catalog_tables", columns: ["name", "category", "page_index"], rows: catalogRows });
    if (schemaRows.length) outTables.push({ name: "table_schemas", columns: ["page_index", "identifiers", "declared_rows", "column_count"], rows: schemaRows });
    if (recordRows.length) outTables.push({ name: "extracted_records", columns: ["page_index", "page_type", "value"], rows: recordRows });

    return makeResult({
      format: filename.toLowerCase().slice(-6) === ".accdb" ? "accdb" : "mdb",
      formatLabel: "Microsoft Access (" + formatVersion + ")",
      filename: filename,
      metadata: { engine_signature: engineSig, format_version: formatVersion, page_count: pageCount, table_count: catalogRows.length },
      tables: outTables,
      markdown: mdParts.join("\n\n"),
      json: { format: "mdb", parser: "vergedocs-browser-jet-ace", metadata: metaRows, tables: outTables },
      rawPreview: "[" + engineSig + " · " + pageCount + " pages × " + pageSize + " B parsed locally]"
    });
  }

  /* 12) Microsoft XPS / OpenXPS (.xps / .oxps — ZIP Package) */
  function parseXPS(bytes, filename) {
    return readZip(bytes).then(function (zip) {
      var fpages = zip.names.filter(function (n) {
        return /\.fpage$/i.test(n);
      }).sort();
      if (!fpages.length) throw new Error("XPS archive contains no .fpage FixedPage XML entries.");

      var mdParts = ["# XPS Fixed Document: " + filename];
      var pageRows = [];
      var lineRows = [];

      fpages.forEach(function (fp, pIdx) {
        var doc = parseXmlDoc(zip.getText(fp));
        if (!doc) return;
        var glyphs = [];
        var all = doc.getElementsByTagName("*");
        for (var i = 0; i < all.length; i++) {
          var el = all[i];
          if (localName(el) !== "Glyphs") continue;
          var u = el.getAttribute("UnicodeString") || "";
          if (!u) continue;
          var oy = parseFloat(el.getAttribute("OriginY") || "0") || 0;
          var ox = parseFloat(el.getAttribute("OriginX") || "0") || 0;
          glyphs.push({ oy: oy, ox: ox, u: u });
        }
        glyphs.sort(function (a, b) {
          var ba = Math.round(a.oy / 4.0);
          var bb = Math.round(b.oy / 4.0);
          return ba !== bb ? ba - bb : a.ox - b.ox;
        });

        var lines = [];
        var lastBand = null;
        var buf = [];
        glyphs.forEach(function (g) {
          var band = Math.round(g.oy / 4.0);
          if (lastBand !== null && band !== lastBand) {
            lines.push(buf.join(" ").trim());
            buf = [];
          }
          buf.push(g.u);
          lastBand = band;
        });
        if (buf.length) lines.push(buf.join(" ").trim());
        lines = lines.filter(Boolean);
        lines.forEach(function (ln, lIdx) {
          lineRows.push([String(pIdx + 1), String(lIdx + 1), ln]);
        });
        var pageText = lines.join("\n");
        pageRows.push([String(pIdx + 1), String(glyphs.length), String(pageText.length)]);
        mdParts.push("## Page " + (pIdx + 1) + "\n\n" + (pageText || "_(No extractable glyphs)_"));
      });

      var outTables = [
        { name: "pages", columns: ["page", "glyph_runs", "char_count"], rows: pageRows },
        { name: "extracted_lines", columns: ["page", "line", "text"], rows: lineRows }
      ];

      return makeResult({
        format: "xps",
        formatLabel: "Microsoft XPS (.xps)",
        filename: filename,
        metadata: { page_count: fpages.length, line_count: lineRows.length },
        tables: outTables,
        markdown: mdParts.join("\n\n"),
        json: { format: "xps", parser: "vergedocs-browser-xps", pages: fpages.length, tables: outTables },
        rawPreview: "[XPS OPC Package: " + fpages.length + " FixedPage XMLs parsed locally]"
      });
    });
  }

  /* Delimited CSV/TSV fallback */
  function parseDelimited(text, filename) {
    var first = text.split(/\r?\n/)[0] || "";
    var delim = filename.toLowerCase().slice(-4) === ".tsv" || (first.match(/\t/g) || []).length > (first.match(/,/g) || []).length ? "\t" : ",";
    var rows = text.replace(/\r\n/g, "\n").split("\n").filter(Boolean).map(function (line) {
      return line.split(delim);
    });
    var cols = rows.length ? rows[0] : ["col_1"];
    var dataRows = rows.slice(1);
    return makeResult({
      format: delim === "\t" ? "tsv" : "csv",
      formatLabel: delim === "\t" ? "TSV (Tab)" : "CSV (Comma)",
      filename: filename,
      metadata: { row_count: dataRows.length, column_count: cols.length },
      tables: [{ name: "records", columns: cols, rows: dataRows }],
      markdown: "# Structured Table: " + filename + "\n\n" + mdTable(cols, dataRows),
      json: { format: delim === "\t" ? "tsv" : "csv", parser: "vergedocs-browser-csv", columns: cols, rows: dataRows },
      rawPreview: text
    });
  }

  /* -------------------------------------------------------------------------
   * 7. Built-In Sample Fixtures for All 12 Formats (Real Binary + Spec Text)
   * ------------------------------------------------------------------------- */
  function makeFixedRecord(len, fields) {
    var arr = new Array(len);
    for (var i = 0; i < len; i++) arr[i] = " ";
    fields.forEach(function (f) {
      var pos = f[0] - 1;
      var width = f[1];
      var val = String(f[2] == null ? "" : f[2]);
      var pad = f[3] || " ";
      var right = !!f[4];
      if (val.length > width) val = val.slice(0, width);
      if (right) while (val.length < width) val = pad + val;
      else while (val.length < width) val = val + pad;
      for (var j = 0; j < width; j++) arr[pos + j] = val.charAt(j);
    });
    return arr.join("");
  }

  var SAMPLES = {
    xer: {
      id: "xer",
      label: ".xer",
      title: "Primavera P6 Schedule",
      filename: "substation_west_2026.xer",
      isBinary: false,
      getData: function () {
        return [
          "ERMHDR\t20.12\t2026-04-01\tProject\tvergedocs\tDemo\tdbxDatabaseNoName\tProject Management\tUSD",
          "%T\tPROJECT",
          "%F\tproj_id\tproj_short_name\tplan_start_date\tplan_end_date",
          "%R\t4102\tSUB-WEST-26\t2026-04-06 08:00\t2026-07-23 17:00",
          "%T\tPROJWBS",
          "%F\twbs_id\tproj_id\tparent_wbs_id\twbs_short_name\twbs_name",
          "%R\t9001\t4102\t\tSUB26\tWest Grid 230kV Substation Upgrade",
          "%R\t9002\t4102\t9001\t1.1\tEngineering & Outage Lock",
          "%R\t9003\t4102\t9001\t1.2\tCivil & Foundation Works",
          "%R\t9004\t4102\t9001\t1.3\tSwitchgear & Commissioning",
          "%T\tTASK",
          "%F\ttask_id\tproj_id\twbs_id\ttask_code\ttask_name\tstatus_code\ttask_type\ttarget_drtn_hr_cnt\tremain_drtn_hr_cnt\ttotal_float_hr_cnt\ttarget_start_date\ttarget_end_date\tdriving_path_flag",
          "%R\t1001\t4102\t9002\tA1010\tNotice to Proceed & Outage Lock\tTK_Complete\tTT_Mile\t0\t0\t0\t2026-04-06 08:00\t2026-04-06 08:00\tY",
          "%R\t1002\t4102\t9002\tA1020\tIFC Protection Relay Schematics\tTK_Complete\tTT_Task\t80\t0\t0\t2026-04-06 08:00\t2026-04-17 17:00\tY",
          "%R\t1003\t4102\t9003\tA1030\tExcavation & Ground Grid Trenching\tTK_Active\tTT_Task\t120\t48\t0\t2026-04-20 08:00\t2026-05-08 17:00\tY",
          "%R\t1004\t4102\t9003\tA1040\tContainment Basin Concrete Pour\tTK_NotStart\tTT_Task\t96\t96\t0\t2026-05-11 08:00\t2026-05-26 17:00\tY",
          "%R\t1005\t4102\t9003\tA1050\tPerimeter Security Fence & Lighting\tTK_NotStart\tTT_Task\t64\t64\t160\t2026-05-11 08:00\t2026-05-20 17:00\tN",
          "%R\t1006\t4102\t9004\tA1060\t230kV Autotransformer FAT\tTK_Active\tTT_Task\t40\t16\t24\t2026-05-04 08:00\t2026-05-08 17:00\tN",
          "%R\t1007\t4102\t9004\tA1070\tHeavy Haul & Crane Pad Rigging\tTK_NotStart\tTT_Task\t48\t48\t0\t2026-05-27 08:00\t2026-06-03 17:00\tY",
          "%R\t1008\t4102\t9004\tA1080\tSF6 Switchgear Bay Erection\tTK_NotStart\tTT_Task\t160\t160\t0\t2026-06-04 08:00\t2026-07-01 17:00\tY",
          "%R\t1009\t4102\t9004\tA1090\tRelay End-to-End Protection Test\tTK_NotStart\tTT_Task\t120\t120\t0\t2026-07-02 08:00\t2026-07-22 17:00\tY",
          "%R\t1010\t4102\t9004\tA1100\t72-Hour Soak & Energization\tTK_NotStart\tTT_FinMile\t0\t0\t0\t2026-07-23 08:00\t2026-07-23 08:00\tY",
          "%T\tTASKPRED",
          "%F\ttask_pred_id\ttask_id\tpred_task_id\tproj_id\tpred_type\tlag_hr_cnt",
          "%R\t501\t1002\t1001\t4102\tPR_FS\t0",
          "%R\t502\t1003\t1002\t4102\tPR_FS\t0",
          "%R\t503\t1004\t1003\t4102\tPR_FS\t0",
          "%R\t504\t1005\t1003\t4102\tPR_FS\t0",
          "%R\t505\t1007\t1004\t4102\tPR_FS\t0",
          "%R\t506\t1007\t1006\t4102\tPR_FS\t0",
          "%R\t507\t1008\t1007\t4102\tPR_FS\t0",
          "%R\t508\t1009\t1008\t4102\tPR_FS\t0",
          "%R\t509\t1010\t1009\t4102\tPR_FS\t0",
          "%T\tRSRC",
          "%F\trsrc_id\trsrc_short_name\trsrc_name\trsrc_type",
          "%R\t301\tCIV-CREW\tSubstation Civil & Concrete Crew\tRT_Labor",
          "%R\t302\tHV-TEST\tHigh-Voltage Protection Engineers\tRT_Labor",
          "%R\t303\tCRANE-300T\t300-Ton Hydraulic Crane\tRT_Equip",
          "%E"
        ].join("\n");
      }
    },
    mpp: {
      id: "mpp",
      label: ".mpp",
      title: "MS Project Schedule",
      filename: "substation_upgrade_mpp14.mpp",
      isBinary: true,
      getData: function () {
        var taskLines = [
          "1.1 Engineering & Outage Permit [T-101] 5d [Critical]",
          "1.2 Ground Grid Excavation [T-102] 10d pred: T-101 FS",
          "1.3 Concrete Containment Pour [T-103] 8d pred: T-102 FS",
          "1.4 Autotransformer Rigging [T-104] 6d pred: T-103 FS",
          "1.5 Relay Commissioning [T-105] 12d pred: T-104 FS",
          "1.6 Energization Sign-off [T-106] 0d pred: T-105 FS"
        ].join("\0\0");
        var consLines = [
          "T-102 <- T-101 (FS 0h)",
          "T-103 <- T-102 (FS 0h)",
          "T-104 <- T-103 (FS 0h)",
          "T-105 <- T-104 (FS +8h)",
          "T-106 <- T-105 (FS 0h)"
        ].join("\0\0");
        return buildOle2([
          { name: "Props14", data: encodeUtf16LeBytes("MPP14 Project Properties: Substation Phase II") },
          { name: "TBkndTask", data: encodeUtf16LeBytes(taskLines) },
          { name: "TBkndCons", data: encodeUtf16LeBytes(consLines) }
        ]);
      }
    },
    vsdx: {
      id: "vsdx",
      label: ".vsdx",
      title: "Visio Architecture",
      filename: "vpc_rag_topology.vsdx",
      isBinary: true,
      getData: function () {
        var pagesXml = '<?xml version="1.0" encoding="UTF-8"?><Pages xmlns="http://schemas.microsoft.com/office/visio/2012/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><Page ID="0" Name="Airgap RAG Topology"><Rel r:id="rId1"/></Page></Pages>';
        var relsXml = '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.microsoft.com/visio/2010/relationships/page" Target="page1.xml"/></Relationships>';
        var page1Xml = [
          '<?xml version="1.0" encoding="UTF-8"?>',
          '<PageContents xmlns="http://schemas.microsoft.com/office/visio/2012/main"><Shapes>',
          '<Shape ID="1" NameU="Ingress Gateway"><Cell N="PinX" V="1.5"/><Cell N="PinY" V="6.0"/><Text>Internal Document Drop</Text></Shape>',
          '<Shape ID="2" NameU="Router"><Cell N="PinX" V="4.0"/><Cell N="PinY" V="6.0"/><Text>Airgap API :8080</Text></Shape>',
          '<Shape ID="3" NameU="Process"><Cell N="PinX" V="4.0"/><Cell N="PinY" V="4.0"/><Text>OLE2 &amp; OPC Binary Parser</Text></Shape>',
          '<Shape ID="4" NameU="Process"><Cell N="PinX" V="6.5"/><Cell N="PinY" V="4.0"/><Text>PII / HIPAA Redactor</Text></Shape>',
          '<Shape ID="5" NameU="Store"><Cell N="PinX" V="6.5"/><Cell N="PinY" V="2.0"/><Text>Table-Aware RAG Chunker</Text></Shape>',
          '<Shape ID="6" NameU="Store"><Cell N="PinX" V="4.0"/><Cell N="PinY" V="2.0"/><Text>Private Vector DB</Text></Shape>',
          '<Shape ID="10" NameU="Dynamic connector"><Cell N="ObjType" V="2"/><Text>TLS 1.3</Text></Shape>',
          '<Shape ID="11" NameU="Dynamic connector"><Cell N="ObjType" V="2"/><Text>RAM Bytes</Text></Shape>',
          '<Shape ID="12" NameU="Dynamic connector"><Cell N="ObjType" V="2"/><Text>Markdown</Text></Shape>',
          '<Shape ID="13" NameU="Dynamic connector"><Cell N="ObjType" V="2"/><Text>Redacted</Text></Shape>',
          '<Shape ID="14" NameU="Dynamic connector"><Cell N="ObjType" V="2"/><Text>JSON Chunks</Text></Shape>',
          '</Shapes><Connects>',
          '<Connect FromSheet="10" FromCell="BeginX" ToSheet="1"/><Connect FromSheet="10" FromCell="EndX" ToSheet="2"/>',
          '<Connect FromSheet="11" FromCell="BeginX" ToSheet="2"/><Connect FromSheet="11" FromCell="EndX" ToSheet="3"/>',
          '<Connect FromSheet="12" FromCell="BeginX" ToSheet="3"/><Connect FromSheet="12" FromCell="EndX" ToSheet="4"/>',
          '<Connect FromSheet="13" FromCell="BeginX" ToSheet="4"/><Connect FromSheet="13" FromCell="EndX" ToSheet="5"/>',
          '<Connect FromSheet="14" FromCell="BeginX" ToSheet="5"/><Connect FromSheet="14" FromCell="EndX" ToSheet="6"/>',
          '</Connects></PageContents>'
        ].join("");
        return buildZip({
          "visio/pages/pages.xml": pagesXml,
          "visio/pages/_rels/pages.xml.rels": relsXml,
          "visio/pages/page1.xml": page1Xml
        });
      }
    },
    ods: {
      id: "ods",
      label: ".ods",
      title: "OpenDocument Calc",
      filename: "quarterly_treasury_ledger.ods",
      isBinary: true,
      getData: function () {
        var contentXml = [
          '<?xml version="1.0" encoding="UTF-8"?>',
          '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">',
          '<office:body><office:spreadsheet>',
          '<table:table table:name="Q4_Opex">',
          '<table:table-row><table:table-cell><text:p>Cost_Center</text:p></table:table-cell><table:table-cell><text:p>Department</text:p></table:table-cell><table:table-cell><text:p>Owner_Email</text:p></table:table-cell><table:table-cell><text:p>Budget_USD</text:p></table:table-cell><table:table-cell><text:p>Variance</text:p></table:table-cell></table:table-row>',
          '<table:table-row><table:table-cell><text:p>CC-104</text:p></table:table-cell><table:table-cell><text:p>Grid Engineering</text:p></table:table-cell><table:table-cell><text:p>ops.lead@meridian-grid.example</text:p></table:table-cell><table:table-cell><text:p>$482,000.00</text:p></table:table-cell><table:table-cell><text:p>-2.1%</text:p></table:table-cell></table:table-row>',
          '<table:table-row><table:table-cell><text:p>CC-209</text:p></table:table-cell><table:table-cell><text:p>Compliance &amp; Audit</text:p></table:table-cell><table:table-cell><text:p>audit@meridian-grid.example</text:p></table:table-cell><table:table-cell><text:p>$215,500.00</text:p></table:table-cell><table:table-cell><text:p>0.0%</text:p></table:table-cell></table:table-row>',
          '<table:table-row><table:table-cell><text:p>CC-318</text:p></table:table-cell><table:table-cell><text:p>Airgap Infrastructure</text:p></table:table-cell><table:table-cell><text:p>secops@meridian-grid.example</text:p></table:table-cell><table:table-cell><text:p>$125,000.00</text:p></table:table-cell><table:table-cell><text:p>-4.8%</text:p></table:table-cell></table:table-row>',
          '</table:table>',
          '<table:table table:name="Vendor_Controls">',
          '<table:table-row><table:table-cell><text:p>Vendor</text:p></table:table-cell><table:table-cell><text:p>EIN</text:p></table:table-cell><table:table-cell><text:p>Status</text:p></table:table-cell></table:table-row>',
          '<table:table-row><table:table-cell><text:p>Northstar Survey LLC</text:p></table:table-cell><table:table-cell><text:p>99-0014821</text:p></table:table-cell><table:table-cell><text:p>Approved</text:p></table:table-cell></table:table-row>',
          '<table:table-row><table:table-cell><text:p>Harborview Supply</text:p></table:table-cell><table:table-cell><text:p>99-0035904</text:p></table:table-cell><table:table-cell><text:p>Approved</text:p></table:table-cell></table:table-row>',
          '</table:table>',
          '</office:spreadsheet></office:body></office:document-content>'
        ].join("");
        return buildZip({
          "mimetype": "application/vnd.oasis.opendocument.spreadsheet",
          "content.xml": contentXml
        });
      }
    },
    rtf: {
      id: "rtf",
      label: ".rtf",
      title: "RTF Legal Brief",
      filename: "regulatory_filing_brief.rtf",
      isBinary: false,
      getData: function () {
        return [
          "{\\rtf1\\ansi\\deff0",
          "{\\fonttbl{\\f0 Times New Roman;}}",
          "\\fs36\\b MOTION FOR PROTECTIVE ORDER\\b0\\fs24\\par",
          "Pursuant to 45 C.F.R. \\'a7 164.512(e) and Fed. R. Civ. P. 26(c), Respondent submits this motion regarding patient record MRN-482910 (DOB: 1984-05-12, SSN 900-01-8842).\\par",
          "\\fs28\\b I. Statutory Authority \\'a7 164.512\\b0\\fs24\\par",
          "Counsel of record (claire.sterling@northbridge-legal.example, phone 617-555-0148) certifies that zero unredacted exhibits were transmitted outside enclave host 10.24.18.42.\\par",
          "\\trowd Exhibit\\cell Document_Type\\cell Bates_Range\\cell Redaction_Profile\\row",
          "\\trowd Exhibit A\\cell Patient Intake Summary\\cell MED-000101 to MED-000118\\cell HIPAA\\row",
          "\\trowd Exhibit B\\cell Substation Schedule (.xer)\\cell ENG-000204 to ENG-000240\\cell Off\\row",
          "\\trowd Exhibit C\\cell Vendor 1099 Batch (FIRE)\\cell TAX-000310 to TAX-000339\\cell 1099 TIN\\row",
          "\\par}"
        ].join("\n");
      }
    },
    fire: {
      id: "fire",
      label: "1099",
      title: "IRS FIRE Pub 1220",
      filename: "irs_fire_1099_nec_2025.txt",
      isBinary: false,
      getData: function () {
        var payees = [
          { tinType: "1", tin: "990014821", acct: "VEND-1042", ctrl: "NORT", name: "NORTHSTAR CIVIL SURVEY LLC", addr: "410 CONGRESS ST STE 400", city: "BOSTON", state: "MA", zip: "02108", box1: 4850000, box4: 0 },
          { tinType: "1", tin: "990027319", acct: "VEND-1088", ctrl: "CASC", name: "CASCADIA MILLWORK SYSTEMS INC", addr: "1120 NW FLANDERS ST", city: "PORTLAND", state: "OR", zip: "97209", box1: 3125000, box4: 0 },
          { tinType: "2", tin: "900018842", acct: "CONT-2019", ctrl: "VANC", name: "ELENA VANCE CONSULTING", addr: "84 FEDERAL ST", city: "HOBOKEN", state: "NJ", zip: "07030", box1: 1940050, box4: 465612 },
          { tinType: "1", tin: "990035904", acct: "VEND-1155", ctrl: "HARB", name: "HARBORVIEW ELECTRICAL SUPPLY", addr: "225 WATER ST", city: "NEWARK", state: "NJ", zip: "07102", box1: 6280000, box4: 0 },
          { tinType: "2", tin: "900024517", acct: "CONT-2084", ctrl: "CHEN", name: "MARCUS CHEN STRUCTURAL PE", addr: "19 STATE ST", city: "HARTFORD", state: "CT", zip: "06103", box1: 1485000, box4: 0 }
        ];
        var t1 = payees.reduce(function (a, p) { return a + p.box1; }, 0);
        var t4 = payees.reduce(function (a, p) { return a + p.box4; }, 0);
        var recT = makeFixedRecord(750, [[1,1,"T"],[2,4,"2025"],[7,9,"990090001"],[16,5,"9Z401"],[30,40,"MERIDIAN INDUSTRIAL HOLDINGS INC"],[160,40,"BOSTON"],[200,2,"MA"],[202,9,"02116"],[296,8,String(payees.length),"0",true],[304,40,"AP COMPLIANCE (ap@meridian.example)"],[344,15,"6175550199"],[500,8,"00000001"]]);
        var recA = makeFixedRecord(750, [[1,1,"A"],[2,4,"2025"],[12,9,"990090001"],[21,4,"MERI"],[26,2,"NE"],[53,40,"MERIDIAN INDUSTRIAL HOLDINGS INC"],[175,40,"BOSTON"],[215,2,"MA"],[217,9,"02116"],[500,8,"00000002"]]);
        var recBs = payees.map(function (p, idx) {
          return makeFixedRecord(750, [[1,1,"B"],[2,4,"2025"],[7,4,p.ctrl],[11,1,p.tinType],[12,9,p.tin],[21,20,p.acct],[55,12,String(p.box1),"0",true],[91,12,String(p.box4),"0",true],[248,40,p.name],[368,40,p.addr],[448,40,p.city],[488,2,p.state],[490,9,p.zip],[500,8,String(idx + 3),"0",true]]);
        });
        var recC = makeFixedRecord(750, [[1,1,"C"],[2,8,String(payees.length),"0",true],[16,18,String(t1),"0",true],[70,18,String(t4),"0",true],[500,8,String(payees.length + 3),"0",true]]);
        var recF = makeFixedRecord(750, [[1,1,"F"],[2,8,"00000001"],[50,8,String(payees.length),"0",true],[500,8,String(payees.length + 4),"0",true]]);
        return [recT, recA].concat(recBs, [recC, recF]).join("\n");
      }
    },
    eml: {
      id: "eml",
      label: ".eml",
      title: "eDiscovery Email",
      filename: "ediscovery_privilege_thread.eml",
      isBinary: false,
      getData: function () {
        return [
          'From: "Claire Sterling, Esq." <claire.sterling@northbridge-legal.example>',
          'To: "David Kowalski" <dkowalski@meridian-infra.example>',
          'Cc: "Litigation Support" <litsupport@northbridge-legal.example>',
          'Date: Tue, 17 Mar 2026 14:22:08 -0500',
          'Subject: Re: [MATTER-2026-0418] Substation Delay Claim & HIPAA Subpoena',
          'Message-ID: <20260317192208.8412@northbridge-legal.example>',
          'MIME-Version: 1.0',
          'Content-Type: multipart/mixed; boundary="----=_VD_Boundary_418"',
          '',
          '------=_VD_Boundary_418',
          'Content-Type: text/plain; charset="utf-8"',
          '',
          'David,',
          '',
          'Please preserve the Primavera .xer baseline and confirm redaction on Claimant SSN 900-01-8842 (MRN-482910, DOB: 1984-05-12) before production.',
          'Call my direct line (617) 555-0148 if outside counsel requests the SHA-256 attachment manifest.',
          '',
          '-- Claire Sterling',
          '------=_VD_Boundary_418',
          'Content-Type: text/csv; name="bates_manifest.csv"',
          'Content-Disposition: attachment; filename="bates_manifest.csv"',
          'Content-Transfer-Encoding: base64',
          '',
          btoa("bates_id,custodian,status\nNB-000101,dkowalski,responsive\nNB-000102,csterling,privileged\n"),
          '------=_VD_Boundary_418--'
        ].join("\r\n");
      }
    },
    msg: {
      id: "msg",
      label: ".msg",
      title: "Outlook MAPI (.msg)",
      filename: "custody_notice.msg",
      isBinary: true,
      getData: function () {
        var attPayload = encodeUtf8("Custody Chain Verification Record\nDocument ID: PROD-2026-09\n");
        return buildOle2([
          { name: "__substg1.0_0037001F", data: encodeUtf16LeBytes("Litigation Hold Notice: Substation Archive") },
          { name: "__substg1.0_0C1A001F", data: encodeUtf16LeBytes("Records Governance") },
          { name: "__substg1.0_0C1F001F", data: encodeUtf16LeBytes("governance@meridian-infra.example") },
          { name: "__substg1.0_0E04001F", data: encodeUtf16LeBytes("legal-hold@northbridge-legal.example") },
          { name: "__substg1.0_1035001F", data: encodeUtf16LeBytes("<msg-20260402-991@meridian-infra.example>") },
          { name: "__substg1.0_1000001F", data: encodeUtf16LeBytes("All Outlook .msg and .pst evidence must remain inside the airgapped enclave. Contact governance at (617) 555-0182.") },
          { name: "__attach_version1.0_#00000000/__substg1.0_3707001F", data: encodeUtf16LeBytes("custody_seal.txt") },
          { name: "__attach_version1.0_#00000000/__substg1.0_370E001F", data: encodeUtf16LeBytes("text/plain") },
          { name: "__attach_version1.0_#00000000/__substg1.0_37010102", data: attPayload }
        ]);
      }
    },
    pub: {
      id: "pub",
      label: ".pub",
      title: "MS Publisher (.pub)",
      filename: "q4_municipal_bulletin.pub",
      isBinary: true,
      getData: function () {
        var story = [
          "Municipal Facilities Maintenance Bulletin — Q4 2026",
          "Publisher End-of-Life Migration Notice: Microsoft Publisher reaches EOL in October 2026. All regional safety handbooks are archived via VergeDocs Publisher Rescue.",
          "Facilities Helpdesk: facilities@civic-ops.example | Dispatch: (503) 555-0133"
        ].join("\0\0");
        return buildOle2([
          { name: "Quill", data: encodeUtf16LeBytes(story) },
          { name: "Contents", data: encodeUtf16LeBytes("Page 1 Story Frame: Preventive HVAC & Electrical Inspection Schedule") },
          { name: "EscherStm", data: encodeUtf8("ESCHER_LAYOUT_FRAME_V1") }
        ]);
      }
    },
    wpd: {
      id: "wpd",
      label: ".wpd",
      title: "WordPerfect (.wpd)",
      filename: "appellate_pleading_wp6.wpd",
      isBinary: true,
      getData: function () {
        var hdr = new Uint8Array(32);
        hdr[0] = 0xFF; hdr[1] = 0x57; hdr[2] = 0x50; hdr[3] = 0x43;
        writeU32(hdr, 4, 32);
        hdr[8] = 1; hdr[9] = 10; hdr[10] = 2; hdr[11] = 1;
        var bodyStr = "IN THE SUPERIOR COURT — APPELLATE DIVISION\nCase No. 2026-CV-0418: Plaintiff records (SSN 900-01-8842, counsel@northbridge-legal.example) were extracted offline from WordPerfect legacy archives.\n";
        var bodyBytes = encodeUtf8(bodyStr);
        // Append WP6 extended em-dash packet (0xC0, 34, 4, 0xC0)
        var extPkt = new Uint8Array([0xC0, 34, 4, 0xC0]);
        var tailBytes = encodeUtf8(" Verified zero-upload binary extraction.");
        var out = new Uint8Array(hdr.length + bodyBytes.length + extPkt.length + tailBytes.length);
        out.set(hdr, 0);
        out.set(bodyBytes, hdr.length);
        out.set(extPkt, hdr.length + bodyBytes.length);
        out.set(tailBytes, hdr.length + bodyBytes.length + extPkt.length);
        return out;
      }
    },
    mdb: {
      id: "mdb",
      label: ".mdb",
      title: "MS Access Jet 4",
      filename: "plant_assets_jet4.mdb",
      isBinary: true,
      getData: function () {
        var pageSize = 4096;
        var out = new Uint8Array(pageSize * 3);
        // Page 0: Jet 4 header
        out.set(encodeUtf8("\x00\x01\x00\x00Standard Jet DB\x00"), 0);
        out[20] = 0x01; // Jet 4
        // Page 1: TDEF page
        var p1 = pageSize;
        out[p1] = 0x02;
        writeU32(out, p1 + 16, 2); // 2 declared rows
        writeU16(out, p1 + 45, 4); // 4 declared cols
        out.set(encodeUtf16LeBytes(["Substation_Assets", "Asset_Tag", "Voltage_kV", "Inspector_Email", "Install_Year"].join("\0\0")), p1 + 64);
        // Page 2: Data page
        var p2 = pageSize * 2;
        out[p2] = 0x01;
        out.set(encodeUtf16LeBytes(["XFMR-230-A1", "230kV", "inspector1@meridian-grid.example", "2019", "SWGR-115-B4", "115kV", "inspector2@meridian-grid.example", "2022"].join("\0\0")), p2 + 32);
        return out;
      }
    },
    xps: {
      id: "xps",
      label: ".xps",
      title: "MS-XPS Print",
      filename: "compliance_certificate.xps",
      isBinary: true,
      getData: function () {
        var fpage1 = [
          '<?xml version="1.0" encoding="UTF-8"?>',
          '<FixedPage Width="816" Height="1056" xmlns="http://schemas.microsoft.com/xps/2005/06">',
          '<Glyphs OriginX="72" OriginY="96" UnicodeString="VERGEDOCS AIRGAP COMPLIANCE CERTIFICATE"/>',
          '<Glyphs OriginX="72" OriginY="132" UnicodeString="Enclave Host: 10.24.18.42 · Egress Policy: DENY ALL"/>',
          '<Glyphs OriginX="72" OriginY="160" UnicodeString="Auditor Contact: compliance@meridian-grid.example"/>',
          '<Glyphs OriginX="72" OriginY="188" UnicodeString="Verification Status: 100% Zero-Egress Confirmed"/>',
          '</FixedPage>'
        ].join("");
        return buildZip({
          "Documents/1/Pages/1.fpage": fpage1
        });
      }
    }
  };

  /* -------------------------------------------------------------------------
   * 8. Unified Parser Dispatcher (Zero Network)
   * ------------------------------------------------------------------------- */
  function detectExtension(filename) {
    var m = /\.([^.]+)$/.exec(String(filename || "").toLowerCase());
    return m ? m[1] : "";
  }

  function parseBytes(bytes, filename, forcedExt) {
    var t0 = performance.now();
    var ext = forcedExt || detectExtension(filename);
    var promise;

    if (ext === "vsdx") {
      promise = parseVSDX(bytes, filename);
    } else if (ext === "ods") {
      promise = parseODS(bytes, filename);
    } else if (ext === "xps" || ext === "oxps") {
      promise = parseXPS(bytes, filename);
    } else if (ext === "mpp" || ext === "mpt") {
      promise = Promise.resolve().then(function () { return parseMPP(bytes, filename); });
    } else if (ext === "pub") {
      promise = Promise.resolve().then(function () { return parsePUB(bytes, filename); });
    } else if (ext === "msg") {
      promise = Promise.resolve().then(function () { return parseMSG(bytes, filename); });
    } else if (ext === "wpd") {
      promise = Promise.resolve().then(function () { return parseWPD(bytes, filename); });
    } else if (ext === "mdb" || ext === "accdb") {
      promise = Promise.resolve().then(function () { return parseMDB(bytes, filename); });
    } else {
      // Text or auto-detect magic bytes if user dropped a binary file with ambiguous ext
      if (isOle2(bytes)) {
        promise = Promise.resolve().then(function () { return parseMPP(bytes, filename); });
      } else if (bytes.length >= 4 && bytes[0] === 0x50 && bytes[1] === 0x4B && bytes[2] === 0x03 && bytes[3] === 0x04) {
        promise = readZip(bytes).then(function (z) {
          if (z.files["content.xml"]) return parseODS(bytes, filename);
          if (z.names.some(function (n) { return /\.fpage$/i.test(n); })) return parseXPS(bytes, filename);
          return parseVSDX(bytes, filename);
        });
      } else if (bytes.length >= 4 && bytes[0] === 0xFF && bytes[1] === 0x57 && bytes[2] === 0x50 && bytes[3] === 0x43) {
        promise = Promise.resolve().then(function () { return parseWPD(bytes, filename); });
      } else {
        var text = decodeUtf8(bytes);
        var head = text.slice(0, 2000);
        if (ext === "xer" || /^ERMHDR\t/.test(head) || /\n%T\t/.test(head)) {
          promise = Promise.resolve(parseXER(text, filename));
        } else if (ext === "rtf" || head.trim().indexOf("{\\rtf") === 0) {
          promise = Promise.resolve(parseRTF(text, filename));
        } else if (ext === "fire" || ext === "1099" || (/^[TABCF]20\d{2}/.test(head) && head.split(/\r?\n/)[0].length >= 740)) {
          promise = Promise.resolve(parseFIRE(text, filename));
        } else if (ext === "eml" || (/^(?:Return-Path|Delivered-To|From|MIME-Version|Message-ID):/im.test(head) && /^Subject:/im.test(head))) {
          promise = Promise.resolve(parseEML(text, filename));
        } else {
          promise = Promise.resolve(parseDelimited(text, filename));
        }
      }
    }

    return promise.then(function (res) {
      res.parseMs = performance.now() - t0;
      res.byteLength = bytes.length;
      if (res.json && typeof res.json === "object") {
        res.json.parse_ms = Number(res.parseMs.toFixed(2));
        res.json.size_bytes = bytes.length;
      }
      return res;
    });
  }

  function applyRedactionAndChunking(baseResult, redactProfile, maxTokens, overlapTokens) {
    var redactor = createRedactor(redactProfile);
    var md = redactor.redactString(baseResult.markdown);
    var tables = redactor.redactValue(baseResult.tables);
    var ganttTasks = redactor.redactValue(baseResult.ganttTasks);
    var graph = redactor.redactValue(baseResult.graph);
    var mermaid = redactor.redactString(baseResult.mermaid);
    // Off returns the original object. Attach derived fields only to this view.
    var jsonOut = Object.assign({}, redactor.redactValue(baseResult.json));
    var metadata = redactor.redactValue(baseResult.metadata);
    var rawPreview = redactor.redactString(baseResult.rawPreview);
    var chunks = buildChunks(md, maxTokens, overlapTokens);
    // Count replacements across all representations, including repeated values.
    // Chunks reuse the masked Markdown and do not add hits for overlapping text.
    var audit = redactor.getAudit();
    jsonOut.redaction = audit;
    jsonOut.chunks = chunks;
    return {
      format: baseResult.format,
      formatLabel: baseResult.formatLabel,
      filename: baseResult.filename,
      parseMs: baseResult.parseMs,
      byteLength: baseResult.byteLength,
      metadata: metadata,
      tables: tables,
      markdown: md,
      chunks: chunks,
      ganttTasks: ganttTasks,
      graph: graph,
      mermaid: mermaid,
      json: jsonOut,
      redaction: audit,
      rawPreview: rawPreview
    };
  }

  // Expose reusable engine globally for format-widget.js & wave1-tools.js
  window.VergeDocsEngine = {
    SAMPLES: SAMPLES,
    parseBytes: parseBytes,
    applyRedactionAndChunking: applyRedactionAndChunking,
    buildCsvFromRows: buildCsvFromRows,
    escapeHtml: escapeHtml,
    formatBytes: formatBytes,
    encodeUtf8: encodeUtf8,
    encodeUtf16LeBytes: encodeUtf16LeBytes,
    isOle2: isOle2,
    parseOle2: parseOle2,
    buildOle2: buildOle2
  };

  /* -------------------------------------------------------------------------
   * 9. Interactive Playground UI Controller
   * ------------------------------------------------------------------------- */
  var root = document.querySelector("[data-playground-root]");
  if (!root) return;

  var sampleBtns = root.querySelectorAll("[data-sample-id]");
  var dropzone = root.querySelector("[data-dropzone]");
  var fileInput = root.querySelector("[data-file-input]");
  var outTabs = root.querySelectorAll("[data-out-tab]");
  var outPanels = root.querySelectorAll("[data-out-panel]");
  var redactBtns = root.querySelectorAll("[data-redact-profile]");
  var redactBadge = root.querySelector("[data-redact-badge]");

  var mdMount = root.querySelector("[data-md-mount]");
  var chunksCardsMount = root.querySelector("[data-chunks-cards]");
  var chunksJsonMount = root.querySelector("[data-chunks-json]");
  var chunkCountBadge = root.querySelector("[data-chunk-count]");
  var chunkTokensBadge = root.querySelector("[data-chunk-tokens]");
  var maxTokensInput = root.querySelector("[data-max-tokens]");
  var maxTokensVal = root.querySelector("[data-max-tokens-val]");
  var overlapInput = root.querySelector("[data-overlap-tokens]");
  var overlapVal = root.querySelector("[data-overlap-val]");

  var tablesMount = root.querySelector("[data-tables-mount]");
  var ganttMount = root.querySelector("[data-gantt-mount]");
  var flowSvgMount = root.querySelector("[data-flow-svg]");
  var flowInspector = root.querySelector("[data-flow-inspector]");
  var mermaidMount = root.querySelector("[data-mermaid-mount]");
  var rawMount = root.querySelector("[data-raw-mount]");

  var fileBadge = root.querySelector("[data-active-file]");
  var formatBadge = root.querySelector("[data-active-format]");
  var timingBadge = root.querySelector("[data-parse-timing]");
  var copyBtn = root.querySelector("[data-pg-copy]");
  var dlMdBtn = root.querySelector("[data-pg-dl='md']");
  var dlJsonBtn = root.querySelector("[data-pg-dl='json']");
  var dlCsvBtn = root.querySelector("[data-pg-dl='csv']");
  var statusLive = root.querySelector("[data-pg-status]");

  var state = {
    activeTab: "markdown",
    redactProfile: "off",
    maxTokens: 512,
    overlapTokens: 64,
    rawResult: null,
    viewResult: null
  };

  function setOutputTab(tabId) {
    state.activeTab = tabId;
    outTabs.forEach(function (btn) {
      var on = btn.getAttribute("data-out-tab") === tabId;
      btn.classList.toggle("is-active", on);
      btn.setAttribute("aria-selected", on ? "true" : "false");
      btn.tabIndex = on ? 0 : -1;
    });
    outPanels.forEach(function (panel) {
      var on = panel.getAttribute("data-out-panel") === tabId;
      panel.classList.toggle("is-active", on);
      panel.hidden = !on;
    });
  }

  function renderTablesView(res) {
    if (!tablesMount) return;
    var kpis = [
      '<div class="vd-pg-kpis">' +
        '<div class="vd-pg-kpi vd-pg-kpi--accent"><span class="vd-pg-kpi-label">Detected Format</span><strong class="vd-pg-kpi-val">' + escapeHtml(res.formatLabel) + "</strong></div>" +
        '<div class="vd-pg-kpi"><span class="vd-pg-kpi-label">Tables Extracted</span><strong class="vd-pg-kpi-val">' + res.tables.length + "</strong></div>" +
        '<div class="vd-pg-kpi"><span class="vd-pg-kpi-label">RAG Chunks</span><strong class="vd-pg-kpi-val">' + res.chunks.length + "</strong></div>" +
        '<div class="vd-pg-kpi"><span class="vd-pg-kpi-label">Redactions</span><strong class="vd-pg-kpi-val">' + res.redaction.total_redactions + "</strong></div>" +
      "</div>"
    ];
    if (!res.tables.length) {
      tablesMount.innerHTML = kpis.join("") + '<div class="vd-pg-notice"><p>No tabular rows found in this file. Inspect Markdown or RAG Chunks JSON.</p></div>';
      return;
    }
    var blocks = res.tables.map(function (tbl) {
      var rowsHtml = tbl.rows.slice(0, 150).map(function (r) {
        return "<tr>" + tbl.columns.map(function (_, idx) {
          return "<td>" + escapeHtml(r[idx] !== undefined ? r[idx] : "") + "</td>";
        }).join("") + "</tr>";
      }).join("");
      return (
        '<div class="vd-pg-subblock">' +
          '<div class="vd-pg-table-head"><div>' +
            '<h3 class="vd-pg-table-title">' + escapeHtml(tbl.name) + "</h3>" +
            '<span class="vd-pg-table-sub">' + tbl.rows.length + " rows · " + tbl.columns.length + " columns</span>" +
          "</div></div>" +
          '<div class="vd-table-wrap" tabindex="0"><table class="vd-table vd-pg-table"><thead><tr>' +
            tbl.columns.map(function (c) { return "<th>" + escapeHtml(c) + "</th>"; }).join("") +
          "</tr></thead><tbody>" + rowsHtml + "</tbody></table></div>" +
        "</div>"
      );
    });
    tablesMount.innerHTML = kpis.join("") + blocks.join("");
  }

  function renderChunksView(res) {
    if (chunkCountBadge) chunkCountBadge.textContent = res.chunks.length + " chunks";
    var totalToks = res.chunks.reduce(function (a, c) { return a + c.token_count; }, 0);
    if (chunkTokensBadge) chunkTokensBadge.textContent = totalToks + " total tokens";

    if (chunksCardsMount) {
      chunksCardsMount.innerHTML = res.chunks.map(function (ch) {
        return (
          '<article class="vd-chunk-card">' +
            '<div class="vd-chunk-card-head">' +
              "<span>Chunk #" + ch.chunk_index + " · " + escapeHtml(ch.section) + "</span>" +
              "<span>" + ch.token_count + " tok" + (ch.metadata.table_continuation ? " · table cont." : ch.metadata.has_table ? " · table" : "") + "</span>" +
            "</div>" +
            '<pre class="vd-chunk-card-body">' + escapeHtml(ch.text) + "</pre>" +
          "</article>"
        );
      }).join("");
    }
    if (chunksJsonMount) {
      chunksJsonMount.textContent = JSON.stringify({
        filename: res.filename,
        format: res.format,
        chunk_config: { max_tokens: state.maxTokens, overlap_tokens: state.overlapTokens },
        redaction: res.redaction,
        chunks: res.chunks
      }, null, 2);
    }
  }

  function renderGanttView(res) {
    if (!ganttMount) return;
    if (!res.ganttTasks || !res.ganttTasks.length) {
      ganttMount.innerHTML =
        '<div class="vd-pg-notice">' +
          "<h3>Schedule / Gantt Timeline</h3>" +
          "<p>Load a Primavera P6 (<code>.xer</code>) or Microsoft Project (<code>.mpp</code>) file to visualize WBS tasks, durations, milestones, and critical path bars.</p>" +
          '<div class="vd-btn-row" style="margin-top:12px;">' +
            '<button type="button" class="vd-btn vd-btn--pine vd-btn--sm" data-quick-sample="xer">Load .xer Sample</button>' +
            '<button type="button" class="vd-btn vd-btn--outline vd-btn--sm" data-quick-sample="mpp">Load .mpp Sample</button>' +
          "</div>" +
        "</div>";
      ganttMount.querySelectorAll("[data-quick-sample]").forEach(function (b) {
        b.addEventListener("click", function () { loadSample(b.getAttribute("data-quick-sample")); });
      });
      return;
    }

    var tasks = res.ganttTasks;
    var totalHours = tasks.reduce(function (sum, t) { return sum + (t.durationHours || 8); }, 0) || 100;
    var cursor = 0;

    var rowsHtml = tasks.map(function (t) {
      var dur = t.durationHours || 0;
      var leftPct = Math.min(92, (cursor / totalHours) * 100);
      var widthPct = t.milestone ? 2 : Math.max(4, (dur / totalHours) * 100);
      if (leftPct + widthPct > 100) leftPct = Math.max(0, 100 - widthPct);
      cursor += Math.max(dur * 0.65, 4);
      return (
        '<div class="vd-gantt-row">' +
          '<div><span class="vd-gantt-task-title">' + escapeHtml(t.id + " · " + t.name) + '</span><span class="vd-gantt-task-meta">' + escapeHtml(t.wbs || "Schedule") + (t.critical ? " · CRITICAL" : "") + "</span></div>" +
          '<div class="vd-gantt-track"><div class="vd-gantt-bar' + (t.critical ? " is-critical" : "") + (t.milestone ? " is-milestone" : "") + '" style="left:' + leftPct.toFixed(1) + "%;width:" + widthPct.toFixed(1) + '%"></div></div>' +
          '<div class="vd-gantt-dur">' + escapeHtml(t.durationLabel) + "</div>" +
        "</div>"
      );
    }).join("");

    ganttMount.innerHTML =
      '<div class="vd-gantt-legend">' +
        '<span><span class="vd-gantt-swatch" style="background:var(--vd-emerald);"></span>Critical / Driving Path</span>' +
        '<span><span class="vd-gantt-swatch" style="background:var(--vd-steel);"></span>Non-Critical Activity</span>' +
        '<span><span class="vd-gantt-swatch" style="background:var(--vd-emerald);transform:rotate(45deg);"></span>Milestone (0h)</span>' +
      "</div>" +
      '<div class="vd-gantt-list">' +
        '<div class="vd-gantt-row"><span>Activity &amp; WBS</span><span>Relative Timeline</span><span style="text-align:right">Duration</span></div>' +
        rowsHtml +
      "</div>";
  }

  function renderFlowchartView(res) {
    if (!flowSvgMount || !mermaidMount) return;
    if (!res.graph || !res.graph.pages || !res.graph.pages.length || !res.graph.pages[0].nodes.length) {
      flowSvgMount.innerHTML = '<div style="padding:28px;color:var(--vd-silver);font-size:0.9rem;">Load a Microsoft Visio (<code>.vsdx</code>) diagram or schedule (<code>.xer</code>) to render an interactive vector topology and Mermaid <code>flowchart TD</code> graph.</div>';
      mermaidMount.textContent = "%% Load a .vsdx or .xer file to generate Mermaid flowchart TD code";
      if (flowInspector) flowInspector.textContent = "Select a node in the flowchart to inspect connections.";
      return;
    }

    var page = res.graph.pages[0];
    var nodes = page.nodes;
    var edges = page.edges;
    var cols = Math.min(3, Math.max(2, Math.ceil(Math.sqrt(nodes.length))));
    var nodeW = 204;
    var nodeH = 54;
    var gapX = 56;
    var gapY = 58;
    var pad = 32;

    var posMap = {};
    nodes.forEach(function (nd, idx) {
      var col = idx % cols;
      var row = Math.floor(idx / cols);
      var x = pad + col * (nodeW + gapX);
      var y = pad + row * (nodeH + gapY);
      posMap[nd.id] = { x: x, y: y, cx: x + nodeW / 2, cy: y + nodeH / 2, node: nd };
    });

    var svgW = pad * 2 + cols * nodeW + (cols - 1) * gapX;
    var rowsCount = Math.ceil(nodes.length / cols);
    var svgH = Math.max(320, pad * 2 + rowsCount * nodeH + (rowsCount - 1) * gapY);

    var edgeSvg = edges.map(function (ed) {
      var s = posMap[ed.from];
      var d = posMap[ed.to];
      if (!s || !d) return "";
      var mx = (s.cx + d.cx) / 2;
      var my = (s.cy + d.cy) / 2;
      return (
        "<g>" +
          '<path d="M' + s.cx + "," + s.cy + " Q" + mx + "," + (my - 18) + " " + d.cx + "," + d.cy + '" fill="none" stroke="#34D399" stroke-opacity="0.7" stroke-width="1.6" marker-end="url(#vd-arrow)"/>' +
          (ed.label ? '<rect x="' + (mx - 34) + '" y="' + (my - 22) + '" width="68" height="16" rx="4" fill="#081B14" stroke="#2E5A44"/><text x="' + mx + '" y="' + (my - 11) + '" text-anchor="middle" fill="#D4DCE0" font-family="ui-monospace,monospace" font-size="9">' + escapeHtml(ed.label.slice(0, 12)) + "</text>" : "") +
        "</g>"
      );
    }).join("");

    var nodeSvg = nodes.map(function (nd) {
      var p = posMap[nd.id];
      var shortLbl = nd.label.length > 24 ? nd.label.slice(0, 22) + "…" : nd.label;
      var description = shortLbl === nd.label ? "" : ' aria-description="' + escapeHtml(nd.label) + '"';
      return (
        '<g class="vd-flow-node-group" data-flow-node="' + escapeHtml(nd.id) + '" role="button" tabindex="0" aria-pressed="false"' +
          ' aria-label="' + escapeHtml(shortLbl + " " + nd.id) + '"' + description + '>' +
          '<rect class="vd-flow-node-rect" x="' + p.x + '" y="' + p.y + '" width="' + nodeW + '" height="' + nodeH + '" rx="8" fill="#103226" stroke="#8E9CA6" stroke-width="1.2"/>' +
          '<text x="' + p.cx + '" y="' + (p.cy - 4) + '" text-anchor="middle" fill="#F6F8F7" font-family="Inter,sans-serif" font-size="13" font-weight="600">' + escapeHtml(shortLbl) + "</text> " +
          '<text x="' + p.cx + '" y="' + (p.cy + 14) + '" text-anchor="middle" fill="#34D399" font-family="ui-monospace,monospace" font-size="12">' + escapeHtml(nd.id) + "</text>" +
        "</g>"
      );
    }).join("");

    flowSvgMount.innerHTML =
      '<svg width="' + svgW + '" viewBox="0 0 ' + svgW + " " + svgH + '" xmlns="http://www.w3.org/2000/svg" role="group" aria-label="Flowchart nodes">' +
        '<defs><marker id="vd-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 1 L 10 5 L 0 9 z" fill="#34D399"/></marker></defs>' +
        edgeSvg + nodeSvg +
      "</svg>";

    mermaidMount.textContent = res.mermaid;
    if (flowInspector) flowInspector.textContent = "Select a node to inspect its incoming and outgoing connections.";

    var nodeButtons = flowSvgMount.querySelectorAll("[data-flow-node]");
    nodeButtons.forEach(function (g) {
      function inspectNode() {
        nodeButtons.forEach(function (node) {
          node.setAttribute("aria-pressed", node === g ? "true" : "false");
        });
        var nid = g.getAttribute("data-flow-node");
        var info = posMap[nid] && posMap[nid].node;
        if (!info || !flowInspector) return;
        var outEdges = edges.filter(function (e) { return e.from === nid; }).map(function (e) { return e.to + (e.label ? " (" + e.label + ")" : ""); });
        var inEdges = edges.filter(function (e) { return e.to === nid; }).map(function (e) { return e.from + (e.label ? " (" + e.label + ")" : ""); });
        flowInspector.innerHTML =
          "<strong>" + escapeHtml(info.label) + "</strong> (<code>" + escapeHtml(nid) + "</code>)<br>" +
          "Incoming: " + (inEdges.length ? escapeHtml(inEdges.join(", ")) : "None") + " · Outgoing: " + (outEdges.length ? escapeHtml(outEdges.join(", ")) : "None");
      }
      g.addEventListener("focus", function () {
        // A partially visible SVG button can keep focus beyond the scroll edge.
        if (g.matches(":focus-visible")) {
          g.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "instant" });
        }
      });
      g.addEventListener("click", inspectNode);
      g.addEventListener("keydown", function (event) {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          if (!event.repeat) inspectNode();
        }
      });
    });
  }

  function renderAllViews() {
    if (!state.rawResult) return;
    var res = applyRedactionAndChunking(state.rawResult, state.redactProfile, state.maxTokens, state.overlapTokens);
    state.viewResult = res;

    var msStr = res.parseMs < 1 ? res.parseMs.toFixed(2) : res.parseMs.toFixed(1);
    if (fileBadge) fileBadge.textContent = res.filename;
    if (formatBadge) formatBadge.textContent = res.formatLabel + " · " + formatBytes(res.byteLength);
    if (timingBadge) timingBadge.textContent = "Parsed in " + msStr + " ms · 0 B uploaded";
    if (redactBadge) {
      var cnt = res.redaction.total_redactions;
      var typesSummary = Object.keys(res.redaction.by_type).map(function (k) {
        return k + ": " + res.redaction.by_type[k];
      }).join(", ");
      redactBadge.textContent = cnt > 0 ? ("Redactions: " + cnt + " (" + typesSummary + ")") : ("Redactions: 0 (" + state.redactProfile + ")");
      redactBadge.classList.toggle("has-hits", cnt > 0);
    }

    if (mdMount) mdMount.textContent = res.markdown;
    renderChunksView(res);
    renderTablesView(res);
    renderGanttView(res);
    renderFlowchartView(res);

    if (rawMount) {
      rawMount.textContent = res.rawPreview.length > 18000 ? res.rawPreview.slice(0, 18000) + "\n\n... [truncated preview]" : res.rawPreview;
    }
    if (statusLive) {
      statusLive.textContent = "Parsed " + res.filename + " in " + msStr + " ms locally with 0 bytes uploaded.";
    }
  }

  function loadSample(sampleId) {
    var sample = SAMPLES[sampleId];
    if (!sample) return;
    sampleBtns.forEach(function (btn) {
      var on = btn.getAttribute("data-sample-id") === sampleId;
      btn.classList.toggle("is-active", on);
      btn.setAttribute("aria-pressed", on ? "true" : "false");
    });
    var rawData = sample.getData();
    var bytes = typeof rawData === "string" ? encodeUtf8(rawData) : rawData;
    parseBytes(bytes, sample.filename, sampleId === "fire" ? "fire" : sampleId).then(function (parsed) {
      state.rawResult = parsed;
      renderAllViews();
      if (sampleId === "vsdx" && state.activeTab === "gantt") setOutputTab("flowchart");
    }).catch(function (err) {
      if (mdMount) mdMount.textContent = "Parse error: " + (err && err.message ? err.message : String(err));
    });
  }

  function handleLocalFile(file) {
    if (!file) return;
    sampleBtns.forEach(function (btn) {
      btn.classList.remove("is-active");
      btn.setAttribute("aria-pressed", "false");
    });
    var reader = new FileReader();
    reader.onload = function () {
      var bytes = new Uint8Array(reader.result || new ArrayBuffer(0));
      parseBytes(bytes, file.name, null).then(function (parsed) {
        state.rawResult = parsed;
        renderAllViews();
      }).catch(function (err) {
        if (tablesMount) {
          tablesMount.innerHTML = '<div class="vd-pg-notice"><h3>Could not parse file</h3><p>' + escapeHtml(err && err.message ? err.message : String(err)) + "</p></div>";
        }
        if (mdMount) mdMount.textContent = "Parse error: " + (err && err.message ? err.message : String(err));
      });
    };
    reader.readAsArrayBuffer(file);
  }

  function buildExportPayload(extOverride) {
    var res = state.viewResult;
    if (!res) return { text: "", ext: "txt", mime: "text/plain" };
    var target = extOverride;
    if (!target) {
      if (state.activeTab === "chunks") target = "json";
      else if (state.activeTab === "tables") target = "csv";
      else if (state.activeTab === "flowchart" && res.mermaid) target = "md";
      else target = "md";
    }
    if (target === "json") {
      return { text: JSON.stringify(res.json, null, 2), ext: "json", mime: "application/json;charset=utf-8" };
    }
    if (target === "csv") {
      var firstTbl = res.tables[0];
      var csvText = firstTbl ? buildCsvFromRows(firstTbl.columns, firstTbl.rows) : res.markdown;
      return { text: csvText, ext: "csv", mime: "text/csv;charset=utf-8" };
    }
    if (state.activeTab === "flowchart" && !extOverride && res.mermaid) {
      return { text: res.mermaid, ext: "mmd", mime: "text/plain;charset=utf-8" };
    }
    return { text: res.markdown, ext: "md", mime: "text/markdown;charset=utf-8" };
  }

  function triggerDownload(extOverride) {
    if (!state.viewResult) return;
    var payload = buildExportPayload(extOverride);
    var baseName = state.viewResult.filename.replace(/\.[^.]+$/, "");
    var blob = new Blob([payload.text], { type: payload.mime });
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url;
    a.download = baseName + ".vergedocs." + payload.ext;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
  }

  // Event Wiring
  sampleBtns.forEach(function (btn) {
    btn.addEventListener("click", function () {
      loadSample(btn.getAttribute("data-sample-id"));
    });
  });

  outTabs.forEach(function (btn, index) {
    btn.addEventListener("click", function () {
      setOutputTab(btn.getAttribute("data-out-tab"));
    });
    btn.addEventListener("keydown", function (event) {
      if (event.altKey || event.ctrlKey || event.metaKey) return;
      var next;
      switch (event.key) {
        case "ArrowRight": next = (index + 1) % outTabs.length; break;
        case "ArrowLeft": next = (index + outTabs.length - 1) % outTabs.length; break;
        case "Home": next = 0; break;
        case "End": next = outTabs.length - 1; break;
        default: return;
      }
      event.preventDefault();
      setOutputTab(outTabs[next].getAttribute("data-out-tab"));
      outTabs[next].focus();
    });
  });

  redactBtns.forEach(function (btn) {
    btn.addEventListener("click", function () {
      state.redactProfile = btn.getAttribute("data-redact-profile") || "off";
      redactBtns.forEach(function (b) {
        var on = b === btn;
        b.classList.toggle("is-active", on);
        b.setAttribute("aria-pressed", on ? "true" : "false");
      });
      renderAllViews();
    });
  });

  if (maxTokensInput && overlapInput) {
    var overlapLimit = Number(overlapInput.max);
    function updateChunkConfig() {
      state.maxTokens = maxTokensInput.valueAsNumber;
      // Let the native range clamp its value and expose the same limit to assistive technology.
      overlapInput.max = String(Math.min(overlapLimit, state.maxTokens - 16));
      state.overlapTokens = overlapInput.valueAsNumber;
      if (maxTokensVal) maxTokensVal.textContent = String(state.maxTokens);
      if (overlapVal) overlapVal.textContent = String(state.overlapTokens);
      renderAllViews();
    }
    maxTokensInput.addEventListener("input", updateChunkConfig);
    overlapInput.addEventListener("input", updateChunkConfig);
    updateChunkConfig();
  }

  if (fileInput) {
    fileInput.addEventListener("change", function () {
      if (fileInput.files && fileInput.files[0]) {
        handleLocalFile(fileInput.files[0]);
        fileInput.value = "";
      }
    });
  }

  if (dropzone) {
    ["dragenter", "dragover"].forEach(function (evt) {
      dropzone.addEventListener(evt, function (e) {
        e.preventDefault(); e.stopPropagation();
        dropzone.classList.add("is-dragover");
      });
    });
    ["dragleave", "drop"].forEach(function (evt) {
      dropzone.addEventListener(evt, function (e) {
        e.preventDefault(); e.stopPropagation();
        dropzone.classList.remove("is-dragover");
      });
    });
    dropzone.addEventListener("drop", function (e) {
      var files = e.dataTransfer && e.dataTransfer.files;
      if (files && files[0]) handleLocalFile(files[0]);
    });
  }

  if (copyBtn) {
    copyBtn.addEventListener("click", function () {
      var payload = buildExportPayload(null);
      var prev = copyBtn.textContent;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(payload.text).then(function () {
          copyBtn.textContent = "Copied";
          setTimeout(function () { copyBtn.textContent = prev; }, 1500);
        });
      }
    });
  }

  if (dlMdBtn) dlMdBtn.addEventListener("click", function () { triggerDownload("md"); });
  if (dlJsonBtn) dlJsonBtn.addEventListener("click", function () { triggerDownload("json"); });
  if (dlCsvBtn) dlCsvBtn.addEventListener("click", function () { triggerDownload("csv"); });

  // Support URL hash/query ?sample=vsdx etc. when arriving from /formats/*/ widget link
  var urlParams = typeof URLSearchParams !== "undefined" ? new URLSearchParams(window.location.search) : null;
  var initialSample = urlParams ? urlParams.get("sample") : null;
  if (!initialSample || !SAMPLES[initialSample]) initialSample = "xer";
  setOutputTab("markdown");
  loadSample(initialSample);
})();
