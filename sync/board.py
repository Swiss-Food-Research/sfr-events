"""Copy who sits on the SFR board from monday into Supabase, for the media library on the Association page.

    python -m sync.board              # copy (every sync; one small monday query)
    python -m sync.board --dry-run    # read monday, write nothing

Reads the people ticked "SFR Vorstand" on the monday board People (1597769978) and keeps only their email
address and monday item in events.board_member. The deck function lets these addresses (and SFR staff)
open the media library: logo, master slides and other brand files.

The copy stays as it is when monday cannot be read, when nobody comes back, or when more than half of the
board would disappear at once (a renamed column or a broken filter must not lock the board out).
"""
from __future__ import annotations

import argparse
import re
import sys

PEOPLE_BOARD = 1597769978
COL_EMAIL, COL_BOARD = "e_mail__1", "check__1"
MAX_DROP = 0.5
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$")

_FIELDS = f'id column_values(ids:["{COL_EMAIL}","{COL_BOARD}"]) {{ id text }}'


def parse(items: list[dict]) -> tuple[dict[str, int], list[str]]:
    """{email: monday item id} of the ticked people, and the items that could not be used (no valid email)."""
    out: dict[str, int] = {}
    bad: list[str] = []
    for it in items:
        cv = {c["id"]: (c.get("text") or "").strip() for c in it.get("column_values") or []}
        if cv.get(COL_BOARD) != "v":
            continue
        email = cv.get(COL_EMAIL, "").lower()
        if EMAIL.match(email):
            out.setdefault(email, int(it["id"]))
        else:
            bad.append(str(it["id"]))
    return out, bad


def fetch(mon) -> list[dict]:
    first = f"""query($board:[ID!]) {{ boards(ids:$board) {{ items_page(limit:200, query_params:{{rules:[
        {{column_id:"{COL_BOARD}", compare_value:[], operator:is_not_empty}}]}}) {{ cursor items {{ {_FIELDS} }} }} }} }}"""
    nxt = f"""query($cursor:String!) {{ next_items_page(limit:200, cursor:$cursor) {{ cursor items {{ {_FIELDS} }} }} }}"""
    page = mon.gql(first, {"board": [PEOPLE_BOARD]})["boards"][0]["items_page"]
    items: list[dict] = []
    while True:
        items += page["items"]
        if not page.get("cursor"):
            return items
        page = mon.gql(nxt, {"cursor": page["cursor"]})["next_items_page"]


def check(n_new: int, n_old: int) -> str | None:
    """Why the new list must not replace the stored one; None when it can."""
    if not n_new:
        return "nobody is ticked SFR Vorstand on monday People"
    if n_old and n_new < (1 - MAX_DROP) * n_old:
        return f"board fell from {n_old} to {n_new}"
    return None


def run(conn, mon, dry_run: bool = False) -> str:
    new, bad = parse(fetch(mon))
    with conn.cursor() as cur:
        cur.execute("select count(*) from events.board_member")
        n_old = cur.fetchone()[0]
    stop = check(len(new), n_old)
    if stop:
        return "::warning::board list kept as it was: " + stop
    note = f", {len(bad)} ticked without a usable email (monday items {', '.join(bad)})" if bad else ""
    if dry_run:
        return f"board list (dry run): {len(new)} board members{note}"
    with conn.transaction(), conn.cursor() as cur:
        for email, item in new.items():
            cur.execute("""insert into events.board_member (email, monday_item_id, synced_at) values (%s, %s, now())
                           on conflict (email) do update set monday_item_id = excluded.monday_item_id, synced_at = now()""",
                        (email, item))
        cur.execute("delete from events.board_member where not (email = any(%s))", [list(new)])
    return f"board list: {len(new)} board members copied from monday{note}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    import psycopg
    from sync.monday import Monday
    from sync.run import db_params
    try:
        mon = Monday()
    except KeyError:
        print("::warning::board list: MONDAY_TOKEN missing, kept the last copy")
        return 0
    try:
        with psycopg.connect(**db_params()) as conn:
            print(run(conn, mon, dry_run=a.dry_run))
    except Exception as e:  # noqa: BLE001  never block a sync because of the board list
        print(f"::warning::board list kept as it was: {type(e).__name__}: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
