/* Statistics tab: orders of the funding schemes, for staff. Payments open an access by themselves; staff can open or
   close one by hand (functions/v1/funding-list checks that the person is staff). */
(function () {
  "use strict";
  var box = document.getElementById("fl-staff");
  if (!box) return;
  var FN = window.SFR_EVENTS.supabaseUrl + "/functions/v1/funding-list?path=";
  var body = document.getElementById("fl-orders"), note = document.getElementById("fl-staff-message");
  var session = null;

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function date(d) { return new Date(d).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }); }
  function call(path, id) {
    return fetch(FN + path, { method: id ? "POST" : "GET", body: id ? JSON.stringify({ id: id }) : undefined,
      headers: { Authorization: "Bearer " + session.access_token, "Content-Type": "application/json" } })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); });
  }
  function button(act, label) { return '<button class="btn btn-secondary btn-sm" type="button" data-act="' + act + '">' + label + "</button>"; }
  function load() {
    var who = session;
    return call("/orders").then(function (r) {
      if (session !== who) return;
      var rows = r.orders, until = r.certificate_until && new Date(r.certificate_until);
      document.getElementById("fl-certificate").textContent = !until ? "The TWINT certificate is missing or cannot be read. Nobody can pay."
        : until < new Date() ? "The TWINT certificate has expired. Nobody can pay until it is replaced." : "The TWINT certificate is valid until " + date(until) + ".";
      box.hidden = false;
      document.getElementById("fl-noorders").hidden = rows.length > 0;
      body.innerHTML = rows.map(function (o) {
        var act = o.status === "pending" ? "Not paid<br>" + button("confirm", "Open by hand")
          : o.status === "paid" ? "Open until " + date(o.access_until) + "<br>" + (o.mailed ? "" : button("confirm", "Send receipt again") + " ") + button("revoke", "Close")
          : o.status === "failed" ? "Cancelled or expired" : "Closed";
        return '<tr data-id="' + esc(o.id) + '" data-label="' + esc(o.reference + ", " + o.price + ", " + o.company) + '"><td><strong>' +
          esc(o.reference) + "</strong></td><td>" + date(o.created_at) + "</td><td>" + esc(o.price) + "</td><td>" +
          esc(o.company) + "<br>" + esc(o.name) + "<br>" + esc(o.email) + "</td><td>" + act + "</td></tr>";
      }).join("");
    });
  }
  body.addEventListener("click", function (ev) {
    var b = ev.target.closest("[data-act]"); if (!b) return;
    var row = b.closest("tr"), act = b.dataset.act;
    if (!window.confirm(act === "revoke" ? "Close the access for " + row.dataset.label + "? This does not refund the payment."
      : b.textContent + " for " + row.dataset.label + "? Check first that the payment has arrived.")) return;
    b.disabled = true;
    call("/" + act, row.dataset.id).then(function (r) {
      note.textContent = act === "revoke" ? "Access closed." : r.mailed ? "Access open. The buyer has been sent the receipt."
        : "Access open, but the email to the buyer failed. Please try sending it again.";
      return load();
    }).catch(function () { b.disabled = false; note.textContent = "That did not work. Please try again."; });
  });
  document.addEventListener("sfr:session", function (ev) {
    var s = ev.detail.session, staff = s && ev.detail.access && ev.detail.access.access === "staff";
    var same = staff && session && session.user.id === s.user.id;
    session = staff ? s : null;
    if (!staff) { box.hidden = true; body.innerHTML = ""; note.textContent = ""; return; }
    if (!same) load().catch(function () { box.hidden = false; note.textContent = "The orders could not be loaded. Please reload the page."; });
  });
})();
