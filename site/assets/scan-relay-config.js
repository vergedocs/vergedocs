/* VergeDocs Scan Relay — Interactive Fleet Diagnostic, Pure Exchange RBAC PowerShell & relay.json Generator
 *
 * 100% client-side in browser memory. Zero credentials or tenant IDs transmitted.
 * - Uses Exchange Online Application RBAC EXCLUSIVELY (NO tenant-wide Entra Graph Mail.Send / Mail.ReadWrite
 *   admin consent, which Microsoft documents as additive and would bypass single-mailbox scoping).
 * - Grants BOTH Application Mail.Send (<=3 MB) AND Application Mail.ReadWrite (>3 MB to 150 MB upload sessions)
 *   scoped strictly to the dedicated scanner mailbox via New-ManagementScope + New-ServicePrincipal +
 *   New-ManagementRoleAssignment, plus Set-Mailbox -MaxSendSize 150MB and 403 out-of-scope verification.
 * - Requires real LAN bind IP and at least one real copier LAN IP/CIDR before emitting production relay.json
 *   (never silently substitutes fabricated example IPs when blank; provides explicit "Load sample lab values").
 * - Routes 1-3 -> Single Site ($99), 4-15 -> Office ($149), 16-250 (single org) -> Multi-Site ($290),
 *   and 251+ devices OR multi-client MSP -> MSP Unlimited ($625).
 *
 * Copyright (c) 2026 VergeDocs. All rights reserved.
 */
(function () {
  "use strict";

  var BRAND_PROFILES = {
    ricoh: {
      name: "Ricoh (MP / IM / Aficio)",
      uiPath: "Web Image Monitor -> Device Management -> Configuration -> Email -> SMTP",
      port: 2525,
      note: "Legacy Ricoh MP C-series units lack OAuth 2.0 and often fail TLS 1.2+ cipher negotiation with Exchange Online."
    },
    canon: {
      name: "Canon (imageRUNNER / ADVANCE)",
      uiPath: "Remote UI -> Settings/Registration -> Function Settings -> Send -> E-Mail/I-Fax Settings",
      port: 2525,
      note: "Canon imageRUNNER units throw error #801 / 535 5.7.139 once Security Defaults or M365 Basic Auth deprecation blocks legacy SMTP AUTH."
    },
    xerox: {
      name: "Xerox (WorkCentre / AltaLink / VersaLink)",
      uiPath: "Embedded Web Server -> Properties -> Connectivity -> Setup -> Email -> SMTP",
      port: 2525,
      note: "Older WorkCentre 78xx/58xx firmware cannot complete Entra ID OAuth 2.0 token refresh."
    },
    brother: {
      name: "Brother (MFC-L / HL-L Series)",
      uiPath: "Web Based Management -> Network -> Protocol -> Send E-mail Server (SMTP)",
      port: 2525,
      note: "Brother desktop MFPs fail M365 SMTP AUTH with 'Authentication Error' / 535 5.7.139 under Security Defaults."
    },
    hp: {
      name: "HP (LaserJet Enterprise / PageWide)",
      uiPath: "Embedded Web Server (EWS) -> Scan/Digital Send -> E-mail Setup -> Outgoing E-mail Servers",
      port: 2525,
      note: "HP FutureSmart 3/4 scanners fail M365 SMTP AUTH when Security Defaults or Conditional Access enforces Modern Auth."
    },
    konica: {
      name: "Konica Minolta (bizhub C-Series)",
      uiPath: "Web Connection -> Network -> Email Setting -> Email TX (SMTP)",
      port: 2525,
      note: "bizhub C224e/C364e/C458 units commonly fail both Basic Auth policies and Exchange TLS 1.2 strict ciphers."
    },
    kyocera: {
      name: "Kyocera (TASKalfa / ECOSYS)",
      uiPath: "Command Center RX -> Function Settings -> E-mail -> SMTP Protocol",
      port: 2525,
      note: "TASKalfa devices return Error 1102 / 535 5.7.139 when Exchange Online blocks legacy SMTP AUTH."
    },
    sharp: {
      name: "Sharp (MX / BP Series)",
      uiPath: "Sharp Web Page -> Network Settings -> Services -> SMTP",
      port: 2525,
      note: "Sharp MX-series copiers do not natively support Entra ID OAuth 2.0 client credentials."
    }
  };

  /* Explicit RFC 5737 TEST-NET-2 lab preview preset — ONLY populated on explicit admin click */
  var SAMPLE_LAB_VALUES = {
    bindIp: "0.0.0.0",
    allowedIps: "198.51.100.51, 198.51.100.0/24",
    sender: "scans@lab.example",
    appId: "00000000-0000-4000-8000-000000000001",
    objectId: "00000000-0000-4000-8000-000000000002"
  };

  function psSingleQuote(str) {
    var clean = String(str == null ? "" : str)
      .replace(/[\r\n\0\u0085\u2028\u2029]+/g, "")
      .replace(/[\u2018\u2019\u201A\u201B]/g, "'")
      .trim();
    return "'" + clean.replace(/'/g, "''") + "'";
  }

  function sanitizeSingleLine(str, fallback) {
    var clean = String(str == null ? "" : str)
      .replace(/[\r\n\0\u0085\u2028\u2029]+/g, "")
      .trim();
    return clean || fallback;
  }

  function isValidIpv4(value) {
    var s = String(value || "").trim();
    var parts = s.split(".");
    if (parts.length !== 4) return false;
    for (var i = 0; i < 4; i++) {
      if (!/^(0|[1-9][0-9]{0,2})$/.test(parts[i])) return false;
      var num = parseInt(parts[i], 10);
      if (isNaN(num) || num < 0 || num > 255) return false;
    }
    return true;
  }

  function isValidIpv4Cidr(value) {
    var s = String(value || "").trim();
    var idx = s.indexOf("/");
    if (idx === -1) return false;
    var ip = s.slice(0, idx);
    var prefixStr = s.slice(idx + 1);
    if (!isValidIpv4(ip)) return false;
    if (!/^[1-9][0-9]?$/.test(prefixStr)) return false;
    var prefix = parseInt(prefixStr, 10);
    return prefix >= 1 && prefix <= 32;
  }

  function isValidIpv6(value) {
    var s = String(value || "").trim();
    if (s.indexOf(":") === -1) return false;
    if (/[^0-9a-fA-F:]/.test(s)) return false;
    var dbl = s.split("::");
    if (dbl.length > 2) return false;
    var groups = s.split(":").filter(function (g) { return g.length > 0; });
    if (dbl.length === 1 && groups.length !== 8) return false;
    if (dbl.length === 2 && groups.length > 7) return false;
    for (var i = 0; i < groups.length; i++) {
      if (!/^[0-9a-fA-F]{1,4}$/.test(groups[i])) return false;
    }
    return true;
  }

  function isValidIpv6Cidr(value) {
    var s = String(value || "").trim();
    var idx = s.indexOf("/");
    if (idx === -1) return false;
    var ip = s.slice(0, idx);
    var prefixStr = s.slice(idx + 1);
    if (!isValidIpv6(ip)) return false;
    if (!/^[1-9][0-9]{0,2}$/.test(prefixStr)) return false;
    var prefix = parseInt(prefixStr, 10);
    return prefix >= 1 && prefix <= 128;
  }

  function isLoopbackToken(value) {
    var s = String(value || "").trim().toLowerCase();
    var host = s.indexOf("/") !== -1 ? s.slice(0, s.indexOf("/")) : s;
    if (host === "localhost" || host === "::1") return true;
    if (isValidIpv4(host) && host.indexOf("127.") === 0) return true;
    return false;
  }

  function parseAllowedIps(rawText) {
    var raw = String(rawText == null ? "" : rawText).trim();
    var result = {
      valid: [],
      nonLoopback: [],
      invalid: []
    };
    if (!raw) return result;

    var tokens = raw
      .split(/[\r\n,;\s]+/)
      .map(function (item) { return item.trim(); })
      .filter(Boolean);

    var seen = {};
    for (var i = 0; i < tokens.length; i++) {
      var tok = tokens[i];
      if (isValidIpv4(tok) || isValidIpv4Cidr(tok) || isValidIpv6(tok) || isValidIpv6Cidr(tok)) {
        if (!seen[tok]) {
          seen[tok] = true;
          result.valid.push(tok);
          if (!isLoopbackToken(tok)) {
            result.nonLoopback.push(tok);
          }
        }
      } else {
        result.invalid.push(tok);
      }
    }
    return result;
  }

  function validateRelayLanInputs(cfg) {
    var safeCfg = cfg || {};
    var bindIp = sanitizeSingleLine(safeCfg.bindIp, "");
    var allowedRaw = sanitizeSingleLine(safeCfg.allowedIps, "");
    var errors = [];
    var isLoopbackBind = false;

    if (!bindIp) {
      errors.push("Enter your relay server's LAN bind IP (0.0.0.0 or the server's static LAN IPv4 address).");
    } else if (isLoopbackToken(bindIp)) {
      isLoopbackBind = true;
      errors.push("Loopback bind IP (" + bindIp + ") only accepts local tests — LAN copiers require 0.0.0.0 or the server's LAN IPv4 address.");
    } else if (!isValidIpv4(bindIp) && !isValidIpv6(bindIp)) {
      errors.push("LAN bind IP '" + bindIp + "' is not a valid IPv4/IPv6 address (use 0.0.0.0 or a static LAN IP like 10.40.12.25).");
    }

    var parsed = parseAllowedIps(allowedRaw);
    if (parsed.invalid.length > 0) {
      errors.push("Invalid copier allowlist entries: " + parsed.invalid.join(", ") + ". Use valid IPv4/IPv6 addresses or CIDRs (e.g., 10.40.12.51 or 10.40.12.0/24).");
    } else if (parsed.nonLoopback.length === 0) {
      errors.push("Enter at least one real copier LAN IP address or printer VLAN CIDR (never leave blank for production).");
    }

    var finalAllowed = [];
    if (errors.length === 0) {
      finalAllowed = parsed.valid.slice();
      if (finalAllowed.indexOf("127.0.0.1") === -1) {
        finalAllowed.unshift("127.0.0.1");
      }
    }

    return {
      valid: errors.length === 0,
      errors: errors,
      isLoopbackBind: isLoopbackBind,
      bindIp: bindIp,
      allowedIps: finalAllowed,
      nonLoopbackCount: parsed.nonLoopback.length
    };
  }

  function getRecommendedTier(fleetSize, ownership, authMode) {
    if (
      ownership === "msp_clients" ||
      fleetSize === "251+" ||
      fleetSize === "msp" ||
      authMode === "msp_multi"
    ) {
      return {
        name: "MSP Unlimited",
        price: "$625 one-time",
        cardId: "tier-msp-unlimited",
        slot: "scan-relay-msp-unlimited-stripe",
        detail: "251+ MFPs or unlimited managed client sites. Multi-tenant sender-domain routing + 30-day secret-expiry alerts."
      };
    }
    if (fleetSize === "16-250" || fleetSize === "16+") {
      return {
        name: "Multi-Site",
        price: "$290 one-time",
        cardId: "tier-msp-5site",
        slot: "scan-relay-msp5-stripe",
        detail: "Up to 250 MFPs across one organization's branch offices. Native Windows Service & Docker."
      };
    }
    if (fleetSize === "4-15") {
      return {
        name: "Office",
        price: "$149 one-time",
        cardId: "tier-multi-device",
        slot: "scan-relay-multi-stripe",
        detail: "Up to 15 MFPs for one office organization with IP allowlist & up to 150 MB upload sessions."
      };
    }
    return {
      name: "Single Site",
      price: "$99 one-time",
      cardId: "tier-single-site",
      slot: "scan-relay-single-stripe",
      detail: "1 office site (up to 3 MFPs). Fits under $100 discretionary card limits — native Windows Service & Docker."
    };
  }

  function buildExchangePowerShell(brandKey, fleetSize, ownership, authMode, cfg) {
    var safeCfg = cfg || {};
    var brand = BRAND_PROFILES[brandKey] || BRAND_PROFILES.ricoh;
    var sender = sanitizeSingleLine(safeCfg.sender, "<YOUR-SCANNER-MAILBOX@yourdomain.com>");
    var domain = sender.indexOf("@") !== -1 && sender.indexOf("<") === -1
      ? sanitizeSingleLine(sender.split("@").slice(1).join("@"), "yourdomain.com")
      : "yourdomain.com";
    var appId = sanitizeSingleLine(safeCfg.appId, "<YOUR-APPLICATION-CLIENT-ID>");
    var objId = sanitizeSingleLine(safeCfg.objectId, "<YOUR-ENTERPRISE-APP-OBJECT-ID>");
    var outOfScope = "employee@" + domain;

    var scopeNote = (ownership === "msp_clients" || authMode === "msp_multi")
      ? "# Run once per client M365 tenant, then map each client domain under graph.tenant_routes in relay.json"
      : "# Pure Exchange Online Application RBAC locked strictly to your single dedicated scanner mailbox (HIPAA/SOC2 least privilege)";

    return [
      "# VergeDocs Scan Relay — Pure Exchange Online Application RBAC (Mail.Send + Mail.ReadWrite + 150 MB)",
      "# Fixes 535 5.7.139 (Basic Auth), 550 5.7.68 (RejectDirectSend), and >3 MB Graph 403 ErrorAccessDenied",
      "# Target Fleet: " + brand.name + " (" + fleetSize + " MFPs)",
      scopeNote,
      "#",
      "# IMPORTANT — DO NOT grant tenant-wide Microsoft Graph Mail.Send or Mail.ReadWrite admin consent in Entra ID!",
      "# Microsoft documents that Entra ID Graph API grants and Exchange Application RBAC are ADDITIVE.",
      "# Granting tenant-wide Graph admin consent in Entra ID exposes EVERY mailbox and defeats this scope.",
      "# Use Exchange Online Application RBAC below EXCLUSIVELY (leave Entra Graph mail permissions unassigned).",
      "",
      "$AdminUpn          = " + psSingleQuote("admin@" + domain),
      "$SenderMailbox     = " + psSingleQuote(sender),
      "$OutOfScopeMailbox = " + psSingleQuote(outOfScope) + "   # Any non-scanner employee mailbox for 403 denial proof",
      "$AppId             = " + psSingleQuote(appId) + "   # Entra App Registration -> Application (client) ID",
      "$EnterpriseObjId   = " + psSingleQuote(objId) + "   # Entra Enterprise Applications -> Object ID (NOT App Reg Object ID)",
      "",
      "Connect-ExchangeOnline -UserPrincipalName $AdminUpn",
      "",
      "# 1. Create a strict Management Scope matching ONLY your dedicated scanner mailbox",
      "$ScopeFilter = \"PrimarySmtpAddress -eq '$($SenderMailbox.Replace(\"'\", \"''\"))'\"",
      "New-ManagementScope -Name 'VergeDocs Scanner Mailbox Only' -RecipientRestrictionFilter $ScopeFilter",
      "",
      "# 2. Register your Entra Enterprise Application Service Principal in Exchange Online",
      "New-ServicePrincipal -AppId $AppId -ObjectId $EnterpriseObjId -DisplayName 'VergeDocs Scan Relay'",
      "",
      "# 3. Assign BOTH Application Mail.Send AND Application Mail.ReadWrite exclusively via Exchange RBAC",
      "#    (Microsoft Graph requires Mail.ReadWrite for >3 MB upload-session drafts up to 150 MB)",
      "New-ManagementRoleAssignment -Name 'VergeDocs-MailSend-Scoped' `",
      "  -Role 'Application Mail.Send' -App $AppId -CustomResourceScope 'VergeDocs Scanner Mailbox Only'",
      "New-ManagementRoleAssignment -Name 'VergeDocs-MailReadWrite-Scoped' `",
      "  -Role 'Application Mail.ReadWrite' -App $AppId -CustomResourceScope 'VergeDocs Scanner Mailbox Only'",
      "",
      "# 4. Raise Exchange Online mailbox send limit from 35 MB default to 150 MB",
      "Set-Mailbox -Identity $SenderMailbox -MaxSendSize 150MB",
      "",
      "# 5. Verify Exchange RBAC authorization (Allowed = True for $SenderMailbox; Allowed = False for $OutOfScopeMailbox)",
      "Test-ServicePrincipalAuthorization -Identity $AppId -Resource $SenderMailbox | Format-Table RoleName, Allowed, ScopeName",
      "Test-ServicePrincipalAuthorization -Identity $AppId -Resource $OutOfScopeMailbox | Format-Table RoleName, Allowed, ScopeName",
      "",
      "# 6. Live Graph verification (after 15-60 min RBAC propagation): prove scoped delivery & 403 AccessDenied out-of-scope",
      "$TenantId     = '<YOUR-DIRECTORY-TENANT-ID>'",
      "$ClientSecret = '<YOUR-CLIENT-SECRET-VALUE>'",
      "$Tok = (Invoke-RestMethod -Method Post -Uri \"https://login.microsoftonline.com/$TenantId/oauth2/v2.0/token\" -Body @{",
      "  client_id = $AppId; client_secret = $ClientSecret; scope = 'https://graph.microsoft.com/.default'; grant_type = 'client_credentials'",
      "}).access_token",
      "$Hdr = @{ Authorization = \"Bearer $Tok\"; 'Content-Type' = 'application/json' }",
      "# Scoped mailbox: draft creation succeeds (proves >3 MB upload-session path), then cleans up test draft",
      "$Draft = Invoke-RestMethod -Method Post -Uri \"https://graph.microsoft.com/v1.0/users/$SenderMailbox/messages\" -Headers $Hdr -Body (@{ subject = 'VergeDocs RBAC Self-Test' } | ConvertTo-Json)",
      "Invoke-RestMethod -Method Delete -Uri \"https://graph.microsoft.com/v1.0/users/$SenderMailbox/messages/$($Draft.id)\" -Headers $Hdr",
      "Write-Host 'PASS: Scoped scanner mailbox authorized for Graph mail + upload sessions.'",
      "# Out-of-scope mailbox: MUST fail with HTTP 403 AccessDenied (if 200 OK, revoke tenant-wide Graph consent in Entra ID!)",
      "try {",
      "  Invoke-RestMethod -Method Get -Uri \"https://graph.microsoft.com/v1.0/users/$OutOfScopeMailbox/messages?`$top=1\" -Headers $Hdr | Out-Null",
      "  Write-Error 'FAIL: Out-of-scope mailbox succeeded! Remove tenant-wide Graph Mail.Send/Mail.ReadWrite admin consent in Entra ID.'",
      "} catch {",
      "  if ($_.Exception.Response.StatusCode.value__ -eq 403) { Write-Host 'PASS: Out-of-scope mailbox returned 403 AccessDenied.' } else { throw }",
      "}"
    ].join("\n");
  }

  function buildRelayLanConfig(brandKey, fleetSize, ownership, authMode, cfg) {
    var safeCfg = cfg || {};
    var validation = validateRelayLanInputs(safeCfg);
    if (!validation.valid) {
      return null;
    }

    var brand = BRAND_PROFILES[brandKey] || BRAND_PROFILES.ricoh;
    var sender = sanitizeSingleLine(safeCfg.sender, "<YOUR-SCANNER-MAILBOX@yourdomain.com>");
    var domain = sender.indexOf("@") !== -1 && sender.indexOf("<") === -1
      ? sanitizeSingleLine(sender.split("@").slice(1).join("@"), "yourdomain.com")
      : "yourdomain.com";
    var appId = sanitizeSingleLine(safeCfg.appId, "<YOUR-APPLICATION-CLIENT-ID>");

    var graphBlock = {
      tenant_id: "<SET-VIA-VERGEDOCS_TENANT_ID-ENV-OR-PASTE>",
      client_id: appId,
      client_secret: "<SET-VIA-VERGEDOCS_CLIENT_SECRET-ENV-VAR>",
      default_sender: sender,
      force_default_sender: true,
      save_to_sent_items: false,
      inline_attachment_limit_bytes: 3145728,
      max_attachment_bytes: 157286400,
      secret_expires_at: "2027-06-30",
      secret_expiry_warn_days: 30,
      alert_webhook_url: ""
    };

    if (ownership === "msp_clients" || authMode === "msp_multi") {
      graphBlock.tenant_routes = {};
      graphBlock.tenant_routes[domain] = {
        tenant_id: "<CLIENT-A-TENANT-ID>",
        client_id: appId,
        client_secret: "<CLIENT-A-SECRET>",
        default_sender: sender,
        force_default_sender: true,
        secret_expires_at: "2027-06-30"
      };
    } else {
      graphBlock.tenant_routes = {};
    }

    var relayConfig = {
      smtp: {
        host: validation.bindIp,
        port: brand.port,
        hostname: "vergedocs-scan-relay.local",
        allowed_ips: validation.allowedIps,
        max_message_bytes: 157286400
      },
      graph: graphBlock,
      admin: {
        enabled: true,
        host: "127.0.0.1",
        port: 8090
      },
      license_key: ""
    };

    return JSON.stringify(relayConfig, null, 2);
  }

  function copyTextWithFeedback(text, btn, defaultLabel) {
    if (!text) return;
    var done = function () {
      btn.textContent = "Copied";
      setTimeout(function () { btn.textContent = defaultLabel; }, 1600);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done).catch(function () {
        fallbackCopy(text, done);
      });
    } else {
      fallbackCopy(text, done);
    }
  }

  function fallbackCopy(text, cb) {
    var ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); } catch (_) {}
    document.body.removeChild(ta);
    if (cb) cb();
  }

  function initScanRelayGenerator() {
    var root = document.querySelector("[data-w1-scan]");
    if (!root) return;

    var brandSel = root.querySelector("[data-w1-brand]");
    var authSel = root.querySelector("[data-w1-auth]");
    var ownershipSel = root.querySelector("[data-w1-ownership]");
    var fleetBtns = root.querySelectorAll("[data-w1-fleet]");
    var bindInput = root.querySelector("[data-w1-bind-ip]");
    var allowedIpsInput = root.querySelector("[data-w1-allowed-ips]");
    var senderInput = root.querySelector("[data-w1-sender]");
    var appIdInput = root.querySelector("[data-w1-appid]");
    var objIdInput = root.querySelector("[data-w1-objid]");
    var bindWarn = root.querySelector("[data-w1-bind-warn]");
    var netValidationEl = root.querySelector("[data-w1-net-validation]");
    var sampleBannerEl = root.querySelector("[data-w1-sample-banner]");
    var loadSampleBtn = root.querySelector("[data-w1-load-sample]");
    var clearInputsBtn = root.querySelector("[data-w1-clear-inputs]");

    var diagTitle = root.querySelector("[data-w1-diag-title]");
    var diagPath = root.querySelector("[data-w1-diag-path]");
    var diagNote = root.querySelector("[data-w1-diag-note]");
    var recTierName = root.querySelector("[data-w1-rec-name]");
    var recTierMeta = root.querySelector("[data-w1-rec-meta]");
    var recTierBtn = root.querySelector("[data-w1-rec-btn]");

    var outTabs = root.querySelectorAll("[data-w1-scan-tab]");
    var codeTitle = root.querySelector("[data-w1-code-title]");
    var codeMount = root.querySelector("[data-w1-code-out]");
    var copyBtn = root.querySelector("[data-w1-copy-btn]");

    var state = {
      brand: (brandSel && brandSel.value) || "ricoh",
      fleet: "1-3",
      ownership: (ownershipSel && ownershipSel.value) || "single_org",
      auth: (authSel && authSel.value) || "app_rbac",
      tab: "powershell",
      sampleLoaded: false
    };

    var activeCodeText = "";
    var canCopyActive = true;

    function render() {
      var brand = BRAND_PROFILES[state.brand] || BRAND_PROFILES.ricoh;
      var tier = getRecommendedTier(state.fleet, state.ownership, state.auth);
      if (recTierBtn) {
        var label = "Get " + tier.name + " (" + tier.price + ")";
        recTierBtn.setAttribute("data-checkout-slot", tier.slot);
        recTierBtn.setAttribute("data-product-name", "VergeDocs Scan Relay — " + tier.name);
        recTierBtn.setAttribute("data-product-price", tier.price);
        recTierBtn.setAttribute("data-original-label", label);
        recTierBtn.textContent = label;
        if (window.VergeDocsSyncCheckoutSlots) window.VergeDocsSyncCheckoutSlots(root);
      }

      var cfg = {
        bindIp: bindInput ? bindInput.value.trim() : "",
        allowedIps: allowedIpsInput ? allowedIpsInput.value.trim() : "",
        sender: senderInput ? senderInput.value.trim() : "",
        appId: appIdInput ? appIdInput.value.trim() : "",
        objectId: objIdInput ? objIdInput.value.trim() : ""
      };

      var validation = validateRelayLanInputs(cfg);

      if (bindWarn) {
        bindWarn.hidden = !validation.isLoopbackBind;
      }

      if (sampleBannerEl) {
        sampleBannerEl.hidden = !state.sampleLoaded;
      }

      if (netValidationEl) {
        var showPrompt = !validation.valid && (state.tab === "config" || cfg.bindIp !== "" || cfg.allowedIps !== "");
        netValidationEl.hidden = !showPrompt;
        if (showPrompt) {
          netValidationEl.textContent = "Production relay.json requires real LAN values: " + validation.errors.join(" ") + " Or click 'Load sample lab values' to preview.";
        } else {
          netValidationEl.textContent = "";
        }
      }

      if (diagTitle) diagTitle.textContent = brand.name + " · Port :" + brand.port + " LAN Relay (up to 150 MB)";
      if (diagPath) diagPath.textContent = "Copier Path: " + brand.uiPath;
      if (diagNote) diagNote.textContent = brand.note;

      if (recTierName) recTierName.textContent = tier.name + " (" + tier.price + ")";
      if (recTierMeta) recTierMeta.textContent = tier.detail;

      if (state.tab === "config") {
        var jsonConfig = buildRelayLanConfig(state.brand, state.fleet, state.ownership, state.auth, cfg);
        if (jsonConfig) {
          activeCodeText = jsonConfig;
          canCopyActive = true;
          if (codeTitle) {
            codeTitle.textContent = state.sampleLoaded
              ? "LAN Relay Preview (relay.json — SAMPLE LAB VALUES ONLY, replace before production)"
              : "LAN Relay Configuration (relay.json — 150 MB ceiling + 30-day secret-expiry alert)";
          }
        } else {
          activeCodeText = [
            "/* Production relay.json withheld until required LAN network fields are provided.",
            " *",
            " * Missing or invalid fields:",
            validation.errors.map(function (err) { return " * - " + err; }).join("\n"),
            " *",
            " * Enter your actual LAN Bind IP and Allowed Copier IP/CIDR above,",
            " * or click 'Load sample lab values' to inspect a lab preview.",
            " */"
          ].join("\n");
          canCopyActive = false;
          if (codeTitle) {
            codeTitle.textContent = "LAN Relay Configuration — Enter real LAN Bind IP & Copier Allowlist to generate";
          }
        }
      } else {
        activeCodeText = buildExchangePowerShell(state.brand, state.fleet, state.ownership, state.auth, cfg);
        canCopyActive = true;
        if (codeTitle) codeTitle.textContent = "Pure Exchange Online Application RBAC (Mail.Send + Mail.ReadWrite + 150 MB + 403 Proof)";
      }

      if (codeMount) codeMount.textContent = activeCodeText;
      if (copyBtn) {
        copyBtn.disabled = !canCopyActive;
        copyBtn.setAttribute("aria-disabled", canCopyActive ? "false" : "true");
      }
    }

    if (brandSel) {
      brandSel.addEventListener("change", function () {
        state.brand = brandSel.value;
        render();
      });
    }

    if (ownershipSel) {
      ownershipSel.addEventListener("change", function () {
        state.ownership = ownershipSel.value;
        render();
      });
    }

    if (authSel) {
      authSel.addEventListener("change", function () {
        state.auth = authSel.value;
        if (state.auth === "msp_multi" && ownershipSel) {
          ownershipSel.value = "msp_clients";
          state.ownership = "msp_clients";
        }
        render();
      });
    }

    fleetBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        state.fleet = btn.getAttribute("data-w1-fleet") || "1-3";
        fleetBtns.forEach(function (x) {
          var on = x === btn;
          x.classList.toggle("is-active", on);
          x.setAttribute("aria-pressed", on ? "true" : "false");
        });
        render();
      });
    });

    var advancedDetails = root.querySelector("details.vd-w1-advanced");
    outTabs.forEach(function (tabBtn) {
      tabBtn.addEventListener("click", function () {
        state.tab = tabBtn.getAttribute("data-w1-scan-tab") || "powershell";
        if (state.tab === "config" && advancedDetails) {
          advancedDetails.open = true;
        }
        outTabs.forEach(function (x) {
          var on = x === tabBtn;
          x.classList.toggle("is-active", on);
          x.setAttribute("aria-selected", on ? "true" : "false");
        });
        render();
      });
    });

    [bindInput, allowedIpsInput, senderInput, appIdInput, objIdInput].forEach(function (inp) {
      if (inp) {
        inp.addEventListener("input", function () {
          state.sampleLoaded = false;
          render();
        });
      }
    });

    if (loadSampleBtn) {
      loadSampleBtn.addEventListener("click", function () {
        if (bindInput) bindInput.value = SAMPLE_LAB_VALUES.bindIp;
        if (allowedIpsInput) allowedIpsInput.value = SAMPLE_LAB_VALUES.allowedIps;
        if (senderInput) senderInput.value = SAMPLE_LAB_VALUES.sender;
        if (appIdInput) appIdInput.value = SAMPLE_LAB_VALUES.appId;
        if (objIdInput) objIdInput.value = SAMPLE_LAB_VALUES.objectId;
        state.sampleLoaded = true;
        render();
      });
    }

    if (clearInputsBtn) {
      clearInputsBtn.addEventListener("click", function () {
        if (bindInput) bindInput.value = "";
        if (allowedIpsInput) allowedIpsInput.value = "";
        if (senderInput) senderInput.value = "";
        if (appIdInput) appIdInput.value = "";
        if (objIdInput) objIdInput.value = "";
        state.sampleLoaded = false;
        render();
      });
    }

    if (copyBtn) {
      copyBtn.addEventListener("click", function () {
        if (!canCopyActive) return;
        copyTextWithFeedback(activeCodeText, copyBtn, "Copy Snippet");
      });
    }

    render();
  }

  window.VergeDocsScanRelayConfig = {
    SAMPLE_LAB_VALUES: SAMPLE_LAB_VALUES,
    getRecommendedTier: getRecommendedTier,
    parseAllowedIps: parseAllowedIps,
    validateRelayLanInputs: validateRelayLanInputs,
    buildExchangePowerShell: buildExchangePowerShell,
    buildRelayLanConfig: buildRelayLanConfig
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initScanRelayGenerator);
  } else {
    initScanRelayGenerator();
  }
})();
