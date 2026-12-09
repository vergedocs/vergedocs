/* VergeDocs Scoped Embedded Converter Widget (100% Zero-Upload Client-Side)
 * Finds <div class="vd-format-widget" data-format="..."></div> on format pages.
 * Reuses window.VergeDocsEngine when loaded alongside playground.js, or runs self-contained standalone
 * with zero external CDN dependencies and zero network requests.
 * © 2026 VergeDocs — https://vergedocs.com
 */
(function () {
  "use strict";

  var FORMAT_ALIASES = {
    "xer": "xer", "primavera-p6-xer": "xer",
    "vsdx": "vsdx", "vsd": "vsdx", "ms-visio-vsdx": "vsdx",
    "ods": "ods", "opendocument-ods": "ods",
    "rtf": "rtf",
    "eml": "eml",
    "msg": "msg", "pst": "msg", "outlook-msg": "msg", "outlook-pst": "msg",
    "mpp": "mpp", "mpt": "mpp", "ms-project-mpp": "mpp",
    "pub": "pub", "ms-publisher-pub": "pub",
    "wpd": "wpd", "wordperfect-wpd": "wpd",
    "mdb": "mdb", "accdb": "mdb", "ms-access-mdb": "mdb", "ms-access-accdb": "mdb",
    "xps": "xps", "oxps": "xps", "xps-oxps": "xps",
    "fire": "fire", "1099": "fire", "fire_1099": "fire", "irs-fire-1099": "fire"
  };

  function ensureWidgetStyles() {
    if (document.getElementById("vd-fw-inline-style")) return;
    var style = document.createElement("style");
    style.id = "vd-fw-inline-style";
    style.textContent = [
      ".vd-fw-card{background:#fff;border:1px solid var(--vd-border,#CBD5D0);border-radius:14px;overflow:hidden;box-shadow:0 12px 32px -12px rgba(8,27,20,.14);margin:24px 0}",
      ".vd-fw-head{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px;padding:14px 20px;background:var(--vd-pine,#081B14);color:var(--vd-mineral,#F6F8F7);border-bottom:1px solid rgba(212,220,224,.16)}",
      ".vd-fw-eyebrow{display:block;font-family:var(--vd-font-mono,monospace);font-size:.7rem;text-transform:uppercase;letter-spacing:.06em;color:var(--vd-emerald,#34D399)}",
      ".vd-fw-title{font-size:1rem;font-weight:600;color:#F6F8F7}",
      ".vd-fw-pill{font-family:var(--vd-font-mono,monospace);font-size:.72rem;font-weight:600;padding:4px 10px;border-radius:999px;background:rgba(52,211,153,.14);color:#34D399;border:1px solid rgba(52,211,153,.32)}",
      ".vd-fw-body{padding:18px 20px}",
      ".vd-fw-drop{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px;padding:14px 16px;border:1.5px dashed var(--vd-border,#CBD5D0);border-radius:10px;background:var(--vd-mineral,#F6F8F7);margin-bottom:14px}",
      ".vd-fw-drop.is-dragover{border-color:#34D399;background:rgba(52,211,153,.09)}",
      ".vd-fw-drop-actions{display:flex;flex-wrap:wrap;gap:8px;align-items:center}",
      ".vd-fw-bar{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px;margin-bottom:12px}",
      ".vd-fw-tabs{display:inline-flex;flex-wrap:wrap;gap:4px;background:var(--vd-mineral,#F6F8F7);border:1px solid var(--vd-border,#CBD5D0);border-radius:6px;padding:3px}",
      ".vd-fw-tab{background:transparent;border:none;color:#42544D;font-size:.8rem;font-weight:600;padding:5px 11px;border-radius:4px;cursor:pointer}",
      ".vd-fw-tab.is-active{background:var(--vd-pine,#081B14);color:var(--vd-emerald,#34D399)}",
      ".vd-fw-redact{display:inline-flex;align-items:center;gap:6px;font-size:.78rem;font-family:var(--vd-font-mono,monospace)}",
      ".vd-fw-select{padding:5px 8px;border:1px solid var(--vd-border,#CBD5D0);border-radius:6px;background:#fff;color:#081B14;font-family:inherit;font-size:.78rem}",
      ".vd-fw-pre{margin:0;padding:14px 16px;background:#06140F;color:#E2ECE8;border-radius:10px;font-family:var(--vd-font-mono,monospace);font-size:.78rem;line-height:1.55;max-height:280px;overflow:auto}",
      ".vd-fw-foot{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px;margin-top:12px;font-size:.82rem;color:#42544D}"
    ].join("");
    document.head.appendChild(style);
  }

  /* Compact Standalone Zero-Network Fallback Engine (only runs if playground.js is absent) */
  function createFallbackEngine() {
    var decUtf8 = typeof TextDecoder !== "undefined" ? new TextDecoder("utf-8", { fatal: false }) : null;
    var decUtf16 = typeof TextDecoder !== "undefined" ? new TextDecoder("utf-16le", { fatal: false }) : null;
    var encUtf8 = typeof TextEncoder !== "undefined" ? new TextEncoder() : null;

    function encodeUtf8(s) {
      if (encUtf8) return encUtf8.encode(s);
      var a = [];
      for (var i = 0; i < s.length; i++) a.push(s.charCodeAt(i) & 0xFF);
      return new Uint8Array(a);
    }
    function decodeUtf8(b) {
      if (!b || !b.length) return "";
      if (decUtf8) return decUtf8.decode(b);
      var s = "";
      for (var i = 0; i < b.length; i++) s += String.fromCharCode(b[i]);
      return s;
    }
    function decodeUtf16Le(b) {
      if (!b || b.length < 2) return "";
      if (decUtf16) return decUtf16.decode(b);
      var s = "";
      for (var i = 0; i + 1 < b.length; i += 2) s += String.fromCharCode(b[i] | (b[i + 1] << 8));
      return s;
    }
    function escapeHtml(s) {
      return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
    }
    function formatBytes(n) {
      return n < 1024 ? n + " B" : n < 1048576 ? (n / 1024).toFixed(1) + " KB" : (n / 1048576).toFixed(2) + " MB";
    }
    function csvEsc(v) {
      var s = String(v == null ? "" : v);
      return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
    }
    function buildCsvFromRows(cols, rows) {
      return [cols.map(csvEsc).join(",")].concat(rows.map(function (r) {
        return cols.map(function (_, i) { return csvEsc(r[i] !== undefined ? r[i] : ""); }).join(",");
      })).join("\n");
    }
    function mdTable(cols, rows) {
      return "| " + cols.join(" | ") + " |\n| " + cols.map(function () { return "---"; }).join(" | ") + " |\n" +
        rows.map(function (r) { return "| " + cols.map(function (_, i) { return String(r[i] || "").replace(/\|/g, "\\|"); }).join(" | ") + " |"; }).join("\n");
    }
    function u16(b, o) { return b[o] | (b[o + 1] << 8); }
    function u32(b, o) { return (b[o] | (b[o + 1] << 8) | (b[o + 2] << 16) | (b[o + 3] << 24)) >>> 0; }
    function w16(b, o, v) { b[o] = v & 0xFF; b[o + 1] = (v >>> 8) & 0xFF; }
    function w32(b, o, v) { b[o] = v & 0xFF; b[o + 1] = (v >>> 8) & 0xFF; b[o + 2] = (v >>> 16) & 0xFF; b[o + 3] = (v >>> 24) & 0xFF; }

    function inflateRawFallback(src) {
      var pos = 0, bitBuf = 0, bitCnt = 0;
      function need(n) { while (bitCnt < n) { bitBuf |= src[pos++] << bitCnt; bitCnt += 8; } }
      function bits(n) { if (!n) return 0; need(n); var v = bitBuf & ((1 << n) - 1); bitBuf >>>= n; bitCnt -= n; return v; }
      function tree(lens) {
        var max = Math.max.apply(null, lens) || 0;
        var cnt = new Int32Array(max + 1), nxt = new Int32Array(max + 1), lut = {}, c = 0;
        for (var i = 0; i < lens.length; i++) if (lens[i]) cnt[lens[i]]++;
        for (var b = 1; b <= max; b++) { c = (c + cnt[b - 1]) << 1; nxt[b] = c; }
        for (var s = 0; s < lens.length; s++) if (lens[s]) {
          var l = lens[s], cd = nxt[l]++, rv = 0;
          for (var k = 0; k < l; k++) rv = (rv << 1) | ((cd >>> k) & 1);
          lut[(l << 16) | rv] = s;
        }
        return { max: max, lut: lut };
      }
      function sym(t) {
        var rv = 0;
        for (var l = 1; l <= t.max; l++) {
          rv |= bits(1) << (l - 1);
          if (t.lut[(l << 16) | rv] !== undefined) return t.lut[(l << 16) | rv];
        }
        throw new Error("Bad Huffman code");
      }
      var fLit = (function () { var l = new Uint8Array(288); l.fill(8, 0, 144); l.fill(9, 144, 256); l.fill(7, 256, 280); l.fill(8, 280, 288); return tree(l); })();
      var fDst = (function () { var l = new Uint8Array(32); l.fill(5); return tree(l); })();
      var LB = [3,4,5,6,7,8,9,10,11,13,15,17,19,23,27,31,35,43,51,59,67,83,99,115,131,163,195,227,258];
      var LE = [0,0,0,0,0,0,0,0,1,1,1,1,2,2,2,2,3,3,3,3,4,4,4,4,5,5,5,5,0];
      var DB = [1,2,3,4,5,7,9,13,17,25,33,49,65,97,129,193,257,385,513,769,1025,1537,2049,3073,4097,6145,8193,12289,16385,24577];
      var DE = [0,0,0,0,1,1,2,2,3,3,4,4,5,5,6,6,7,7,8,8,9,9,10,10,11,11,12,12,13,13];
      var CO = [16,17,18,0,8,7,9,6,10,5,11,4,12,3,13,2,14,1,15];
      var out = [], bfin = 0;
      while (!bfin) {
        bfin = bits(1);
        var bt = bits(2);
        if (bt === 0) {
          bitBuf = 0; bitCnt = 0;
          var len = src[pos] | (src[pos + 1] << 8); pos += 4;
          for (var j = 0; j < len; j++) out.push(src[pos++]);
        } else {
          var lt = fLit, dt = fDst;
          if (bt === 2) {
            var hl = bits(5) + 257, hd = bits(5) + 1, hc = bits(4) + 4, cl = new Uint8Array(19);
            for (var q = 0; q < hc; q++) cl[CO[q]] = bits(3);
            var ct = tree(cl), al = new Uint8Array(hl + hd), ix = 0;
            while (ix < hl + hd) {
              var sv = sym(ct);
              if (sv < 16) al[ix++] = sv;
              else if (sv === 16) { var r16 = bits(2) + 3, pv = al[ix - 1] || 0; while (r16--) al[ix++] = pv; }
              else if (sv === 17) { var r17 = bits(3) + 3; while (r17--) al[ix++] = 0; }
              else { var r18 = bits(7) + 11; while (r18--) al[ix++] = 0; }
            }
            lt = tree(al.subarray(0, hl)); dt = tree(al.subarray(hl));
          }
          while (true) {
            var sm = sym(lt);
            if (sm < 256) out.push(sm);
            else if (sm === 256) break;
            else {
              var ml = LB[sm - 257] + bits(LE[sm - 257]);
              var ds = sym(dt), dst = DB[ds] + bits(DE[ds]);
              for (var m = 0; m < ml; m++) out.push(out[out.length - dst]);
            }
          }
        }
      }
      return new Uint8Array(out);
    }

    function readZip(bytes) {
      var eocd = -1;
      for (var i = bytes.length - 22; i >= Math.max(0, bytes.length - 65557); i--) {
        if (bytes[i] === 0x50 && bytes[i + 1] === 0x4B && bytes[i + 2] === 0x05 && bytes[i + 3] === 0x06) { eocd = i; break; }
      }
      if (eocd < 0) return Promise.reject(new Error("Invalid ZIP archive"));
      var cnt = u16(bytes, eocd + 10), ptr = u32(bytes, eocd + 16), jobs = [], files = {};
      for (var e = 0; e < cnt && ptr + 46 <= bytes.length; e++) {
        if (u32(bytes, ptr) !== 0x02014B50) break;
        var meth = u16(bytes, ptr + 10), csz = u32(bytes, ptr + 20), nlen = u16(bytes, ptr + 28), xlen = u16(bytes, ptr + 30), clen = u16(bytes, ptr + 32), loff = u32(bytes, ptr + 42);
        var nm = decodeUtf8(bytes.subarray(ptr + 46, ptr + 46 + nlen));
        ptr += 46 + nlen + xlen + clen;
        if (nm.slice(-1) === "/") continue;
        var ds = loff + 30 + u16(bytes, loff + 26) + u16(bytes, loff + 28);
        var sl = bytes.subarray(ds, ds + csz);
        if (meth === 0) files[nm] = sl;
        else if (meth === 8) {
          jobs.push((function (name, slice) {
            if (typeof DecompressionStream === "function") {
              var dsStr = new DecompressionStream("deflate-raw"), w = dsStr.writable.getWriter();
              w.write(slice); w.close();
              return new Response(dsStr.readable).arrayBuffer().then(function (ab) { files[name] = new Uint8Array(ab); })
                .catch(function () { files[name] = inflateRawFallback(slice); });
            }
            files[name] = inflateRawFallback(slice);
            return Promise.resolve();
          })(nm, sl));
        }
      }
      return Promise.all(jobs).then(function () { return { files: files, names: Object.keys(files), getText: function (k) { return files[k] ? decodeUtf8(files[k]) : ""; } }; });
    }

    function buildZip(map) {
      var parts = [], cds = [], off = 0;
      Object.keys(map).forEach(function (nm) {
        var nb = encodeUtf8(nm), pl = typeof map[nm] === "string" ? encodeUtf8(map[nm]) : map[nm];
        var lfh = new Uint8Array(30 + nb.length);
        w32(lfh, 0, 0x04034B50); w16(lfh, 4, 20); w32(lfh, 18, pl.length); w32(lfh, 22, pl.length); w16(lfh, 26, nb.length); lfh.set(nb, 30);
        var cd = new Uint8Array(46 + nb.length);
        w32(cd, 0, 0x02014B50); w16(cd, 4, 20); w16(cd, 6, 20); w32(cd, 20, pl.length); w32(cd, 24, pl.length); w16(cd, 28, nb.length); w32(cd, 42, off); cd.set(nb, 46);
        parts.push(lfh, pl); cds.push(cd); off += lfh.length + pl.length;
      });
      var cdSz = cds.reduce(function (a, b) { return a + b.length; }, 0), eocd = new Uint8Array(22);
      w32(eocd, 0, 0x06054B50); w16(eocd, 8, Object.keys(map).length); w16(eocd, 10, Object.keys(map).length); w32(eocd, 12, cdSz); w32(eocd, 16, off);
      var out = new Uint8Array(off + cdSz + 22), c = 0;
      parts.concat(cds, [eocd]).forEach(function (p) { out.set(p, c); c += p.length; });
      return out;
    }

    function extractRuns(bytes) {
      var u16r = [], ascii = [], i = 0;
      while (i + 1 < bytes.length && u16r.length < 300) {
        var chs = [], j = i;
        while (j + 1 < bytes.length && bytes[j + 1] === 0 && bytes[j] >= 0x20 && bytes[j] <= 0x7E) { chs.push(String.fromCharCode(bytes[j])); j += 2; }
        if (chs.length >= 4) { u16r.push(chs.join("")); i = j + 2; } else i += 2;
      }
      if (u16r.length) return u16r;
      var buf = [];
      for (var k = 0; k <= bytes.length; k++) {
        var b = k < bytes.length ? bytes[k] : 0;
        if (b >= 0x20 && b <= 0x7E) buf.push(String.fromCharCode(b));
        else { if (buf.length >= 5) ascii.push(buf.join("")); buf = []; }
      }
      return ascii;
    }

    function applyRedaction(text, profile) {
      if (!text || profile === "off") return { text: text, count: 0 };
      var count = 0;
      var s = String(text);
      function sub(re, tag) {
        s = s.replace(re, function () { count++; return "[" + tag + "]"; });
      }
      if (profile === "strict" || profile === "hipaa" || profile === "tax_1099") {
        sub(/\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/g, "EMAIL");
        sub(/\b(?!000|666|9\d{2})\d{3}-(?!00)\d{2}-(?!0000)\d{4}\b/g, "SSN");
        sub(/(?:\+?1[-.\s]?)?(?:\(\d{3}\)|\d{3})[-.\s]\d{3}[-.\s]\d{4}\b/g, "PHONE");
      }
      if (profile === "strict" || profile === "tax_1099") {
        sub(/\b(?:tin|payer_tin|payee_tin)\s*[:=#]?\s*(?:\d{2}-\d{7}|\d{3}-\d{2}-\d{4}|\d{9})\b/gi, "TIN");
        sub(/\b(?!00)\d{2}-(?!0000000)\d{7}\b/g, "EIN");
      }
      if (profile === "strict" || profile === "hipaa") {
        sub(/\b(?:mrn|patient_id)\s*[:=#]?\s*[A-Z0-9-]{4,16}\b/gi, "MRN");
        sub(/\b(?:dob|date\s+of\s+birth)\s*[:=#]?\s*\d{4}-\d{2}-\d{2}\b/gi, "DOB");
      }
      return { text: s, count: count };
    }

    function concatBytes(arr, str) {
      var sBytes = encodeUtf8(str);
      var out = new Uint8Array(arr.length + sBytes.length);
      out.set(arr, 0);
      out.set(sBytes, arr.length);
      return out;
    }

    var SAMPLES = {
      xer: { filename: "substation_west_2026.xer", getData: function () { return "ERMHDR\t20.12\t2026-04-01\n%T\tTASK\n%F\ttask_code\ttask_name\ttarget_drtn_hr_cnt\ttotal_float_hr_cnt\n%R\tA1010\tNotice to Proceed\t0\t0\n%R\tA1020\tRelay Schematics\t80\t0\n%R\tA1030\tGround Grid Trenching\t120\t0\n%E"; } },
      mpp: { filename: "substation_upgrade.mpp", getData: function () { return concatBytes([0xD0,0xCF,0x11,0xE0,0xA1,0xB1,0x1A,0xE1], "1.1 Engineering & Outage Permit (5d)\x001.2 Ground Grid Excavation (10d)\x001.3 Relay Commissioning (12d)"); } },
      vsdx: { filename: "vpc_rag_topology.vsdx", getData: function () { return buildZip({ "visio/pages/page1.xml": '<PageContents><Shapes><Shape ID="1"><Text>Ingress ALB</Text></Shape><Shape ID="2"><Text>Airgap API :8080</Text></Shape></Shapes></PageContents>' }); } },
      ods: { filename: "quarterly_ledger.ods", getData: function () { return buildZip({ "content.xml": '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"><office:body><office:spreadsheet><table:table table:name="Opex"><table:table-row><table:table-cell><text:p>Cost_Center</text:p></table:table-cell><table:table-cell><text:p>Budget</text:p></table:table-cell></table:table-row><table:table-row><table:table-cell><text:p>CC-104</text:p></table:table-cell><table:table-cell><text:p>$482,000</text:p></table:table-row></table:table></office:spreadsheet></office:body></office:document-content>' }); } },
      rtf: { filename: "legal_brief.rtf", getData: function () { return "{\\rtf1\\ansi \\fs32\\b MOTION FOR PROTECTIVE ORDER\\b0\\fs24\\par Pursuant to 45 C.F.R. \\'a7 164.512, contact counsel@northbridge-legal.example (SSN 900-01-8842).\\par}"; } },
      fire: { filename: "irs_fire_1099.txt", getData: function () { return "T2025 990090001MERIDIAN INDUSTRIAL\nB2025 NORT1990014821NORTHSTAR SURVEY LLC $48,500.00\nC00000001"; } },
      eml: { filename: "ediscovery.eml", getData: function () { return "From: counsel@northbridge-legal.example\nTo: vault@meridian-infra.example\nSubject: Privilege Review (SSN 900-01-8842)\n\nPreserve schedule baseline and SHA-256 manifest."; } },
      msg: { filename: "custody_notice.msg", getData: function () { return concatBytes([0xD0,0xCF,0x11,0xE0,0xA1,0xB1,0x1A,0xE1], "Subject: Litigation Hold Notice\x00From: governance@meridian-infra.example"); } },
      pub: { filename: "q4_bulletin.pub", getData: function () { return concatBytes([0xD0,0xCF,0x11,0xE0,0xA1,0xB1,0x1A,0xE1], "Municipal Facilities Maintenance Bulletin Q4 2026\x00facilities@civic-ops.example"); } },
      wpd: { filename: "pleading_wp6.wpd", getData: function () { return concatBytes([0xFF,0x57,0x50,0x43,0x10,0x00,0x00,0x00,0x01,0x0A,0x02,0x01,0x00,0x00,0x00,0x00], "IN THE SUPERIOR COURT — Case No. 2026-CV-0418 (SSN 900-01-8842)."); } },
      mdb: { filename: "plant_assets.mdb", getData: function () { return concatBytes([0x00,0x01,0x00,0x00], "Standard Jet DB\x00\x01Substation_Assets\x00XFMR-230-A1\x00inspector@meridian-grid.example"); } },
      xps: { filename: "compliance_cert.xps", getData: function () { return buildZip({ "Documents/1/Pages/1.fpage": '<FixedPage><Glyphs OriginX="72" OriginY="96" UnicodeString="VERGEDOCS AIRGAP COMPLIANCE CERTIFICATE"/></FixedPage>' }); } }
    };

    function parseBytes(bytes, filename, forced) {
      var t0 = performance.now();
      var ext = forced || (filename.split(".").pop() || "").toLowerCase();
      var done = function (tables, md, jsonObj) {
        return {
          format: ext,
          formatLabel: "." + ext.toUpperCase(),
          filename: filename,
          parseMs: performance.now() - t0,
          byteLength: bytes.length,
          tables: tables,
          markdown: md,
          json: jsonObj
        };
      };
      if (bytes.length >= 4 && bytes[0] === 0x50 && bytes[1] === 0x4B) {
        return readZip(bytes).then(function (z) {
          var xml = z.names.map(function (n) { return z.getText(n); }).join("\n");
          var stripped = xml.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
          var rows = z.names.map(function (n) { return [n, formatBytes(z.files[n].length)]; });
          return done([{ name: "entries", columns: ["entry", "size"], rows: rows }], "# Extracted " + filename + "\n\n" + stripped + "\n\n" + mdTable(["entry", "size"], rows), { format: ext, entries: rows, text: stripped });
        });
      }
      var runs = bytes[0] === 0xD0 || bytes[0] === 0xFF || decodeUtf8(bytes.subarray(4, 16)).indexOf("Standard ") === 0
        ? extractRuns(bytes)
        : decodeUtf8(bytes).split(/\r?\n/).filter(Boolean);
      var rows = runs.map(function (r, idx) { return [String(idx + 1), r]; });
      return Promise.resolve(done([{ name: "extracted", columns: ["line", "content"], rows: rows }], "# Extracted " + filename + "\n\n" + runs.join("\n\n"), { format: ext, lines: runs }));
    }

    return {
      SAMPLES: SAMPLES,
      parseBytes: parseBytes,
      buildCsvFromRows: buildCsvFromRows,
      escapeHtml: escapeHtml,
      formatBytes: formatBytes,
      encodeUtf8: encodeUtf8,
      applyRedactionAndChunking: function (res, profile) {
        var rMd = applyRedaction(res.markdown, profile);
        var rJson = applyRedaction(JSON.stringify(res.json, null, 2), profile);
        var tbl = res.tables && res.tables[0] ? buildCsvFromRows(res.tables[0].columns, res.tables[0].rows) : res.markdown;
        var rCsv = applyRedaction(tbl, profile);
        return {
          filename: res.filename,
          formatLabel: res.formatLabel,
          parseMs: res.parseMs,
          byteLength: res.byteLength,
          markdown: rMd.text,
          jsonText: rJson.text,
          csvText: rCsv.text,
          redactionCount: rMd.count
        };
      }
    };
  }

  function mountWidget(el) {
    if (el.getAttribute("data-vd-mounted") === "1") return;
    el.setAttribute("data-vd-mounted", "1");

    var rawFmt = (el.getAttribute("data-format") || "xer").toLowerCase().trim();
    var fmt = FORMAT_ALIASES[rawFmt] || "xer";
    var engine = window.VergeDocsEngine || createFallbackEngine();
    var sample = engine.SAMPLES[fmt] || engine.SAMPLES.xer;

    var tab = "markdown";
    var redactProfile = "off";
    var lastRaw = null;

    el.innerHTML = [
      '<div class="vd-fw-card">',
        '<div class="vd-fw-head">',
          '<div><span class="vd-fw-eyebrow">Zero-Upload In-Browser Extractor</span><div class="vd-fw-title">Live .' + engine.escapeHtml(fmt.toUpperCase()) + ' Converter</div></div>',
          '<span class="vd-fw-pill">0 Bytes Uploaded · Local RAM</span>',
        '</div>',
        '<div class="vd-fw-body">',
          '<div class="vd-fw-drop" data-fw-drop>',
            '<div><strong style="color:var(--vd-pine,#081B14);font-size:0.9rem;">Drop a local <code>.' + engine.escapeHtml(fmt) + '</code> file here</strong><div style="font-size:0.8rem;color:var(--vd-ink-muted,#42544D);" data-fw-file>Ready — click Load sample or choose a file</div></div>',
            '<div class="vd-fw-drop-actions">',
              '<button type="button" class="vd-btn vd-btn--pine vd-btn--sm" data-fw-sample>Load sample</button>',
              '<label class="vd-btn vd-btn--outline vd-btn--sm" style="cursor:pointer;">Choose file<input type="file" class="sr-only" data-fw-input></label>',
            '</div>',
          '</div>',
          '<div class="vd-fw-bar">',
            '<div class="vd-fw-tabs" role="tablist">',
              '<button type="button" class="vd-fw-tab is-active" data-fw-tab="markdown">Markdown</button>',
              '<button type="button" class="vd-fw-tab" data-fw-tab="json">JSON</button>',
              '<button type="button" class="vd-fw-tab" data-fw-tab="csv">CSV</button>',
            '</div>',
            '<div class="vd-fw-redact">',
              '<span>Redact:</span>',
              '<select class="vd-fw-select" data-fw-redact aria-label="Redaction profile">',
                '<option value="off">Off</option>',
                '<option value="strict">Strict PII</option>',
                '<option value="hipaa">HIPAA</option>',
                '<option value="tax_1099">1099 TIN</option>',
              '</select>',
              '<span data-fw-redact-cnt>0 hits</span>',
              '<button type="button" class="vd-btn vd-btn--outline vd-btn--sm" data-fw-copy>Copy</button>',
            '</div>',
          '</div>',
          '<pre class="vd-fw-pre"><code data-fw-out></code></pre>',
          '<div class="vd-fw-foot">',
            '<span data-fw-timing>Waiting for sample or local file…</span>',
            '<a class="vd-link-arrow" href="/playground/?sample=' + encodeURIComponent(fmt) + '">Open full view in Playground &rarr;</a>',
          '</div>',
        '</div>',
      '</div>'
    ].join("");

    var dropEl = el.querySelector("[data-fw-drop]");
    var fileLabel = el.querySelector("[data-fw-file]");
    var sampleBtn = el.querySelector("[data-fw-sample]");
    var inputEl = el.querySelector("[data-fw-input]");
    var tabBtns = el.querySelectorAll("[data-fw-tab]");
    var redactSel = el.querySelector("[data-fw-redact]");
    var redactCnt = el.querySelector("[data-fw-redact-cnt]");
    var copyBtn = el.querySelector("[data-fw-copy]");
    var outEl = el.querySelector("[data-fw-out]");
    var timingEl = el.querySelector("[data-fw-timing]");

    var currentOutputText = "";

    function render() {
      if (!lastRaw) return;
      var view = engine.applyRedactionAndChunking(lastRaw, redactProfile, 512, 64);
      var jsonStr = view.jsonText || JSON.stringify(view.json, null, 2);
      var csvStr = view.csvText || (view.tables && view.tables[0] ? engine.buildCsvFromRows(view.tables[0].columns, view.tables[0].rows) : view.markdown);
      var redHits = view.redactionCount !== undefined ? view.redactionCount : (view.redaction ? view.redaction.total_redactions : 0);

      if (tab === "json") currentOutputText = jsonStr;
      else if (tab === "csv") currentOutputText = csvStr;
      else currentOutputText = view.markdown;

      outEl.textContent = currentOutputText;
      redactCnt.textContent = redHits + (redHits === 1 ? " hit" : " hits");
      var ms = view.parseMs < 1 ? view.parseMs.toFixed(2) : view.parseMs.toFixed(1);
      fileLabel.textContent = view.filename + " · " + engine.formatBytes(view.byteLength);
      timingEl.textContent = "Parsed in " + ms + " ms · 0 B uploaded";
    }

    function parseAndRender(bytes, fname, forced) {
      engine.parseBytes(bytes, fname, forced).then(function (parsed) {
        lastRaw = parsed;
        render();
      }).catch(function (err) {
        outEl.textContent = "Parse error: " + (err && err.message ? err.message : String(err));
      });
    }

    sampleBtn.addEventListener("click", function () {
      var raw = sample.getData();
      var bytes = typeof raw === "string" ? engine.encodeUtf8(raw) : raw;
      parseAndRender(bytes, sample.filename, fmt);
    });

    inputEl.addEventListener("change", function () {
      if (!inputEl.files || !inputEl.files[0]) return;
      var f = inputEl.files[0];
      var rd = new FileReader();
      rd.onload = function () { parseAndRender(new Uint8Array(rd.result || new ArrayBuffer(0)), f.name, null); };
      rd.readAsArrayBuffer(f);
      inputEl.value = "";
    });

    ["dragenter", "dragover"].forEach(function (ev) {
      dropEl.addEventListener(ev, function (e) { e.preventDefault(); dropEl.classList.add("is-dragover"); });
    });
    ["dragleave", "drop"].forEach(function (ev) {
      dropEl.addEventListener(ev, function (e) { e.preventDefault(); dropEl.classList.remove("is-dragover"); });
    });
    dropEl.addEventListener("drop", function (e) {
      var f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      if (!f) return;
      var rd = new FileReader();
      rd.onload = function () { parseAndRender(new Uint8Array(rd.result || new ArrayBuffer(0)), f.name, null); };
      rd.readAsArrayBuffer(f);
    });

    tabBtns.forEach(function (b) {
      b.addEventListener("click", function () {
        tab = b.getAttribute("data-fw-tab");
        tabBtns.forEach(function (x) { x.classList.toggle("is-active", x === b); });
        render();
      });
    });

    redactSel.addEventListener("change", function () {
      redactProfile = redactSel.value || "off";
      render();
    });

    copyBtn.addEventListener("click", function () {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(currentOutputText).then(function () {
          copyBtn.textContent = "Copied";
          setTimeout(function () { copyBtn.textContent = "Copy"; }, 1400);
        });
      }
    });

    // Auto-load compact sample immediately so widget is alive on first paint
    sampleBtn.click();
  }

  function initWidgets() {
    var targets = document.querySelectorAll(".vd-format-widget");
    if (!targets.length) return;
    ensureWidgetStyles();
    targets.forEach(mountWidget);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initWidgets);
  } else {
    initWidgets();
  }
})();
