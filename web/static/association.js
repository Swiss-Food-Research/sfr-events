/* Association page: documents served from SharePoint through the deck function (GET /deck?doc=<key>).
   Public documents open for everyone; minutes and financial papers of the members' assembly open for
   signed-in members and staff. Each opening by a signed-in person is logged (see the Privacy page). */
(function () {
  "use strict";
  var cfg = window.SFR_EVENTS || {};
  var FN = cfg.supabaseUrl + "/functions/v1/deck";
  var T = function (k, en) { var d = window.SFR_T || {}; return d[k] || en; };
  var buttons = Array.prototype.slice.call(document.querySelectorAll("[data-doc]"));
  if (!buttons.length || !cfg.supabaseUrl) return;

  function say(msg) {
    if (window.SFR && window.SFR.toast) window.SFR.toast(msg);
  }
  function failed(status) {
    say(status === 403 ? T("doc_no_access", "This document is for members of Swiss Food Research.") :
        T("doc_unavailable", "The document is not available right now."));
  }

  function open(b, session) {
    var label = b.querySelector(".label"), text = label ? label.textContent : "";
    var win = window.open("", "_blank");   // opened now, so pop-up blockers allow it
    if (label) label.textContent = T("doc_opening", "Opening ...");
    var headers = session ? { Authorization: "Bearer " + session.access_token } : {};
    fetch(FN + "?doc=" + encodeURIComponent(b.dataset.doc), { headers: headers })
      .then(function (r) { return r.json().then(function (body) { return { status: r.status, body: body }; }); })
      .then(function (res) {
        if (label) label.textContent = text;
        if (res.status === 200 && res.body.url) {
          if (win) win.location = res.body.url; else location.href = res.body.url;
        } else {
          if (win) win.close();
          if (res.status === 401 && window.SFR) window.SFR.openDialog(); else failed(res.status);
        }
      })
      .catch(function () { if (label) label.textContent = text; if (win) win.close(); failed(0); });
  }

  buttons.forEach(function (b) {
    b.addEventListener("click", function () {
      var sb = window.SFR && window.SFR.sb;
      if (!sb) { if (b.hasAttribute("data-public")) open(b, null); return; }
      sb.auth.getSession().then(function (r) {
        var s = r.data.session;
        if (!s && !b.hasAttribute("data-public")) { window.SFR.openDialog(); return; }
        open(b, s);
      });
    });
  });

  /* Show the lock as open once a member or staff person is signed in */
  function mark(session) {
    document.body.classList.toggle("as-signed-in", !!session);
  }
  if (window.SFR && window.SFR.sb) {
    window.SFR.sb.auth.getSession().then(function (r) { mark(r.data.session); });
    window.SFR.sb.auth.onAuthStateChange(function (_e, s) { mark(s); });
  }
})();
