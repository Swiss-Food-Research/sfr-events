/* Funding list (/funding-list/): shows the offer and the order form to visitors, and the programmes to buyers,
   members and staff. The buyer pays through a TWINT link that carries the order number; staff find the payment in
   the TWINT Business Portal and open the access in the orders table on this page. */
(function () {
  "use strict";
  var root = document.getElementById("fl");
  if (!root) return;
  var FN = window.SFR_EVENTS.supabaseUrl + "/functions/v1/funding-list?path=";
  var $ = function (id) { return document.getElementById(id); };
  var form = $("fl-form"), message = $("fl-message"), notice = $("fl-notice"), button = $("fl-pay");
  var offer = null, programmes = [], loadedFor = null;

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function date(d) {
    var p = String(d).split("-");
    return Number(p[2]) + " " + ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][p[1] - 1] + " " + p[0];
  }
  function say(text, error) { message.textContent = text || ""; message.classList.toggle("error", !!error); }
  function tell(text) { notice.textContent = text; notice.hidden = !text; }

  var ERRORS = {
    email: "Please enter a valid email address.",
    email_repeat: "The two email addresses differ.",
    name: "Please enter your name.",
    company: "Please enter your company.",
    terms: "Please accept the terms.",
    closed: "The list is not on sale at the moment.",
    member: "This address belongs to a member organisation. Sign in with it: the list is part of your membership.",
    busy: "Too many orders in a short time. Please try again in an hour.",
    price: "The price has changed. Please check it and order again.",
    other: "The order could not be placed. Nothing was charged. Please try again later."
  };

  function loadOffer() {
    return fetch(FN + "/offer").then(function (r) { if (!r.ok) throw new Error(); return r.json(); }).then(function (o) {
      offer = o;
      $("fl-count").textContent = o.programmes;
      $("fl-price").textContent = o.price;
      $("fl-terms-price").textContent = o.price + ", including " + o.vat_percent + "% VAT";
      $("fl-months").textContent = $("fl-terms-months").textContent = o.months + (o.months === 1 ? " month" : " months");
      button.textContent = "Order for " + o.price;
      $("fl-facts").hidden = false;
      form.hidden = !o.enabled;
      $("fl-closed").hidden = o.enabled;
    });
  }
  loadOffer().catch(function () { $("fl-closed").hidden = false; });

  form.addEventListener("submit", function (ev) {
    ev.preventDefault();
    var e = form.elements;
    button.disabled = true;
    say("Placing your order ...");
    fetch(FN + "/order", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: e.email.value, email_repeat: e.email_repeat.value, name: e.name.value,
        company: e.company.value, terms: e.terms.checked, website: e.website.value, price_rappen: offer.price_rappen })
    }).then(function (r) { return r.json(); }).then(function (b) {
      button.disabled = false;
      if (b.link && /^https:\/\//.test(b.link)) {
        say("");
        $("fl-ref").textContent = b.reference;
        $("fl-amount").textContent = offer.price;
        $("fl-address").textContent = e.email.value.trim();
        $("fl-twint").href = b.link;
        $("fl-order").hidden = true;
        $("fl-next").hidden = false;
        $("fl-next").focus();
        return;
      }
      say(ERRORS[b.field || b.detail] || ERRORS.other, true);
      if (b.field && e[b.field]) e[b.field].focus();
      if (b.detail === "price") loadOffer();
    }).catch(function () { button.disabled = false; say(ERRORS.other, true); });
  });
  function card(p) {
    var when = p.deadline ? "Deadline " + date(p.deadline)
      : p.opens_on && p.deadline_type === "upcoming / announced" ? "Opens " + date(p.opens_on)
      : p.deadline_type ? p.deadline_type.charAt(0).toUpperCase() + p.deadline_type.slice(1) : "";
    var meta = [p.funder, p.funding_type, p.stage, p.location, p.max_funding_chf ? "max. " + p.max_funding_chf : ""]
      .filter(Boolean).map(esc).join(" &middot; ");
    var likely = p.status === "likely" ? '<span class="fl-likely">Likely open in ' + esc(p.check_year || "the coming year") + "</span>" : "";
    var link = /^https?:\/\//i.test(p.link || "")
      ? '<a href="' + esc(p.link) + '" target="_blank" rel="noopener noreferrer">Open programme</a>' : "";
    return '<li class="pl-card fl-item"><h3>' + esc(p.name) + "</h3>" + likely + '<p class="muted">' + meta + "</p>" +
      (when ? '<p class="fl-when">' + esc(when) + "</p>" : "") + (p.project_topic ? "<p>" + esc(p.project_topic) + "</p>" : "") +
      '<p class="fl-foot">' + link + (p.verified_on ? '<span class="muted">Checked ' + date(p.verified_on) + "</span>" : "") + "</p></li>";
  }
  function draw() {
    var words = $("fl-search").value.toLowerCase().split(/\s+/).filter(Boolean);
    var hits = programmes.filter(function (p) {
      var t = [p.name, p.funder, p.funding_type, p.stage, p.location, p.project_topic].join(" ").toLowerCase();
      return words.every(function (w) { return t.indexOf(w) >= 0; });
    });
    $("fl-hits").textContent = hits.length + " of " + programmes.length + " programmes";
    $("fl-items").innerHTML = hits.map(card).join("");
  }
  $("fl-search").addEventListener("input", draw);
  function show(open) { $("fl-shop").hidden = open; $("fl-list").hidden = !open; }

  function loadList(session) {
    fetch(FN + "/list", { headers: { Authorization: "Bearer " + session.access_token } }).then(function (r) {
      return r.json().then(function (b) {
        if (loadedFor !== session.user.email) return;         // signed out or changed meanwhile
        if (r.status === 200) {
          programmes = b.programmes; draw(); show(true); tell("");
          $("fl-until").textContent = b.access_until ? "Your access runs until " + date(b.access_until) + "." : "Included in your membership.";
        } else if (r.status === 403) {
          tell("You are signed in as " + session.user.email + ". This address has no access at the moment. If you have just paid, we will email you once we have checked the payment.");
        } else { loadedFor = null; tell("The list could not be loaded. Please reload the page."); }
      });
    }).catch(function () { loadedFor = null; tell("The list could not be loaded. Please reload the page."); });
  }
  /* ---- staff: open the access once the payment shows in the TWINT Business Portal ---- */
  function staffCall(session, path, id) {
    return fetch(FN + path, { method: id ? "POST" : "GET", body: id ? JSON.stringify({ id: id }) : undefined,
      headers: { Authorization: "Bearer " + session.access_token, "Content-Type": "application/json" } })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); });
  }
  var staff = null;
  function loadOrders(session) {
    staff = session;
    return staffCall(session, "/orders").then(function (rows) {
      $("fl-staff").hidden = false;
      $("fl-noorders").hidden = rows.length > 0;
      $("fl-orders").innerHTML = rows.map(function (o) {
        var act = o.status === "pending" ? '<button class="btn btn-primary btn-sm" type="button" data-act="confirm">Payment received</button>'
          : o.status === "paid" ? "Open until " + date(o.access_until) + (o.mailed ? "" : ' <button class="btn btn-secondary btn-sm" type="button" data-act="confirm">Send email again</button>') +
            ' <button class="btn btn-ghost btn-sm" type="button" data-act="revoke">Refunded</button>'
          : "Closed";
        return '<tr data-id="' + esc(o.id) + '" data-label="' + esc(o.reference + ", " + o.price + ", " + o.company) + '"><td><strong>' + esc(o.reference) + "</strong></td><td>" +
          date(o.created_at.slice(0, 10)) + "</td><td>" + esc(o.price) + "</td><td>" + esc(o.company) + "<br>" + esc(o.name) + "<br>" + esc(o.email) + "</td><td>" + act + "</td></tr>";
      }).join("");
    }).catch(function () { $("fl-staff").hidden = false; $("fl-staff-message").textContent = "The orders could not be loaded. Please reload the page."; });
  }
  $("fl-orders").addEventListener("click", function (ev) {
    var b = ev.target.closest("[data-act]"); if (!b) return;
    var row = b.closest("tr"), revoke = b.dataset.act === "revoke";
    if (!window.confirm(revoke ? "Close the access for " + row.dataset.label + "? Refund the payment in the TWINT Business Portal yourself."
      : "Have you seen this payment in the TWINT Business Portal, with the full amount? " + row.dataset.label)) return;
    b.disabled = true;
    staffCall(staff, "/" + b.dataset.act, row.dataset.id).then(function (r) {
      $("fl-staff-message").textContent = revoke ? "Access closed." : r.mailed ? "Access opened. The buyer has been sent the receipt."
        : "Access opened, but the email to the buyer failed. Please try sending it again.";
      return loadOrders(staff);
    }).catch(function () { b.disabled = false; $("fl-staff-message").textContent = "That did not work. Please try again."; });
  });

  document.addEventListener("sfr:session", function (ev) {
    var s = ev.detail.session;
    if (!s) { loadedFor = null; programmes = []; $("fl-items").innerHTML = ""; show(false); $("fl-staff").hidden = true; $("fl-orders").innerHTML = ""; return; }
    if (loadedFor === s.user.email) return;
    loadedFor = s.user.email;
    loadList(s);
    if (ev.detail.access && ev.detail.access.access === "staff") loadOrders(s);
  });
  $("fl-signin").addEventListener("click", function () { window.SFR.openDialog(); });
})();
