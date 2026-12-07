/* SFR hub, membership page: the monday.com contact form loads only after the visitor clicks
   "Show the form" (an iframe; nothing from monday.com before). Stores nothing; counts that the form was opened. */
(function () {
  "use strict";
  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  var load = document.getElementById("mb-form-load");
  if (!load) return;
  load.addEventListener("click", function () {
    var u = new URL(load.dataset.url.replace("/forms/", "/forms/embed/"));
    var title = (window.SFR_T && window.SFR_T.form_title) || "Membership contact form";
    var box = document.getElementById("mb-form");
    box.innerHTML = '<iframe class="mb-form-frame" title="' + esc(title) + '" src="' + esc(u.toString()) + '"></iframe>';
    if (window.SFR && window.SFR.track) window.SFR.track("membership_click", "form-open");
  });
})();
