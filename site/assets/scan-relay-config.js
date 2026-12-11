/* VergeDocs Scan Relay — Interactive Fleet Diagnostic, RBAC PowerShell & relay.json Generator
 *
 * 100% client-side in browser memory. Zero credentials or tenant IDs transmitted.
 * - Generates least-privilege Exchange Online RBAC PowerShell for BOTH Application Mail.Send
 *   AND Application Mail.ReadWrite (required by Microsoft Graph for >3 MB upload sessions up to 150 MB)
 *   plus Set-Mailbox -MaxSendSize 150MB.
 * - Collects real Enterprise Application Object ID, LAN bind IP (warning on 127.0.0.1), and
 *   actual copier LAN IP/CIDR allowlist entries.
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
      note: "Sharp MX-series copiers do not natively support Entra ID Mail.Send + Mail.ReadWrite client credentials."
    }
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

  function parseAllowedIps(rawText, fleetSize, ownership) {
    var raw = String(rawText == null ? "" : rawText).trim();
    if (raw) {
      var parsed = raw
        .split(/[\r\n,;\s]+/)
        .map(function (item) { return item.trim(); })
        .filter(Boolean);
      if (parsed.length > 0) {
        if (parsed.indexOf("127.0.0.1") === -1) {
          parsed.unshift("127.0.0.1");
        }
        return parsed;
      }
    }
    if (ownership === "msp_clients" || fleetSize === "251+") {
      return ["127.0.0.1", "192.168.10.0/24", "10.20.30.0/24"];
    }
    if (fleetSize === "16-250") {
      return ["127.0.0.1", "192.168.10.0/24"];
    }
    if (fleetSize === "4-15") {
      return ["127.0.0.1", "192.168.10.48/28"];
    }
    return ["127.0.0.1", "192.168.10.51", "192.168.10.52", "192.168.10.53"];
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
        detail: "251+ MFPs or unlimited managed client sites. Multi-tenant sender-domain routing + 30-day secret-expiry alerts."
      };
    }
    if (fleetSize === "16-250" || fleetSize === "16+") {
      return {
        name: "Multi-Site",
        price: "$290 one-time",
        cardId: "tier-msp-5site",
        detail: "Up to 250 MFPs across one organization's branch offices. Native Windows Service & Docker."
      };
    }
    if (fleetSize === "4-15") {
      return {
        name: "Office",
        price: "$149 one-time",
        cardId: "tier-multi-device",
        detail: "Up to 15 MFPs for one office organization with IP allowlist & up to 150 MB upload sessions."
      };
    }
    return {
      name: "Single Site",
      price: "$99 one-time",
      cardId: "tier-single-site",
      detail: "1 office site (up to 3 MFPs). Fits under $100 discretionary card limits — native Windows Service & Docker."
    };
  }

  function buildExchangePowerShell(brandKey, fleetSize, ownership, authMode, cfg) {
    var brand = BRAND_PROFILES[brandKey] || BRAND_PROFILES.ricoh;
    var sender = sanitizeSingleLine(cfg.sender, "scans@contoso-ops.example");
    var domain = sender.indexOf("@") !== -1
      ? sanitizeSingleLine(sender.split("@").slice(1).join("@"), "contoso-ops.example")
      : "contoso-ops.example";
    var appId = sanitizeSingleLine(cfg.appId, "<YOUR-APPLICATION-CLIENT-ID>");
    var objId = sanitizeSingleLine(cfg.objectId, "<YOUR-ENTERPRISE-APP-OBJECT-ID>");

    var scopeNote = (ownership === "msp_clients" || authMode === "msp_multi")
      ? "# Run once per client M365 tenant, then map each client domain under graph.tenant_routes in relay.json"
      : "# Lock BOTH Mail.Send AND Mail.ReadWrite strictly to the single dedicated scanner mailbox (HIPAA/SOC2 least privilege)";

    return [
      "# VergeDocs Scan Relay — Least-Privilege Exchange Online RBAC (Mail.Send + Mail.ReadWrite + 150 MB)",
      "# Fixes 535 5.7.139 (Basic Auth), 550 5.7.68 (RejectDirectSend), and >3 MB Graph 403 ErrorAccessDenied",
      "# Target Fleet: " + brand.name + " (" + fleetSize + " MFPs)",
      scopeNote,
      "",
      "$AdminUpn       = " + psSingleQuote("admin@" + domain),
      "$SenderMailbox  = " + psSingleQuote(sender),
      "$AppId          = " + psSingleQuote(appId) + "   # Entra App Registration -> Application (client) ID",
      "$EnterpriseObjId = " + psSingleQuote(objId) + "   # Entra Enterprise Applications -> Object ID (NOT App Reg Object ID)",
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
      "# 3. Grant BOTH Application Mail.Send AND Application Mail.ReadWrite strictly to that single mailbox",
      "#    (Microsoft Graph strictly requires Mail.ReadWrite for >3 MB upload-session drafts up to 150 MB)",
      "New-ManagementRoleAssignment -Name 'VergeDocs-MailSend-Scoped' `",
      "  -Role 'Application Mail.Send' -App $AppId -CustomResourceScope 'VergeDocs Scanner Mailbox Only'",
      "New-ManagementRoleAssignment -Name 'VergeDocs-MailReadWrite-Scoped' `",
      "  -Role 'Application Mail.ReadWrite' -App $AppId -CustomResourceScope 'VergeDocs Scanner Mailbox Only'",
      "",
      "# 4. Raise Exchange Online mailbox send limit from 35 MB default to 150 MB",
      "Set-Mailbox -Identity $SenderMailbox -MaxSendSize 150MB",
      "",
      "# 5. Verify least-privilege isolation (Allowed = True for $SenderMailbox; False for every employee mailbox)",
      "Test-ServicePrincipalAuthorization -Identity $AppId -Resource $SenderMailbox | Format-Table RoleName, Allowed, ScopeName"
    ].join("\n");
  }

  function buildRelayLanConfig(brandKey, fleetSize, ownership, authMode, cfg) {
    var brand = BRAND_PROFILES[brandKey] || BRAND_PROFILES.ricoh;
    var bindIp = sanitizeSingleLine(cfg.bindIp, "0.0.0.0");
    var sender = sanitizeSingleLine(cfg.sender, "scans@contoso-ops.example");
    var domain = sender.indexOf("@") !== -1
      ? sanitizeSingleLine(sender.split("@").slice(1).join("@"), "contoso-ops.example")
      : "contoso-ops.example";
    var appId = sanitizeSingleLine(cfg.appId, "<YOUR-APPLICATION-CLIENT-ID>");
    var allowedIps = parseAllowedIps(cfg.allowedIps, fleetSize, ownership);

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
        host: bindIp,
        port: brand.port,
        hostname: "vergedocs-scan-relay.local",
        allowed_ips: allowedIps,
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
      tab: "powershell"
    };

    var activeCodeText = "";
    var activeTierCardId = "tier-single-site";

    function render() {
      var brand = BRAND_PROFILES[state.brand] || BRAND_PROFILES.ricoh;
      var tier = getRecommendedTier(state.fleet, state.ownership, state.auth);
      activeTierCardId = tier.cardId;

      var bindIpVal = bindInput ? bindInput.value.trim() : "";
      if (bindWarn) {
        var isLoopback = bindIpVal === "127.0.0.1" || bindIpVal === "::1" || bindIpVal.toLowerCase() === "localhost";
        bindWarn.hidden = !isLoopback;
      }

      var cfg = {
        bindIp: bindIpVal,
        allowedIps: allowedIpsInput ? allowedIpsInput.value.trim() : "",
        sender: senderInput ? senderInput.value.trim() : "",
        appId: appIdInput ? appIdInput.value.trim() : "",
        objectId: objIdInput ? objIdInput.value.trim() : ""
      };

      if (diagTitle) diagTitle.textContent = brand.name + " · Port :" + brand.port + " LAN Relay (up to 150 MB)";
      if (diagPath) diagPath.textContent = "Copier Path: " + brand.uiPath;
      if (diagNote) diagNote.textContent = brand.note;

      if (recTierName) recTierName.textContent = tier.name + " (" + tier.price + ")";
      if (recTierMeta) recTierMeta.textContent = tier.detail;

      if (state.tab === "config") {
        activeCodeText = buildRelayLanConfig(state.brand, state.fleet, state.ownership, state.auth, cfg);
        if (codeTitle) codeTitle.textContent = "LAN Relay Configuration (relay.json — 150 MB ceiling + 30-day secret-expiry alert)";
      } else {
        activeCodeText = buildExchangePowerShell(state.brand, state.fleet, state.ownership, state.auth, cfg);
        if (codeTitle) codeTitle.textContent = "Exchange Online RBAC (Mail.Send + Mail.ReadWrite + 150 MB PowerShell)";
      }

      if (codeMount) codeMount.textContent = activeCodeText;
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

    outTabs.forEach(function (tabBtn) {
      tabBtn.addEventListener("click", function () {
        state.tab = tabBtn.getAttribute("data-w1-scan-tab") || "powershell";
        outTabs.forEach(function (x) {
          var on = x === tabBtn;
          x.classList.toggle("is-active", on);
          x.setAttribute("aria-selected", on ? "true" : "false");
        });
        render();
      });
    });

    [bindInput, allowedIpsInput, senderInput, appIdInput, objIdInput].forEach(function (inp) {
      if (inp) inp.addEventListener("input", render);
    });

    if (copyBtn) {
      copyBtn.addEventListener("click", function () {
        copyTextWithFeedback(activeCodeText, copyBtn, "Copy Snippet");
      });
    }

    if (recTierBtn) {
      recTierBtn.addEventListener("click", function () {
        document.querySelectorAll(".vd-w1-card-highlight").forEach(function (el) {
          el.classList.remove("vd-w1-card-highlight");
        });
        var card = document.getElementById(activeTierCardId);
        if (card) {
          card.classList.add("vd-w1-card-highlight");
          card.scrollIntoView({ behavior: "smooth", block: "center" });
        }
      });
    }

    render();
  }

  window.VergeDocsScanRelayConfig = {
    getRecommendedTier: getRecommendedTier,
    buildExchangePowerShell: buildExchangePowerShell,
    buildRelayLanConfig: buildRelayLanConfig
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initScanRelayGenerator);
  } else {
    initScanRelayGenerator();
  }
})();
