/* Home page: the newsletter pop-up (<dialog id="nl-popup">, texts in config/home.json, popup). It opens data-after
   seconds after the page has loaded (time in a background tab does not count). "Continue" puts the address in session storage
   for the newsletter page, which asks for the rest and sends the form; the pop-up itself sends nothing. In the
   browser's local storage "sfr-nl-popup" remembers "done" (never show again) or, after "No thanks", Esc or the close
   button, the date until which it stays away (data-snooze days). Counted as ad_view / ad_click "newsletter-popup"
   and home_click "newsletter-popup: close". Without script, or if storage is blocked, nothing opens. */
(function () {
  "use strict";
  var d = document.getElementById("nl-popup");
  if (!d || !d.showModal) return;
  var KEY = "sfr-nl-popup";
  var form = d.querySelector("form"), email = d.querySelector("#nlp-email");
  var after = parseInt(d.dataset.after, 10) || 20, days = parseInt(d.dataset.snooze, 10) || 30;
  function track(kind, ref) { if (window.SFR && window.SFR.track) window.SFR.track(kind, ref); }
  function read() { try { return JSON.parse(localStorage.getItem(KEY) || "null"); } catch (e) { return false; } }
  function save(v) { try { localStorage.setItem(KEY, JSON.stringify(v)); } catch (e) { /* nothing remembered */ } }

  var seen = read();
  if (seen === false) return;                                     // storage blocked: it would come back on every page
  if (seen && (seen.s === "done" || (seen.s === "later" && seen.until > Date.now()))) return;

  var opened = false, how = "close";
  function open() {
    if (opened) return;
    if (document.querySelector("dialog[open]")) { left = 5000; since = 0; start(); return; }   // never on top of sign-in: try again later
    opened = true;
    d.showModal();
    track("ad_view", "newsletter-popup");
  }
  /* count only the seconds the page is in front */
  var left = after * 1000, since = 0, timer = 0;
  function start() { if (!opened && !document.hidden) { since = Date.now(); timer = setTimeout(open, left); } }
  document.addEventListener("visibilitychange", function () {
    if (document.hidden) { clearTimeout(timer); if (since) left -= Date.now() - since; since = 0; } else start();
  });
  start();

  d.addEventListener("click", function (e) {
    if (e.target === d || e.target.closest("[data-nlp-close]")) d.close();
  });
  d.addEventListener("close", function () {
    if (how === "continue") return;
    save({ s: "later", until: Date.now() + days * 86400000 });
    track("home_click", "newsletter-popup: close");
  });
  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var v = email.value.trim();
    email.value = v;
    if (!email.checkValidity()) { email.reportValidity(); return; }
    how = "continue";
    save({ s: "done" });
    try { sessionStorage.setItem("sfr-nl-email", v); } catch (x) { /* the newsletter page then starts empty */ }
    track("ad_click", "newsletter-popup");
    d.close();
    location.href = form.getAttribute("action");
  });
})();
