"""Sale of the funding list: the order check, the TWINT link, access rules and the page."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from web import build

ROOT = Path(__file__).parents[1]
FN = ROOT / "supabase" / "functions" / "funding-list"


def node(script: str):
    exe = shutil.which("node")
    if not exe or int(subprocess.check_output([exe, "-p", "process.versions.node.split('.')[0]"])) < 22:
        pytest.skip("needs Node 22 or newer")
    r = subprocess.run([exe, "--experimental-strip-types", "--no-warnings", "--input-type=module", "-e",
                        f'import * as m from "{(FN / "order.ts").as_uri()}";{script}'], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_order_check():
    good = {"email": " Anna@Startup.ch", "email_repeat": "anna@startup.ch ", "name": "Anna", "company": "Startup AG", "terms": True}
    cases = [good, {**good, "email": "anna"}, {**good, "email_repeat": "ana@startup.ch"}, {**good, "terms": "yes"},
             {**good, "company": ""}, {**good, "name": None}]
    out = node(f"console.log(JSON.stringify({json.dumps(cases)}.map(m.readOrder)))")
    assert out == [{"email": "anna@startup.ch", "name": "Anna", "company": "Startup AG"},
                   "email", "email_repeat", "terms", "company", "name"]


def test_order_number_and_link():
    refs = node("console.log(JSON.stringify(Array.from({ length: 500 }, m.newReference)))")
    assert len(set(refs)) == 500 and all(re.fullmatch(r"FL-[2-9A-HJKMNP-Z]{6}", r) for r in refs)
    out = node("""console.log(JSON.stringify([m.payLink("https://go.twint.ch/1/e/tw?tw=acq.x", "FL-ABC234", 9000),
      m.payLink("https://pay.twint.ch/x", "FL-ABC234", 4950)]))""")
    assert out == ["https://go.twint.ch/1/e/tw?tw=acq.x&trxInfo=FL-ABC234&amount=90",
                   "https://pay.twint.ch/x?trxInfo=FL-ABC234&amount=49.50"]


def test_amounts():
    assert node('console.log(JSON.stringify([m.chf(9000), m.chf(4950), m.vatIncluded(9000, 8.1)]))') == ["CHF 90", "CHF 49.50", 674]


def test_page_only_when_published(tmp_path, monkeypatch):
    from datetime import date
    build.build(tmp_path / "a", [], date(2026, 12, 22))
    assert not (tmp_path / "a" / "funding-list").exists()
    assert "TWINT" not in (tmp_path / "a" / "privacy" / "index.html").read_text()
    monkeypatch.setattr(build, "funding_list_published", lambda: True)
    build.build(tmp_path / "b", [], date(2026, 12, 22))
    page = (tmp_path / "b" / "funding-list" / "index.html").read_text()
    assert "Content-Security-Policy" in page and "CHF 90" not in page      # the price comes from the function
    assert 'id="funding-list"' in (tmp_path / "b" / "privacy" / "index.html").read_text()


# ------------------------------------------------------------------ database (see test_sync_db.py)

DB = os.environ.get("TEST_DB_URL")


@pytest.fixture(scope="module")
def cur():
    if not DB:
        pytest.skip("TEST_DB_URL not set")
    import psycopg

    from tests.test_sync_db import STUB
    name = "sfrfunding"
    with psycopg.connect(DB.replace("dbname=sfrtest", "dbname=postgres"), autocommit=True) as admin:
        admin.execute(f"drop database if exists {name}")
        admin.execute(f"create database {name}")
    with psycopg.connect(DB.replace("dbname=sfrtest", f"dbname={name}"), autocommit=True) as c:
        c.execute(STUB)
        for f in sorted((ROOT / "supabase" / "migrations").glob("*.sql")):
            c.execute(f.read_text())
        yield c


def buy(c, email, months=12):
    return c.execute("insert into funding.purchase (reference, email, name, company, amount_rappen, vat_percent, months) "
                     "values (gen_random_uuid(), %s, 'A', 'B', 9000, 8.1, %s) returning id", (email, months)).fetchone()[0]


def one(c, sql, *p):
    return c.execute(sql, p).fetchone()[0]


def test_sales_start_switched_off(cur):
    assert one(cur, "select enabled from funding.offer") is False


def test_payment_opens_access_once(cur):
    p = buy(cur, "anna@startup.ch")
    gate = "select public.events_before_user_created(jsonb_build_object('user', jsonb_build_object('email', %s::text))) ? 'error'"
    assert one(cur, gate, "anna@startup.ch") is True                                  # not paid yet
    assert cur.execute("select * from funding.confirm(%s, 'anna@startup.ch')", (p,)).fetchall() == []   # not staff
    assert one(cur, "select funding.has_access('anna@startup.ch')") is False
    assert len(cur.execute("select * from funding.confirm(%s, 'staff.test@swissfoodresearch.ch')", (p,)).fetchall()) == 1
    assert cur.execute("select * from funding.confirm(%s, 'staff.test@swissfoodresearch.ch')", (p,)).fetchall() == []  # clicked twice
    assert one(cur, "select funding.has_access('Anna@Startup.ch')") is True
    assert one(cur, gate, "anna@startup.ch") is False
    # buying the list opens nothing else
    assert one(cur, "select knowledge.can_read('anna@startup.ch')") is False
    # a second purchase starts when the first ends
    q = buy(cur, "anna@startup.ch")
    cur.execute("select * from funding.confirm(%s, 'staff.test@swissfoodresearch.ch')", (q,))
    assert one(cur, "select (select access_from from funding.purchase where id = %s) = "
                    "(select access_until from funding.purchase where id = %s)", q, p) is True


def test_refund_and_expiry_close_access(cur):
    p = buy(cur, "bert@startup.ch")
    cur.execute("select * from funding.confirm(%s, 'staff.test@swissfoodresearch.ch')", (p,))
    cur.execute("select funding.revoke(%s, 'staff.test@swissfoodresearch.ch')", (p,))
    assert one(cur, "select funding.has_access('bert@startup.ch')") is False
    assert cur.execute("select * from funding.confirm(%s, 'staff.test@swissfoodresearch.ch')", (p,)).fetchall() == []   # stays closed after a refund
    p = buy(cur, "cleo@startup.ch")
    cur.execute("select * from funding.confirm(%s, 'staff.test@swissfoodresearch.ch')", (p,))
    cur.execute("update funding.purchase set access_until = now() - interval '1 minute' where id = %s", (p,))
    assert one(cur, "select funding.has_access('cleo@startup.ch')") is False


def test_only_unpaid_orders_are_purged(cur):
    old, paid = buy(cur, "dora@startup.ch"), buy(cur, "emil@startup.ch")
    cur.execute("select * from funding.confirm(%s, 'staff.test@swissfoodresearch.ch')", (paid,))
    cur.execute("update funding.purchase set created_at = now() - interval '31 days' where id in (%s, %s)", (old, paid))
    cur.execute("select events.purge_old_usage()")
    assert [r[0] for r in cur.execute("select id from funding.purchase where id in (%s, %s)", (old, paid))] == [paid]


def test_visitors_cannot_read_purchases(cur):
    for role in ("anon", "authenticated"):
        assert one(cur, "select has_schema_privilege(%s, 'funding', 'usage')", role) is False
        assert one(cur, "select has_function_privilege(%s, 'funding.confirm(uuid, text)', 'execute')", role) is False


def test_no_sale_without_a_twint_link(cur):
    import psycopg
    for change in ("enabled = true", "enabled = true, paylink = 'https://twint.ch.evil.example/x'"):
        with pytest.raises(psycopg.errors.CheckViolation):
            cur.execute(f"update funding.offer set {change}")
    cur.execute("update funding.offer set enabled = true, paylink = 'https://go.twint.ch/1/e/tw?tw=acq.x'")
