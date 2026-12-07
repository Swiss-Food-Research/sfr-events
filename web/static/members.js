/* Member list (About > Members): search by name, filter by innovation group and sector. */
(function () {
  "use strict";
  var root = document.querySelector(".mbl");
  if (!root) return;
  var tiles = [].slice.call(root.querySelectorAll(".mbl-tile"));
  var q = document.getElementById("mbl-q");
  var status = document.getElementById("mbl-status");
  var empty = root.querySelector(".mbl-empty");
  var total = +root.getAttribute("data-total") || tiles.length;
  var T = window.SFR_T || {};
  var state = { ig: "", s: "" };

  function fold(s) {
    return String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
  }
  tiles.forEach(function (t) { t._name = fold(t.getAttribute("data-name")); });

  function apply() {
    var term = fold(q.value.trim());
    var shown = 0;
    tiles.forEach(function (t) {
      var ok = (!term || t._name.indexOf(term) !== -1)
        && (!state.ig || (" " + t.getAttribute("data-ig") + " ").indexOf(" " + state.ig + " ") !== -1)
        && (!state.s || ("|" + t.getAttribute("data-s") + "|").indexOf("|" + state.s + "|") !== -1);
      t.hidden = !ok;
      if (ok) shown++;
    });
    var filtered = term || state.ig || state.s;
    status.textContent = filtered ? String(T.mbl_shown || "{n} of {total}").replace("{n}", shown).replace("{total}", total) : "";
    empty.hidden = shown > 0;
  }

  ["ig", "s"].forEach(function (key) {
    var buttons = [].slice.call(root.querySelectorAll("[data-" + key + "]")).filter(function (b) { return b.tagName === "BUTTON"; });
    buttons.forEach(function (b) {
      b.addEventListener("click", function () {
        state[key] = b.getAttribute("data-" + key);
        buttons.forEach(function (x) {
          var on = x === b;
          x.classList.toggle("is-on", on);
          x.setAttribute("aria-pressed", on ? "true" : "false");
        });
        apply();
      });
    });
  });
  q.addEventListener("input", apply);
})();
