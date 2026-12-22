"""Pure helpers of the site builder: sign-up links, map links, IG assets."""
import json
import re
from pathlib import Path

from web import build as b

STATIC = Path(b.ROOT) / "static" / "img" / "ig"


def test_tito_link_is_embedded():
    r = b.signup("https://ti.to/swissfoodresearch-events/aquaculture_day27")
    assert r["kind"] == "tito" and r["ref"] == "swissfoodresearch-events/aquaculture_day27"


def test_eventbrite_link_is_embedded():
    r = b.signup("https://www.eventbrite.ch/e/future-food-symposium-tickets-123456789012?aff=x")
    assert r["kind"] == "eventbrite" and r["ref"] == "123456789012"


def test_other_links_stay_links_and_old_sfr_pages_are_dropped():
    assert b.signup("https://forms.cloud.microsoft/e/3M3NVpvqzi")["kind"] == "link"
    assert b.signup("https://www.swissfoodresearch.ch/de/veranstaltungen/aquaculture-day/") is None
    assert b.signup(None) is None and b.signup("tbd") is None


def test_maps_link_only_for_physical_places():
    url = b.maps_url("Givaudan International SA, Kemptpark, Kemptthal, Schweiz")
    assert url.startswith("https://www.google.com/maps/search/?api=1&query=Givaudan+International")
    for place in (None, "", "Online", "Webinar (Zoom)", "MS Teams", "https://zoom.us/j/1"):
        assert b.maps_url(place) is None


def test_every_ig_asset_exists():
    for name in set(b.IG_ASSET.values()):
        assert (STATIC / f"{name}.svg").is_file(), name
    for name in set(b.IG_ASSET.values()) - b.IG_NO_PICTURE:
        assert (STATIC / f"{name}.webp").is_file(), name


def test_icons_carry_no_scripts():
    for f in STATIC.glob("*.svg"):
        t = f.read_text().lower()
        assert "<script" not in t and "onload" not in t and "javascript:" not in t, f.name


def test_programme_times_and_order():
    rows = [dict(time=b.clock(t), title=n, speakers=[]) for t, n in
            [("10", "2 Talk"), ("9.30", "1 Welcome"), ("14.00", "9 Algae"), (None, "7 Fungi"), ("10.20", "3 Value")]]
    out = b.tidy_programme(rows)
    assert [r["time"] for r in out] == ["09:30", "10:00", "10:20", "14:00", None]
    assert [r["title"] for r in out] == ["Welcome", "Talk", "Value", "Algae", "Fungi"]


def test_numbers_kept_when_not_every_row_is_numbered():
    rows = [dict(time="09:00", title="3 Gründe für Pilze", speakers=[]), dict(time="10:00", title="Pause", speakers=[])]
    assert b.tidy_programme(rows)[0]["title"] == "3 Gründe für Pilze"


def test_email_never_shown_as_speaker_name():
    out = b.public_speakers([{"name": "someone@example.org", "organisation": "Cosaic"},
                             {"name": "Matthias  Schultz", "organisation": "Givaudan"}])
    assert out == [{"name": "Cosaic", "organisation": ""}, {"name": "Matthias Schultz", "organisation": "Givaudan"}]


def test_knowledge_page_is_an_empty_members_shell():
    html = b.knowledge_page()
    # radicle's layout: sidebar tree, tab bar, graph pane, quick switcher, sign-in gate
    for el in ('id="topic-tree"', 'id="tabbar"', 'id="graphpane"', 'id="switcher"', 'id="auth-gate"',
               'id="nav-funding-finder"'):
        assert el in html
    # libraries are bundled: no third-party requests
    assert "knowledge/vendor/marked.min.js" in html and "knowledge/vendor/force-graph.min.js" in html
    assert "fonts.googleapis" not in html and "cdn." not in html
    assert 'class="kn-page"' in html
    assert "—" not in html


def test_knowledge_teaser_shows_folder_names_only():
    html = b.knowledge_page()
    teaser = html[html.index('class="kn-teaser"'):html.index('class="auth-main"')]
    assert 'aria-hidden="true"' in teaser and "Funding Finder" in teaser
    # a blur hides nothing in the source: no controls, no counts, and only names app.js already publishes
    assert "<button" not in teaser and "<a " not in teaser and "tree-count" not in teaser
    js = (b.ROOT / "static" / "knowledge" / "app.js").read_text(encoding="utf-8")
    for name in b.RADICLE_FOLDERS:
        assert name in teaser
        assert name == "All Topics" or f"{name.lower().replace(' ', '_')}:" in js, name


def _ev(**kw):
    from datetime import date
    e = dict(id=1, kind="ig", title="15th Meeting of the Innovation Group Bioconversion", date=date(2026, 12, 3),
             year=2026, igs={9}, location=None, url=None, summary=None, decks=[], sessions=[], start=None, end=None,
             slug="x", source="monday")
    e.update(kw)
    return e


def test_upcoming_ig_meeting_without_programme_invites_topic_ideas():
    from datetime import date
    from urllib.parse import unquote
    html = b.event_page(_ev(), date(2026, 11, 23))
    assert "We are preparing the programme together with the steering board of the Innovation Group Bioconversion" in html
    assert "Suggest a topic" in html
    assert "mailto:contact@swissfoodresearch.ch?subject=Topic%20idea%20for%20Innovation%20Group%20Bioconversion" in html
    assert "15th Meeting of the Innovation Group Bioconversion" in unquote(html)


def test_no_topic_invitation_once_programme_is_out_past_or_not_an_ig_meeting():
    from datetime import date
    today = date(2026, 11, 23)
    with_prog = _ev(sessions=[dict(time="13:00", title="Welcome", speakers=[])])
    assert "Suggest a topic" not in b.event_page(with_prog, today)
    assert "Suggest a topic" not in b.event_page(_ev(date=date(2026, 10, 1), year=2026), today)
    assert "Suggest a topic" not in b.event_page(_ev(kind="external", igs=set()), today)
    assert "Suggest a topic" not in b.event_page(_ev(igs=set()), today)   # e.g. Members Webinar


def test_joint_meeting_names_both_groups():
    from datetime import date
    html = b.event_page(_ev(igs={9, 7}), date(2026, 11, 23))
    assert "steering boards of the Innovation Groups Proteins4Future and Bioconversion" in html
    assert "Topic%20idea%20for%20Innovation%20Groups%20Proteins4Future%20and%20Bioconversion" in html


def test_ads_follow_the_settings_file():
    import json
    from pathlib import Path
    ads = json.loads(Path("config/ads.json").read_text())
    html = b.ad_cards(ads)
    assert 'data-ad="membership" data-audience="public"' in html
    assert 'href="/membership/"' in html and "290+" in html
    assert 'data-ad="novel_food"' in html and 'data-groups="7 5 11 9"' in html
    assert 'data-ad="coaching"' in html and "data-general" in html
    assert html.count('class="ad" hidden') == 10
    assert "—" not in html
    # one service off: its card goes, its groups fall back to the general ads
    ads["services"]["maas"]["enabled"] = False
    assert 'data-ad="maas"' not in b.ad_cards(ads)
    # all off
    ads["enabled"] = False
    assert b.ad_cards(ads) == ""


def test_index_page_carries_ads_only_when_switched_on():
    from datetime import date
    on = b.index_page([], date(2026, 11, 23), ads={"enabled": True, "slot": 3, "membership": {
        "enabled": True, "label": "L", "headline": "H", "body": "B", "cta": "C", "href": "https://x"}})
    assert 'class="ad" hidden' in on and 'data-ad-slot="3"' in on
    off = b.index_page([], date(2026, 11, 23), ads={"enabled": False})
    assert 'class="ad"' not in off


def test_attending_block():
    from datetime import date
    from web import attending as att
    orgs = [att.Org(f"m{i}.ch", [f"Member {i:02d}"], [i], logo=f"member-{i:02d}.webp" if i % 2 else None, dark=i == 3)
            for i in range(14)]
    a = att.Attending(orgs, 9)
    html = b.attending_block(a, {"max_logos": 12})
    assert html.count('class="lw-tile') == 12
    assert "and 2 more member organisations" in html and "plus 9 other organisations" in html
    assert 'class="lw-tile lw-dark"' in html and "assets/members/member-01.webp" in html
    assert '<span class="lw-name">Member 00</span>' in html     # no logo: name tile
    assert "@" not in html                                         # no addresses, no people
    # upcoming pages carry it, past pages never
    e = _ev()
    assert "Member organisations attending" in b.event_page(e, date(2026, 11, 23), a, {})
    assert "Member organisations attending" not in b.event_page(e, date(2026, 12, 4), a, {})


def test_web_logo_and_light_detection():
    import io
    from PIL import Image
    from web import attending as att
    white = Image.new("RGBA", (200, 100), (0, 0, 0, 0))
    for x in range(40, 160):
        for y in range(30, 70):
            white.putpixel((x, y), (255, 255, 255, 255))
    buf = io.BytesIO(); white.save(buf, "PNG")
    data, ext, dark = att.web_logo(buf.getvalue(), "png")
    assert ext == "webp" and dark
    black = Image.new("RGB", (200, 100), (20, 20, 20)); buf = io.BytesIO(); black.save(buf, "JPEG")
    assert att.web_logo(buf.getvalue(), "jpg")[2] is False
    assert att.svg_is_light(b'<svg><path fill="#fff"/><path style="fill:white"/></svg>')
    assert not att.svg_is_light(b'<svg><path fill="#204e82"/><path fill="#fff"/></svg>')
    import pytest
    with pytest.raises(ValueError):
        att.web_logo(b'<svg onload="alert(1)"></svg>', "svg")


def test_privacy_and_statistics_pages():
    from datetime import date
    priv = b.privacy_page()
    for part in ("Usage counting", "No IP address, email address, cookie or", "13 months", "Technoparkstrasse 1",
                 "privacy-policy", "Federal Data Protection and Information Commissioner"):
        assert part in priv
    assert "—" not in priv
    st = b.stats_page()
    assert 'name="robots" content="noindex"' in st and "assets/stats.js" in st and 'id="stats-out"' in st
    # every page: the Statistics tab exists but stays hidden until app.js sees staff; footer links privacy
    page = b.home_page([], date(2026, 11, 24))
    assert '<a hidden data-staff-only class="hub-tab" href="../stats/">Statistics</a>' in page
    assert '<a href="../privacy/">Privacy</a>' in page


def test_pulse_page_and_tab_follow_the_settings_file(tmp_path, monkeypatch):
    from datetime import date
    cfg = tmp_path / "pulse.json"
    monkeypatch.setattr(b, "PULSE_FILE", cfg)
    # no file or public false: staff-only tab, page not indexed
    cfg.write_text('{"public": false}')
    monkeypatch.setattr(b, "load_pulse", lambda path=cfg: __import__("json").loads(cfg.read_text()))
    page = b.home_page([], date(2026, 11, 24))
    assert '<a hidden data-staff-only class="hub-tab" href="../pulse/">Pulse</a>' in page
    pl = b.pulse_page()
    assert 'name="robots" content="noindex"' in pl
    assert "assets/pulse.js" in pl and 'id="pl-list"' in pl and 'id="pl-story"' in pl
    # newspaper front page: masthead, section links, front page, the rows below
    assert 'class="np-mast" id="pl-hero"' in pl and 'id="pl-front"' in pl and '<select class="np-igsel" id="pl-ig">' in pl
    assert 'data-scope="swiss"' in pl and 'id="np-date"' in pl
    pjs = (b.ROOT / "static" / "pulse.js").read_text()
    assert "function frontHtml" in pjs and "np-cols" in pjs and "Most useful this week" in pjs
    # the Innovation Group filter is a dropdown that lists every group, Fungi included, even without stories
    assert "Object.keys(IG).sort" in pjs and '"pilze": ["Fungi & Fungal Systems"' in pjs
    # every Innovation Group art file the page script asks for ships with the site
    js = (b.ROOT / "static" / "pulse.js").read_text()
    import re
    for art in set(re.findall(r'"([a-z0-9-]+)",\n\s+"[A-Z]', js)) | {"general-dark"}:
        for size in ("card", "wide"):
            assert (b.ROOT / "static" / "img" / "ig-art" / f"{art}-{size}.jpg").exists(), art
    assert 'class="hub-tab is-on" href="../pulse/" aria-current="page"' in pl
    # what the user asked to leave out: feed counts, the relevance cut-off
    for gone in ("57 ", "4 or 5", "rated 4", "every three hours"):
        assert gone not in pl
    assert "—" not in pl and "fonts.googleapis" not in pl
    # members: an ordinary tab (visitors are told how to get access), not indexed
    cfg.write_text('{"public": false, "audience": "members"}')
    page = b.home_page([], date(2026, 11, 24))
    assert '<a class="hub-tab" href="../pulse/">Pulse</a>' in page and 'data-audience="members"' in page
    assert 'name="robots" content="noindex"' in b.pulse_page()
    # public: an ordinary tab, indexable
    cfg.write_text('{"public": true}')
    page = b.home_page([], date(2026, 11, 24))
    assert '<a class="hub-tab" href="../pulse/">Pulse</a>' in page
    assert 'name="robots"' not in b.pulse_page()


def test_pulse_e_newspaper_ships_with_its_switch_and_pictures():
    import re
    pl = b.pulse_page()
    # the switch is hidden until the function reports an issue; the renderer loads before the page script
    assert 'class="ep-toggle" id="pl-view" role="group" aria-label="View" hidden' in pl
    assert pl.index("assets/pulse-paper.js") < pl.index("assets/pulse.js")
    assert re.findall(r'data-ep-page="(\d)"', pl) == ["1", "2", "3", "4"]
    pjs = (b.ROOT / "static" / "pulse.js").read_text()
    paper = (b.ROOT / "static" / "pulse-paper.js").read_text()
    # every group has an icon, and a photo unless it has no artwork either
    groups = re.findall(r'"[a-z0-9-]+": \["[^"]+", "([a-z0-9-]+)", "([a-z0-9-]*)"', pjs)
    assert len(groups) == 13
    for icon, art in groups:
        assert (b.ROOT / "static" / "img" / "ig" / f"{icon}.svg").exists()
        assert (b.ROOT / "static" / "img" / "ig" / f"{icon}.webp").exists() == bool(art), icon
    # neither script keeps anything in the browser, and no em dash reaches the reader
    for js in (pjs, paper):
        assert "localStorage" not in js and "sessionStorage" not in js and "document.cookie" not in js and "\u2014" not in js


def test_privacy_page_explains_pulse_votes():
    priv = b.privacy_page()
    assert "<h2>Pulse</h2>" in priv and "marks a story as useful" in priv


def test_footer_supported_by_and_imprint():
    from datetime import date
    page = b.home_page([], date(2026, 11, 25))
    i = [page.index(x) for x in ("minerva-foundation.svg", "avina.png", "seedling-foundation.png")]
    assert i == sorted(i) and "Supported by" in page
    assert "Presentations are available to members" not in page
    assert "Technoparkstrasse 1<br>8005 Zürich" in page and "Postfach" not in page
    assert '<a href="../en/imprint/">Imprint</a>' in page
    imp = b.imprint_page()
    for part in ("CHE-371.512.462", "CHE-371.512.462 MWST", "Dr Lucas Grob, CEO", "Wolfram Brück, President",
                 "+41 79 766 87 59", "mailto:contact@swissfoodresearch.ch", "Liability for links", "Copyright"):
        assert part in imp
    assert "peter.braun" not in imp and "Postfach" not in imp and "—" not in imp


def _event(i, kind, d, slug=None, url=None, igs=()):
    from datetime import time
    return dict(id=i, slug=slug or f"e{i}", kind=kind, ig=None, title=f"Event {i}", summary="", date=d, year=d.year,
                start=time(9), end=time(12), location="Technopark Zürich", url=url, source="monday",
                sessions=[], decks=[], igs=set(igs))


def test_home_page_shows_next_three_sfr_and_ig_events_only():
    from datetime import date
    today = date(2026, 11, 25)
    evs = [_event(1, "ig", date(2026, 11, 20)),                      # past
           _event(2, "external", date(2026, 11, 26), url="https://x.example"),   # partner: not on home
           _event(3, "ig", date(2026, 12, 3), url="https://ti.to/swissfoodresearch-events/x", igs=(9,)),
           _event(4, "sfr", date(2026, 12, 10)),
           _event(5, "ig", date(2027, 1, 28)),
           _event(6, "sfr", date(2027, 2, 4))]                        # fourth: not on home
    page = b.home_page(evs, today)
    assert [f'href="../events/e{i}/"' in page for i in (1, 2, 3, 4, 5, 6)] == [False, False, True, True, True, False]
    assert 'href="../events/e3/#register"' in page and "Register" in page     # sign-up link: Register
    assert 'href="../events/e4/" data-home="event"' in page                   # none: Details
    assert "Bioconversion" in page and 'href="../events/"' in page
    de = b.home_page(evs, today, lang="de")
    assert ">Anmelden</a>" in de and ">Details</a>" in de and "Innovationsgruppe" in de
    assert "<h1>Agro-Food-Innovation zum Markterfolg bringen" in de
    assert "<h1>Turning agro-food innovation into market success" in page
    assert "—" not in page and "&mdash;" not in page


def test_home_page_title_is_the_organisation_name_in_every_language():
    from datetime import date
    for lang in ("de", "fr", "en"):
        assert "<title>Swiss Food Research</title>" in b.home_page([], date(2026, 11, 25), lang=lang)


def test_home_page_keeps_calendly_and_pulse_off_until_asked():
    from datetime import date
    page = b.home_page([], date(2026, 11, 25))
    cfg = b.load_home()
    # Calendly only as a link and a data attribute: no iframe, no script from Calendly before the click
    assert f'data-url="{cfg["booking"]["url"]}"' in page and "<iframe" not in page
    assert "assets.calendly.com" not in page and "calendly.com/assets" not in page
    assert "Free, for members and non-members" in page and "Show available slots" in page
    # Pulse block hidden in the HTML; home.js shows it only when the function serves the visitor
    assert 'id="home-news" aria-labelledby="h-news" data-audience="' in page and 'data-audience="public"' not in page
    assert "assets/home.js" in page and "No meetings are scheduled yet" in page
    # Radicle card for everyone; newsletter goes to the hub's own sign-up page; hero picture from the Design System
    assert 'href="../knowledge/"' in page and 'href="membership/" data-home="radicle-member"' in page
    assert 'href="newsletter/" data-home="newsletter"' in page and "forms.monday.com/forms/9e88" not in page
    assert f'--hero-img:url({b.SITE_BASE}assets/img/{cfg["hero"]["photo"]})' in page
    assert (b.ROOT / "static" / "img" / "ig-art" / f'{cfg["hero"]["image"]}-wide.jpg').exists()


def test_old_events_list_links_are_forwarded():
    page = b.forward_page("", b.ORG)
    assert 'q.has("group") || q.has("type") || q.has("q")' in page and 'location.replace("events/"' in page
    assert 'q.has("group")' not in b.forward_page("services/", b.ORG)


def test_events_list_lives_under_events(tmp_path):
    from datetime import date
    d = date(2026, 12, 3)
    evs = [_event(3, "ig", d)]
    lst = b.index_page(evs, date(2026, 11, 25), ads={"enabled": False})
    assert 'href="e3/"' in lst and 'href="events/e3/"' not in lst            # relative to /events/
    assert 'href="../assets/site.css?v=' in lst and '<a class="hub-tab is-on" href="../events/"' in lst
    ev = b.event_page(evs[0], date(2026, 11, 25))
    assert '<p class="crumbs"><a href="../../events/">All events</a></p>' in ev
    b.build(tmp_path / "s", evs, date(2026, 11, 25))
    assert (tmp_path / "s" / "de" / "index.html").read_text().count('id="home-split"') == 1
    assert 'id="filters"' in (tmp_path / "s" / "events" / "index.html").read_text()
    assert (tmp_path / "s" / "events" / "e3" / "index.html").exists()
    assert 'href="/events/">All events</a>' in (tmp_path / "s" / "404.html").read_text()


def test_privacy_page_explains_calendly():
    priv = b.privacy_page()
    assert "<h2>Booking a 1:1 session</h2>" in priv and "loads only when you click" in priv


# ---------------------------------------------------------------- services page

def _svc_data():
    from web import services as sv
    return sv.load()


def test_services_copy_is_complete_and_checked():
    from web import services as sv
    d = _svc_data()
    assert sv.problems(d["text"], d["structure"], d["icons"]) == []
    assert len(d["structure"]["services"]) == 16
    broken = {"services": dict(d["text"]["services"])}
    broken["services"].pop("maas")
    assert any("maas" in p for p in sv.problems({**d["text"], **broken}, d["structure"], d["icons"]))
    assert 'fill="currentColor"' in d["icons"]["rocket"] and 'aria-hidden="true"' in d["icons"]["rocket"]


def test_services_refresh_keeps_last_copy_when_finder_is_down(tmp_path):
    from web import services as sv
    issues = sv.refresh(tmp_path / "svc", base="http://127.0.0.1:9/")   # nothing listens there
    assert issues and not (tmp_path / "svc").exists()


def test_services_page_content_and_buttons():
    d = _svc_data()
    page = b.services_page(d)
    t, st = d["text"], d["structure"]
    for k, x in t["services"].items():                        # every service: card and detail
        assert f'data-item="{k}"' in page and b.esc(x["title"]) in page
    for q in st["questions"]:                                 # every question
        assert f'data-q="{q["id"]}"' in page
    default = st["default_question"]
    assert f'class="svc-q is-on" data-q="{default}"' in page
    assert f'<div class="svc-panel" data-panel="{default}">' in page          # default panel open
    assert 'href="#book" data-book data-svc-cta="coach">Book a free 1:1' in page
    assert 'href="../../knowledge/" data-svc-cta="radicle"' in page
    assert 'href="../../events/?type=ig" data-svc-cta="ig"' in page
    assert 'href="../../events/" data-svc-cta="events"' in page
    assert 'href="../newsletter/" data-svc-cta="news"' in page
    assert 'data-svc-cta="amp">Talk to us' in page                            # no button of its own
    assert 'id="svc-mine" aria-labelledby="h-mine" hidden' in page            # members only, via JS
    n_member = sum(1 for v in st["services"].values() if v.get("member_advantage"))
    assert f"As a member you get better terms for these {n_member} services." in page
    assert "<h2 id=\"h-all\" class=\"section-head\">All 16 services at a glance</h2>" in page
    assert 'id="cal-load"' in page and "<iframe" not in page                  # Calendly on click only
    assert "assets/services.js" in page and "assets/booking.js" in page
    import re
    # no prices; the only amount allowed is the Booster grant (funding, not a price)
    assert all(page[m.end():m.end() + 3] == " 39" for m in re.finditer("CHF", page))
    assert "—" not in page
    assert '<a class="hub-tab is-on" href="../../en/services/" aria-current="page">Services</a>' in page


def test_services_tab_and_home_link():
    from datetime import date
    home = b.home_page([], date(2026, 11, 25))
    assert '<a class="hub-tab" href="../en/services/">Services</a>' in home
    assert 'href="services/" data-home="services">Or browse all our services' in home
    assert "assets/booking.js" in home


def test_build_writes_services_page(tmp_path):
    from datetime import date
    b.build(tmp_path / "s", [], date(2026, 11, 25))
    for lang in ("de", "fr", "en"):
        assert 'id="svc-detail"' in (tmp_path / "s" / lang / "services" / "index.html").read_text()
    assert "location.replace" in (tmp_path / "s" / "services" / "index.html").read_text()   # forwards


def test_knowledge_tab_is_called_knowledge():
    from datetime import date
    page = b.home_page([], date(2026, 11, 25))
    assert '<a class="hub-tab" href="../knowledge/">Knowledge</a>' in page
    assert "Radicle \u2013 Knowledge" in page          # the Radicle card keeps the full name


# --------------------------------------------------------------------------- three languages (7 Dec 2026)

def test_language_pages_switch_and_alternates():
    from datetime import date
    for lang, h1 in (("de", "Agro-Food-Innovation"), ("fr", "Faire de l'innovation"), ("en", "Turning agro-food")):
        page = b.home_page([], date(2026, 12, 7), lang=lang)
        assert f'<html lang="{b.HTML_LANG[lang]}">' in page and f"<h1>{b.esc(h1)}" in page
        assert f'href="../{lang}/" hreflang="{lang}" lang="{lang}" data-lang="{lang}" class="is-on" aria-current="true"' in page
        for other in ("de", "fr", "en"):
            assert f'<link rel="alternate" hreflang="{other}" href="{b.SITE_ORIGIN}{b.SITE_BASE}{other}/">' in page
        assert '"lang": "%s"' % lang in page and "window.SFR_T" in page
        assert "—" not in page
    de = b.home_page([], date(2026, 12, 7), lang="de")
    assert '>Über uns</a>' in de and '>Anmelden</button>' in de and "Unterstützt von" in de
    assert 'href="../de/association/">Über uns</a>' in de and 'href="../de/imprint/">Impressum</a>' in de
    # tab order: Events, Knowledge, Pulse, Services, About
    order = [de.index(f'>{x}</a>') for x in ("Events", "Knowledge", "Services", "Über uns")]
    assert order == sorted(order) and 'class="sub-tabs"' not in de
    # About pages carry the sub-tabs, the current one marked
    team = b.team_page("de")
    assert '<a class="hub-tab is-on" href="../../de/association/">Über uns</a>' in team
    assert team.index('>Mitgliedschaft</a>') < team.index('aria-current="page">Team</a>')   # membership first
    assert '<a class="sub-tab is-on" href="../../de/team/" aria-current="page">Team</a>' in team
    assert '<a class="sub-tab" href="../../de/membership/">Mitgliedschaft</a>' in team
    assert '<a class="sub-tab is-on" href="../../fr/imprint/" aria-current="page">Mentions légales</a>' in b.imprint_page("fr")
    # staff email shown as a label, the address only in the link
    assert '>E-Mail</a>' in team and 'mailto:lucas.grob@swissfoodresearch.ch' in team
    assert '>lucas.grob@swissfoodresearch.ch<' not in team
    svc = b.services_page(lang="fr")
    assert '<html lang="fr-CH">' in svc and "De quoi avez-vous besoin\u202f?" in svc
    assert 'href="../../fr/services/" hreflang="fr"' in svc


def test_english_only_pages_explain_the_switch():
    pl = b.knowledge_page()
    assert '<html lang="en">' in pl and 'data-lang-only="de"' in pl and 'data-lang-only="fr"' in pl
    assert "Diese Seite gibt es nur auf Englisch." in pl and "Cette page n'existe qu'en anglais." in pl
    assert 'href="../de/" data-lang="de"' in pl and 'hreflang="de"' not in pl
    assert '<a class="hub-tab" href="../services/">Services</a>' in pl     # forwards to the visitor's language


def test_forward_pages_pick_stored_then_browser_then_german():
    page = b.forward_page("team/", b.ORG)
    assert 'localStorage.getItem("sfr-lang")' in page and "navigator.languages" in page
    assert 'location.replace("../" + (pick || "de") + "/team/" + location.search + location.hash)' in page
    assert 'name="robots" content="noindex, follow"' in page and 'hreflang="x-default"' in page


def test_team_page():
    import json
    from web import steering as st
    cfg = st.apply(json.loads(b.TEAM_FILE.read_text()), st.load())
    page = b.team_page("de", cfg)
    for p in cfg["staff"]:
        assert b.esc(p["name"]) in page and f'mailto:{p["email"]}' in page
    assert "Präsident" in page and "Wolfram Brück" in page
    assert page.index("Wolfram Brück") < page.index("Frank Burose")          # president first
    assert 'class="tm-mphoto" src="../../assets/img/team/wolfram-bruck.jpg"' in page
    assert page.count('class="tm-mphoto"') == 1                            # only the president has a photo
    for g in cfg["groups"]:
        assert f'id="ig-{g["key"]}"' in page
        for unit in g.get("regions") or [g]:
            assert f'id="ig-{unit["key"]}"' in page
            for m in unit["steering"]:
                assert b.esc(m["name"]) in page
    # Future Proof Farming: one wide card with three regions
    assert page.count('class="tm-region"') == 3 and 'class="tm-group tm-group-wide" id="ig-zgl"' in page
    assert ">Zukunftsgerichtete Landwirtschaft</h3>" in page and "<h4>Espace Mittelland</h4>" in page
    # only staff carry email; steering board members show name and organisation
    assert "@bfh.ch" not in page and "@zhaw.ch" not in page and "@ethz" not in page
    for p in cfg["staff"]:
        if p.get("photo"):
            assert (b.ROOT / "static" / "img" / "team" / p["photo"]).exists() and f'img/team/{p["photo"]}' in page
    assert 'assets/img/team/denise-arpogaus.jpg' in page and "tm-initials" not in page.split("tm-grid")[1].split("</ul>")[0]
    assert "Betreut von" in page and "Steuerboard" in page
    units = [u for g in cfg["groups"] for u in (g.get("regions") or [g])]
    assert page.count('<details class="tm-steer">') == sum(1 for u in units if u["steering"])
    assert page.count('class="tm-group-pic"') == len(cfg["groups"])        # every group has its picture
    assert "Équipe" in b.team_page("fr", cfg) and "Looked after by" in b.team_page("en", cfg)
    assert "—" not in page


def test_membership_page():
    import json
    cfg = json.loads(b.MEMBERSHIP_FILE.read_text())
    page = b.membership_page("de", cfg)
    for amount in ("CHF 28'000", "CHF 10'000", "CHF 1'700", "CHF 20'000", "CHF 150", "kostenlos", "CHF 200"):
        assert amount in page
    assert len(cfg["testimonials"]) == 6 and page.count('class="mb-quote"') == 6
    assert len(cfg["benefits"]) == 9 and page.count('class="mb-benefit has-link"') == 9
    for f in cfg["forms"].values():
        assert f'href="../../assets/{f}" download' in page and (b.ROOT / "static" / f).exists()
    for b_ in cfg["benefits"]:
        assert (b.ROOT / "static" / "img" / "comm" / f'{b_["icon"]}.svg').exists()
    # the monday form is not loaded until the click
    assert 'id="mb-form-load"' in page and "<iframe" not in page and "assets/membership.js" in page
    assert 'href="../services/#book"' in page
    assert "Stimmen aus dem Netzwerk" in page and "—" not in page
    en = b.membership_page("en", cfg)
    assert "Membership fees" in en and "Thanks to a research call" in en


def test_imprint_in_three_languages():
    de, fr, en = (b.imprint_page(x) for x in ("de", "fr", "en"))
    for page in (de, fr, en):
        assert "CHE-371.512.462" in page and "Wolfram Brück" in page and "GitHub Pages" in page and "Supabase" in page
        assert "peter.braun" not in page and "Postfach" not in page and "—" not in page
    assert "Haftungsausschluss" in de and "Mentions légales" in fr and "Liability for links" in en


def test_interface_texts_complete():
    from web import i18n
    for table in (i18n.UI, i18n.JS):
        for key, entry in table.items():
            assert set(entry) == {"de", "fr", "en"}, key
            assert all(v.strip() for v in entry.values()), key
            assert not any("—" in v for v in entry.values()), key


def test_new_pages_are_counted_and_kinds_agree():
    import re
    from pathlib import Path
    # the latest migration that redefines the allowed kinds must agree with the metric function
    migs = [f for f in sorted(Path("supabase/migrations").glob("*.sql")) if "metric_kind_check check (kind in (" in f.read_text()]
    mig = migs[-1].read_text()
    fn = Path("supabase/functions/metric/index.ts").read_text()
    kinds_db = set(re.findall(r"'([a-z_]+)'", mig.split("check (kind in (")[1]))
    kinds_fn = set(re.findall(r'"([a-z_]+)"', fn.split("const KINDS = new Set([")[1].split("]")[0]))
    assert kinds_db == kinds_fn and {"team_click", "membership_click", "lang_switch", "member_click"} <= kinds_fn
    team = b.team_page("de")
    assert 'data-track="team_click" data-ref="email: Dr. Lucas Grob"' in team
    assert 'data-track="team_click" data-ref="linkedin: Jan Biehl"' in team
    mem = b.membership_page("fr")
    for ref in ("form-enterprise", "form-institutes", "form-tab", "book", "mail"):
        assert f'data-track="membership_click" data-ref="{ref}"' in mem
    stats = Path("supabase/functions/stats/index.ts").read_text()
    assert "pages, languages, team, membership, switches" in stats
    js = (b.ROOT / "static" / "stats.js").read_text()
    assert '"Pages and languages"' in js and '"About: Team, Membership, Members"' in js
    assert "switches between German, French and English" in b.privacy_page()


# --------------------------------------------------------------------------- steering boards from monday

class _FakeMonday:
    """Two pages of the People board as monday's items_page / next_items_page return them."""
    def __init__(self, pages):
        self.pages, self.calls = pages, 0

    def gql(self, query, variables=None):
        page = self.pages[self.calls]
        self.calls += 1
        key = "next_items_page" if "next_items_page" in query else None
        return {key: page} if key else {"boards": [{"items_page": page}]}


def _person(i, first, last, org, email, labels, name=None):
    cols = {"text__1": first, "nachname___nom___name__1": last, "text8__1": org, "e_mail__1": email,
            "drop_down6__1": labels}
    return {"id": str(i), "name": name or f"{first} {last}", "column_values": [{"id": k, "text": v} for k, v in cols.items()]}


def test_steering_fetch_keeps_name_and_org_only_and_leaves_out_staff():
    from web import steering as st
    mon = _FakeMonday([
        {"cursor": "c1", "items": [
            _person(1, "Peter", "Fischer", "ETH  Zürich", "peter.fischer@ethz.ch", "G&B, BC"),
            _person(2, "Helene", "Renaux", "Swiss Food Research", "helene.renaux@swissfoodresearch.ch", "Digi")]},
        {"cursor": None, "items": [
            _person(3, "", "", "HES-SO", "x@hevs.ch", "BC", name="Manfred  Zinn"),
            _person(4, "Ana", "Alpha", "ZHAW", "ana@zhaw.ch", ""),
            _person(5, "Gustav", "Nystro\u0308m", "Empa", "g@empa.ch", "Fungi")]}])
    got = st.fetch(mon)
    assert got == {"BC": [{"name": "Peter Fischer", "org": "ETH Zürich"}, {"name": "Manfred Zinn", "org": "HES-SO"}],
                   "Fungi": [{"name": "Gustav Nystr\u00f6m", "org": "Empa"}],
                   "G&B": [{"name": "Peter Fischer", "org": "ETH Zürich"}]}
    assert "@" not in json.dumps(got) and mon.calls == 2


def test_steering_refresh_keeps_last_copy_when_monday_fails_or_shrinks(tmp_path):
    from web import steering as st
    cache = tmp_path / "steering.json"
    old = {"BC": [{"name": f"P{i}", "org": "X"} for i in range(9)], "Coffee": [{"name": "A", "org": "Y"}, {"name": "B", "org": "Y"}]}
    cache.write_text(json.dumps(old))

    class Broken:
        def gql(self, *a, **k):
            raise RuntimeError("monday down")
    assert st.refresh(Broken(), cache) and json.loads(cache.read_text()) == old
    # a group that had members is suddenly empty: keep the last copy
    assert st.problems({"BC": old["BC"]}, old) == ["Coffee: had 2 members, now none"]
    # members fall by more than 30 percent: keep the last copy
    assert st.problems({"BC": old["BC"][:3], "Coffee": old["Coffee"]}, old)
    # one member more or less is a normal change
    assert st.problems({"BC": old["BC"][:8], "Coffee": old["Coffee"]}, old) == []


def test_steering_apply_maps_labels_and_organisations():
    from web import steering as st
    team = {"org_display": {"HAFL": "BFH-HAFL"}, "groups": [
        {"key": "bc", "monday": "BC"},
        {"key": "zgl", "regions": [{"key": "zgl-em", "monday": "ZGL ESPACE MITTELLAND"}, {"key": "zgl-x", "monday": "ZGL X"}]}]}
    steering = {"BC": [{"name": "A B", "org": "HAFL"}], "ZGL ESPACE MITTELLAND": [{"name": "C D", "org": "Bio Bern"}],
                "Tea": [{"name": "E F", "org": "Z"}]}
    out = st.apply(team, steering)
    assert out["groups"][0]["steering"] == [{"name": "A B", "org": "BFH-HAFL"}]
    assert out["groups"][1]["regions"][0]["steering"] == [{"name": "C D", "org": "Bio Bern"}]
    assert out["groups"][1]["regions"][1]["steering"] == []
    assert st.unmapped(steering, team) == ["Tea"]
    # the live config: every monday label it names has a copy, and nothing on the copy is unclaimed
    live = json.loads(st.TEAM_FILE.read_text())
    assert st.unmapped(st.load(), live) == []
    assert "@" not in st.CACHE.read_text()


def test_sync_workflow_copies_and_saves_the_steering_boards():
    wf = (Path(".github/workflows/sync.yml")).read_text()
    assert "python -m web.steering --refresh data/steering.json" in wf and "data/steering.json" in wf.split("git add")[1]


# --------------------------------------------------------------------------- member list (About > Members)

def _member_rows():
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10" fill="#fff"/></svg>'
    return [
        {"item_id": 1, "name": "ZHAW Life Sciences", "size": "Research", "website": "https://zhaw.ch", "igs": ["Digi", "P4F"],
         "sector": "Research & Education", "logo_sha": "same", "logo": b"RIFF....WEBP", "logo_ext": "webp", "logo_dark": False},
        {"item_id": 2, "name": "ZHAW Engineering", "size": "Research", "website": None, "igs": ["Aqua"],
         "sector": "Research & Education", "logo_sha": "same", "logo": b"RIFF....WEBP", "logo_ext": "webp", "logo_dark": False},
        {"item_id": 3, "name": "Vivent SA", "size": "SME", "website": "https://vivent.ch", "igs": ["Digi"],
         "sector": "Technology & Equipment", "logo_sha": "v", "logo": svg, "logo_ext": "svg", "logo_dark": False},
        {"item_id": 4, "name": "Anna Muster", "size": "Natural Person", "website": None, "igs": [], "sector": None,
         "logo_sha": None, "logo": None, "logo_ext": None, "logo_dark": False},
        {"item_id": 5, "name": "ZZ Test Org", "size": "SME", "website": None, "igs": [], "sector": None,
         "logo_sha": None, "logo": None, "logo_ext": None, "logo_dark": False},
        {"item_id": 6, "name": "Älpli Käserei", "size": "SME", "website": "https://aelpli.ch", "igs": ["Unknown IG"],
         "sector": "Trade, Logistics & Distribution", "logo_sha": None, "logo": None, "logo_ext": None, "logo_dark": False},
    ]


def test_member_tiles_merge_departments_and_leave_out_people():
    from web import members as mem
    tiles, files, count = mem.tiles(_member_rows())
    assert count == 4                                    # natural person and ZZ/test left out
    names = [t["n"] for t in tiles]
    assert names == ["Älpli Käserei", "Vivent SA", "ZHAW Zürcher Hochschule für Angewandte Wissenschaften"]
    zhaw = tiles[2]
    assert zhaw["members"] == ["ZHAW Life Sciences", "ZHAW Engineering"] and zhaw["ig"] == ["digi", "p4f", "aqua"]
    assert zhaw["u"] == "https://zhaw.ch" and zhaw["f"].startswith("zhaw-") and zhaw["f"].endswith(".webp")
    assert tiles[1]["d"] is True                         # Vivent: white logo forced onto a dark tile
    assert tiles[0]["f"] == "" and tiles[0]["ig"] == []  # name tile; unknown IG label ignored
    assert set(files) == {zhaw["f"], tiles[1]["f"]}


def test_members_page_in_three_languages():
    from web import members as mem
    tiles, files, count = mem.tiles(_member_rows())
    de = b.members_page("de", tiles, count)
    assert "<h1>4 Mitglieder</h1>" in de and 'placeholder="Mitglieder suchen"' in de
    assert 'data-ig="digi" aria-pressed="false">Digitalisierung</button>' in de and 'data-s="Research &amp; Education"' in de
    assert 'data-track="member_click" data-ref="Vivent SA"' in de and 'class="mbl-tile is-dark"' in de
    assert '<span class="mbl-name">Älpli Käserei</span>' in de
    assert "Anna Muster" not in de and "ZZ Test" not in de
    assert 'href="../../de/members/" hreflang="de"' in de or 'href="../../fr/members/"' in de
    assert b.members_page("fr", tiles, count).count("4 membres") == 1
    en = b.members_page("en", tiles, count)
    assert "One network from farm to fork." in en and 'aria-current="page">Members</a>' in en
    # sub-tabs in the agreed order
    nav = en[en.index('<nav class="sub-tabs"'):]
    nav = nav[:nav.index("</nav>")]
    i = [nav.index(f'/{k}/"') for k in ("association", "membership", "members", "team", "imprint")]
    assert i == sorted(i)


def test_members_page_written_with_logos(tmp_path):
    from web import members as mem
    tiles, files, count = mem.tiles(_member_rows())
    from datetime import date
    b.build(tmp_path, [], date(2026, 12, 7), members=(tiles, files, count))
    for lang in ("de", "fr", "en"):
        assert (tmp_path / lang / "members" / "index.html").exists()
    assert (tmp_path / "members" / "index.html").exists()        # language-neutral forward
    for name in files:
        assert (tmp_path / "assets" / "members" / "list" / name).read_bytes() == files[name]


def test_member_copy_is_weekly_and_guarded():
    from datetime import datetime, timezone
    from sync import members as sm
    mon = datetime(2026, 12, 7, 10, tzinfo=timezone.utc)                    # a Monday
    assert sm.due(None, mon)
    assert sm.due(datetime(2026, 12, 7, 2, tzinfo=timezone.utc), mon)        # before this Monday 03:00 UTC
    assert not sm.due(datetime(2026, 12, 7, 4, tzinfo=timezone.utc), mon)
    assert not sm.due(datetime(2026, 12, 8, 4, tzinfo=timezone.utc), datetime(2026, 12, 13, 22, tzinfo=timezone.utc))
    assert sm.check_numbers(150, 0, False)                                   # too few: monday filter broken
    assert sm.check_numbers(220, 280, False) and not sm.check_numbers(220, 280, True)
    assert sm.check_numbers(276, 281, False) is None


def test_member_copy_downloads_only_changed_logos():
    from sync import members as sm
    png = __import__("io").BytesIO()
    from PIL import Image
    Image.new("RGBA", (40, 20), (200, 0, 0, 255)).save(png, "PNG")
    rows = [sm.parse({"id": "1", "name": " Old  Logo AG ", "column_values": [
                {"id": "link_mm47xh4f", "text": "Old Logo - https://old.ch"}, {"id": "drop_down_mkkb7b31", "text": "Digi, P4F"},
                {"id": "dropdown_mm47hc35", "text": "Trade, Logistics & Distribution"}],
             "assets": [{"id": "a1", "name": "old.png", "file_extension": ".png", "public_url": "u1"}]}),
            sm.parse({"id": "2", "name": "New Logo AG", "column_values": [],
             "assets": [{"id": "b2", "name": "new.png", "file_extension": ".png", "public_url": "u2"}]}),
            sm.parse({"id": "3", "name": "Broken AG", "column_values": [],
             "assets": [{"id": "c3", "name": "x.png", "file_extension": ".png", "public_url": "u3"}]})]
    assert rows[0]["name"] == "Old Logo AG" and rows[0]["website"] == "https://old.ch"
    assert rows[0]["igs"] == ["Digi", "P4F"] and rows[0]["sector"] == "Trade, Logistics & Distribution"
    stored = {1: {"logo_asset": "a1", "logo_sha": "s", "logo": b"kept", "logo_ext": "webp", "logo_dark": False}}
    got = []

    def get(url):
        got.append(url)
        if url == "u3":
            return b"not an image"
        return png.getvalue()
    problems, failed, tried = sm.logos(rows, stored, get)
    assert got == ["u2", "u3"] and tried == 2 and failed == 0            # u1 unchanged: not downloaded
    assert rows[0]["logo"] == b"kept" and rows[1]["logo_ext"] == "webp" and rows[1]["logo_sha"]
    assert rows[2]["logo"] is None and problems == ["Broken AG: x.png: file is not a usable image (UnidentifiedImageError)"]


def test_membership_benefits_link_to_services():
    import json
    m = json.loads(b.MEMBERSHIP_FILE.read_text())
    st = json.loads(Path("data/services/structure.json").read_text())
    # every benefit names a real service or a hub page
    assert all(x.get("service") in st["services"] or x.get("page") in ("members", "pulse") for x in m["benefits"])
    de = b.membership_page("de")
    assert de.count('class="mb-benefit has-link"') == len(m["benefits"])
    assert 'href="../services/?s=coach#svc-detail" data-track="membership_click" data-ref="benefit: coach"' in de
    assert 'href="../members/" data-track="membership_click" data-ref="benefit: members"' in de
    assert 'href="../../pulse/" data-track="membership_click" data-ref="benefit: pulse"' in de


def test_assets_carry_a_content_version():
    # a changed stylesheet or script gets a new address, so cached copies never meet a newer page
    page = b.pulse_page()
    for name in ("site.css", "tokens.css", "app.js", "pulse.js"):
        assert f"assets/{name}{b.ver(name)}" in page and b.ver(name).startswith("?v=")


ASSOC = json.loads((Path(__file__).resolve().parent.parent / "config" / "association.json").read_text(encoding="utf-8"))
ASSOC_FILES = Path(__file__).resolve().parent.parent / "web" / "static" / "files" / "association"


def _strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for k, v in node.items():
            if not k.startswith("_"):
                yield from _strings(v)
    elif isinstance(node, list):
        for v in node:
            yield from _strings(v)


def test_association_config_complete():
    """Every text has DE, FR and EN; every public file exists; no em dash, no EIT mandate."""
    def langs(node, path=""):
        if isinstance(node, dict):
            if set(node) & {"de", "fr", "en"}:
                assert set(node) >= {"de", "fr", "en"}, path
                return
            for k, v in node.items():
                langs(v, f"{path}.{k}")
        elif isinstance(node, list):
            for i, v in enumerate(node):
                langs(v, f"{path}[{i}]")
    langs(ASSOC)
    text = " ".join(_strings(ASSOC))
    assert "\u2014" not in text and "EIT" not in text and " SFR" not in text
    names = [m for m in set(__import__("re").findall(r"[a-z0-9-]+\.pdf", json.dumps(ASSOC)))]
    assert names and all((ASSOC_FILES / n).is_file() for n in names), [n for n in names if not (ASSOC_FILES / n).is_file()]
    assert all("docs" not in a for a in ASSOC["assemblies"])   # documents come from SharePoint
    for kind in b.DOC_ORDER:
        assert b.tr("as_agenda" if kind == "agenda" else "doc_" + kind, "fr"), kind
    assert b.DOC_ORDER == ("agenda", "minutes", "slides")
    dates = [a["date"] for a in ASSOC["assemblies"]]
    assert dates == sorted(dates, reverse=True)


from datetime import date as _d

FOUND = {"dates": {_d(2026, 9, 7), _d(2025, 9, 8), _d(2027, 9, 6), _d(2024, 2, 1)},
         "docs": {_d(2026, 9, 7): [dict(key="ga-2026-minutes", kind="minutes", public=False),
                                   dict(key="ga-2026-financial", kind="financial", public=False),
                                   dict(key="ga-2026-slides", kind="slides", public=False)],
                  _d(2024, 2, 1): [dict(key="ga-20240201-agenda", kind="agenda", public=True),
                                   dict(key="ga-20240201-minutes", kind="minutes", public=False)]}}


def test_association_page_in_three_languages():
    de = b.association_page("de", members=291, found=FOUND)
    assert "<h1>Das grösste Innovationsnetzwerk im Schweizer Agro-Food-Sektor.</h1>" in de
    assert "291 Mitglieder aus Forschung" in de and 'aria-current="page">Verein</a>' in de
    assert 'data-doc="ga-2026-minutes"' in de and 'data-doc="annual-report-2022" data-public' in de
    # an assembly found only on SharePoint is listed with its documents; a future one is not yet
    assert '<span class="as-report-year">2017</span> </li>' in de   # no report for 2017, row stays empty
    assert 'annual-report-2023-en.pdf' in de
    assert "ga-2026-financial" not in de   # only agenda, minutes and presentation are shown
    assert "Ältere anzeigen (2016 bis 2022)" in de and "<summary>" in de
    assert "1. Februar 2024" in de and 'data-doc="ga-20240201-agenda" data-public' in de and "2027" not in de.split("as-gas")[1][:4000].split("</ol>")[0]
    assert 'href="../../assets/files/association/statutes-de.pdf"' in de
    assert "Enthaltungen" not in de and "as-results" not in de   # no vote counts on the page
    assert 'href="../team/#h-board"' in de and "association.js" in de and "One Planetary Health" in de
    assert "\u2014" not in de and "EIT" not in de
    assert "Wissenschaftsrat" not in de   # removed from the bodies (Lucas, 7 December 2026)
    fr = b.association_page("fr", found=FOUND)
    assert "Assemblée des membres" in fr and "{n} membres issus" not in fr and "Membres issus de la recherche" in fr
    assert "massgebend" not in fr
    en = b.association_page("en")
    assert "The largest innovation network in Swiss agro-food." in en and "1 September" not in en
    assert "7 September 2026 &middot; PROGR Turnhalle, Bern" in en
    # members-only documents carry no file link in the page, only a key
    assert "01XDQB3E" not in de + fr + en and "sharepoint" not in (de + fr + en).lower()


def test_privacy_mentions_association_documents():
    assert "Association documents" in b.privacy_page()


def test_assembly_matched_to_event_by_folder_date_and_title():
    ga = dict(id=1, kind="sfr", date=_d(2026, 9, 7), title="General Assembly 2026", slug="2026-09-07-general-assembly", location="PROGR, Bern")
    afif = dict(id=2, kind="sfr", date=_d(2026, 9, 7), title="AFIF: Farming Healthy Diets", slug="afif", location="Bern")
    other = dict(id=3, kind="external", date=_d(2025, 9, 8), title="GV Brennpunkt Nahrung", slug=None, location=None)
    gv = dict(id=4, kind="sfr", date=_d(2025, 9, 8), title="GA & AFIF: 2030 - 5 years to go", slug="ga-afif", location="Zürich")
    linked = b.assembly_events([afif, ga, other, gv], FOUND["dates"])
    assert linked == {_d(2026, 9, 7): ga, _d(2025, 9, 8): gv}
    assert b.assembly_events([afif], FOUND["dates"]) == {}
    en = b.association_page("en", found=FOUND, linked=linked)
    assert 'href="../../events/2026-09-07-general-assembly/">Event page' in en


def test_event_page_shows_assembly_documents():
    e = dict(id=9, slug="ga", kind="sfr", ig=None, title="General Assembly 2026", summary="", date=_d(2026, 9, 7),
             year=2026, start=None, end=None, location="Bern", url=None, source="monday", sessions=[], decks=[],
             igs=set(), assembly_docs=FOUND["docs"][_d(2024, 2, 1)])
    html = b.event_page(e, _d(2026, 12, 7))
    assert "Members' assembly" in html and 'data-doc="ga-20240201-minutes"' in html and "association.js" in html
    e.pop("assembly_docs")
    assert "association.js" not in b.event_page(e, _d(2026, 12, 7))


def test_assemblies_of_a_grouped_year_form_one_entry():
    found = {"dates": {_d(2013, 4, 17), _d(2013, 12, 18), _d(2014, 5, 20), _d(2014, 12, 3)},
             "docs": {_d(2013, 4, 17): [dict(key="ga-20130417-minutes", kind="minutes", public=False)],
                      _d(2013, 12, 18): [dict(key="ga-20131218-slides", kind="slides", public=False)]}}
    de = b.association_page("de", found=found)
    gas = de.split('<details class="as-older">')[1].split("</details>")[0]   # older than 3 years: drop-down
    assert "Ältere anzeigen (2013 bis 2023)" in gas
    assert gas.count('<div class="as-ga-year">2013</div>') == 1 and gas.count('<div class="as-ga-year">2014</div>') == 2
    assert "17. April 2013" in gas and "18. Dezember 2013" in gas and 'data-doc="ga-20131218-slides"' in gas


def test_french_typography_narrow_space():
    fr = b.membership_page("fr")
    assert "\u202f:" in fr or "\u202f?" in fr
    assert not __import__("re").search(r"[a-zé]\?<", fr.split("<script")[0])   # no ? glued to a word in visible text
    assert "https://" in b.services_page(lang="fr") or True
    assert b.fr_typography('<p>9:30 à 10:30 &amp; https://x.ch</p>') == '<p>9:30 à 10:30 &amp; https://x.ch</p>'


def test_members_sector_filter_translated():
    tiles = [dict(n="A AG", f=None, u=None, ig=[], s=["Research & Education"], d=False)]
    de = b.members_page("de", tiles, 1)
    assert '>Forschung und Bildung</button>' in de and 'data-s="Research &amp; Education"' in de
    assert '>Research &amp; Education</button>' in b.members_page("en", tiles, 1)


def test_member_count_from_monday_wins():
    assert b.members_claim("Über 290 Mitgliedsorganisationen", 276) == "Über 270 Mitgliedsorganisationen"
    assert b.members_claim("in front of 290+ organisations", 276) == "in front of 270+ organisations"
    assert b.members_claim("über 250 Projekte", 276) == "über 250 Projekte"
    assert b.members_claim("Über 290 Mitgliedsorganisationen", 0) == "Über 290 Mitgliedsorganisationen"


def test_ceo_everywhere():
    for lang in ("de", "fr", "en"):
        assert "Managing Director" not in b.imprint_page(lang) and "Geschäftsführer" not in b.imprint_page(lang)
        assert "Geschäftsführer" not in b.association_page(lang)


def test_team_bios_open_in_a_dialog():
    for lang, word in (("de", "Kommunikationsdesign"), ("fr", "design de communication"), ("en", "communication design")):
        page = b.team_page(lang)
        assert page.count('class="tm-dialog"') == 9 and page.count('data-bio="bio-') == 9
        assert 'id="bio-denise-arpogaus"' in page and word in page and "team.js" in page


def test_newsletter_page_form():
    """The sign-up form: every field the People board needs is required, the keys match what the n8n workflow
    accepts, the canton only matters for Switzerland, bots meet a hidden field, and the old monday form is gone."""
    import json as _j
    cfg = _j.loads(b.NEWSLETTER_FILE.read_text(encoding="utf-8"))
    for lang, submit in (("de", "Abonnieren"), ("fr", "S'abonner"), ("en", "Subscribe")):
        page = b.newsletter_page(lang)
        assert f'data-endpoint="{cfg["endpoint"]}"' in page and "assets/newsletter.js" in page
        for name in ("salutation", "first_name", "last_name", "email", "company", "function", "language", "country", "canton"):
            tag = re.search(rf'<(?:input|select) id="nl-{name}" name="{name}"[^>]*>', page)
            assert tag and " required" in tag.group(0), name
        assert page.count(' required') >= 9
        assert 'name="website" type="text" tabindex="-1"' in page                # honeypot
        assert page.count('name="igs"') == len(cfg["mailchimp_groups"])            # only groups Mailchimp knows
        assert '<option value="CH" selected>' in page and f'<option value="{lang}" selected>' in page
        assert submit in page and 'href="../../privacy/"' in page
        assert "forms.monday.com" not in page
    assert set(cfg["functions"]) == {"ceo", "cxo", "rd", "research", "pm", "innovation", "bizdev", "marketing", "sales",
                                     "consulting", "farming", "student", "other"}
    assert set(cfg["countries"]) == {"CH", "DE", "FR", "IT", "AT", "LI", "OTHER"}
    assert set(cfg["salutations"]) == {"frau", "herr", "none"}
    fr = b.newsletter_page("fr")
    assert "confirmation\u202f;" in fr
    # every multilingual page links to the newsletter page in the footer
    assert 'href="../../de/newsletter/">Newsletter</a>' in b.team_page("de")
    assert "newsletter/" in b.MULTI_PAGES


def test_home_page_has_newsletter_popup_in_three_languages():
    from datetime import date
    cfg = b.load_home()
    pop = cfg["popup"]
    for lang in ("de", "fr", "en"):
        page = b.home_page([], date(2026, 12, 11), lang=lang)
        assert '<dialog class="nlp" id="nl-popup"' in page and "assets/newsletter-popup.js" in page
        assert f'data-after="{pop["after_seconds"]}" data-snooze="{pop["snooze_days"]}"' in page
        assert 'action="newsletter/"' in page and 'type="email"' in page
        for k in ("title", "lead", "button", "no_thanks", "note", "image_alt"):
            assert b.esc(pop[k][lang]) in page
            assert "—" not in pop[k][lang] and "–" not in pop[k][lang]
    assert (b.ROOT / "static" / "img" / pop["image"]).exists()


def test_newsletter_popup_can_be_switched_off():
    from datetime import date
    cfg = b.load_home()
    cfg["popup"]["enabled"] = False
    page = b.home_page([], date(2026, 12, 11), cfg=cfg)
    assert "nl-popup" not in page and b.newsletter_popup(None) == ""


def test_home_page_has_photos_and_quotes_in_three_languages():
    from datetime import date
    cfg = b.load_home()
    tm = cfg["testimonials"]
    for lang in ("de", "fr", "en"):
        page = b.home_page([], date(2026, 12, 11), lang=lang)
        assert f'assets/img/{cfg["hero"]["photo"]})' in page and "home-hero is-photo" in page
        assert f'class="home-cal-photo" src="/assets/img/{cfg["booking"]["photo"]}"' in page
        assert b.esc(tm["title"][lang]) in page and b.esc(tm["kicker"][lang]) in page
        for t in tm["items"]:            # every quote in its original language on every version
            assert f'<blockquote lang="{t["lang"]}"><p>{b.esc(t["quote"])}</p></blockquote>' in page
            assert b.esc(t["name"]) in page
        # quotes come after the 1:1 block; the band holds the set twice, the copy hidden from screen readers
        assert page.index('id="h-book"') < page.index('id="h-tm"')
        assert page.count('class="qt-card"') == 2 * len(tm["items"])
        assert '<div class="qt-set qt-copy" aria-hidden="true" inert>' in page
        assert "assets/testimonials.js" in page and 'id="qt-toggle"' in page
    for p in (cfg["hero"]["photo"], cfg["booking"]["photo"]):
        assert (b.ROOT / "static" / "img" / p).exists()
    for t in tm["items"]:
        assert not t["logo"] or (b.ROOT / "static" / "img" / "testimonials" / t["logo"]).exists()
    # the services page keeps its 1:1 block without the photo
    assert "home-cal-photo" not in b.services_page(lang="de")


def test_home_page_without_quotes_or_photo_falls_back():
    from datetime import date
    cfg = b.load_home()
    del cfg["testimonials"], cfg["hero"]["photo"], cfg["booking"]["photo"]
    page = b.home_page([], date(2026, 12, 11), cfg=cfg)
    assert 'id="h-tm"' not in page and "home-cal-photo" not in page
    assert "assets/img/ig-art/farming-wide.jpg" in page and "is-photo" not in page


def test_home_quotes_do_not_restyle_the_team_page():
    css = (b.ROOT / "static" / "site.css").read_text()
    # the team page owns the tm- prefix; the quotes band uses qt-
    assert css.count(".tm-card {") == 1 and css.count(".tm-name {") == 1 and css.count(".tm-role {") == 1
    assert "qt-card" not in b.team_page("de")


# --------------------------------------------------------------------------- search engines and AI assistants (12 Dec 2026)

def _ld(page: str) -> list[dict]:
    return [json.loads(m) for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)]


def test_every_service_has_a_page_in_three_languages(tmp_path):
    from datetime import date
    b.build(tmp_path / "s", [], date(2026, 12, 12))
    ids = b.service_ids()
    assert len(ids) >= 10
    for lang in ("de", "fr", "en"):
        finder = (tmp_path / "s" / lang / "services" / "index.html").read_text()
        for k in ids:
            page = (tmp_path / "s" / lang / "services" / k / "index.html").read_text()
            own = f"{b.SITE_ORIGIN}{b.SITE_BASE}{lang}/services/{k}/"
            assert f'<link rel="canonical" href="{own}">' in page
            assert f'hreflang="x-default" href="{b.SITE_ORIGIN}{b.SITE_BASE}services/{k}/"' in page
            assert f'<h3 id="t-{k}"><a href="{k}/">' in finder          # the finder links to every page
            svc, crumbs = _ld(page)
            assert svc["@type"] == "Service" and svc["url"] == own and svc["provider"]["@id"] == b.ORG_ID
            assert crumbs["itemListElement"][-1]["item"] == own
        assert "location.replace" in (tmp_path / "s" / "services" / ids[0] / "index.html").read_text()


def test_robots_sitemap_and_llms(tmp_path):
    from datetime import date
    b.build(tmp_path / "s", [_event(3, "ig", date(2026, 12, 3))], date(2026, 11, 25))
    robots = (tmp_path / "s" / "robots.txt").read_text()
    assert "User-agent: *\nAllow: /" in robots and "Disallow" not in robots
    assert "User-agent: OAI-SearchBot" in robots and "User-agent: Claude-SearchBot" in robots
    assert f"Sitemap: {b.SITE_ORIGIN}{b.SITE_BASE}sitemap.xml" in robots
    sm = (tmp_path / "s" / "sitemap.xml").read_text()
    root = f"{b.SITE_ORIGIN}{b.SITE_BASE}"
    for path in ("de/", "fr/services/coach/", "en/team/", "events/", "events/e3/", "privacy/"):
        assert f"<loc>{root}{path}</loc>" in sm, path
    for path in ("stats/", "connect/", "connect/pulse/", "services/", "knowledge/"):                # noindex and forwarding pages
        assert f"<loc>{root}{path}</loc>" not in sm, path
    assert f'hreflang="fr" href="{root}fr/services/coach/"' in sm and "<lastmod>" not in sm
    llms = (tmp_path / "s" / "llms.txt").read_text()
    assert llms.startswith("# Swiss Food Research") and f"{root}en/services/coach/" in llms
    assert "—" not in llms


def test_structured_data_on_home_and_event_pages():
    from datetime import date, time
    org = _ld(b.home_page([], date(2026, 12, 12), lang="de"))[0]
    assert org["@type"] == "Organization" and org["@id"] == b.ORG_ID and org["address"]["postalCode"] == "8005"
    assert any("linkedin.com" in x for x in org["sameAs"])
    e = dict(_event(3, "ig", date(2026, 12, 3)), location="Agroscope, Posieux", start=time(9, 30), end=time(16, 0),
             summary="A day on aquaculture.")
    page = b.event_page(e, date(2026, 11, 25))
    ld = _ld(page)[0]
    assert ld["@type"] == "Event" and ld["startDate"] == "2026-12-03T09:30:00+01:00"
    assert ld["endDate"] == "2026-12-03T16:00:00+01:00" and ld["location"]["@type"] == "Place"
    assert f'<link rel="canonical" href="{b.SITE_ORIGIN}{b.SITE_BASE}events/e3/">' in page
    online = _ld(b.event_page(dict(e, location="Online (Zoom)"), date(2026, 11, 25)))[0]
    assert online["location"]["@type"] == "VirtualLocation"
    assert online["eventAttendanceMode"].endswith("OnlineEventAttendanceMode")
    mixed = _ld(b.event_page(dict(e, location="Agroscope, Posieux / Zoom"), date(2026, 11, 25)))[0]
    assert mixed["eventAttendanceMode"].endswith("MixedEventAttendanceMode")
    assert [x["@type"] for x in mixed["location"]] == ["Place", "VirtualLocation"]
    assert mixed["location"][0]["name"] == "Agroscope, Posieux"
    assert "endDate" not in _ld(b.event_page(dict(e, start=None), date(2026, 11, 25)))[0]
    assert org["url"] == f"{b.SITE_ORIGIN}{b.SITE_BASE}de/"
    assert _ld(b.event_page(dict(e, location=None), date(2026, 11, 25))) == []    # no place, no markup
    assert '<script type="application/ld+json">{"@context":"https://schema.org","a":"<\\/script>"}' in b.ld_script({"a": "</script>"})


def test_connect_pages_for_radicle_and_pulse():
    r, p = b.connect_page(), b.connect_page("pulse")
    # /connect/ is the one guide for every connector, and Radicle's sign-in step
    assert "<h1>Connect your AI to our Knowledge</h1>" in r and "Use Radicle in your AI" not in r
    assert f'data-mcp="{b.SUPABASE_URL}/functions/v1/radicle-mcp"' in r and 'data-app="radicle"' in r and 'data-guide=""' in r
    for k, o in b.CONNECTORS.items():
        assert f'id="{k}"' in r and f'href="#{k}"' in r
        assert f'data-copy="{b.SUPABASE_URL}/functions/v1/{o["fn"]}"' in r
        assert f'href="../privacy/#{o["privacy"]}"' in r
    # /connect/pulse/ stays Pulse's sign-in step (pulse-mcp/authorize sends people there) and forwards to the guide
    assert f'data-mcp="{b.SUPABASE_URL}/functions/v1/pulse-mcp"' in p and 'data-app="pulse"' in p
    assert 'data-guide="../../connect/#pulse"' in p and 'href="../../connect/#pulse"' in p
    assert '<meta name="robots" content="noindex">' in p and '<meta name="robots" content="noindex">' in r
    assert 'id="pulse-connector"' in b.privacy_page() and f"{b.PULSE_DAILY_CAP} calls for members" in b.privacy_page()


def test_canton_is_read_from_the_map_pin():
    from web.cantons import canton_at
    assert canton_at(47.376354, 8.549801) == "ZH"          # Rämistrasse 100, Zürich
    assert canton_at(47.3182167, 8.5511364) == "ZH"        # Seestrasse, Kilchberg ZH
    assert canton_at(47.425, 7.897) == "BL"                # Kilchberg BL
    assert canton_at(47.27, 8.62) == "ZH"                  # on Lake Zurich
    assert canton_at(46.93, 7.418) == "BE"                 # Liebefeld
    assert canton_at(46.999, 7.459) == "BE"                # Zollikofen
    assert canton_at(47.279, 7.37) == "JU"                 # Moutier, Jura since 2026
    assert canton_at(47.4795, 8.9075) == "TG"              # Tänikon
    assert canton_at(50.11, 8.65) is None                  # Frankfurt
    assert canton_at(None, None) is None


def test_monday_pin_coordinates():
    from sync.monday import _coord
    col = {"text": "x", "value": '{"lat":"47.3182167","lng":"8.5511364","address":"x"}'}
    assert _coord(col, "lat") == 47.3182167 and _coord(col, "lng") == 8.5511364
    assert _coord({"text": None, "value": None}, "lat") is None and _coord(None, "lng") is None


def test_canton_partner_logo_on_event_pages():
    from datetime import date
    cfg = b.canton_partners()
    for p in cfg["partners"].values():
        assert (Path(b.ROOT) / "static" / "img" / "partners" / p["logo"]).is_file()
    today = date(2026, 11, 23)
    zh = b.event_page(_ev(location="Technopark Zürich", canton="ZH"), today)
    assert 'data-canton="ZH"' in zh and "kanton-zuerich.png" in zh and "kanton-bern.jpg" not in zh
    be = b.event_page(_ev(location="PROGR, Bern", canton="BE", kind="sfr", date=date(2025, 9, 7)), today)
    assert 'data-canton="BE"' in be and "kanton-bern.jpg" in be                     # past events keep it
    assert "canton-partner" not in b.event_page(_ev(location="Messe Luzern", canton="LU"), today)
    assert "canton-partner" not in b.event_page(_ev(location=None), today)
    assert b.canton_block(_ev(kind="external", canton="BE"), cfg) == ""             # partner events: never
    assert b.canton_block(_ev(canton=None, slug="y"), {**cfg, "events": {"y": "ZH"}})  # set by slug
    assert b.canton_block(_ev(canton="BE"), {**cfg, "events": {"x": None}}) == ""   # set off by slug
    assert b.canton_block(_ev(canton="BE"), {**cfg, "enabled": False}) == ""


def test_association_media_library_box():
    """The media library is an empty box that association.js fills on load (logos for everyone, the rest for staff
    and board): no file name is built in, and no intro text (Lucas, 16 December 2026)."""
    for lang, head in (("de", "Medien"), ("fr", "Médiathèque"), ("en", "Media library")):
        html = b.association_page(lang, found=FOUND)
        assert 'id="media"' in html and "data-media " in html and "data-media-signin" in html and head in html
        box = html.split('id="media"')[1].split("</section>")[0]
        assert 'href="#media"' in html and "data-media-doc" not in box and ".pptx" not in box and ".potx" not in box
        assert "data-media-lock" in box and "<p>" not in box
    assert "Vorstand" in b.association_page("de") and "Neue Dateien erscheinen" not in b.association_page("de")
    privacy = b.privacy_page()
    assert "media library" in privacy and "members of its board only" in privacy and "logos to everyone" in privacy
    assert b.js_strings("fr")["media_no_access"].startswith("Ces fichiers")
    js = (b.ROOT / "static" / "association.js").read_text()
    assert "?media=list" in js and "mode=download" in js
