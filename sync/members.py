"""Copy the member list from monday into Supabase once a week (About > Members on the hub).

    python -m sync.members              # copy if the last copy is older than this Monday 04:00 Zurich time
    python -m sync.members --force      # copy now and accept any change in member numbers
    python -m sync.members --dry-run    # read everything, write nothing

Reads the active members of the monday board Mitglieder (1597941591): name, company size, website,
innovation groups, sector and the file in the Logo column, into events.member_item. The annual fee and the
contract format are read only to mark start-ups that pay CHF 150 or less (they buy the funding schemes); neither is stored. A logo is
downloaded only when its file on monday changed (the asset id), shrunk for the web and stored with
the item, so the build never needs monday for the member list.

The copy stays as it is when monday cannot be read, when fewer than 200 active members come back,
when the number moves by more than 15 percent (unless --force) or when many logo downloads fail at
once (expired links, monday down). One unusable logo only costs that member its logo; the run lists
it so the file can be replaced on monday.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from datetime import datetime, timedelta, timezone

MEMBERS_BOARD = 1597941591
STATUS_COL, STATUS_ACTIVE = "status__1", 0
SIZE_COL, IG_COL, SECTOR_COL, WEB_COL, LOGO_COL = (
    "companysize__1", "drop_down_mkkb7b31", "dropdown_mm47hc35", "link_mm47xh4f", "filejn1oxvcs")
FEE_COL, CONTRACT_COL = "mitgliedsbeitrag__1", "contractformat__1"
LOW_FEE = 150   # CHF a year; start-ups up to here buy the funding schemes (Lucas, 22.12.2026)
MIN_MEMBERS, MAX_CHANGE = 200, 0.15

_FIELDS = (f'id name column_values(ids:["{SIZE_COL}","{IG_COL}","{SECTOR_COL}","{WEB_COL}","{FEE_COL}","{CONTRACT_COL}"]) {{ id text value }} '
           f'assets(assets_source: columns, column_ids:["{LOGO_COL}"]) {{ id name file_extension public_url }}')


def due(last: datetime | None, now: datetime | None = None) -> bool:
    """True when the last copy is older than the most recent Monday 03:00 UTC (04:00 Zurich in winter)."""
    if last is None:
        return True
    now = now or datetime.now(timezone.utc)
    monday = (now - timedelta(days=now.weekday())).replace(hour=3, minute=0, second=0, microsecond=0)
    if monday > now:
        monday -= timedelta(days=7)
    return last < monday


def _website(text: str | None) -> str:
    import re
    m = re.search(r"https?://\S+", text or "")
    return m.group(0).rstrip(".,)") if m else ""


def _low_fee_startup(cv: dict) -> bool:
    """A start-up whose annual fee on monday is CHF 0 to 150. An empty or unreadable fee does not count."""
    try:
        low = 0 <= float(cv.get(FEE_COL) or "") <= LOW_FEE
    except ValueError:
        return False
    return low and "Start-up" in (cv.get(SIZE_COL), cv.get(CONTRACT_COL))


def parse(item: dict) -> dict:
    cv = {c["id"]: (c.get("text") or "").strip() for c in item.get("column_values") or []}
    assets = [a for a in item.get("assets") or [] if a.get("public_url")]
    a = assets[-1] if assets else None
    return {"item_id": int(item["id"]), "name": " ".join((item.get("name") or "").split()),
            "size": cv.get(SIZE_COL) or None, "website": _website(cv.get(WEB_COL)) or None,
            "igs": [g.strip() for g in (cv.get(IG_COL) or "").split(",") if g.strip()],
            "sector": cv.get(SECTOR_COL) or None,  # single choice; a label may itself hold a comma
            "low_fee_startup": _low_fee_startup(cv),
            "asset": a}


def fetch(mon) -> list[dict]:
    first = f"""query($b:[ID!]) {{ boards(ids:$b) {{ items_page(limit:200, query_params:{{rules:[
        {{column_id:"{STATUS_COL}", compare_value:[{STATUS_ACTIVE}], operator:any_of}}]}}) {{ cursor items {{ {_FIELDS} }} }} }} }}"""
    nxt = f"query($c:String!) {{ next_items_page(limit:200, cursor:$c) {{ cursor items {{ {_FIELDS} }} }} }}"
    page = mon.gql(first, {"b": [MEMBERS_BOARD]})["boards"][0]["items_page"]
    items = list(page["items"])
    while page.get("cursor"):
        page = mon.gql(nxt, {"c": page["cursor"]})["next_items_page"]
        items += page["items"]
    return [parse(i) for i in items]


def check_numbers(n_new: int, n_old: int, force: bool) -> str | None:
    if n_new < MIN_MEMBERS:
        return f"only {n_new} active members on monday (expected at least {MIN_MEMBERS}); check the Status column"
    if n_old and not force and abs(n_new - n_old) > MAX_CHANGE * n_old:
        return (f"active members moved from {n_old} to {n_new} (more than {int(MAX_CHANGE * 100)} percent); "
                "if that is real, run the workflow by hand with 'Copy the member list now'")
    return None


def logos(rows: list[dict], stored: dict[int, dict], get) -> tuple[list[str], int, int]:
    """Fill logo fields on each row: reuse the stored logo when the monday file is unchanged, else
    download and shrink it. `get(url) -> bytes`. Returns (problems, failed downloads, downloads tried)."""
    from web.attending import web_logo
    problems, failed, tried = [], 0, 0
    for r in rows:
        a, old = r.pop("asset"), stored.get(r["item_id"]) or {}
        r.update(logo_asset=None, logo_sha=None, logo=None, logo_ext=None, logo_dark=False, logo_problem=None)
        if not a:
            continue
        r["logo_asset"] = str(a.get("id") or a.get("name"))
        if old.get("logo_asset") == r["logo_asset"] and old.get("logo") is not None:
            r.update({k: old[k] for k in ("logo_sha", "logo", "logo_ext", "logo_dark")})
            continue
        ext = (a.get("file_extension") or ".png").lower().lstrip(".")
        tried += 1
        try:
            raw = get(a["public_url"])
        except Exception as e:  # noqa: BLE001
            failed += 1
            why = f"download failed ({type(e).__name__})"
        else:
            try:
                data, out_ext, dark = web_logo(raw, "svg" if ext == "svg" else ext)
                r.update(logo_sha=hashlib.sha256(raw).hexdigest(), logo=data, logo_ext=out_ext, logo_dark=dark)
                continue
            except Exception as e:  # noqa: BLE001
                why = f"file is not a usable image ({type(e).__name__})"
        if old.get("logo") is not None:   # keep the last good logo, and try the new file again next week
            r.update({k: old[k] for k in ("logo_asset", "logo_sha", "logo", "logo_ext", "logo_dark")})
        r["logo_problem"] = f"{a.get('name') or 'logo'}: {why}"
        problems.append(f"{r['name']}: {r['logo_problem']}")
    return problems, failed, tried


COLS = ["item_id", "name", "size", "website", "igs", "sector", "logo_asset", "logo_sha", "logo", "logo_ext",
        "logo_dark", "logo_problem", "low_fee_startup"]


def run(conn, mon, force: bool = False, dry_run: bool = False, get=None) -> str:
    """One weekly copy. Returns a one-line result for the log."""
    with conn.cursor() as cur:
        cur.execute("select max(synced_at), count(*) from events.member_item")
        last, n_old = cur.fetchone()
        if not force and not due(last):
            return f"member list: copied {last:%d.%m.%Y %H:%M} UTC, next copy after Monday 04:00"
        cur.execute("select item_id, logo_asset, logo_sha, logo, logo_ext, logo_dark from events.member_item")
        stored = {r[0]: dict(zip(("item_id", "logo_asset", "logo_sha", "logo", "logo_ext", "logo_dark"), r))
                  for r in cur.fetchall()}
    rows = fetch(mon)
    stop = check_numbers(len(rows), n_old, force)
    if stop:
        return "::warning::member list kept as it was: " + stop
    if get is None:
        import requests

        def get(url):
            r = requests.get(url, timeout=90)
            r.raise_for_status()
            return r.content
    problems, failed, tried = logos(rows, stored, get)
    if failed > max(5, tried // 20):
        return f"::warning::member list kept as it was: {failed} of {tried} logo downloads failed (monday down or links expired)"
    if dry_run:
        return f"member list (dry run): {len(rows)} active members, {sum(1 for r in rows if r['logo'] is not None)} with a logo"
    with conn.transaction(), conn.cursor() as cur:
        for r in rows:
            cur.execute(
                f"""insert into events.member_item ({", ".join(COLS)}, synced_at) values ({", ".join(["%s"] * len(COLS))}, now())
                    on conflict (item_id) do update set {", ".join(f"{c} = excluded.{c}" for c in COLS[1:])}, synced_at = now()""",
                [r[c] for c in COLS])
        cur.execute("delete from events.member_item where not (item_id = any(%s))", [[r["item_id"] for r in rows]])
    for p in problems:
        print(f"::warning::member logo: {p}")
    return (f"member list: {len(rows)} active members copied from monday, "
            f"{sum(1 for r in rows if r['logo'] is not None)} with a logo, {len(problems)} logo files to check")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    import psycopg
    from sync.monday import Monday
    from sync.run import db_params
    try:
        mon = Monday()
    except KeyError:
        print("::warning::member list: MONDAY_TOKEN missing, kept the last copy")
        return 0
    try:
        with psycopg.connect(**db_params()) as conn:
            print(run(conn, mon, force=a.force, dry_run=a.dry_run))
    except Exception as e:  # noqa: BLE001  never block a sync because of the member list
        print(f"::warning::member list kept as it was: {type(e).__name__}: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
