/* VergeDocs Frontend Interactions — vergedocs.com
 * Operated by Taurus Silver LLC (DBA VergeDocs)
 */

(function () {
  "use strict";

  /* Day-1 Checkout Slot Map:
   * Paste live Stripe Payment Link or Gumroad URLs per slot to activate direct checkout.
   * Empty slots open a clean Taurus Silver LLC billing/order modal with prefilled email.
   */
  window.VERGEDOCS_CHECKOUT_URLS = window.VERGEDOCS_CHECKOUT_URLS || {
    "cloud-free": "",
    "cloud-pro-stripe": "",
    "cloud-team-stripe": "",
    "airgap-standard-invoice": "",
    "airgap-enterprise-invoice": "",
    "suite-solo-stripe": "",
    "suite-team-stripe": "",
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

  /* 5. Checkout Slot Handler (Day-1 Stripe/Gumroad hook + clean billing fallback modal) */
  var modalEl = null;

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
      '      <span class="vd-eyebrow" style="margin-bottom:6px;color:#2E5A44;">Taurus Silver LLC · VergeDocs Billing</span>',
      '      <h3 id="vd-modal-title" class="vd-h3">Order Provisioning</h3>',
      '    </div>',
      '    <button type="button" class="vd-modal-close" data-modal-close aria-label="Close">&times;</button>',
      '  </div>',
      '  <p data-modal-desc style="margin:0;color:#42544D;font-size:0.93rem;">Direct self-serve checkout opens upon activation of this product slot, or you can request an invoice / purchase order immediately.</p>',
      '  <div class="vd-modal-meta" data-modal-meta></div>',
      '  <div class="vd-btn-row" style="margin-top:18px;">',
      '    <a class="vd-btn vd-btn--pine" data-modal-mailto href="mailto:billing@vergedocs.com">Email billing@vergedocs.com</a>',
      '    <button type="button" class="vd-btn vd-btn--outline" data-modal-close>Close</button>',
      '  </div>',
      '</div>'
    ].join("");
    document.body.appendChild(wrap);

    wrap.addEventListener("click", function (e) {
      if (e.target === wrap || e.target.hasAttribute("data-modal-close")) {
        wrap.classList.remove("is-open");
      }
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape") wrap.classList.remove("is-open");
    });

    modalEl = wrap;
    return modalEl;
  }

  document.querySelectorAll("[data-checkout-slot]").forEach(function (el) {
    el.addEventListener("click", function (e) {
      var slot = el.getAttribute("data-checkout-slot");
      var liveUrl = (window.VERGEDOCS_CHECKOUT_URLS && window.VERGEDOCS_CHECKOUT_URLS[slot]) || "";
      if (liveUrl) {
        if (el.tagName === "A") {
          el.setAttribute("href", liveUrl);
          return;
        }
        window.location.href = liveUrl;
        return;
      }
      e.preventDefault();
      var product = el.getAttribute("data-product-name") || slot;
      var price = el.getAttribute("data-product-price") || "";
      var modal = ensureModal();
      modal.querySelector("#vd-modal-title").textContent = product;
      modal.querySelector("[data-modal-meta]").textContent =
        "Checkout Slot: " + slot + (price ? " · " + price : "") + "\nMerchant: Taurus Silver LLC (DBA VergeDocs)";
      var subject = encodeURIComponent("VergeDocs Order Request: " + product + (price ? " (" + price + ")" : ""));
      var body = encodeURIComponent(
        "Hello VergeDocs Billing,\n\nI would like to purchase / request an invoice for:\n- Product: " +
        product + (price ? "\n- Tier: " + price : "") +
        "\n- Checkout Slot: " + slot +
        "\n\nOrganization:\nNumber of seats / cores (if applicable):\n"
      );
      modal.querySelector("[data-modal-mailto]").setAttribute(
        "href",
        "mailto:billing@vergedocs.com?subject=" + subject + "&body=" + body
      );
      modal.classList.add("is-open");
    });
  });
})();
