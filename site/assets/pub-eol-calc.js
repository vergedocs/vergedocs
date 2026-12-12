/* VergeDocs — Microsoft Publisher Oct 2026 EOL Migration Cost & Risk Calculator
 * 100% Client-Side Modeler & Standalone Executive Migration Brief Exporter
 * © 2026 VergeDocs — https://vergedocs.com
 */

(function () {
  "use strict";

  var FORMAT_PROFILES = {
    pdf: {
      label: "PDF Archive (Fixed Layout Preservation)",
      shortLabel: "PDF Archive",
      minsPerPage: 9,
      multText: "0.6x rebuild effort",
      adobeSeatAnnual: 264,
      converterAnnual: 469
    },
    docx: {
      label: "Editable Word (.docx — Office & Staff Reuse)",
      shortLabel: "Editable Word (.docx)",
      minsPerPage: 15,
      multText: "1.0x rebuild effort",
      adobeSeatAnnual: 264,
      converterAnnual: 469
    },
    pptx: {
      label: "PowerPoint (.pptx — Slides, Flyers & Signs)",
      shortLabel: "PowerPoint (.pptx)",
      minsPerPage: 13,
      multText: "0.87x rebuild effort",
      adobeSeatAnnual: 264,
      converterAnnual: 469
    },
    idml: {
      label: "Multi-Format Bundle (PDF + DOCX + PPTX)",
      shortLabel: "Multi-Format (PDF/DOCX/PPTX)",
      minsPerPage: 21,
      multText: "1.4x rebuild effort",
      adobeSeatAnnual: 720,
      converterAnnual: 469
    }
  };

  var URGENCY_PROFILES = {
    standard: {
      label: "Standard (90 Days)",
      riskBonus: 12,
      window: "90-day planned rollout",
      phasePlan: [
        "Weeks 1–2: Inventory all shared drives & SharePoint libraries using VergeDocs folder audit.",
        "Weeks 3–6: Batch-convert active templates into target format and verify typography/images.",
        "Weeks 7–12: Archive legacy .pub directories to read-only storage with CSV audit trail."
      ]
    },
    elevated: {
      label: "Elevated (30 Days)",
      riskBonus: 32,
      window: "30-day priority migration",
      phasePlan: [
        "Days 1–5: Run local folder audit across high-priority departments (communications, HR, facilities).",
        "Days 6–18: Execute unattended offline batch conversion and distribute editable replacements.",
        "Days 19–30: Lock down legacy .pub folders and file the CSV compliance log for audit sign-off."
      ]
    },
    critical: {
      label: "Critical (Locked Archive)",
      riskBonus: 52,
      window: "Immediate 7-day emergency rescue",
      phasePlan: [
        "Day 1: Deploy VergeDocs Publisher Rescue locally (0 Publisher dependency) and audit locked folders.",
        "Days 2–4: Run high-priority batch rescue to PDF/DOCX/PPTX for immediate operational continuity.",
        "Days 5–7: Deliver complete converted archive & CSV Migration Audit Report to IT & leadership."
      ]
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

  function fmtUsd(num) {
    var n = Math.round(Number(num) || 0);
    if (n < 0) return "-$" + Math.abs(n).toLocaleString("en-US");
    return "$" + n.toLocaleString("en-US");
  }

  function fmtInt(num) {
    return Math.round(Number(num) || 0).toLocaleString("en-US");
  }

  function resolveLicenseTier(seats, agencyRights) {
    /* Tier routing strictly by licensed operator seats & org rights — NEVER file count or urgency. */
    var cleanSeats = Math.max(1, Math.min(500, Math.round(Number(seats) || 1)));
    var orgRights = !!agencyRights;
    if (orgRights || cleanSeats >= 6) {
      return {
        key: "agency",
        name: "Agency (Unlimited / 25+ Seats)",
        shortName: "Agency",
        price: 299,
        slot: "publisher-rescue-org-stripe",
        productName: "VergeDocs Publisher Rescue — Agency",
        productPrice: "$299 one-time",
        rationale: orgRights
          ? "Org-wide / unattended file-server & agency rights selected"
          : (cleanSeats + " licensed seats requires Agency (6+ seats)")
      };
    }
    if (cleanSeats >= 2) {
      return {
        key: "team",
        name: "Team (Up to 5 Seats)",
        shortName: "Team",
        price: 149,
        slot: "publisher-rescue-team-stripe",
        productName: "VergeDocs Publisher Rescue — Team (5 Seats)",
        productPrice: "$149 one-time",
        rationale: cleanSeats + " licensed seats (2–5 seat Team tier)"
      };
    }
    return {
      key: "solo",
      name: "Solo (1 Seat)",
      shortName: "Solo",
      price: 49,
      slot: "publisher-rescue-solo-stripe",
      productName: "VergeDocs Publisher Rescue — Solo",
      productPrice: "$49 one-time",
      rationale: "1 operator seat — Solo includes unlimited local conversions"
    };
  }

  function computeMetrics(state) {
    var files = Math.max(1, Math.min(50000, Math.round(Number(state.files) || 1)));
    var pagesPerFile = Math.max(1, Math.min(200, Math.round(Number(state.pages) || 1)));
    var hourlyRate = Math.max(15, Math.min(500, Math.round(Number(state.rate) || 65)));
    var seats = Math.max(1, Math.min(500, Math.round(Number(state.seats) || 1)));
    var agencyRights = !!state.agencyRights;
    var rawReview = Number(state.reviewMins);
    var reviewMinsPerFile = isNaN(rawReview) ? 5 : Math.max(0, Math.min(120, rawReview));
    var fmt = FORMAT_PROFILES[state.format] || FORMAT_PROFILES.docx;
    var urg = URGENCY_PROFILES[state.urgency] || URGENCY_PROFILES.elevated;

    var totalPages = files * pagesPerFile;
    var manualHours = Math.max(1, Math.round((totalPages * fmt.minsPerPage) / 60));
    var manualCost = manualHours * hourlyRate;
    var workWeeks = (manualHours / 40).toFixed(1);

    /* Adobe CC + Markzware cost scales directly with operator seats */
    var adobeSeats = seats;
    var adobeAnnual = adobeSeats * (fmt.adobeSeatAnnual + fmt.converterAnnual);
    var adobe3Yr = adobeAnnual * 3;

    /* Recommended VergeDocs Publisher Rescue tier (strictly by licensed seats & org rights) */
    var vdTier = resolveLicenseTier(seats, agencyRights);

    /* Honest post-conversion QA / layout review labor (never assumes 0 review time) */
    var reviewHours = (files * reviewMinsPerFile) / 60;
    var reviewCost = Math.round(reviewHours * hourlyRate);
    var vdTotalCost = vdTier.price + reviewCost;

    /* Net savings vs manual rebuild — signed (shows negative savings honestly, never floored at 0) */
    var netSavings = manualCost - vdTotalCost;
    var savingsPct = manualCost > 0 ? Math.min(99.9, (netSavings / manualCost) * 100) : 0;

    /* Realistic net savings range: conservative heavy-layout vs clean text-heavy */
    var cleanReviewMins = Math.max(0, reviewMinsPerFile * 0.5);
    var heavyReviewMins = Math.max(reviewMinsPerFile * 2, reviewMinsPerFile + 6);
    var cleanReviewCost = Math.round(((files * cleanReviewMins) / 60) * hourlyRate);
    var heavyReviewCost = Math.round(((files * heavyReviewMins) / 60) * hourlyRate);
    var netSavingsHigh = manualCost - (vdTier.price + cleanReviewCost);
    var netSavingsLow = manualCost - (vdTier.price + heavyReviewCost);

    /* Risk Score 0..100 (driven by volume & urgency, independent of tier routing) */
    var volumeRisk = Math.min(48, Math.round(Math.log10(totalPages + 1) * 14));
    var riskScore = Math.min(99, volumeRisk + urg.riskBonus);
    var riskLevel = riskScore >= 75 ? "Critical Risk" : (riskScore >= 50 ? "High Risk" : "Moderate Risk");
    var riskTone = riskScore >= 75 ? "high" : (riskScore >= 50 ? "med" : "low");

    /* Automated conversion compute estimate (~0.45 sec per file locally on desktop) */
    var autoMins = Math.max(1, Math.ceil((files * 0.45) / 60));

    return {
      files: files,
      pagesPerFile: pagesPerFile,
      totalPages: totalPages,
      hourlyRate: hourlyRate,
      seats: seats,
      agencyRights: agencyRights,
      reviewMinsPerFile: reviewMinsPerFile,
      reviewHours: reviewHours,
      reviewCost: reviewCost,
      vdTotalCost: vdTotalCost,
      fmt: fmt,
      urg: urg,
      manualHours: manualHours,
      workWeeks: workWeeks,
      manualCost: manualCost,
      adobeSeats: adobeSeats,
      adobeAnnual: adobeAnnual,
      adobe3Yr: adobe3Yr,
      vdTier: vdTier,
      netSavings: netSavings,
      netSavingsLow: netSavingsLow,
      netSavingsHigh: netSavingsHigh,
      cleanReviewMins: cleanReviewMins,
      heavyReviewMins: heavyReviewMins,
      savingsPct: savingsPct,
      riskScore: riskScore,
      riskLevel: riskLevel,
      riskTone: riskTone,
      autoMins: autoMins
    };
  }

  function buildExecutiveBriefHtml(m) {
    var dateStr = new Date().toISOString().slice(0, 10);
    var phasesHtml = m.urg.phasePlan.map(function (step, idx) {
      return "<li><strong>Phase " + (idx + 1) + ":</strong> " + escHtml(step) + "</li>";
    }).join("\n");
    var reviewHrsStr = m.reviewHours.toFixed(1);

    return [
      "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>",
      "<title>Executive Migration Brief — Microsoft Publisher Oct 2026 EOL (" + fmtInt(m.files) + " Files)</title>",
      "<style>",
      "body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;background:#F6F8F7;color:#0B1411;margin:0;padding:32px;line-height:1.6;}",
      ".sheet{max-width:880px;margin:0 auto;background:#fff;border:1px solid #CBD5D0;border-radius:12px;overflow:hidden;}",
      ".banner{background:#081B14;color:#F6F8F7;padding:28px 32px;}",
      ".eyebrow{font-family:monospace;font-size:12px;text-transform:uppercase;letter-spacing:.08em;color:#34D399;}",
      ".banner h1{margin:8px 0 6px;font-size:24px;}",
      ".banner p{margin:0;color:#D4DCE0;font-size:14px;}",
      ".content{padding:28px 32px;}",
      ".kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:18px 0 24px;}",
      ".kpi{background:#F6F8F7;border:1px solid #CBD5D0;border-radius:8px;padding:14px;}",
      ".kpi span{display:block;font-family:monospace;font-size:11px;text-transform:uppercase;color:#42544D;}",
      ".kpi strong{display:block;font-family:monospace;font-size:20px;color:#081B14;margin-top:4px;}",
      ".kpi.accent{background:#EBF6F1;border-color:#A8DEC2;}",
      ".note-box{background:#FFFBF0;border:1px solid #F4D08A;border-radius:8px;padding:12px 14px;font-size:13px;color:#7A4B00;margin:16px 0;}",
      "h2{font-size:17px;color:#081B14;margin:26px 0 10px;border-bottom:1px solid #E3EAE6;padding-bottom:6px;}",
      "table{width:100%;border-collapse:collapse;font-size:13.5px;margin-top:10px;}",
      "th,td{padding:10px 12px;border-bottom:1px solid #CBD5D0;text-align:left;}",
      "th{background:#F6F8F7;font-family:monospace;font-size:11px;text-transform:uppercase;color:#081B14;}",
      "tr.rec td{background:#EBF6F1;font-weight:600;color:#081B14;}",
      "ol{padding-left:20px;margin:10px 0;}",
      "ol li{margin-bottom:8px;color:#42544D;}",
      "ol li strong{color:#081B14;}",
      ".foot{padding:16px 32px;background:#F6F8F7;border-top:1px solid #CBD5D0;font-size:12px;color:#42544D;display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;}",
      "@media print{body{background:#fff;padding:0;}.sheet{border:none;}}",
      "</style></head><body><div class='sheet'>",
      "<div class='banner'>",
      "  <div class='eyebrow'>Executive Migration Brief &middot; Microsoft Publisher Oct 2026 Retirement</div>",
      "  <h1>.pub Archive Migration Budget &amp; Risk Assessment</h1>",
      "  <p>Prepared " + escHtml(dateStr) + " &middot; Scope: " + fmtInt(m.files) + " .pub files (" + fmtInt(m.totalPages) + " pages) &middot; Operator Seats: " + fmtInt(m.seats) + " &middot; Target: " + escHtml(m.fmt.shortLabel) + " &middot; Urgency: " + escHtml(m.urg.label) + "</p>",
      "</div>",
      "<div class='content'>",
      "  <p><strong>Executive Summary:</strong> Following Microsoft Publisher's October 2026 retirement from Microsoft 365, our organization holds an estimated <strong>" + fmtInt(m.files) + " legacy <code>.pub</code> files</strong> (" + fmtInt(m.totalPages) + " total pages) across <strong>" + fmtInt(m.seats) + " licensed operator seat(s)</strong>. Rebuilding these manually at " + fmtUsd(m.hourlyRate) + "/hr would consume an estimated <strong>" + fmtInt(m.manualHours) + " staff hours (" + fmtUsd(m.manualCost) + ")</strong>. Offline bulk conversion via <strong>VergeDocs Publisher Rescue (" + escHtml(m.vdTier.name) + ", " + fmtUsd(m.vdTier.price) + " one-time; " + escHtml(m.vdTier.rationale) + ")</strong> runs in ~" + m.autoMins + " minute(s) of local compute time plus an estimated <strong>" + reviewHrsStr + " hours (" + fmtUsd(m.reviewCost) + ") of post-conversion QA/layout review</strong> (" + m.reviewMinsPerFile + " min/file) &mdash; yielding an expected net savings of <strong>" + fmtUsd(m.netSavings) + " (" + m.savingsPct.toFixed(1) + "%)</strong> (realistic range: <strong>" + fmtUsd(m.netSavingsLow) + "</strong> for image-heavy/complex layouts to <strong>" + fmtUsd(m.netSavingsHigh) + "</strong> for clean text-focused archives).</p>",
      "  <div class='note-box'><strong>Calibration Note:</strong> Post-conversion QA labor varies heavily by layout complexity (especially photo-heavy or multi-column print templates). Run a representative 3-file free trial in the offline Windows Desktop App first to measure actual review minutes per file before finalizing budget sign-off.</div>",
      "  <div class='kpis'>",
      "    <div class='kpi'><span>Manual Rebuild</span><strong>" + fmtUsd(m.manualCost) + "</strong></div>",
      "    <div class='kpi'><span>VergeDocs + QA Labor</span><strong>" + fmtUsd(m.vdTotalCost) + "</strong></div>",
      "    <div class='kpi accent'><span>Expected Net Savings</span><strong>" + fmtUsd(m.netSavings) + "</strong></div>",
      "    <div class='kpi accent'><span>Net Range (Low–High)</span><strong>" + fmtUsd(m.netSavingsLow) + " to " + fmtUsd(m.netSavingsHigh) + "</strong></div>",
      "  </div>",
      "  <h2>1. Three-Year Cost Comparison (Including QA Review Labor)</h2>",
      "  <table><thead><tr><th>Option</th><th>Effort / Licensing Model</th><th>Estimated Total Cost</th><th>Data Privacy</th></tr></thead><tbody>",
      "    <tr class='rec'><td>VergeDocs Publisher Rescue (" + escHtml(m.vdTier.name) + ")</td><td>" + fmtUsd(m.vdTier.price) + " one-time license + " + reviewHrsStr + " hrs QA review (" + fmtUsd(m.reviewCost) + ")</td><td>" + fmtUsd(m.vdTotalCost) + "</td><td>100% Local Workstation</td></tr>",
      "    <tr><td>Adobe InDesign + Markzware OmniMarkz</td><td>" + m.adobeSeats + " seat(s) &times; " + fmtUsd(m.adobeAnnual / m.adobeSeats) + "/yr recurring (3-yr license only, excl. QA labor)</td><td>" + fmtUsd(m.adobe3Yr) + "</td><td>Local + Adobe Cloud Account</td></tr>",
      "    <tr><td>Manual Staff Rebuild</td><td>" + fmtInt(m.manualHours) + " staff hrs (" + m.workWeeks + " work-weeks) @ " + fmtUsd(m.hourlyRate) + "/hr</td><td>" + fmtUsd(m.manualCost) + "</td><td>Internal Staff Only</td></tr>",
      "  </tbody></table>",
      "  <h2>2. Recommended Action Plan (" + escHtml(m.urg.window) + ")</h2>",
      "  <ol>" + phasesHtml + "</ol>",
      "  <h2>3. Next Step for IT &amp; Procurement</h2>",
      "  <p>Run a zero-upload folder audit or 3-file free trial at <strong>https://vergedocs.com/tools/publisher-rescue/</strong> or request a W-9 / Purchase Order invoice from <strong>billing@vergedocs.com</strong>.</p>",
      "</div>",
      "<div class='foot'><span>Generated locally via vergedocs.com/tools/pub-eol-calculator/ (0 bytes uploaded)</span><span>&copy; 2026 VergeDocs</span></div>",
      "</div></body></html>"
    ].join("\n");
  }

  function initCalculator() {
    var root = document.querySelector("[data-pub-eol-calc]");
    if (!root) return;

    var filesRange = root.querySelector("[data-calc-files-range]");
    var filesNum = root.querySelector("[data-calc-files-num]");
    var filesOut = root.querySelector("[data-calc-files-out]");

    var pagesRange = root.querySelector("[data-calc-pages-range]");
    var pagesNum = root.querySelector("[data-calc-pages-num]");
    var pagesOut = root.querySelector("[data-calc-pages-out]");

    var seatsRange = root.querySelector("[data-calc-seats-range]");
    var seatsNum = root.querySelector("[data-calc-seats-num]");
    var seatsOut = root.querySelector("[data-calc-seats-out]");
    var agencyRightsChk = root.querySelector("[data-calc-agency-rights]");

    var rateRange = root.querySelector("[data-calc-rate-range]");
    var rateNum = root.querySelector("[data-calc-rate-num]");
    var rateOut = root.querySelector("[data-calc-rate-out]");

    var reviewRange = root.querySelector("[data-calc-review-range]");
    var reviewNum = root.querySelector("[data-calc-review-num]");
    var reviewOut = root.querySelector("[data-calc-review-out]");

    var formatSel = root.querySelector("[data-calc-format]");
    var formatMultOut = root.querySelector("[data-calc-format-mult]");

    var urgBtns = root.querySelectorAll("[data-calc-urgency]");
    var urgOut = root.querySelector("[data-calc-urg-out]");

    var scopeText = root.querySelector("[data-calc-scope-text]");
    var riskPill = root.querySelector("[data-calc-risk-pill]");
    var manualCostEl = root.querySelector("[data-calc-manual-cost]");
    var manualHrsEl = root.querySelector("[data-calc-manual-hrs]");
    var adobeCostEl = root.querySelector("[data-calc-adobe-cost]");
    var adobeSubEl = root.querySelector("[data-calc-adobe-sub]");
    var vdCostEl = root.querySelector("[data-calc-vd-cost]");
    var vdTierEl = root.querySelector("[data-calc-vd-tier]");
    var savingsEl = root.querySelector("[data-calc-savings]");
    var savingsPctEl = root.querySelector("[data-calc-savings-pct]");
    var savingsRangeEl = root.querySelector("[data-calc-savings-range]");

    var barManual = root.querySelector("[data-calc-bar-manual]");
    var barManualVal = root.querySelector("[data-calc-bar-manual-val]");
    var barAdobe = root.querySelector("[data-calc-bar-adobe]");
    var barAdobeVal = root.querySelector("[data-calc-bar-adobe-val]");
    var barVd = root.querySelector("[data-calc-bar-vd]");
    var barVdVal = root.querySelector("[data-calc-bar-vd-val]");

    var downloadBtn = root.querySelector("[data-calc-download-brief]");
    var waitlistBtn = root.querySelector("[data-calc-waitlist-btn]");

    var state = {
      files: 250,
      pages: 4,
      seats: 1,
      agencyRights: false,
      rate: 65,
      reviewMins: 5,
      format: "docx",
      urgency: "elevated"
    };

    var lastMetrics = null;

    function render() {
      var m = computeMetrics(state);
      lastMetrics = m;

      if (filesOut) filesOut.textContent = fmtInt(m.files) + " files";
      if (pagesOut) pagesOut.textContent = fmtInt(m.pagesPerFile) + (m.pagesPerFile === 1 ? " page" : " pages");
      if (seatsOut) {
        seatsOut.textContent = fmtInt(m.seats) + (m.seats === 1 ? " seat" : " seats") + (m.agencyRights ? " + Org/Agency Rights" : "");
      }
      if (rateOut) rateOut.textContent = fmtUsd(m.hourlyRate) + "/hr";
      if (reviewOut) reviewOut.textContent = m.reviewMinsPerFile + " min/file (" + m.reviewHours.toFixed(1) + " hrs QA)";
      if (formatMultOut) formatMultOut.textContent = m.fmt.multText;
      if (urgOut) urgOut.textContent = m.urg.label;

      if (scopeText) {
        scopeText.textContent = fmtInt(m.totalPages) + " total pages · " + fmtInt(m.seats) + " seat" + (m.seats === 1 ? "" : "s") + " → " + m.vdTier.name + " (" + fmtUsd(m.vdTier.price) + ")";
      }
      if (riskPill) {
        riskPill.textContent = m.riskLevel + " · " + m.riskScore + "/100";
        riskPill.className = "vd-pubcalc-risk-pill vd-pubcalc-risk-pill--" + m.riskTone;
      }

      if (manualCostEl) manualCostEl.textContent = fmtUsd(m.manualCost);
      if (manualHrsEl) manualHrsEl.textContent = fmtInt(m.manualHours) + " staff hrs (" + m.workWeeks + " work-weeks)";
      if (adobeCostEl) adobeCostEl.textContent = fmtUsd(m.adobe3Yr);
      if (adobeSubEl) adobeSubEl.textContent = m.adobeSeats + " seat" + (m.adobeSeats > 1 ? "s" : "") + " InDesign + OmniMarkz (" + fmtUsd(m.adobeAnnual) + "/yr)";
      if (vdCostEl) vdCostEl.textContent = fmtUsd(m.vdTier.price);
      if (vdTierEl) vdTierEl.textContent = m.vdTier.name + " + " + fmtUsd(m.reviewCost) + " QA review";
      if (savingsEl) {
        savingsEl.textContent = fmtUsd(m.netSavings);
        savingsEl.style.color = m.netSavings < 0 ? "#FCA5A5" : "";
      }
      if (savingsPctEl) {
        savingsPctEl.textContent = m.netSavings < 0
          ? ("Net cost increase (" + m.savingsPct.toFixed(1) + "%) — QA labor exceeds manual rebuild")
          : (m.savingsPct.toFixed(1) + "% net savings after " + m.reviewHours.toFixed(1) + "h QA");
      }
      if (savingsRangeEl) {
        savingsRangeEl.textContent = "Net range: " + fmtUsd(m.netSavingsLow) + " (heavy layouts, " + m.heavyReviewMins + " min/file) to " + fmtUsd(m.netSavingsHigh) + " (clean layouts, " + m.cleanReviewMins + " min/file)";
      }

      var maxCost = Math.max(m.manualCost, m.adobe3Yr, m.vdTotalCost, 1);
      var manualPct = Math.max(4, Math.round((m.manualCost / maxCost) * 100));
      var adobePct = Math.max(4, Math.round((m.adobe3Yr / maxCost) * 100));
      var vdPct = Math.max(3, Math.round((m.vdTotalCost / maxCost) * 100));

      if (barManual) barManual.style.width = manualPct + "%";
      if (barManualVal) barManualVal.textContent = fmtUsd(m.manualCost);
      if (barAdobe) barAdobe.style.width = adobePct + "%";
      if (barAdobeVal) barAdobeVal.textContent = fmtUsd(m.adobe3Yr);
      if (barVd) barVd.style.width = vdPct + "%";
      if (barVdVal) barVdVal.textContent = fmtUsd(m.vdTotalCost) + " (" + fmtUsd(m.vdTier.price) + " lic + " + fmtUsd(m.reviewCost) + " QA)";

      if (waitlistBtn) {
        waitlistBtn.setAttribute("data-checkout-slot", m.vdTier.slot);
        waitlistBtn.setAttribute("data-product-name", m.vdTier.productName);
        waitlistBtn.setAttribute("data-product-price", m.vdTier.productPrice);
        waitlistBtn.textContent = "Get " + m.vdTier.shortName + " (" + fmtUsd(m.vdTier.price) + ")";
        waitlistBtn.setAttribute("data-original-label", waitlistBtn.textContent);
        if (window.VergeDocsSyncCheckoutSlots) window.VergeDocsSyncCheckoutSlots(root);
      }
    }

    function bindPair(rangeEl, numEl, key, maxSlider, allowZero) {
      if (rangeEl) {
        rangeEl.addEventListener("input", function () {
          state[key] = Number(rangeEl.value);
          if (numEl) numEl.value = rangeEl.value;
          render();
        });
      }
      if (numEl) {
        numEl.addEventListener("input", function () {
          var v = Number(numEl.value);
          if (!isNaN(v) && (allowZero ? v >= 0 : v > 0)) {
            state[key] = v;
            if (rangeEl) rangeEl.value = String(Math.min(maxSlider, v));
            render();
          }
        });
      }
    }

    bindPair(filesRange, filesNum, "files", 5000, false);
    bindPair(pagesRange, pagesNum, "pages", 40, false);
    bindPair(seatsRange, seatsNum, "seats", 25, false);
    bindPair(rateRange, rateNum, "rate", 200, false);
    bindPair(reviewRange, reviewNum, "reviewMins", 30, true);

    if (agencyRightsChk) {
      agencyRightsChk.addEventListener("change", function () {
        state.agencyRights = !!agencyRightsChk.checked;
        render();
      });
    }

    if (formatSel) {
      formatSel.addEventListener("change", function () {
        state.format = formatSel.value;
        render();
      });
    }

    urgBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        state.urgency = btn.getAttribute("data-calc-urgency") || "elevated";
        urgBtns.forEach(function (b) {
          var on = b === btn;
          b.classList.toggle("is-active", on);
          b.setAttribute("aria-pressed", on ? "true" : "false");
        });
        render();
      });
    });

    if (downloadBtn) {
      downloadBtn.addEventListener("click", function () {
        if (!lastMetrics) return;
        var html = buildExecutiveBriefHtml(lastMetrics);
        var blob = new Blob([html], { type: "text/html;charset=utf-8" });
        var url = URL.createObjectURL(blob);
        var a = document.createElement("a");
        a.href = url;
        a.download = "vergedocs-publisher-eol-executive-brief.html";
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
      });
    }

    render();
  }

  if (typeof window !== "undefined") {
    window.VergeDocsPubEolCalc = {
      resolveLicenseTier: resolveLicenseTier,
      computeMetrics: computeMetrics,
      buildExecutiveBriefHtml: buildExecutiveBriefHtml
    };
  }

  initCalculator();
})();
