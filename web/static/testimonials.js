/* Home page: the moving band of quotes of members and partners (pattern: Logo Wall Marquee, Forever AI Components,
   MIT, see LICENSE-forever-ai-components.txt). CSS moves the band; this script adds the pause button and stops the
   band while the tab is hidden. With reduced motion the band stands still and the button stays hidden. */
(function () {
  "use strict";
  var band = document.getElementById("qt-band"), btn = document.getElementById("qt-toggle");
  if (!band || !btn || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  var held = false;
  function show() {
    band.classList.toggle("is-paused", held || document.hidden);
    btn.textContent = held ? btn.dataset.play : btn.dataset.pause;
    btn.setAttribute("aria-pressed", held ? "true" : "false");
  }
  btn.hidden = false;
  btn.addEventListener("click", function () { held = !held; show(); });
  document.addEventListener("visibilitychange", show);
})();
