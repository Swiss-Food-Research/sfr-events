/* Association page: documents served from SharePoint through the deck function (GET /deck?doc=<key>).
   Public documents open for everyone; minutes and financial papers of the members' assembly open for
   signed-in members and staff; the media library for staff and board members only. Each opening by a signed-in person is logged (see the Privacy page). */
(function () {
  "use strict";
  var cfg = window.SFR_EVENTS || {};
  var FN = cfg.supabaseUrl + "/functions/v1/deck";
  var T = function (k, en) { var d = window.SFR_T || {}; return d[k] || en; };
  var buttons = Array.prototype.slice.call(document.querySelectorAll("[data-doc]"));
  if ((!buttons.length && !document.querySelector("[data-media]")) || !cfg.supabaseUrl) return;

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

  /* Media library: GET /deck?media=list gives everyone the logos and signed-in staff and board members every
     file (master slides, templates); each file downloads through GET /deck?doc=<key>&mode=download. */
  var box = document.querySelector("[data-media]");
  var lock = document.querySelector("[data-media-lock]");
  function esc(s) {
    return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; });
  }
  function note(text) { box.innerHTML = '<p class="muted">' + esc(text) + "</p>"; }
  function download(b, session) {
    var label = b.querySelector(".label"), text = label ? label.textContent : "";
    if (label) label.textContent = T("doc_opening", "Opening ...");
    fetch(FN + "?mode=download&doc=" + encodeURIComponent(b.dataset.mediaDoc), { headers: session ? { Authorization: "Bearer " + session.access_token } : {} })
      .then(function (r) { return r.json().then(function (body) { return { status: r.status, body: body }; }); })
      .then(function (res) {
        if (label) label.textContent = text;
        if (res.status === 200 && res.body.url) location.href = res.body.url;
        else if (res.status === 401 && window.SFR) window.SFR.openDialog();
        else say(res.status === 403 ? T("media_no_access", "These files are for the office and the board of Swiss Food Research.")
                                    : T("doc_unavailable", "The document is not available right now."));
      })
      .catch(function () { if (label) label.textContent = text; say(T("doc_unavailable", "The document is not available right now.")); });
  }
  /* A readable label from the file name: "261216_SFR_Master-Slides-2027_v01.pdf" -> "Swiss Food Research Master
     Slides 2027" and "PDF"; "Logo-SFRBlack.png" -> "Swiss Food Research Logo Black" and "PNG". */
  var BRAND = /\bSFR\b|swiss food research/ig;
  function label(name) {
    var m = name.match(/\.([a-z0-9]+)$/i);
    var s = name.replace(/\.[a-z0-9]+$/i, "")
      .replace(/^\d{6,8}[_ -]+/, "")                 // date prefix (YYMMDD_)
      .replace(/[_ -]+v\d+([._]\d+)?$/i, "")          // version suffix (_v01)
      .replace(/([A-Z]+)([A-Z][a-z])/g, "$1 $2")       // SFRBlack -> SFR Black
      .replace(/([a-z])([A-Z])/g, "$1 $2")             // masterSlides -> master Slides
      .replace(/[_-]+/g, " ").replace(/\s+/g, " ").trim();
    if (BRAND.test(s)) s = "Swiss Food Research " + s.replace(BRAND, "").replace(/\s+/g, " ").trim();
    BRAND.lastIndex = 0;
    return { text: s || name, ext: m ? m[1].toUpperCase() : "" };
  }
  function render(files, all, session) {
    if (lock) lock.hidden = all;
    var signin = !all && !session ?
      '<button type="button" class="btn btn-secondary btn-sm" data-media-signin>' + esc(T("sign_in", "Sign in")) + "</button>" : "";
    if (!files.length) { box.innerHTML = signin || '<p class="muted">' + esc(T("media_empty", "No files yet.")) + "</p>"; return; }
    var groups = {}, order = [];
    files.forEach(function (f) {
      if (!(f.folder in groups)) { groups[f.folder] = []; order.push(f.folder); }
      groups[f.folder].push(f);
    });
    var headed = order.length > 1 || order[0] !== "";   // a single top-level group needs no heading
    box.innerHTML = order.map(function (g) {
      return '<div class="as-media-group">' + (headed ? '<h3 class="as-h3">' + esc(g || T("media_general", "General")) + "</h3>" : "") +
        '<ul class="as-list as-links">' +
        groups[g].map(function (f) {
          var l = label(f.filename);
          return '<li><button type="button" class="as-doc" data-media-doc="' + esc(f.key) + '" title="' + esc(f.filename) + '">' +
            '<span class="label">' + esc(l.text) + "</span>" + (l.ext ? ' <span class="as-ext">' + esc(l.ext) + "</span>" : "") +
            ' <span aria-hidden="true">&darr;</span></button></li>';
        }).join("") + "</ul></div>";
    }).join("") + signin;
  }
  var current = null;
  function loadMedia(session) {
    current = session;
    if (!box) return;
    note(T("media_loading", "Loading the files ..."));
    fetch(FN + "?media=list", { headers: session ? { Authorization: "Bearer " + session.access_token } : {} })
      .then(function (r) { return r.json().then(function (body) { return { status: r.status, body: body }; }); })
      .then(function (res) {
        if (res.status === 200) render(res.body.files || [], !!res.body.all, session);
        else note(T("doc_unavailable", "The document is not available right now."));
      })
      .catch(function () { note(T("doc_unavailable", "The document is not available right now.")); });
  }
  if (box) {
    box.addEventListener("click", function (e) {
      var t = e.target.closest("button");
      if (!t) return;
      if (t.hasAttribute("data-media-signin")) { if (window.SFR) window.SFR.openDialog(); return; }
      if (t.dataset.mediaDoc) download(t, current);
    });
  }

  /* Show the lock as open once a member or staff person is signed in */
  function mark(session) {
    document.body.classList.toggle("as-signed-in", !!session);
  }
  if (window.SFR && window.SFR.sb) {
    window.SFR.sb.auth.getSession().then(function (r) { mark(r.data.session); loadMedia(r.data.session); });
    window.SFR.sb.auth.onAuthStateChange(function (e, s) {
      mark(s);
      // a token refresh changes nothing the list depends on; sign-in and sign-out do
      if (e === "SIGNED_IN" || e === "SIGNED_OUT") loadMedia(s); else current = s;
    });
  } else {
    loadMedia(null);   // no sign-in library: the logos still show
  }
})();
