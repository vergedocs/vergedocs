(function () {
  var btns = document.querySelectorAll("[data-b60-filter]");
  var rows = document.querySelectorAll("[data-b60-table] tbody tr");
  btns.forEach(function (btn) {
    btn.addEventListener("click", function () {
      var mode = btn.getAttribute("data-b60-filter");
      btns.forEach(function (b) { b.classList.toggle("is-active", b === btn); });
      rows.forEach(function (tr) {
        tr.style.display = (mode === "all" || tr.getAttribute("data-b60") === mode) ? "" : "none";
      });
    });
  });
})();
