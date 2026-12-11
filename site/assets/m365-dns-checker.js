/* VergeDocs Live M365 Scan-to-Email DNS & 550 5.7.68 / 535 5.7.139 Risk Checker
 * Queries public DNS over HTTPS (Cloudflare DoH) directly from the browser.
 * Zero credentials, zero tenant secrets, zero raw innerHTML.
 * © 2026 VergeDocs — https://vergedocs.com
 */
(function () {
  "use strict";

  var DOMAIN_RE = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$/;
  var DOH_ENDPOINT = "https://cloudflare-dns.com/dns-query";
  var DOH_TIMEOUT_MS = 10000;
  var TRIAL_DOWNLOAD_URL = "https://github.com/vergedocs/vergedocs/releases/download/v1.0.0/VergeDocs-ScanRelay-1.0.0-win64.exe";

  var SAMPLE_PRESET = {
    domain: "contoso.com",
    mode: "sample",
    mxResponse: {
      Status: 0,
      Answer: [
        {
          name: "contoso.com.",
          type: 15,
          TTL: 3600,
          data: "0 contoso-com.mail.protection.outlook.com."
        }
      ]
    },
    txtResponse: {
      Status: 0,
      Answer: [
        {
          name: "contoso.com.",
          type: 16,
          TTL: 3600,
          data: "\"v=spf1 include:spf.protection.outlook.com -all\""
        },
        {
          name: "contoso.com.",
          type: 16,
          TTL: 3600,
          data: "\"MS=ms48291042\""
        }
      ]
    },
    dmarcResponse: {
      Status: 0,
      Answer: [
        {
          name: "_dmarc.contoso.com.",
          type: 16,
          TTL: 3600,
          data: "\"v=DMARC1; p=reject; sp=reject; pct=100; adkim=s; aspf=s; rua=mailto:dmarc@contoso.com\""
        }
      ]
    }
  };

  function validateDomain(rawInput) {
    if (typeof rawInput !== "string") {
      return { ok: false, domain: "", error: "Enter a domain name such as contoso.com." };
    }
    var trimmed = rawInput.trim();
    if (!trimmed) {
      return { ok: false, domain: "", error: "Enter a domain name such as contoso.com." };
    }
    if (trimmed.endsWith(".")) {
      trimmed = trimmed.slice(0, -1);
    }
    var lower = trimmed.toLowerCase();
    if (lower.length > 253 || !DOMAIN_RE.test(lower)) {
      return {
        ok: false,
        domain: "",
        error: "Invalid domain format. Enter a bare domain name like contoso.com (no protocol, path, spaces, or special characters)."
      };
    }
    var labels = lower.split(".");
    var tld = labels[labels.length - 1];
    if (/^\d+$/.test(tld)) {
      return {
        ok: false,
        domain: "",
        error: "Invalid domain format. Top-level domain cannot be numeric."
      };
    }
    return { ok: true, domain: lower, error: "" };
  }

  function unquoteTxtData(raw) {
    if (typeof raw !== "string") return "";
    var s = raw.trim();
    if (!s) return "";
    /* RFC 1035 / Cloudflare DoH JSON may return quoted chunks: "\"part1\" \"part2\"" */
    if (s.indexOf("\"") === -1) return s;
    var chunks = [];
    var re = /"((?:\\.|[^"\\])*)"/g;
    var match;
    while ((match = re.exec(s)) !== null) {
      chunks.push(match[1].replace(/\\(.)/g, "$1"));
    }
    if (chunks.length > 0) {
      return chunks.join("");
    }
    return s.replace(/^"+|"+$/g, "");
  }

  function parseMxRecords(dohJson) {
    var answers = (dohJson && Array.isArray(dohJson.Answer)) ? dohJson.Answer : [];
    var records = [];
    for (var i = 0; i < answers.length; i++) {
      var ans = answers[i];
      if (!ans || ans.type !== 15 || typeof ans.data !== "string") continue;
      var parts = ans.data.trim().split(/\s+/);
      if (parts.length < 2) continue;
      var priority = parseInt(parts[0], 10);
      var exchange = parts[1].replace(/\.$/, "").toLowerCase();
      if (!exchange) continue;
      records.push({
        priority: isNaN(priority) ? 0 : priority,
        exchange: exchange,
        raw: ans.data.trim()
      });
    }
    records.sort(function (a, b) {
      if (a.priority !== b.priority) return a.priority - b.priority;
      return a.exchange.localeCompare(b.exchange);
    });
    return records;
  }

  function parseTxtRecords(dohJson) {
    var answers = (dohJson && Array.isArray(dohJson.Answer)) ? dohJson.Answer : [];
    var records = [];
    for (var i = 0; i < answers.length; i++) {
      var ans = answers[i];
      if (!ans || ans.type !== 16 || typeof ans.data !== "string") continue;
      var decoded = unquoteTxtData(ans.data).trim();
      if (decoded) records.push(decoded);
    }
    return records;
  }

  function detectThirdPartyGateway(mxRecords) {
    var patterns = [
      { re: /\.google\.com$|\.googlemail\.com$/, name: "Google Workspace" },
      { re: /\.pphosted\.com$/, name: "Proofpoint" },
      { re: /\.mimecast\.com$/, name: "Mimecast" },
      { re: /\.barracudanetworks\.com$/, name: "Barracuda" },
      { re: /\.iphmx\.com$/, name: "Cisco Secure Email" },
      { re: /\.messagelabs\.com$/, name: "Broadcom / Symantec" },
      { re: /\.sophos\.com$/, name: "Sophos Email" }
    ];
    for (var i = 0; i < mxRecords.length; i++) {
      var host = mxRecords[i].exchange;
      for (var j = 0; j < patterns.length; j++) {
        if (patterns[j].re.test(host)) return patterns[j].name;
      }
    }
    return "";
  }

  function analyzeMx(mxRecords, statusCode) {
    var m365Hosts = [];
    for (var i = 0; i < mxRecords.length; i++) {
      var host = mxRecords[i].exchange;
      if (/\.mail\.protection\.outlook\.com$/i.test(host) || /\.eo\.outlook\.com$/i.test(host)) {
        m365Hosts.push(host);
      }
    }

    if (statusCode === 3) {
      return {
        status: "fail",
        badge: "NXDOMAIN",
        isM365: false,
        directSendEndpoint: "",
        gateway: "",
        hosts: [],
        headline: "Domain does not exist in public DNS (NXDOMAIN)",
        detail: "No MX records could be resolved because the domain returned NXDOMAIN. Verify the spelling and try again."
      };
    }

    if (mxRecords.length === 0) {
      return {
        status: "warn",
        badge: "NO MX",
        isM365: false,
        directSendEndpoint: "",
        gateway: "",
        hosts: [],
        headline: "No MX records published",
        detail: "No public MX records were returned for this domain. Direct Send requires an Exchange Online MX endpoint (*.mail.protection.outlook.com)."
      };
    }

    if (m365Hosts.length > 0) {
      var primaryEndpoint = m365Hosts[0];
      return {
        status: "fail",
        badge: "M365 MX DETECTED",
        isM365: true,
        directSendEndpoint: primaryEndpoint,
        gateway: "Microsoft 365 Exchange Online",
        hosts: mxRecords.map(function (r) { return r.priority + " " + r.exchange; }),
        headline: "Exchange Online MX detected (Direct Send target exposed)",
        detail: "Direct Send endpoint: " + primaryEndpoint + ":25. Microsoft's Nov 2026 RejectDirectSend (550 5.7.68 TenantInboundAttribution) blocks unauthenticated copier relays hitting this MX host."
      };
    }

    var gateway = detectThirdPartyGateway(mxRecords);
    var hostList = mxRecords.map(function (r) { return r.priority + " " + r.exchange; });
    return {
      status: "warn",
      badge: gateway ? gateway.toUpperCase() : "NON-M365 MX",
      isM365: false,
      directSendEndpoint: "",
      gateway: gateway || "Custom / Third-Party MX",
      hosts: hostList,
      headline: gateway
        ? "MX points to " + gateway + " (not directly to Exchange Online)"
        : "Non-Exchange Online MX records detected",
      detail: "Primary MX is " + mxRecords[0].exchange + ". If this domain routes mail to Microsoft 365 behind a third-party gateway, legacy copiers using SMTP AUTH still hit 535 5.7.139 (Basic Auth disabled Dec 2026) and Direct Send still fails 550 5.7.68."
    };
  }

  function analyzeSpf(txtRecords) {
    var spfRecords = [];
    for (var i = 0; i < txtRecords.length; i++) {
      if (/^v=spf1(?:\s|$)/i.test(txtRecords[i])) {
        spfRecords.push(txtRecords[i]);
      }
    }

    if (spfRecords.length === 0) {
      return {
        status: "fail",
        badge: "MISSING SPF",
        record: "",
        multiple: false,
        hasM365Include: false,
        lookupCount: 0,
        exceedsLookupLimit: false,
        nearLookupLimit: false,
        hasStaticIp: false,
        allQualifier: "none",
        headline: "No SPF (v=spf1) record published",
        detail: "Without an SPF record, receiving servers and Exchange Online anti-spoofing filters treat unauthenticated copier relays as high-risk spoofed mail."
      };
    }

    var record = spfRecords[0];
    var multiple = spfRecords.length > 1;
    var tokens = record.split(/\s+/).slice(1);
    var hasM365Include = false;
    var lookupCount = 0;
    var hasStaticIp = false;
    var allQualifier = "none";
    var hasRedirect = false;

    for (var j = 0; j < tokens.length; j++) {
      var rawTok = tokens[j];
      if (!rawTok) continue;
      var tok = rawTok.toLowerCase();

      if (tok.indexOf("redirect=") === 0) {
        lookupCount += 1;
        hasRedirect = true;
        continue;
      }
      if (tok.indexOf("exp=") === 0) {
        continue;
      }

      var qualifier = "+";
      var mech = tok;
      if (tok[0] === "+" || tok[0] === "-" || tok[0] === "~" || tok[0] === "?") {
        qualifier = tok[0];
        mech = tok.slice(1);
      }

      if (mech === "all") {
        allQualifier = qualifier + "all";
      } else if (mech.indexOf("include:") === 0) {
        lookupCount += 1;
        var target = mech.slice("include:".length);
        if (target === "spf.protection.outlook.com") {
          hasM365Include = true;
        }
      } else if (
        mech === "a" || mech.indexOf("a:") === 0 || mech.indexOf("a/") === 0 ||
        mech === "mx" || mech.indexOf("mx:") === 0 || mech.indexOf("mx/") === 0 ||
        mech === "ptr" || mech.indexOf("ptr:") === 0 ||
        mech.indexOf("exists:") === 0
      ) {
        lookupCount += 1;
      } else if (mech.indexOf("ip4:") === 0 || mech.indexOf("ip6:") === 0) {
        hasStaticIp = true;
      }
    }

    var exceedsLookupLimit = lookupCount > 10;
    var nearLookupLimit = !exceedsLookupLimit && lookupCount >= 8;
    var status = "warn";
    var badge = "SPF " + (allQualifier !== "none" ? allQualifier.toUpperCase() : "NO ALL");
    var notes = [];

    if (multiple) {
      status = "fail";
      badge = "MULTIPLE SPF";
      notes.push("RFC 7208 PermError: " + spfRecords.length + " v=spf1 TXT records found (must be exactly 1).");
    }

    if (exceedsLookupLimit) {
      status = "fail";
      badge = "SPF >10 LOOKUPS";
      notes.push("RFC 7208 lookup limit exceeded (" + lookupCount + "/10 DNS mechanisms) — causes SPF PermError across all mail.");
    } else if (nearLookupLimit) {
      notes.push("High DNS lookup count (" + lookupCount + "/10 top-level mechanisms) — nested includes like M365 can push this past 10.");
    } else {
      notes.push("DNS lookup mechanisms: " + lookupCount + "/10 (RFC 7208 compliant).");
    }

    if (hasM365Include) {
      notes.push("Includes spf.protection.outlook.com for Exchange Online.");
    } else {
      notes.push("Missing include:spf.protection.outlook.com.");
    }

    if (allQualifier === "-all") {
      if (status !== "fail") status = "fail";
      if (!multiple && !exceedsLookupLimit) badge = "STRICT -ALL";
      notes.push(
        hasStaticIp
          ? "Strict -all (HardFail): copiers on dynamic ISP IPs or unlisted branch IPs will hard-fail SPF."
          : "Strict -all (HardFail) with no static WAN ip4/ip6 entries: any office copier relay not authorized in SPF will hard-fail."
      );
    } else if (allQualifier === "~all") {
      if (status !== "fail") status = "warn";
      if (!multiple && !exceedsLookupLimit) badge = "SOFTFAIL ~ALL";
      notes.push(
        hasStaticIp
          ? "SoftFail (~all): copiers on unlisted or dynamic WAN IPs trigger SPF SoftFail and spam quarantine."
          : "SoftFail (~all) with no static WAN ip4/ip6 entries: Direct Send / copier relays soft-fail SPF and land in Quarantine/Junk."
      );
    } else if (allQualifier === "+all") {
      status = "fail";
      badge = "INSECURE +ALL";
      notes.push("Insecure +all permits any internet host to spoof your domain.");
    } else if (hasRedirect) {
      notes.push("Policy delegates via redirect= modifier.");
    } else {
      notes.push("No terminal -all or ~all mechanism found.");
    }

    var headline = hasM365Include
      ? "M365 SPF active (" + (allQualifier !== "none" ? allQualifier : "no all") + ", " + lookupCount + "/10 lookups)"
      : "SPF found without M365 include (" + (allQualifier !== "none" ? allQualifier : "no all") + ", " + lookupCount + "/10 lookups)";

    return {
      status: status,
      badge: badge,
      record: record,
      multiple: multiple,
      hasM365Include: hasM365Include,
      lookupCount: lookupCount,
      exceedsLookupLimit: exceedsLookupLimit,
      nearLookupLimit: nearLookupLimit,
      hasStaticIp: hasStaticIp,
      allQualifier: allQualifier,
      headline: headline,
      detail: notes.join(" ")
    };
  }

  function analyzeDmarc(dmarcTxtRecords) {
    var dmarcRecord = "";
    for (var i = 0; i < dmarcTxtRecords.length; i++) {
      if (/^v=DMARC1(?:\s*;|\s|$)/i.test(dmarcTxtRecords[i])) {
        dmarcRecord = dmarcTxtRecords[i];
        break;
      }
    }

    if (!dmarcRecord) {
      return {
        status: "warn",
        badge: "NO DMARC",
        record: "",
        policy: "missing",
        subdomainPolicy: "",
        pct: 100,
        headline: "No _dmarc record published",
        detail: "No DMARC record was found at _dmarc. While DMARC is not rejecting relays today, Microsoft's Nov 2026 RejectDirectSend (550 5.7.68) still blocks Direct Send on M365 tenants and leaves the domain exposed to spoofing."
      };
    }

    var tags = {};
    var parts = dmarcRecord.split(";");
    for (var j = 0; j < parts.length; j++) {
      var seg = parts[j].trim();
      if (!seg) continue;
      var eq = seg.indexOf("=");
      if (eq === -1) continue;
      var k = seg.slice(0, eq).trim().toLowerCase();
      var v = seg.slice(eq + 1).trim().toLowerCase();
      tags[k] = v;
    }

    var policy = tags.p || "unknown";
    var sp = tags.sp || "";
    var pct = tags.pct ? parseInt(tags.pct, 10) : 100;
    if (isNaN(pct)) pct = 100;

    if (policy === "reject") {
      return {
        status: "fail",
        badge: "P=REJECT",
        record: dmarcRecord,
        policy: "reject",
        subdomainPolicy: sp,
        pct: pct,
        headline: "Strict DMARC p=reject enforced (" + pct + "%)",
        detail: "Strict DMARC (p=reject) combined with Nov 2026 RejectDirectSend (550 5.7.68) immediately rejects unaligned Direct Send and legacy SMTP copier relays. Authenticated Microsoft Graph OAuth 2.0 (Mail.Send) sends natively from your M365 tenant with valid DKIM + SPF alignment."
      };
    }

    if (policy === "quarantine") {
      return {
        status: "fail",
        badge: "P=QUARANTINE",
        record: dmarcRecord,
        policy: "quarantine",
        subdomainPolicy: sp,
        pct: pct,
        headline: "Enforcing DMARC p=quarantine (" + pct + "%)",
        detail: "DMARC p=quarantine diverts unaligned copier scans to Junk/Quarantine, and Nov 2026 RejectDirectSend (550 5.7.68) hard-blocks Direct Send. Submit via Microsoft Graph OAuth 2.0 so every scan passes native Exchange Online DKIM alignment."
      };
    }

    if (policy === "none") {
      return {
        status: "warn",
        badge: "P=NONE",
        record: dmarcRecord,
        policy: "none",
        subdomainPolicy: sp,
        pct: pct,
        headline: "Monitor-only DMARC p=none (" + pct + "%)",
        detail: "DMARC is in monitor mode (p=none), so DMARC alone is not dropping scans yet — however Nov 2026 RejectDirectSend (550 5.7.68) and Dec 2026 SMTP Basic Auth disablement (535 5.7.139) still break legacy copier setups, and tightening to p=reject will break unaligned relays."
      };
    }

    return {
      status: "warn",
      badge: "DMARC CHECK",
      record: dmarcRecord,
      policy: policy,
      subdomainPolicy: sp,
      pct: pct,
      headline: "DMARC record found (policy: " + policy + ")",
      detail: "Inspect the DMARC policy tag (p=) carefully. Legacy Direct Send and unauthenticated SMTP relays break under RejectDirectSend (550 5.7.68) and strict DMARC."
    };
  }

  function buildVerdict(domain, mx, spf, dmarc) {
    if (mx.badge === "NXDOMAIN") {
      return {
        level: "warn",
        pill: "DOMAIN NOT FOUND",
        title: "No public DNS records found for " + domain,
        summary: "Cloudflare DoH returned NXDOMAIN for " + domain + ". Confirm the domain spelling or click Load Sample M365 Domain to preview a real Exchange Online audit.",
        directSendRisk: "Cannot evaluate — domain returned NXDOMAIN."
      };
    }

    var strictSpf = spf.allQualifier === "-all" || spf.allQualifier === "~all";
    var strictDmarc = dmarc.policy === "reject" || dmarc.policy === "quarantine";
    var isM365 = mx.isM365 || spf.hasM365Include;

    if (isM365 && (strictDmarc || spf.allQualifier === "-all")) {
      return {
        level: "fail",
        pill: "HIGH RISK · 550 5.7.68",
        title: "Legacy copier Direct Send & SMTP AUTH will break on " + domain,
        summary:
          (mx.isM365 ? "Exchange Online MX (" + mx.directSendEndpoint + ") " : "Microsoft 365 SPF ") +
          "+ " +
          (spf.allQualifier !== "none" ? "SPF " + spf.allQualifier : "SPF policy") +
          " + DMARC p=" + dmarc.policy +
          " means legacy MFPs hit both Nov 2026 RejectDirectSend (550 5.7.68) and Dec 2026 SMTP Basic Auth disablement (535 5.7.139). Replace Direct Send / Basic Auth with a local LAN SMTP-to-Microsoft Graph OAuth 2.0 relay.",
        directSendRisk: "CRITICAL: Direct Send (:25) is blocked by RejectDirectSend (550 5.7.68) and fails strict SPF/DMARC alignment on dynamic office IPs."
      };
    }

    if (isM365) {
      return {
        level: "warn",
        pill: "M365 EXPOSURE · 550 5.7.68",
        title: "Microsoft 365 tenant exposed to Nov–Dec 2026 copier SMTP cutoffs",
        summary:
          "Exchange Online is active for " + domain +
          ". Even where DMARC is relaxed (" + dmarc.policy + "), enabling RejectDirectSend triggers 550 5.7.68 on Direct Send copiers and Dec 2026 SMTP Basic Auth removal triggers 535 5.7.139. Move MFPs to local LAN SMTP -> Microsoft Graph OAuth 2.0.",
        directSendRisk: "ELEVATED: Direct Send breaks with 550 5.7.68 once RejectDirectSend is enforced; Basic Auth fails with 535 5.7.139."
      };
    }

    return {
      level: "warn",
      pill: "NON-M365 MX · CHECK RELAY",
      title: domain + " does not point MX directly to Exchange Online",
      summary:
        "Public MX points to " + (mx.gateway || "a third-party mail host") +
        (strictSpf || strictDmarc ? " with strict SPF/DMARC enforcement." : ".") +
        " If Microsoft 365 is behind this gateway (or used for copier submission), Direct Send still fails 550 5.7.68 and SMTP Basic Auth still fails 535 5.7.139 — a local Graph OAuth 2.0 relay bypasses port 25 and third-party relay fees.",
      directSendRisk: "GATEWAY / NON-M365 MX: Direct Send to Exchange Online MX is not directly advertised; verify whether copiers submit via M365 SMTP AUTH (535 5.7.139 risk)."
    };
  }

  function buildMarkdownSummary(report) {
    var lines = [];
    lines.push("## M365 Scan-to-Email DNS Diagnostic — `" + report.domain + "`");
    lines.push("");
    lines.push("- **Verdict:** " + report.verdict.pill + " — " + report.verdict.title);
    lines.push("- **Source:** " + (report.mode === "sample" ? "Offline Sample Preset (preview)" : "Live Public DNS via Cloudflare DoH (MX / TXT / _dmarc)"));
    lines.push("- **Exchange Online MX:** " + (report.mx.isM365 ? "Detected (`" + report.mx.directSendEndpoint + "`)" : "Not detected directly (" + (report.mx.gateway || "None") + ")"));
    if (report.mx.hosts.length > 0) {
      lines.push("  - MX Records: `" + report.mx.hosts.join("`, `") + "`");
    }
    lines.push("- **SPF Audit (`v=spf1`):** " + report.spf.badge + " — " + report.spf.headline);
    if (report.spf.record) {
      lines.push("  - Record: `" + report.spf.record + "`");
    }
    lines.push("  - M365 Include (`spf.protection.outlook.com`): " + (report.spf.hasM365Include ? "Yes" : "No") + " | RFC 7208 DNS Lookups: " + report.spf.lookupCount + "/10 | All Policy: `" + report.spf.allQualifier + "`");
    lines.push("- **DMARC Audit (`_dmarc." + report.domain + "`):** " + report.dmarc.badge + " — " + report.dmarc.headline);
    if (report.dmarc.record) {
      lines.push("  - Record: `" + report.dmarc.record + "`");
    }
    lines.push("- **Direct Send (`550 5.7.68`) & Basic Auth (`535 5.7.139`) Risk:** " + report.verdict.directSendRisk);
    lines.push("");
    lines.push("### Recommended Remediation Comparison");
    lines.push("| Option | Status | Notes |");
    lines.push("| :--- | :--- | :--- |");
    lines.push("| Direct Send (`:25` to MX) | Blocked | Fails `550 5.7.68 TenantInboundAttribution` under Nov 2026 `RejectDirectSend`; internal-only; fails strict SPF/DMARC on dynamic IPs. |");
    lines.push("| Microsoft Entra HVE | Limited | Internal-only, requires Azure billing, hard **10 MB** max message/attachment cap. |");
    lines.push("| **Local Graph API OAuth 2.0 Relay (VergeDocs Scan Relay)** | **Recommended** | Keep `RejectDirectSend` & Security Defaults ON; internal + external delivery; large PDF upload sessions; zero port 25; dynamic ISP IPs supported. |");
    lines.push("");
    lines.push("_Generated via VergeDocs Live M365 DNS Diagnostic — https://vergedocs.com/tools/scan-relay/_");
    return lines.join("\n");
  }

  function analyzeResponses(domain, mode, mxJson, txtJson, dmarcJson) {
    var mxRecords = parseMxRecords(mxJson);
    var txtRecords = parseTxtRecords(txtJson);
    var dmarcTxtRecords = parseTxtRecords(dmarcJson);

    var mxStatus = (mxJson && typeof mxJson.Status === "number") ? mxJson.Status : 0;
    var mx = analyzeMx(mxRecords, mxStatus);
    var spf = analyzeSpf(txtRecords);
    var dmarc = analyzeDmarc(dmarcTxtRecords);
    var verdict = buildVerdict(domain, mx, spf, dmarc);

    var report = {
      domain: domain,
      mode: mode,
      mx: mx,
      spf: spf,
      dmarc: dmarc,
      verdict: verdict,
      raw: {
        mx: mxRecords.map(function (r) { return r.priority + " " + r.exchange; }),
        txt: txtRecords,
        dmarc: dmarcTxtRecords
      }
    };
    report.markdown = buildMarkdownSummary(report);
    return report;
  }

  function fetchDoh(name, type) {
    var url = DOH_ENDPOINT + "?name=" + encodeURIComponent(name) + "&type=" + encodeURIComponent(type);
    var controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    var timer = null;
    if (controller) {
      timer = setTimeout(function () {
        controller.abort();
      }, DOH_TIMEOUT_MS);
    }
    var opts = {
      method: "GET",
      headers: { "Accept": "application/dns-json" }
    };
    if (controller) opts.signal = controller.signal;

    return fetch(url, opts).then(function (resp) {
      if (timer) clearTimeout(timer);
      if (!resp.ok) {
        throw new Error("DNS query failed (HTTP " + resp.status + ")");
      }
      return resp.json();
    }, function (err) {
      if (timer) clearTimeout(timer);
      throw err;
    });
  }

  function clearNode(el) {
    while (el && el.firstChild) {
      el.removeChild(el.firstChild);
    }
  }

  function makeEl(tag, className, text) {
    var el = document.createElement(tag);
    if (className) el.className = className;
    if (typeof text === "string") el.textContent = text;
    return el;
  }

  function copyText(text, btn, defaultLabel) {
    function flash(label) {
      if (!btn) return;
      btn.textContent = label;
      btn.classList.add("is-copied");
      setTimeout(function () {
        btn.textContent = defaultLabel;
        btn.classList.remove("is-copied");
      }, 1800);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(
        function () { flash("Copied .md Summary!"); },
        function () { fallbackCopy(text, flash); }
      );
    } else {
      fallbackCopy(text, flash);
    }
  }

  function fallbackCopy(text, onDone) {
    try {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
      onDone("Copied .md Summary!");
    } catch (e) {
      onDone("Copy Failed");
    }
  }

  function renderCard(title, badge, status, headline, detail, codeLine) {
    var card = makeEl("article", "vd-dns-card vd-dns-card--" + status);
    var top = makeEl("div", "vd-dns-card-top");
    top.appendChild(makeEl("span", "vd-dns-card-label", title));
    top.appendChild(makeEl("span", "vd-w1-status-pill vd-w1-status-pill--" + status, badge));
    card.appendChild(top);
    card.appendChild(makeEl("h4", "vd-dns-card-title", headline));
    card.appendChild(makeEl("p", "vd-dns-card-detail", detail));
    if (codeLine) {
      var codeEl = makeEl("code", "vd-dns-record-code", codeLine);
      card.appendChild(codeEl);
    }
    return card;
  }

  function renderReport(mount, report) {
    clearNode(mount);

    /* 1. Verdict Banner */
    var banner = makeEl("div", "vd-dns-verdict vd-dns-verdict--" + report.verdict.level);
    banner.setAttribute("data-dns-verdict", report.verdict.level);

    var bannerMain = makeEl("div", "vd-dns-verdict-main");
    var pillRow = makeEl("div", "vd-dns-verdict-pills");
    pillRow.appendChild(makeEl("span", "vd-w1-status-pill vd-w1-status-pill--" + report.verdict.level, report.verdict.pill));
    pillRow.appendChild(makeEl("span", "vd-dns-domain-chip", report.domain));
    pillRow.appendChild(
      makeEl(
        "span",
        "vd-dns-mode-chip",
        report.mode === "sample" ? "Offline Sample Preset" : "Live Cloudflare DoH"
      )
    );
    bannerMain.appendChild(pillRow);
    bannerMain.appendChild(makeEl("h3", "vd-dns-verdict-title", report.verdict.title));
    bannerMain.appendChild(makeEl("p", "vd-dns-verdict-summary", report.verdict.summary));
    banner.appendChild(bannerMain);

    var bannerActions = makeEl("div", "vd-dns-verdict-actions");
    var copyBtn = makeEl("button", "vd-btn vd-btn--outline vd-btn--sm", "Copy Diagnostic Summary (.md)");
    copyBtn.type = "button";
    copyBtn.setAttribute("data-dns-copy", "true");
    copyBtn.addEventListener("click", function () {
      copyText(report.markdown, copyBtn, "Copy Diagnostic Summary (.md)");
    });
    bannerActions.appendChild(copyBtn);
    banner.appendChild(bannerActions);
    mount.appendChild(banner);

    /* 2. 4-Card Diagnostic Scorecard */
    var grid = makeEl("div", "vd-dns-grid");
    grid.setAttribute("data-dns-scorecard", "true");

    grid.appendChild(
      renderCard(
        "Exchange Online MX",
        report.mx.badge,
        report.mx.status,
        report.mx.headline,
        report.mx.detail,
        report.mx.directSendEndpoint
          ? "Direct Send: " + report.mx.directSendEndpoint + ":25"
          : (report.mx.hosts[0] ? "Primary MX: " + report.mx.hosts[0] : "")
      )
    );

    grid.appendChild(
      renderCard(
        "SPF Audit (v=spf1)",
        report.spf.badge,
        report.spf.status,
        report.spf.headline,
        report.spf.detail,
        report.spf.record || "No v=spf1 TXT record found"
      )
    );

    grid.appendChild(
      renderCard(
        "DMARC Audit (_dmarc)",
        report.dmarc.badge,
        report.dmarc.status,
        report.dmarc.headline,
        report.dmarc.detail,
        report.dmarc.record || "No _dmarc." + report.domain + " TXT record found"
      )
    );

    grid.appendChild(
      renderCard(
        "550 5.7.68 & 535 5.7.139 Risk",
        report.verdict.level === "fail" ? "BREAKS COPIERS" : "ACTION NEEDED",
        report.verdict.level,
        "Nov–Dec 2026 M365 Copier Cutoffs",
        report.verdict.directSendRisk,
        "Fix: LAN SMTP :2525 -> Microsoft Graph OAuth 2.0 (HTTPS :443)"
      )
    );

    mount.appendChild(grid);

    /* 3. Remediation Path Comparison */
    var remWrap = makeEl("div", "vd-dns-remediation");
    remWrap.appendChild(makeEl("span", "vd-dns-section-label", "M365 Copier Delivery Path Comparison"));

    var remGrid = makeEl("div", "vd-dns-rem-grid");

    var opt1 = makeEl("div", "vd-dns-rem-card vd-dns-rem-card--blocked");
    var opt1Head = makeEl("div", "vd-dns-rem-head");
    opt1Head.appendChild(makeEl("strong", "", "Direct Send (:25 to MX)"));
    opt1Head.appendChild(makeEl("span", "vd-w1-status-pill vd-w1-status-pill--fail", "BLOCKED"));
    opt1.appendChild(opt1Head);
    opt1.appendChild(
      makeEl(
        "p",
        "",
        "Blocked by Nov 2026 RejectDirectSend (550 5.7.68 TenantInboundAttribution). Internal-only and fails strict SPF/DMARC on dynamic ISP IPs."
      )
    );
    remGrid.appendChild(opt1);

    var opt2 = makeEl("div", "vd-dns-rem-card vd-dns-rem-card--limited");
    var opt2Head = makeEl("div", "vd-dns-rem-head");
    opt2Head.appendChild(makeEl("strong", "", "Microsoft Entra HVE"));
    opt2Head.appendChild(makeEl("span", "vd-w1-status-pill vd-w1-status-pill--warn", "LIMITED"));
    opt2.appendChild(opt2Head);
    opt2.appendChild(
      makeEl(
        "p",
        "",
        "Internal-only recipients, requires Azure billing, and enforces a hard 10 MB maximum message & attachment cap that multi-page color scans exceed."
      )
    );
    remGrid.appendChild(opt2);

    var opt3 = makeEl("div", "vd-dns-rem-card vd-dns-rem-card--recommended");
    var opt3Head = makeEl("div", "vd-dns-rem-head");
    opt3Head.appendChild(makeEl("strong", "", "Local Graph API OAuth 2.0 Relay"));
    opt3Head.appendChild(makeEl("span", "vd-w1-status-pill vd-w1-status-pill--pass", "RECOMMENDED"));
    opt3.appendChild(opt3Head);
    opt3.appendChild(
      makeEl(
        "p",
        "",
        "Keep RejectDirectSend & Security Defaults ON. Sends internal & external via HTTPS :443 Graph upload sessions with native DKIM/SPF alignment."
      )
    );
    remGrid.appendChild(opt3);

    remWrap.appendChild(remGrid);

    /* Focused 2-CTA Remediation Action Row */
    var ctaBar = makeEl("div", "vd-dns-cta-bar");
    var genBtn = makeEl("button", "vd-btn vd-btn--pine vd-btn--sm", "Generate relay.json for " + report.domain);
    genBtn.type = "button";
    genBtn.setAttribute("data-dns-goto-generator", "true");
    genBtn.addEventListener("click", function () {
      var senderInput = document.getElementById("vd-scan-sender");
      if (senderInput && report.domain) {
        senderInput.value = "scans@" + report.domain;
        senderInput.dispatchEvent(new Event("input", { bubbles: true }));
      }
      var configTab = document.querySelector("[data-w1-scan-tab='config']");
      if (configTab) {
        configTab.click();
      }
      var target = document.getElementById("fleet-diagnostic");
      if (target && typeof target.scrollIntoView === "function") {
        target.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    });
    ctaBar.appendChild(genBtn);

    var dlLink = makeEl("a", "vd-btn vd-btn--outline vd-btn--sm", "Download Free Windows Trial (.exe)");
    dlLink.href = TRIAL_DOWNLOAD_URL;
    ctaBar.appendChild(dlLink);

    var waitlistBtn = makeEl("button", "vd-btn vd-btn--outline vd-btn--sm", "Lock $99 Launch Price");
    waitlistBtn.type = "button";
    waitlistBtn.setAttribute("data-waitlist-slot", "scan-relay-single-stripe");
    waitlistBtn.setAttribute("data-product-name", "VergeDocs Scan Relay — Single Site (Up to 3 MFPs)");
    waitlistBtn.setAttribute("data-product-price", "$99 one-time");
    waitlistBtn.setAttribute("data-context-note", "M365 DNS audit for " + report.domain);
    ctaBar.appendChild(waitlistBtn);

    remWrap.appendChild(ctaBar);
    mount.appendChild(remWrap);

    /* 4. Collapsible Ticket Markdown & Raw Records */
    var details = makeEl("details", "vd-w1-advanced vd-dns-details");
    var summary = makeEl("summary", "", "Inspect Markdown Ticket Summary (.md) & Raw DNS Records");
    details.appendChild(summary);

    var detailsBody = makeEl("div", "vd-dns-details-body");
    var pre = makeEl("pre", "vd-w1-code-pre vd-dns-md-pre");
    var code = makeEl("code", "", report.markdown);
    code.setAttribute("data-dns-md-out", "true");
    pre.appendChild(code);
    detailsBody.appendChild(pre);
    details.appendChild(detailsBody);
    mount.appendChild(details);
  }

  function initDnsChecker() {
    var root = document.querySelector("[data-m365-dns]");
    if (!root) return;

    var form = root.querySelector("[data-dns-form]");
    var input = root.querySelector("[data-dns-input]");
    var submitBtn = root.querySelector("[data-dns-submit]");
    var sampleBtn = root.querySelector("[data-dns-sample]");
    var statusEl = root.querySelector("[data-dns-status]");
    var resultsEl = root.querySelector("[data-dns-results]");

    var busy = false;

    function setStatus(kind, msg) {
      if (!statusEl) return;
      statusEl.textContent = msg || "";
      statusEl.className = "vd-dns-status" + (kind ? " vd-dns-status--" + kind : "");
      statusEl.setAttribute("role", kind === "error" ? "alert" : "status");
    }

    function setBusy(on) {
      busy = on;
      if (submitBtn) {
        submitBtn.disabled = on;
        submitBtn.textContent = on ? "Checking DNS..." : "Check Domain DNS";
      }
      if (sampleBtn) sampleBtn.disabled = on;
    }

    function runSample() {
      if (busy) return;
      if (input) input.value = SAMPLE_PRESET.domain;
      var report = analyzeResponses(
        SAMPLE_PRESET.domain,
        "sample",
        SAMPLE_PRESET.mxResponse,
        SAMPLE_PRESET.txtResponse,
        SAMPLE_PRESET.dmarcResponse
      );
      setStatus("ok", "Loaded offline sample M365 DNS audit for " + SAMPLE_PRESET.domain + ".");
      if (resultsEl) {
        resultsEl.hidden = false;
        renderReport(resultsEl, report);
      }
    }

    function runLiveCheck() {
      if (busy) return;
      var raw = input ? input.value : "";
      var checked = validateDomain(raw);
      if (!checked.ok) {
        setStatus("error", checked.error);
        if (resultsEl) {
          resultsEl.hidden = true;
          clearNode(resultsEl);
        }
        return;
      }

      setBusy(true);
      setStatus("loading", "Querying public MX, SPF, and _dmarc records for " + checked.domain + " via Cloudflare DoH...");

      Promise.all([
        fetchDoh(checked.domain, "MX"),
        fetchDoh(checked.domain, "TXT"),
        fetchDoh("_dmarc." + checked.domain, "TXT")
      ]).then(
        function (responses) {
          setBusy(false);
          var report = analyzeResponses(checked.domain, "live", responses[0], responses[1], responses[2]);
          setStatus("ok", "Live DNS audit complete for " + checked.domain + " (MX, SPF, and _dmarc checked).");
          if (resultsEl) {
            resultsEl.hidden = false;
            renderReport(resultsEl, report);
          }
        },
        function (err) {
          setBusy(false);
          var reason = (err && err.name === "AbortError")
            ? "DNS lookup timed out after 10 seconds."
            : "Could not reach Cloudflare DoH (" + ((err && err.message) || "network error") + ").";
          setStatus("error", reason + " Check your network or click Load Sample M365 Domain to preview offline.");
        }
      );
    }

    if (form) {
      form.addEventListener("submit", function (evt) {
        evt.preventDefault();
        runLiveCheck();
      });
    }

    if (sampleBtn) {
      sampleBtn.addEventListener("click", runSample);
    }
  }

  /* Export pure helpers for unit/browser inspection without polluting globals */
  window.VergeDocsM365DnsChecker = {
    validateDomain: validateDomain,
    analyzeResponses: analyzeResponses,
    SAMPLE_PRESET: SAMPLE_PRESET
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initDnsChecker);
  } else {
    initDnsChecker();
  }
})();
