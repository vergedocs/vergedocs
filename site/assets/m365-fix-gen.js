/* VergeDocs — M365 535 5.7.139 & 550 5.7.68 Copier Remediation + PowerShell Generator
 * 100% Client-Side Generator · Zero Network Calls
 * © 2026 VergeDocs — https://vergedocs.com
 */

(function () {
  "use strict";

  var COPIER_BRANDS = {
    ricoh: {
      name: "Ricoh (IM / MP / Aficio)",
      portal: "Web Image Monitor (http://<copier-ip>)",
      menuPath: "Device Management -> Configuration -> E-mail -> SMTP",
      notes: "Older MP C-series and Aficio units lack native Entra OAuth 2.0 and fail TLS 1.2 cipher negotiation on smtp.office365.com. Keep SMTP Auth OFF on LAN port 2525 and restrict relay access to this copier's static LAN IP.",
      maxSizeField: "Max. E-mail Size -> Set to 0 (Unlimited) or 25600 KB (25 MB)"
    },
    canon: {
      name: "Canon (imageRUNNER / ADVANCE)",
      portal: "Remote UI (https://<copier-ip>:8443)",
      menuPath: "Settings/Registration -> Function Settings -> Send -> E-Mail/I-Fax Settings",
      notes: "imageRUNNER ADVANCE Gen 2/3 devices drop Basic Auth after M365 Dec 2026 enforcement. Clear POP-before-SMTP and SMTP Authentication checkboxes when routing to your local LAN Scan Relay.",
      maxSizeField: "Maximum Data Size for Sending -> 25 MB (Graph Upload Sessions handle >3 MB)"
    },
    brother: {
      name: "Brother (MFC-L / HL-L / DCP)",
      portal: "Brother Embedded Web Server (http://<printer-ip>)",
      menuPath: "Network -> Protocol -> Send E-mail Server (SMTP) -> Advanced Settings",
      notes: "Brother MFC-L units reject TLS 1.2+ renegotiation on older firmware and cannot do modern OAuth 2.0. Set Server Authentication Method to None on isolated LAN port 2525.",
      maxSizeField: "E-mail Attachment Size Limit -> Unlimited (Relay splits Graph payload cleanly)"
    },
    hp: {
      name: "HP (LaserJet Enterprise / PageWide)",
      portal: "HP Embedded Web Server / EWS (https://<printer-ip>)",
      menuPath: "Scan/Digital Send -> E-mail Setup -> Outgoing E-mail Servers (SMTP)",
      notes: "FutureSmart 3/4/5 devices allow custom SMTP ports cleanly. Create a single LAN server entry pointing to your Scan Relay host on port 2525 with 'Server does not require authentication' enabled.",
      maxSizeField: "Maximum Attachment Size -> 25 MB (Enable Split E-mails OFF for unified PDFs)"
    },
    xerox: {
      name: "Xerox (AltaLink / VersaLink / WorkCentre)",
      portal: "Xerox Embedded Web Server / CentreWare IS (https://<copier-ip>)",
      menuPath: "Connectivity -> SMTP -> Server / Connection Encryption",
      notes: "WorkCentre 78xx/79xx and older AltaLink units frequently hit 451 5.7.3 STARTTLS or 535 5.7.139. Set SMTP Authentication to None and Connection Encryption to None strictly on the local LAN hop.",
      maxSizeField: "Maximum Message Size -> 25000 KB (25 MB)"
    },
    konica: {
      name: "Konica Minolta (bizhub C-Series)",
      portal: "PageScope Web Connection (http://<copier-ip>)",
      menuPath: "Network -> E-mail Setting -> E-mail TX (SMTP)",
      notes: "bizhub C258/C308/C368/C458 units require firmware/Web Connection login as Administrator. Disable 'SMTP over SSL/TLS' and 'SMTP Authentication' for the LAN-only relay target on port 2525.",
      maxSizeField: "Max. E-mail Size -> 25 MB (Disable Binary Division)"
    },
    kyocera: {
      name: "Kyocera (TASKalfa / ECOSYS)",
      portal: "Command Center RX (https://<copier-ip>)",
      menuPath: "Function Settings -> E-mail -> SMTP Settings",
      notes: "TASKalfa and ECOSYS fleets often default to port 25 with Direct Send, which now bounces with 550 5.7.68. Switch SMTP Server Name to your local LAN relay IP and Port to 2525.",
      maxSizeField: "E-mail Size Limit -> 0 (No Limit) or 25600 KB"
    },
    sharp: {
      name: "Sharp (MX / BP Series)",
      portal: "Sharp Embedded Web Server (http://<copier-ip>)",
      menuPath: "System Settings -> Network Settings -> Services -> SMTP",
      notes: "Sharp MX-M and MX-3070/4070 units require an admin reboot or NIC apply after changing SMTP port to 2525. Verify Reply-To / Sender matches your licensed M365 mailbox.",
      maxSizeField: "Maximum Attachment Size -> 25 MB"
    },
    toshiba: {
      name: "Toshiba (e-STUDIO Series)",
      portal: "TopAccess Web Portal (http://<copier-ip>)",
      menuPath: "Administration -> Setup -> Network -> SMTP Client",
      notes: "e-STUDIO 2515AC/3515AC/4515AC devices fail M365 SMTP AUTH under Security Defaults. Set 'Enable SSL' to Disable and 'Authentication' to Disable on the internal LAN relay hop.",
      maxSizeField: "Maximum E-mail Size -> 25 MB"
    },
    lexmark: {
      name: "Lexmark (MX / CX / XM Series)",
      portal: "Lexmark Embedded Web Server (https://<printer-ip>)",
      menuPath: "Settings -> E-mail -> E-mail Setup -> Primary SMTP Gateway",
      notes: "Lexmark EWS exposes separate Primary SMTP Gateway and Port fields. Set Device-Initiated E-mail to 'Use Device SMTP Credentials: None' when targeting LAN IP-allowlisted Scan Relay.",
      maxSizeField: "Maximum E-mail Size -> 25600 KB"
    },
    epson: {
      name: "Epson (WorkForce Enterprise / Pro)",
      portal: "Epson Web Config (https://<printer-ip>)",
      menuPath: "Network -> Email Server -> Basic (Authentication / Server Address)",
      notes: "Epson WorkForce Pro / Enterprise models include a built-in Connection Check button right inside Web Config. Point Server Address to your local Scan Relay LAN IP on port 2525 and run Connection Check.",
      maxSizeField: "Max Attachment Size -> 25 MB"
    },
    dell: {
      name: "Dell (H825cdw)",
      portal: "Dell Printer Configuration Web Tool",
      menuPath: "Print Server Settings -> E-Mail Server",
      port: 5025,
      notes: "The H825cdw rejects port 2525. Set the gateway and relay listener to 5025 and reload the page to confirm the saved port.",
      maxSizeField: "Check the message size limit and test a multi-page scan."
    },
    fujifilm: {
      name: "FUJIFILM (Apeos)",
      portal: "Internet Services",
      menuPath: "Network -> Network Settings -> Protocols -> SMTP",
      notes: "Enable Port (Send Email) on the Apeos controller and follow any restart prompt before testing.",
      maxSizeField: "Check the Email service size limit against a sample color scan."
    },
    fujitsu: {
      name: "PFU / Fujitsu (N7100E)",
      portal: "N7100 Admin Tool",
      menuPath: "Scanner Settings -> e-Mail -> SMTP Server",
      notes: "Confirm the scanner submits mail directly. A PaperStream workflow may send from a separate workstation.",
      maxSizeField: "Check the e-Mail settings and test the same scan profile users will run."
    },
    lanier: {
      name: "Savin / Lanier / Gestetner (Ricoh OEM)",
      portal: "Web Image Monitor",
      menuPath: "Device Management -> Configuration -> E-mail",
      notes: "Match the Web Image Monitor layout to the controller. Verify the sender address and reserved IP after restoring a configuration.",
      maxSizeField: "Check Max. E-mail Size on the installed controller."
    },
    oki: {
      name: "OKI (MC Series)",
      portal: "OKI Web Page",
      menuPath: "Admin Setup -> Network -> Mail Server",
      notes: "Confirm the Device E-mail Address is set and check the outgoing SMTP settings on the MC panel.",
      maxSizeField: "Check the outgoing mail size limit and send a test from Scan To E-mail."
    },
    panasonic: {
      name: "Panasonic (KX-MB / DP-MB)",
      portal: "Device web browser",
      menuPath: "Device Configuration -> E-MAIL FEATURE",
      port: 25,
      notes: "Choose a scan destination that uses the email server. Use the LAN port 25 example only if the device supports it and local policy permits it.",
      maxSizeField: "Check the model's email size limit and test a registered scan destination."
    },
    riso: {
      name: "RISO (ComColor)",
      portal: "RISO Console",
      menuPath: "Admin Menu -> Mail Setting",
      notes: "Run Communication Test in Mail Setting. If only larger jobs fail, compare their encoded size with Mail Capacity.",
      maxSizeField: "Check Mail Capacity in Mail Setting before sending a multi-page scan."
    }
  };

  var ERROR_PROFILES = {
    "535": {
      code: "535 5.7.139",
      badge: "Basic Auth Disabled",
      title: "535 5.7.139 Authentication unsuccessful (SMTP Basic Auth blocked)",
      summary: "Microsoft 365 rejected username/password SMTP AUTH on port 587 because Security Defaults, Conditional Access, or the tenant-wide SMTP AUTH sunset is active. Do NOT disable MFA or re-enable Basic Auth — bridge local LAN SMTP to Microsoft Graph OAuth 2.0 instead.",
      checkFocus: "Checks tenant SmtpClientAuthenticationDisabled, per-mailbox SmtpClientAuthenticationDisabled, and port 587/443 reachability."
    },
    "550": {
      code: "550 5.7.68",
      badge: "RejectDirectSend Active",
      title: "550 5.7.68 TenantInboundAttribution; Direct Send not allowed",
      summary: "Exchange Online rejected unauthenticated Direct Send to *.mail.protection.outlook.com on port 25 because RejectDirectSend is enabled (or the office WAN IP lacks an inbound connector / SPF match). Moving scans to local LAN SMTP -> Graph OAuth 2.0 over HTTPS 443 eliminates port 25 and static IP dependencies completely.",
      checkFocus: "Checks OrganizationConfig RejectDirectSend, InboundConnector IP/TLS scoping, and MX/port 25 attribution."
    },
    "451": {
      code: "451 5.7.3",
      badge: "TLS 1.2 / STARTTLS Mismatch",
      title: "451 5.7.3 STARTTLS is required to send mail (Legacy TLS 1.0/1.1 firmware)",
      summary: "Exchange Online dropped the copier's SMTP handshake because older MFP firmware only negotiates TLS 1.0/1.1 or weak RC4/CBC ciphers rejected by Microsoft 365. A local LAN relay terminates plain LAN SMTP on port 2525 (IP-allowlisted) and handles modern TLS 1.3 + OAuth 2.0 upstream to Microsoft Graph.",
      checkFocus: "Checks TLS 1.2 endpoint connectivity, InboundConnector TlsSenderCertificateName, and legacy SMTP AUTH flags."
    },
    "hve": {
      code: "HVE Limit",
      badge: "10 MB / Internal-Only Cap",
      title: "Microsoft HVE 10 MB Attachment Cap & 2,000 External / Internal Ceiling",
      summary: "Microsoft Entra High Volume Email (HVE) caps messages at 10 MB, blocks external recipients (clients, vendors, patients), and requires Azure billing. A local LAN SMTP-to-Graph relay delivers to internal AND external recipients and uses Microsoft Graph upload sessions for large multi-page color scans.",
      checkFocus: "Audits current mailbox send limits, TransportConfig MaxSendSize, and confirms Graph HTTPS 443 readiness."
    }
  };

  function escHtml(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function sanitizeDomain(raw) {
    var s = String(raw || "").trim().toLowerCase()
      .replace(/^https?:\/\//, "")
      .replace(/\/.*$/, "")
      .replace(/[^a-z0-9.-]/g, "");
    return s || "contoso-ops.example";
  }

  function sanitizeEmail(raw, fallbackDomain) {
    var s = String(raw || "").trim().replace(/[^a-zA-Z0-9._%+-@]/g, "");
    if (!s || s.indexOf("@") === -1) {
      return "scans@" + fallbackDomain;
    }
    return s;
  }

  function buildPowerShell(brandKey, errKey, domain, sender) {
    var brand = COPIER_BRANDS[brandKey] || COPIER_BRANDS.ricoh;
    var err = ERROR_PROFILES[errKey] || ERROR_PROFILES["535"];
    var mxHost = domain.replace(/\./g, "-") + ".mail.protection.outlook.com";

    var lines = [
      "# =============================================================================",
      "# VergeDocs M365 Copier Remediation Diagnostic (100% READ-ONLY)",
      "# Copier Brand:    " + brand.name,
      "# Target Blocker:  " + err.code + " — " + err.badge,
      "# Tenant Domain:   " + domain,
      "# Scanner Mailbox: " + sender,
      "# Safety:          Read-only Get-* and Test-NetConnection checks only.",
      "# =============================================================================",
      "",
      "# 1. Connect to Exchange Online (requires ExchangeOnlineManagement v3+)",
      "Import-Module ExchangeOnlineManagement",
      "Connect-ExchangeOnline -ShowBanner:$false",
      "",
      "$TenantDomain   = '" + domain + "'",
      "$ScannerMailbox = '" + sender + "'",
      "",
      "# 2. Inspect Tenant SMTP AUTH & Direct Send Enforcement (Read-Only)",
      "Write-Host '--- [1/4] Tenant Transport & RejectDirectSend Posture ---' -ForegroundColor Cyan",
      "Get-TransportConfig | Select-Object SmtpClientAuthenticationDisabled, MaxSendSize, MaxReceiveSize | Format-List",
      "Get-OrganizationConfig | Select-Object Name, RejectDirectSend, MailTipsAllTipsEnabled | Format-List",
      ""
    ];

    if (errKey === "535") {
      lines.push(
        "# 3. Inspect Scanner Mailbox SMTP AUTH Override (535 5.7.139 Check)",
        "Write-Host '--- [2/4] Scanner Mailbox CAS / SMTP AUTH Status ---' -ForegroundColor Cyan",
        "Get-CASMailbox -Identity $ScannerMailbox | Select-Object DisplayName, PrimarySmtpAddress, SmtpClientAuthenticationDisabled | Format-List"
      );
    } else if (errKey === "550") {
      lines.push(
        "# 3. Inspect Inbound Connectors & Direct Send Attribution (550 5.7.68 Check)",
        "Write-Host '--- [2/4] Exchange Online Inbound Connectors ---' -ForegroundColor Cyan",
        "Get-InboundConnector | Select-Object Name, Enabled, ConnectorType, SenderIPAddresses, RestrictDomainsToIPAddresses, RequireTls | Format-Table -AutoSize"
      );
    } else if (errKey === "451") {
      lines.push(
        "# 3. Inspect TLS Connector Requirements & Mailbox Posture (451 5.7.3 Check)",
        "Write-Host '--- [2/4] Connector TLS & Mailbox Settings ---' -ForegroundColor Cyan",
        "Get-InboundConnector | Select-Object Name, Enabled, RequireTls, TlsSenderCertificateName | Format-Table -AutoSize",
        "Get-CASMailbox -Identity $ScannerMailbox | Select-Object PrimarySmtpAddress, SmtpClientAuthenticationDisabled | Format-List"
      );
    } else {
      lines.push(
        "# 3. Inspect Mailbox Message Size Limits vs. HVE 10 MB Cap (Read-Only)",
        "Write-Host '--- [2/4] Mailbox MaxSendSize & HVE Comparison ---' -ForegroundColor Cyan",
        "Get-Mailbox -Identity $ScannerMailbox | Select-Object DisplayName, PrimarySmtpAddress, MaxSendSize, RecipientLimits | Format-List"
      );
    }

    lines.push(
      "",
      "# 4. Inspect Accepted Domain & Outbound Network Paths (Read-Only)",
      "Write-Host '--- [3/4] Accepted Domain & Graph / SMTP Reachability ---' -ForegroundColor Cyan",
      "Get-AcceptedDomain -Identity $TenantDomain -ErrorAction SilentlyContinue | Select-Object DomainName, DomainType, Default | Format-Table -AutoSize",
      "Test-NetConnection -ComputerName 'graph.microsoft.com' -Port 443 | Select-Object ComputerName, RemotePort, TcpTestSucceeded",
      "Test-NetConnection -ComputerName '" + mxHost + "' -Port 25 | Select-Object ComputerName, RemotePort, TcpTestSucceeded",
      "",
      "# 5. Recommended Zero-Weakening Remediation (VergeDocs Scan Relay LAN -> Graph)",
      "#    Keep Security Defaults, MFA, and RejectDirectSend = $true ENABLED.",
      "#    Point your " + brand.name + " SMTP server to LAN Relay IP on port " + (brand.port || 2525) + ".",
      "#    Optional: Scope Entra App Mail.Send strictly to $ScannerMailbox via RBAC:",
      "#    New-ManagementScope -Name 'VergeDocs-ScanRelay-Scope' -RecipientRestrictionFilter \"PrimarySmtpAddress -eq '" + sender + "'\"",
      "#    New-ManagementRoleAssignment -App '<Entra-App-Client-ID>' -Role 'Application Mail.Send' -CustomResourceScope 'VergeDocs-ScanRelay-Scope'",
      "",
      "Write-Host '--- [4/4] Diagnostic Complete (Zero Tenant Changes Made) ---' -ForegroundColor Green",
      "Disconnect-ExchangeOnline -Confirm:$false"
    );

    return lines.join("\n");
  }

  function buildChecklist(brandKey, errKey, domain, sender) {
    var brand = COPIER_BRANDS[brandKey] || COPIER_BRANDS.ricoh;
    var err = ERROR_PROFILES[errKey] || ERROR_PROFILES["535"];

    return [
      {
        id: "portal",
        label: "Open " + brand.name + " Admin Web UI",
        value: brand.portal + "  ->  " + brand.menuPath,
        note: "Sign in with the copier's local administrator credentials on your office LAN."
      },
      {
        id: "server",
        label: "Set Primary SMTP Server Address to Local LAN Relay Host",
        value: "SMTP Server: 192.168.10.25 (replace with your local Scan Relay server LAN IP)",
        note: "Replaces smtp.office365.com or " + domain.replace(/\./g, "-") + ".mail.protection.outlook.com so " + err.code + " never triggers."
      },
      {
        id: "port",
        label: "Configure LAN SMTP Port & Encryption",
        value: "SMTP Port: " + (brand.port || 2525) + "  |  Match the relay listener's encryption settings.",
        note: "Only use unencrypted SMTP on an isolated LAN where policy permits it. Keep TLS enabled where required."
      },
      {
        id: "auth",
        label: "Disable Legacy Copier SMTP Basic Authentication",
        value: "SMTP Auth: None / Disabled  |  Enforce Copier Static IP in Scan Relay Allowlist",
        note: "Removes stored M365 passwords from the copier NVRAM while keeping Security Defaults & MFA ON."
      },
      {
        id: "from",
        label: "Set Device From / Reply-To Address",
        value: "From Address: " + sender,
        note: "Must match the Entra RBAC-scoped M365 mailbox authorized for Mail.Send."
      },
      {
        id: "size",
        label: "Verify Attachment Size & Run Test Scan",
        value: brand.maxSizeField,
        note: "Send a 2-page PDF test scan to an internal AND external email address to confirm clean delivery."
      }
    ];
  }

  function initFixGenerator() {
    var root = document.querySelector("[data-m365-fix-gen]");
    if (!root) return;

    var brandSel = root.querySelector("[data-fix-brand]");
    var requestedBrand = (new URLSearchParams(window.location.search).get("brand") || "").trim().toLowerCase();
    if (requestedBrand === "pfu") requestedBrand = "fujitsu";
    if (requestedBrand === "savin" || requestedBrand === "gestetner") requestedBrand = "lanier";
    if (requestedBrand === "konica-minolta") requestedBrand = "konica";
    if (Object.prototype.hasOwnProperty.call(COPIER_BRANDS, requestedBrand)) {
      brandSel.value = requestedBrand;
    }

    var errorSel = root.querySelector("[data-fix-error]");
    var domainInput = root.querySelector("[data-fix-domain]");
    var senderInput = root.querySelector("[data-fix-sender]");

    var diagTitle = root.querySelector("[data-fix-diag-title]");
    var diagBadge = root.querySelector("[data-fix-diag-badge]");
    var diagCopy = root.querySelector("[data-fix-diag-copy]");

    var tabBtns = root.querySelectorAll("[data-fix-tab]");
    var panels = root.querySelectorAll("[data-fix-panel]");

    var psTitle = root.querySelector("[data-fix-ps-title]");
    var psOut = root.querySelector("[data-fix-ps-out]");
    var copyPsBtn = root.querySelector("[data-fix-copy-ps]");
    var downloadPsBtn = root.querySelector("[data-fix-download-ps]");

    var portalTitle = root.querySelector("[data-fix-portal-title]");
    var portalPath = root.querySelector("[data-fix-portal-path]");
    var progressEl = root.querySelector("[data-fix-progress]");
    var checklistWrap = root.querySelector("[data-fix-checklist-items]");
    var copyCheckBtn = root.querySelector("[data-fix-copy-check]");

    var activeTab = "powershell";
    var checkedMap = {};
    var lastDomain = sanitizeDomain(domainInput.value);
    var userEditedSender = false;

    function getState() {
      var domain = sanitizeDomain(domainInput.value);
      var sender = sanitizeEmail(senderInput.value, domain);
      return {
        brandKey: brandSel.value || "ricoh",
        errKey: errorSel.value || "535",
        domain: domain,
        sender: sender
      };
    }

    function updateProgress(total) {
      var done = 0;
      Object.keys(checkedMap).forEach(function (k) {
        if (checkedMap[k]) done++;
      });
      if (progressEl) {
        progressEl.textContent = done + " / " + total + " completed";
      }
    }

    function render() {
      var st = getState();
      var brand = COPIER_BRANDS[st.brandKey] || COPIER_BRANDS.ricoh;
      var err = ERROR_PROFILES[st.errKey] || ERROR_PROFILES["535"];

      if (diagTitle) diagTitle.textContent = brand.name + " · " + err.title;
      if (diagBadge) diagBadge.textContent = err.code + " · " + err.badge;
      if (diagCopy) diagCopy.textContent = err.summary + " " + brand.notes;

      var psText = buildPowerShell(st.brandKey, st.errKey, st.domain, st.sender);
      if (psTitle) {
        psTitle.textContent = "Read-Only Exchange Online PowerShell (" + st.domain + " · " + err.code + ")";
      }
      if (psOut) psOut.textContent = psText;

      var items = buildChecklist(st.brandKey, st.errKey, st.domain, st.sender);
      if (portalTitle) portalTitle.textContent = brand.name + " — " + brand.portal;
      if (portalPath) portalPath.textContent = "Menu Path: " + brand.menuPath;

      if (checklistWrap) {
        checklistWrap.innerHTML = items.map(function (it, idx) {
          var isChecked = !!checkedMap[it.id];
          return [
            '<label class="vd-fix-check-row' + (isChecked ? " is-checked" : "") + '">',
            '  <input type="checkbox" data-fix-check-id="' + escHtml(it.id) + '"' + (isChecked ? " checked" : "") + ">",
            '  <div class="vd-fix-check-main">',
            '    <span class="vd-fix-check-label">Step ' + (idx + 1) + ": " + escHtml(it.label) + "</span>",
            '    <span class="vd-fix-check-val">' + escHtml(it.value) + "</span>",
            '    <span class="vd-fix-check-note">' + escHtml(it.note) + "</span>",
            "  </div>",
            "</label>"
          ].join("");
        }).join("");
      }
      updateProgress(items.length);
    }

    function setTab(name) {
      activeTab = name;
      tabBtns.forEach(function (btn) {
        var on = btn.getAttribute("data-fix-tab") === name;
        btn.classList.toggle("is-active", on);
        btn.setAttribute("aria-selected", on ? "true" : "false");
      });
      panels.forEach(function (panel) {
        panel.hidden = panel.getAttribute("data-fix-panel") !== name;
      });
    }

    tabBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        setTab(btn.getAttribute("data-fix-tab"));
      });
    });

    domainInput.addEventListener("input", function () {
      var nextDomain = sanitizeDomain(domainInput.value);
      if (!userEditedSender && senderInput.value.indexOf("@" + lastDomain) !== -1) {
        var localPart = senderInput.value.split("@")[0] || "scans";
        senderInput.value = localPart + "@" + nextDomain;
      }
      lastDomain = nextDomain;
      render();
    });

    senderInput.addEventListener("input", function () {
      userEditedSender = true;
      render();
    });

    brandSel.addEventListener("change", function () {
      checkedMap = {};
      render();
    });

    errorSel.addEventListener("change", render);

    if (checklistWrap) {
      checklistWrap.addEventListener("change", function (e) {
        var cb = e.target;
        if (!cb || !cb.hasAttribute("data-fix-check-id")) return;
        var id = cb.getAttribute("data-fix-check-id");
        checkedMap[id] = cb.checked;
        var row = cb.closest(".vd-fix-check-row");
        if (row) row.classList.toggle("is-checked", cb.checked);
        updateProgress(6);
      });
    }

    function copyText(btn, text, origLabel) {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(function () {
          btn.textContent = "Copied!";
          setTimeout(function () { btn.textContent = origLabel; }, 1600);
        });
      } else {
        btn.textContent = "Copied!";
        setTimeout(function () { btn.textContent = origLabel; }, 1600);
      }
    }

    if (copyPsBtn) {
      copyPsBtn.addEventListener("click", function () {
        copyText(copyPsBtn, psOut.textContent || "", "Copy PowerShell");
      });
    }

    if (downloadPsBtn) {
      downloadPsBtn.addEventListener("click", function () {
        var st = getState();
        var content = psOut.textContent || "";
        var blob = new Blob([content], { type: "text/plain;charset=utf-8" });
        var url = URL.createObjectURL(blob);
        var a = document.createElement("a");
        a.href = url;
        a.download = "vergedocs-m365-check-" + st.brandKey + "-" + st.errKey + ".ps1";
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
      });
    }

    if (copyCheckBtn) {
      copyCheckBtn.addEventListener("click", function () {
        var st = getState();
        var brand = COPIER_BRANDS[st.brandKey] || COPIER_BRANDS.ricoh;
        var items = buildChecklist(st.brandKey, st.errKey, st.domain, st.sender);
        var text = [
          "# " + brand.name + " — M365 SMTP Remediation Checklist",
          "Portal: " + brand.portal,
          "Menu Path: " + brand.menuPath,
          ""
        ].concat(items.map(function (it, idx) {
          return "[ ] Step " + (idx + 1) + ": " + it.label + "\n    " + it.value + "\n    Note: " + it.note;
        })).join("\n");
        copyText(copyCheckBtn, text, "Copy Checklist");
      });
    }

    setTab(activeTab);
    render();
  }

  initFixGenerator();
})();
