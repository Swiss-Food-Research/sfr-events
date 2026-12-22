"""The Innovation Booster Future Food Farming icon behind the date: only on its own events."""
from datetime import date

import pytest

from web import build


def event(title, kind="external"):
    return {"id": 1, "slug": "x", "kind": kind, "title": title, "date": date(2027, 1, 19), "year": 2027,
            "start": None, "end": None, "start_time": None, "end_time": None, "location": "Zürich",
            "url": "https://ti.to/a/b", "igs": [], "ig_id": None, "decks": [], "sessions": []}


@pytest.mark.parametrize("title", [
    "Open Exploration Workshop, Zürich - Innovation Booster Future Food Farming",
    "Innovation Booster FFF Open Exploration Workshop - Fribourg",
    "Future Food Farming: Innovation Booster kickoff",
])
@pytest.mark.parametrize("kind", ["external", "sfr"])
def test_icon_on_booster_events(title, kind):
    assert "datebox-booster" in build.list_item(event(title, kind), date(2026, 12, 22))


@pytest.mark.parametrize("title", ["Cheese Affair", "Future Food Symposium 2027",
                                   "Innovation Booster Living Labs", "Future Food Farming talk", None])
def test_no_icon_elsewhere(title):
    assert "datebox-booster" not in build.list_item(event(title), date(2026, 12, 22))


def test_icon_file_exists():
    assert (build.ROOT / "static/img/partners/booster-future-food-farming.webp").is_file()
