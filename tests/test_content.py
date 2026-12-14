"""Content rules for every public multilingual page (content review, December 2026): house style, three
languages everywhere, and internal links that resolve. Runs on pages built in memory, no database needed."""
import json
import re
from datetime import date
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from web import build as b
from web import i18n

ROOT = Path(__file__).resolve().parent.parent
TODAY = date(2026, 12, 7)
TILES = [dict(n="Beispiel AG", f=None, u=None, ig=["digi"], s=["Research & Education"], d=False)]


def pages():
    out = {}
    for lang in ("de", "fr", "en"):
        out[f"{lang}/"] = b.home_page([], TODAY, lang=lang)
        out[f"{lang}/services/"] = b.services_page(lang=lang)
        for k in b.service_ids():
            out[f"{lang}/services/{k}/"] = b.service_page(k, lang=lang)
        out[f"{lang}/association/"] = b.association_page(lang, members=276)
        out[f"{lang}/membership/"] = b.membership_page(lang)
        out[f"{lang}/members/"] = b.members_page(lang, TILES, 1)
        out[f"{lang}/team/"] = b.team_page(lang)
        out[f"{lang}/imprint/"] = b.imprint_page(lang)
        out[f"{lang}/newsletter/"] = b.newsletter_page(lang)
    out["privacy/"] = b.privacy_page()
    out["connect/"] = b.connect_page()
    out["connect/pulse/"] = b.connect_page("pulse")
    return out


PAGES = pages()


def visible(html: str, quotes: bool = True) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["script", "style", "svg"] + ([] if quotes else ["blockquote"])):
        t.decompose()
    return " ".join(soup.get_text(" ").split())


@pytest.mark.parametrize("path", sorted(PAGES))
def test_house_style(path):
    text = visible(PAGES[path])
    assert "—" not in text, "em dash"
    # quotes of members and partners stay word for word, so only our own texts must spell out the name
    assert not re.search(r"(?<![\w./@-])SFR(?![\w./-])", visible(PAGES[path], quotes=False)), "abbreviation SFR"
    assert not re.search("[\U0001F300-\U0001FAFF☀-➿]", text), "emoji"
    assert not re.search(r"\bEIT\b", text), "EIT mandates are over"
    if not path.startswith("en") and path != "privacy/":
        assert "ß" not in text, "Swiss German: ss"


@pytest.mark.parametrize("lang", ["fr"])
def test_french_punctuation_has_narrow_space(lang):
    for path, html in PAGES.items():
        if path.startswith(lang):
            text = visible(html)
            assert not re.search(r"[A-Za-zÀ-ÿ»][?!;]", text.replace("https:", "")), (path, "space before ? ! ;")


def test_every_text_in_three_languages():
    for key, v in {**i18n.UI, **i18n.JS}.items():
        assert {"de", "fr", "en"} <= set(v), key

    def walk(node, where):
        if isinstance(node, dict):
            if {"de", "fr", "en"} & set(node) and all(isinstance(x, (str, list)) for x in node.values()):
                assert {"de", "fr", "en"} <= set(node), where
                return
            for k, v in node.items():
                if not k.startswith("_"):
                    walk(v, f"{where}.{k}")
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, f"{where}[{i}]")
    for name in ("home", "membership", "association", "team", "newsletter"):
        walk(json.loads((ROOT / "config" / f"{name}.json").read_text(encoding="utf-8")), name)
    keys = [set(json.loads((ROOT / "data" / "services" / f"{x}.json").read_text(encoding="utf-8"))) for x in ("de", "fr", "en")]
    assert keys[0] == keys[1] == keys[2], "service texts: same keys in de, fr, en"


def test_internal_links_resolve():
    known = set(PAGES) | {"events/", "knowledge/", "pulse/", "", "services/", "association/", "membership/",
                          "members/", "team/", "imprint/", "newsletter/", "stats/", "connect/", "connect/pulse/"}
    ids = {p: {e.get("id") for e in BeautifulSoup(h, "html.parser").find_all(id=True)} for p, h in PAGES.items()}
    for path, html in PAGES.items():
        base = Path("/") / path
        for a in BeautifulSoup(html, "html.parser").find_all("a", href=True):
            h = a["href"]
            if h.startswith(("http", "mailto:", "tel:")) or h.startswith("#") and not h[1:]:
                continue
            if h.startswith("#"):
                assert h[1:] in ids[path], (path, h)
                continue
            target, _, frag = h.partition("#")
            target = target.split("?")[0]
            if target.startswith("/"):
                rel = target.lstrip("/")
            else:
                rel = str((base / target).resolve()).lstrip("/")
                rel = rel + "/" if rel and not rel.endswith("/") and "." not in rel.split("/")[-1] else rel
            if rel.startswith("assets/"):
                assert (ROOT / "web" / "static" / rel[len("assets/"):].split("?")[0]).exists(), (path, h)
                continue
            first = rel.split("/")[0] + "/" if "/" in rel else rel
            assert rel in known or first in {"events/", "knowledge/", "pulse/"} or rel.split("/", 1)[-1] in known, (path, h)
            if frag and rel in ids:
                assert frag in ids[rel], (path, h)


def test_no_links_to_the_old_website_in_ads():
    ads = (ROOT / "config" / "ads.json").read_text(encoding="utf-8")
    assert "swissfoodresearch.ch/de/agro-food-innovations-services" not in ads
