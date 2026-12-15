"""Canton of an event's place, for the canton partner logo on its page.

The place on the monday board Events Planung is a location column: a Google Maps pin with latitude and
longitude. The sync reads the canton from the pin with the canton boundaries in web/cantons_ch.json
(source noted there) and stores it with the event (events.event.canton). A place outside Switzerland
has no canton. config/canton_partners.json can still set the canton of one event by hand.
"""
from __future__ import annotations

import functools
import json
from pathlib import Path

CANTONS_FILE = Path(__file__).resolve().parent / "cantons_ch.json"


@functools.cache
def _cantons() -> dict:
    return json.loads(CANTONS_FILE.read_text(encoding="utf-8"))["cantons"]


def _inside(x: float, y: float, ring: list) -> bool:
    """Even-odd ray test of a point against one closed ring of (lng, lat) points."""
    hit = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            hit = not hit
        j = i
    return hit


def canton_at(lat: float | None, lng: float | None) -> str | None:
    """Two-letter code of the canton the point lies in, or None outside Switzerland."""
    if lat is None or lng is None:
        return None
    for code, polygons in _cantons().items():
        for rings in polygons:
            if _inside(lng, lat, rings[0]) and not any(_inside(lng, lat, h) for h in rings[1:]):
                return code
    return None
