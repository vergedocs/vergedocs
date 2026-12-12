(function () {
  var btns = document.querySelectorAll("[data-sbom-filter]");
  var rows = document.querySelectorAll("[data-sbom-table] tbody tr");
  btns.forEach(function (btn) {
    btn.addEventListener("click", function () {
      var cat = btn.getAttribute("data-sbom-filter");
      btns.forEach(function (b) { b.classList.toggle("is-active", b === btn); });
      rows.forEach(function (tr) {
        tr.style.display = (cat === "all" || tr.getAttribute("data-sbom-cat") === cat) ? "" : "none";
      });
    });
  });
})();
