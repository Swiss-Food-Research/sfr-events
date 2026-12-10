"""The member list on the hub (About > Members): one tile per member organisation with its logo.

Data: events.member_item, copied weekly from the monday board Mitglieder by sync/members.py. The
rules are those of the former logo wall (Swiss-Food-Research/member-logo-wall): natural persons and
ZZ/test records are left out; departments of one institution that share the identical logo file get
one tile under the institution's name; white logos get a dark tile.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from pathlib import Path

from web.attending import FORCE_DARK, slug

# Display name for institutions whose departments are separate members sharing one logo.
INSTITUTIONS = [(r"^ZHAW\b", "ZHAW Zürcher Hochschule für Angewandte Wissenschaften"),
                (r"^FIBL\b", "FiBL Forschungsinstitut für biologischen Landbau"),
                (r"^BFH\b", "BFH Berner Fachhochschule"),
                (r"ETH ?Z", "ETH Zürich"),
                (r"^Agroscope\b", "Agroscope"),
                (r"^HES-SO\b", "HES-SO Haute école spécialisée de Suisse occidentale"),
                (r"^(Fresh Food|Bischofszell)", "Fresh Food & Beverage Group")]
# Members merged although their logo files differ: name pattern -> institution name above.
FORCE_MERGE = {r"^Bischofszell Nahrungsmittel": "Fresh Food & Beverage Group"}
# monday IG label -> group key in config/team.json (whose names are used on the page, in each language)
IG_KEYS = {"Aqua": "aqua", "Bioconversion": "bc", "Chocolate": "choco", "Coffee": "coffee", "Digi": "digi",
           "Fungi": "fungi", "Future Proof Farming": "zgl", "Grains & Baked Goods": "gb", "Insects": "insects",
           "Packaging": "packaging", "P4F": "p4f", "Sustainable Nutrition": "sunu"}

COLS = ("item_id", "name", "size", "website", "igs", "sector", "logo_sha", "logo_ext", "logo_dark")
CACHE = Path(__file__).resolve().parent.parent / "data" / "member-logos"


def load(conn, cache: Path | None = CACHE) -> list[dict]:
    """The member rows with their logo bytes. With a cache folder, logo files are kept there by content
    hash and only new ones are read from Supabase, so a build every 30 minutes does not pull every logo
    again; files no longer used are removed. The cache holds only what the site publishes anyway."""
    with conn.cursor() as cur:
        cur.execute(f"select {', '.join(COLS)}, encode(sha256(logo), 'hex') from events.member_item order by name")
        rows = [dict(zip(COLS + ("logo_hash",), r)) for r in cur.fetchall()]
        def path(r):
            return cache / f"{r['logo_hash']}.{r['logo_ext'] or 'webp'}"
        missing = [r["item_id"] for r in rows if r["logo_hash"] and (cache is None or not path(r).exists())]
        fetched = {}
        if missing:
            cur.execute("select item_id, logo from events.member_item where item_id = any(%s)", [missing])
            fetched = {i: bytes(b) for i, b in cur.fetchall()}
    if cache is not None:
        cache.mkdir(parents=True, exist_ok=True)
    for r in rows:
        r["logo"] = None
        if not r["logo_hash"]:
            continue
        if r["item_id"] in fetched:
            r["logo"] = fetched[r["item_id"]]
            if cache is not None:
                path(r).write_bytes(r["logo"])
        else:
            r["logo"] = path(r).read_bytes()
    if cache is not None:
        keep = {path(r).name for r in rows if r["logo_hash"]}
        for f in cache.iterdir():
            if f.is_file() and f.name not in keep and not f.name.startswith("."):
                f.unlink()
    return rows


def shown(row: dict) -> bool:
    name = row["name"]
    return not (row.get("size") == "Natural Person" or re.match(r"(?i)zz\b", name) or re.search(r"(?i)\btest\b", name))


def institution(name: str) -> str | None:
    for pat, inst in FORCE_MERGE.items():
        if re.search(pat, name, re.I):
            return inst
    for pat, inst in INSTITUTIONS:
        if re.search(pat, name, re.I):
            return inst
    return None


def sort_key(name: str) -> str:
    """Alphabetical as a reader expects it: Älpli under A, not after Z."""
    return unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().casefold()


def tiles(rows: list[dict]) -> tuple[list[dict], dict[str, bytes], int]:
    """(tiles sorted by name, logo files by name, members shown). A tile: n name, f logo file or "",
    u website, ig group keys, s sectors, d dark tile."""
    out: dict[str, dict] = {}
    logo_of: dict[str, tuple[bytes, str]] = {}
    count = 0
    for r in rows:
        if not shown(r):
            continue
        count += 1
        name, inst = r["name"], institution(r["name"])
        if inst and (inst in FORCE_MERGE.values()):
            key = "inst:" + inst
        elif r.get("logo_sha"):
            key = "logo:" + r["logo_sha"]      # departments of one institution share the identical file
        else:
            key = f"id:{r['item_id']}"
        t = out.setdefault(key, {"n": name, "f": "", "u": "", "ig": [], "s": [], "d": False, "members": [], "inst": inst})
        t["members"].append(name)
        if len(t["members"]) > 1 and t["inst"]:
            t["n"] = t["inst"]
        if r.get("logo") is not None and key not in logo_of:
            logo_of[key] = (bytes(r["logo"]), r["logo_ext"] or "webp")
            t["d"] = bool(r.get("logo_dark"))
        t["u"] = t["u"] or (r.get("website") or "")
        for g in r.get("igs") or []:
            k = IG_KEYS.get(g)
            if k and k not in t["ig"]:
                t["ig"].append(k)
        if r.get("sector") and r["sector"] not in t["s"]:
            t["s"].append(r["sector"])
    files: dict[str, bytes] = {}
    for key, t in out.items():
        if any(re.search(p, n, re.I) for p in FORCE_DARK for n in t["members"] + [t["n"]]):
            t["d"] = True
        if key in logo_of:
            data, ext = logo_of[key]
            # content in the name: a changed logo gets a new address, so browsers never show a stale one
            name = f"{slug(t['n'])}-{hashlib.sha256(data).hexdigest()[:8]}.{ext}"
            files[name], t["f"] = data, name
    result = sorted(out.values(), key=lambda t: sort_key(t["n"]))
    for t in result:
        t.pop("inst", None)
    return result, files, count
