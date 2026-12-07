"""Steering boards of the innovation groups for the team page, read from monday.

The source is the monday board People (column "Steering board"). Every sync copies who sits on which
steering board into data/steering.json before the build:

    python -m web.steering --refresh data/steering.json

Only name and organisation are kept; email addresses are read to leave out SFR staff and are never
stored. A copy replaces the last one only when it looks sound: monday answered, the number of members
did not fall by more than 30 percent, and no group that had members is suddenly empty. Otherwise the
last good copy stays, so a monday outage or a broken column never empties the page.

Which monday label belongs to which group, and how organisations are written on the page, is set in
config/team.json (`monday` on each group or region, `org_display`).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "steering.json"
TEAM_FILE = ROOT / "config" / "team.json"
PEOPLE_BOARD = 1597769978
COL_FIRST, COL_LAST, COL_ORG, COL_EMAIL, COL_STEERING = (
    "text__1", "nachname___nom___name__1", "text8__1", "e_mail__1", "drop_down6__1")
STAFF_DOMAIN = "swissfoodresearch.ch"
MAX_DROP = 0.30

_ITEM_FIELDS = (f'id name column_values(ids:["{COL_FIRST}","{COL_LAST}","{COL_ORG}","{COL_EMAIL}","{COL_STEERING}"]) '
                "{ id text }")


def _clean(s: str | None) -> str:
    # monday sometimes stores accents decomposed (u + combining diaeresis); the page wants one character
    return unicodedata.normalize("NFC", re.sub(r"\s+", " ", (s or ""))).strip()


def fetch(mon) -> dict[str, list[dict]]:
    """monday label -> [{name, org}], sorted by last name; SFR staff left out."""
    first = f"""query($board:[ID!]) {{ boards(ids:$board) {{ items_page(limit:200, query_params:{{rules:[
        {{column_id:"{COL_STEERING}", compare_value:[], operator:is_not_empty}}]}}) {{ cursor items {{ {_ITEM_FIELDS} }} }} }} }}"""
    nxt = f"""query($cursor:String!) {{ next_items_page(limit:200, cursor:$cursor) {{ cursor items {{ {_ITEM_FIELDS} }} }} }}"""
    page = mon.gql(first, {"board": [PEOPLE_BOARD]})["boards"][0]["items_page"]
    out: dict[str, list[dict]] = {}
    while True:
        for it in page["items"]:
            cv = {c["id"]: c.get("text") for c in it.get("column_values") or []}
            labels = [x.strip() for x in (cv.get(COL_STEERING) or "").split(",") if x.strip()]
            org = _clean(cv.get(COL_ORG))
            email = (cv.get(COL_EMAIL) or "").strip().lower()
            if not labels or email.endswith("@" + STAFF_DOMAIN) or org.lower() == "swiss food research":
                continue
            name = _clean(f"{cv.get(COL_FIRST) or ''} {cv.get(COL_LAST) or ''}") or _clean(it.get("name"))
            for label in labels:
                out.setdefault(label, []).append({"name": name, "org": org})
        if not page.get("cursor"):
            break
        page = mon.gql(nxt, {"cursor": page["cursor"]})["next_items_page"]
    for people in out.values():
        fold = lambda x: unicodedata.normalize("NFKD", x).encode("ascii", "ignore").decode().lower()  # noqa: E731  Š sorts as S
        people.sort(key=lambda p: (fold(p["name"].split()[-1]) if p["name"] else "", fold(p["name"])))
    return dict(sorted(out.items()))


def problems(new: dict, old: dict) -> list[str]:
    """Reasons not to replace the last good copy with `new`; empty when it can be used."""
    out = []
    n_new = sum(len(v) for v in new.values())
    n_old = sum(len(v) for v in old.values())
    if not n_new:
        out.append("no steering board members found")
    elif n_old and n_new < (1 - MAX_DROP) * n_old:
        out.append(f"members fell from {n_old} to {n_new}")
    for label, people in old.items():
        if len(people) >= 2 and not new.get(label):
            out.append(f"{label}: had {len(people)} members, now none")
    return out


def load(cache: Path = CACHE) -> dict[str, list[dict]]:
    try:
        return json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def refresh(mon, cache: Path = CACHE) -> list[str]:
    """Copy the steering boards from monday into cache; returns the problems (empty = updated)."""
    try:
        new = fetch(mon)
    except Exception as e:  # monday down, token missing, column renamed: keep the last good copy
        return [f"could not read monday: {type(e).__name__}: {e}"]
    issues = problems(new, load(cache))
    if issues:
        return issues
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(new, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return []


def unmapped(steering: dict, team: dict) -> list[str]:
    """monday labels that no group or region in config/team.json claims (shown in the run, not published)."""
    known = {u.get("monday") for g in team.get("groups", []) for u in [g, *(g.get("regions") or [])]}
    return sorted(set(steering) - known)


def apply(team: dict, steering: dict) -> dict:
    """team.json with each group's and region's steering board filled from the monday copy; organisations
    written as `org_display` says. Groups without a `monday` label keep what team.json lists."""
    display = team.get("org_display", {})

    def people(label: str | None) -> list[dict] | None:
        if not label or label not in steering:
            return None
        return [{"name": p["name"], "org": display.get(p["org"], p["org"])} for p in steering[label]]

    groups = []
    for g in team.get("groups", []):
        g = dict(g)
        if g.get("regions"):
            g["regions"] = [dict(r, steering=people(r.get("monday")) or r.get("steering") or []) for r in g["regions"]]
        else:
            g["steering"] = people(g.get("monday")) or g.get("steering") or []
        groups.append(g)
    return dict(team, groups=groups)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", metavar="FILE", default=str(CACHE))
    a = ap.parse_args()
    from sync.monday import Monday
    try:
        mon = Monday()
    except KeyError:
        print("steering: MONDAY_TOKEN missing, kept the last good copy", file=sys.stderr)
        return 0
    issues = refresh(mon, Path(a.refresh))
    if issues:
        print("::warning::steering boards: kept the last good copy: " + "; ".join(issues[:10]))
    else:
        steering = load(Path(a.refresh))
        print(f"steering boards: {sum(len(v) for v in steering.values())} seats in {len(steering)} groups copied from monday")
        extra = unmapped(steering, json.loads(TEAM_FILE.read_text(encoding="utf-8")))
        if extra:
            print("::warning::steering board labels on monday without a group in config/team.json: " + ", ".join(extra))
    return 0  # never block a sync because monday is unreachable


if __name__ == "__main__":
    raise SystemExit(main())
