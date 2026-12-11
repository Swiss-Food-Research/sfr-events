/* Newsletter page (/<lang>/newsletter/): shows the canton only for Switzerland, checks the required fields and
   sends the form to the n8n sign-up workflow as a plain form post (no preflight, no cookies). n8n checks every
   field again and emails a confirmation link; the link leads back here with ?state=... once it has been used. */
(function () {
  "use strict";
  var form = document.getElementById("nl-form");
  if (!form) return;
  var text = JSON.parse(document.getElementById("nl-text").textContent);
  var started = Date.now();
  var country = form.elements.country, canton = form.elements.canton;
  var cantonField = document.getElementById("nl-canton-field");
  var message = document.getElementById("nl-message");
  var button = form.querySelector('button[type="submit"]');
  var done = document.getElementById("nl-done");
  var FIELDS = ["salutation", "first_name", "last_name", "email", "company", "function", "language", "country", "canton"];

  function syncCanton() {
    var swiss = country.value === "CH";
    cantonField.hidden = !swiss;
    canton.required = swiss;
    if (!swiss) canton.value = "";
  }
  country.addEventListener("change", syncCanton);
  syncCanton();

  /* Address typed into the home page's pop-up (newsletter-popup.js): fill it in once, then forget it */
  try {
    var handed = sessionStorage.getItem("sfr-nl-email");
    if (handed) {
      sessionStorage.removeItem("sfr-nl-email");
      if (!form.elements.email.value) form.elements.email.value = handed;
      if (form.elements.salutation) form.elements.salutation.focus();
    }
  } catch (e) { /* storage blocked: the field stays empty */ }
  /* Signed up here: the home page's pop-up stays away for good */
  function noPopup() { try { localStorage.setItem("sfr-nl-popup", JSON.stringify({ s: "done" })); } catch (e) { /* none */ } }

  function say(s, error) {
    message.textContent = s || "";
    message.classList.toggle("error", !!error);
  }
  function mark(names) {
    FIELDS.forEach(function (n) {
      var el = form.elements[n];
      if (!el) return;
      var bad = names.indexOf(n) !== -1;
      el.classList.toggle("is-invalid", bad);
      if (bad) el.setAttribute("aria-invalid", "true"); else el.removeAttribute("aria-invalid");
    });
  }
  function finish(kind, email) {
    document.getElementById("nl-done-title").textContent = text[kind + "_title"];
    document.getElementById("nl-done-text").textContent = text[kind].replace("{email}", email);
    form.hidden = true;
    done.hidden = false;
    done.focus();
  }

  /* Back from the confirmation link in our email: ?state=confirmed|already|mailchimp|expired|invalid|error */
  var state = (new URLSearchParams(location.search).get("state") || "").replace(/[^a-z]/g, "");
  if (state === "confirmed" || state === "already" || state === "mailchimp") { noPopup(); finish(state, ""); }
  else if (state === "error" || state === "expired" || state === "invalid") {
    say(state === "error" ? text.confirm_error : text[state], true);
    message.scrollIntoView({ block: "center" });
  }

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    mark([]);
    say("");
    if (!form.checkValidity()) { form.reportValidity(); return; }
    var data = new URLSearchParams();
    FIELDS.forEach(function (n) { data.append(n, (form.elements[n].value || "").trim()); });
    var groups = [];
    Array.prototype.forEach.call(form.querySelectorAll('input[name="igs"]:checked'), function (b) { groups.push(b.value); });
    data.append("igs", groups.join(","));
    data.append("website", form.elements.website.value);
    data.append("t", String(Date.now() - started));
    data.append("page", document.documentElement.lang || "");
    var label = button.textContent;
    button.disabled = true;
    button.textContent = text.sending;
    fetch(form.dataset.endpoint, { method: "POST", body: data, credentials: "omit" })
      .then(function (r) { return r.json().catch(function () { return { ok: false }; }); })
      .then(function (r) {
        if (r && r.ok) { noPopup(); finish(r.state === "updated" ? "updated" : "pending", form.elements.email.value.trim()); return; }
        if (r && r.error === "fields") { mark(r.fields || []); say(text.fields, true); }
        else if (r && r.error === "email") { mark(["email"]); say(text.email, true); }
        else if (r && r.error === "blocked") say(text.blocked, true);
        else say(text.error, true);
      })
      .catch(function () { say(text.error, true); })
      .then(function () { button.disabled = false; button.textContent = label; });
  });
})();
