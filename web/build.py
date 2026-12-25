"""Build the static SFR event calendar from the events schema in Supabase.

    python web/build.py --out _site

Reads published events, programmes and decks; writes:
    _site/<de|fr|en>/index.html         hub home: next events, Pulse picks, free 1:1, Radicle, newsletter
    _site/<de|fr|en>/services|team|membership|imprint/   the other pages in German, French and English
    _site/index.html, services/, ...    forward to the visitor's language (chosen before, browser, else German)
    _site/events/index.html             upcoming events and the archive, with filters
    _site/events/<slug>/index.html      one page per SFR or Innovation Group event
    _site/<de|fr|en>/services/<id>/     one page per service (texts from the service finder)
    _site/robots.txt, sitemap.xml, llms.txt   for search engines and AI assistants
    _site/assets/...                    styles, script, logo, fonts, supabase-js
    data/events.json                    public event list (committed; keeps the repo active)

Partner events have no page of their own: the list links straight to the partner.
Slugs are assigned once and stored in events.event.slug, so shared links keep working.
Participant lists are never listed.
"""
from __future__ import annotations

import argparse
import base64
import os
import functools
import hashlib
import html
import json
import re
import shutil
import sys
import unicodedata
from collections import defaultdict
from datetime import date, datetime, time
from pathlib import Path

import psycopg
from urllib.parse import quote, quote_plus

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from sync.run import db_params  # noqa: E402
from web import attending as att  # noqa: E402
from web import members as mem  # noqa: E402
from web.i18n import DEFAULT_LANG, HTML_LANG, LANGS, js_strings, loc, tr  # noqa: E402

SUPABASE_URL = "https://iudsjtrdtncqqhswcnfu.supabase.co"
PUBLISHABLE_KEY = "sb_publishable_o-EAN8xKYr-dKhcoflQ5SQ_49go67yT"   # public by design
SITE_BASE = os.environ.get("SITE_BASE", "/")   # path of the site root on its host (www.swissfoodresearch.ch)
ORG = "Swiss Food Research"
CONTACT = "contact@swissfoodresearch.ch"
RADICLE_DAILY_CAP = 200   # keep in step with RADICLE_DAILY_CAP in supabase/functions/radicle-mcp
PULSE_DAILY_CAP = 200     # keep in step with PULSE_DAILY_CAP in supabase/functions/pulse-mcp
SITE_ORIGIN = os.environ.get("SITE_ORIGIN", "https://www.swissfoodresearch.ch")   # for hreflang links
# Pages in German, French and English under /de/, /fr/, /en/ (decision of 7 December 2026); everything
# else stays English. The language-neutral addresses (/, /services/, /team/, ...) forward to the visitor's
# language: the one chosen before, else the browser's, else German.
MULTI_PAGES = ("", "services/", "association/", "membership/", "members/", "team/", "imprint/", "newsletter/")
MEMBERSHIP_URL = f"{SITE_BASE}membership/"
HUB_DESCRIPTION = ("Swiss Food Research: upcoming Innovation Group meetings and network events, "
                   "agro-food news, Radicle \u2013 Knowledge and a free 1:1 session for your idea or project.")
EVENTS_DESCRIPTION = ("Events of Swiss Food Research: Innovation Group meetings, network events and partner events, "
                      "with presentations for members and participants.")

# Search engines and AI assistants (robots.txt, sitemap.xml, llms.txt, structured data; December 2026).
OG_IMAGE = "assets/img/logo-sfr-email.png"   # picture for shared links when a page has none of its own
SOCIAL = ("https://www.linkedin.com/company/swissfoodresearch/", "https://www.instagram.com/swissfoodresearch/",
          "https://www.youtube.com/channel/UCAtchYUQoPyKYzRbEj5twRw")
ORG_ID = f"{SITE_ORIGIN}{SITE_BASE}#organization"
ORG_URL = f"{SITE_ORIGIN}{SITE_BASE}de/"   # the root only forwards, so the German home page stands for the site   # one id, so every page's data points to the same organisation


def ld_script(data: dict) -> str:
    """schema.org data as JSON-LD; '</' is escaped so a text can never close the script element."""
    text = json.dumps({"@context": "https://schema.org", **data}, ensure_ascii=False, separators=(",", ":"))
    text = text.replace("</", "<\\/")
    return f'<script type="application/ld+json">{text}</script>\n'


def organization_ld(description: str = "") -> dict:
    """The association itself (home pages): name, address, logo and its profiles elsewhere."""
    out = {"@type": "Organization", "@id": ORG_ID, "name": ORG, "url": ORG_URL,
           "logo": f"{SITE_ORIGIN}{SITE_BASE}{OG_IMAGE}", "email": CONTACT,
           "address": {"@type": "PostalAddress", "streetAddress": "Technoparkstrasse 1", "postalCode": "8005",
                       "addressLocality": "Zürich", "addressCountry": "CH"},
           "areaServed": "CH", "sameAs": list(SOCIAL)}
    if description:
        out["description"] = description
    return out


IG_NAMES = {   # English display names; wiki names are German
    1: "Aquaculture", 2: "Grains & Baked Goods", 3: "Coffee", 4: "Packaging", 5: "Insects",
    6: "Digitalization", 7: "Proteins4Future", 8: "Non-Thermal Preservation", 9: "Bioconversion",
    10: "Cocoa & Chocolate", 11: "Fungi & Fungal Systems", 12: "Future Proof Farming",
    13: "Carbon", 14: "Sustainable Nutrition", 15: "Future Proof Farming Lucerne",
    16: "Future Proof Farming Jura", 17: "Future Proof Farming Bern / Espace Mittelland",
}
# Design System 2026 assets per IG: icon (assets/img/ig/<name>.svg) and picture (<name>.webp).
# Future Proof Farming and its regional groups share one set. Carbon (13) has none.
IG_ASSET = {
    1: "aquaculture", 2: "bread-baked-goods", 3: "coffee", 4: "packaging", 5: "insects",
    6: "digitalization", 7: "protein4future", 8: "non-thermal-preservation", 9: "bioconversion",
    10: "cocoa-chocolate", 11: "fungi", 12: "future-oriented-farming", 14: "sustainable-nutrition",
    15: "future-oriented-farming", 16: "future-oriented-farming", 17: "future-oriented-farming",
}
IG_NO_PICTURE = {"non-thermal-preservation"}
ONLINE = re.compile(r"\b(online|webinar|zoom|teams|virtual|virtuell|hybrid only|livestream)\b", re.I)
KIND_LABEL = {"ig": "Innovation Group", "sfr": "Network event", "external": "Partner event"}
# date box per kind: dark for network events run by Swiss Food Research, light with an orange base line
# for Innovation Group meetings, dashed for partner events
DATEBOX = {"sfr": "datebox-own", "ig": "datebox-ig", "external": "datebox-ext"}
# The Innovation Booster Future Food Farming has its icon behind the date, whichever group the event is in.
# Other Innovation Boosters have icons of their own, so the title must name this one ("FFF" counts).
BOOSTER_FFF = re.compile(r"innovation\s+booster.*(future\s+food\s+farming|\bfff\b)|"
                         r"(future\s+food\s+farming|\bfff\b).*innovation\s+booster", re.I)


def datebox_class(e: dict) -> str:
    return DATEBOX[e["kind"]] + (" datebox-booster" if BOOSTER_FFF.search(e["title"] or "") else "")


esc = lambda s: html.escape(s or "", quote=True)  # noqa: E731


# --------------------------------------------------------------------------- data

def slugify(text: str) -> str:
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    t = re.sub(r"[^a-zA-Z0-9]+", "-", t.lower()).strip("-")
    return re.sub(r"-{2,}", "-", t)[:60].rstrip("-") or "event"


def assign_slugs(conn, dry_run: bool) -> None:
    with conn.cursor() as cur:
        cur.execute("""select id, event_date, event_year, coalesce(title_en, title_src)
                       from events.event
                       where slug is null and published and removed_at is null and kind <> 'external'
                       order by id""")
        rows = cur.fetchall()
        cur.execute("select slug from events.event where slug is not null")
        taken = {r[0] for r in cur.fetchall()}
        for eid, d, y, title in rows:
            base = f"{d.isoformat() if d else y}-{slugify(title)}"
            slug = base if base not in taken else f"{base}-{eid}"
            taken.add(slug)
            cur.execute("update events.event set slug = %s where id = %s", [slug, eid])
    if dry_run:
        conn.rollback()
    else:
        conn.commit()


def load(conn) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("""
            select e.id, e.slug, e.kind, e.ig_id, coalesce(e.title_en, e.title_src),
                   coalesce(e.summary_en, e.summary_src), e.event_date, e.event_year,
                   e.start_time, e.end_time, e.location, e.signup_url, e.source, e.canton
            from events.event e
            where e.published and e.removed_at is null
              and (e.event_date is not null or e.event_year is not null)""")
        events = [dict(id=r[0], slug=r[1], kind=r[2], ig=r[3], title=r[4], summary=r[5], date=r[6],
                       year=r[7] or (r[6].year if r[6] else None), start=r[8], end=r[9],
                       location=r[10], url=r[11], source=r[12], canton=r[13], sessions=[], decks=[], igs=set())
                  for r in cur.fetchall()]
        by_id = {e["id"]: e for e in events}

        cur.execute("""select event_id, start_time, coalesce(title_en, title_src), speakers
                       from events.session order by event_id, start_time nulls last, title_src""")
        for eid, st, title, speakers in cur.fetchall():
            if eid in by_id:
                by_id[eid]["sessions"].append(dict(time=clock(st), title=title, speakers=public_speakers(speakers)))
        for e in events:
            e["sessions"] = tidy_programme(e["sessions"])

        cur.execute("""select d.id, d.event_id, coalesce(nullif(d.title, ''), d.filename), d.is_programme,
                              d.filename
                       from events.deck d
                       where d.removed_at is null and d.in_web_folder and d.event_id is not null
                         and coalesce(d.doc_type, '') <> 'participant_list'
                       order by d.is_programme desc, d.filename""")
        for did, eid, title, prog, fn in cur.fetchall():
            if eid in by_id:
                by_id[eid]["decks"].append(dict(id=str(did), title=title, programme=prog, filename=fn))

        cur.execute("""select em.event_id, m.ig_id from events.event_meeting em
                       join public.meetings m on m.id = em.meeting_id""")
        for eid, ig in cur.fetchall():
            if eid in by_id and ig:
                by_id[eid]["igs"].add(ig)
    for e in events:
        if e["ig"]:
            e["igs"].add(e["ig"])
    # year-only archive entries sort to the end of their year in the (reversed) archive
    events.sort(key=lambda e: (e["date"] or date(e["year"], 1, 1), e["date"] is not None, e["id"]))
    return events


# --------------------------------------------------------------------------- programme rows

def clock(raw: str | None) -> str | None:
    """monday programme times arrive as typed: '9.30', '10', '14:00', '9h30'. Normalise to HH:MM."""
    m = re.match(r"^\s*(\d{1,2})(?:\s*[.:h]\s*(\d{2}))?\s*$", raw or "")
    if not m or int(m.group(1)) > 23 or int(m.group(2) or 0) > 59:
        return (raw or "").strip() or None
    return f"{int(m.group(1)):02d}:{m.group(2) or '00'}"


def public_speakers(speakers: list | None) -> list[dict]:
    """Never print an email address on the public page: if a speaker's name is an address
    (the People record has no proper name), show the organisation only."""
    out = []
    for p in speakers or []:
        name = re.sub(r"\s+", " ", (p.get("name") or "")).strip()
        org = (p.get("organisation") or "").strip()
        if "@" in name:
            name = ""
        if name or org:
            out.append({"name": name or org, "organisation": org if name else ""})
    return out


def tidy_programme(rows: list[dict]) -> list[dict]:
    """Sort by time, untimed rows last. Staff number rows on monday to order them ('2 Welcome',
    '92 Break'); when every row carries such a number, strip it."""
    numbered = re.compile(r"^\d{1,3}\s+(?=\S)")
    if rows and all(numbered.match(r["title"] or "") for r in rows):
        rows = [dict(r, title=numbered.sub("", r["title"])) for r in rows]
    key = lambda r: (r["time"] is None or not re.match(r"^\d{2}:\d{2}$", r["time"]), r["time"] or "")
    return sorted(rows, key=key)


# --------------------------------------------------------------------------- formatting

def fmt_date(d: date | None, year: int | None) -> str:
    return f"{d.strftime('%A')}, {d.day} {d.strftime('%B %Y')}" if d else str(year)


def fmt_short(d: date | None, year: int | None) -> tuple[str, str, str]:
    if not d:
        return ("", "", str(year))
    return (str(d.day), d.strftime("%b"), str(d.year))


def fmt_time(t: time | None) -> str:
    return t.strftime("%H:%M") if t else ""


def time_range(e: dict) -> str:
    a, b = fmt_time(e["start"]), fmt_time(e["end"])
    return f"{a} to {b}" if a and b else a


def paragraphs(text: str | None) -> str:
    if not text:
        return ""
    out = []
    for para in re.split(r"\n\s*\n", text.strip()):
        safe = esc(para.strip()).replace("\n", "<br>")
        safe = re.sub(r"(https?://[^\s<]+)", r'<a href="\1" rel="noopener">\1</a>', safe)
        out.append(f"<p>{safe}</p>")
    return "\n".join(out)


def ig_labels(e: dict) -> list[str]:
    return [IG_NAMES.get(i, "") for i in sorted(e["igs"]) if IG_NAMES.get(i)]


def primary_asset(e: dict) -> str | None:
    for i in sorted(e["igs"]):
        if i in IG_ASSET:
            return IG_ASSET[i]
    return None


def icon(name: str, cls: str = "ig-icon") -> str:
    """Design-system IG icon, drawn as a mask so it takes the text colour. The path is absolute
    because browsers resolve relative url() in custom properties inconsistently."""
    return f'<span class="{cls}" style="--icon:url({SITE_BASE}assets/img/ig/{name}.svg)" aria-hidden="true"></span>'


def maps_url(location: str | None) -> str | None:
    """Google Maps search link for a physical place; None for online or missing places."""
    loc = (location or "").strip()
    if not loc or ONLINE.search(loc) or loc.lower().startswith("http"):
        return None
    return "https://www.google.com/maps/search/?api=1&query=" + quote_plus(loc)


def signup(url: str | None) -> dict | None:
    """Classify the monday sign-up link. ti.to and Eventbrite can be embedded; links to the old
    swissfoodresearch.ch event pages are dropped, since this calendar replaces them."""
    u = (url or "").strip()
    if not u.lower().startswith(("http://", "https://")):
        return None
    m = re.match(r"https?://(?:www\.)?ti\.to/([\w-]+)/([\w-]+)", u, re.I)
    if m:
        return {"kind": "tito", "url": u, "ref": f"{m.group(1)}/{m.group(2)}", "host": "ti.to"}
    m = re.match(r"https?://(?:www\.)?eventbrite\.[a-z.]+/e/(?:[\w-]*-)?(\d{6,})", u, re.I)
    if m:
        return {"kind": "eventbrite", "url": u, "ref": m.group(1), "host": "Eventbrite"}
    if re.match(r"https?://(?:www\.)?swissfoodresearch\.ch/", u, re.I):
        return None
    return {"kind": "link", "url": u, "ref": None, "host": None}


# --------------------------------------------------------------------------- page shell

KNOWLEDGE = "Radicle \u2013 Knowledge"
PULSE_FILE = ROOT.parent / "config" / "pulse.json"


def load_pulse(path: Path = PULSE_FILE) -> dict:
    """config/pulse.json: {"public": true} opens Pulse to everyone; otherwise "audience" says who reads it:
    "members" (signed-in members and staff) or "staff" (the default, used for the shadow run)."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"public": False}


def pulse_audience() -> str:
    cfg = load_pulse()
    if cfg.get("public"):
        return "public"
    return "members" if cfg.get("audience") == "members" else "staff"



@functools.lru_cache(maxsize=None)
def ver(name: str) -> str:
    """'?v=<hash>' for a file in web/static: each change gets a new address, so a browser never pairs a
    new page with an old stylesheet or script from its cache (GitHub Pages caches for up to 10 minutes)."""
    f = ROOT / "static" / name
    return "?v=" + hashlib.sha256(f.read_bytes()).hexdigest()[:10] if f.exists() else ""


_FR_PUNCT = re.compile(r"(&[#\w]+;)|(?<=[\w\u00bb)%\u2019'])[ \u00a0]?([;:!?])(?=[\s]|$)")


def fr_typography(html: str) -> str:
    """French pages: a narrow no-break space before ; : ! ? in visible text (Swiss French typography), applied
    once at the end so every source (config files, i18n, inline texts) follows it. Tags, scripts, styles,
    entities, times (9:30) and addresses (https:) stay as they are, and so do quotes (<blockquote>), which keep
    the typography of their original language."""
    out, skip = [], False
    for part in re.split(r"(<[^>]+>)", html):
        if part.startswith("<"):
            low = part[:8].lower()
            if low.startswith(("<script", "<style", "<blockqu")):
                skip = True
            elif low.startswith(("</scrip", "</style", "</block")):
                skip = False
            out.append(part)
        elif skip or not part.strip():
            out.append(part)
        else:
            out.append(_FR_PUNCT.sub(lambda m: m.group(1) or "\u202f" + m.group(2), part))
    return "".join(out)


def shell(title: str, body: str, depth: int, description: str = "", tab: str = "events",
          scripts: tuple[str, ...] = (), styles: tuple[str, ...] = (), body_class: str = "",
          lang: str = "en", page: str | None = None, path: str | None = None,
          jsonld: list[dict] | None = None, image: str | None = None) -> str:
    """The frame of every page: header with tabs and language switch, partner banner, footer, sign-in dialog.

    `path` is the address of an English-only page below the site root ("events/", "privacy/"); with it, or
    with `page`, the page names its canonical address. `jsonld` adds structured data (schema.org) for
    search engines and AI assistants; `image` is the picture shown when the page is shared (site-relative).

    `page` is the language-neutral path of a page that exists in German, French and English ("" for the
    home page, "services/", ...); the page then lives under /<lang>/ and links to its other languages.
    English-only pages (page None) offer DE and FR too, but the switch says the page is English only and
    points to that language's home page."""
    up = "../" * depth
    multi = page is not None
    lang = lang if multi else "en"
    lroot = f"{up}{lang}/" if multi else up          # where this language's pages live (stubs on English pages)

    def tab_link(key, href, label):
        on = key == tab
        cls = "hub-tab is-on" if on else "hub-tab"
        cur = ' aria-current="page"' if on else ""
        return f'<a class="{cls}" href="{href}"{cur}>{label}</a>'
    about = ("association", "membership", "members", "team", "imprint")      # one tab "About" with sub-tabs for these pages
    tabs = (tab_link("events", f"{up}events/", tr("tab_events", lang))
            + tab_link("knowledge", f"{up}knowledge/", tr("tab_knowledge", lang)))
    pulse_tab = tab_link("pulse", f"{up}pulse/", tr("tab_pulse", lang))
    # Pulse: a tab for everyone once it is open to members or the public (visitors see how to get access);
    # before that only signed-in staff see it
    tabs += pulse_tab if pulse_audience() != "staff" else pulse_tab.replace('<a class="', '<a hidden data-staff-only class="', 1)
    tabs += tab_link("services", f"{lroot}services/", tr("tab_services", lang))
    tabs += f'<a class="hub-tab{" is-on" if tab in about else ""}" href="{lroot}association/">{tr("tab_about", lang)}</a>'
    subtabs = ""
    if tab in about:
        subtabs = ('<nav class="sub-tabs" aria-label="' + tr("nav_about", lang) + '"><div class="wrap">'
                   + "".join(f'<a class="sub-tab{" is-on" if k == tab else ""}" href="{lroot}{k}/"'
                             + (' aria-current="page"' if k == tab else "") + f'>{tr(label, lang)}</a>'
                             for k, label in (("association", "tab_association"), ("membership", "tab_membership"), ("members", "tab_members"), ("team", "tab_team"),
                                               ("imprint", "imprint")))
                   + "</div></nav>")
    # Statistics: in every page but hidden; app.js shows it to signed-in staff only
    tabs += tab_link("stats", f"{up}stats/", tr("tab_stats", lang)).replace('<a class="', '<a hidden data-staff-only class="', 1)

    if multi:
        switch = "".join(
            f'<a href="{up}{x}/{page}" hreflang="{x}" lang="{x}" data-lang="{x}"'
            + (' class="is-on" aria-current="true"' if x == lang else "") + f'>{x.upper()}</a>'
            for x in LANGS)
        note = ""
        alternates = "".join(f'<link rel="alternate" hreflang="{x}" href="{SITE_ORIGIN}{SITE_BASE}{x}/{page}">'
                             for x in LANGS)
        alternates += f'<link rel="alternate" hreflang="x-default" href="{SITE_ORIGIN}{SITE_BASE}{page}">'
    else:
        switch = "".join(
            (f'<span class="is-on" aria-current="true" lang="en">EN</span>' if x == "en" else
             f'<button type="button" lang="{x}" data-lang-only="{x}" aria-controls="lang-note">{x.upper()}</button>')
            for x in LANGS)
        note = ('<div class="lang-note" id="lang-note" hidden><div class="wrap">'
                + "".join(f'<p lang="{x}" data-note="{x}" hidden>{tr("only_english", x)} '
                          f'<a href="{up}{x}/" data-lang="{x}">{tr("to_home", x)} &rarr;</a></p>'
                          for x in LANGS if x != "en")
                + "</div></div>")
        alternates = ""
    logo_href = f"{up}{lang}/" if multi else up
    imprint_href = f"{lroot}imprint/"
    extra = "".join(f'<script src="{up}assets/{js}{ver(js)}"></script>' for js in scripts)
    extra_css = "".join(f'<link rel="stylesheet" href="{up}assets/{css}{ver(css)}">' for css in styles)
    body_attr = f' class="{body_class}"' if body_class else ""
    T = lambda k: tr(k, lang)  # noqa: E731
    own = f"{lang}/{page}" if multi else path
    meta = (f'<link rel="canonical" href="{SITE_ORIGIN}{SITE_BASE}{own}">\n'
            f'<meta property="og:url" content="{SITE_ORIGIN}{SITE_BASE}{own}">\n') if own is not None else ""
    meta += (f'<meta property="og:description" content="{esc(description or HUB_DESCRIPTION)}">\n'
             f'<meta property="og:type" content="website">\n'
             f'<meta property="og:image" content="{SITE_ORIGIN}{SITE_BASE}{image or OG_IMAGE}">\n')
    meta += "".join(ld_script(x) for x in jsonld or ())
    cfg = json.dumps({"supabaseUrl": SUPABASE_URL, "key": PUBLISHABLE_KEY, "lang": lang, "up": up})
    html = f"""<!doctype html>
<html lang="{HTML_LANG[lang] if multi else 'en'}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description or HUB_DESCRIPTION)}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:site_name" content="{ORG}">
{meta}{alternates}
<link rel="stylesheet" href="{up}assets/fonts.css{ver("fonts.css")}">
<link rel="stylesheet" href="{up}assets/tokens.css{ver("tokens.css")}">
<link rel="stylesheet" href="{up}assets/site.css{ver("site.css")}">
{extra_css}
<link rel="icon" href="{up}assets/img/favicon.svg" type="image/svg+xml">
</head>
<body{body_attr}>
<header class="site-header">
  <div class="wrap header-row">
    <a class="logo" href="{logo_href}" aria-label="{T('logo_home')}"><img src="{up}assets/img/logo-sfr-black-header.svg" alt="{ORG}" height="44"></a>
    <nav class="hub-tabs" aria-label="{T('nav_sections')}">{tabs}</nav>
    <nav class="lang-switch" aria-label="{T('nav_language')}">{switch}</nav>
    <div class="account" id="account">
      <button class="btn btn-secondary btn-sm" id="signin-open" type="button">{T('sign_in')}</button>
    </div>
  </div>
  {note}
  {subtabs}
</header>
<main>
{body}
</main>
<section class="partner-banner" aria-label="{T('supported_by')}">
  <div class="wrap partner-row">
    <span class="partner-label">{T('supported_by')}</span>
    <ul class="partner-logos">
      <li><img src="{up}assets/img/partners/minerva-foundation.svg" alt="Minerva Foundation"></li>
      <li><img src="{up}assets/img/partners/avina.png" alt="Avina Foundation"></li>
      <li><img src="{up}assets/img/partners/seedling-foundation.png" alt="Seedling Foundation"></li>
    </ul>
  </div>
</section>
<footer class="site-footer">
  <div class="wrap footer-row">
    <img src="{up}assets/img/logo-sfr-white.svg" alt="{ORG}" height="48">
    <address class="footer-address">{ORG}<br>Technoparkstrasse 1<br>8005 Zürich<br>
      <a href="mailto:{CONTACT}">{CONTACT}</a></address>
    <p class="sfr-note"><a href="{up}privacy/">{T('privacy')}</a> &middot; <a href="{imprint_href}">{T('imprint')}</a> &middot; <a href="{lroot}association/">{T('tab_association')}</a> &middot; <a href="{lroot}membership/">{T('tab_membership')}</a> &middot; <a href="{lroot}members/">{T('tab_members')}</a> &middot; <a href="{lroot}team/">{T('tab_team')}</a> &middot; <a href="{lroot}newsletter/">Newsletter</a></p>
  </div>
</footer>
<dialog id="signin" class="dialog" aria-labelledby="signin-title">
  <form method="dialog" class="dialog-close"><button aria-label="{T('close')}">&times;</button></form>
  <h2 id="signin-title" class="h4">{T('si_title')}</h2>
  <p class="muted">{T('si_lead')}</p>
  <button class="btn btn-primary btn-block" id="signin-ms" type="button">{T('si_ms')}</button>
  <div class="divider"><span>{T('si_or')}</span></div>
  <form id="signin-email" class="stack">
    <label for="signin-address">{T('si_address')}</label>
    <input id="signin-address" type="email" autocomplete="email" required>
    <button class="btn btn-secondary btn-block" type="submit">{T('si_send')}</button>
  </form>
  <form id="signin-code" class="stack" hidden>
    <p>{T('si_sent_a')} <strong id="signin-sent-to"></strong>{T('si_sent_b')}</p>
    <label for="signin-otp">{T('si_code')}</label>
    <input id="signin-otp" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9 ]{{6,12}}" maxlength="12" required>
    <button class="btn btn-primary btn-block" type="submit">{T('si_submit')}</button>
  </form>
  <p class="form-message" id="signin-message" role="status"></p>
</dialog>
<script>window.SFR_EVENTS = {cfg}; window.SFR_T = {json.dumps(js_strings(lang), ensure_ascii=False)};</script>
<script src="{up}assets/supabase.js{ver("supabase.js")}"></script>
<script src="{up}assets/app.js{ver("app.js")}"></script>
{extra}
</body>
</html>
"""
    return fr_typography(html) if lang == "fr" and multi else html


# --------------------------------------------------------------------------- listing

def kind_tags(e: dict, label: str) -> list[str]:
    """Labels of an event: an Innovation Group meeting of one group gets one tag ("Innovation Group ·
    Packaging"); otherwise the kind, then one tag per group."""
    igs = [i for i in sorted(e["igs"]) if i in IG_NAMES]
    if e["kind"] == "ig" and len(igs) == 1:
        i = igs[0]
        return [f'<span class="tag tag-ig">{icon(IG_ASSET[i]) if i in IG_ASSET else ""}{esc(label)} \u00b7 {esc(IG_NAMES[i])}</span>']
    return ([f'<span class="tag tag-{e["kind"]}">{esc(label)}</span>'] +
            [f'<span class="tag">{icon(IG_ASSET[i]) if i in IG_ASSET else ""}{esc(IG_NAMES[i])}</span>' for i in igs])


def list_item(e: dict, today: date, base: str = "") -> str:
    """One row of the events list. base: path from the page to /events/ ("" on /events/ itself)."""
    day, mon, yr = fmt_short(e["date"], e["year"])
    igs = ig_labels(e)
    tags = kind_tags(e, KIND_LABEL[e["kind"]])
    meta = [x for x in (time_range(e), e["location"]) if x]
    has_decks = any(not d["programme"] for d in e["decks"])
    if e["kind"] == "external":
        href = e["url"] or ""
        link = (f'<a class="item-title" href="{esc(href)}" rel="noopener" target="_blank">{esc(e["title"])}'
                f'<span class="ext" aria-label="opens the partner\'s website"> &#8599;</span></a>'
                if href else f'<span class="item-title">{esc(e["title"])}</span>')
    else:
        link = f'<a class="item-title" href="{base}{esc(e["slug"])}/">{esc(e["title"])}</a>'
    extra = '<span class="item-flag">Presentations</span>' if has_decks else ""
    search = " ".join([e["title"] or "", e["location"] or "", " ".join(igs), KIND_LABEL[e["kind"]]]).lower()
    return f"""<li class="item" data-kind="{e['kind']}" data-igs="{' '.join(str(i) for i in sorted(e['igs']))}" data-search="{esc(search)}">
  <div class="datebox {datebox_class(e)}{' datebox-year' if not e['date'] else ''}"><span class="d">{day}</span><span class="m">{mon}</span><span class="y">{yr}</span></div>
  <div class="item-body">
    <div class="tags">{''.join(tags)}{extra}</div>
    {link}
    {'<p class="item-meta">' + esc(' · '.join(meta)) + '</p>' if meta else ''}
  </div>
</li>"""


ADS_FILE = ROOT.parent / "config" / "ads.json"


# Member organisations as monday counts them (events.member_item, set by build()); monday always wins over a
# figure written in a text (Lucas, 7 December 2026). 0 = unknown: texts stay as written.
LIVE_MEMBERS = 0
_MEMBER_CLAIM = re.compile(r"\b(über|Über|plus de|Plus de|more than|More than) [12]?\d{2,3}(?=\s+(Mitglied|Organisation|member|organisation|membre))"
                           r"|\b[12]?\d{2,3}\+(?=\s+(Mitglied|Organisation|member|organisation|membre))")


def members_claim(text: str, count: int | None = None) -> str:
    """'über 290 Mitgliedsorganisationen' / '290+ member organisations' -> the live count rounded down to tens."""
    n = LIVE_MEMBERS if count is None else count
    if not n or not text:
        return text
    r = n // 10 * 10
    return _MEMBER_CLAIM.sub(lambda m: f"{m.group(1)} {r}" if m.group(1) else f"{r}+", text)


def load_ads(path: Path = ADS_FILE) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"enabled": False}


def ad_cards(ads: dict) -> str:
    """The events-list ads (config/ads.json), all hidden: app.js shows one. Members and staff
    see a service, matched to the Innovation Group filter or a general one; everyone else sees
    the membership ad. Nothing is shown when ads are switched off or JavaScript does not run."""
    if not ads.get("enabled"):
        return ""
    services = {k: v for k, v in (ads.get("services") or {}).items() if v.get("enabled")}
    groups: dict[str, list[str]] = defaultdict(list)
    for ig, key in (ads.get("by_group") or {}).items():
        if key in services:
            groups[key].append(str(ig))
    general = [k for k in ads.get("general") or [] if k in services]

    def card(key: str, ad: dict, audience: str, attrs: str) -> str:
        href = ad.get("href") or ""
        ext = href.startswith("http")
        target = ' target="_blank" rel="noopener"' if ext else ""
        return f"""<li class="ad" hidden data-ad="{esc(key)}" data-audience="{audience}"{attrs}>
  <p class="ad-label">{esc(ad.get("label"))}</p>
  <p class="ad-head">{esc(members_claim(ad.get("headline") or ""))}</p>
  <p class="ad-body">{esc(members_claim(ad.get("body") or ""))}</p>
  <a class="btn btn-primary btn-sm" href="{esc(href)}"{target}>{esc(ad.get("cta"))}</a>
</li>"""

    out = []
    m = ads.get("membership") or {}
    if m.get("enabled"):
        out.append(card("membership", m, "public", ""))
    for key, ad in services.items():
        attrs = f' data-groups="{" ".join(groups.get(key, []))}"' + (' data-general' if key in general else "")
        out.append(card(key, ad, "members", attrs))
    return "".join(out)


def index_page(events: list[dict], today: date, ads: dict | None = None) -> str:
    ads = load_ads() if ads is None else ads
    upcoming = [e for e in events if e["date"] and e["date"] >= today]
    past = [e for e in events if not (e["date"] and e["date"] >= today)]
    past.reverse()
    by_year = defaultdict(list)
    for e in past:
        by_year[e["year"]].append(e)
    used_igs = sorted({i for e in events for i in e["igs"] if i in IG_NAMES}, key=lambda i: IG_NAMES[i])
    ig_opts = "".join(f'<option value="{i}">{esc(IG_NAMES[i])}</option>' for i in used_igs)
    archive = "".join(
        f'<section class="year" data-year="{y}"><h3 class="year-head">{y}</h3><ol class="list">'
        + "".join(list_item(e, today) for e in by_year[y]) + "</ol></section>"
        for y in sorted(by_year, reverse=True))
    body = f"""
<section class="hero">
  <div class="wrap">
    <p class="sfr-sub01 eyebrow">{ORG}</p>
    <h1>Events</h1>
    <p class="lead">Innovation Group meetings, network events and selected partner events. After each meeting,
    members and registered participants can open the presentations.</p>
  </div>
</section>
<div class="wrap">
  <form class="filters" id="filters" role="search" data-no-submit>
    <div class="chips" role="group" aria-label="Event type">
      <button type="button" class="chip is-on" data-kind="all" aria-pressed="true">All</button>
      <button type="button" class="chip" data-kind="ig" aria-pressed="false">Innovation Groups</button>
      <button type="button" class="chip" data-kind="sfr" aria-pressed="false">Network events</button>
      <button type="button" class="chip" data-kind="external" aria-pressed="false">Partner events</button>
    </div>
    <label class="visually-hidden" for="f-ig">Innovation Group</label>
    <select id="f-ig"><option value="">All Innovation Groups</option>{ig_opts}</select>
    <label class="visually-hidden" for="f-q">Search</label>
    <input id="f-q" type="search" placeholder="Search events">
  </form>
  <section aria-labelledby="h-upcoming">
    <h2 id="h-upcoming" class="section-head">Upcoming</h2>
    <ol class="list" id="upcoming" data-ad-slot="{int(ads.get('slot') or 3)}">{''.join(list_item(e, today) for e in upcoming)}{ad_cards(ads)}</ol>
    <p class="empty" hidden>No upcoming events match your filters.</p>
  </section>
  <section aria-labelledby="h-archive">
    <h2 id="h-archive" class="section-head">Archive</h2>
    <div id="archive">{archive}</div>
    <p class="empty" hidden>No past events match your filters.</p>
  </section>
</div>"""
    return shell(f"Events | {ORG}", body, 1, EVENTS_DESCRIPTION, path="events/")


# --------------------------------------------------------------------------- services page

def service_cta(key: str, svc: dict, text: dict, links: dict, newsletter: str, lang: str = "en",
                up: str = "../../") -> tuple[str, str, str]:
    """Label, address and extra attributes of a service's main button on the hub. Coaching and every
    service without a button of its own lead to the hub's free 1:1 session (#book). `up` leads to the
    site root (the services page lives at /<lang>/services/)."""
    ext = ' target="_blank" rel="noopener"'
    link = svc.get("link")
    T = lambda k: tr(k, lang)  # noqa: E731
    if key == "events":
        return T("cta_events"), f"{up}events/", ""
    if key == "news":
        return T("subscribe"), newsletter, ""
    if link == "radicle":
        return T("cta_radicle"), f"{up}knowledge/", ""
    if link == "ig":
        return T("cta_ig"), f"{up}events/?type=ig", ""
    if link == "booster" and links.get("booster"):
        return text.get("button") or T("cta_booster"), links["booster"], ext
    if link == "maasRequest" and links.get("maasRequest"):
        return text.get("button") or T("cta_maas"), links["maasRequest"], ""
    if link == "coaching":
        return T("cta_book"), "#book", " data-book"
    return T("cta_talk"), "#book", " data-book"


def service_body(k: str, data: dict, lang: str, up: str, newsletter: str, pages: bool = False) -> str:
    """What a service offers, how it works, for whom, its financing and its buttons: the same text in the
    finder on the Services page and on the service's own page. With `pages` the next step links to the
    next service's page instead of opening it in the finder."""
    t, svcs = data["text"], data["structure"]["services"]
    ui, txt, links = t["ui"], t["services"], t.get("links", {})
    x, sv = txt[k], svcs[k]
    label, href, attrs = service_cta(k, sv, x, links, newsletter, lang, up)
    parts = [f'<p class="svc-blurb">{esc(x["blurb"])}</p>']
    if x.get("when"):
        parts.append(f'<p class="svc-when">{esc(x["when"])}</p>')
    if x.get("steps"):
        parts.append(f'<p class="svc-sub">{esc(ui["how_it_works"])}</p><ol class="svc-steps">'
                     + "".join(f"<li>{esc(step)}</li>" for step in x["steps"]) + "</ol>")
    parts.append(f'<p class="svc-sub">{esc(ui["for_whom"])}</p><p class="svc-aud">{esc(x["audience"])}</p>')
    if x.get("financing"):
        parts.append(f'<p class="svc-fin">{esc(x["financing"])}</p>')
    acts = [f'<a class="btn btn-primary btn-sm" href="{esc(href)}"{attrs} data-svc-cta="{k}">{esc(label)}</a>']
    if sv.get("next"):
        nxt = esc(ui["next_step"]) + esc(txt[sv["next"]]["title"].split(":")[0])
        acts.append(f'<a class="btn btn-secondary btn-sm" href="../{sv["next"]}/">{nxt}</a>' if pages else
                    f'<button type="button" class="btn btn-secondary btn-sm" data-svc="{sv["next"]}">{nxt}</button>')
    return "".join(parts) + f'<div class="svc-actions">{"".join(acts)}</div>'


def service_page(k: str, data: dict | None = None, home: dict | None = None, lang: str = "en") -> str:
    """/<lang>/services/<id>/: one service on a page of its own, so search engines and AI assistants can
    find and cite it by its own address. Same texts as the finder; nothing to maintain by hand."""
    from web.services import load as load_services
    data = load_services(lang=lang) if data is None else data
    home = load_home() if home is None else home
    t, sv, icons = data["text"], data["structure"]["services"][k], data["icons"]
    x, up = t["services"][k], "../../../"
    pillar = t["pillars"][sv["pillar"]]
    own = f"{SITE_ORIGIN}{SITE_BASE}{lang}/services/{k}/"
    marks = ([f'<span class="svc-badge svc-badge-member">{esc(t["ui"]["member_badge"])}</span>'] if sv.get("member_advantage") else [])
    marks += [f'<span class="svc-badge svc-badge-pilot">{"Pilote" if lang == "fr" else "Pilot"}</span>'] if sv.get("pilot") else []
    member = f'<p class="svc-badges">{"".join(marks)}</p>' if marks else ""
    body = f"""
<section class="hero svc-hero">
  <div class="wrap">
    <p class="crumbs"><a href="../">{tr('tab_services', lang)}</a></p>
    <p class="sfr-sub01 eyebrow">{esc(pillar)}</p>
    <h1>{esc(x['title'])}</h1>
    <p class="lead">{esc(x['line'])}</p>
    {member}
  </div>
</section>
<div class="wrap">
  <article class="svc-item svc-page" data-item="{k}">
    <div class="svc-item-head"><span class="svc-icon svc-{sv['pillar']}">{icons[sv['icon']]}</span></div>
    {service_body(k, data, lang, up, "../../newsletter/", pages=True)}
  </article>
  {booking_block(home['booking'], up, lang=lang)}
</div>"""
    ld = [{"@type": "Service", "name": x["title"], "description": x["blurb"], "serviceType": pillar, "url": own,
           "provider": {"@type": "Organization", "@id": ORG_ID, "name": ORG, "url": ORG_URL},
           "areaServed": {"@type": "Country", "name": "Switzerland"},
           "audience": {"@type": "Audience", "audienceType": x["audience"]}, "inLanguage": lang},
          {"@type": "BreadcrumbList", "itemListElement": [
              {"@type": "ListItem", "position": 1, "name": ORG, "item": f"{SITE_ORIGIN}{SITE_BASE}{lang}/"},
              {"@type": "ListItem", "position": 2, "name": tr("tab_services", lang),
               "item": f"{SITE_ORIGIN}{SITE_BASE}{lang}/services/"},
              {"@type": "ListItem", "position": 3, "name": x["title"], "item": own}]}]
    return shell(f"{x['title']} | {ORG}", body, 3, x["line"], tab="services", scripts=("booking.js",),
                 lang=lang, page=f"services/{k}/", jsonld=ld)


def services_page(data: dict | None = None, home: dict | None = None, lang: str = "en") -> str:
    """/<lang>/services/: the catalogue's public texts as the website's service finder publishes them
    (web/services.py copies them). Six questions lead to the matching services; every service has a
    detail view; all services by pillar below; the free 1:1 at the end. Signed-in members also see
    the services where they get better terms (services.js)."""
    from web.services import load as load_services
    data = load_services(lang=lang) if data is None else data
    home = load_home() if home is None else home
    T = lambda k: tr(k, lang)  # noqa: E731
    up = "../../"
    t, st, icons = data["text"], data["structure"], data["icons"]
    ui, txt, svcs, links = t["ui"], t["services"], st["services"], t.get("links", {})
    default_q = st["default_question"]

    def icon_of(k: str) -> str:
        return f'<span class="svc-icon svc-{svcs[k]["pillar"]}">{icons[svcs[k]["icon"]]}</span>'

    def badges(k: str, best: bool = False) -> str:
        out = []
        if best:
            out.append(f'<span class="svc-badge svc-badge-best">{esc(ui["best_match"])}</span>')
        if svcs[k].get("member_advantage"):
            out.append(f'<span class="svc-badge svc-badge-member">{esc(ui["member_badge"])}</span>')
        if svcs[k].get("pilot"):
            out.append(f'<span class="svc-badge svc-badge-pilot">{"Pilote" if lang == "fr" else "Pilot"}</span>')
        return f'<span class="svc-badges">{"".join(out)}</span>' if out else ""

    def card(k: str, best: bool = False, compact: bool = False, plain: bool = False) -> str:
        line = "" if compact else f'<span class="svc-line">{esc(txt[k]["line"])}</span>'
        return (f'<li><button type="button" class="svc-card{" is-compact" if compact else ""}" data-svc="{k}">'
                f'{icon_of(k)}<span class="svc-card-body"><span class="svc-title">{esc(txt[k]["title"])}</span>'
                f'{line}{"" if plain else badges(k, best)}</span></button></li>')

    qtexts = t["questions"]
    qbuttons = "".join(
        f'<button type="button" class="svc-q{" is-on" if q["id"] == default_q else ""}" data-q="{q["id"]}" '
        f'aria-pressed="{"true" if q["id"] == default_q else "false"}"><span class="svc-q-label">'
        f'{esc(qtexts[q["id"]]["label"])}</span><span class="svc-q-hint">{esc(qtexts[q["id"]]["hint"])}</span></button>'
        for q in st["questions"])
    panels = "".join(
        f'<div class="svc-panel" data-panel="{q["id"]}"{"" if q["id"] == default_q else " hidden"}>'
        f'<h3 class="svc-panel-head">{esc(qtexts[q["id"]]["heading"])}</h3>'
        f'<ol class="svc-cards">{"".join(card(k, best=(i == 0)) for i, k in enumerate(q["services"]))}</ol></div>'
        for q in st["questions"])
    first = next(q["services"][0] for q in st["questions"] if q["id"] == default_q)

    def detail(k: str) -> str:
        sv = svcs[k]
        return (f'<article class="svc-item" id="s-{k}" data-item="{k}"{"" if k == first else " hidden"} '
                f'aria-labelledby="t-{k}"><div class="svc-item-head">{icon_of(k)}<div>'
                f'<p class="svc-pillar">{esc(t["pillars"][sv["pillar"]])}</p>'
                f'<h3 id="t-{k}"><a href="{k}/">{esc(txt[k]["title"])}</a></h3>{badges(k)}</div></div>'
                + service_body(k, data, lang, up, "../newsletter/") + '</article>')

    details = "".join(detail(k) for k in svcs)
    n = len(svcs)
    cols = "".join(
        f'<div class="svc-col svc-col-{c["pillar"]}"><h3>{esc(t["pillars"][c["pillar"]])}</h3>'
        f'<ol class="svc-cards">{"".join(card(k, compact=True) for k in c["services"])}</ol></div>'
        for c in st["overview"])
    mine = [k for k in svcs if svcs[k].get("member_advantage")]
    mine_cards = "".join(card(k, compact=True, plain=True) for k in mine)
    values = "".join(f"<li>{esc(v)}</li>" for v in ui.get("values", []))
    body = f"""
<noscript><style>.svc-panel, .svc-item {{ display: block !important; }}</style></noscript>
<section class="hero svc-hero">
  <div class="wrap">
    <p class="sfr-sub01 eyebrow">Services</p>
    <h1>{esc(ui['title'])}</h1>
    <p class="lead">{esc(ui['lead'])}</p>
    <ul class="svc-values">{values}</ul>
  </div>
</section>
<div class="wrap">
  <section class="svc-mine" id="svc-mine" aria-labelledby="h-mine" hidden>
    <h2 id="h-mine" class="section-head">{T('svc_mine')}</h2>
    <p>{T('svc_mine_lead').replace('{n}', str(len(mine)))}</p>
    <ol class="svc-cards svc-cards-grid">{mine_cards}</ol>
  </section>

  <section class="svc-finder" aria-labelledby="h-need">
    <h2 id="h-need" class="section-head">{T('svc_need')}</h2>
    <div class="svc-questions" role="group" aria-label="{T('svc_choose')}">{qbuttons}</div>
    <div class="svc-layout">
      <div class="svc-matches"><p class="svc-sub">{esc(ui['matches'])}</p>{panels}</div>
      <div class="svc-detail" id="svc-detail" aria-live="polite">{details}</div>
    </div>
  </section>

  <section class="svc-all" aria-labelledby="h-all">
    <h2 id="h-all" class="section-head">{esc(ui['overview_heading'].replace('{n}', str(n)))}</h2>
    <p class="svc-note">{esc(ui['overview_note'])} {esc(ui.get('financing_note', ''))}</p>
    <div class="svc-cols">{cols}</div>
  </section>

  {booking_block(home['booking'], up, lang=lang)}
</div>"""
    return members_claim(shell(f"Services | {ORG}", body, 2, t.get("about", {}).get("summary", ""), tab="services",
                 scripts=("services.js", "booking.js"), lang=lang, page="services/"))


# --------------------------------------------------------------------------- home page

HOME_FILE = ROOT.parent / "config" / "home.json"


def load_home(path: Path = HOME_FILE) -> dict:
    """config/home.json: hero text, the 1:1 booking link and topics, the newsletter card (texts in de, fr, en)."""
    return json.loads(path.read_text(encoding="utf-8"))


MONTHS = {"de": ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"],
          "fr": ["janv", "févr", "mars", "avr", "mai", "juin", "juil", "août", "sept", "oct", "nov", "déc"]}


def home_event(e: dict, lang: str = "en", up: str = "") -> str:
    """One upcoming SFR or Innovation Group event on the home page. Titles stay English (the events pages are
    English only); labels follow the page language."""
    day, mon, yr = fmt_short(e["date"], e["year"])
    if e["date"] and lang in MONTHS:
        mon = MONTHS[lang][e["date"].month - 1]
    igs = [i for i in sorted(e["igs"]) if i in IG_NAMES]
    tags = kind_tags(e, tr("kind_" + e["kind"], lang))
    meta = [x for x in (time_range(e).replace(" to ", {"de": " bis ", "fr": " à "}.get(lang, " to ")), e["location"]) if x]
    href = f'{up}events/{esc(e["slug"])}/'
    action = (f'<a class="btn btn-primary btn-sm" href="{href}#register" data-home="register" data-ref="{esc(e["slug"])}">{tr("register", lang)}</a>'
              if signup(e["url"]) else
              f'<a class="btn btn-secondary btn-sm" href="{href}" data-home="event" data-ref="{esc(e["slug"])}">{tr("details", lang)}</a>')
    return f"""<li class="item home-item">
  <div class="datebox {datebox_class(e)}"><span class="d">{day}</span><span class="m">{mon}</span><span class="y">{yr}</span></div>
  <div class="item-body">
    <div class="tags">{''.join(tags)}</div>
    <a class="item-title" href="{href}" lang="en">{esc(e['title'])}</a>
    {'<p class="item-meta">' + esc(' · '.join(meta)) + '</p>' if meta else ''}
    <div class="home-item-cta">{action}</div>
  </div>
</li>"""


def booking_block(book: dict, up: str, more: bool = False, lang: str = "en", photo: bool = False) -> str:
    """The free 1:1 session with its click-to-load Calendly calendar (home page and services page).
    Calendly is contacted only after the click (web/static/booking.js). `up` leads to the site root.
    photo: show booking.photo at the top of the calendar card (the home page does, the services page not)."""
    T = lambda k: tr(k, lang)  # noqa: E731
    pic = (f'<img class="home-cal-photo" src="{SITE_BASE}assets/img/{esc(book["photo"])}" alt="" loading="lazy" '
           f'width="1400" height="813">' if photo and book.get("photo") else "")
    topics = "".join(f"<li>{esc(t)}</li>" for t in loc(book["topics"], lang))
    link = (f'<p class="home-browse"><a href="services/" data-home="services">{T("browse_services")} &rarr;</a></p>'
            if more else "")
    return f"""<section class="home-book" id="book" aria-labelledby="h-book">
    <div class="home-book-text">
      <p class="sfr-sub01 home-kicker">{T('free_1on1')}</p>
      <h2 id="h-book">{esc(loc(book['title'], lang))}</h2>
      <p>{esc(loc(book['lead'], lang))}</p>
      <ul class="home-topics">{topics}</ul>
      <p class="home-facts">{esc(loc(book['facts'], lang))}</p>
      {link}
    </div>
    <div class="home-book-cal" id="book-cal">
      <div class="home-cal-gate{' has-photo' if pic else ''}" id="cal-gate">{pic}
        <p class="home-cal-head">{T('pick_time')}</p>
        <button class="btn btn-primary" type="button" id="cal-load" data-url="{esc(book['url'])}">{T('show_slots')}</button>
        <p class="home-cal-note">{T('cal_note')} <a href="{up}privacy/">{T('privacy')}</a></p>
        <p class="home-cal-alt"><a href="{esc(book['url'])}" target="_blank" rel="noopener" data-home="calendly-tab">{T('open_calendly')}
        <span aria-hidden="true">&#8599;</span></a></p>
      </div>
    </div>
  </section>"""


def testimonials_block(tm: dict | None, lang: str = "en") -> str:
    """Quotes of members and partners on the home page (config/home.json, testimonials), copied from the monday
    board Testimonials. Each quote stays word for word in its original language (lang attribute), on every
    language version of the page; a logo from web/static/img/testimonials sits above the name when there is one.
    The cards move slowly from right to left in an endless band (pattern: Logo Wall Marquee from Forever AI
    Components, MIT): the set is rendered twice and the second copy is hidden from screen readers and keyboards.
    Hover, keyboard focus and the pause button stop it (web/static/testimonials.js); with reduced motion the band
    stands still and scrolls sideways by hand."""
    if not tm or not tm.get("items"):
        return ""
    T = lambda k: tr(k, lang)  # noqa: E731
    cards = []
    for t in tm["items"]:
        logo = (f'<img class="qt-logo" src="{SITE_BASE}assets/img/testimonials/{esc(t["logo"])}" alt="{esc(t.get("org") or "")}" '
                f'loading="lazy">' if t.get("logo") else "")
        cards.append(f'<figure class="qt-card"><blockquote lang="{esc(t.get("lang") or "de")}"><p>{esc(t["quote"])}</p></blockquote>'
                     f'<figcaption>{logo}<span class="qt-name">{esc(t["name"])}</span>'
                     f'<span class="qt-role">{esc(t.get("role") or "")}</span></figcaption></figure>')
    one = "".join(cards)
    secs = max(40, 22 * len(cards))     # about 22 seconds per card: slow enough to read along
    return f"""<section class="home-tm" aria-labelledby="h-tm">
    <div class="home-tm-head">
      <div><p class="sfr-sub01 home-kicker">{esc(loc(tm['kicker'], lang))}</p>
        <h2 id="h-tm">{esc(loc(tm['title'], lang))}</h2></div>
      <button class="qt-toggle" type="button" id="qt-toggle" aria-controls="qt-band" aria-pressed="false"
        data-pause="{T('tm_pause')}" data-play="{T('tm_play')}" hidden>{T('tm_pause')}</button>
    </div>
    <div class="qt-band" id="qt-band" style="--qt-secs:{secs}s">
      <div class="qt-track"><div class="qt-set">{one}</div><div class="qt-set qt-copy" aria-hidden="true" inert>{one}</div></div>
    </div>
  </section>"""


def newsletter_popup(pop: dict | None, lang: str = "en") -> str:
    """The newsletter pop-up of the home page (config/home.json, popup): a <dialog> with a photo and one email
    field. newsletter-popup.js opens it after_seconds after the page has loaded, never again after
    'Continue' and not for snooze_days after 'No thanks'. 'Continue' hands the address to the newsletter page, which
    asks for the rest and runs the usual double opt-in; the pop-up itself sends nothing anywhere."""
    if not pop or not pop.get("enabled"):
        return ""
    L = lambda k: esc(loc(pop[k], lang))  # noqa: E731
    img = f"{SITE_BASE}assets/img/{esc(pop.get('image') or 'newsletter/popup-lunch-from-above.jpg')}"
    after = int(pop.get("after_seconds", 20))
    days = int(pop.get("snooze_days", 30))
    return f"""
<dialog class="nlp" id="nl-popup" aria-labelledby="nlp-title" data-after="{after}" data-snooze="{days}">
  <img class="nlp-photo" src="{img}" alt="{L('image_alt')}" loading="lazy" width="760" height="608">
  <form class="nlp-body" action="newsletter/" method="get" novalidate>
    <button class="nlp-x" type="button" data-nlp-close aria-label="{L('close')}"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button>
    <p class="nlp-eyebrow">{L('eyebrow')}</p>
    <h2 id="nlp-title" tabindex="-1" autofocus>{L('title')}</h2>
    <p>{L('lead')}</p>
    <label for="nlp-email">{L('email')}</label>
    <div class="nlp-row"><input id="nlp-email" name="email" type="email" autocomplete="email" required placeholder="{L('placeholder')}"><button class="btn btn-primary" type="submit">{L('button')}</button></div>
    <p class="nlp-note">{L('note')}</p>
    <button class="nlp-no" type="button" data-nlp-close>{L('no_thanks')}</button>
  </form>
</dialog>"""


def home_page(events: list[dict], today: date, cfg: dict | None = None, lang: str = "en") -> str:
    """The hub's front door at /<lang>/: next three SFR and Innovation Group events, Pulse's top three of the
    week (shown only while Pulse serves the visitor: staff until it opens), the free 1:1 session with a
    click-to-load Calendly calendar, quotes of members and partners, Radicle and the newsletter. The language-neutral /
    forwards here and sends old events-list links (/?group=..&type=..&q=..) to /events/ (root_page)."""
    cfg = load_home() if cfg is None else cfg
    T = lambda k: tr(k, lang)  # noqa: E731
    up = "../"
    nxt = [e for e in events if e["kind"] in ("ig", "sfr") and e["date"] and e["date"] >= today and e["slug"]][:3]
    items = "".join(home_event(e, lang, up) for e in nxt) or f'<li class="empty">{T("no_events")}</li>'
    pulse_for = pulse_audience()
    hero, book, news = cfg["hero"], cfg["booking"], cfg["newsletter"]
    hero_img = (f"{SITE_BASE}assets/img/{esc(hero['photo'])}" if hero.get("photo") else
                f"{SITE_BASE}assets/img/ig-art/{esc(hero.get('image') or 'general-dark')}-wide.jpg")
    body = f"""
<section class="hero hero-photo home-hero{' is-photo' if hero.get('photo') else ''}" style="--hero-img:url({hero_img})">
  <div class="wrap">
    <p class="sfr-sub01 eyebrow">{ORG}</p>
    <h1>{esc(loc(hero['title'], lang))}</h1>
    <p class="lead">{esc(loc(hero['lead'], lang))}</p>
    <div class="home-hero-actions">
      <a class="btn pl-cyan" href="#book" data-home="hero-book">{T('hero_book')}</a>
      <a class="btn btn-inverse" href="{up}events/" data-home="hero-events">{T('hero_events')}</a>
    </div>
  </div>
</section>
<div class="wrap">
  <div class="home-split is-solo" id="home-split">
    <section class="home-events" aria-labelledby="h-next">
      <div class="home-head"><h2 id="h-next" class="section-head">{T('next_events')}</h2>
        <a class="home-more" href="{up}events/" data-home="all-events">{T('all_events')} &rarr;</a></div>
      <ol class="list">{items}</ol>
    </section>
    <section class="home-news" id="home-news" aria-labelledby="h-news" data-audience="{pulse_for}" hidden>
      <div class="home-head"><h2 id="h-news" class="section-head">{T('pulse_top')}</h2>
        <a class="home-more" href="{up}pulse/" data-home="pulse">{T('more_pulse')} &rarr;</a></div>
      <ol class="home-stories" id="home-stories" lang="en"></ol>
      <p class="pl-ai home-ai"><span class="pl-badge">{T('ai_badge')}</span> {T('ai_note')}</p>
    </section>
  </div>

  {booking_block(book, up, more=True, lang=lang, photo=True)}

  {testimonials_block(cfg.get("testimonials"), lang)}

  <div class="home-pair">
    <section class="pl-card pl-dark home-radicle" aria-labelledby="h-radicle">
      <span class="pl-badge pl-badge-inv">{T('members_only')}</span>
      <h2 id="h-radicle">{KNOWLEDGE}</h2>
      <p>{T('radicle_text')}</p>
      <div data-for="members" hidden><a class="btn btn-sm pl-cyan" href="{up}knowledge/" data-home="radicle-open">{T('open_radicle')}</a></div>
      <div data-for="public"><a class="btn btn-sm pl-cyan" href="membership/" data-home="radicle-member">{T('become_member')}</a>
        <button class="pl-member home-signin" type="button" data-home-signin>{T('members_sign_in')}</button></div>
    </section>
    <section class="pl-card home-newsletter" aria-labelledby="h-newsletter">
      <h2 id="h-newsletter">{esc(loc(news['title'], lang))}</h2>
      <p>{esc(loc(news['lead'], lang))}</p>
      <a class="btn btn-secondary btn-sm" href="newsletter/" data-home="newsletter">{T('subscribe')}</a>
    </section>
  </div>
</div>{newsletter_popup(cfg.get("popup"), lang)}"""
    from web.services import load as load_services
    about = load_services(lang=lang)["text"].get("about", {}).get("summary", "")
    return shell(ORG, body, 1, loc(hero["lead"], lang), tab="home", scripts=("home.js", "booking.js", "newsletter-popup.js", "testimonials.js"),
                 lang=lang, page="", jsonld=[organization_ld(members_claim(about))])


def forward_page(target: str, title: str) -> str:
    """A language-neutral address (/, /services/, /team/, ...) that forwards to /<lang>/<target>: the
    language chosen before (stored by the switch), else the browser's first of de/fr/en, else German.
    Query and fragment travel along (/services/?q=..&s=..#book). Search engines see the alternates."""
    depth = target.count("/")
    up = "../" * depth
    links = "".join(f'<li><a href="{up}{x}/{target}" hreflang="{x}" lang="{x}">{x.upper()}</a></li>' for x in LANGS)
    alternates = "".join(f'<link rel="alternate" hreflang="{x}" href="{SITE_ORIGIN}{SITE_BASE}{x}/{target}">'
                         for x in LANGS)
    forward_events = ('if (q.has("group") || q.has("type") || q.has("q")) { location.replace("events/" + location.search + '
                      'location.hash); return; }') if target == "" else ""
    return f"""<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="robots" content="noindex, follow">
{alternates}<link rel="alternate" hreflang="x-default" href="{SITE_ORIGIN}{SITE_BASE}{target}">
<script>(function () {{
  var q = new URLSearchParams(location.search);
  {forward_events}
  var langs = {json.dumps(list(LANGS))}, pick = null;
  try {{ pick = localStorage.getItem("sfr-lang"); }} catch (e) {{}}
  if (langs.indexOf(pick) < 0) {{
    pick = null;
    (navigator.languages || [navigator.language || ""]).some(function (l) {{
      l = String(l).slice(0, 2).toLowerCase(); if (langs.indexOf(l) >= 0) {{ pick = l; return true; }} return false; }});
  }}
  location.replace("{up}" + (pick || "{DEFAULT_LANG}") + "/{target}" + location.search + location.hash);
}})();</script>
<link rel="stylesheet" href="{up}assets/fonts.css{ver("fonts.css")}"><link rel="stylesheet" href="{up}assets/tokens.css{ver("tokens.css")}"><link rel="stylesheet" href="{up}assets/site.css{ver("site.css")}">
</head>
<body><main class="wrap block"><p>{ORG}</p><ul class="lang-pick">{links}</ul></main></body>
</html>
"""


# --------------------------------------------------------------------------- programme not yet out

def programme_pending(e: dict, igs: list[str]) -> str:
    """Upcoming IG meeting without a published programme: say it is in preparation with the
    steering board and invite topic ideas by email, with the subject naming the group."""
    group = " and ".join(igs)
    noun = "Innovation Group" if len(igs) == 1 else "Innovation Groups"
    board = "steering board" if len(igs) == 1 else "steering boards"
    subject = f"Topic idea for {noun} {group}"
    body = f"Meeting: {e['title']} ({fmt_date(e['date'], e['year'])})\n\nMy topic idea:\n"
    href = f"mailto:{CONTACT}?subject={quote(subject)}&body={quote(body)}"
    return f"""<section class="block programme-pending">
  <h2 class="h4">Programme</h2>
  <p>We are preparing the programme together with the {board} of the {noun} {esc(group)}.
  If you have a topic or a speaker in mind, tell us.</p>
  <p><a class="btn btn-secondary" href="{esc(href)}">Suggest a topic</a></p>
  <p class="muted">Or write to <a href="mailto:{CONTACT}">{CONTACT}</a>.</p>
</section>"""


# --------------------------------------------------------------------------- who is coming

def attending_block(a: "att.Attending | None", wall: dict) -> str:
    """Logos of the member organisations registered for an upcoming event (config/logo_wall.json).
    Non-members are only counted. Nothing is shown below the configured minimum."""
    if not a or not a.members:
        return ""
    cap = int(wall.get("max_logos") or 12)
    shown, rest = a.members[:cap], len(a.members) - cap
    tiles = []
    for o in shown:
        cls = "lw-tile lw-dark" if o.dark else "lw-tile"
        inner = (f'<img src="{SITE_BASE}assets/members/{esc(o.logo)}" alt="{esc(o.name)}" loading="lazy">'
                 if o.logo else f'<span class="lw-name">{esc(o.name)}</span>')
        tiles.append(f'<li class="{cls}" title="{esc(o.name)}">{inner}</li>')
    more = []
    if rest > 0:
        more.append(f"and {rest} more member organisation{'s' if rest != 1 else ''}")
    if a.others:
        more.append(f"plus {a.others} other organisation{'s' if a.others != 1 else ''}")
    lines = "".join(f'<p class="lw-more">{m}</p>' for m in more)
    return f"""<section class="logo-wall" aria-labelledby="lw-h">
      <h2 class="lw-head" id="lw-h">{esc(wall.get("heading") or "Member organisations attending")}</h2>
      <ul class="lw-grid">{"".join(tiles)}</ul>
      {lines}
    </section>"""


# --------------------------------------------------------------------------- canton partner logo

CANTON_FILE = ROOT.parent / "config" / "canton_partners.json"


def canton_partners() -> dict:
    return json.loads(CANTON_FILE.read_text(encoding="utf-8"))


def event_canton(e: dict, cfg: dict) -> str | None:
    """Canton whose partner logo the event's page carries: set by slug in the settings file, else the
    canton of the map pin on monday (stored by the sync). Only SFR and Innovation Group events
    (cfg 'kinds'); partner events never."""
    if not cfg.get("enabled") or e["kind"] not in cfg.get("kinds", ("sfr", "ig")):
        return None
    by_slug = cfg.get("events") or {}
    kt = by_slug[e["slug"]] if e.get("slug") in by_slug else e.get("canton")
    return kt if kt in (cfg.get("partners") or {}) else None


def canton_block(e: dict, cfg: dict | None = None) -> str:
    cfg = canton_partners() if cfg is None else cfg
    kt = event_canton(e, cfg)
    if not kt:
        return ""
    p = cfg["partners"][kt]
    img = f'<img src="{SITE_BASE}assets/img/partners/{esc(p["logo"])}" alt="{esc(p["name"])}" loading="lazy">'
    if p.get("url"):
        img = f'<a href="{esc(p["url"])}" rel="noopener" target="_blank">{img}</a>'
    return f"""<section class="canton-partner" aria-labelledby="cp-h" data-canton="{kt}">
      <h2 class="cp-head" id="cp-h">{esc(cfg.get("heading") or "Supported by")}</h2>
      <p class="cp-logo">{img}</p>
    </section>"""


# --------------------------------------------------------------------------- event page

def event_ld(e: dict, page_url: str) -> dict | None:
    """schema.org Event for an SFR or Innovation Group event with a day and a place (Google needs both)."""
    if not e["date"] or not e["location"]:
        return None
    from zoneinfo import ZoneInfo
    zurich = ZoneInfo("Europe/Zurich")
    stamp = lambda t: datetime.combine(e["date"], t, zurich).isoformat() if t else e["date"].isoformat()  # noqa: E731
    loc = e["location"]
    online = bool(ONLINE.search(loc) or loc.lower().startswith("http"))
    place = re.sub(r"\s+", " ", re.sub(r"https?://\S+", "", ONLINE.sub("", loc))).strip(" ,;/()-")
    mode = "OfflineEventAttendanceMode" if not online else ("MixedEventAttendanceMode" if place
                                                              else "OnlineEventAttendanceMode")
    where = ([{"@type": "Place", "name": place, "address": place}] if place else []) + \
            ([{"@type": "VirtualLocation", "url": page_url}] if online else [])
    out = {"@type": "Event", "name": e["title"], "url": page_url, "startDate": stamp(e["start"]),
           "eventAttendanceMode": "https://schema.org/" + mode,
           "eventStatus": "https://schema.org/EventScheduled",
           "location": where[0] if len(where) == 1 else where,
           "organizer": {"@type": "Organization", "@id": ORG_ID, "name": ORG, "url": ORG_URL},
           "inLanguage": "en"}
    if e["start"] and e["end"]:
        out["endDate"] = stamp(e["end"])
    if (e["summary"] or "").strip():
        text = re.sub(r"\s+", " ", e["summary"]).strip()
        out["description"] = text if len(text) <= 500 else text[:500].rsplit(" ", 1)[0] + " ..."
    asset = primary_asset(e)
    if asset and asset not in IG_NO_PICTURE:
        out["image"] = f"{SITE_ORIGIN}{SITE_BASE}assets/img/ig/{asset}.webp"
    return out


def event_page(e: dict, today: date, attending: "att.Attending | None" = None, wall: dict | None = None) -> str:
    up = "../../"
    igs = ig_labels(e)
    upcoming = bool(e["date"] and e["date"] >= today)
    asset = primary_asset(e)
    facts = [("Date", esc(fmt_date(e["date"], e["year"])))]
    if time_range(e):
        facts.append(("Time", esc(time_range(e))))
    if e["location"]:
        m = maps_url(e["location"])
        place = (f'<a href="{esc(m)}" rel="noopener" target="_blank">{esc(e["location"])}'
                 f'<span class="visually-hidden"> (opens Google Maps)</span></a>' if m else esc(e["location"]))
        facts.append(("Place", place))
    if igs:
        facts.append(("Innovation Group" if len(igs) == 1 else "Innovation Groups", esc(", ".join(igs))))
    facts_html = "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in facts)

    reg = signup(e["url"]) if upcoming else None
    register, reg_block = "", ""
    if reg and reg["kind"] in ("tito", "eventbrite"):
        register = '<a class="btn btn-primary" href="#registration" data-register>Register</a>'
        reg_block = f"""<section class="block registration" id="registration"
    data-provider="{reg['kind']}" data-ref="{esc(reg['ref'])}">
  <h2 class="h4">Registration</h2>
  <p class="muted reg-note">Registration runs on {reg['host']}. The form loads from {reg['host']} once you open it.</p>
  <div class="reg-actions">
    <button type="button" class="btn btn-primary" data-register>Open the registration form</button>
    <a class="btn btn-ghost btn-sm" href="{esc(reg['url'])}" rel="noopener" target="_blank">Register on {reg['host']} instead</a>
  </div>
  <div class="reg-widget" hidden></div>
</section>"""
    elif reg:
        register = f'<a class="btn btn-primary" href="{esc(reg["url"])}" rel="noopener" target="_blank">Register</a>'

    prog = ""
    if e["sessions"]:
        rows = []
        for s in e["sessions"]:
            who = "; ".join(f'{esc(p.get("name"))}' + (f', {esc(p.get("organisation"))}' if p.get("organisation") else "")
                            for p in s["speakers"] if p.get("name"))
            rows.append(f'<li><span class="p-time">{esc(s["time"] or "")}</span>'
                        f'<span class="p-body"><span class="p-title">{esc(s["title"])}</span>'
                        f'{f"<span class=p-who>{who}</span>" if who else ""}</span></li>')
        prog = f'<section class="block"><h2 class="h4">Programme</h2><ol class="programme">{"".join(rows)}</ol></section>'
    elif upcoming and e["kind"] == "ig" and igs:
        prog = programme_pending(e, igs)

    decks = ""
    if e["decks"] and not upcoming:
        items = "".join(
            f'<li class="deck"><span class="deck-title">{esc(d["title"])}'
            f'{" <span class=tag>Programme</span>" if d["programme"] else ""}</span>'
            f'<span class="deck-actions">'
            f'<button type="button" class="btn btn-secondary btn-sm deck-open" data-deck="{d["id"]}" disabled>'
            f'<span class="lock" aria-hidden="true"></span><span class="label">Sign in to open</span></button>'
            f'<button type="button" class="btn btn-ghost btn-sm deck-download" data-deck="{d["id"]}" data-mode="download" hidden>'
            f'<span class="label">Download</span></button></span></li>'
            for d in e["decks"])
        decks = f"""<section class="block" id="presentations" data-event="{e['id']}">
  <h2 class="h4">Presentations</h2>
  <p class="muted access-note">Available to members of {ORG} and to registered participants of this meeting.</p>
  <ul class="decks">{items}</ul>
</section>"""

    assembly = ""
    if e.get("assembly_docs"):
        names = {"agenda": "Agenda", "minutes": "Minutes", "slides": "Presentation"}
        btns = "".join(
            f'<button type="button" class="as-doc{"" if x["public"] else " is-locked"}" data-doc="{esc(x["key"])}"'
            f'{" data-public" if x["public"] else ""}>{"" if x["public"] else LOCK}<span class="label">{names.get(x["kind"], x["kind"])}</span>'
            f'{ARROW if x["public"] else ""}</button>' for x in e["assembly_docs"] if x["kind"] in names)
        assembly = f"""<section class="block" id="assembly">
  <h2 class="h4">Members' assembly</h2>
  <p class="muted">Minutes and presentations are for members of {ORG}: sign in with your work email.
  <a href="{up}en/association/#assembly">How the assembly works</a>.</p>
  <p class="as-ga-docs">{btns}</p>
</section>"""

    has_picture = bool(asset and asset not in IG_NO_PICTURE)
    hero_style = f' style="--hero-img:url({SITE_BASE}assets/img/ig/{asset}.webp)"' if has_picture else ""
    hero_icon = icon(asset, "hero-icon") if asset else ""
    body = f"""
<section class="hero hero-event{' hero-photo' if has_picture else ''}"{hero_style}>
  <div class="wrap">
    <p class="crumbs"><a href="{up}events/">All events</a></p>
    {hero_icon}
    <p class="sfr-sub01 eyebrow">{KIND_LABEL[e['kind']]}{(' &middot; ' + esc(igs[0])) if len(igs) == 1 else ''}</p>
    <h1>{esc(e['title'])}</h1>
    <p class="hero-date">{esc(fmt_date(e['date'], e['year']))}</p>
  </div>
</section>
<div class="wrap event-grid">
  <article class="event-main">
    {paragraphs(e['summary']) and '<section class="block summary">' + paragraphs(e['summary']) + '</section>'}
    {reg_block}
    {prog}
    {assembly}
    {decks}
  </article>
  <aside class="event-side">
    <dl class="facts">{facts_html}</dl>
    {register}
    <button type="button" class="btn btn-ghost btn-sm share" data-share>Copy link to this event</button>
    {canton_block(e)}
    {attending_block(attending, wall or {}) if upcoming else ""}
  </aside>
</div>"""
    desc = (e["summary"] or "").strip().split("\n")[0][:200]
    own = f"events/{e['slug']}/"
    ld = event_ld(e, f"{SITE_ORIGIN}{SITE_BASE}{own}")
    return shell(f"{e['title']} | {ORG}", body, 2, desc, scripts=("association.js",) if assembly else (),
                 path=own, jsonld=[ld] if ld else None,
                 image=f"assets/img/ig/{asset}.webp" if has_picture else None)


# --------------------------------------------------------------------------- knowledge tab

# Radicle's topic folders, as the reader's tree shows them. Only these names are public (they are also in
# static/knowledge/app.js); topics, projects and counts stay behind the sign-in.
RADICLE_FOLDERS = ("Agri Economics", "Animal Health", "Crop Production", "Environment", "Food Processing", "Food Safety",
                   "Food Systems", "Genetics", "Livestock", "Nutrition", "Plant Health", "Precision Agriculture",
                   "Social Rural", "Soil", "Water", "All Topics")


def knowledge_teaser(finder_icon: str) -> str:
    """The reader's left column as plain text beside the sign-in card: visitors read what Radicle holds but
    cannot open it. This is public, so nothing that is for members may go in."""
    folders = "".join(f'<span class="tree-folder-head"><span class="tree-chevron" aria-hidden="true">\u25b6</span><span>{esc(name)}</span></span>'
                      for name in RADICLE_FOLDERS)
    return f"""<div class="kn-teaser">
    <span class="side-tools"><span class="side-tool"><span class="side-tool-ic" aria-hidden="true">{finder_icon}</span> Funding Finder</span></span>
    <span class="side-tree-label">Topics</span>
    <span class="topic-tree">{folders}</span>
  </div>"""


def knowledge_page() -> str:
    """Radicle's wiki reader (sidebar tree, tabs, Cmd+K, graph) as an empty shell: the content
    loads in the browser after a member signs in (functions/v1/knowledge), so none of it is
    ever published on this public site."""
    finder_icon = ('<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" '
                   'stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/>'
                   '<path d="M20 20l-3.5-3.5"/><path d="M11 8v6M8 11h6"/></svg>')
    body = f"""
<div class="kn-app">
<div id="app">
  <aside id="sidebar" aria-label="Topic navigation">
    <div class="sidebar-head">
      <div class="brand" id="brand-home" title="Home" role="button" tabindex="0">
        <span class="brand-mark" aria-hidden="true">
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
            <path d="M12 3v18"/><path d="M12 9c0-3-2.5-5-5.5-5C6.5 7 9 9 12 9z"/><path d="M12 14c0-3 2.5-5 5.5-5C17.5 12 15 14 12 14z"/>
          </svg>
        </span>
        <span class="brand-text"><span class="brand-title">Radicle</span><span class="brand-sub">KNOWLEDGE</span></span>
      </div>
      <button id="sidebar-close" class="icon-btn only-narrow" title="Close sidebar" aria-label="Close sidebar">&times;</button>
    </div>
    <div class="sidebar-search">
      <input id="tree-filter" type="search" placeholder="Filter topics ..." autocomplete="off" spellcheck="false">
      <button id="open-switcher-hint" class="kbd-hint" title="Quick search (Cmd+K)">&#8984;K</button>
    </div>
    <nav class="side-tools" aria-label="Tools">
      <button class="side-tool" id="nav-funding-finder" type="button"><span class="side-tool-ic" aria-hidden="true">{finder_icon}</span> Funding Finder</button>
    </nav>
    <div class="side-tree-label">Topics</div>
    <nav id="topic-tree" class="topic-tree" aria-label="Topics"></nav>
  </aside>
  <div id="sidebar-scrim" class="scrim" hidden></div>

  <section id="main" aria-label="Radicle content">
    <div class="topbar">
      <button id="sidebar-toggle" class="icon-btn" title="Toggle sidebar" aria-label="Toggle sidebar">
        <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M3 5h18M3 12h18M3 19h18"/></svg>
      </button>
      <div id="tabbar" class="tabbar" role="tablist"></div>
      <button id="graph-toggle" class="icon-btn" title="Toggle graph view" aria-label="Toggle graph view">
        <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="6" cy="6" r="2.6"/><circle cx="18" cy="9" r="2.6"/><circle cx="10" cy="18" r="2.6"/><path d="M8.3 7.2l7 1.3M7 8.4l2 7.2M16.3 11l-4.6 5.3"/></svg>
      </button>
    </div>
    <div id="content" class="content" tabindex="-1"></div>
    <div class="statusbar"><span id="status-text"></span></div>
  </section>

  <aside id="graphpane" aria-label="Topic graph" hidden>
    <div class="graph-head">
      <span class="graph-title">Graph view</span>
      <label class="local-toggle" title="Show only the current topic and its neighbours"><input type="checkbox" id="local-graph-toggle" checked> Local graph</label>
      <label class="local-toggle" title="Also include neighbours of neighbours (2 hops out)"><input type="checkbox" id="graph-hops-toggle"> 2 hops</label>
      <button id="graph-close" class="icon-btn" title="Close graph" aria-label="Close graph">&times;</button>
    </div>
    <div id="graph-canvas"></div>
    <div class="graph-legend">
      <span>Colour = domain</span>
      <span><i class="ring ring-critical"></i>Critical gaps</span>
      <span><i class="ring ring-mid"></i>Moderate</span>
      <span>Size = projects</span>
    </div>
  </aside>
</div>

<div id="switcher" class="modal-overlay" hidden>
  <div class="switcher-panel" role="dialog" aria-modal="true" aria-label="Quick search">
    <input id="switcher-input" type="text" placeholder="Jump to a topic ... (type to search projects too)" autocomplete="off" spellcheck="false">
    <div id="switcher-results" class="switcher-results"></div>
    <div class="switcher-foot"><span><kbd>&uarr;</kbd><kbd>&darr;</kbd> navigate</span><span><kbd>&crarr;</kbd> open</span><span><kbd>esc</kbd> close</span></div>
  </div>
</div>

<div id="auth-gate" class="modal-overlay auth-gate" hidden>
  {knowledge_teaser(finder_icon)}
  <div class="auth-main"><div class="auth-card">
    <div class="auth-icon" aria-hidden="true">
      <svg viewBox="0 0 24 24" width="30" height="30" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><rect x="4" y="10" width="16" height="10" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/></svg>
    </div>
    <h2>Sign in to open {KNOWLEDGE}</h2>
    <p>For members of {ORG}.</p>
    <button class="auth-link" type="button">Sign in</button>
  </div></div>
</div>
<noscript><p class="wrap">This section needs JavaScript and a member sign-in.</p></noscript>
</div>{funding_dialog() if funding_list_published() else ""}"""
    return shell(f"{KNOWLEDGE} | {ORG}", body, 1, path="knowledge/", description=
                 "Radicle: Swiss agro-food research topics, funded projects and a funding finder for members "
                 f"of {ORG}.", tab="knowledge", body_class="kn-page",
                 styles=("knowledge/app.css",),
                 scripts=("knowledge/vendor/marked.min.js", "knowledge/vendor/purify.min.js",
                          "knowledge/vendor/force-graph.min.js",
                          *(("knowledge/unlock.js",) if funding_list_published() else ()), "knowledge/app.js"))


# --------------------------------------------------------------------------- pulse tab

def pulse_page() -> str:
    """Pulse: AI-curated agro-food news. An empty shell; stories load in the browser from
    functions/v1/pulse, which serves staff, members or everyone as pulse.setting 'public' says
    ('false', 'members', 'true')."""
    public = pulse_audience() == "public"
    body = f"""
<header class="np-mast" id="pl-hero">
  <div class="wrap">
    <div class="np-bar">
      <span class="np-date" id="np-date"></span>
      <div class="np-head" id="pl-hero-head">
        <p class="np-title"><a href="./" data-back>Pulse</a></p>
        <p class="np-tagline">Agro-food news for Swiss innovators, selected and summarised by AI. Read the original before you quote.</p>
      </div>
      <span class="np-count" id="np-count"></span>
    </div>
  </div>
</header>
<div class="wrap pl-wrap" id="pulse" data-membership="{MEMBERSHIP_URL}">
  <nav class="np-nav" id="pl-filters" aria-label="Pulse sections" hidden>
    <div class="np-nav-links">
      <div class="np-scope" role="group" aria-label="Region">
        <button type="button" class="np-link is-on" data-scope="all" aria-pressed="true">All</button>
        <button type="button" class="np-link" data-scope="swiss" aria-pressed="false">Switzerland</button>
        <button type="button" class="np-link" data-scope="europe" aria-pressed="false">Europe</button>
        <button type="button" class="np-link" data-scope="global" aria-pressed="false">Global</button>
      </div>
      <label class="visually-hidden" for="pl-ig">Innovation Group</label>
      <select class="np-igsel" id="pl-ig"><option value="">All Innovation Groups</option></select>
    </div>
    <form class="np-tools" role="search" data-no-submit>
      <label class="visually-hidden" for="pl-q">Search Pulse</label>
      <input id="pl-q" type="search" placeholder="Search Pulse">
      <label class="visually-hidden" for="pl-sort">Sort</label>
      <select id="pl-sort">
        <option value="new">Newest</option>
        <option value="rel">Most relevant</option>
        <option value="votes">Most useful</option>
      </select>
    </form>
    <div class="ep-toggle" id="pl-view" role="group" aria-label="View" hidden>
      <button type="button" class="is-on" data-view="feed" aria-pressed="true">Feed</button>
      <button type="button" data-view="paper" aria-pressed="false">E-newspaper</button>
    </div>
  </nav>
  <div id="pl-paper" hidden>
    <div class="ep-bar">
      <nav class="ep-tabs" id="ep-tabs" aria-label="Pages of the e-newspaper">
        <a class="np-link" href="?view=paper" data-ep-page="1">Front page</a>
        <a class="np-link" href="?view=paper&amp;p=2" data-ep-page="2">Switzerland</a>
        <a class="np-link" href="?view=paper&amp;p=3" data-ep-page="3">Europe and world</a>
        <a class="np-link" href="?view=paper&amp;p=4" data-ep-page="4">Innovation Groups</a>
      </nav>
      <div class="ep-toggle" role="group" aria-label="View">
        <button type="button" data-view="feed" aria-pressed="false">Feed</button>
        <button type="button" class="is-on" data-view="paper" aria-pressed="true">E-newspaper</button>
      </div>
    </div>
    <div id="ep-page"></div>
  </div>
  <div id="pl-feed">
    <div id="pl-front"></div>
    <h2 class="np-section-head" id="pl-grid-head" hidden>Latest</h2>
    <div id="pl-list"></div>
    <p class="empty" id="pl-empty" hidden>No story matches these filters. Try another Innovation Group or region.</p>
  </div>
  <article id="pl-story" hidden></article>
  <p class="muted" id="pl-note" role="status">Loading Pulse\u2026</p>
  <section class="np-how">
    <h2 class="np-section-head">How Pulse works</h2>
    <ol class="pl-how">
      <li>We read open news feeds and the free newsletters sent to {ORG}.</li>
      <li>AI selects what matters for our members, writes a short English summary and groups reports of the same event.</li>
      <li>Every summary links to the original article. Pictures are our own Innovation Group art.</li>
      <li>Once a week the e-newspaper gathers the best stories on four pages. AI takes its figures from the summaries,
        and each number is checked against the summary it came from.</li>
    </ol>
    <p class="pl-small"><a href="mailto:{CONTACT}?subject=Pulse%3A%20wrong%20summary">Report a wrong summary</a></p>
  </section>
</div>
<noscript><p class="wrap">Pulse needs JavaScript.</p></noscript>"""
    page = shell(f"Pulse | {ORG}", body, 1, path="pulse/" if public else None, description=
                 "Pulse: what moved in Swiss and European agro-food, summarised in English with links to the originals.",
                 tab="pulse", scripts=("pulse-paper.js", "pulse.js"))
    if not public:
        page = page.replace("<head>", '<head>\n<meta name="robots" content="noindex">', 1)
    return page


# --------------------------------------------------------------------------- statistics (staff only)

def stats_page() -> str:
    """Empty shell: figures load in the browser for signed-in staff (functions/v1/stats)."""
    body = f"""
<section class="hero hero-compact"><div class="wrap">
  <p class="sfr-sub01 eyebrow">For Swiss Food Research staff</p>
  <h1>Statistics</h1>
</div></section>
<div class="wrap block" id="stats" data-ad-names="{esc(json.dumps({k: v.get("label") or k for k, v in [("membership", load_ads().get("membership") or {})] + list((load_ads().get("services") or {}).items())}))}">
  <form class="st-controls" data-no-submit>
    <label for="st-period">Period</label>
    <select id="st-period">
      <option value="7">Last 7 days</option>
      <option value="30" selected>Last 30 days</option>
      <option value="90">Last 90 days</option>
      <option value="365">Last 12 months</option>
      <option value="custom">Choose dates</option>
    </select>
    <span id="st-custom" hidden>
      <label class="visually-hidden" for="st-from">From</label><input type="date" id="st-from">
      <label class="visually-hidden" for="st-to">To</label><input type="date" id="st-to">
      <button type="button" class="btn btn-secondary btn-sm" id="st-apply">Show</button>
    </span>
  </form>
  <p class="muted" id="stats-note" role="status">Sign in with your Swiss Food Research address to see the statistics.</p>
  <div id="stats-out"></div>{FUNDING_ORDERS if funding_list_published() else ""}
</div>"""
    return shell(f"Statistics | {ORG}", body, 1, "Usage statistics of the Swiss Food Research website, for staff.", tab="stats",
                 scripts=("stats.js", *(("orders.js",) if funding_list_published() else ()))).replace("<head>", '<head>\n<meta name="robots" content="noindex">', 1)


# --------------------------------------------------------------------------- privacy

PRIVACY_UPDATED = "21 December 2026"


# Connectors: per connector the edge function, how it is named, what it reads and how the guide describes it.
# The guide for all of them is one page, /connect/ ("Connect your AI to our Knowledge"). Each connector's
# <fn>/authorize still sends people to its own sign-in page ("path"): /connect/ for Radicle (the address people
# already use), /connect/pulse/ for Pulse. /connect/pulse/ without a request forwards to /connect/#pulse.
CONNECTORS = {
    "radicle": {
        "fn": "radicle-mcp", "name": "Radicle", "path": "connect/", "tab": "knowledge",
        "cap": RADICLE_DAILY_CAP, "privacy": "radicle-connector",
        "who": "members of Swiss Food Research", "who_short": "a member address",
        "reads": "Radicle's topic articles, research gaps, research projects and funding programmes",
        "what": "Swiss research projects, research gaps and funding programmes",
        "about": """Your AI can search Radicle's topic articles, research gaps, Swiss research projects and funding programmes
      and cite them in its answers. It can narrow projects by funder, institution, year and budget, for example "Innosuisse
      projects at ZHAW since 2020". Radicle is for members of {org}: you sign in with your work address, as on the Knowledge tab.""",
        "typical": "A typical research question uses five to ten calls.",
    },
    "pulse": {
        "fn": "pulse-mcp", "name": "Pulse", "path": "connect/pulse/", "tab": "pulse",
        "cap": PULSE_DAILY_CAP, "privacy": "pulse-connector",
        "who": "Swiss Food Research staff and members", "who_short": "an address that may read Pulse",
        "reads": "the news stories Pulse shows, with their summaries, sources and links",
        "what": "agro-food news with sources, by Innovation Group",
        "about": """Your AI can read the stories Pulse shows: the latest news, a search for a company, technology or regulation,
      and what is moving for each Innovation Group, always with the source and the link to the original report. Ask it, for
      example, "What happened in packaging this week?". Whoever can read Pulse on the hub can connect it, with the same work address.""",
        "typical": "A typical question uses one to three calls.",
    },
}


def _connect_root(app: str, guide: str) -> str:
    """The element connect.js works on: which connector's sign-in this page handles, and where its guide is."""
    c = CONNECTORS[app]
    url = f"{SUPABASE_URL}/functions/v1/{c['fn']}"
    return (f'<div class="wrap block cx" id="connect" data-mcp="{esc(url)}" data-app="{esc(app)}" data-name="{esc(c["name"])}"\n'
            f'     data-cap="{c["cap"]}" data-who="{esc(c["who"])}" data-who-short="{esc(c["who_short"])}" '
            f'data-reads="{esc(c["reads"])}" data-guide="{esc(guide)}">\n'
            f'  <section class="cx-approve" id="cx-approve" hidden aria-live="polite">\n'
            f'    <h2 id="cx-title">Connect {c["name"]}</h2>\n    <div id="cx-body"></div>\n  </section>')


def connect_page(app: str = "radicle") -> str:
    """/connect/: the guide for all connectors, and Radicle's sign-in step. /connect/pulse/ (app="pulse"): Pulse's
    sign-in step only; without a request connect.js forwards it to /connect/#pulse. <fn>/authorize sends people to
    the connector's page with ?req=<signed request>; connect.js signs them in with the hub login and posts the
    session to <fn>/approve. Not linked from the menu."""
    c = CONNECTORS[app]
    depth = c["path"].count("/")
    up = "../" * depth
    head = '<head>\n<meta name="robots" content="noindex">'
    if app != "radicle":
        body = f"""
<section class="hero hero-compact"><div class="wrap">
  <p class="sfr-sub01 eyebrow">{c["name"]}</p>
  <h1>Connect your AI to our Knowledge</h1>
</div></section>
{_connect_root(app, f"{up}connect/#{app}")}
  <div class="cx-guide" id="cx-guide">
    <p>How to connect {c["name"]} and our other connectors: <a href="{up}connect/#{app}">Connect your AI to our Knowledge</a>.</p>
  </div>
</div>"""
        return shell(f"Connect {c['name']} | {ORG}", body, depth, f"Connect {c['name']} to Claude, ChatGPT or another AI app.",
                     tab=c["tab"], scripts=("connect.js",)).replace("<head>", head, 1)

    names = [o["name"] for o in CONNECTORS.values()]
    both = " and ".join(names) if len(names) < 3 else ", ".join(names[:-1]) + " and " + names[-1]
    pick = "".join(f'<a class="cx-pick-item" href="#{k}"><strong>{o["name"]}</strong>{o["what"][0].upper() + o["what"][1:]}.</a>'
                   for k, o in CONNECTORS.items())
    sections = ""
    for k, o in CONNECTORS.items():
        url = f"{SUPABASE_URL}/functions/v1/{o['fn']}"
        sections += f"""
    <section class="cx-conn" id="{k}">
      <h2>{o["name"]}: {o["what"]}</h2>
      <p>{o["about"].format(org=ORG)}</p>
      <div class="cx-url"><code>{esc(url)}</code><button type="button" class="btn btn-secondary btn-sm cx-copy" data-copy="{esc(url)}">Copy</button></div>
      <p class="muted">Members can make {o["cap"]} {o["name"]} calls a day; {ORG} staff have no daily limit. {o["typical"]}
      Each call is logged with your email address (<a href="{up}privacy/#{o["privacy"]}">privacy notes</a>).</p>
    </section>"""
    body = f"""
<section class="hero hero-compact"><div class="wrap">
  <p class="sfr-sub01 eyebrow">{both} in Claude, ChatGPT and other AI apps</p>
  <h1>Connect your AI to our Knowledge</h1>
</div></section>
{_connect_root(app, "")}
  <div class="cx-guide" id="cx-guide">
    <p class="lead">{both} connect to Claude, ChatGPT and other AI apps that support remote MCP connectors. Your AI then
    answers from {ORG}'s own sources and cites them. Add one connector or all of them; each has its own address and sign-in.</p>
    <nav class="cx-pick" aria-label="Connectors">{pick}</nav>
    {sections}
    <h2>Add a connector to Claude</h2>
    <ol>
      <li>Open <strong>Customize &gt; Connectors</strong>, select <strong>+</strong>, then <strong>Add custom connector</strong>.</li>
      <li>Name it <strong>{"</strong> or <strong>".join(names)}</strong>, paste its address and select <strong>Add</strong>.</li>
      <li>Select <strong>Connect</strong> and sign in with your work address on the page that opens.</li>
    </ol>
    <p class="muted">On Claude Team and Enterprise plans an Owner adds the connector for the organisation first; members then select Connect.
    The Free plan allows one custom connector.</p>
    <h2>Add a connector to ChatGPT</h2>
    <ol>
      <li>Open <strong>Settings &gt; Apps &amp; Connectors &gt; Advanced settings</strong> and turn on <strong>Developer mode</strong>
      (on Business and Enterprise plans an admin may need to allow it).</li>
      <li>Select <strong>Create</strong>, name it <strong>{"</strong> or <strong>".join(names)}</strong>, paste its address and choose <strong>OAuth</strong>.</li>
      <li>Sign in with your work address on the page that opens.</li>
    </ol>
    <h2>Other apps</h2>
    <p>Le Chat, Cursor, VS Code and other MCP clients work the same way: add a remote (HTTP) MCP server with the connector's
    address and sign in when asked.</p>
    <h2>Good to know</h2>
    <ul>
      <li>The connectors only read: your AI cannot change anything.</li>
      <li>Repeat the steps for each connector you want; you can disconnect any of them at any time in the app.</li>
      <li>Questions: <a href="mailto:{CONTACT}">{CONTACT}</a>.</li>
    </ul>
  </div>
</div>"""
    return shell(f"Connect your AI to our Knowledge | {ORG}", body, depth,
                 f"Connect {both} to Claude, ChatGPT or another AI app.",
                 tab=c["tab"], scripts=("connect.js",)).replace("<head>", head, 1)


FUNDING_LIST_PRIVACY = f"""<h2 id="funding-list">Buying access to the funding schemes</h2>
<p>When you buy access to the funding schemes in Radicle, the website stores your name, company and email address, the price, the time of
the order and of the payment, and how long your access lasts. The order number and the amount go to TWINT, but not your name, company or
email address. TWINT tells us whether you have paid. We do not store any details of your TWINT account. You sign in before you buy, so the website keeps an account with your email address, also if you
do not buy; write to {CONTACT} to have it deleted. For start-up members the website also notes whether their annual fee is CHF 150 or less, because the
schemes are then not included. The receipt is sent from {CONTACT} through {ORG}'s Microsoft 365. Orders that are not paid are
deleted after 30 days. Paid orders are accounting records, which Swiss law requires us to keep for ten years.</p>

"""


def privacy_page() -> str:
    body = f"""
<section class="hero hero-compact"><div class="wrap">
  <p class="sfr-sub01 eyebrow">{ORG}</p>
  <h1>Privacy on the Swiss Food Research website</h1>
</div></section>
<div class="wrap block"><div class="prose">
<p class="lead">This page explains what the Swiss Food Research website (Events, Radicle \u2013 Knowledge, Pulse and the presentation
archive) does with personal data. For personal data that {ORG} processes outside the website, for example in its
member administration, write to <a href="mailto:{CONTACT}">{CONTACT}</a>.</p>

<h2>Who is responsible</h2>
<p>{ORG}, Technoparkstrasse 1, Postfach 140, 8005 Z\u00fcrich, Switzerland.
Questions and requests: <a href="mailto:{CONTACT}">{CONTACT}</a>.</p>

<h2>Browsing without signing in</h2>
<p>The website sets no cookies and loads no fonts, scripts or images from other websites: they all come
from the website itself. The pages are served by GitHub Pages (GitHub, Inc., USA), whose
servers record technical access data such as IP addresses under
<a href="https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement">GitHub's privacy statement</a>.
Every request first passes through Cloudflare (Cloudflare, Inc., USA), which protects the site, forwards the
addresses of the former website to their new pages and likewise records technical access data such as IP addresses under
<a href="https://www.cloudflare.com/privacypolicy/">Cloudflare's privacy policy</a>.</p>
<p>The home, services, association, membership, members, team and imprint pages exist in German, French and English.
The language you choose is remembered in your browser's local storage (not a cookie), so the website opens in that language
next time. Besides your sign-in (see below), the website stores only three other things in your browser, and none leaves it:
the open topic tabs of Radicle \u2013 Knowledge for the current browser session; while you connect an AI app to
Radicle, that app's request for up to 20 minutes; and whether you have closed the newsletter pop-up of the home page
(so that it stays away for 30 days) or gone on to the newsletter page (so that it does not come back). An email address
typed into the pop-up is passed to the newsletter page within the browser session and deleted there at once; the pop-up
sends nothing anywhere.</p>

<h2>Usage counting</h2>
<p>To learn which events and services interest visitors, the website counts a few actions: page views,
clicks on Register, ads shown and clicked, clicks on email buttons and on the home page's buttons, whether the home
page's newsletter pop-up was shown, used or closed, the questions chosen,
services opened and buttons used on the services page, whether the 1:1 booking calendar was opened (home and services
pages), searches and filters on the events list,
clicks on the email and LinkedIn links of the team page and on the photos that open a staff member's profile (with the staff member's name, never an address), downloads of the
membership applications, the opening of the membership form and clicks on the membership page's benefits and booking
button, clicks on a member's logo on the members page
(with the organisation's name), switches between German, French and English, in
Radicle \u2013 Knowledge the topics opened and how often the quick search and the Funding Finder are used, and in
Pulse the stories opened, clicks to the original reports, Useful votes, and the filters and search terms used.</p>
<p>Each count holds only the time, the page, the action, a short reference (for example the event, the ad, the Pulse story
or a search term), the visitor's role (visitor, participant, member or staff), the website the visitor
came from (domain only) and whether the device is mobile. No IP address, email address, cookie or
identifier is stored, so counts cannot be linked to a person or to each other. Text typed into
Radicle \u2013 Knowledge, including project ideas, is never counted. Counts are deleted after 13 months.
Only {ORG} staff can see the totals.</p>

<h2>Signing in</h2>
<p>To open presentations, the members' documents of the association, Pulse or Radicle \u2013 Knowledge you sign
in with Microsoft or with a link or code sent to your email address. The sign-in email is sent from
{CONTACT} through {ORG}'s Microsoft 365. The website then stores your email address and the times you signed in. Your
sign-in is kept in your browser's local storage (not a cookie) until you sign out. With Microsoft
sign-in, Microsoft confirms your address under its own privacy terms. The sign-in service also keeps
a record of sign-ins with the network (IP) address used, to protect accounts against misuse.
To delete your account, write to us.</p>

<h2 id="radicle-connector">Radicle in your AI app</h2>
<p>Members can connect Radicle to Claude, ChatGPT or another AI app (an MCP connector). You sign in with the website
login; the app then receives its own access, valid for eight hours and renewed for up to 30 days while you
remain a member. Each call the app makes to Radicle is logged with your email address, the domain of your
organisation, the tool used and the time, so that we can enforce the daily limit of {RADICLE_DAILY_CAP} calls for members (staff have none), trace
misuse and see which parts of Radicle members use. The log does not contain what you ask your AI or Radicle's
answers. It is deleted after 13 months, and only {ORG} staff can see it. Your questions and the answers are
processed by the provider of your AI app under its own terms.</p>

<h2 id="pulse-connector">Pulse in your AI app</h2>
<p>Whoever may read Pulse on the website can also connect it to Claude, ChatGPT or another AI app (an MCP connector). Sign-in
and access work as for Radicle: the app receives its own access, valid for eight hours and renewed for up to 30 days
while you may still read Pulse. Each call the app makes to Pulse is logged with your email address, the domain of your
organisation, the tool used and the time, so that we can enforce the daily limit of {PULSE_DAILY_CAP} calls for members (staff
have none), trace misuse and see how Pulse is used. The log does not contain what you ask your AI or Pulse's answers.
It is deleted after 13 months, and only {ORG} staff can see it. The connector does not show who voted for a story.</p>

<h2>Presentations</h2>
<p>Presentations stay on the SharePoint site of {ORG}. When you open one, the website checks whether you may:
members of {ORG} by the domain of their email address, participants by their registration. Each
request is logged with your email address, the presentation, the result and the time, so that misuse
can be traced. This log is deleted after 13 months. The presentation itself opens through a
time-limited Microsoft link.</p>

<h2>Association documents</h2>
<p>The Association page (in German, French and English) lists the members' assemblies with their agenda,
minutes and presentation. Minutes and presentations are for members of {ORG}. The website finds them on its
SharePoint site twice an hour and opens them in the same way as presentations:
the website checks your email address, logs the request with your email address, the document, the result
and the time, deletes that log after 13 months, and opens the file through a time-limited Microsoft
link. Public documents such as the agendas, the statutes, the charter and the annual reports open without
signing in; the website does not log who opens those.</p>
<p>The media library on the same page offers the {ORG} logos to everyone, without signing in and without
logging. Its master slides and other templates are for {ORG} staff and members of its board only. To know who sits on the board, the website copies from {ORG}'s contact database the
email address of each board member, and nothing else, every half hour; an address leaves the website when the
person leaves the board. Board members may create a website account with that address. The list of files and
each download are checked against staff and board in the same way as above, and each download is logged
with your email address, the file, the result and the time, and deleted after 13 months.</p>

<h2>Registrations</h2>
<p>Registrations made through ti.to or Eventbrite reach {ORG}'s event planning in monday.com. The website
copies only the email address and the registration status, to give participants access to the
presentations of their event. A registration leaves the website when it is removed there.</p>
<p>On the page of an upcoming event, the website shows the logos of member organisations whose people have
registered, once at least five member organisations have. Registrations from other organisations are
only counted. No person is named. A member organisation that does not want to appear can write to
<a href="mailto:{CONTACT}">{CONTACT}</a>.</p>
<p>The members page lists the member organisations of {ORG} with their logo, website, Innovation Groups
and sector, copied once a week from the association's member records in monday.com. Individual members
(natural persons) are never listed. Logos belong to the members and are shown only to document their membership.</p>
<p>The team page shows, for each Innovation Group, the members of its steering board with name and organisation, and
event pages show the speakers of the programme with name and organisation. Both are copied from {ORG}'s event and
contact records in monday.com on every update. Anyone who does not want to appear can write to
<a href="mailto:{CONTACT}">{CONTACT}</a>.</p>
<p>The ti.to and Eventbrite sign-up forms load only when you open them on an event page; their own
privacy policies then apply. Links to Google Maps open Google Maps only when you click them.</p>

<h2>Booking a 1:1 session</h2>
<p>The home and services pages offer a free 1:1 session booked through Calendly (Calendly LLC, USA). The booking calendar
loads only when you click "Show available slots"; until then the page contacts no Calendly server. Once it
loads, Calendly's own <a href="https://calendly.com/legal/privacy-notice">privacy notice</a> applies and Calendly
may set cookies. The details you enter in the booking form go to Calendly and to {ORG} staff, who use them
only to prepare and hold the session.</p>

<h2>Newsletter</h2>
<p>The newsletter page asks for salutation, name, email address, organisation, role, preferred language, country
(canton for Switzerland) and, if you wish, the Innovation Groups whose invitations you want. The form sends these
details to an automation run by {ORG} on n8n (n8n GmbH, Germany), which keeps them for up to 30 days and emails you a
confirmation link from {CONTACT} through Microsoft 365. Until you click it nothing else happens, and unconfirmed
entries are deleted after 30 days. When you click, your details go to Mailchimp (The Rocket Science Group LLC, an
Intuit company, USA), where the mailing list is kept, together with the time and the IP address of the sign-up and of
the confirmation as proof of consent, and you receive a welcome email. The same details are then added to {ORG}'s
contact records in monday.com, so that staff can invite you to the events you are interested in. Mailchimp's
<a href="https://www.intuit.com/privacy/statement/">privacy statement</a> applies to the mailing; it counts opens and
clicks of the newsletter. You can unsubscribe or change your details through the links in every newsletter, or by
writing to <a href="mailto:{CONTACT}">{CONTACT}</a>; an unsubscribe is noted in the contact records, so you are not
added again.</p>

<h2>Applying for membership</h2>
<p>The membership page offers the application forms as PDF files from the website itself. The contact form for sending
an application is provided by monday.com (monday.com Ltd., Israel). It loads only when you click "Show the form";
until then the page contacts no monday.com server. The details you enter go to {ORG}'s membership records in
monday.com, under <a href="https://monday.com/l/privacy/privacy-policy/">monday.com's privacy policy</a>, and are used
only to handle your application.</p>

<h2>Radicle \u2013 Knowledge</h2>
<p>Searches and Funding Finder requests are processed to show results and are not saved in the website's
database. The articles,
projects and funding programmes come from public sources and from {ORG}'s own records. The projects come
from the federal ARAMIS database, the Swiss National Science Foundation, regiosuisse, the public project
pages of ZHAW, BFH and FiBL and the Federal Office for Agriculture's resource programme; where these name a project lead or partner organisations, Radicle shows them as
published there.</p>

{FUNDING_LIST_PRIVACY if funding_list_published() else ""}<h2>Pulse</h2>
<p>Pulse shows short summaries of public news articles, written by AI, with a link to each original. When a
member marks a story as useful, the website stores the member's email address with the story, so that each
member counts once and can withdraw the vote. Others see only the number of votes. Votes are deleted on request.</p>

<h2>Translations</h2>
<p>Event titles and descriptions written in German or French are translated into English with the Claude API of
Anthropic (Anthropic PBC, USA). Only the title and description of the event are sent, once per change, under
Anthropic's commercial terms.</p>

<h2>Where data is kept</h2>
<p>The website's database and functions run on Supabase, in its Zurich data centre: sign-ins, the usage counts, the
access logs of presentations, association documents and the Radicle and Pulse connectors, Pulse votes, the copies of the
member list with logos, of registrations and of steering boards, and the index of documents. Event data comes from
monday.com. Presentations and the association's documents are held in Microsoft SharePoint. Like any web service, Supabase keeps
technical request logs for a few days, which can include IP addresses and the addresses of the
requests; {ORG} uses them only to fix faults.</p>

<h2>Your rights</h2>
<p>You can ask what data the website holds about you, have it corrected or deleted, and withdraw from
signing in at any time: write to <a href="mailto:{CONTACT}">{CONTACT}</a>. You may also complain to the
Federal Data Protection and Information Commissioner (FDPIC).</p>

<p class="muted">Last updated {PRIVACY_UPDATED}.</p>
</div></div>"""
    return shell(f"Privacy | {ORG}", body, 1, f"How the website of {ORG} handles personal data.", tab="", path="privacy/")


# --------------------------------------------------------------------------- imprint

TEAM_FILE = ROOT.parent / "config" / "team.json"
MEMBERSHIP_FILE = ROOT.parent / "config" / "membership.json"


def comm_icon(name: str, cls: str = "comm-icon") -> str:
    """Design-system communication icon (web/static/img/comm/), masked so it takes the text colour."""
    return f'<span class="{cls}" style="--icon:url({SITE_BASE}assets/img/comm/{name}.svg)" aria-hidden="true"></span>'


def initials(name: str) -> str:
    parts = [p for p in re.sub(r"^(Prof\.|Dr\.|-Ing\.|\s)+", "", name).split() if p[:1].isalpha()]
    return (parts[0][0] + parts[-1][0]).upper() if len(parts) > 1 else name[:2].upper()


def chf(amount) -> str:
    """CHF 28'000 in Swiss style (apostrophe as thousands separator, as the Design System sets it)."""
    if isinstance(amount, (int, float)):
        return f"CHF {int(amount):,}".replace(",", "'") if amount else "CHF 0"
    return esc(amount)


def team_page(lang: str = "en", cfg: dict | None = None) -> str:
    """/<lang>/team/: the office (photo or initials, role, email, LinkedIn), the board, and per innovation
    group the SFR staff who lead it (config/team.json) and its steering board (monday People, copied by
    web/steering.py into data/steering.json)."""
    if cfg is None:
        from web import steering as st
        cfg = st.apply(json.loads(TEAM_FILE.read_text(encoding="utf-8")), st.load())
    T = lambda k: tr(k, lang)  # noqa: E731
    up = "../../"

    dialogs: list[str] = []

    def person(p: dict) -> str:
        pic = (f'<img class="tm-photo" src="{up}assets/img/team/{esc(p["photo"])}" alt="" loading="lazy">'
               if p.get("photo") else f'<span class="tm-photo tm-initials" aria-hidden="true">{esc(initials(p["name"]))}</span>')
        links = []
        if p.get("email"):
            links.append(f'<a href="mailto:{esc(p["email"])}" title="{esc(p["email"])}" data-track="team_click" '
                         f'data-ref="email: {esc(p["name"])}">{T("email")}</a>')
        if p.get("linkedin"):
            links.append(f'<a href="{esc(p["linkedin"])}" target="_blank" rel="noopener" data-track="team_click" '
                         f'data-ref="linkedin: {esc(p["name"])}">LinkedIn <span aria-hidden="true">&#8599;</span></a>')
        link_line = f'<p class="tm-links">{" &middot; ".join(links)}</p>' if links else ""
        if p.get("bio"):   # the photo opens the bio in a pop-up (team.js); without script the dialog stays closed
            did = "bio-" + re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", p["name"]).encode("ascii", "ignore").decode().lower()).strip("-")
            label = T("team_bio_open").replace("{name}", p["name"])
            big = pic.replace('class="tm-photo', 'class="tm-photo tm-photo-lg').replace(' loading="lazy"', "")
            dialogs.append(
                f'<dialog class="tm-dialog" id="{did}" aria-labelledby="{did}-h">'
                f'<button type="button" class="tm-dialog-close" data-close aria-label="{T("close")}">&times;</button>'
                f'<div class="tm-dialog-head">{big}<div><h3 class="tm-name" id="{did}-h">{esc(p["name"])}</h3>'
                f'<p class="tm-role">{esc(loc(p["role"], lang))}</p>{link_line}</div></div>'
                f'<p class="tm-bio">{esc(loc(p["bio"], lang))}</p></dialog>')
            pic = (f'<button type="button" class="tm-photo-btn" data-bio="{did}" aria-haspopup="dialog" '
                   f'aria-label="{esc(label)}" data-track="team_click" data-ref="bio: {esc(p["name"])}">{pic}</button>')
        return (f'<li class="tm-card">{pic}<div class="tm-body"><h3 class="tm-name">{esc(p["name"])}</h3>'
                f'<p class="tm-role">{esc(loc(p["role"], lang))}</p>' + link_line + "</div></li>")

    def member(p: dict) -> str:
        badge = f' <span class="tm-badge">{T("team_president")}</span>' if p.get("president") else ""
        org = f'<span class="tm-org">{esc(p["org"])}</span>' if p.get("org") else ""
        if p.get("photo"):
            return (f'<li class="tm-with-photo"><img class="tm-mphoto" src="{up}assets/img/team/{esc(p["photo"])}" alt="" loading="lazy">'
                    f'<span><span class="tm-mname">{esc(p["name"])}</span>{badge}{org}</span></li>')
        return f'<li><span class="tm-mname">{esc(p["name"])}</span>{badge}{org}</li>'

    def lead_line(names: list[str]) -> str:
        return (f'<p class="tm-lead"><span class="tm-k">{T("team_ig_lead")}</span> {esc(", ".join(names))}</p>'
                if names else "")

    def steering(people: list[dict]) -> str:
        return (f'<details class="tm-steer"><summary><span class="tm-k">{T("team_steering")}</span>'
                f'<span class="tm-count">{len(people)}</span></summary>'
                f'<ul class="tm-list">{"".join(member(p) for p in people)}</ul></details>' if people else "")

    def group(g: dict) -> str:
        """One innovation group card; a group with regions (Future Proof Farming) holds one sub-card per region,
        each with its own lead (shown only where it differs from the group's) and steering board."""
        if g.get("regions"):
            subs = "".join(
                f'<li class="tm-region" id="ig-{esc(r["key"])}"><h4>{esc(loc(r["name"], lang))}</h4>'
                + (lead_line(r.get("lead") or []) if r.get("lead") != g.get("lead") else "")
                + steering(r.get("steering") or []) + "</li>"
                for r in g["regions"])
            inner = lead_line(g.get("lead") or []) + f'<ul class="tm-regions">{subs}</ul>'
        else:
            inner = lead_line(g.get("lead") or []) + steering(g.get("steering") or [])
        pic = (f'<img class="tm-group-pic" src="{up}assets/img/ig/{esc(g["asset"])}.webp" alt="" loading="lazy">'
               if (ROOT / "static" / "img" / "ig" / f'{g["asset"]}.webp').exists() else "")
        return (f'<li class="tm-group{" tm-group-wide" if g.get("regions") else ""}" id="ig-{esc(g["key"])}">{pic}'
                f'<div class="tm-group-body"><div class="tm-group-head">'
                f'{icon(g["asset"], "ig-icon tm-ig")}<h3>{esc(loc(g["name"], lang))}</h3></div>{inner}</div></li>')

    board = sorted(cfg["board"], key=lambda p: (not p.get("president"), p["name"].split()[-1]))
    body = f"""
<section class="hero hero-compact"><div class="wrap">
  <p class="sfr-sub01 eyebrow">{T('tab_team')}</p>
  <h1>{T('team_title')}</h1>
  <p class="lead">{T('team_lead')}</p>
</div></section>
<div class="wrap block">
  <section aria-labelledby="h-office">
    <h2 id="h-office" class="section-head">{T('team_office')}</h2>
    <ul class="tm-grid">{"".join(person(p) for p in cfg["staff"])}</ul>
    {"".join(dialogs)}
    <p class="tm-contact">{T('team_contact')}: <a href="mailto:{CONTACT}">{CONTACT}</a> &middot; Technoparkstrasse 1, 8005 Zürich</p>
  </section>
  <section aria-labelledby="h-board">
    <h2 id="h-board" class="section-head">{T('team_board')}</h2>
    <ul class="tm-list tm-board">{"".join(member(p) for p in board)}</ul>
  </section>
  <section aria-labelledby="h-groups">
    <h2 id="h-groups" class="section-head">{T('team_groups')}</h2>
    <p class="muted">{T('team_groups_lead')}</p>
    <ul class="tm-groups">{"".join(group(g) for g in cfg["groups"])}</ul>
  </section>
</div>"""
    return shell(f"{T('tab_team')} | {ORG}", body, 2, T("team_lead"), tab="team", lang=lang, page="team/",
                 scripts=("team.js",) if dialogs else ())


def membership_page(lang: str = "en", cfg: dict | None = None, home: dict | None = None) -> str:
    """/<lang>/membership/: why join, the benefits, the full fee table, how to apply (two PDF forms and the
    monday contact form, loaded only on click), questions with the free 1:1, and seven testimonials
    (config/membership.json)."""
    cfg = json.loads(MEMBERSHIP_FILE.read_text(encoding="utf-8")) if cfg is None else cfg
    home = load_home() if home is None else home
    T = lambda k: tr(k, lang)  # noqa: E731
    up = "../../"
    intro = "".join(f"<p>{esc(x)}</p>" for x in loc(cfg["intro"], lang))
    def benefit(b: dict) -> str:
        inner = f'{comm_icon(b["icon"])}<span class="mb-btext">{esc(loc(b["text"], lang))}</span>'
        # a service on the Services page, or one of the hub's pages (members list, Pulse)
        pages = {"members": "../members/", "pulse": "../../pulse/"}
        href = (f'../services/?s={b["service"]}#svc-detail' if b.get("service") else pages.get(b.get("page", "")))
        ref = b.get("service") or b.get("page")
        if href:
            inner = (f'<a href="{esc(href)}" data-track="membership_click" data-ref="benefit: {esc(ref)}">'
                     f'{inner}<span class="mb-go" aria-hidden="true">&rarr;</span></a>')
        return f'<li class="mb-benefit{" has-link" if href else ""}">{inner}</li>'
    benefits = "".join(benefit(b) for b in cfg["benefits"])

    def fee_group(g: dict) -> str:
        rows = "".join(f'<tr><th scope="row">{esc(loc(r[0], lang))}</th>'
                       f'<td{"" if isinstance(r[1], (int, float)) else " class=mb-text"}>{chf(loc(r[1], lang))}</td></tr>'
                       for r in g["rows"])
        note = f'<p class="mb-fee-note">{esc(loc(g["note"], lang))}</p>' if g.get("note") else ""
        return (f'<div class="mb-fee"><h3>{esc(loc(g["title"], lang))}</h3>{note}'
                f'<table class="mb-table"><tbody>{rows}</tbody></table></div>')

    quotes = "".join(
        f'<li class="mb-quote"><blockquote><p>{esc(loc(q["quote"], lang))}</p></blockquote>'
        f'<p class="mb-who"><strong>{esc(q["name"])}</strong><br>{esc(loc(q["role"], lang))}</p></li>'
        for q in cfg["testimonials"])
    form = esc(cfg["contact_form"])
    forms = cfg["forms"]
    body = f"""
<section class="hero hero-compact"><div class="wrap">
  <p class="sfr-sub01 eyebrow">{T('mem_eyebrow')}</p>
  <h1>{esc(loc(cfg['title'], lang))}</h1>
</div></section>
<div class="wrap block">
  <div class="prose mb-intro">{intro}</div>

  <section aria-labelledby="h-benefits">
    <h2 id="h-benefits" class="section-head">{T('mem_benefits')}</h2>
    <p>{esc(loc(cfg['benefits_lead'], lang))}</p>
    <ul class="mb-benefits">{benefits}</ul>
  </section>

  <section aria-labelledby="h-fees">
    <h2 id="h-fees" class="section-head">{T('mem_fees')} <span class="mb-per">{T('mem_per_year')}</span></h2>
    <div class="mb-fees">{"".join(fee_group(g) for g in cfg["fees"])}</div>
    <p class="mb-fee-note">{esc(loc(cfg['fees_note'], lang))}</p>
  </section>

  <section class="mb-apply" id="apply" aria-labelledby="h-apply">
    <h2 id="h-apply" class="section-head">{T('mem_how')}</h2>
    <ol class="mb-steps">
      <li><span class="mb-step-n">1</span><div><p class="mb-step-t">{T('mem_step1')}</p>
        <p><a class="btn btn-secondary btn-sm" href="{up}assets/{esc(forms['enterprise'])}" download data-track="membership_click" data-ref="form-enterprise">{T('mem_form_enterprise')}</a>
        <span class="mb-file">{T('mem_form_note')}</span></p>
        <p><a class="btn btn-secondary btn-sm" href="{up}assets/{esc(forms['institutes'])}" download data-track="membership_click" data-ref="form-institutes">{T('mem_form_institutes')}</a>
        <span class="mb-file">{T('mem_form_note')}</span></p></div></li>
      <li><span class="mb-step-n">2</span><div><p class="mb-step-t">{T('mem_step2')}</p>
        <div class="mb-form" id="mb-form">
          <button class="btn btn-primary btn-sm" type="button" id="mb-form-load" data-url="{form}">{T('mem_show_form')}</button>
          <p class="mb-file">{T('mem_form_third')} <a href="{up}privacy/">{T('privacy')}</a> &middot;
          <a href="{form}" target="_blank" rel="noopener" data-track="membership_click" data-ref="form-tab">{T('mem_open_form')} <span aria-hidden="true">&#8599;</span></a></p>
        </div></div></li>
      <li><span class="mb-step-n">3</span><div><p class="mb-step-t">{T('mem_step3')}</p></div></li>
    </ol>
  </section>

  <section class="pl-card mb-questions" aria-labelledby="h-questions">
    <h2 id="h-questions">{T('mem_questions')}</h2>
    <p>{T('mem_questions_text')}</p>
    <p><a class="btn btn-primary btn-sm" href="../services/#book" data-track="membership_click" data-ref="book">{T('hero_book')}</a>
    <a class="btn btn-secondary btn-sm" href="mailto:{CONTACT}" data-track="membership_click" data-ref="mail">{CONTACT}</a></p>
  </section>

  <section aria-labelledby="h-voices">
    <h2 id="h-voices" class="section-head">{T('mem_voices')}</h2>
    <ul class="mb-quotes">{quotes}</ul>
  </section>
</div>"""
    return shell(f"{T('tab_membership')} | {ORG}", body, 2, loc(cfg["title"], lang), tab="membership",
                 scripts=("membership.js",), lang=lang, page="membership/")


IMPRINT = {
    "de": dict(
        contact="Kontakt", register="Handelsregistereintrag", reg_name="Eingetragener Firmenname",
        number="Nummer", office="Handelsregisteramt", vat="Mehrwertsteuernummer", mgmt="Verantwortliche Personen",
        director="CEO", president="Präsident", hosting="Hosting",
        hosting_text="Die Seiten werden über GitHub Pages (GitHub, Inc., USA) ausgeliefert, jeder Aufruf läuft zuerst über "
                     "Cloudflare (Cloudflare, Inc., USA). Anmeldung, Präsentationen "
                     "und Statistik laufen über Supabase im Rechenzentrum Zürich.",
        disclaimer="Haftungsausschluss",
        d1="Der Autor übernimmt keinerlei Gewähr hinsichtlich der inhaltlichen Richtigkeit, Genauigkeit, Aktualität, "
           "Zuverlässigkeit und Vollständigkeit der Informationen.",
        d2="Haftungsansprüche gegen den Autor wegen Schäden materieller oder immaterieller Art, welche aus dem Zugriff "
           "oder der Nutzung beziehungsweise Nichtnutzung der veröffentlichten Informationen, durch Missbrauch der "
           "Verbindung oder durch technische Störungen entstanden sind, werden ausgeschlossen.",
        d3="Der Autor behält es sich ausdrücklich vor, Teile der Seiten oder das gesamte Angebot ohne gesonderte "
           "Ankündigung zu verändern, zu ergänzen, zu löschen oder die Veröffentlichung zeitweise oder endgültig "
           "einzustellen.",
        links="Haftung für Links",
        l1="Verweise und Links auf Webseiten Dritter liegen ausserhalb unseres Verantwortungsbereichs. Es wird jegliche "
           "Verantwortung für solche Webseiten abgelehnt. Der Zugriff und die Nutzung solcher Webseiten erfolgen auf "
           "eigene Gefahr des Nutzers.",
        copyright="Urheberrechte",
        c1="Die Urheber- und alle anderen Rechte an Inhalten, Bildern, Fotos oder anderen Dateien auf der Website "
           "gehören ausschliesslich dem Verein Swiss Food Research oder den speziell genannten Rechtsinhabern. Für die "
           "Reproduktion jeglicher Elemente ist die schriftliche Zustimmung der Urheberrechtsträger im Voraus einzuholen."),
    "fr": dict(
        contact="Contact", register="Inscription au registre du commerce", reg_name="Raison sociale",
        number="Numéro", office="Office du registre du commerce", vat="Numéro de TVA", mgmt="Personnes responsables",
        director="CEO", president="Président", hosting="Hébergement",
        hosting_text="Les pages sont servies par GitHub Pages (GitHub, Inc., États-Unis) ; chaque visite passe d'abord "
                     "par Cloudflare (Cloudflare, Inc., États-Unis). La connexion, les "
                     "présentations et les statistiques passent par Supabase, dans son centre de données de Zurich.",
        disclaimer="Exclusion de responsabilité",
        d1="L'auteur n'offre aucune garantie quant à l'exactitude, la précision, l'actualité, la fiabilité et "
           "l'exhaustivité des informations.",
        d2="Toute prétention en responsabilité contre l'auteur pour des dommages matériels ou immatériels résultant de "
           "l'accès aux informations publiées, de leur utilisation ou non-utilisation, d'un usage abusif de la connexion "
           "ou de défaillances techniques est exclue.",
        d3="L'auteur se réserve expressément le droit de modifier, compléter ou supprimer tout ou partie des pages sans "
           "préavis, ou d'en suspendre la publication temporairement ou définitivement.",
        links="Responsabilité pour les liens",
        l1="Les renvois et liens vers des sites de tiers sortent de notre domaine de responsabilité. Toute responsabilité "
           "pour de tels sites est déclinée. L'accès à ces sites et leur utilisation se font aux risques de l'utilisateur.",
        copyright="Droits d'auteur",
        c1="Les droits d'auteur et tous les autres droits sur les contenus, images, photos ou autres fichiers du site "
           "appartiennent exclusivement à l'association Swiss Food Research ou aux titulaires de droits expressément "
           "mentionnés. Toute reproduction d'un élément requiert l'accord écrit préalable des titulaires des droits."),
    "en": dict(
        contact="Contact information", register="Commercial register entry", reg_name="Registered name",
        number="Number", office="Commercial register office", vat="VAT number", mgmt="Management",
        director="CEO", president="President", hosting="Hosting",
        hosting_text="The pages are served by GitHub Pages (GitHub, Inc., USA); every visit first passes through "
                     "Cloudflare (Cloudflare, Inc., USA). Sign-in, presentations and statistics "
                     "run on Supabase, in its Zurich data centre.",
        disclaimer="Disclaimer",
        d1="The author accepts no liability for the correctness, accuracy, timeliness, reliability or completeness of "
           "the information.",
        d2="Liability claims against the author for material or immaterial damage arising from access to, use or "
           "non-use of the published information, from misuse of the connection or from technical faults are excluded.",
        d3="The author expressly reserves the right to change, supplement or delete parts of the pages or the entire "
           "offering without separate notice, or to suspend publication temporarily or permanently.",
        links="Liability for links",
        l1="References and links to third-party websites lie outside our area of responsibility. Any responsibility for "
           "such websites is declined. Access to and use of such websites is at the user's own risk.",
        copyright="Copyright",
        c1="The copyright and all other rights to content, images, photos or other files on the website belong "
           "exclusively to the association Swiss Food Research or to the specifically named rights holders. The written "
           "consent of the copyright holders must be obtained in advance for the reproduction of any element."),
}


ASSOCIATION_FILE = ROOT.parent / "config" / "association.json"
DOC_ORDER = ("agenda", "minutes", "slides")   # shown per assembly (Lucas, 7 December 2026); other kinds stay off
# Own events whose title names the members' assembly; the folder date on SharePoint links them
GA_TITLE = re.compile(r"\b(general assembly|members'? assembly|generalversammlung|mitgliederversammlung|"
                      r"vereinsversammlung|assembl[ée]e g[ée]n[ée]rale|GA|GV)\b", re.I)


def load_assemblies(conn) -> dict:
    """Members' assemblies found on SharePoint (events.assembly, filled by the deck function's scan) and the
    documents of every assembly (events.member_doc): {"dates": {date, ...}, "docs": {date: [doc, ...]}}."""
    with conn.cursor() as cur:
        cur.execute("select assembly_date from events.assembly")
        dates = {r[0] for r in cur.fetchall()}
        cur.execute("""select assembly_date, key, kind, public from events.member_doc
                       where assembly_date is not null and kind = any(%s)""", (list(DOC_ORDER),))
        docs: dict[date, list[dict]] = {}
        for d, key, kind, public in cur.fetchall():
            docs.setdefault(d, []).append(dict(key=key, kind=kind, public=public))
    for lst in docs.values():
        lst.sort(key=lambda x: (DOC_ORDER.index(x["kind"]), x["key"]))
    return {"dates": dates | set(docs), "docs": docs}


def assembly_events(events: list[dict], dates) -> dict:
    """{date: event} for own events titled as a members' assembly on a date that has an assembly."""
    out: dict[date, dict] = {}
    for e in events:
        if e["kind"] == "sfr" and e["date"] in dates and GA_TITLE.search(e["title"] or ""):
            out.setdefault(e["date"], e)
    return out
ARROW = ' <span aria-hidden="true">&darr;</span>'
LOCK = ('<svg class="as-lock" viewBox="0 0 16 16" aria-hidden="true"><path d="M4.5 7V5a3.5 3.5 0 0 1 7 0v2" fill="none" '
        'stroke="currentColor" stroke-width="1.5"/><rect x="3" y="7" width="10" height="7" rx="1.5" fill="currentColor"/></svg>')


def fmt_long(d: date, lang: str) -> str:
    """7 September 2026 / 7. September 2026 / 7 septembre 2026."""
    months = {"de": ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
                     "November", "Dezember"],
              "fr": ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
                     "novembre", "décembre"],
              "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                     "November", "December"]}[lang]
    return f"{d.day}. {months[d.month - 1]} {d.year}" if lang == "de" else f"{d.day} {months[d.month - 1]} {d.year}"


def association_page(lang: str = "en", cfg: dict | None = None, members: int = 0,
                     found: dict | None = None, linked: dict | None = None) -> str:
    """/<lang>/association/: the association (values, purpose, bodies, funding), the charter (One Planetary
    Health), how the members' assembly works with every past assembly, and the documents (config/association.json).
    Minutes and financial papers of the assemblies open for members only (deck function, events.member_doc).
    The media library is an empty box here: association.js lists its files when the page loads, the logos for
    everyone and the master slides and templates only for signed-in staff and board members."""
    cfg = json.loads(ASSOCIATION_FILE.read_text(encoding="utf-8")) if cfg is None else cfg
    T = lambda k: tr(k, lang)  # noqa: E731
    L = lambda v: esc(loc(v, lang))  # noqa: E731
    up = "../../"
    files = f"{up}assets/files/association/"

    def doc_link(key: str, label: str, public: bool = False) -> str:
        return (f'<button type="button" class="as-doc{"" if public else " is-locked"}" data-doc="{esc(key)}"'
                f'{" data-public" if public else ""} title="{"" if public else esc(T("as_members_only"))}">'
                f'{"" if public else LOCK}<span class="label">{esc(label)}</span>{ARROW if public else ""}</button>')

    def file_link(name: str, label: str) -> str:
        return f'<a class="as-file" href="{files}{esc(name)}" target="_blank" rel="noopener">{esc(label)} <span aria-hidden="true">&darr;</span></a>'

    values = "".join(f'<li class="as-value">{comm_icon(v["icon"])}<strong>{L(v["name"])}</strong><span>{L(v["text"])}</span></li>'
                     for v in cfg["values"])
    purpose = "".join(f"<li>{L(x)}</li>" for x in cfg["purpose"])

    def organ(o: dict) -> str:
        name = L(o["name"])
        if o.get("team"):
            name = f'<a href="../team/#{o["team"]}">{name} <span aria-hidden="true">&rarr;</span></a>'
        elif o.get("anchor"):
            name = f'<a href="#{o["anchor"]}">{name} <span aria-hidden="true">&darr;</span></a>'
        return f'<li class="as-organ"><h4>{name}</h4><p>{L(o["text"])}</p></li>'

    ch = cfg["charter"]
    principles = "".join(f"<li><strong>{L(x['key'])}</strong> {L(x['text'])}</li>" for x in ch["principles"])
    fields = "".join(f"<li><strong>{L(x['key'])}</strong> {L(x['text'])}</li>" for x in ch["fields"])
    charter_pdfs = " ".join(file_link(ch["files"][x], x.upper()) for x in ("de", "fr", "en"))
    commitments = "".join(f'<li><a href="{esc(c["url"])}" target="_blank" rel="noopener">{L(c["name"])} &#8599;</a></li>'
                          for c in ch["commitments"])

    asm = cfg["assembly"]
    steps = "".join(f'<li class="as-step"><span class="as-step-n">{i}</span><div><h4>{L(x["name"])}</h4><p>{L(x["text"])}</p></div></li>'
                    for i, x in enumerate(asm["steps"], 1))
    decides = "".join(f"<li>{esc(x)}</li>" for x in loc(asm["decides"], lang))

    found = found or {"dates": set(), "docs": {}}
    linked = linked or {}

    def assembly(a: dict) -> str:
        d = date.fromisoformat(a["date"])
        rows = found["docs"].get(d, [])
        docs = [file_link(a["agenda"], T("as_agenda"))] if a.get("agenda") else []
        docs += [doc_link(x["key"], T("as_agenda" if x["kind"] == "agenda" else "doc_" + x["kind"]), public=x["public"])
                 for x in rows if x["kind"] in DOC_ORDER and not (x["kind"] == "agenda" and a.get("agenda"))]
        ev = linked.get(d)
        if ev and ev.get("slug"):
            docs.append(f'<a class="as-file" href="{up}events/{esc(ev["slug"])}/">{T("as_event")} <span aria-hidden="true">&rarr;</span></a>')
        place = a.get("place") or (ev or {}).get("location") or ""
        return (f'<p class="as-ga-when">{esc(fmt_long(d, lang))}{" &middot; " + L(place) if place else ""}</p>'
                f'<p class="as-ga-docs">{"".join(docs)}</p>')

    listed = {a["date"] for a in cfg["assemblies"]}
    extra = [{"date": d.isoformat()} for d in found["dates"] if d.isoformat() not in listed and d <= date.today()]
    # one entry per assembly; the years in "group_years" (2013: five meetings) as one entry with every date
    grouped = set(cfg.get("group_years", []))
    entries: list[tuple[int, list[dict]]] = []
    for a in sorted(cfg["assemblies"] + extra, key=lambda a: a["date"], reverse=True):
        y = int(a["date"][:4])
        if y in grouped and entries and entries[-1][0] == y:
            entries[-1][1].append(a)
        else:
            entries.append((y, [a]))
    # Anything older than three years folds into a drop-down to save space (Lucas, 7 December 2026)
    today = date.today()
    cutoff = today.replace(year=today.year - 3, day=28 if (today.month, today.day) == (2, 29) else today.day)

    def older(rows: list[str], years: list[int], tag: str, cls: str) -> str:
        if not rows:
            return ""
        label = T("as_older").replace("{a}", str(min(years))).replace("{b}", str(max(years)))
        return (f'<details class="as-older"><summary>{esc(label)}</summary>'
                f'<{tag} class="{cls}">{"".join(rows)}</{tag}></details>')

    def ga_row(y: int, items: list[dict]) -> str:
        return (f'<li class="as-ga"><div class="as-ga-year">{y}</div><div class="as-ga-body'
                f'{" as-ga-group" if len(items) > 1 else ""}">{"".join(assembly(a) for a in items)}</div></li>')
    recent = [(y, it) for y, it in entries if max(a["date"] for a in it) >= cutoff.isoformat()]
    old = [(y, it) for y, it in entries if max(a["date"] for a in it) < cutoff.isoformat()]
    past = (f'<ol class="as-gas">{"".join(ga_row(y, it) for y, it in recent)}</ol>'
            + older([ga_row(y, it) for y, it in old], [y for y, _ in old], "ol", "as-gas"))
    docs = cfg["documents"]
    media = cfg["media"]   # files listed after sign-in (staff and board only), never in the built page

    def report_row(r: dict) -> str:
        return (f'<li><span class="as-report-year">{r["year"]}</span> ' + " ".join(
            file_link(i["file"], i["lang"]) if i.get("file") else doc_link(i["doc"], i["lang"], public=True)
            for i in r["items"]) + "</li>")
    new_r = [r for r in docs["annual_reports"] if r["year"] >= today.year - 3]
    old_r = [r for r in docs["annual_reports"] if r["year"] < today.year - 3]
    reports = (f'<ul class="as-reports">{"".join(report_row(r) for r in new_r)}</ul>'
               + older([report_row(r) for r in old_r], [r["year"] for r in old_r], "ul", "as-reports"))
    jump = "".join(f'<a href="#{k}">{T(label)}</a>' for k, label in
                   (("association", "as_association"), ("charter", "as_charter"), ("assembly", "as_assembly"), ("documents", "as_documents"),
                    ("media", "as_media")))
    count = f"{members:,}".replace(",", "\u2019") if members else ""
    lead = loc(cfg["lead"], lang).replace("{n} ", f"{count} " if count else "")
    lead = lead[:1].upper() + lead[1:]
    body = f"""
<section class="hero hero-compact"><div class="wrap">
  <p class="sfr-sub01 eyebrow">{T('tab_association')}</p>
  <h1>{L(cfg['title'])}</h1>
  <p class="lead">{esc(lead)}</p>
</div></section>
<div class="wrap block as">
  <nav class="as-jump" aria-label="{T('as_jump')}">{jump}</nav>

  <section id="association" class="as-section" aria-labelledby="h-association">
    <h2 id="h-association" class="section-head">{T('as_association')}</h2>
    <h3 class="as-h3">{T('as_values')}</h3>
    <ul class="as-values">{values}</ul>
    <div class="as-two">
      <div><h3 class="as-h3">{T('as_purpose')}</h3><p>{L(cfg['purpose_intro'])}</p><ul class="as-list">{purpose}</ul></div>
      <div><h3 class="as-h3">{T('as_funding')}</h3><p>{L(cfg['funding'])}</p></div>
    </div>
    <h3 class="as-h3">{T('as_organs')}</h3>
    <ul class="as-organs">{"".join(organ(o) for o in cfg["organs"])}</ul>
  </section>

  <section id="charter" class="as-section as-charter" aria-labelledby="h-charter">
    <h2 id="h-charter" class="section-head">{T('as_charter_title')}</h2>
    <div class="as-charter-lead">{comm_icon("world", "comm-icon as-world")}<div>
      <p class="as-kicker">{T('as_principle')}</p><p class="as-principle">{L(ch['principle'])}</p>
      <p class="muted">{L(ch['background'])}</p></div></div>
    <div class="as-two">
      <div><h3 class="as-h3">{T('as_principles')}</h3><ul class="as-list as-keyed">{principles}</ul></div>
      <div><h3 class="as-h3">{T('as_fields')}</h3><p>{L(ch['fields_intro'])}</p><ul class="as-list as-keyed">{fields}</ul></div>
    </div>
    <p class="as-closing">{L(ch['closing'])}</p>
    <p class="as-files">{T('as_charter_pdf')}: {charter_pdfs}</p>
    <h3 class="as-h3">{T('as_commitments')}</h3>
    <ul class="as-list as-links">{commitments}</ul>
  </section>

  <section id="assembly" class="as-section" aria-labelledby="h-assembly">
    <h2 id="h-assembly" class="section-head">{T('as_assembly')}</h2>
    <p>{L(asm['intro'])}</p>
    <ol class="as-steps">{steps}</ol>
    <div class="as-decides"><p><strong>{L(asm['decides_intro'])}</strong></p><ul class="as-list as-cols">{decides}</ul></div>
    <h3 class="as-h3">{T('as_past')}</h3>
    <p class="muted as-lock-note">{LOCK} {T('as_members_only')}</p>
    {past}
  </section>

  <section id="documents" class="as-section" aria-labelledby="h-documents">
    <h2 id="h-documents" class="section-head">{T('as_documents')}</h2>
    <div class="as-docs">
      <div><h3 class="as-h3">{T('as_statutes')}</h3><ul class="as-list as-links">{"".join(f"<li>{file_link(x['file'], loc(x['label'], lang))}</li>" for x in docs['statutes'])}</ul>
        <p class="muted">{L(docs['statutes_note'])}</p></div>
      <div><h3 class="as-h3">{T('as_regulations')}</h3><ul class="as-list as-links">{"".join(f"<li>{file_link(x['file'], loc(x['label'], lang))}</li>" for x in docs['regulations'])}</ul>
        <p class="muted">{L(docs['regulations_note'])}</p></div>
      <div><h3 class="as-h3">{T('as_reports')}</h3>{reports}</div>
    </div>
    <p class="muted as-note">{T('as_translation')}</p>
  </section>

  <section id="media" class="as-section" aria-labelledby="h-media">
    <h2 id="h-media" class="section-head">{T('as_media')}</h2>
    <p class="muted as-lock-note" data-media-lock>{LOCK} {L(media['access'])}</p>
    <div class="as-media" data-media aria-live="polite">
      <button type="button" class="btn btn-secondary btn-sm" data-media-signin>{T('sign_in')}</button>
    </div>
  </section>
</div>"""
    return shell(f"{T('tab_association')} | {ORG}", body, 2, loc(cfg["title"], lang), tab="association", lang=lang,
                 page="association/", scripts=("association.js",))


# Sector labels of monday Mitglieder (English there) for the members page filter; unknown labels show as they are
SECTOR = {
    "Food & Beverage Production": {"de": "Lebensmittel- und Getränkeproduktion", "fr": "Production d'aliments et de boissons"},
    "Primary Production": {"de": "Primärproduktion", "fr": "Production primaire"},
    "Research & Education": {"de": "Forschung und Bildung", "fr": "Recherche et formation"},
    "Ingredients & Raw Materials": {"de": "Zutaten und Rohstoffe", "fr": "Ingrédients et matières premières"},
    "Digital & Data": {"de": "Digital und Daten", "fr": "Numérique et données"},
    "Services & Consulting": {"de": "Dienstleistungen und Beratung", "fr": "Services et conseil"},
    "Networks & Public Sector": {"de": "Netzwerke und öffentlicher Sektor", "fr": "Réseaux et secteur public"},
    "Technology & Equipment": {"de": "Technologie und Ausrüstung", "fr": "Technologies et équipements"},
    "Trade, Logistics & Distribution": {"de": "Handel, Logistik und Vertrieb", "fr": "Commerce, logistique et distribution"},
    "Packaging & Materials": {"de": "Verpackung und Materialien", "fr": "Emballages et matériaux"},
}


def members_page(lang: str = "en", tiles: list[dict] | None = None, count: int = 0) -> str:
    """/<lang>/members/: every member organisation with its logo, searchable and filtered by innovation
    group and sector, as on the former logo wall (data: events.member_item, see web/members.py)."""
    T = lambda k: tr(k, lang)  # noqa: E731
    up = "../../"
    tiles = tiles or []
    groups = {g["key"]: loc(g["name"], lang) for g in json.loads(TEAM_FILE.read_text(encoding="utf-8"))["groups"]}
    igs = sorted({k for t in tiles for k in t["ig"] if k in groups}, key=lambda k: groups[k].casefold())
    sectors = sorted({x for t in tiles for x in t["s"]}, key=lambda x: SECTOR.get(x, {}).get(lang, x).casefold())

    def chips(name, label, values):
        return (f'<div class="mbl-filter" role="group" aria-label="{esc(label)}"><span class="mbl-label">{esc(label)}</span>'
                f'<div class="chips"><button type="button" class="chip is-on" data-{name}="" aria-pressed="true">{T("mbl_all")}</button>'
                + "".join(f'<button type="button" class="chip" data-{name}="{esc(v)}" aria-pressed="false">{esc(text)}</button>'
                          for v, text in values) + "</div></div>")

    def tile(t):
        name = esc(t["n"])
        inner = (f'<img src="{up}assets/members/list/{esc(t["f"])}" alt="{name}" loading="lazy">' if t["f"]
                 else f'<span class="mbl-name">{name}</span>')
        attrs = (f' data-name="{esc(t["n"].casefold())}" data-ig="{esc(" ".join(t["ig"]))}" '
                 f'data-s="{esc("|".join(t["s"]))}"')
        cls = "mbl-tile" + (" is-dark" if t.get("d") else "")
        if t.get("u"):
            inner = (f'<a href="{esc(t["u"])}" target="_blank" rel="noopener" title="{name}" data-track="member_click" '
                     f'data-ref="{name}">{inner}</a>')
        else:
            inner = f'<div title="{name}">{inner}</div>'
        return f'<li class="{cls}"{attrs}>{inner}</li>'

    count_text = T("mbl_count").replace("{n}", f"{count:,}".replace(",", "’"))
    body = f"""
<section class="hero hero-compact"><div class="wrap">
  <p class="sfr-sub01 eyebrow">{T('tab_members')}</p>
  <h1>{count_text}</h1>
  <p class="lead">{T('mbl_lead')}</p>
</div></section>
<div class="wrap block mbl" data-total="{count}">
  <div class="mbl-tools">
    <input type="search" id="mbl-q" placeholder="{T('mbl_search')}" aria-label="{T('mbl_search')}" autocomplete="off">
    <a class="btn btn-secondary" href="../membership/">{T('mbl_join')}</a>
  </div>
  {chips("ig", T("mbl_ig"), [(k, groups[k]) for k in igs])}
  {chips("s", T("mbl_sector"), [(x, SECTOR.get(x, {}).get(lang, x)) for x in sectors])}
  <p class="mbl-status muted" id="mbl-status" aria-live="polite"></p>
  <ul class="mbl-grid">{"".join(tile(t) for t in tiles)}</ul>
  <p class="mbl-empty muted" hidden>{T('mbl_none')}</p>
</div>"""
    return shell(f"{T('tab_members')} | {ORG}", body, 2, T("mbl_lead"), tab="members", lang=lang, page="members/",
                 scripts=("members.js",))


def imprint_page(lang: str = "en") -> str:
    """/<lang>/imprint/: the Impressum of Swiss Food Research (German original as supplied 25.11.2026, with
    French and English translations), plus where the site is hosted."""
    x = IMPRINT[lang]
    body = f"""
<section class="hero hero-compact"><div class="wrap">
  <p class="sfr-sub01 eyebrow">{ORG}</p>
  <h1>{tr('imp_title', lang)}</h1>
</div></section>
<div class="wrap block"><div class="prose">
<h2>{x['contact']}</h2>
<p>{ORG}<br>Technoparkstrasse 1<br>CH-8005 Zürich<br>{"Mobil" if lang == "de" else "Mobile"}: +41 79 766 87 59<br>
<a href="mailto:{CONTACT}">{CONTACT}</a></p>

<h2>{x['register']}</h2>
<p>{x['reg_name']}: {ORG}<br>{x['number']}: CHE-371.512.462<br>{x['office']}: Zürich</p>

<h2>{x['vat']}</h2>
<p>CHE-371.512.462 MWST</p>

<h2>{x['mgmt']}</h2>
<p>{'Dr. Lucas Grob' if lang != 'en' else 'Dr Lucas Grob'}, {x['director']}<br>Wolfram Brück, {x['president']}</p>

<h2>{x['hosting']}</h2>
<p>{x['hosting_text']}</p>

<h2>{x['disclaimer']}</h2>
<p>{x['d1']}</p>
<p>{x['d2']}</p>
<p>{x['d3']}</p>

<h2>{x['links']}</h2>
<p>{x['l1']}</p>

<h2>{x['copyright']}</h2>
<p>{x['c1']}</p>
</div></div>"""
    return shell(f"{tr('imp_title', lang)} | {ORG}", body, 2, f"{tr('imp_title', lang)}, {ORG}.", tab="imprint",
                 lang=lang, page="imprint/")


NEWSLETTER_FILE = ROOT.parent / "config" / "newsletter.json"


def newsletter_page(lang: str = "en", cfg: dict | None = None) -> str:
    """/<lang>/newsletter/: the newsletter sign-up form (config/newsletter.json). It posts to the n8n workflow
    'Newsletter: hub sign-up to Mailchimp (double opt-in)', which sets new contacts to pending in Mailchimp, so
    Mailchimp sends the confirmation email; confirmed sign-ups reach monday People through a second workflow.
    Every field but the Innovation Groups is required; a hidden field and the time taken keep bots out."""
    cfg = cfg or json.loads(NEWSLETTER_FILE.read_text(encoding="utf-8"))
    L = lambda k: loc(cfg["labels"][k], lang)  # noqa: E731
    fr = (lambda t: fr_typography(t)) if lang == "fr" else (lambda t: t)  # noqa: E731
    groups = [g for g in json.loads(TEAM_FILE.read_text(encoding="utf-8"))["groups"]
              if g["name"]["en"] in cfg["mailchimp_groups"]]
    groups.sort(key=lambda g: loc(g["name"], lang).lower())

    def options(d: dict, chosen: str = "", placeholder: bool = True) -> str:
        first = f'<option value="">{esc(L("choose"))}</option>' if placeholder else ""
        return first + "".join(f'<option value="{k}"{" selected" if k == chosen else ""}>{esc(loc(v, lang))}</option>'
                               for k, v in d.items())

    def field(name: str, control: str, wide: bool = False, extra: str = "") -> str:
        return (f'<div class="nl-field{" nl-wide" if wide else ""}"{extra}><label for="nl-{name}">{esc(L(name))}</label>'
                f'{control}</div>')

    def text_input(name: str, kind: str = "text", auto: str = "") -> str:
        return (f'<input id="nl-{name}" name="{name}" type="{kind}" required maxlength="100"'
                + (f' autocomplete="{auto}"' if auto else "") + ">")

    langs = {"de": {"de": "Deutsch", "fr": "Deutsch", "en": "Deutsch"},
             "fr": {"de": "Français", "fr": "Français", "en": "Français"},
             "en": {"de": "English", "fr": "English", "en": "English"}}
    cantons = ("AG AI AR BE BL BS FR GE GL GR JU LU NE NW OW SG SH SO SZ TG TI UR VD VS ZG ZH").split()
    privacy = f'<a href="../../privacy/">{esc(L("privacy_link"))}</a>'
    ig_boxes = "".join(f'<label class="nl-check"><input type="checkbox" name="igs" value="{esc(g["name"]["en"])}">'
                       f'<span>{esc(loc(g["name"], lang))}</span></label>' for g in groups)
    msgs = {k: fr(loc(v, lang)).replace("{contact}", CONTACT) for k, v in cfg["messages"].items()}
    msgs["sending"] = L("sending")
    body = f"""
<section class="hero hero-compact"><div class="wrap">
  <p class="sfr-sub01 eyebrow">{ORG}</p>
  <h1>{esc(loc(cfg['title'], lang))}</h1>
  <p class="lead">{esc(loc(cfg['lead'], lang))}</p>
</div></section>
<div class="wrap block">
  <form id="nl-form" class="pl-card nl-form" data-endpoint="{esc(cfg['endpoint'])}">
    <div class="nl-grid">
      {field("salutation", f'<select id="nl-salutation" name="salutation" required>{options(cfg["salutations"])}</select>')}
      <div class="nl-field nl-spacer" aria-hidden="true"></div>
      {field("first_name", text_input("first_name", auto="given-name"))}
      {field("last_name", text_input("last_name", auto="family-name"))}
      {field("email", text_input("email", "email", "email"))}
      {field("company", text_input("company", auto="organization"))}
      {field("function", f'<select id="nl-function" name="function" required>{options(cfg["functions"])}</select>')}
      {field("language", f'<select id="nl-language" name="language" required>{options({k: v for k, v in langs.items()}, lang, False)}</select>')}
      {field("country", f'<select id="nl-country" name="country" required>{options(cfg["countries"], "CH", False)}</select>')}
      {field("canton", f'<select id="nl-canton" name="canton" required>{options({c: {"de": c, "fr": c, "en": c} for c in cantons})}</select>', extra=' id="nl-canton-field"')}
    </div>
    <fieldset class="nl-igs">
      <legend>{esc(L("igs"))}</legend>
      <p class="muted">{esc(L("igs_help"))}</p>
      <div class="nl-checks">{ig_boxes}</div>
    </fieldset>
    <div class="nl-hp" aria-hidden="true"><label for="nl-website">Website</label><input id="nl-website" name="website" type="text" tabindex="-1" autocomplete="off"></div>
    <p class="muted nl-small">{esc(L("required"))} {esc(L("consent")).replace("{privacy}", privacy)}</p>
    <button class="btn btn-primary" type="submit">{tr("subscribe", lang)}</button>
    <p class="form-message" id="nl-message" role="status" aria-live="polite"></p>
  </form>
  <div class="pl-card nl-done" id="nl-done" hidden tabindex="-1">
    <h2 id="nl-done-title"></h2>
    <p id="nl-done-text"></p>
  </div>
  <script type="application/json" id="nl-text">{json.dumps(msgs, ensure_ascii=False)}</script>
</div>"""
    return shell(f"{loc(cfg['title'], lang)} | {ORG}", body, 2, loc(cfg["lead"], lang), tab="newsletter",
                 scripts=("newsletter.js",), lang=lang, page="newsletter/")


# --------------------------------------------------------------------------- build

def public_json(events: list[dict]) -> list[dict]:
    return [dict(id=e["id"], slug=e["slug"], kind=e["kind"], title=e["title"],
                 date=e["date"].isoformat() if e["date"] else None, year=e["year"],
                 location=e["location"], url=e["url"] if e["kind"] == "external" else None,
                 innovation_groups=ig_labels(e), sessions=len(e["sessions"]),
                 presentations=sum(1 for d in e["decks"] if not d["programme"]))
            for e in events]


# --------------------------------------------------------------------------- search engines and AI assistants

def service_ids() -> list[str]:
    from web.services import load as load_services
    return list(load_services(lang="en")["structure"]["services"])


# AI assistants that search the web on a user's behalf; named so that the intent is plain. Every other
# crawler, AI training crawlers included, is allowed too (decision of 12 December 2026).
AI_SEARCH_BOTS = ("OAI-SearchBot", "ChatGPT-User", "Claude-SearchBot", "Claude-User", "PerplexityBot",
                  "Perplexity-User")


def robots_txt() -> str:
    named = "".join(f"User-agent: {bot}\n" for bot in AI_SEARCH_BOTS)
    return (f"# {ORG}: public pages may be read, indexed and cited by search engines and AI assistants.\n"
            f"{named}Allow: /\n\nUser-agent: *\nAllow: /\n\n"
            f"Sitemap: {SITE_ORIGIN}{SITE_BASE}sitemap.xml\n")


def sitemap_xml(out: Path) -> str:
    """Every built page that search engines may index: forwarding pages, noindex pages and the 404 are
    left out. Pages in three languages list each other as alternates. No dates, so the file (and the
    site's hash) only changes when pages come or go."""
    paths = []
    for f in sorted(out.rglob("index.html")):
        rel = f.parent.relative_to(out).as_posix()
        rel = "" if rel == "." else rel + "/"
        if rel.startswith(("assets/", "knowledge/")) or '<meta name="robots" content="noindex' in f.read_text():
            continue
        paths.append(rel)
    have = set(paths)
    rows = []
    for rel in paths:
        alts = ""
        lang, _, rest = rel.partition("/")
        if lang in LANGS and all(f"{x}/{rest}" in have for x in LANGS):
            alts = "".join(f'<xhtml:link rel="alternate" hreflang="{x}" href="{SITE_ORIGIN}{SITE_BASE}{x}/{rest}"/>'
                           for x in LANGS)
            alts += f'<xhtml:link rel="alternate" hreflang="x-default" href="{SITE_ORIGIN}{SITE_BASE}{rest}"/>'
        rows.append(f"<url><loc>{esc(SITE_ORIGIN + SITE_BASE + rel)}</loc>{alts}</url>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
            'xmlns:xhtml="http://www.w3.org/1999/xhtml">\n' + "\n".join(rows) + "\n</urlset>\n")


def llms_txt() -> str:
    """A short plain-text guide to the site for AI assistants (llmstxt.org), built from the service texts."""
    from web.services import load as load_services
    d = load_services(lang="en")
    t, st = d["text"], d["structure"]
    base = f"{SITE_ORIGIN}{SITE_BASE}"
    lines = [f"# {ORG}", "", f"> {members_claim(t.get('about', {}).get('summary', ''))}", "",
             "Pages exist in German (/de/), French (/fr/) and English (/en/); events are in English.", ""]
    for col in st["overview"]:
        lines.append(f"## Services: {t['pillars'][col['pillar']]}")
        lines.append("")
        lines += [f"- [{t['services'][k]['title']}]({base}en/services/{k}/): {t['services'][k]['line']}"
                  for k in col["services"]]
        lines.append("")
    lines += ["## More", "",
              f"- [Free 1:1 session]({base}en/services/#book): a free first conversation about an idea or project",
              f"- [Events]({base}events/): Innovation Group meetings and network events",
              f"- [Membership]({base}en/membership/): benefits, fees and how to join",
              f"- [Members]({base}en/members/): the member organisations",
              f"- [Team]({base}en/team/): the office, the board and the Innovation Groups",
              f"- [Contact](mailto:{CONTACT})", ""]
    return "\n".join(lines)


# --------------------------------------------------------------------------- funding schemes (paid access)

FUNDING_LIST_FILE = ROOT.parent / "config" / "funding_list.json"


def funding_list_published() -> bool:
    return json.loads(FUNDING_LIST_FILE.read_text(encoding="utf-8"))["published"] is True


def funding_dialog() -> str:
    """Pop-up in Radicle's Funding Finder that sells the funding schemes to someone signed in who is not a member,
    and to start-up members with an annual fee of up to CHF 150. Price, length and number of programmes come from functions/v1/funding-list, so it never shows a price other than
    the one charged."""
    return f"""
<dialog id="fl" class="dialog fl-dialog" aria-labelledby="fl-title">
  <form method="dialog" class="dialog-close"><button aria-label="Close">&times;</button></form>
  <h2 id="fl-title" class="h4">Unlock the funding schemes</h2>
  <form id="fl-form" class="nl-form">
    <p><span id="fl-count"></span> grants, loans and prizes open to Swiss food and farming projects, with amounts, deadlines
    and links, each checked against its source. <span class="fl-price"><span id="fl-price"></span> for
    <span id="fl-months"></span></span>, paid once.</p>
    <p class="muted">Members of {ORG} read the schemes at no extra cost, except start-ups with an annual fee of up to CHF 150. <a href="../en/membership/">Compare membership</a>.</p>
    <div class="nl-grid">
      <div class="nl-field"><label for="fl-name">Your name</label><input id="fl-name" name="name" type="text" required minlength="2" maxlength="100" autocomplete="name"></div>
      <div class="nl-field"><label for="fl-company">Company</label><input id="fl-company" name="company" type="text" required minlength="2" maxlength="100" autocomplete="organization"></div>
    </div>
    <p class="muted nl-small">Access is for <strong id="fl-email"></strong>, the address you signed in with.</p>
    <details class="fl-terms"><summary>Terms</summary><ul>
      <li>The seller is {ORG}, Technoparkstrasse 1, 8005 Zürich, CHE-371.512.462 MWST.</li>
      <li>The price is <span id="fl-terms-price"></span>, paid once with TWINT. Access opens as soon as TWINT confirms the payment, lasts <span id="fl-terms-months"></span> and does not renew itself.</li>
      <li>Access is for you and your company. Please do not publish the schemes or pass them on.</li>
      <li>Funders change their rules. We check the schemes with care but cannot guarantee that they are complete or correct. The funder's own page decides.</li>
      <li>Once access is open the payment is not refundable, unless the schemes were not available to you.</li>
      <li>Swiss law applies. The place of jurisdiction is Zürich.</li>
    </ul></details>
    <p><label class="nl-check"><input type="checkbox" name="terms" required><span>I accept the terms and have read the <a href="../privacy/#funding-list" target="_blank">privacy notice</a>.</span></label></p>
    <button class="btn btn-primary btn-block" id="fl-pay" type="submit">Pay with TWINT</button>
    <p class="form-message" id="fl-message" role="status"></p>
  </form>
  <div class="fl-scan" id="fl-scan" hidden>
    <p>Scan the code with your TWINT app and approve the payment. The funding schemes open by themselves.</p>
    <img id="fl-qr" alt="QR code for the TWINT app" width="240" height="240">
    <p class="muted">Or enter this number in the app: <br><span class="fl-code" id="fl-code"></span></p>
  </div>
  <p id="fl-wait" role="status" hidden></p>
</dialog>"""


FUNDING_ORDERS = """
  <section id="fl-staff" class="fl-staff" hidden>
    <h2 class="h4">Orders of the funding schemes</h2>
    <p class="muted">Paid orders open by themselves. Open one by hand only if a payment arrived but the access did not.
    To refund, pay the money back in the TWINT Business Portal, then close the access here. <span id="fl-certificate"></span></p>
    <p class="form-message" id="fl-staff-message" role="status"></p>
    <div class="fl-scroll"><table><thead><tr><th>Order</th><th>Date</th><th>Price</th><th>Buyer</th><th>Access</th></tr></thead>
    <tbody id="fl-orders"></tbody></table></div>
    <p id="fl-noorders" hidden>No orders yet.</p>
  </section>"""


# --------------------------------------------------------------------------- Content-Security-Policy
# GitHub Pages cannot send headers, so every page carries the policy as a meta tag (security review of
# 21 December 2026). Scripts run only from this site, from the inline blocks the build itself writes (allowed
# by their SHA-256 hash) and from the ti.to and Eventbrite sign-up widgets; no inline event handlers and no
# javascript: links. frame-ancestors cannot be set in a meta tag: the connect pages guard against framing in
# connect.js instead.
CSP_WIDGETS = ("https://js.tito.io https://*.tito.io https://ti.to https://www.eventbrite.com "
               "https://*.eventbrite.com https://*.evbstatic.com https://*.evbuc.com")
_INLINE_SCRIPT = re.compile(r"<script(?![^>]*\bsrc=)([^>]*)>(.*?)</script>", re.S | re.I)


def csp_policy(html_text: str) -> str:
    hashes = []
    for attrs, body in _INLINE_SCRIPT.findall(html_text):
        if re.search(r"type=\"application/(ld\+)?json\"", attrs):
            continue          # data blocks never run
        digest = base64.b64encode(hashlib.sha256(body.encode("utf-8")).digest()).decode()
        hashes.append(f"'sha256-{digest}'")
    supa = SUPABASE_URL.replace("https://", "wss://")
    return "; ".join([
        "default-src 'self'",
        f"script-src 'self' {' '.join(dict.fromkeys(hashes))} {CSP_WIDGETS}".replace("  ", " "),
        "style-src 'self' 'unsafe-inline' https:",
        "img-src 'self' data: blob: https:",
        "font-src 'self' data: https:",
        f"connect-src 'self' https: {supa}",
        "frame-src https:",
        "form-action 'self' https:",
        "worker-src 'self' blob:",
        "object-src 'none'",
        "base-uri 'self'",
    ])


def with_csp(html_text: str) -> str:
    """The page with its Content-Security-Policy meta tag right after <meta charset>, before any script."""
    tag = '<meta charset="utf-8">'
    if tag not in html_text or 'http-equiv="Content-Security-Policy"' in html_text:
        return html_text
    meta = f'<meta http-equiv="Content-Security-Policy" content="{csp_policy(html_text)}">'
    return html_text.replace(tag, tag + "\n" + meta, 1)


def add_csp(out: Path) -> None:
    for f in out.rglob("*.html"):
        if f.relative_to(out).parts[0] == "assets":
            continue
        f.write_text(with_csp(f.read_text()))


def build(out: Path, events: list[dict], today: date, attending: dict | None = None,
          logos: dict[str, bytes] | None = None, wall: dict | None = None,
          members: tuple[list[dict], dict[str, bytes], int] | None = None,
          assemblies: dict | None = None) -> str:
    attending = attending or {}
    assemblies = assemblies or {"dates": set(), "docs": {}}
    linked = assembly_events(events, assemblies["dates"])
    for d, e in linked.items():
        e["assembly_docs"] = assemblies["docs"].get(d, [])
    m_tiles, m_files, m_count = members or ([], {}, 0)
    global LIVE_MEMBERS
    LIVE_MEMBERS = m_count
    if out.exists():
        shutil.rmtree(out)
    (out / "assets").mkdir(parents=True)
    shutil.copytree(ROOT / "static", out / "assets", dirs_exist_ok=True)
    # German, French and English pages; the language-neutral addresses forward to one of them
    for lang in LANGS:
        pages = {"": home_page(events, today, lang=lang), "services/": services_page(lang=lang),
                 "team/": team_page(lang), "membership/": membership_page(lang), "imprint/": imprint_page(lang),
                 "members/": members_page(lang, m_tiles, m_count), "newsletter/": newsletter_page(lang), "association/": association_page(lang, members=m_count, found=assemblies, linked=linked)}
        for k in service_ids():
            pages[f"services/{k}/"] = service_page(k, lang=lang)
        for path, html_text in pages.items():
            (out / lang / path).mkdir(parents=True, exist_ok=True)
            (out / lang / path / "index.html").write_text(html_text)
    for path in MULTI_PAGES + tuple(f"services/{k}/" for k in service_ids()):
        (out / path).mkdir(parents=True, exist_ok=True)
        (out / path / "index.html").write_text(forward_page(path, ORG))
    (out / "events").mkdir()
    (out / "events" / "index.html").write_text(index_page(events, today))
    for e in events:
        if e["kind"] != "external" and e["slug"]:
            p = out / "events" / e["slug"]
            p.mkdir(parents=True, exist_ok=True)
            (p / "index.html").write_text(event_page(e, today, attending.get(str(e["id"])), wall))
    if m_files:
        (out / "assets" / "members" / "list").mkdir(parents=True, exist_ok=True)
        for name, data in m_files.items():
            (out / "assets" / "members" / "list" / name).write_bytes(data)
    if logos:
        (out / "assets" / "members").mkdir(exist_ok=True)
        for name, data in logos.items():
            (out / "assets" / "members" / name).write_bytes(data)
    (out / "knowledge").mkdir()
    (out / "knowledge" / "index.html").write_text(knowledge_page())
    (out / "pulse").mkdir()
    (out / "pulse" / "index.html").write_text(pulse_page())
    (out / "connect").mkdir()
    (out / "connect" / "index.html").write_text(connect_page())
    (out / "connect" / "pulse").mkdir()
    (out / "connect" / "pulse" / "index.html").write_text(connect_page("pulse"))
    (out / "stats").mkdir()
    (out / "stats" / "index.html").write_text(stats_page())
    (out / "privacy").mkdir()
    (out / "privacy" / "index.html").write_text(privacy_page())
    # Visitors arriving from addresses of the former website may read German, French or English, so the
    # page offers all three. Plain links only: the CSP allows no inline script.
    (out / "404.html").write_text(shell(f"Not found | {ORG}", '<div class="wrap block">'
        '<h1>Seite nicht gefunden &middot; Page introuvable &middot; Page not found</h1>'
        f'<p lang="de"><a href="{SITE_BASE}de/">Startseite</a> &middot; <a href="{SITE_BASE}de/services/">Angebote</a></p>'
        f'<p lang="fr"><a href="{SITE_BASE}fr/">Accueil</a> &middot; <a href="{SITE_BASE}fr/services/">Prestations</a></p>'
        f'<p lang="en"><a href="{SITE_BASE}en/">Home</a> &middot; <a href="{SITE_BASE}en/services/">Services</a> '
        f'&middot; <a href="{SITE_BASE}events/">All events</a></p></div>', 0))
    add_csp(out)
    (out / ".nojekyll").write_text("")
    (out / "robots.txt").write_text(robots_txt())
    (out / "sitemap.xml").write_text(sitemap_xml(out))
    (out / "llms.txt").write_text(llms_txt())
    h = hashlib.sha256()
    for f in sorted(out.rglob("*")):
        if f.is_file():
            h.update(str(f.relative_to(out)).encode())
            h.update(f.read_bytes())
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="_site")
    ap.add_argument("--data", default="data/events.json")
    ap.add_argument("--dry-run", action="store_true", help="do not store new slugs")
    ap.add_argument("--today", help="YYYY-MM-DD, for tests")
    args = ap.parse_args()
    today = date.fromisoformat(args.today) if args.today else datetime.now().date()
    with psycopg.connect(**db_params()) as conn:
        assign_slugs(conn, args.dry_run)
        events = load(conn)
        wall = att.load_config()
        try:
            with conn.transaction():
                attending = att.collect(conn, today, wall)
        except Exception as exc:  # noqa: BLE001  the logo block must never stop the site
            print(f"::warning::attending member organisations not read ({exc}); no logo blocks this run")
            attending = {}
        try:
            with conn.transaction():
                members = mem.tiles(mem.load(conn))
        except Exception as exc:  # noqa: BLE001  the member list must never stop the site
            print(f"::warning::member list not read ({exc}); the members page stays empty this run")
            members = ([], {}, 0)
        try:
            with conn.transaction():
                assemblies = load_assemblies(conn)
        except Exception as exc:  # noqa: BLE001  the association page must never stop the site
            print(f"::warning::assembly documents not read ({exc}); the association page shows the agendas only")
            assemblies = None
    print(f"member list: {members[2]} members on {len(members[0])} tiles, {len(members[1])} logos")
    logos: dict[str, bytes] = {}
    if attending and os.environ.get("MONDAY_TOKEN"):
        from sync.monday import Monday
        try:
            logos = att.fetch_logos(Monday(), attending)
        except Exception as exc:  # noqa: BLE001
            print(f"::warning::member logos not fetched ({exc}); attending blocks show names only")
    print(f"logo wall: {len(attending)} upcoming events with {wall.get('min_members', 5)}+ member organisations, "
          f"{len(logos)} logos")
    digest = build(Path(args.out), events, today, attending, logos, wall, members, assemblies)
    data = Path(args.data)
    data.parent.mkdir(parents=True, exist_ok=True)
    data.write_text(json.dumps(public_json(events), indent=1, ensure_ascii=False) + "\n")
    print(f"built {len(events)} events, {sum(1 for e in events if e['kind'] != 'external')} pages, "
          f"{sum(len(e['decks']) for e in events)} decks listed; site hash {digest[:12]}")
    Path("site-hash.txt").write_text(digest + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
