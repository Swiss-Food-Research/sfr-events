/* SFR hub: Pulse tab. Loads stories from functions/v1/pulse (staff only until the tab is opened),
   filters them in the browser, shows one story at ?s=<id> and one Innovation Group at ?g=<slug>,
   and lets members mark a story useful. Pictures are SFR's own Innovation Group art.
   ?view=paper&p=<1-4> shows the weekly e-newspaper, drawn by pulse-paper.js.
   Stores nothing in the browser. Counts, through app.js (no cookie, no id): stories opened, clicks
   to the original reports, Useful votes, filters and searches. */
(function () {
  "use strict";
  var cfg = window.SFR_EVENTS || {};
  var FN = cfg.supabaseUrl + "/functions/v1/pulse";
  var root = document.getElementById("pulse");
  if (!root) return;
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var BASE = (document.querySelector('link[rel="icon"]') || {}).href || "";
  BASE = BASE.replace(/assets\/img\/favicon\.svg.*$/, "");

  // pipeline slug -> hub name, Design System icon, artwork (none for Non-Thermal Preservation yet), one line on the group
  var IG = {
    "zgl": ["Future Proof Farming", "future-oriented-farming", "farming",
      "Farming practice, soils, crops and livestock, and the policy that shapes them."],
    "digitalization": ["Digitalization", "digitalization", "digitalization",
      "Data, sensors, AI and software along the food chain."],
    "proteins4future": ["Proteins4Future", "protein4future", "proteins4future",
      "Plant, fermented and cultivated proteins, from ingredient to market."],
    "verpackung": ["Packaging", "packaging", "packaging",
      "Packaging materials, recycling, design and the rules that govern them."],
    "aquakultur": ["Aquaculture", "aquaculture", "aquaculture",
      "Fish, shellfish and algae farming: feed, fish health, regulation and the business of farming in water."],
    "bioconversion": ["Bioconversion", "bioconversion", "bioconversion",
      "Turning side streams and biomass into food, feed and materials with fermentation and other biological processes."],
    "nonthermalpreservation": ["Non-Thermal Preservation", "non-thermal-preservation", "",
      "High pressure, pulsed electric fields and other ways to keep food safe without heat, and the food safety questions around them."],
    "sustainablenutrition": ["Sustainable Nutrition", "sustainable-nutrition", "sustainable-nutrition",
      "Diets, health and the environmental footprint of what we eat."],
    "getreide-backwaren": ["Grains & Baked Goods", "bread-baked-goods", "grains-baked-goods",
      "Cereals, milling and baking, from field to loaf."],
    "insekten": ["Insects", "insects", "insects",
      "Insects as food and feed: rearing, processing and regulation."],
    "pilze": ["Fungi & Fungal Systems", "fungi", "fungi",
      "Mushrooms, mycelium and fungal fermentation for food."],
    "schokolade": ["Cocoa & Chocolate", "cocoa-chocolate", "cocoa-chocolate",
      "Cocoa supply, chocolate making and the rules that govern them."],
    "kaffee": ["Coffee", "coffee", "coffee",
      "Coffee from farm to cup: supply, processing, quality and regulation."]
  };
  var SCOPE = { swiss: "Switzerland", europe: "Europe", global: "Global" };
  var LANG = { de: "German", fr: "French", it: "Italian", nl: "Dutch", es: "Spanish" };
  var SOURCE = {   // newsletter senders appear by domain; a few get their usual name
    "lid.ch": "LID", "LID Landwirtschaftlicher Informationsdienst": "LID", "schweizerbauer.ch": "Schweizer Bauer", "foodaktuell.ch": "foodaktuell",
    "agroscope.ch": "Agroscope", "blv.admin.ch": "BLV", "blw.admin.ch": "BLW", "agridea.ch": "Agridea",
    "bauernzeitung.ch": "BauernZeitung", "fibl.org": "FiBL"
  };

  var session = null, access = null, data = null, can = false, started = false;
  var state = { scope: "all", ig: "", q: "", sort: "new", view: "feed", page: 1 };
  var issue = null, paper = null;   // the e-newspaper: the issue as served, and its renderer

  /* ------------------------------------------------------------------ counting */
  var titles = {};   // story id -> title, for the counts (the stats page shows titles, not ids)
  function remember(list) { (list || []).forEach(function (s) { titles[s.id] = s.title; }); }
  function count(kind, ref) { if (window.SFR && window.SFR.track) window.SFR.track(kind, ref); }
  function storyRef(id) { return id + "|" + (titles[id] || ""); }
  function host(u) { try { return new URL(u).hostname.replace(/^www\./, ""); } catch (e) { return ""; } }
  var lastTerm = "";
  var heroHead = $("#pl-hero-head") ? $("#pl-hero-head").innerHTML : "";
  var used = {};

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function note(msg, html) {
    var n = $("#pl-note");
    n.hidden = !msg;
    if (html) n.innerHTML = msg; else n.textContent = msg || "";
  }
  function srcName(s) {   // feed names carry notes in brackets; OpenAlex items are research papers
    var n = SOURCE[s] || String(s || "").replace(/\s*\(.*\)\s*$/, "");
    return n === "OpenAlex" ? "Research paper" : n;
  }
  function icon(name) {
    return '<span class="ig-icon" style="--icon:url(' + BASE + "assets/img/ig/" + name + '.svg)" aria-hidden="true"></span>';
  }
  function dayDiff(iso) {
    var a = new Date(iso), b = new Date();
    var d0 = Date.UTC(a.getFullYear(), a.getMonth(), a.getDate()), d1 = Date.UTC(b.getFullYear(), b.getMonth(), b.getDate());
    return Math.max(0, Math.round((d1 - d0) / 86400000));
  }
  function added(iso) {
    var d = dayDiff(iso);
    return d === 0 ? "Added today" : d === 1 ? "Added yesterday" : "Added " + d + " days ago";
  }
  function week(iso) {   // 0 this week (from Monday), 1 last week, 2 earlier
    var sinceMonday = (new Date().getDay() + 6) % 7, d = dayDiff(iso);
    return d <= sinceMonday ? 0 : d <= sinceMonday + 7 ? 1 : 2;
  }
  function lang(code) {
    var l = LANG[String(code || "").slice(0, 2).toLowerCase()];
    return l ? "original in " + l : "";
  }
  function sc(s) { return s.score != null ? s.score : (s.rel || 0) * 20; }   // finer 0-100 score, else the 1-5 rating
  function igsOf(s) { return (s.igs || []).filter(function (g) { return IG[g]; }); }
  function meta(s) {
    var m = [esc(srcName(s.source))];
    var l = lang(s.lang); if (l) m.push(l);
    var more = (s.sources || []).length - 1;
    if (more > 0) m.push("+" + more + (more === 1 ? " report" : " reports"));
    return m.join(" · ");
  }
  function voteBtn(s) {
    var label = s.mine ? "Marked useful" : "Useful";
    return '<button type="button" class="pl-vote' + (s.mine ? " is-on" : "") + '" data-vote="' + esc(s.id) +
      '" aria-pressed="' + (s.mine ? "true" : "false") + '">' + label + ' <span class="pl-n">' + (s.votes || 0) + "</span></button>";
  }
  function storyHref(s) { return "?s=" + encodeURIComponent(s.id); }
  function original(s, text) {
    return '<a href="' + esc(s.url) + '" rel="noopener" target="_blank" data-orig="' + esc(s.id) + '">' + (text || "Original") + ' <span aria-hidden="true">&#8599;</span></a>';
  }

  /* ------------------------------------------------------------------ pictures */
  function mainIg(s) { var g = igsOf(s); return state.ig && g.indexOf(state.ig) >= 0 ? state.ig : g[0] || ""; }
  function artUrl(g, size) {
    var a = g && IG[g] ? IG[g][2] : "";
    return BASE + "assets/img/ig-art/" + (a || "general-dark") + "-" + size + ".jpg";
  }
  /* ------------------------------------------------------------------ pieces */
  function chipsFor(s, also) {
    return igsOf(s).filter(function (g) { return g !== state.ig; }).map(function (g) {
      return '<span class="pl-igchip">' + icon(IG[g][1]) + (also ? "Also " : "") + esc(IG[g][0]) + "</span>";
    }).join("");
  }
  function kicker(s, withIg) {   // "Switzerland · Packaging" above a headline
    var k = [];
    if (SCOPE[s.scope]) k.push(SCOPE[s.scope]);
    var g = mainIg(s);
    if (withIg !== false && g) k.push(IG[g][0]);
    return k.length ? '<p class="np-kicker">' + esc(k.join(" · ")) + "</p>" : "";
  }
  function age(s) { return added(s.added).replace("Added ", ""); }
  function headline(s, cls) {
    return '<a class="np-hl ' + (cls || "") + '" href="' + storyHref(s) + '" data-open="' + esc(s.id) + '">' + esc(s.title) + "</a>";
  }
  function leadHtml(s, related) {
    var g = mainIg(s), others = igsOf(s).filter(function (x) { return x !== g; }).map(function (x) { return IG[x][0]; });
    var pic = '<figure class="np-lead-pic"><img src="' + artUrl(g, "card") + '" alt="" decoding="async">' +
      (g && !IG[g][2] ? '<span class="pl-pic-icon">' + icon(IG[g][1]) + "</span>" : "") + "</figure>";
    return '<article class="np-lead pl-in"><div class="np-lead-text">' + kicker(s) + headline(s, "np-hl-lead") +
      '<p class="np-lead-sum">' + esc(s.summary) + "</p>" +
      '<p class="np-meta">' + meta(s) + " · " + age(s) + (others.length ? " · also " + esc(others.join(", ")) : "") + "</p>" +
      '<div class="pl-actions">' + original(s, "Read the original") + voteBtn(s) + "</div>" +
      (related.length ? '<ul class="np-related">' + related.map(function (r) {
        return "<li>" + headline(r, "np-hl-sm") + ' <span class="np-meta np-nowrap">· ' + esc(IG[mainIg(r)] ? IG[mainIg(r)][0] : SCOPE[r.scope] || "") + "</span></li>";
      }).join("") + "</ul>" : "") +
      "</div>" + pic + "</article>";
  }
  function storyHtml(s) {   // a story in the ruled columns: kicker, headline, two lines of summary, source
    return '<article class="np-story pl-in">' + kicker(s) + headline(s) +
      '<p class="np-sum">' + esc(s.summary) + "</p>" +
      '<p class="np-meta">' + meta(s) + " · " + age(s) + "</p></article>";
  }
  function briefHtml(s) {
    return '<li class="np-brief">' + headline(s, "np-hl-sm") + '<p class="np-meta">' + esc([SCOPE[s.scope], IG[mainIg(s)] ? IG[mainIg(s)][0] : "", srcName(s.source)].filter(Boolean).join(" · ")) + "</p></li>";
  }
  function rowHtml(s, i) {
    var chips = chipsFor(s, !!state.ig);
    return '<article class="pl-row pl-in" style="--i:' + Math.min(i, 8) + '">' +
      '<div class="pl-row-when"><span class="pl-added">' + age(s).replace(/^./, function (c) { return c.toUpperCase(); }) +
      "</span>" + (SCOPE[s.scope] ? '<span class="muted">' + SCOPE[s.scope] + "</span>" : "") + "</div>" +
      '<div class="pl-row-main"><a class="pl-row-title" href="' + storyHref(s) + '" data-open="' + esc(s.id) + '">' + esc(s.title) + "</a>" +
      '<p class="pl-summary">' + esc(s.summary) + "</p>" +
      '<p class="item-meta pl-row-meta"><span>' + meta(s) + "</span>" + chips + "</p></div>" +
      '<div class="pl-actions pl-row-act">' + original(s) + voteBtn(s) + "</div></article>";
  }

  /* ------------------------------------------------------------------ front page */
  function byScore(a, b) { return sc(b) - sc(a) || (a.added < b.added ? 1 : -1); }
  function frontHtml(list) {
    var taken = {}, take = function (s) { if (s) taken[s.id] = true; return s; };
    var free = function (s) { return !taken[s.id]; };
    var thisWeek = list.filter(function (s) { return dayDiff(s.added) < 7; });
    var lead = take(pickLead(list, {}));
    if (!lead) return "";
    var lg = igsOf(lead);
    var related = thisWeek.filter(function (s) { return free(s) && igsOf(s).some(function (g) { return lg.indexOf(g) >= 0; }); })
      .sort(byScore).slice(0, 2).map(take);
    var useful = thisWeek.filter(function (s) { return (s.votes || 0) > 0; })
      .sort(function (a, b) { return b.votes - a.votes || byScore(a, b); }).slice(0, 5);
    useful.forEach(take);
    var briefs = thisWeek.filter(function (s) { return free(s) && s.scope !== "swiss"; }).sort(byScore).slice(0, 4).map(take);
    var cols = list.filter(free).slice(0, 9).map(take);
    var per = Math.ceil(cols.length / 3), col = function (i) { return cols.slice(i * per, i * per + per).map(storyHtml).join(""); };
    var signedIn = !!session;
    var side = '<aside class="np-side">' +
      '<h2 class="np-side-head">Most useful this week</h2>' +
      (useful.length ? '<ol class="np-useful">' + useful.map(function (s) {
        return "<li>" + headline(s, "np-hl-sm") + '<p class="np-meta">' + esc(IG[mainIg(s)] ? IG[mainIg(s)][0] : "") + " · " +
          s.votes + (s.votes === 1 ? " member" : " members") + "</p></li>";
      }).join("") + "</ol>" : '<p class="np-meta np-none">No votes yet. Members mark stories useful.</p>') +
      '<h2 class="np-side-head">Europe and world</h2><ul class="np-briefs">' + briefs.map(briefHtml).join("") + "</ul>" +
      '<div class="np-members"><p class="np-kicker">Members only</p><p class="np-members-t">Funding calls and tenders</p>' +
      '<p class="np-meta">Open calls and public tenders matched to your Innovation Groups are coming to Pulse for members.</p>' +
      '<p class="np-members-act">' + (signedIn ? "" : '<button class="btn btn-sm btn-secondary" type="button" data-pl-signin>Sign in</button> ') +
      '<a href="' + esc(root.dataset.membership || "") + '">Become a member</a></p></div></aside>';
    // one block per Innovation Group with its three newest stories, busiest groups first
    var n = {};
    thisWeek.forEach(function (s) { igsOf(s).forEach(function (g) { n[g] = (n[g] || 0) + 1; }); });
    var groups = Object.keys(n).sort(function (a, b) { return n[b] - n[a]; }).slice(0, 8);
    var band = groups.map(function (g) {
      var top = list.filter(function (s) { return igsOf(s).indexOf(g) >= 0; }).slice(0, 3);
      return '<section class="np-group"><h3 class="np-group-head"><a href="?g=' + g + '" data-ig="' + g + '">' + icon(IG[g][1]) +
        esc(IG[g][0]) + ' <span aria-hidden="true">&rsaquo;</span></a></h3><ul>' +
        top.map(function (s) { return "<li>" + headline(s, "np-hl-sm") + "</li>"; }).join("") + "</ul></section>";
    }).join("");
    front.shown = taken;
    return '<div class="np-top"><div class="np-main">' + leadHtml(lead, related) +
      '<div class="np-cols"><div class="np-col">' + col(0) + '</div><div class="np-col">' + col(1) + '</div><div class="np-col">' + col(2) + "</div></div>" +
      "</div>" + side + "</div>" +
      (band ? '<div class="np-band">' + band + "</div>" : "");
  }
  var front = { shown: {} };

  /* ------------------------------------------------------------------ masthead */
  function renderHero(mode, s) {   // mode: feed, group or story
    var hero = $("#pl-hero"), head = $("#pl-hero-head");
    var g = mode === "group" ? state.ig : mode === "story" ? mainIg(s) : "";
    hero.classList.toggle("np-mast-group", mode === "group");
    hero.classList.toggle("np-mast-story", mode === "story");
    if (mode === "group") {
      head.innerHTML = '<p class="np-title np-title-sm"><a href="./" data-ig="">Pulse</a></p>' +
        '<h1 class="np-group-title">' + icon(IG[g][1]) + esc(IG[g][0]) + '</h1><p class="np-tagline">' + esc(IG[g][3]) + "</p>";
    } else if (mode === "story") {
      head.innerHTML = '<p class="np-title np-title-sm"><a href="./" data-back>Pulse</a>' + (g ? ' <span class="np-title-ig">· ' + esc(IG[g][0]) + "</span>" : "") + "</p>";
    } else {
      head.innerHTML = heroHead;
    }
    var now = new Date();
    $("#np-date").textContent = now.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
    var wk = data ? data.stories.filter(function (x) { return dayDiff(x.added) < 7; }).length : 0;
    $("#np-count").textContent = wk ? wk + " stories in the last seven days" : "";
  }

  /* ------------------------------------------------------------------ feed */
  function sorted(list) {
    var l = list.slice();
    if (state.sort === "new") l.sort(function (a, b) { return a.added.slice(0, 10) < b.added.slice(0, 10) ? 1 : a.added.slice(0, 10) > b.added.slice(0, 10) ? -1 : sc(b) - sc(a); });
    else if (state.sort === "votes") l.sort(function (a, b) { return (b.votes || 0) - (a.votes || 0) || sc(b) - sc(a) || (a.added < b.added ? 1 : -1); });
    return l;   // "rel": the server's order (score, then newest)
  }
  function matches(s) {
    if (state.scope !== "all" && s.scope !== state.scope) return false;
    if (state.ig && (s.igs || []).indexOf(state.ig) < 0) return false;
    if (state.q) {
      var hay = (s.title + " " + s.summary + " " + s.source + " " + igsOf(s).map(function (g) { return IG[g][0]; }).join(" ")).toLowerCase();
      if (hay.indexOf(state.q) < 0) return false;
    }
    return true;
  }
  function pickLead(list, skip) {   // the most relevant story of the last three days, newest first
    var recent = list.filter(function (s) { return dayDiff(s.added) <= 3 && !skip[s.id]; });
    recent.sort(function (a, b) { return sc(b) - sc(a) || (a.added < b.added ? 1 : -1); });
    return recent[0] || null;
  }
  function renderIgSelect() {   // every group, A to Z, with its number of stories; groups without stories greyed out
    var n = {};
    data.stories.forEach(function (s) { igsOf(s).forEach(function (g) { n[g] = (n[g] || 0) + 1; }); });
    var keys = Object.keys(IG).sort(function (a, b) { return IG[a][0].localeCompare(IG[b][0]); });
    var sel = $("#pl-ig");
    sel.innerHTML = '<option value="">All Innovation Groups</option>' + keys.map(function (g) {
        var k = n[g] || 0;
        return '<option value="' + g + '"' + (state.ig === g ? " selected" : "") + (k || state.ig === g ? "" : " disabled") + ">" +
          esc(IG[g][0]) + " (" + k + ")</option>";
      }).join("");
    sel.value = state.ig;
  }
  function rowsHtml(list, byWeek) {
    if (!list.length) return "";
    if (!byWeek) return '<section class="pl-week">' + list.map(rowHtml).join("") + "</section>";
    var heads = ["More this week", "Last week", "Earlier"], groups = [[], [], []];
    list.forEach(function (s) { groups[week(s.added)].push(s); });
    return groups.map(function (g, w) {
      return g.length ? '<section class="pl-week"><h2 class="np-section-head pl-week-head">' + heads[w] + "</h2>" + g.map(rowHtml).join("") + "</section>" : "";
    }).join("");
  }
  function renderFeed() {
    used = {};
    renderHero(state.ig ? "group" : "feed");
    var list = sorted(data.stories.filter(matches));
    var plain = !state.ig && !state.q && state.scope === "all" && state.sort === "new";
    var fr = $("#pl-front");
    fr.innerHTML = plain ? frontHtml(list) : "";
    fr.hidden = !plain;
    var rest = plain ? list.filter(function (s) { return !front.shown[s.id]; }) : list;
    var head = $("#pl-grid-head");
    head.hidden = plain || !list.length || state.sort === "new";   // newest: the week headings do the job
    head.textContent = state.sort === "votes" ? "Most useful" : state.sort === "rel" ? "Most relevant" : state.q ? "Search results" : "Latest";
    $("#pl-list").innerHTML = rowsHtml(rest, state.sort === "new");
    $("#pl-empty").hidden = list.length > 0;
  }

  /* ------------------------------------------------------------------ one story */
  function renderStory(s) {
    used = {};
    renderHero("story", s);
    var reports = (s.sources || []).map(function (r) {
      return '<li class="deck"><span><a class="deck-title" href="' + esc(r.url) + '" rel="noopener" target="_blank" data-orig="' + esc(s.id) + '">' + esc(r.title) + "</a>" +
        '<span class="muted pl-small"> · ' + esc(srcName(r.name)) + " · " + added(r.at).toLowerCase() + "</span></span>" +
        '<a class="btn btn-ghost btn-sm" href="' + esc(r.url) + '" rel="noopener" target="_blank" data-orig="' + esc(s.id) + '">Open &#8599;</a></li>';
    }).join("");
    var igs = igsOf(s).map(function (g) { return IG[g][0]; });
    $("#pl-story").innerHTML =
      '<p class="pl-back"><a href="' + feedHref() + '" data-back>&larr; Back to ' + (state.view === "paper" ? "the e-newspaper" : "Pulse") + "</a></p>" +
      '<p class="item-meta">' + (SCOPE[s.scope] ? SCOPE[s.scope] + " · " : "") + meta(s) + ' · <span class="pl-added">' + added(s.added) + "</span></p>" +
      '<h2 class="pl-story-title">' + esc(s.title) + "</h2>" +
      '<figure class="np-story-pic"><img src="' + artUrl(mainIg(s), "wide") + '" alt="" decoding="async">' +
      (mainIg(s) && !IG[mainIg(s)][2] ? '<span class="pl-pic-icon">' + icon(IG[mainIg(s)][1]) + "</span>" : "") + "</figure>" +
      '<section class="pl-card pl-summary-card"><p class="pl-ai"><span class="pl-badge">AI summary</span> Written by AI from the reports below. Check the originals before you quote it.</p>' +
      '<p class="pl-lead-summary">' + esc(s.summary) + "</p>" +
      (igs.length ? '<p class="pl-small muted">Innovation Groups: ' + esc(igs.join(", ")) + "</p>" : "") + "</section>" +
      '<h3 class="pl-h3">Reported by</h3><ul class="decks">' + reports + "</ul>" +
      '<div class="pl-actions pl-story-actions">' + voteBtn(s) +
      '<a href="mailto:contact@swissfoodresearch.ch?subject=' + encodeURIComponent("Pulse: wrong summary") + "&body=" +
      encodeURIComponent(location.href) + '">Report a wrong summary</a></div>';
    document.title = s.title + " | Pulse | Swiss Food Research";
  }

  /* ------------------------------------------------------------------ loading */
  function headers() {
    var h = {};
    if (session) h.Authorization = "Bearer " + session.access_token;
    return h;
  }
  function closed(status, body) {
    var signedIn = !!session;
    $("#pl-feed").hidden = true; $("#pl-story").hidden = true; hidePaper();
    if (body && body.detail === "no_issue") {
      $("#pl-hero").hidden = false;
      note('There is no e-newspaper yet. The next issue appears on Monday. <a href="./" data-view="feed">Read the latest stories</a>', true);
    } else if (body && body.detail === "not_open_yet") {
      note(signedIn ? "Pulse is in a test run and opens to everyone in December. Staff can preview it now."
                    : 'Pulse is in a test run and opens to everyone in December. Staff can preview it after <a href="#" data-pl-signin>signing in</a>.', !signedIn);
    } else if (body && body.detail === "members_only") {
      var join = ($("#pulse") && $("#pulse").dataset.membership) || "/en/membership/";
      note(signedIn ? 'Pulse is for Swiss Food Research members. Your email address does not belong to a member organisation. ' +
                      '<a href="' + join + '" target="_blank" rel="noopener">Become a member</a>'
                    : 'Pulse is for Swiss Food Research members. <a href="#" data-pl-signin>Sign in</a> with your work email, or ' +
                      '<a href="' + join + '" target="_blank" rel="noopener">become a member</a>.', true);
    } else if (status === 404) {
      note('This story is no longer in Pulse. <a href="./" data-back>Back to Pulse</a>', true);
    } else {
      note("Pulse could not be loaded. Please try again later.");
    }
  }
  function param(k) { return new URLSearchParams(location.search).get(k); }
  function paperHref(n) { return location.pathname + "?view=paper" + (n > 1 ? "&p=" + n : ""); }
  function feedHref() { return state.view === "paper" ? paperHref(state.page) : location.pathname + (state.ig ? "?g=" + encodeURIComponent(state.ig) : ""); }
  function showFeed() {
    $("#pl-story").hidden = true; $("#pl-feed").hidden = false;
    hidePaper(); $("#pl-hero").hidden = false;
    $("#pl-filters").hidden = false; $("#pl-view").hidden = !data.paper;
    renderIgSelect(); renderFeed();
    document.title = (state.ig ? IG[state.ig][0] + " | " : "") + "Pulse | Swiss Food Research";
  }

  /* ------------------------------------------------------------------ e-newspaper */
  function hidePaper() { $("#pl-paper").hidden = true; }
  function showPaper() {
    $("#pl-feed").hidden = true; $("#pl-story").hidden = true; $("#pl-filters").hidden = true; $("#pl-hero").hidden = true;
    $("#pl-paper").hidden = false;
    $$("[data-ep-page]", $("#ep-tabs")).forEach(function (a) {
      var on = +a.getAttribute("data-ep-page") === state.page;
      a.classList.toggle("is-on", on);
      if (on) { a.setAttribute("aria-current", "page"); a.parentNode.scrollLeft = a.offsetLeft - a.parentNode.offsetLeft - 20; }
      else a.removeAttribute("aria-current");
    });
    $("#ep-page").innerHTML = paper.render(state.page);
    document.title = window.PulsePaper.PAGES[state.page - 1] + " | Pulse e-newspaper | Swiss Food Research";
    note("");
  }
  function setIssue(body) {
    issue = body.issue;
    remember(Object.keys((issue.body || {}).stories || {}).map(function (k) { return { id: k, title: issue.body.stories[k].title }; }));
    paper = window.PulsePaper.make(issue, { IG: IG, SCOPE: SCOPE, base: BASE, esc: esc, icon: icon, srcName: srcName, lang: lang,
                                            href: paperHref, staff: body.role === "staff" });
  }
  function loadIssue() {
    return fetch(FN + "?issue=latest", { headers: headers() }).then(function (r) {
      return r.json().then(function (b) {
        if (!r.ok) { closed(r.status, b); return false; }
        setIssue(b); return true;
      });
    });
  }
  function openPaper() {
    state.view = "paper"; state.ig = "";
    state.page = Math.max(1, Math.min(4, parseInt(param("p"), 10) || 1));
    if (paper) { showPaper(); window.scrollTo(0, 0); return; }
    $("#pl-feed").hidden = true; $("#pl-story").hidden = true;
    note("Loading the e-newspaper…");
    loadIssue().then(function (ok) {
      if (!ok || param("view") !== "paper") return;   // refused, or the reader has moved on
      count("pl_filter", "view: e-newspaper");
      showPaper(); window.scrollTo(0, 0);
    }).catch(function () { closed(0, null); });
  }
  function staffAct(btn) {
    var act = btn.getAttribute("data-ep-act"), item = btn.getAttribute("data-ep-item");
    if (act === "hold" && issue.live && !window.confirm("Take this issue away from members?")) return;
    btn.disabled = true;
    var fail = function () { btn.disabled = false; if (window.SFR) window.SFR.toast("That could not be saved. Please try again."); };
    fetch(FN, { method: "POST", headers: Object.assign({ "Content-Type": "application/json" }, headers()),
                body: JSON.stringify(Object.assign({ issue: issue.date, action: act }, item ? { item: item } : {})) })
      .then(function (r) {
        if (!r.ok) { fail(); return; }
        return loadIssue().then(function (ok) { if (ok) showPaper(); });
      }).catch(fail);
  }

  function show() {
    var id = param("s"), g = param("g");
    if (!id && param("view") === "paper") { openPaper(); return; }
    if (!id) state.view = "feed";
    state.ig = g && IG[g] ? g : "";
    if (!id && data) { showFeed(); window.scrollTo(0, 0); return; }   // stories already loaded
    note("Loading Pulse…");
    var url = FN + (id ? "?item=" + encodeURIComponent(id) : "?days=14");
    fetch(url, { headers: headers() }).then(function (r) {
      return r.json().then(function (b) { return { ok: r.ok, status: r.status, body: b }; });
    }).then(function (res) {
      if (!res.ok) { closed(res.status, res.body); return; }
      can = !!res.body.can_vote;
      remember(res.body.stories);
      if (id) {
        $("#pl-feed").hidden = true; $("#pl-story").hidden = false;
        hidePaper(); $("#pl-hero").hidden = false;
        renderStory(res.body.stories[0]);
        count("pl_story", storyRef(res.body.stories[0].id));
      } else {
        data = res.body;
        showFeed();
      }
      note("");
      window.scrollTo(0, 0);
    }).catch(function () { closed(0, null); });
  }
  function go(href) { history.pushState({}, "", href); show(); }

  /* ------------------------------------------------------------------ votes */
  function vote(id, btn) {
    if (!session) { if (window.SFR) window.SFR.openDialog(); return; }
    if (!can) { if (window.SFR) window.SFR.toast("Votes are for members of Swiss Food Research."); return; }
    var on = btn.getAttribute("aria-pressed") !== "true";
    btn.disabled = true;
    fetch(FN, { method: "POST", headers: Object.assign({ "Content-Type": "application/json" }, headers()),
                body: JSON.stringify({ item: id, on: on }) })
      .then(function (r) { return r.json().then(function (b) { return { ok: r.ok, body: b }; }); })
      .then(function (res) {
        btn.disabled = false;
        if (!res.ok) { if (window.SFR) window.SFR.toast("Your vote could not be saved."); return; }
        if (res.body.mine) count("pl_vote", storyRef(id));
        ((data && data.stories) || []).forEach(function (s) { if (s.id === id) { s.votes = res.body.votes; s.mine = res.body.mine; } });
        $$('[data-vote="' + id + '"]').forEach(function (b) {
          b.classList.toggle("is-on", res.body.mine);
          b.setAttribute("aria-pressed", res.body.mine ? "true" : "false");
          b.innerHTML = (res.body.mine ? "Marked useful" : "Useful") + ' <span class="pl-n">' + res.body.votes + "</span>";
        });
      })
      .catch(function () { btn.disabled = false; });
  }

  /* ------------------------------------------------------------------ events */
  function setIg(g) {
    state.ig = g && IG[g] ? g : "";
    if (state.ig) count("pl_filter", "group: " + IG[state.ig][0]);
    if (state.view === "paper") { state.view = "feed"; go(feedHref()); return; }   // a new page, so Back returns to the issue
    history.replaceState({}, "", feedHref());
    if (!data) { go(feedHref()); return; }
    if (!$("#pl-story").hidden) { showFeed(); }
    else { renderIgSelect(); renderFeed(); document.title = (state.ig ? IG[state.ig][0] + " | " : "") + "Pulse | Swiss Food Research"; }
    var top = $("#pl-hero"); if (top && top.scrollIntoView) window.scrollTo(0, 0);
  }
  document.addEventListener("click", function (e) {
    var o = e.target.closest("[data-orig]");
    if (o && root.contains(o)) {
      var h = host(o.href), id = o.getAttribute("data-orig");
      count("pl_source", h + "|" + id + "|" + (titles[id] || ""));
      return;
    }
  });
  document.addEventListener("click", function (e) {
    var t = e.target.closest("[data-open],[data-back],[data-vote],[data-pl-signin],[data-scope],[data-ig],[data-view],[data-ep-page],[data-ep-act]");
    if (!t || !(root.contains(t) || $("#pl-hero").contains(t))) return;
    if (t.hasAttribute("data-vote")) { e.preventDefault(); e.stopPropagation(); vote(t.getAttribute("data-vote"), t); }
    else if (t.hasAttribute("data-open")) { e.preventDefault(); go("?s=" + encodeURIComponent(t.getAttribute("data-open"))); }
    else if (t.hasAttribute("data-ep-act")) { staffAct(t); }
    else if (t.hasAttribute("data-ep-page")) {
      e.preventDefault(); go(paperHref(+t.getAttribute("data-ep-page")));
      var h1 = $("#ep-h"); if (h1) h1.focus({ preventScroll: true });
    } else if (t.hasAttribute("data-view")) {
      e.preventDefault();
      var v = t.getAttribute("data-view");
      if (v === "paper") go(paperHref(1)); else { state.view = "feed"; go(feedHref()); }
    }
    else if (t.hasAttribute("data-back")) { e.preventDefault(); go(feedHref()); }
    else if (t.hasAttribute("data-pl-signin")) { e.preventDefault(); if (window.SFR) window.SFR.openDialog(); }
    else if (t.hasAttribute("data-scope")) {
      state.scope = t.getAttribute("data-scope");
      if (SCOPE[state.scope]) count("pl_filter", "region: " + SCOPE[state.scope]);
      $$("[data-scope]").forEach(function (c) { var on = c === t; c.classList.toggle("is-on", on); c.setAttribute("aria-pressed", on); });
      renderFeed();
    } else if (t.hasAttribute("data-ig")) { e.preventDefault(); setIg(t.getAttribute("data-ig")); }
  });
  var qTimer = null, sTimer = null;
  $("#pl-q").addEventListener("input", function (e) {
    clearTimeout(qTimer);
    qTimer = setTimeout(function () { state.q = e.target.value.trim().toLowerCase(); if (data) renderFeed(); }, 150);
    clearTimeout(sTimer);
    sTimer = setTimeout(function () {   // count a finished search term, not every keystroke
      var t = state.q;
      if (t.length >= 3 && t !== lastTerm && t.indexOf("@") < 0) { lastTerm = t; count("pl_search", t); }
    }, 1500);
  });
  $("#pl-ig").addEventListener("change", function (e) { setIg(e.target.value); });
  $("#pl-sort").addEventListener("change", function (e) {
    state.sort = e.target.value; if (data) renderFeed();
    if (state.sort !== "new") count("pl_filter", "sort: " + e.target.options[e.target.selectedIndex].text);
  });
  window.addEventListener("popstate", show);

  function start(s, a) {
    var uid = function (x) { return x && x.user ? x.user.id : null; };
    var changed = !started || uid(session) !== uid(s);   // not on a token refresh
    session = s; access = a;
    $$("[data-pl-signin]").forEach(function (b) { b.hidden = !!s; });
    if (changed) { started = true; data = null; issue = paper = null; show(); }
  }
  document.addEventListener("sfr:session", function (e) { start(e.detail.session, e.detail.access); });
  setTimeout(function () { if (!started) start(null, null); }, 4000);   // sign-in check did not answer
})();
