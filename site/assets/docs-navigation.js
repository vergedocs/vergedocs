(function () {
  var jumpSel = document.querySelector("[data-docs-jump]");
  if (jumpSel) {
    jumpSel.addEventListener("change", function () {
      var target = document.querySelector(jumpSel.value);
      if (target) target.scrollIntoView({ behavior: "smooth" });
    });
  }
  var links = document.querySelectorAll("[data-docs-link]");
  var sections = Array.prototype.map.call(links, function (a) {
    return document.querySelector(a.getAttribute("href"));
  }).filter(Boolean);

  if ("IntersectionObserver" in window && sections.length) {
    var obs = new IntersectionObserver(function (entries) {
      entries.forEach(function (ent) {
        if (ent.isIntersecting) {
          var id = "#" + ent.target.id;
          links.forEach(function (l) { l.classList.toggle("is-active", l.getAttribute("href") === id); });
        }
      });
    }, { rootMargin: "-20% 0px -65% 0px" });
    sections.forEach(function (s) { obs.observe(s); });
  }
})();
