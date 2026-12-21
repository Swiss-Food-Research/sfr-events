/* SFR hub: the Pulse e-newspaper. Draws the four pages of a weekly issue (functions/v1/pulse?issue=latest, made by
   sfr-pulse) for pulse.js, which loads the issue, handles clicks and holds the group names in `h`.
   Every part is optional: a missing story, figure, chart or picture leaves out its block and no more. */
window.PulsePaper = (function () {
  "use strict";
  var PAGES = ["Front page", "Switzerland", "Europe and world", "Innovation Groups"];
  var MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

  function make(issue, h) {
    var b = issue.body || {}, stories = b.stories || {}, esc = h.esc, IG = h.IG;
    var S = function (ref) { return ref ? stories[ref.id || ref] || null : null; };
    var all = function (refs) { return (refs || []).filter(S); };
    var part = function (name) { return b[name] || {}; };
    var draft = !!h.staff;

    /* ---------------------------------------------------------------- pieces */
    function group(s) { return (s.igs || []).filter(function (g) { return IG[g]; })[0] || ""; }
    function photo(g, cls) {
      return '<img' + (cls ? ' class="' + cls + '"' : "") + ' src="' + h.base + "assets/img/ig/" + IG[g][1] + '.webp" alt="" loading="lazy" decoding="async">';
    }
    function hasPhoto(g) { return !!(g && IG[g] && IG[g][2]); }   // Non-Thermal Preservation has no picture yet
    function kicker(s, scope) {
      var k = [scope === false ? "" : h.SCOPE[s.scope], group(s) ? IG[group(s)][0] : ""].filter(Boolean);
      return k.length ? '<p class="np-kicker">' + esc(k.join(" · ")) + "</p>" : "";
    }
    function title(s) { return String(s.title || "").replace(/^CELEX:\S+:\s*/, ""); }
    function head(id, cls) {
      var s = S(id), l = String(s.lang || "").slice(0, 2).toLowerCase();
      return '<a class="np-hl' + (cls ? " " + cls : "") + '" href="?s=' + encodeURIComponent(id) + '" data-open="' + esc(id) + '"' +
        (/^(de|fr|it|nl|es)$/.test(l) ? ' lang="' + l + '"' : "") + ">" + esc(title(s)) + "</a>";
    }
    function source(s) { return esc([h.srcName(s.source), h.lang(s.lang)].filter(Boolean).join(" · ")); }
    function meta(s) { return '<p class="np-meta">' + source(s) + "</p>"; }
    function sum(text) { return text ? '<p class="ep-sum">' + esc(text) + "</p>" : ""; }
    function dropBtn(id) {
      return draft ? '<button type="button" class="ep-drop" data-ep-act="drop" data-ep-item="' + esc(id) + '">Remove this figure</button>' : "";
    }
    function big(f) { return '<span class="ep-big">' + esc(f.value) + "</span>"; }
    function figurePanel(id) {
      var s = S(id), f = s.figure, f2 = s.figure2;
      return '<div class="ep-fig"><p>' + esc(f.label) + '</p><div class="ep-duo"><p>' + big(f) + "</p>" +
        (f2 ? "<p>" + big(f2) + esc(f2.label) + "</p>" : "") + "</div></div>" + dropBtn(id);
    }
    function visual(slot) {   // figure panel, picture, or the group's icon when its picture is already on the page
      var s = S(slot), g = group(s);
      if (slot.fig && s.figure) return figurePanel(slot.id);
      if (hasPhoto(slot.pic)) return photo(slot.pic, "ep-pic");
      return '<div class="ep-fig ep-fig-icon">' + (g ? h.icon(IG[g][1]) : "") + "</div>";
    }
    function card(slot) {
      var s = S(slot);
      return "<article>" + visual(slot) + kicker(s) + head(slot.id) + sum(s.summary) + meta(s) + "</article>";
    }
    function cards(slots, sec) {
      slots = all(slots);
      return slots.length ? '<div class="ep-3' + (sec ? " ep-sec" : "") + '">' + slots.map(card).join("") + "</div>" : "";
    }
    function brief(id) {
      var s = S(id);
      return "<article>" + kicker(s, false) + head(id) + sum(s.summary) + meta(s) + "</article>";
    }
    function numbers(ids) {
      ids = all(ids).filter(function (id) { return S(id).figure; });
      return ids.map(function (id) {
        var s = S(id), g = group(s);
        return '<div class="ep-num">' + (g ? h.icon(IG[g][1]) : "") + big(s.figure) +
          '<a href="?s=' + encodeURIComponent(id) + '" data-open="' + esc(id) + '">' + esc(s.figure.label) + "</a>" +
          '<span class="ep-num-src">' + source(s) + "</span>" + dropBtn(id) + "</div>";
      });
    }
    function bars(c) {
      var top = Math.max.apply(null, c.rows.map(function (r) { return r.value; }));
      return '<div class="ep-bars">' + c.rows.map(function (r) {
        return "<div><p><span>" + esc(r.label) + "</span><strong>" + esc(r.shown) + "</strong></p><i" +
          (r.value === top ? ' class="lead"' : "") + ' style="width:' + (r.value / top * 100).toFixed(1) + '%"></i></div>';
      }).join("") + "</div>";
    }
    function dots(r) {   // a share as dots out of a hundred
      var n = Math.round(r.value), c = "";
      for (var i = 0; i < 100; i++) {
        c += '<circle cx="' + (i % 10 * 10 + 5) + '" cy="' + (Math.floor(i / 10) * 10 + 5) + '" r="3.6"' + (i >= 100 - n ? ' class="on"' : "") + "/>";
      }
      return '<div><svg viewBox="0 0 100 100" role="img" aria-label="' + n + ' of 100">' + c + "</svg><p><strong>" + esc(r.shown) + "</strong>" + esc(r.label) + "</p></div>";
    }
    function chart(c) {
      return '<p class="ep-chart-t">' + esc(c.title) + "</p>" +
        (c.kind === "share" ? '<div class="ep-dots">' + c.rows.map(dots).join("") + "</div>" : bars(c));
    }
    function when(iso) {
      var p = String(iso).split("-");
      return p[2] ? +p[2] + " " + MONTHS[p[1] - 1] + " " + p[0] : p[1] ? MONTHS[p[1] - 1] + " " + p[0] : p[0];
    }
    function run(n) {
      return '<header class="ep-run"><h1 tabindex="-1" id="ep-h">' + PAGES[n - 1] + "</h1><p><strong>Pulse</strong> · " + esc(date()) + " · Page " + n + " of 4</p></header>";
    }
    function date() {
      return new Date(issue.date + "T12:00:00").toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
    }
    function wide(slot, right) {   // a picture on the left, text and bars on the right
      var s = S(slot);
      return '<article class="ep-coffee">' + (hasPhoto(slot.pic) ? '<div class="ep-coffee-pic">' + photo(slot.pic) + "</div>" : "") +
        '<div class="ep-coffee-t">' + kicker(s) + head(slot.id) + sum(s.summary) + right + meta(s) + "</div></article>";
    }

    /* ---------------------------------------------------------------- pages */
    function front() {
      var f = part("front"), l = S(f.lead), nums = numbers(f.figures);
      var inside = [[2, all([part("swiss").feature])[0]], [3, all([part("world").feature])[0]], [4, all((b.groups || []))[0]]];
      var seen = {};
      return '<header class="ep-mast"><p><strong>' + esc(date()) + "</strong>The week in agro-food and nutrition</p>" +
        '<h1 class="ep-title" tabindex="-1" id="ep-h">Pulse</h1><p>' + (b.count ? "<strong>" + b.count + " stories selected</strong>in the last seven days" : "") + "</p></header>" +
        (l ? '<article class="ep-hero">' + (hasPhoto(f.lead.pic) ? photo(f.lead.pic) : "") + '<div class="ep-hero-t">' +
          (l.figure ? '<div class="ep-hero-fig">' + big(l.figure) + "<p>" + esc(l.figure.label) + "</p>" + dropBtn(f.lead.id) + "</div>" : "") +
          kicker(l) + head(f.lead.id) + sum(l.summary) + meta(l) + "</div></article>" : "") +
        cards(f.seconds) +
        (nums.length ? '<section class="ep-dark"><h2>The week in figures</h2><div class="ep-4">' + nums.join("") + "</div></section>" : "") +
        '<nav class="ep-inside" aria-label="Inside this issue">' + inside.map(function (x) {
          var s = S(x[1]), g = "";
          if (s) g = [x[1].pic].concat(s.igs || []).filter(function (k) { return hasPhoto(k) && !seen[k]; })[0] || "";
          if (!g && x[0] === 4) g = ["sustainablenutrition", "bioconversion", "pilze"].filter(function (k) { return !seen[k]; })[0];
          seen[g] = true;
          return '<a class="ep-tile" href="' + h.href(x[0]) + '" data-ep-page="' + x[0] + '">' + (g ? photo(g) : "") + '<span class="np-kicker">Page ' + x[0] + "</span>" +
            '<span class="ep-tile-t">' + PAGES[x[0] - 1] + '</span><span class="np-meta">' +
            esc(x[0] === 4 ? "A leading story from each of " + (b.groups || []).length + " groups" : s ? title(s) : "") + "</span></a>";
        }).join("") + "</nav>";
    }
    function swiss() {
      var w = part("swiss"), f = S(w.feature), nums = numbers(w.figures), side = w.side || {}, list = all(side.ids);
      var feature = f ? '<div class="ep-year' + (nums.length ? "" : " ep-solo") + '"><div class="ep-year-pic">' + (hasPhoto(w.feature.pic) ? photo(w.feature.pic) : "") + "<div>" +
        kicker(f, false) + head(w.feature.id, "ep-hl-b") + sum(f.summary) + meta(f) + "</div></div>" +
        (nums.length ? '<div class="ep-board"><h2>Switzerland in figures</h2>' + nums.join("") + "</div>" : "") + "</div>" : "";
      return run(2) + (feature || list.length ? '<div class="ep-split' + (feature && list.length ? "" : " ep-one") + '">' + (feature ? "<div>" + feature + "</div>" : "") +
        (list.length ? '<div class="ep-list"><h2 class="ep-h2">' + (side.kind === "policy" ? "Politics and rules" : "More from Switzerland") + "</h2>" +
          list.map(brief).join("") + "</div>" : "") + "</div>" : "") + cards(w.more, true);
    }
    function world() {
      var w = part("world"), f = S(w.feature), c = S(w.chart), left = "", right = "";
      var dates = all(w.dates).filter(function (id) { return S(id).date; });
      if (dates.length) {
        left = '<section><h2 class="ep-h2">What is coming</h2><ol class="ep-line">' + dates.map(function (id) {
          var s = S(id);
          return '<li><span class="when">' + esc(when(s.date.iso)) + "</span><div>" + head(id) + sum(s.date.what) + meta(s) + "</div></li>";
        }).join("") + "</ol></section>";
      } else if (all(w.briefs).length) {
        left = '<section class="ep-list"><h2 class="ep-h2">In brief</h2>' + all(w.briefs).map(brief).join("") + "</section>";
      }
      if (c) {
        right = '<section class="ep-chart"><h2 class="ep-h2">' + (c.chart ? "The chart of the week" : "Also worth reading") + "</h2>" + (c.chart ? chart(c.chart) + dropBtn(w.chart) : "") +
          '<div class="ep-chart-s">' + kicker(c) + head(w.chart) + sum(c.summary) + meta(c) + "</div></section>";
      }
      return run(3) + (f ? wide(w.feature, f.chart ? chart(f.chart) + dropBtn(w.feature.id) :
          f.figure ? '<div class="ep-hero-fig">' + big(f.figure) + "<p>" + esc(f.figure.label) + "</p>" + dropBtn(w.feature.id) + "</div>" : "") : "") +
        (left || right ? '<div class="ep-2 ep-sec' + (left && right ? "" : " ep-one") + '">' + left + right + "</div>" : "") + cards(w.more, true);
    }
    function groups() {
      var list = (b.groups || []).filter(function (x) { return S(x) && IG[x.g]; });
      return run(4) + '<p class="ep-sum ep-intro">The number shows how many stories concerned each group in the last seven days. A story can count for more than one group.</p>' +
        '<div class="ep-mosaic">' + list.map(function (x, i) {
          var s = S(x);
          return '<article class="ep-tile' + (i ? "" : " is-big") + '">' + (hasPhoto(x.g) ? photo(x.g) : "") +
            '<p class="ep-tile-h"><a href="?g=' + esc(x.g) + '" data-ig="' + esc(x.g) + '">' + h.icon(IG[x.g][1]) + "<span>" + esc(IG[x.g][0]) + "</span></a><b>" + (+x.n || 0) + "</b></p>" +
            head(x.id) + (i ? "" : sum(s.summary)) + meta(s) + "</article>";
        }).join("") + "</div>";
    }

    /* ---------------------------------------------------------------- frame */
    function staffBar() {
      if (!draft) return "";
      var at = issue.live_at ? new Date(issue.live_at).toLocaleString("en-GB", { weekday: "long", hour: "2-digit", minute: "2-digit", timeZone: "Europe/Zurich" }) : "";
      var text = issue.live ? "<strong>Published.</strong> Members can read this issue." :
        issue.held ? "<strong>Held back.</strong> Members do not see this issue until you publish it." :
        at ? "<strong>Draft.</strong> Members see this issue from " + esc(at) + ", Zurich time. Check the figures against the stories." :
        "<strong>Draft.</strong> Members see this issue once you publish it. Check the figures against the stories.";
      return '<div class="ep-staff" role="status"><p>' + text + "</p><div>" +
        (issue.dropped ? '<button type="button" class="btn btn-ghost btn-sm" data-ep-act="restore">Restore ' + issue.dropped + " removed</button>" : "") +
        (issue.held ? "" : '<button type="button" class="btn btn-secondary btn-sm" data-ep-act="hold">Hold back</button>') +
        (issue.live ? "" : '<button type="button" class="btn btn-primary btn-sm" data-ep-act="publish">Publish now</button>') + "</div></div>";
    }
    function link(n, cls, text) { return '<a class="btn ' + cls + '" href="' + h.href(n) + '" data-ep-page="' + n + '">' + text + "</a>"; }
    function render(n) {
      return staffBar() + '<div class="ep-sheet ep">' + [front, swiss, world, groups][n - 1]() +
        '<p class="ep-foot">Selected and summarised by AI. Read the original before you quote. Pictures are our own Innovation Group art, not photographs of the events reported.</p></div>' +
        '<nav class="ep-pager" aria-label="Turn page">' + (n > 1 ? link(n - 1, "btn-secondary", "&larr; " + PAGES[n - 2]) : "<span></span>") +
        "<span>Page " + n + " of 4</span>" + (n < 4 ? link(n + 1, "btn-primary", PAGES[n] + " &rarr;") : link(1, "btn-primary", "Back to front page")) + "</nav>";
    }
    return { render: render };
  }
  return { PAGES: PAGES, make: make };
})();
