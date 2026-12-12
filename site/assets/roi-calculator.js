(function () {
  var pagesInput = document.querySelector("[data-roi-pages]");
  var seatsInput = document.querySelector("[data-roi-seats]");
  var pagesVal = document.querySelector("[data-roi-pages-val]");
  var seatsVal = document.querySelector("[data-roi-seats-val]");
  var rateLabel = document.querySelector("[data-roi-rate-label]");
  var presetBtns = document.querySelectorAll("[data-roi-preset]");
  var compBtns = document.querySelectorAll("[data-roi-complexity]");
  var modelBtns = document.querySelectorAll("[data-roi-comp]");
  var tierBtns = document.querySelectorAll("[data-roi-tier]");

  var RATES = {
    cloud_ai: { standard: 15, complex: 45 },
    rag_saas: { standard: 10, complex: 30 },
    low_cost: { standard: 3, complex: 12 }
  };

  var st = {
    pagesPerMo: 250000,
    complexity: "complex",
    model: "cloud_ai",
    seats: 8,
    airgapAnnual: 12000
  };

  function fmtMoney(n) {
    var sign = n < 0 ? "-" : "";
    return sign + "$" + Math.round(Math.abs(n)).toLocaleString("en-US");
  }

  function recalc() {
    var ratePer1k = RATES[st.model][st.complexity];
    var annualPages = st.pagesPerMo * 12;
    var cloudApiAnnual = (st.pagesPerMo / 1000) * ratePer1k * 12;
    var seatCostAnnual = st.seats * 45 * 12;
    var totalCloudAnnual = cloudApiAnnual + seatCostAnnual;
    var y1Save = totalCloudAnnual - st.airgapAnnual;
    var y3Save = y1Save * 3;
    var pct = totalCloudAnnual > 0 ? Math.round((y1Save / totalCloudAnnual) * 100) : 0;
    var paybackMonths = totalCloudAnnual > 0 ? (st.airgapAnnual / (totalCloudAnnual / 12)) : 99;
    var effPer1k = annualPages > 0 ? (st.airgapAnnual / (annualPages / 1000)) : 0;

    if (pagesVal) pagesVal.textContent = st.pagesPerMo.toLocaleString("en-US") + " pages/mo";
    if (seatsVal) seatsVal.textContent = st.seats + (st.seats === 1 ? " seat" : " seats");
    if (rateLabel) rateLabel.textContent = "$" + (ratePer1k / 1000).toFixed(3) + " / page ($" + ratePer1k + " / 1k)";

    document.querySelector("[data-roi-y1-save]").textContent = y1Save >= 0 ? fmtMoney(y1Save) : ("-" + fmtMoney(Math.abs(y1Save)));
    document.querySelector("[data-roi-y1-pct]").textContent = y1Save >= 0 ? (pct + "% lower annual spend") : "Cloud API cheaper at low volume";
    document.querySelector("[data-roi-y3-save]").textContent = y3Save >= 0 ? fmtMoney(y3Save) : ("-" + fmtMoney(Math.abs(y3Save)));
    document.querySelector("[data-roi-payback]").textContent = paybackMonths < 1 ? (Math.max(1, Math.round(paybackMonths * 30)) + " days") : (paybackMonths.toFixed(1) + " mo");
    document.querySelector("[data-roi-eff-rate]").textContent = "$" + effPer1k.toFixed(2) + " / 1k";
    document.querySelector("[data-roi-annual-pages]").textContent = (annualPages >= 1000000 ? (annualPages / 1000000).toFixed(1) + "M" : Math.round(annualPages / 1000) + "k") + " pages / year";

    document.querySelector("[data-roi-cloud-yr]").textContent = fmtMoney(totalCloudAnnual) + " / yr";
    document.querySelector("[data-roi-vd-yr]").textContent = fmtMoney(st.airgapAnnual) + " / yr";

    var maxVal = Math.max(totalCloudAnnual, st.airgapAnnual, 1);
    document.querySelector("[data-roi-bar-cloud]").style.width = Math.max(6, Math.round((totalCloudAnnual / maxVal) * 100)) + "%";
    document.querySelector("[data-roi-bar-vd]").style.width = Math.max(6, Math.round((st.airgapAnnual / maxVal) * 100)) + "%";

    document.querySelector("[data-tbl-cloud-y1]").textContent = fmtMoney(totalCloudAnnual);
    document.querySelector("[data-tbl-cloud-y2]").textContent = fmtMoney(totalCloudAnnual * 2);
    document.querySelector("[data-tbl-cloud-y3]").textContent = fmtMoney(totalCloudAnnual * 3);
    document.querySelector("[data-tbl-vd-y1]").textContent = fmtMoney(st.airgapAnnual);
    document.querySelector("[data-tbl-vd-y2]").textContent = fmtMoney(st.airgapAnnual * 2);
    document.querySelector("[data-tbl-vd-y3]").textContent = fmtMoney(st.airgapAnnual * 3);
    document.querySelector("[data-tbl-save-y1]").textContent = fmtMoney(y1Save);
    document.querySelector("[data-tbl-save-y2]").textContent = fmtMoney(y1Save * 2);
    document.querySelector("[data-tbl-save-y3]").textContent = fmtMoney(y1Save * 3);
    document.querySelector("[data-tbl-rec]").textContent = st.pagesPerMo >= 1500000 ? "Enterprise Unlimited Recommended" : (st.airgapAnnual === 25000 ? "Enterprise Unlimited Selected" : "Airgap Standard Selected");
  }

  pagesInput.addEventListener("input", function () {
    st.pagesPerMo = parseInt(pagesInput.value, 10) || 10000;
    presetBtns.forEach(function (b) { b.classList.toggle("is-active", parseInt(b.getAttribute("data-roi-preset"), 10) === st.pagesPerMo); });
    recalc();
  });

  seatsInput.addEventListener("input", function () {
    st.seats = parseInt(seatsInput.value, 10) || 1;
    recalc();
  });

  presetBtns.forEach(function (b) {
    b.addEventListener("click", function () {
      st.pagesPerMo = parseInt(b.getAttribute("data-roi-preset"), 10);
      pagesInput.value = String(st.pagesPerMo);
      presetBtns.forEach(function (x) { x.classList.toggle("is-active", x === b); });
      recalc();
    });
  });

  compBtns.forEach(function (b) {
    b.addEventListener("click", function () {
      st.complexity = b.getAttribute("data-roi-complexity");
      compBtns.forEach(function (x) { x.classList.toggle("is-active", x === b); });
      recalc();
    });
  });

  modelBtns.forEach(function (b) {
    b.addEventListener("click", function () {
      st.model = b.getAttribute("data-roi-comp");
      modelBtns.forEach(function (x) { x.classList.toggle("is-active", x === b); });
      recalc();
    });
  });

  tierBtns.forEach(function (b) {
    b.addEventListener("click", function () {
      st.airgapAnnual = parseInt(b.getAttribute("data-roi-tier"), 10);
      tierBtns.forEach(function (x) { x.classList.toggle("is-active", x === b); });
      recalc();
    });
  });

  recalc();
})();
