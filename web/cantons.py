"""Canton of an event's place, for the canton partner logo on its page.

The place on the monday board Events Planung is free text (for example "Campus Liebefeld,
Schwarzenburgstrasse, Köniz, Schweiz"). The canton is read from it in this order:

1. a four-digit Swiss postcode ("8005 Zürich") that belongs to one canton only;
2. otherwise the comma-separated parts from right to left: the first part that is the name of a
   Swiss place or municipality in exactly one canton decides.

A place in another country, an online event or a name shared by places in several cantons
(Kilchberg ZH and BL, Ettenhausen ZH and TG) gives no canton; config/canton_partners.json can then
set it by event. The names and postcodes are in web/places_ch.json (source noted there).
"""
from __future__ import annotations

import functools
import json
import re
import unicodedata
from pathlib import Path

PLACES_FILE = Path(__file__).resolve().parent / "places_ch.json"

SWISS = {"schweiz", "suisse", "svizzera", "svizra", "switzerland", "ch"}
FOREIGN = re.compile(r"\b(deutschland|germany|allemagne|österreich|oesterreich|austria|autriche|france|frankreich|"
                     r"italia|italien|italy|italie|liechtenstein|kroatien|croatia|nederland|netherlands|"
                     r"belgi(?:um|en|que)|españa|spain|spanien|uk|united kingdom|usa|united states)\b", re.I)
# Exonyms the official directory does not list.
ALIASES = {"zurich": "zürich", "zurigo": "zürich", "berne": "bern", "berna": "bern", "bienne": "biel/bienne",
           "biel": "biel/bienne", "freiburg": "fribourg", "neuenburg": "neuchâtel", "genf": "genève",
           "geneva": "genève", "lucerne": "luzern"}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s)).strip(" .;:()-").casefold()


@functools.cache
def _places() -> dict:
    return json.loads(PLACES_FILE.read_text(encoding="utf-8"))


def _one(value: str | None) -> str | None:
    """A canton when the entry names exactly one."""
    return value if value and " " not in value else None


def canton_of(location: str | None) -> str | None:
    """Two-letter canton code of a place, or None when it cannot be told for sure."""
    loc = (location or "").strip()
    if not loc or loc.lower().startswith("http") or FOREIGN.search(loc):
        return None
    data = _places()
    parts = [p for p in (_norm(x) for x in loc.split(",")) if p and p not in SWISS]
    for p in parts:
        m = re.search(r"(?<!\d)(\d{4})(?!\d)\s+\S", p)
        if m and (kt := _one(data["postcodes"].get(m.group(1)))):
            return kt
    for p in reversed(parts):
        p = re.sub(r"^\d{4}\s+", "", p)                       # "3052 zollikofen"
        p = re.sub(r"\s+(schweiz|suisse|switzerland)\b.*$", "", p)  # "bern schweiz p114"
        name = ALIASES.get(p, p)
        if name in data["names"]:
            kt = _one(data["names"][name])
            if kt:
                return kt
            return None                                       # shared name: do not guess further left
    return None
