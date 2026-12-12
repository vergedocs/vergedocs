/* VergeDocs Frontend Interactions — vergedocs.com
 * Deterministic enterprise document infrastructure
 */

(function () {
  "use strict";

  /* Day-1 Checkout Slot Map:
   * Paste live Stripe Payment Link or Gumroad URLs per slot to activate direct checkout.
   * Empty slots open the Early Access / Airgap Evaluation Request modal posting to /api/waitlist
   * with automatic graceful fallback to prefilled mailto:billing@vergedocs.com.
   */
  window.VERGEDOCS_CHECKOUT_URLS = window.VERGEDOCS_CHECKOUT_URLS || {
    "cloud-free": "",
    "cloud-starter-stripe": "",
    "cloud-pro-stripe": "",
    "cloud-team-stripe": "",
    "airgap-eval-request": "",
    "airgap-standard-invoice": "",
    "airgap-enterprise-invoice": "",
    "suite-solo-stripe": "",
    "suite-solo-gumroad": "",
    "suite-team-stripe": "",
    "suite-team-gumroad": "",
    "scan-relay-single-stripe": "",
    "scan-relay-single-gumroad": "",
    "scan-relay-multi-stripe": "",
    "scan-relay-multi-gumroad": "",
    "scan-relay-msp5-stripe": "",
    "scan-relay-msp5-gumroad": "",
    "scan-relay-msp-unlimited-stripe": "",
    "scan-relay-msp-unlimited-gumroad": "",
    "publisher-rescue-solo-stripe": "",
    "publisher-rescue-solo-gumroad": "",
    "publisher-rescue-team-stripe": "",
    "publisher-rescue-team-gumroad": "",
    "publisher-rescue-org-stripe": "",
    "publisher-rescue-org-gumroad": "",
    "1099-standard-stripe": "",
    "1099-standard-gumroad": "",
    "1099-firm-stripe": "",
    "1099-firm-gumroad": ""
  };

  /* 1. Mobile Navigation Drawer */
  var menuBtn = document.querySelector("[data-menu-toggle]");
  var mobileMenu = document.querySelector("[data-mobile-menu]");
  if (menuBtn && mobileMenu) {
    menuBtn.addEventListener("click", function () {
      var open = mobileMenu.classList.toggle("is-open");
      menuBtn.setAttribute("aria-expanded", open ? "true" : "false");
    });
    mobileMenu.addEventListener("click", function (event) {
      if (!event.target.closest("a")) return;
      mobileMenu.classList.remove("is-open");
      menuBtn.setAttribute("aria-expanded", "false");
    });
  }

  /* 2. Homepage Interactive Format Preview (.mpp, .xer, .vsdx, .pub -> JSON / Markdown) */
  var previewRoot = document.querySelector("[data-format-preview]");
  if (previewRoot) {
    var samples = {
      mpp: {
        file: "substation_upgrade.mpp",
        meta: "Native binary parser · WBS + Critical Path · 0 JVM",
        json: JSON.stringify({
          format: "mpp",
          project: "Substation Upgrade Phase II",
          tasks_count: 142,
          critical_path_days: 94,
          tasks: [
            { id: 14, wbs: "2.1.4", name: "Switchgear Factory Acceptance Test", duration_days: 5, total_float_days: 0, critical: true, predecessors: [12, 13] },
            { id: 15, wbs: "2.1.5", name: "Rigging & Pad Placement", duration_days: 3, total_float_days: 0, critical: true, predecessors: [14] }
          ]
        }, null, 2),
        markdown: [
          "# Substation Upgrade Phase II (.mpp)",
          "",
          "- **Tasks Extracted:** 142 · **Critical Path:** 94 days",
          "- **Engine:** VergeDocs Native Binary Extractor",
          "",
          "| WBS | Task | Duration | Float | Critical | Predecessors |",
          "|---|---|---:|---:|:---:|---|",
          "| 2.1.4 | Switchgear Factory Acceptance Test | 5d | 0d | Yes | 12, 13 |",
          "| 2.1.5 | Rigging & Pad Placement | 3d | 0d | Yes | 14 |"
        ].join("\n")
      },
      xer: {
        file: "construction_schedule.xer",
        meta: "Primavera P6 · PROJECT/WBS/TASK/TASKPRED/RSRC",
        json: JSON.stringify({
          format: "xer",
          project_code: "P6-WEST-09",
          wbs_nodes: 8,
          tasks_count: 60,
          predecessors_count: 65,
          resources_count: 10,
          sample_task: {
            task_code: "A1040",
            wbs: "Structural Steel",
            status: "TK_Active",
            target_drtn_hr_cnt: 80,
            total_float_hr_cnt: 0
          }
        }, null, 2),
        markdown: [
          "# Primavera P6 Schedule: P6-WEST-09 (.xer)",
          "",
          "- **Structure:** 8 WBS Nodes · 60 Tasks · 65 Predecessors · 10 Resources",
          "- **Critical Tasks:** 33 identified with zero float",
          "",
          "## Active Critical Milestone",
          "- `A1040` — **Structural Steel Erection** (80h target, 0h total float)"
        ].join("\n")
      },
      vsdx: {
        file: "network_architecture.vsdx",
        meta: "Visio Graph · Pages, Labeled Nodes & Directed Edges",
        json: JSON.stringify({
          format: "vsdx",
          pages: 2,
          nodes_count: 18,
          connectors_count: 20,
          edges: [
            { from: "VPC Ingress ALB", to: "VergeDocs Airgap Container", label: "TLS 1.3 :8080" },
            { from: "VergeDocs Airgap Container", to: "Internal RAG Index", label: "JSON / Markdown" }
          ]
        }, null, 2),
        markdown: [
          "# Network Architecture Topology (.vsdx)",
          "",
          "- **Pages:** 2 · **Labeled Nodes:** 18 · **Connectors:** 20",
          "",
          "## Directed Graph Connections",
          "- `VPC Ingress ALB` -> `VergeDocs Airgap Container` *(TLS 1.3 :8080)*",
          "- `VergeDocs Airgap Container` -> `Internal RAG Index` *(JSON / Markdown)*"
        ].join("\n")
      },
      pub: {
        file: "annual_catalog_2026.pub",
        meta: "Microsoft Publisher · Story Text, Frames & Export Ready",
        json: JSON.stringify({
          format: "pub",
          pages: 12,
          text_frames: 38,
          embedded_assets: 14,
          export_targets: ["pdf", "docx", "pptx", "markdown"],
          excerpt: {
            page: 1,
            heading: "2026 Municipal Facilities Maintenance Guide",
            body: "Updated inspection schedules and contractor compliance checklists."
          }
        }, null, 2),
        markdown: [
          "# 2026 Municipal Facilities Maintenance Guide (.pub)",
          "",
          "- **Pages:** 12 · **Text Frames:** 38 · **Embedded Assets:** 14",
          "- **Offline Export Targets:** PDF, DOCX, PPTX, Markdown",
          "",
          "## Page 1 Story Extract",
          "Updated inspection schedules and contractor compliance checklists."
        ].join("\n")
      }
    };

    var activeExt = "mpp";
    var activeFmt = "json";
    var extBtns = previewRoot.querySelectorAll("[data-ext]");
    var fmtBtns = previewRoot.querySelectorAll("[data-out-fmt]");
    var fileLabel = previewRoot.querySelector("[data-preview-file]");
    var metaLabel = previewRoot.querySelector("[data-preview-meta]");
    var codeEl = previewRoot.querySelector("[data-preview-code]");

    function renderPreview() {
      var item = samples[activeExt];
      if (!item) return;
      if (fileLabel) fileLabel.textContent = item.file;
      if (metaLabel) metaLabel.textContent = item.meta;
      if (codeEl) codeEl.textContent = item[activeFmt];
      extBtns.forEach(function (b) {
        var on = b.getAttribute("data-ext") === activeExt;
        b.classList.toggle("is-active", on);
        b.setAttribute("aria-selected", on ? "true" : "false");
      });
      fmtBtns.forEach(function (b) {
        var on = b.getAttribute("data-out-fmt") === activeFmt;
        b.classList.toggle("is-active", on);
        b.setAttribute("aria-pressed", on ? "true" : "false");
      });
    }

    extBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        activeExt = btn.getAttribute("data-ext");
        renderPreview();
      });
    });

    fmtBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        activeFmt = btn.getAttribute("data-out-fmt");
        renderPreview();
      });
    });

    renderPreview();
  }

  /* 3. Segmented Pricing Tabs (with URL hash support) */
  var tabRoot = document.querySelector("[data-tabs]");
  if (tabRoot) {
    var tabButtons = tabRoot.querySelectorAll("[data-tab-target]");
    var tabPanels = tabRoot.querySelectorAll("[data-tab-panel]");

    function activateTab(id, updateHash) {
      var matched = false;
      tabButtons.forEach(function (btn) {
        var isMatch = btn.getAttribute("data-tab-target") === id;
        if (isMatch) matched = true;
        btn.classList.toggle("is-active", isMatch);
        btn.setAttribute("aria-selected", isMatch ? "true" : "false");
      });
      if (!matched) return;
      tabPanels.forEach(function (panel) {
        var isMatch = panel.getAttribute("data-tab-panel") === id;
        panel.classList.toggle("is-active", isMatch);
        panel.hidden = !isMatch;
      });
      if (updateHash && window.history && window.history.replaceState) {
        window.history.replaceState(null, "", "#" + id);
      }
    }

    tabButtons.forEach(function (btn) {
      btn.addEventListener("click", function () {
        activateTab(btn.getAttribute("data-tab-target"), true);
      });
    });

    var initialHash = (window.location.hash || "").replace(/^#/, "");
    if (initialHash) {
      activateTab(initialHash, false);
    }

    window.addEventListener("hashchange", function () {
      var nextHash = (window.location.hash || "").replace(/^#/, "");
      if (nextHash) {
        activateTab(nextHash, false);
        if (tabRoot && typeof tabRoot.scrollIntoView === "function") {
          tabRoot.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      }
    });
  }

  /* 4. Copy-to-Clipboard Code Buttons */
  document.querySelectorAll("[data-copy-target]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var sel = btn.getAttribute("data-copy-target");
      var target = document.querySelector(sel);
      if (!target) return;
      var text = target.textContent.trim();
      var prev = btn.textContent;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(function () {
          btn.textContent = "Copied";
          setTimeout(function () { btn.textContent = prev; }, 1600);
        });
      }
    });
  });

  /* 5. Early Access & Airgap Evaluation Lead Capture Modal
   *    POSTs JSON to /api/waitlist with strict stored===true contract,
   *    monotonic modalRequestId race protection, and graceful fallback
   *    to prefilled mailto:billing@vergedocs.com.
   */
  var modalEl = null;
  var currentSlotState = { slot: "", product: "", price: "" };
  var modalRequestSeq = 0;
  var activeModalRequestId = 0;

  var LEAD_CAPTURE_SLOTS = {
    "cloud-free": true,
    "airgap-eval-request": true
  };

  var PURCHASE_LABEL_RE = /\b(?:buy|purchase|subscribe|pay\b|paypal|gumroad|checkout|direct\s+invoice|start\s+\w+\s+license)\b/i;
  var HONEST_WAITLIST_LABEL_RE = /\b(?:reserve|notify|lock|request|join\s+priority)\b/i;

  function getLiveCheckoutUrl(slot) {
    if (!slot || !window.VERGEDOCS_CHECKOUT_URLS) return "";
    var raw = window.VERGEDOCS_CHECKOUT_URLS[slot];
    if (typeof raw !== "string") return "";
    var trimmed = raw.trim();
    if (!trimmed) return "";
    try {
      var parsed = new URL(trimmed);
      if (parsed.protocol !== "https:") return "";
      var host = (parsed.hostname || "").toLowerCase();
      if (!parsed.pathname || parsed.pathname === "/") return "";
      var isStripeHost =
        host === "buy.stripe.com" ||
        host === "checkout.stripe.com" ||
        host === "invoice.stripe.com";
      var isGumroadHost = host === "gumroad.com" || host.slice(-12) === ".gumroad.com";
      if (!isStripeHost && !isGumroadHost) return "";
      return parsed.href;
    } catch (_err) {
      return "";
    }
  }

  function buildHonestPrelaunchLabel(slot, originalLabel) {
    var lowerSlot = String(slot || "").toLowerCase();
    if (
      lowerSlot.slice(-8) === "-gumroad" ||
      /\b(?:paypal|gumroad)\b/i.test(originalLabel || "")
    ) {
      return "Notify Me at Launch";
    }
    return "Lock Launch Price";
  }

  // A tool can switch recommendations between live and waitlist plans.
  var waitlistControls = new WeakMap();

  function setLiveCheckoutLink(link, liveUrl, originalButton) {
    if (!waitlistControls.has(link)) {
      waitlistControls.set(link, { button: originalButton, href: link.getAttribute("href") });
    }
    link.setAttribute("href", liveUrl);
    link.setAttribute("rel", "noopener noreferrer");
  }

  function convertButtonToCheckoutLink(btn, liveUrl, labelText) {
    if (!btn || !btn.parentNode) return btn;
    var link = document.createElement("a");
    for (var i = 0; i < btn.attributes.length; i += 1) {
      var attr = btn.attributes[i];
      var name = attr.name.toLowerCase();
      if (name === "type" || name === "disabled" || name === "hidden") continue;
      link.setAttribute(attr.name, attr.value);
    }
    setLiveCheckoutLink(link, liveUrl, btn);
    link.setAttribute("data-checkout-mode", "live");
    link.removeAttribute("title");
    link.textContent = labelText;
    btn.parentNode.replaceChild(link, btn);
    return link;
  }

  var waveOnePlans = {
    "1099-standard": "1099 Standard",
    "1099-firm": "1099 Practice",
    "scan-relay-single": "Scan Relay Single Site",
    "scan-relay-multi": "Scan Relay Office",
    "scan-relay-msp5": "Scan Relay Multi-Site",
    "scan-relay-msp-unlimited": "Scan Relay MSP Unlimited",
    "publisher-rescue-solo": "Publisher Rescue Solo",
    "publisher-rescue-team": "Publisher Rescue Team",
    "publisher-rescue-org": "Publisher Rescue Agency",
    "suite-solo": "Studio Solo",
    "suite-team": "Studio Team"
  };

  function upgradeInlineWaitlist(form) {
    var slot = readInlineFormField(form, "data-slot", "slot", "");
    var pricing = slot === "vergedocs-wave1-pricing";
    var plans = pricing && !getLiveCheckoutUrl(slot)
      ? Object.keys(waveOnePlans) : [slot.replace(/-(stripe|gumroad)$/, "")];
    var banner = document.createElement("div");
    banner.className = form.className;
    banner.setAttribute("data-checkout-mode", "live");
    var label = document.createElement("strong");
    label.className = "vd-inline-waitlist-label";
    label.textContent = "Instant Offline License Delivery · 30-day money-back guarantee";
    banner.appendChild(label);

    plans.forEach(function (plan) {
      var stripe = getLiveCheckoutUrl(plan + "-stripe") || getLiveCheckoutUrl(plan);
      var gumroad = getLiveCheckoutUrl(plan + "-gumroad");
      if (!stripe && !gumroad) return;
      var row = document.createElement("div");
      row.className = "vd-inline-waitlist-row";
      function addLink(url, text) {
        var link = document.createElement("a");
        link.className = "vd-btn vd-btn--primary vd-btn--sm";
        link.style.whiteSpace = "normal";
        link.href = url;
        link.textContent = text;
        row.appendChild(link);
      }
      var name = waveOnePlans[plan] || form.getAttribute("data-product") || plan;
      var buy = "Buy Now — " + name;
      if (stripe) addLink(stripe, buy);
      if (gumroad && gumroad !== stripe) addLink(gumroad, (stripe ? "" : buy + " · ") + "Gumroad / PayPal");
      banner.appendChild(row);
    });
    if (banner.childElementCount > 1) form.replaceWith(banner);
  }

  function syncCheckoutSlots(root) {
    var scope = root && typeof root.querySelectorAll === "function" ? root : document;
    scope.querySelectorAll("form[data-inline-waitlist]").forEach(upgradeInlineWaitlist);
    var nodes = scope.querySelectorAll("[data-checkout-slot]");
    var containers = [];

    nodes.forEach(function (el) {
      var slot = el.getAttribute("data-checkout-slot") || "";
      if (!slot) return;
      var parent = el.parentElement;
      if (parent && containers.indexOf(parent) === -1) {
        containers.push(parent);
      }
      var originalLabel = el.getAttribute("data-original-label");
      if (!originalLabel) {
        originalLabel = (el.textContent || "").replace(/\s+/g, " ").trim();
        el.setAttribute("data-original-label", originalLabel);
      }
      var liveUrl = getLiveCheckoutUrl(slot);
      if (liveUrl) {
        var liveLabel = el.getAttribute("data-live-label") || originalLabel;
        el.hidden = false;
        if (el.tagName === "BUTTON") {
          convertButtonToCheckoutLink(el, liveUrl, liveLabel);
          return;
        }
        el.textContent = liveLabel;
        el.setAttribute("data-checkout-mode", "live");
        el.removeAttribute("title");
        if (el.tagName === "A") {
          setLiveCheckoutLink(el, liveUrl);
        }
        return;
      }

      var original = waitlistControls.get(el);
      if (original) {
        waitlistControls.delete(el);
        if (original.button) {
          el.parentNode.replaceChild(original.button, el);
          el = original.button;
        } else {
          el.setAttribute("href", original.href);
          el.removeAttribute("rel");
        }
      }
      el.hidden = false;
      el.setAttribute("data-checkout-mode", "waitlist");
      if (
        !LEAD_CAPTURE_SLOTS[slot] &&
        PURCHASE_LABEL_RE.test(originalLabel) &&
        !HONEST_WAITLIST_LABEL_RE.test(originalLabel)
      ) {
        el.textContent = buildHonestPrelaunchLabel(slot, originalLabel);
        el.setAttribute(
          "title",
          "Direct checkout opens early January 2027 — click to reserve launch access"
        );
      }
    });

    /* Deduplicate sibling Stripe + Gumroad buttons when BOTH are unprovisioned */
    containers.forEach(function (container) {
      var slotEls = container.querySelectorAll("[data-checkout-slot]");
      var stripeEl = null;
      var gumroadEl = null;
      slotEls.forEach(function (el) {
        var s = (el.getAttribute("data-checkout-slot") || "").toLowerCase();
        if (s.slice(-7) === "-stripe") stripeEl = el;
        else if (s.slice(-8) === "-gumroad") gumroadEl = el;
      });
      var existingNote = container.querySelector("[data-waitlist-slot-note]");
      if (stripeEl && gumroadEl) {
        var stripeLive = getLiveCheckoutUrl(stripeEl.getAttribute("data-checkout-slot") || "");
        var gumroadLive = getLiveCheckoutUrl(gumroadEl.getAttribute("data-checkout-slot") || "");
        if (!stripeLive && !gumroadLive) {
          gumroadEl.hidden = true;
          if (!existingNote) {
            var note = document.createElement("p");
            note.className = "vd-waitlist-slot-note";
            note.setAttribute("data-waitlist-slot-note", "");
            note.textContent = "Stripe, Card & PayPal open early Jan";
            container.appendChild(note);
          } else {
            existingNote.hidden = false;
          }
        } else {
          gumroadEl.hidden = false;
          if (existingNote) {
            existingNote.hidden = true;
          }
        }
      } else if (existingNote) {
        existingNote.hidden = true;
      }
    });
  }

  window.VergeDocsSyncCheckoutSlots = syncCheckoutSlots;

  // Preserve the first landing across pages, even when the signup page has no query.
  var attribution = (function () {
    var query = new URL(window.location.href, "https://vergedocs.com").searchParams;
    var values = {};
    var stored;
    try { stored = JSON.parse(window.sessionStorage.getItem("vd_attrib")); } catch (_err) {}
    ["utm_source", "utm_medium", "utm_campaign", "ref"].forEach(function (key) {
      var field = key === "ref" ? "ref_code" : key;
      var value = stored ? stored[field] : query.get(key);
      if (typeof value === "string" && value.trim()) {
        values[field] = value.trim().slice(0, key === "ref" ? 80 : 120);
      }
    });
    try {
      var referrer = new URL(stored ? stored.referrer : document.referrer);
      if (/^https?:$/.test(referrer.protocol)) values.referrer = referrer.origin;
    } catch (_err) {}
    if (!stored) {
      try { window.sessionStorage.setItem("vd_attrib", JSON.stringify(values)); } catch (_err) {}
    }
    return values;
  })();

  function signupResult(data, email, product) {
    if (data.doi_status === "confirmed") {
      return { label: "Email confirmed", message: "You're confirmed. We'll email " + email + " when checkout opens." };
    }
    var sent = data.doi_sent === true || data.doi_email_sent === true;
    if (data.doi_status === "pending" || sent) {
      var failed = !sent && (data.doi_email_sent === false || data.doi_sent === false);
      return {
        label: "Confirmation required",
        message: "Almost done — check your inbox at " + email +
          " and click the confirmation link from notify@mail.vergedocs.com to receive your launch link." +
          (failed ? " We couldn't send a new email. If you don't have a link, contact billing@vergedocs.com." : "")
      };
    }
    return {
      label: "Priority Launch Rate Locked",
      message: "We'll email " + email + " when checkout opens for " + product + "."
    };
  }

  function buildMailtoHref(state, email, company) {
    var subject = encodeURIComponent(
      "VergeDocs Request: " + state.product + (state.price ? " (" + state.price + ")" : "")
    );
    var lines = [
      "Hello VergeDocs Billing,",
      "",
      "I would like early access / evaluation provisioning for:",
      "- Product: " + state.product
    ];
    if (state.price) lines.push("- Tier: " + state.price);
    lines.push("- Slot: " + state.slot);
    if (email) lines.push("- Work Email: " + email);
    if (company) lines.push("- Company: " + company);
    lines.push("", "Notes / deployment size (optional):", "");
    return "mailto:billing@vergedocs.com?subject=" + subject + "&body=" + encodeURIComponent(lines.join("\n"));
  }

  function buildPlainSummary(state, email, company) {
    var lines = [
      "Product: " + state.product,
      state.price ? "Tier: " + state.price : null,
      "Slot: " + state.slot,
      email ? "Work Email: " + email : null,
      company ? "Company: " + company : null,
      "Contact: billing@vergedocs.com"
    ].filter(Boolean);
    return lines.join("\n");
  }

  function ensureModal() {
    if (modalEl) return modalEl;
    var wrap = document.createElement("div");
    wrap.className = "vd-modal-backdrop";
    wrap.setAttribute("role", "dialog");
    wrap.setAttribute("aria-modal", "true");
    wrap.setAttribute("aria-labelledby", "vd-modal-title");
    wrap.innerHTML = [
      '<div class="vd-modal">',
      '  <div class="vd-modal-head">',
      '    <div>',
      '      <span class="vd-eyebrow" data-modal-eyebrow style="margin-bottom:6px;color:#2E5A44;">VergeDocs &middot; Priority Launch Access</span>',
      '      <h3 id="vd-modal-title" class="vd-h3">Reserve Launch Pricing</h3>',
      '    </div>',
      '    <button type="button" class="vd-modal-close" data-modal-close aria-label="Close">&times;</button>',
      '  </div>',
      '  <p data-modal-desc style="margin:0;color:#42544D;font-size:0.92rem;line-height:1.55;">Direct Stripe &amp; Gumroad card checkout opens early January 2027. Leave your email for an instant launch-hour alert, priority license key delivery, and locked founding-buyer pricing.</p>',
      '  <div class="vd-modal-meta" data-modal-meta></div>',
      '  <form class="vd-modal-form" data-modal-form novalidate>',
      '    <div class="vd-field">',
      '      <label for="vd-lead-email">Email Address</label>',
      '      <input id="vd-lead-email" name="email" type="email" class="vd-input" required autocomplete="email" placeholder="you@company.com">',
      '    </div>',
      '    <div class="vd-field">',
      '      <label for="vd-lead-company">Company / Organization <span style="font-weight:400;color:#62756E;">(optional)</span></label>',
      '      <input id="vd-lead-company" name="company" type="text" class="vd-input" autocomplete="organization" placeholder="Optional — for invoice / team seats">',
      '    </div>',
      '    <p class="vd-modal-error" data-modal-error role="alert" hidden></p>',
      '    <div class="vd-btn-row" style="margin-top:4px;">',
      '      <button type="submit" class="vd-btn vd-btn--pine" data-modal-submit>Notify Me &amp; Lock Launch Price</button>',
      '      <button type="button" class="vd-btn vd-btn--outline" data-modal-close>Cancel</button>',
      '    </div>',
      '    <p class="vd-modal-sublink">No spam &mdash; 1 email when checkout opens. Need a W-9 or PO today? <a data-modal-mailto href="mailto:billing@vergedocs.com">Email billing@vergedocs.com</a></p>',
      '  </form>',
      '  <div class="vd-modal-result" data-modal-result role="status" hidden>',
      '    <span class="vd-modal-badge" data-result-badge></span>',
      '    <p data-result-msg></p>',
      '    <div class="vd-btn-row" style="margin-top:0;">',
      '      <a class="vd-btn vd-btn--pine" data-result-mailto href="mailto:billing@vergedocs.com">Email billing@vergedocs.com</a>',
      '      <button type="button" class="vd-btn vd-btn--outline" data-result-copy hidden>Copy Details</button>',
      '      <button type="button" class="vd-btn vd-btn--outline" data-modal-close>Done</button>',
      '    </div>',
      '  </div>',
      '</div>'
    ].join("");
    document.body.appendChild(wrap);

    var form = wrap.querySelector("[data-modal-form]");
    var emailInput = wrap.querySelector("#vd-lead-email");
    var companyInput = wrap.querySelector("#vd-lead-company");
    var errorEl = wrap.querySelector("[data-modal-error]");
    var submitBtn = wrap.querySelector("[data-modal-submit]");
    var directMailto = wrap.querySelector("[data-modal-mailto]");
    var resultEl = wrap.querySelector("[data-modal-result]");
    var resultBadge = wrap.querySelector("[data-result-badge]");
    var resultMsg = wrap.querySelector("[data-result-msg]");
    var resultMailto = wrap.querySelector("[data-result-mailto]");
    var resultCopy = wrap.querySelector("[data-result-copy]");

    function syncMailto() {
      var href = buildMailtoHref(currentSlotState, emailInput.value.trim(), companyInput.value.trim());
      directMailto.setAttribute("href", href);
      resultMailto.setAttribute("href", href);
    }

    emailInput.addEventListener("input", syncMailto);
    companyInput.addEventListener("input", syncMailto);

    resultCopy.addEventListener("click", function () {
      var summary = buildPlainSummary(currentSlotState, emailInput.value.trim(), companyInput.value.trim());
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(summary).then(function () {
          resultCopy.textContent = "Copied";
          setTimeout(function () { resultCopy.textContent = "Copy Details"; }, 1600);
        });
      }
    });

    function showResult(mode, email, company, slotState, data) {
      var st = slotState || currentSlotState;
      form.hidden = true;
      resultEl.hidden = false;
      var href = buildMailtoHref(st, email, company);
      resultMailto.setAttribute("href", href);
      var doneBtn = resultEl.querySelector("[data-modal-close]");
      var orgSuffix = company ? " · " + company : "";
      if (mode === "recorded") {
        var result = signupResult(data, email, st.product);
        resultBadge.textContent = result.label;
        resultMsg.textContent = result.message;
        resultMailto.hidden = true;
        resultCopy.hidden = true;
        if (doneBtn) doneBtn.className = "vd-btn vd-btn--pine";
      } else {
        resultBadge.textContent = "Direct Request Ready";
        resultMsg.textContent =
          "Your request for " + st.product + " (" + email + orgSuffix +
          ") is prepared. Click below to send it directly to billing@vergedocs.com for immediate provisioning.";
        resultMailto.hidden = false;
        resultMailto.textContent = "Email billing@vergedocs.com";
        resultMailto.className = "vd-btn vd-btn--pine";
        resultCopy.hidden = false;
        if (doneBtn) doneBtn.className = "vd-btn vd-btn--outline";
      }
    }

    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var email = emailInput.value.trim();
      var company = companyInput.value.trim();
      errorEl.hidden = true;
      errorEl.textContent = "";

      if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email)) {
        errorEl.textContent = "Please enter a valid email address so we can send your launch link.";
        errorEl.hidden = false;
        emailInput.focus();
        return;
      }

      var requestId = ++modalRequestSeq;
      activeModalRequestId = requestId;
      var submittedState = {
        slot: currentSlotState.slot,
        product: currentSlotState.product,
        price: currentSlotState.price
      };

      var prevLabel = submitBtn.textContent;
      submitBtn.disabled = true;
      submitBtn.textContent = "Locking in...";

      var payload = {
        email: email,
        company: company,
        slot: submittedState.slot,
        product: submittedState.product,
        price: submittedState.price,
        page: window.location.pathname
      };

      if (typeof window.fetch !== "function") {
        submitBtn.disabled = false;
        submitBtn.textContent = prevLabel;
        showResult("fallback", email, company, submittedState);
        return;
      }

      window.fetch("/api/waitlist", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Accept": "application/json"
        },
        body: JSON.stringify(Object.assign(payload, attribution))
      })
        .then(function (res) {
          if (!res.ok) throw new Error("HTTP " + res.status);
          return res.json();
        })
        .then(function (data) {
          if (requestId !== activeModalRequestId) return;
          submitBtn.disabled = false;
          submitBtn.textContent = prevLabel;
          if (data && data.ok === true && data.stored === true) {
            showResult("recorded", email, company, submittedState, data);
          } else {
            showResult("fallback", email, company, submittedState);
          }
        })
        .catch(function () {
          if (requestId !== activeModalRequestId) return;
          submitBtn.disabled = false;
          submitBtn.textContent = prevLabel;
          showResult("fallback", email, company, submittedState);
        });
    });

    wrap.addEventListener("click", function (e) {
      if (e.target === wrap || e.target.hasAttribute("data-modal-close")) {
        activeModalRequestId = ++modalRequestSeq;
        wrap.classList.remove("is-open");
      }
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && wrap.classList.contains("is-open")) {
        activeModalRequestId = ++modalRequestSeq;
        wrap.classList.remove("is-open");
      }
    });

    modalEl = wrap;
    return modalEl;
  }

  function openWaitlistModal(opts) {
    var slot = (opts && opts.slot) || "vergedocs-early-access";
    var product = (opts && opts.product) || slot;
    var price = (opts && opts.price) || "";
    var contextNote = (opts && opts.contextNote) || "";
    var isAirgap = slot.indexOf("airgap") === 0;

    // Invalidate any in-flight request from a previous modal/SKU before switching state
    activeModalRequestId = ++modalRequestSeq;
    currentSlotState = { slot: slot, product: product, price: price };
    var modal = ensureModal();
    modal.querySelector("[data-modal-eyebrow]").textContent = isAirgap
      ? "VergeDocs · Airgap VPC Evaluation"
      : "VergeDocs · Priority Launch Access (Early Jan 2027)";
    modal.querySelector("#vd-modal-title").textContent = product;
    modal.querySelector("[data-modal-desc]").textContent = isAirgap
      ? "Request an offline Ed25519 Airgap evaluation license or direct PO / W-9 invoice for your private VPC."
      : "Self-serve Stripe & Gumroad card checkout opens early January 2027. Leave your email to receive an instant launch-hour alert, priority license key delivery, and locked founding-buyer pricing.";

    var metaLines = [
      "Selected Plan: " + product + (price ? " · " + price : ""),
      isAirgap
        ? "Included: Offline Ed25519 key · Zero telemetry · Direct PO / ACH"
        : "Included: Launch-hour alert · Locked founding-buyer rate · 30-day money-back guarantee"
    ];
    if (contextNote) {
      metaLines.push("Context: " + contextNote);
    }
    modal.querySelector("[data-modal-meta]").textContent = metaLines.join("\n");

    var form = modal.querySelector("[data-modal-form]");
    var resultEl = modal.querySelector("[data-modal-result]");
    var errorEl = modal.querySelector("[data-modal-error]");
    var submitBtn = modal.querySelector("[data-modal-submit]");
    var emailInput = modal.querySelector("#vd-lead-email");
    var companyInput = modal.querySelector("#vd-lead-company");

    form.hidden = false;
    resultEl.hidden = true;
    errorEl.hidden = true;
    errorEl.textContent = "";
    submitBtn.disabled = false;
    submitBtn.textContent = isAirgap ? "Request Airgap Evaluation" : "Notify Me & Lock Launch Price";

    var href = buildMailtoHref(currentSlotState, emailInput.value.trim(), companyInput.value.trim());
    modal.querySelector("[data-modal-mailto]").setAttribute("href", href);

    modal.classList.add("is-open");
    emailInput.focus();
  }

  window.VergeDocsOpenWaitlist = openWaitlistModal;

  // Export controls remain buttons because a license changes their action in place.
  window.VergeDocsOpenCheckout = function (options) {
    var url = getLiveCheckoutUrl(options.slot);
    if (url) window.location.href = url;
    else window.VergeDocsOpenWaitlist(options);
  };

  /* 6. Inline Waitlist Capture Forms (<form data-inline-waitlist>) */
  function readInlineFormField(form, attrName, inputName, fallback) {
    var val = form.getAttribute(attrName);
    if (val) return val.trim();
    var hidden = form.querySelector('input[name="' + inputName + '"]');
    if (hidden && hidden.value) return hidden.value.trim();
    return fallback || "";
  }

  function initInlineWaitlistForms(root) {
    var scope = root && typeof root.querySelectorAll === "function" ? root : document;
    scope.querySelectorAll("form[data-inline-waitlist]").forEach(function (form) {
      if (form.getAttribute("data-inline-waitlist-bound") === "1") return;
      form.setAttribute("data-inline-waitlist-bound", "1");

      var emailInput = form.querySelector('input[type="email"]');
      var submitBtn = form.querySelector('button[type="submit"], [data-inline-waitlist-submit]');
      var msgEl = form.querySelector("[data-inline-waitlist-msg]");

      var plan = form.querySelector("[data-waitlist-plan]");

      function setMsg(kind, text) {
        if (!msgEl) return;
        msgEl.textContent = text;
        msgEl.classList.remove("is-ok", "is-error");
        if (kind) msgEl.classList.add(kind);
        msgEl.setAttribute("role", kind === "is-error" ? "alert" : "status");
        msgEl.hidden = !text;
      }

      form.addEventListener("submit", function (ev) {
        ev.preventDefault();
        var email = emailInput ? emailInput.value.trim() : "";
        setMsg("", "");

        if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email)) {
          setMsg("is-error", "Please enter a valid email address so we can send your launch link.");
          if (emailInput) emailInput.focus();
          return;
        }

        var slot = readInlineFormField(form, "data-slot", "slot", "vergedocs-early-access");
        var product = readInlineFormField(form, "data-product", "product", slot);
        var price = readInlineFormField(form, "data-price", "price", "");

        if (plan) {
          var selected = plan.options[plan.selectedIndex];
          slot = selected.value;
          product = selected.dataset.product;
          price = selected.dataset.price;
        }

        var prevLabel = submitBtn ? submitBtn.textContent : "Lock Launch Price";
        if (submitBtn) {
          submitBtn.disabled = true;
          submitBtn.textContent = "Locking in...";
        }

        var payload = {
          email: email,
          company: "",
          slot: slot,
          product: product,
          price: price,
          page: window.location.pathname
        };

        if (typeof window.fetch !== "function") {
          if (submitBtn) {
            submitBtn.disabled = false;
            submitBtn.textContent = prevLabel;
          }
          setMsg("is-error", "Could not submit right now — email billing@vergedocs.com to lock launch pricing.");
          return;
        }

        if (plan) plan.disabled = true;
        window.fetch("/api/waitlist", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "Accept": "application/json"
          },
          body: JSON.stringify(Object.assign(payload, attribution))
        })
          .then(function (res) {
            if (!res.ok) throw new Error("HTTP " + res.status);
            return res.json();
          })
          .then(function (data) {
            if (data && data.ok === true && data.stored === true) {
              var result = signupResult(data, email, product);
              form.classList.add("is-submitted");
              if (emailInput) emailInput.disabled = true;
              if (submitBtn) {
                submitBtn.disabled = true;
                submitBtn.textContent = result.label;
              }
              setMsg("is-ok", result.message);
            } else {
              if (submitBtn) {
                submitBtn.disabled = false;
                submitBtn.textContent = prevLabel;
              }
              setMsg("is-error", "Could not confirm your reservation right now — email billing@vergedocs.com directly.");
            }
          })
          .catch(function () {
            if (submitBtn) {
              submitBtn.disabled = false;
              submitBtn.textContent = prevLabel;
            }
            setMsg("is-error", "Could not reach waitlist server — email billing@vergedocs.com to lock launch pricing.");
          })
          .finally(function () {
            if (plan && !form.classList.contains("is-submitted")) plan.disabled = false;
          });
      });
    });
  }

  window.VergeDocsInitInlineWaitlist = initInlineWaitlistForms;

  /* Relabel empty pre-LLC checkout slots honestly at runtime & upgrade populated slots to real links */
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () {
      syncCheckoutSlots(document);
      initInlineWaitlistForms(document);
    });
  } else {
    syncCheckoutSlots(document);
    initInlineWaitlistForms(document);
  }

  /* Delegated click handler so both static and dynamically rendered post-tool CTAs open cleanly */
  document.addEventListener("click", function (e) {
    if (e.target && e.target.closest && e.target.closest("[data-inline-waitlist]")) return;
    var el = e.target && e.target.closest ? e.target.closest("[data-checkout-slot], [data-waitlist-slot]") : null;
    if (!el) return;
    var slot = el.getAttribute("data-checkout-slot") || el.getAttribute("data-waitlist-slot");
    var liveUrl = getLiveCheckoutUrl(slot);
    if (liveUrl) {
      if (el.tagName === "A") {
        setLiveCheckoutLink(el, liveUrl);
        return;
      }
      window.location.href = liveUrl;
      return;
    }
    if (el.tagName === "A" && (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey)) return;
    e.preventDefault();
    openWaitlistModal({
      slot: slot,
      product: el.getAttribute("data-product-name") || slot,
      price: el.getAttribute("data-product-price") || "",
      contextNote: el.getAttribute("data-context-note") || ""
    });
  });
})();
