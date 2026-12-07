/* Team page: a click on a photo opens that person's bio in a dialog. Esc, the close button or a click
   beside the dialog closes it. Without script the photos are plain pictures. */
(function () {
  "use strict";
  document.querySelectorAll("[data-bio]").forEach(function (b) {
    var d = document.getElementById(b.dataset.bio);
    if (!d) return;
    b.addEventListener("click", function () {
      if (d.showModal) d.showModal(); else d.setAttribute("open", "");
    });
    d.addEventListener("click", function (e) {
      if (e.target === d || e.target.closest("[data-close]")) { if (d.close) d.close(); else d.removeAttribute("open"); }
    });
    d.addEventListener("close", function () { b.focus(); });
  });
})();
